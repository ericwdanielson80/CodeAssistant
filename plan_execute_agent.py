import json
import os
import re
from PyQt6.QtCore import QObject, pyqtSignal, pyqtSlot
from utils import get_project_tree, call_gemini_api

class PlanExecuteAgent(QObject):
    """
    Orchestrates the Plan, Criticize, Execute loop.
    Persists state to .pce_recovery.json to handle crashes/restarts.
    """
    planReadyForApproval = pyqtSignal(dict)
    executionStep = pyqtSignal(str)
    subtaskFinished = pyqtSignal(str) 
    executionFinished = pyqtSignal(str) 
    errorOccurred = pyqtSignal(str)

    def __init__(self, project_dir, user_objective, memory_core):
        super().__init__()
        self.project_dir = project_dir
        self.user_objective = user_objective
        self.memory_core = memory_core
        self._approved_plan = None
        self.current_task_index = 0
        self.recovery_path = os.path.join(self.project_dir, ".pce_recovery.json")

    def run(self):
        """Entry point. Checks for recovery state before generating new plan."""
        try:
            # 1. Attempt to resume
            if self._load_recovery():
                self.executionStep.emit("♻️ Found saved session. Resuming plan...")
                self.planReadyForApproval.emit(self._approved_plan)
                return

            # 2. Normal Flow
            self.executionStep.emit("Phase 1/4: Generating initial plan...")
            project_skeleton = get_project_tree(self.project_dir)
            initial_plan = self._get_plan(project_skeleton, self.user_objective)

            self.executionStep.emit("Phase 2/4: Critiquing the plan...")
            critique = self._critique_plan(project_skeleton, initial_plan)

            self.executionStep.emit("Phase 3/4: Revising plan based on critique...")
            final_plan = self._revise_plan(initial_plan, critique)
            
            self._approved_plan = final_plan
            
            # 3. Save initial state
            self._save_recovery()
            
            self.executionStep.emit("Plan generated. Rendering for review...")
            self.planReadyForApproval.emit(final_plan)

        except Exception as e:
            self.errorOccurred.emit(f"An error occurred during planning: {e}")

    def _get_memory_context(self):
        """Helper to fetch relevant memory for the prompt."""
        if not self.memory_core:
            return "No memory available."
        
        # 1. Facts (Global Preferences) - ALWAYS include these
        facts = self.memory_core.get_long_term_facts()
        
        # 2. Episodic (Recent Context) - Fetch relevant history
        episodes = self.memory_core.retrieve_relevant_episodes(self.user_objective)
        
        return f"USER PREFERENCES (FACTS):\n{facts}\n\nRELEVANT HISTORY:\n{episodes}"
    
    @pyqtSlot()
    def execute_approved_plan(self):
        """Starts execution. Resumes index if recovering."""
        if not self._approved_plan:
            self.errorOccurred.emit("No approved plan available to execute.")
            return

        # If we loaded from recovery, current_task_index might be > 0
        if self.current_task_index > 0:
            self.executionStep.emit(f"⏩ Resuming execution at Task {self.current_task_index + 1}...")
        else:
            self.executionStep.emit("Phase 4/4: Starting execution...")
            self.current_task_index = 0 

        self.execute_next_task()

    @pyqtSlot()
    def execute_next_task(self):
        """Executes a single task, saves progress, then waits."""
        tasks = self._approved_plan.get('tasks', [])
        
        # Check completion
        if self.current_task_index >= len(tasks):
            self.executionFinished.emit("All tasks executed successfully.")
            self._clear_recovery() # Cleanup
            return

        task = tasks[self.current_task_index]
        step_num = task.get('step', self.current_task_index + 1)
        description = task.get('description', 'Unknown Task')
        files_needed = task.get('files_for_context', [])
        
        self.executionStep.emit(f"⏳ Executing Task {step_num}/{len(tasks)}: {description}")
        
        # Gather Context
        task_context = ""
        for rel_path in files_needed:
            full_path = os.path.join(self.project_dir, rel_path)
            if os.path.exists(full_path):
                try:
                    with open(full_path, 'r', encoding='utf-8') as f:
                        task_context += f"\n--- {rel_path} ---\n{f.read()}\n"
                except Exception: pass
        
        execution_prompt = f"""
        You are an expert Python developer. Execute the following task.
        
        TASK: {description}
        
        CONTEXT FILES:
        {task_context}
        
        INSTRUCTIONS:
        - Write the complete code for the file(s) mentioned in the task.
        - Use the standard format:
            ### FILE: path/to/file.py
            ```python
            ... code ...
            ```
        - If modifying an existing file, provide the FULL file content or use ### FUNCTION: name filename ...
        """
        
        try:
            response = call_gemini_api(execution_prompt, model_name="gemini-2.0-flash")
            self.subtaskFinished.emit(response)
            
            # Update Progress & Save
            self.current_task_index += 1
            self._save_recovery()
            
        except Exception as e:
            self.errorOccurred.emit(f"Failed to execute task {step_num}: {e}")

    # --- STATE MANAGEMENT ---

    def _save_recovery(self):
        """Writes current plan and progress to disk."""
        try:
            state = {
                "objective": self.user_objective,
                "plan": self._approved_plan,
                "current_index": self.current_task_index
            }
            with open(self.recovery_path, 'w', encoding='utf-8') as f:
                json.dump(state, f, indent=2)
        except Exception as e:
            print(f"Warning: Failed to save recovery file: {e}")

    def _load_recovery(self):
        """Attempts to load a saved state. Returns True if successful and matches objective."""
        if not os.path.exists(self.recovery_path):
            return False
        
        try:
            with open(self.recovery_path, 'r', encoding='utf-8') as f:
                state = json.load(f)
            
            # Only resume if the objective is roughly the same (simple check)
            if state.get("objective") == self.user_objective:
                self._approved_plan = state.get("plan")
                self.current_task_index = state.get("current_index", 0)
                return True
            else:
                return False # New objective, ignore old file
        except Exception:
            return False

    def _clear_recovery(self):
        """Deletes the recovery file upon completion."""
        if os.path.exists(self.recovery_path):
            try:
                os.remove(self.recovery_path)
            except: pass

    # --- LLM HELPERS (Unchanged) ---

    def _get_plan(self, context, objective):
        # Inject memory
        memory_context = self._get_memory_context()
        
        prompt = f"""
        You are an expert software architect. Create a step-by-step plan.
        
        PROJECT CONTEXT:
        {context}
        
        USER MEMORY & PREFERENCES:
        {memory_context}
        
        USER OBJECTIVE:
        "{objective}"
        
        REQUIREMENTS:
        - Return a SINGLE JSON object.
        - STRICTLY ADHERE to the User Preferences listed above.
        - The JSON must have a "tasks" key... (rest of prompt)
        """
        response_text = call_gemini_api(prompt, model_name="gemini-2.5-pro")
        return self._clean_and_decode_json(response_text, "Initial Planning")

    def _critique_plan(self, context, plan):
        # Inject memory so Critic can check for violations
        memory_context = self._get_memory_context()
        
        prompt = f"""
        Critique this plan based on the project context and user preferences.
        
        USER PREFERENCES:
        {memory_context}
        
        CONTEXT: 
        {context}
        
        PLAN: 
        {json.dumps(plan, indent=2)}
        
        Check if the plan violates any User Preferences or architectural patterns seen in history.
        """
        return call_gemini_api(prompt, model_name="gemini-2.5-pro")

    def _revise_plan(self, plan, critique):
        prompt = f"Revise this plan based on the critique. Return updated JSON.\nORIGINAL PLAN: {json.dumps(plan, indent=2)}\nCRITIQUE: {critique}"
        response_text = call_gemini_api(prompt, model_name="gemini-2.5-pro")
        return self._clean_and_decode_json(response_text, "Plan Revision")

    def _clean_and_decode_json(self, response_text, stage_name):
        if not response_text: raise ValueError(f"LLM returned empty response during {stage_name}.")
        clean_text = response_text.strip()
        if "```json" in clean_text: clean_text = clean_text.split("```json")[1].split("```")[0].strip()
        elif "```" in clean_text: clean_text = clean_text.split("```")[1].split("```")[0].strip()
        try: return json.loads(clean_text)
        except json.JSONDecodeError:
            match = re.search(r'\{.*\}', response_text, re.DOTALL)
            if match: return json.loads(match.group(0))
            raise ValueError(f"Failed to parse JSON in {stage_name}. Raw: {response_text[:50]}...")