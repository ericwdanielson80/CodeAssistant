import os
import re
from PyQt6.QtCore import QObject, QThread, pyqtSignal, Qt, QMetaObject
from google import genai
from ollama_worker import OllamaWorker
from gemini_worker import GeminiWorker
from plan_execute_agent import PlanExecuteAgent
from analysis_utils import run_librarian_step
from utils import get_all_project_content, call_gemini_api, get_project_tree
from code_manipulation import modify_function, modify_imports
from backup_manager import create_rolling_backup # <-- NEW IMPORT

class WelcomeWorker(QThread):
    """Worker to generate the welcome message in the background."""
    finished = pyqtSignal(str)
    error = pyqtSignal(str)

    def __init__(self, bg_agent, history_str):
        super().__init__()
        self.bg_agent = bg_agent
        self.history_str = history_str
    
    def run(self):
        prompt = f"""
You are an assistant helping a user get back to work.
Analyze the last few messages of their previous session and provide a detailed summary to remind them what they were last working on and potential next steps.
Start your response with "Welcome back! Last time, you were...".

RECENT HISTORY:
{self.history_str}
"""
        try:
            welcome_message = call_gemini_api(prompt, model_name='gemini-2.0-flash')
            if welcome_message:
                self.finished.emit(welcome_message)
            else:
                self.error.emit("The welcome message was empty.")
        except Exception as e:
            self.error.emit(f'Could not generate welcome message: {e}')


class AgentController(QObject):
    """
    Manages the lifecycle of AI Agents, chat history, and the 
    Plan-Criticize-Execute state machine.
    """
    update_display = pyqtSignal(str, str)
    stream_chunk = pyqtSignal(str)
    stream_finished = pyqtSignal()
    request_input_clear = pyqtSignal()
    set_busy = pyqtSignal(bool)

    def __init__(self, project_dir, llm_display, file_manager, api_key, initial_history):
        super().__init__()
        self.project_dir = project_dir
        self.llm_display = llm_display
        self.file_manager = file_manager
        self.api_key = api_key
        self.memory_core = None
        self.chat_history = initial_history if initial_history is not None else []
        self.bg_agent = genai.Client(api_key=self.api_key) if self.api_key else None
        self.worker = None
        self.plan_agent = None
        self.plan_agent_thread = None
        self.awaiting_plan_approval = False
        self.awaiting_step_confirmation = False
        self.current_ai_response = ''
        self.welcome_worker = None
        
    def _process_code_blocks(self, text):
        if text is None:
            if self.llm_display and hasattr(self.llm_display, 'text_browser'):
                text = self.llm_display.text_browser.toPlainText()
            else:
                return

        # 1. Parse FILE blocks
        file_pattern = r'(?:###\s*)?FILE:\s*([^\n]+)\n+```(?:python)?\s*\n(.*?)\n```'
        for match in re.finditer(file_pattern, text, re.DOTALL | re.IGNORECASE):
            fname, code = match.group(1).strip(), match.group(2)

            if self.project_dir:
                full_path = os.path.join(self.project_dir, fname)
                # Ensure directory exists
                os.makedirs(os.path.dirname(full_path), exist_ok=True)
                
                if os.path.exists(full_path):
                    create_rolling_backup(full_path, self.project_dir)
            
            self.file_manager.open_or_update(fname, code)
            self.update_display.emit(f'**System:** 📝 Updated file `{fname}`', 'system')

        # 2. Parse FUNCTION blocks
        func_pattern = r'(?:###\s*)?FUNCTION:\s*(\w+)\s+([^\s]+)(?:\s+class=(\w+))?\n+```(?:python)?\s*\n(.*?)\n```'
        for match in re.finditer(func_pattern, text, re.DOTALL | re.IGNORECASE):
            func = match.group(1).strip()
            fname = match.group(2).strip()
            class_name = match.group(3)
            code = match.group(4)

            if self.project_dir:
                full_path = os.path.join(self.project_dir, fname)
                if os.path.exists(full_path):
                    create_rolling_backup(full_path, self.project_dir)

            found = False
            def attempt_update(current_content):
                mod = modify_function(current_content, func, code, class_name)
                return mod if mod != current_content else None

            for i in range(self.file_manager.tab_widget.count()):
                if self.file_manager.tab_widget.tabText(i) == os.path.basename(fname):
                    curr = self.file_manager.tab_widget.widget(i).text()
                    mod = attempt_update(curr)
                    if mod:
                        self.file_manager.tab_widget.widget(i).setText(mod)
                        found = True
                    break

            if not found and self.project_dir:
                full = os.path.join(self.project_dir, fname)
                if os.path.exists(full):
                    with open(full, 'r', encoding='utf-8') as f: curr = f.read()
                    mod = attempt_update(curr)
                    if mod:
                        with open(full, 'w') as f: f.write(mod)
                        found = True

            if found:
                scope = f" in class `{class_name}`" if class_name else ""
                self.update_display.emit(f'**System:** 🔧 Modified function `{func}`{scope} in `{fname}`', 'system')
            else:
                self.update_display.emit(f'**System Error:** ❌ Could not locate `{func}` in `{fname}`', 'system')

        # 3. Parse BRIDGE blocks (Refactoring Tool)
        # Syntax: ### BRIDGE: <ClassName> <FileName> <ImportStatement>
        from code_manipulation import replace_class_with_import
        bridge_pattern = r'(?:###\s*)?BRIDGE:\s*(\w+)\s+([^\s]+)\s+(.*)'
        
        for match in re.finditer(bridge_pattern, text, re.IGNORECASE):
            class_name = match.group(1).strip()
            fname = match.group(2).strip()
            import_stmt = match.group(3).strip()
            
            if self.project_dir:
                full_path = os.path.join(self.project_dir, fname)
                if os.path.exists(full_path):
                    create_rolling_backup(full_path, self.project_dir)
                    
                    # Read
                    with open(full_path, 'r', encoding='utf-8') as f: content = f.read()
                    
                    # Modify
                    new_content = replace_class_with_import(content, class_name, import_stmt)
                    
                    # Save
                    if new_content != content:
                        with open(full_path, 'w', encoding='utf-8') as f: f.write(new_content)
                        self.update_display.emit(f'**System:** 🌉 Bridged class `{class_name}` in `{fname}`', 'system')
                        
                        # Update UI if open
                        for i in range(self.file_manager.tab_widget.count()):
                            if self.file_manager.tab_widget.tabText(i) == os.path.basename(fname):
                                self.file_manager.tab_widget.widget(i).setText(new_content)
                    else:
                        self.update_display.emit(f'**System:** ⚠️ Could not bridge class `{class_name}` (not found).', 'system')

        # 4. Parse IMPORTS blocks
        import_pattern = r'(?:###\s*)?IMPORTS:\s*([^\n]+)\n+```(?:python)?\s*\n(.*?)\n```'
        for match in re.finditer(import_pattern, text, re.DOTALL | re.IGNORECASE):
            fname, code = match.group(1).strip(), match.group(2)
            
            if self.project_dir:
                full_path = os.path.join(self.project_dir, fname)
                if os.path.exists(full_path):
                    create_rolling_backup(full_path, self.project_dir)

            found = False
            for i in range(self.file_manager.tab_widget.count()):
                if self.file_manager.tab_widget.tabText(i) == os.path.basename(fname):
                    curr = self.file_manager.tab_widget.widget(i).text()
                    mod = modify_imports(curr, code)
                    if mod and mod != curr:
                        self.file_manager.tab_widget.widget(i).setText(mod)
                        found = True
                    break

            if not found and self.project_dir:
                full = os.path.join(self.project_dir, fname)
                if os.path.exists(full):
                    with open(full, 'r', encoding='utf-8') as f: curr = f.read()
                    mod = modify_imports(curr, code)
                    if mod and mod != curr:
                        with open(full, 'w') as f: f.write(mod)
                        found = True

            if found:
                self.update_display.emit(f'**System:** 📦 Updated imports in `{fname}`', 'system')

    def update_project_dir(self, path):
        self.project_dir = path

    def set_memory_core(self, memory_core):
        self.memory_core = memory_core

    def update_api_key(self, key):
        self.api_key = key
        self.bg_agent = genai.Client(api_key=key)

    def handle_user_input(self, user_text, mode, model_name, system_prompt, temporary_context=None):
        if not user_text.strip():
            if not temporary_context: return

        if self.awaiting_plan_approval:
            self._handle_plan_approval(user_text)
            return
        if self.awaiting_step_confirmation:
            self._handle_step_confirmation(user_text)
            return

        self.update_display.emit(f'**You:** {user_text}', 'user')
        self.chat_history.append({'role': 'user', 'content': user_text})
        self.request_input_clear.emit()
        self.set_busy.emit(True)

        if mode == 'Plan, Criticize, Execute':
            self._start_planner(user_text)
        else:
            self._start_standard_chat(user_text, mode, model_name, system_prompt, temporary_context)

    def _start_planner(self, user_objective):
        if not self.project_dir:
            self._report_error('Planner requires an open project.')
            return
        self.update_display.emit(f"**Planner:** 🏗️ Analyzing project: '{user_objective}'", 'system')
        self.plan_agent_thread = QThread()
        self.plan_agent = PlanExecuteAgent(self.project_dir, user_objective, self.memory_core)
        self.plan_agent.moveToThread(self.plan_agent_thread)
        self.plan_agent.planReadyForApproval.connect(self._on_plan_ready)
        self.plan_agent.executionStep.connect(lambda m: self.update_display.emit(f'**Agent:** {m}', 'system'))
        self.plan_agent.subtaskFinished.connect(self._on_subtask_finished)
        self.plan_agent.executionFinished.connect(self._on_plan_finished)
        self.plan_agent.errorOccurred.connect(self._report_error)
        self.plan_agent_thread.started.connect(self.plan_agent.run)
        self.plan_agent_thread.finished.connect(self.plan_agent_thread.deleteLater)
        self.plan_agent_thread.start()

    def _on_plan_ready(self, plan_json):
        tasks = plan_json.get('tasks', [])
        md = '### 📋 Proposed Execution Plan\n\n'
        for task in tasks:
            md += f"**{task.get('step')}. {task.get('description')}**\n"
            if task.get('files_for_context'):
                md += f"   *Reads: {', '.join(task.get('files_for_context'))}*\n"
            md += '\n'
        self.update_display.emit(md, 'system')
        self.update_display.emit("\n\n**System:** 🛑 Waiting for approval. Type **'confirm'** to execute or **'reject'** to cancel.", 'system')
        self.awaiting_plan_approval = True
        self.set_busy.emit(False)

    def _handle_plan_approval(self, user_text):
        self.update_display.emit(f'**You:** {user_text}', 'user')
        self.request_input_clear.emit()
        clean = user_text.strip().lower()
        if clean in ['confirm', 'yes', 'approve', 'go']:
            self.update_display.emit('**System:** Plan approved. Executing...', 'system')
            self.awaiting_plan_approval = False
            self.set_busy.emit(True)
            QMetaObject.invokeMethod(self.plan_agent, 'execute_approved_plan', Qt.ConnectionType.QueuedConnection)
        elif clean in ['reject', 'no', 'cancel']:
            self.update_display.emit('**System:** Plan rejected.', 'system')
            self._stop_planner()
        else:
            self.update_display.emit("**System:** Invalid input. Type 'confirm' or 'reject'.", 'system')

    def _on_subtask_finished(self, content):
        self.update_display.emit(f'**Agent Output:**\n{content}', 'system')
        self._process_memory_commands(content)
        self._process_code_blocks(content)
        self.update_display.emit("\n\n**System:** Task complete. Type **'continue'** for next task or **'stop'**.", 'system')
        self.awaiting_step_confirmation = True
        self.set_busy.emit(False)

    def _handle_step_confirmation(self, user_text):
        self.update_display.emit(f'**You:** {user_text}', 'user')
        self.request_input_clear.emit()
        clean = user_text.strip().lower()
        if clean in ['continue', 'next', 'yes', 'go']:
            self.update_display.emit('**System:** Proceeding...', 'system')
            self.awaiting_step_confirmation = False
            self.set_busy.emit(True)
            QMetaObject.invokeMethod(self.plan_agent, 'execute_next_task', Qt.ConnectionType.QueuedConnection)
        elif clean in ['stop', 'cancel']:
            self.update_display.emit('**System:** Execution stopped.', 'system')
            self._stop_planner()
        else:
            self.update_display.emit("**System:** Type 'continue' or 'stop'.", 'system')

    def _on_plan_finished(self, msg):
        self.update_display.emit(f'**Agent:** Finished: {msg}', 'system')
        self._stop_planner()

    def _stop_planner(self):
        self.awaiting_plan_approval = False
        self.awaiting_step_confirmation = False
        self.set_busy.emit(False)
        if self.plan_agent_thread:
            self.plan_agent_thread.quit()
            self.plan_agent_thread.wait()
    
    def _on_stream_chunk(self, chunk):
        self.current_ai_response += chunk
        self.stream_chunk.emit(chunk)

    def _sanitize_for_memory(self, text: str) -> str:
        code_block_pattern = r'(?:###\s*)?(?:FILE|FUNCTION|IMPORTS):\s*.*?```(?:.|\n)*?```'
        sanitized_text = re.sub(code_block_pattern, '\n[... code block removed for brevity ...]\n', text, flags=re.DOTALL | re.IGNORECASE)
        return sanitized_text.strip()

    def _on_stream_finished(self):
        ai_response = self.current_ai_response
        
        summary_match = re.search(r'\[SUMMARY:\s*(.*?)\]', ai_response, re.IGNORECASE | re.DOTALL)
        ai_summary = summary_match.group(1).strip() if summary_match else None
        
        clean_ai_response = re.sub(r'\[SUMMARY:\s*.*?\]', '', ai_response, flags=re.IGNORECASE | re.DOTALL).strip()
        
        self.chat_history.append({'role': 'assistant', 'content': clean_ai_response})
        
        if self.memory_core and len(self.chat_history) > 1:
            user_prompt = self.chat_history[-2].get('content', '')
            sanitized_response = self._sanitize_for_memory(clean_ai_response)
            self.memory_core.add_episode(user_prompt, sanitized_response, ai_summary)
        
        self._process_memory_commands(clean_ai_response)
        self._process_code_blocks(clean_ai_response)
        self.stream_finished.emit()
        self.set_busy.emit(False)

    def _process_memory_commands(self, text: str):
        if not self.memory_core: return
        remember_pattern = r'\[REMEMBER:\s*(.*?)\]'
        for match in re.finditer(remember_pattern, text, re.IGNORECASE):
            fact_to_remember = match.group(1).strip()
            if fact_to_remember:
                self.memory_core.add_fact(fact_to_remember)
                self.update_display.emit(f"**System:** 💡 Added to long-term memory: '{fact_to_remember}'", 'system')

    def _report_error(self, msg):
        self.update_display.emit(f'**Error:** {msg}', 'system')
        self.set_busy.emit(False)

    def generate_welcome_message(self, recent_history):
        if not self.bg_agent or not recent_history:
            self.update_display.emit('**System:** New session started.', 'system')
            return
        
        history_str = ''
        for msg in recent_history:
            role = 'You' if msg['role'] == 'user' else 'AI'
            content = self._sanitize_for_memory(msg['content'])
            history_str += f"{role}: {content}\n"
        
        self.welcome_worker = WelcomeWorker(self.bg_agent, history_str)
        self.welcome_worker.finished.connect(self._on_welcome_message_finished)
        self.welcome_worker.error.connect(self._report_error)
        self.welcome_worker.start()

    def _on_welcome_message_finished(self, message):
        self.update_display.emit(f'**System:** {message}', 'system')
            
    def _start_standard_chat(self, user_text, mode, model_name, base_system_prompt, temporary_context=None):
        memory_context = ''
        
        if self.memory_core:
            facts = self.memory_core.get_long_term_facts()
            episodes = self.memory_core.retrieve_relevant_episodes(user_text)
            recent_history = self.memory_core.get_recent_history_for_prompt(count=4)

            if facts or episodes or recent_history:
                memory_context += "--- MEMORY & CONTEXT ---\n"
                if facts: memory_context += facts
                if recent_history: memory_context += recent_history
                if episodes: memory_context += episodes
                memory_context += "--------------------------\n\n"

        context_header = ''
        if temporary_context:
            context_header += temporary_context
            
        if self.project_dir:
            try:
                project_tree = get_project_tree(self.project_dir)
                context_header += f'PROJECT STRUCTURE:\n{project_tree}\n\n'
            except Exception as e:
                print(f"Could not generate project tree: {e}")
            
        if (mode == 'Smart (Graph)' and self.project_dir and self.file_manager.project_graph):
            self.update_display.emit('**Graph:** 🧠 Thinking with the knowledge graph...', 'system')
            graph_context = (self.file_manager.project_graph.get_relevant_context(user_text))
            if graph_context:
                context_header += (f'PROJECT GRAPH CONTEXT:\n{graph_context}\n\n')
        elif mode == 'Full Project (Brute Force)' and self.project_dir:
            try:
                full_code = get_all_project_content(self.project_dir)
                context_header += f'PROJECT CODEBASE:\n{full_code}\n\n'
            except: pass
        elif mode == 'Smart (Librarian)' and self.project_dir and self.bg_agent:
            status_cb = lambda msg: self.update_display.emit(f'**Librarian:** {msg}', 'system')
            files = run_librarian_step(self.project_dir, user_text, self.bg_agent, status_cb)
            for p in files:
                try:
                    with open(os.path.join(self.project_dir, p), 'r') as f:
                        context_header += (f'\n### FILE: {p}\n```python\n{f.read()}\n```\n')
                except: pass
                    
        final_system_prompt = base_system_prompt + """

    *** FORMATS ***
    ### FILE: <path>
    ```python
    <code>
    ```
    ### FUNCTION: <name> <path>
    ```python
    <body>
    ```
    ### IMPORTS: <path>
    ```python
    <all_file_imports>
    ```
    
    *** CRITICAL CODE INSTRUCTIONS ***
    1. NEVER output line numbers in your code blocks. 
    2. NEVER output diff markers (+ or -) in your code blocks.
    3. NEVER nest code blocks inside numbered lists or bullet points. Always use a double newline before starting a code block.
    4. Output ONLY valid, executable Python code inside the markdown blocks.
    
    *** MEMORY INSTRUCTION ***
    At the very end of your response, you MUST include a 1-sentence summary of your technical actions or decisions, enclosed in [SUMMARY: your summary here]."""
    
        full_user_prompt = (memory_context + context_header + 'USER: ' + user_text)
        
        payload = list(self.chat_history)
        last_msg = dict(payload[-1])
        last_msg['content'] = full_user_prompt
        payload[-1] = last_msg
        
        self.current_ai_response = ''
        self.update_display.emit('**AI:** ', 'system')

        if 'gemini' in model_name.lower():
            history_payload = payload[:-1] 
            self.worker = GeminiWorker(self.api_key, model_name,
                history_payload, full_user_prompt, final_system_prompt, self.memory_core)
        else:
            self.worker = OllamaWorker(model_name, payload, self.memory_core)
            
        self.worker.chunk_received.connect(self._on_stream_chunk)
        self.worker.finished.connect(self._on_stream_finished)
        self.worker.error_occurred.connect(self._report_error)
        self.worker.start()