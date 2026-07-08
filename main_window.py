import os
import json
import pyperclip
from PyQt6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QSplitter, 
                             QHBoxLayout, QPushButton, QFileDialog, QLabel, 
                             QLineEdit, QMessageBox, QTabWidget, 
                             QPlainTextEdit, QComboBox, QSizePolicy, 
                             QApplication, QInputDialog)
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from LLMDisplayWidget import LLMDisplayWidget
from agent_controller import AgentController
from google import genai
from knowledge_graph import ProjectGraph
from memory_core import MemoryCore
from git_utils import git_snapshot, git_revert_file
from analysis_utils import generate_project_audit
from web_utils import read_webpage
from file_manager import FileManager
from execution_utils import run_python_script, run_clipboard_command
from diff_viewer import DiffViewer
import requests
try:
    from code_manipulation import get_function_at_line
except ImportError:
    def get_function_at_line(c, l):
        return None

class ProjectLoader(QThread):
    """Handles slow project loading tasks in the background."""
    memory_ready = pyqtSignal(object)
    context_ready = pyqtSignal(list, int)
    graph_ready = pyqtSignal(object)
    finished_loading = pyqtSignal()
    error = pyqtSignal(str)

    def __init__(self, path):
        super().__init__()
        self.path = path

    def run(self):
        try:
            memory_core = MemoryCore(self.path)
            self.memory_ready.emit(memory_core)
            
            context_history = memory_core.get_initial_context_history()
            full_history_len = len(memory_core.episodes)
            self.context_ready.emit(context_history, full_history_len)

            project_graph = ProjectGraph()
            project_graph.build_graph(self.path)
            self.graph_ready.emit(project_graph)

            self.finished_loading.emit()

        except Exception as e:
            import traceback
            self.error.emit(f"Failed to load project: {e}\n{traceback.format_exc()}")


class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle('AI Coding Assistant')
        self.resize(1200, 800)
        self.project_dir = None
        self.memory_core = None
        self.project_graph = ProjectGraph()
        self.backend_mode = 'ollama'
        self.temporary_context_content = ''
        self.temporary_context_name = ''

        # --- NEW: API Key & Cost Estimation ---
        self.paid_api_key = ''
        self.free_api_key = ''
        self._load_api_keys() # Sets self.paid_api_key and self.free_api_key
        self.gemini_api_key = self.free_api_key if self.free_api_key else self.paid_api_key

        try:
            from cost_estimate import load_pricing
            self.pricing_data = load_pricing()
        except ImportError:
            self.pricing_data = {}
        # ------------------------------------

        self.bg_agent = genai.Client(api_key=self.gemini_api_key) if self.gemini_api_key else None

        self._setup_ui()
        self.file_manager = FileManager(self, self.tab_widget, self.lbl_current_file)
        self.controller = AgentController(project_dir=None, llm_display=self.llm_display, 
                                          file_manager=self.file_manager, api_key=self.gemini_api_key, 
                                          initial_history=[])
        self._connect_signals()
        self.loader_thread = None
        self._update_cost_estimate() # Initial cost calculation

    def _load_api_keys(self):
        """Loads paid and free API keys from environment variables or files."""
        # Paid Key
        self.paid_api_key = os.environ.get('GEMINI_API_KEY', '')
        
        # Free Key
        self.free_api_key = os.environ.get('GEMINI_API_KEY_FREE', '')
        # No file fallback for free key, assume it's env only for now.
        
        # Set GOOGLE_API_KEY env var for libraries that use it implicitly
        # Default to free key if available
        if self.free_api_key:
            os.environ['GOOGLE_API_KEY'] = self.free_api_key
        elif self.paid_api_key:
            os.environ['GOOGLE_API_KEY'] = self.paid_api_key

    def edit_aiignore(self):
        """Opens or creates the .aiignore file for the current project."""
        if not self.project_dir:
            QMessageBox.warning(self, "Error", "No project open.")
            return
            
        ignore_path = os.path.join(self.project_dir, ".aiignore")
        
        # If it doesn't exist, create it with a template
        if not os.path.exists(ignore_path):
            try:
                with open(ignore_path, 'w', encoding='utf-8') as f:
                    f.write("# .aiignore\n")
                    f.write("# Add file patterns or directory names here to hide them from the AI.\n")
                    f.write("# This affects Full Project Mode, Knowledge Graph, and Librarian Mode.\n")
                    f.write("# Examples:\n")
                    f.write("# data/\n")
                    f.write("# *.log\n")
                    f.write("# secrets.py\n")
                self.llm_display.append_text(f"**System:** Created new `.aiignore` file in {self.project_dir}")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Could not create .aiignore: {e}")
                return
        
        self.file_manager.open_file(ignore_path)

    def _setup_ui(self):
        menu_bar = self.menuBar()
        file_menu = menu_bar.addMenu('File')
        new_proj = file_menu.addAction('New Project')
        open_proj = file_menu.addAction('Open Project')
        file_menu.addSeparator()
        exit_action = file_menu.addAction('Exit')

        tools_menu = menu_bar.addMenu('Tools')
        audit_action = tools_menu.addAction('🕵️ Generate Project Audit')
        token_audit_action = tools_menu.addAction('📊 Token Usage Audit')
        ignore_action = tools_menu.addAction('🚫 Edit .aiignore (Hidden Folders)')

        new_proj.triggered.connect(self.create_new_project)
        open_proj.triggered.connect(self.open_existing_project)
        exit_action.triggered.connect(self.close)
        audit_action.triggered.connect(self.trigger_audit)
        token_audit_action.triggered.connect(self.trigger_token_audit)
        ignore_action.triggered.connect(self.edit_aiignore)

        main_widget = QWidget()
        self.setCentralWidget(main_widget)
        main_layout = QVBoxLayout()
        main_widget.setLayout(main_layout)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter = splitter
        left_pane = QWidget()
        left_pane.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        left_layout = QVBoxLayout()
        left_layout.setContentsMargins(0, 0, 0, 0)
        self.llm_display = LLMDisplayWidget()
        self.prompt_input = QPlainTextEdit()
        self.prompt_input.setPlaceholderText('Type instruction (Shift+Enter for new line)...')
        self.prompt_input.setMaximumHeight(150)
        role_layout = QHBoxLayout()
        self.lbl_role = QLabel('Persona:')
        self.combo_roles = QComboBox()
        self.btn_edit_roles = QPushButton('✏️ Edit Roles')
        self.btn_edit_roles.setFixedWidth(100)
        role_layout.addWidget(self.lbl_role)
        role_layout.addWidget(self.combo_roles)
        role_layout.addWidget(self.btn_edit_roles)
        context_layout = QHBoxLayout()
        self.btn_attach = QPushButton('📎 Attach File')
        self.btn_web = QPushButton('🌐 Read URL')
        self.lbl_context = QLabel('No context attached')
        context_layout.addWidget(self.btn_attach)
        context_layout.addWidget(self.btn_web)
        context_layout.addWidget(self.lbl_context)
        context_layout.addStretch()
        mode_layout = QHBoxLayout()
        self.lbl_mode = QLabel('Mode:')
        self.combo_mode = QComboBox()
        self.combo_mode.addItems(['Smart (Graph)', 'Smart (Librarian)', 'Full Project (Brute Force)', 'Plan, Criticize, Execute'])
        mode_layout.addWidget(self.lbl_mode)
        mode_layout.addWidget(self.combo_mode)
        self.btn_send = QPushButton('Send to AI')
        left_layout.addLayout(role_layout)
        left_layout.addWidget(self.llm_display)
        left_layout.addWidget(self.prompt_input)
        left_pane.setLayout(left_layout)
        left_layout.addLayout(context_layout)
        left_layout.addLayout(mode_layout)
        left_layout.addWidget(self.btn_send)
        right_pane = QWidget()
        right_pane.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        right_layout = QVBoxLayout()
        right_layout.setContentsMargins(0, 0, 0, 0)
        file_toolbar = QHBoxLayout()
        self.btn_new = QPushButton('New')
        self.btn_open = QPushButton('Open')
        self.btn_save = QPushButton('Save')
        self.btn_close = QPushButton('Close')
        self.lbl_current_file = QLabel('Untitled')
        self.btn_git_commit = QPushButton('💾 Snap')
        self.btn_git_revert = QPushButton('↩️ Revert')
        self.btn_git_commit.setStyleSheet('color: #005500; font-weight: bold;')
        self.btn_git_revert.setStyleSheet('color: #aa0000; font-weight: bold;')
        file_toolbar.addWidget(self.btn_new)
        file_toolbar.addWidget(self.btn_open)
        file_toolbar.addWidget(self.btn_save)
        file_toolbar.addWidget(self.btn_close)
        file_toolbar.addSpacing(20)
        file_toolbar.addWidget(self.btn_git_commit)
        file_toolbar.addWidget(self.btn_git_revert)
        file_toolbar.addWidget(self.lbl_current_file)
        file_toolbar.addStretch()
        self.tab_widget = QTabWidget()
        self.tab_widget.setTabsClosable(True)
        right_layout.addLayout(file_toolbar)
        right_layout.addWidget(self.tab_widget)
        right_pane.setLayout(right_layout)
        splitter.addWidget(left_pane)
        splitter.addWidget(right_pane)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([600, 600])
        bottom_toolbar = QHBoxLayout()
        self.lbl_model = QLabel('Model:')
        self.combo_models = QComboBox()
        self.combo_models.setMinimumWidth(200)
        self.btn_gemini = QPushButton('Switch to Gemini')
        self.btn_clipboard = QPushButton('📋 Run Clipboard')
        self.btn_clipboard.setStyleSheet('background-color: #2196F3; color: white; font-weight: bold;')
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText('🔍 Search code...')
        self.btn_run = QPushButton('▶ Run Code')
        self.btn_run.setStyleSheet('background-color: #4CAF50; color: white; font-weight: bold;')
        file_toolbar.addWidget(self.search_input)
        bottom_toolbar.addWidget(self.lbl_model)
        bottom_toolbar.addWidget(self.combo_models)
        bottom_toolbar.addWidget(self.btn_gemini)

        # --- NEW: API KEY SELECTOR & COST ESTIMATOR ---
        self.combo_api_key = QComboBox()
        self.combo_api_key.addItem("Free Key")
        self.combo_api_key.addItem("Paid Key")


        self.lbl_cost_estimate = QLabel("Est. Cost: $0.0000")
        self.lbl_cost_estimate.setToolTip("Estimated cost for the INPUT tokens of the next request.")
        self.lbl_cost_estimate.setStyleSheet("font-size: 10px; color: gray;")

        bottom_toolbar.addWidget(QLabel("API Key:"))
        bottom_toolbar.addWidget(self.combo_api_key)
        bottom_toolbar.addWidget(self.lbl_cost_estimate)
        # ---------------------------------------------

        bottom_toolbar.addStretch()
        bottom_toolbar.addWidget(self.btn_run)
        bottom_toolbar.addWidget(self.btn_clipboard)
        main_layout.addWidget(splitter)
        main_layout.addLayout(bottom_toolbar)
        self.roles_dict = self.load_roles_from_file()
        self.combo_roles.addItems(self.roles_dict.keys())
        self.refresh_models()

    def _connect_signals(self):
        try:
            self.controller.update_display.disconnect()
            self.controller.stream_chunk.disconnect()
            self.controller.stream_finished.disconnect()
            self.controller.request_input_clear.disconnect()
            self.controller.set_busy.disconnect()
        except TypeError:
            pass

        self.controller.update_display.connect(self.llm_display.append_text)
        self.controller.stream_chunk.connect(self.llm_display.append_chunk)
        self.controller.stream_finished.connect(self.llm_display.scan_content)
        self.controller.request_input_clear.connect(self.prompt_input.clear)
        self.controller.set_busy.connect(lambda busy: self.btn_send.setEnabled(not busy))

        if not hasattr(self, '_static_signals_connected'):
            self.btn_send.clicked.connect(self.start_llm_stream)
            self.llm_display.request_edit_file.connect(self.file_manager.open_file)
            self.llm_display.btn_capture.clicked.connect(self.controller._process_code_blocks)
            self.btn_new.clicked.connect(self.file_manager.new_file)
            self.btn_open.clicked.connect(self.file_manager.open_file)
            self.btn_save.clicked.connect(self.file_manager.save_file)
            self.btn_close.clicked.connect(self.file_manager.close_current_file)
            self.tab_widget.tabCloseRequested.connect(self.file_manager.close_tab)
            self.btn_git_commit.clicked.connect(lambda : git_snapshot(self, self.project_dir, self.llm_display.append_text))
            self.btn_git_revert.clicked.connect(lambda : git_revert_file(self, self.project_dir, self.tab_widget, self.file_manager.tab_dict, self.llm_display.append_text))
            self.btn_web.clicked.connect(self.trigger_web_read)
            self.btn_clipboard.clicked.connect(lambda : run_clipboard_command(self.llm_display.append_text, pyperclip.paste()))
            self.search_input.returnPressed.connect(self.execute_search)
            self.btn_run.clicked.connect(lambda : run_python_script(self, self.file_manager, self.llm_display.append_text))
            self.btn_attach.clicked.connect(self.attach_file)
            self.btn_edit_roles.clicked.connect(self.edit_roles_file)
            self.btn_gemini.clicked.connect(self.toggle_backend_mode)

            # --- NEW: Cost Estimation Connections ---
            self.prompt_input.textChanged.connect(self._update_cost_estimate)
            self.combo_mode.currentIndexChanged.connect(self._update_cost_estimate)
            self.combo_models.currentIndexChanged.connect(self._update_cost_estimate)
            self.combo_api_key.currentIndexChanged.connect(self.handle_api_key_change)
            # ----------------------------------------

            self._static_signals_connected = True

    def _get_estimated_context_tokens(self) -> (int, bool):
        """
        Estimates the number of tokens based on the current mode.
        Returns a tuple of (token_count, is_rough_estimate).
        """
        from cost_estimate import count_tokens
        from utils import get_all_project_content, get_project_tree, get_project_skeleton

        mode = self.combo_mode.currentText()
        prompt_text = self.prompt_input.toPlainText()
        total_tokens = 0
        is_rough_estimate = False

        if not self.project_dir:
            return 0, False # No project, no context tokens

        if mode == 'Full Project (Brute Force)':
            full_code = get_all_project_content(self.project_dir)
            total_tokens += count_tokens(full_code)
        
        elif mode == 'Smart (Graph)' and self.project_graph:
            # Check if model is loaded before using it
            if self.project_graph.model is not None:
                graph_context = self.project_graph.get_relevant_context(prompt_text)
                total_tokens += count_tokens(graph_context)
            else:
                # Fallback if model isn't loaded yet (e.g. at startup)
                project_tree = get_project_tree(self.project_dir)
                total_tokens += count_tokens(project_tree)
                is_rough_estimate = True

        elif mode == 'Smart (Librarian)':
            # This is a rough heuristic. The librarian looks at the skeleton to decide.
            skeleton = get_project_skeleton(self.project_dir)
            total_tokens += count_tokens(skeleton)
            is_rough_estimate = True

        elif mode == 'Plan, Criticize, Execute':
            # This mode's first step is to get the project tree.
            project_tree = get_project_tree(self.project_dir)
            total_tokens += count_tokens(project_tree)
            is_rough_estimate = True # PCE is a multi-step process

        return total_tokens, is_rough_estimate

    def _update_cost_estimate(self, *args):
        """Calculates and displays the estimated cost for the next request based on Paid Tier."""
        try:
            from cost_estimate import count_tokens
        except ImportError:
            def count_tokens(text): return len(text) // 4 if text else 0
        
        if not hasattr(self, 'pricing_data') or not self.pricing_data:
            self.lbl_cost_estimate.setText("Est. Cost: N/A")
            return

        # 1. Get Base Tokens (Prompt + Attached Context)
        prompt_tokens = count_tokens(self.prompt_input.toPlainText() or "")
        attached_ctx_tokens = count_tokens(self.temporary_context_content or "")
        
        # 2. Get Mode-Specific Context Tokens
        context_tokens, is_rough_estimate = self._get_estimated_context_tokens()
        
        total_tokens = prompt_tokens + attached_ctx_tokens + context_tokens
        
        # 3. Get Model
        model_name = self.combo_models.currentText()
        
        # We always calculate the paid tier cost unless we are using local Ollama models
        if self.backend_mode == 'ollama':
            cost = 0.0
        else:
            cost = 0.0
            models_data = self.pricing_data.get("models", {})
            target_data = None
            
            # Find the model in the JSON
            for key, data in models_data.items():
                if model_name in data.get("model_ids", []):
                    target_data = data
                    break
            
            # Fallback if we didn't find it by ID
            if not target_data and model_name in models_data:
                target_data = models_data[model_name]
                
            # Perform calculation based on the complex nested JSON structure
            if target_data:
                input_pricing = target_data.get("standard", {}).get("input", {})
                price_per_m = 0.0
                
                if isinstance(input_pricing, dict):
                    # Handle >= 200k context shifts for Pro models
                    if "under_200k" in input_pricing:
                        if total_tokens <= 200000:
                            price_per_m = input_pricing["under_200k"]
                        else:
                            price_per_m = input_pricing["over_200k"]
                    # Handle flat pricing for Flash models
                    elif "text_image_video" in input_pricing:
                        price_per_m = input_pricing["text_image_video"]
                    elif "text_image" in input_pricing:
                        price_per_m = input_pricing["text_image"]
                    elif "text" in input_pricing:
                        price_per_m = input_pricing["text"]
                elif isinstance(input_pricing, (int, float)):
                    price_per_m = float(input_pricing)
                    
                cost = (total_tokens / 1_000_000) * price_per_m

        # 4. Update Display
        prefix = "~" if is_rough_estimate else ""
        self.lbl_cost_estimate.setText(f"Est. Cost: {prefix}${cost:.4f}")

    def handle_api_key_change(self, *args):
        """Updates the active API key when the user changes the selection."""
        key_type = self.combo_api_key.currentText()
        
        new_key = ''
        if key_type == "Free Key":
            new_key = self.free_api_key
        elif key_type == "Paid Key":
            new_key = self.paid_api_key
            
        if new_key:
            self.update_api_key(new_key)
        
        # Keep updating the estimate
        self._update_cost_estimate()

    def start_llm_stream(self):
        user_text = self.prompt_input.toPlainText().strip()
        
        temporary_context = ""
        if self.temporary_context_content:
            temporary_context = f"CONTEXT FILE '{self.temporary_context_name}':\n---\n{self.temporary_context_content}\n---\n\n"
            self.temporary_context_content = ''
            self.temporary_context_name = ''
            self.lbl_context.setText('No context attached')

        if not user_text and not temporary_context:
            return
        
        if self.memory_core:
            self.llm_display.append_system_note('Classifying intent...')
            QApplication.processEvents()
            try:
                intent = self.memory_core.classify_intent(user_text)
                if intent and intent not in ['default', 'casual']:
                    best_match = ''
                    for i in range(self.combo_roles.count()):
                        role_name_from_combo = self.combo_roles.itemText(i)
                        if intent.lower() in role_name_from_combo.lower():
                            best_match = role_name_from_combo
                            break
                    if best_match and self.combo_roles.currentText() != best_match:
                        self.combo_roles.setCurrentText(best_match)
                        self.llm_display.append_system_note(f"🤖 Intent classified as **{intent}**. Switched to **'{best_match}'** persona.")
                        QApplication.processEvents()
            except Exception as e:
                self.llm_display.append_text(f"**System Error:** Intent classification failed: {e}. Proceeding with default persona.")
        
        mode = self.combo_mode.currentText()
        model_name = self.combo_models.currentText()
        role_name = self.combo_roles.currentText()
        base_prompt = self.roles_dict.get(role_name, 'You are a helpful assistant.')
        try:
            with open('tools.md', 'r') as f:
                base_prompt += '\n\n' + f.read()
        except:
            pass
        self.controller.handle_user_input(user_text, mode, model_name, base_prompt, temporary_context=temporary_context)

    def trigger_audit(self):
        generate_project_audit(self, self.project_dir, self.bg_agent, self.llm_display.append_text, self.file_manager.open_file)

    def trigger_web_read(self):
        read_webpage(self, self.llm_display.append_text, self.set_attached_context)

    def set_attached_context(self, content, name):
        self.llm_display.append_text(f'**System:** Attached `{name}` for the next prompt.')
        self.temporary_context_content = content
        self.temporary_context_name = name
        self.lbl_context.setText(f'📎 {name}')
        self._update_cost_estimate()

    def attach_file(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Context', '', 'All Files (*)')
        if path:
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    self.set_attached_context(f.read(), os.path.basename(path))
            except Exception as e:
                self.llm_display.append_text(f"**Error:** Could not read file: {e}")

    def load_roles_from_file(self):
        roles = {'Default': 'You are a helpful assistant.'}
        if not os.path.exists('roles.md'): return roles
        try:
            with open('roles.md', 'r', encoding='utf-8') as f: content = f.read()
            import re
            sections = re.split('\\n#\\s+', content)
            if sections and sections[0].strip() == '': sections.pop(0)
            for section in sections:
                if not section.strip(): continue
                lines = section.split('\n')
                title = lines[0].strip()
                body = '\n'.join(lines[1:]).strip()
                if title: roles[title] = body
        except Exception as e:
            print(f'Error loading roles: {e}')
        return roles

    def refresh_models(self):
        self.combo_models.clear()
        if self.backend_mode == 'ollama':
            try:
                res = requests.get('http://localhost:11434/api/tags', timeout=2)
                if res.status_code == 200:
                    models = [m['name'] for m in res.json().get('models', [])]
                    self.combo_models.addItems(sorted(models))
                    self.combo_models.setEnabled(True)
            except requests.exceptions.RequestException:
                self.combo_models.addItem('Ollama not available')
                self.combo_models.setEnabled(False)
        elif self.backend_mode == 'gemini':
            if not self.gemini_api_key or not self.bg_agent:
                self.combo_models.addItem('Gemini API key not set')
                self.combo_models.setEnabled(False)
                return
            try:
                gemini_models = [m.name.split('/')[-1] for m in self.bg_agent.models.list() if 'gemini' in m.name]
                self.combo_models.addItems(sorted(gemini_models))
                self.combo_models.setEnabled(True)
            except Exception as e:
                print(f'Error fetching Gemini models: {e}')
                self.combo_models.addItem('Error fetching models')
                self.combo_models.setEnabled(False)

    def toggle_backend_mode(self):
        if self.backend_mode == 'ollama':
            self.backend_mode = 'gemini'
            self.btn_gemini.setText('Switch to Ollama')
            self.lbl_model.setText('Gemini Model:')
        else:
            self.backend_mode = 'ollama'
            self.btn_gemini.setText('Switch to Gemini')
            self.lbl_model.setText('Ollama Model:')
        self.refresh_models()
        self._update_cost_estimate()

    def create_new_project(self):
        name, ok = QInputDialog.getText(self, 'New Project', 'Name:')
        if ok and name:
            path = os.path.abspath(os.path.join('projects', name))
            os.makedirs(path, exist_ok=True)
            self.open_existing_project(path)

    def open_existing_project(self, path=None):
        if not path:
            path = QFileDialog.getExistingDirectory(self, 'Open Project', 'projects')
        if not path: return

        self.project_dir = path

        # --- NEW: Ensure Archive Folder Exists ---
        archive_path = os.path.join(self.project_dir, "archive")
        if not os.path.exists(archive_path):
            try:
                os.makedirs(archive_path)
                readme_path = os.path.join(archive_path, "README.md")
                with open(readme_path, 'w') as f:
                    f.write("# Archive\n\nStore deprecated code here. This folder is ignored by the AI agent.")
                print(f"Initialized archive folder in {self.project_dir}")
            except Exception as e:
                print(f"Could not create archive folder: {e}")
        # -----------------------------------------

        self.setWindowTitle(f'AI Assistant - Loading {os.path.basename(path)}...')
        self.llm_display.text_browser.clear()
        self.llm_display.append_text(f"**System:** ⏳ Loading project '{os.path.basename(path)}'...")
        self.set_ui_busy(True)

        self.loader_thread = ProjectLoader(path)
        self.loader_thread.memory_ready.connect(self._on_memory_ready)
        self.loader_thread.context_ready.connect(self._on_context_ready)
        self.loader_thread.graph_ready.connect(self._on_graph_ready)
        self.loader_thread.error.connect(self._on_load_error)
        self.loader_thread.finished_loading.connect(self._on_load_finished)
        self.loader_thread.start()

    def _on_memory_ready(self, memory_core):
        self.memory_core = memory_core
        self.llm_display.append_text("**System:** ✅ Memory core initialized.")

    def _on_context_ready(self, context_history, full_history_len):
        self.controller = AgentController(project_dir=self.project_dir, llm_display=self.llm_display,
                                          file_manager=self.file_manager, api_key=self.gemini_api_key,
                                          initial_history=context_history)
        self._connect_signals()
        self.controller.set_memory_core(self.memory_core)
        
        display_text = f"**System:** ✅ Restored conversation history ({full_history_len} messages)."
        if full_history_len > 0 and full_history_len > len(context_history):
            display_text += ' Using saved summary.'
        self.llm_display.append_text(display_text)
        
        if full_history_len > 0 and self.memory_core:
            full_history = self.memory_core.get_full_chat_history()
            self.controller.generate_welcome_message(full_history[-4:])

    def _on_graph_ready(self, project_graph):
        self.project_graph = project_graph
        self.file_manager.set_project_graph(self.project_graph)
        self.llm_display.append_text("**System:** ✅ Project knowledge graph built.")

    def _on_load_finished(self):
        self.setWindowTitle(f'AI Assistant - {os.path.basename(self.project_dir)}')
        self.llm_display.append_text("**System:** ✨ Project ready.")
        self.file_manager.set_project_dir(self.project_dir)
        self.llm_display.set_base_directory(self.project_dir)
        self.set_ui_busy(False)
        self._update_cost_estimate()

    def _on_load_error(self, error_msg):
        self.llm_display.append_text(f"**Error:** {error_msg}")
        QMessageBox.critical(self, "Error", f"Could not load project:\n{error_msg}")
        self.set_ui_busy(False)

    def set_ui_busy(self, busy):
        self.btn_send.setEnabled(not busy)
        self.menuBar().setEnabled(not busy)
        
    def handle_docstring_request(self, line):
        if self.tab_widget.currentIndex() == -1: return
        code = self.tab_widget.currentWidget().text()
        func = get_function_at_line(code, line)
        if func:
            self.prompt_input.setPlainText(f'Add python docstrings to the `{func}` function.')
            self.start_llm_stream()

    def execute_search(self):
        term = self.search_input.text()
        if self.tab_widget.currentIndex() != -1:
            self.tab_widget.currentWidget().find_text(term)

    def edit_roles_file(self):
        self.file_manager.open_file(os.path.abspath('roles.md'))

    def update_api_key(self, new_key):
        self.gemini_api_key = new_key
        os.environ['GOOGLE_API_KEY'] = new_key # Update env var for other libraries
        self.bg_agent = genai.Client(api_key=new_key) if new_key else None
        self.controller.update_api_key(new_key)
        self.llm_display.append_system_note('API Key updated.')
        self.refresh_models()

    def trigger_token_audit(self):
        """Scans the project for token counts and displays a report."""
        from utils import get_project_token_counts
        from datetime import datetime

        if not self.project_dir:
            QMessageBox.warning(self, "Error", "No project open.")
            return

        self.llm_display.append_system_note('📊 Performing token audit...')
        QApplication.processEvents()

        try:
            token_counts = get_project_token_counts(self.project_dir)

            # Sort by count, descending
            sorted_files = sorted(token_counts.items(), key=lambda item: item[1], reverse=True)

            total_tokens = sum(token_counts.values())

            # Format the report
            report_content = [
                f"# Token Usage Audit\n",
                f"**Date:** {datetime.now().strftime('%Y-%m-%d %H:%M')}\n",
                f"**Total Project Tokens (Estimated):** {total_tokens:,}\n",
                "---",
                "## File Breakdown (Largest to Smallest)\n"
            ]

            for file_path, count in sorted_files:
                report_content.append(f"- `{file_path}`: {count:,} tokens")

            final_report = "\n".join(report_content)

            # Open in editor
            self.file_manager.open_or_update("TOKEN_AUDIT.md", final_report)
            self.llm_display.append_system_note('✅ Token audit complete. Report opened.')

        except Exception as e:
            self.llm_display.append_text(f"**Error:** Could not perform token audit: {e}")
            QMessageBox.critical(self, "Error", f"Could not perform token audit: {e}")