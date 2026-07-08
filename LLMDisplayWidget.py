from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, 
                             QLineEdit, QPushButton, QTextBrowser, QComboBox, QMessageBox)
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtGui import QTextCursor, QTextBlockFormat # <-- NEW IMPORT
import re
import os

class LLMDisplayWidget(QWidget):
    request_edit_file = pyqtSignal(str)
    
    def __init__(self):
        super().__init__()
        self.base_save_dir = os.getcwd()
        
        # --- Layouts ---
        layout = QVBoxLayout()
        toolbar_layout = QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        
        # --- Components ---
        self.parser_selector = QComboBox()
        self.parser_selector.setToolTip("Select capture pattern")
        self.parser_selector.setMinimumWidth(150)
        
        self.btn_edit_parsers = QPushButton("⚙️") 
        self.btn_edit_parsers.setFixedWidth(30)
        self.btn_edit_parsers.setToolTip("Edit Parsers")

        self.parsers_dict = self.load_parsers_from_file()
        self.parser_selector.addItems(self.parsers_dict.keys())
        
        self.lbl_filename = QLabel("Filename:")
        self.txt_filename = QLineEdit()
        self.txt_filename.setPlaceholderText("e.g. main.py")
        
        self.btn_write = QPushButton("Write to File")
        self.btn_write.setEnabled(False)
        
        self.btn_capture = QPushButton("Capture Code")
        self.btn_capture.setEnabled(True)
        
        self.text_browser = QTextBrowser()
        self.text_browser.setOpenExternalLinks(True)
        
        # --- Assembly ---
        toolbar_layout.addWidget(self.parser_selector)
        toolbar_layout.addWidget(self.btn_edit_parsers)
        toolbar_layout.addWidget(self.lbl_filename)
        toolbar_layout.addWidget(self.txt_filename)
        toolbar_layout.addWidget(self.btn_write)
        
        layout.addLayout(toolbar_layout)
        layout.addWidget(self.text_browser)
        self.setLayout(layout)
        
        self.captured_code = None 
        
        # --- Connections ---
        self.text_browser.selectionChanged.connect(self.check_selection)
        self.parser_selector.currentTextChanged.connect(self.scan_content)
        self.btn_edit_parsers.clicked.connect(self.trigger_edit)
        self.btn_write.clicked.connect(self.save_file)

    # --- NEW: Non-destructive Text Methods ---

    def append_text(self, text):
        """Appends a new block of Markdown text safely using QTextCursor."""
        cursor = self.text_browser.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        
        # --- THE FIX: Force cursor to break out of HTML lists ---
        if not self.text_browser.document().isEmpty():
            clean_format = QTextBlockFormat()
            cursor.insertBlock(clean_format)
            cursor.insertBlock(clean_format) # Double block for visual spacing
        # --------------------------------------------------------
            
        cursor.insertText(text)
        
        # Scroll to bottom
        self.text_browser.setTextCursor(cursor)
        self.text_browser.ensureCursorVisible()
        
        self.scan_content()

    def append_chunk(self, text):
        """Appends raw text to the end using QTextCursor."""
        cursor = self.text_browser.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(text)
        
        # Scroll to bottom
        self.text_browser.setTextCursor(cursor)
        self.text_browser.ensureCursorVisible()

    def update_llm_text(self, text):
        """Legacy compatibility wrapper."""
        self.append_text(text)
    
    # -----------------------------------------

    def trigger_edit(self):
        self.request_edit_file.emit("parsers.md")

    def load_parsers_from_file(self):
        parsers = {}
        current_name = None
        current_pattern = []
        try:
            with open("parsers.md", "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("# "):
                        if current_name:
                            parsers[current_name] = "".join(current_pattern).strip()
                        current_name = line[2:].strip()
                        current_pattern = []
                    else:
                        current_pattern.append(line)
                if current_name:
                    parsers[current_name] = "".join(current_pattern).strip()
        except FileNotFoundError:
            return {
                "Markdown": r"```(?:\w+)?\s+(.*?)```",
                "XML": r"<write_file>(.*?)</write_file>"
            }
        return parsers

    def scan_content(self):
        content = self.text_browser.toPlainText()
        method_name = self.parser_selector.currentText()
        pattern = self.parsers_dict.get(method_name)
        
        if pattern:
            try:
                matches = re.findall(pattern, content, re.DOTALL)
                if matches:
                    last_match = matches[-1]
                    
                    if isinstance(last_match, tuple):
                        self.captured_code = last_match[-1].strip()
                    else:
                        self.captured_code = last_match.strip()
                        
                    self.btn_write.setEnabled(True)
                    self.txt_filename.setEnabled(True)
                    return 
            except re.error:
                print(f"Invalid Regex in parsers.md for {method_name}")

        self.captured_code = None
        self.btn_write.setEnabled(False)
        
    def reload_parsers(self):
        self.parsers_dict = self.load_parsers_from_file()
        current = self.parser_selector.currentText()
        self.parser_selector.clear()
        self.parser_selector.addItems(self.parsers_dict.keys())
        if current in self.parsers_dict:
            self.parser_selector.setCurrentText(current)

    def check_selection(self):
        cursor = self.text_browser.textCursor()
        if cursor.hasSelection():
            raw_selection = cursor.selectedText()
            self.captured_code = raw_selection.replace('\u2029', '\n')
            self.btn_write.setEnabled(True)
        elif self.captured_code is None:
            self.btn_write.setEnabled(False)

    def save_file(self):
        filename = self.txt_filename.text()
        if not filename: return 
        
        full_path = os.path.join(self.base_save_dir, filename)
        try:
            with open(full_path, 'w', encoding='utf-8') as f:
                f.write(self.captured_code)
            QMessageBox.information(self, "Saved", f"Saved to project:\n{full_path}")
        except Exception as e:
            print(f"Error saving: {e}")
            
    def set_base_directory(self, path):
        self.base_save_dir = path
        
    def append_system_note(self, note_text):
        # --- THE FIX: Cleanly append system notes ---
        cursor = self.text_browser.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        
        clean_format = QTextBlockFormat()
        cursor.insertBlock(clean_format)
        
        cursor.insertHtml(f"<i style='color: gray;'>{note_text}</i>")
        
        self.text_browser.setTextCursor(cursor)
        self.text_browser.ensureCursorVisible()