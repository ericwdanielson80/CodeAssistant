import os
from PyQt6.QtWidgets import QFileDialog, QMessageBox, QTabWidget, QLabel
from editor_widget import CodeEditor

class FileManager:
    def __init__(self, parent_window, tab_widget: QTabWidget, status_label: QLabel):
        self.parent = parent_window
        self.tab_widget = tab_widget
        self.lbl_current_file = status_label
        self.tab_dict = {}
        self.project_dir = None
        self.project_graph = None

    def set_project_dir(self, path):
        self.project_dir = path

    def set_project_graph(self, graph):
        self.project_graph = graph

    def new_file(self):
        editor = CodeEditor()
        editor.request_docstring.connect(self.parent.handle_docstring_request)
        self.tab_widget.setCurrentIndex(self.tab_widget.addTab(editor, "New File"))
        self.lbl_current_file.setText("New File")

    def open_file(self, path=None):
        if not path:
            start_dir = self.project_dir or ""
            path, _ = QFileDialog.getOpenFileName(self.parent, "Open", start_dir, "Python (*.py);;All (*)")
        
        if not path: return
        
        filename = os.path.basename(path)
        for i in range(self.tab_widget.count()):
            if self.tab_widget.tabText(i) == filename and self.tab_dict.get(filename) == path:
                 self.tab_widget.setCurrentIndex(i)
                 return

        try:
            with open(path, 'r', encoding='utf-8') as f: 
                content = f.read()
            
            editor = CodeEditor()
            editor.setText(content)
            editor.request_docstring.connect(self.parent.handle_docstring_request)
            
            self.tab_widget.setCurrentIndex(self.tab_widget.addTab(editor, filename))
            self.tab_dict[filename] = path
            self.lbl_current_file.setText(path)
        except Exception as e:
            QMessageBox.critical(self.parent, "Error", f"Could not open file: {e}")

    def save_file(self):
        idx = self.tab_widget.currentIndex()
        if idx == -1: return
        
        filename = self.tab_widget.tabText(idx)
        path = self.tab_dict.get(filename)
        
        if not path:
             path, _ = QFileDialog.getSaveFileName(self.parent, "Save", "", "Python (*.py);;All (*)")
             if not path: return
             filename = os.path.basename(path)
             self.tab_widget.setTabText(idx, filename)
             self.tab_dict[filename] = path

        try:
            content = self.tab_widget.widget(idx).text()
            with open(path, 'w', encoding='utf-8') as f: 
                f.write(content)
            
            self.lbl_current_file.setText(path)
            if self.project_dir and self.project_graph:
                self.project_graph.update_file(path)
            if path.endswith("roles.md"): 
                self.parent.load_roles_from_file()
        except Exception as e:
            QMessageBox.critical(self.parent, "Error", f"Could not save file: {e}")

    def close_current_file(self):
        idx = self.tab_widget.currentIndex()
        if idx != -1: self.close_tab(idx)

    def close_tab(self, idx):
        name = self.tab_widget.tabText(idx)
        if name in self.tab_dict: del self.tab_dict[name]
        self.tab_widget.removeTab(idx)
        if self.tab_widget.count() == 0: self.lbl_current_file.setText("No File Open")

    def open_or_update(self, filename, content):
        for i in range(self.tab_widget.count()):
            if self.tab_widget.tabText(i) == filename:
                self.tab_widget.widget(i).setText(content)
                self.tab_widget.setCurrentIndex(i)
                return

        self.new_file()
        idx = self.tab_widget.currentIndex()
        self.tab_widget.setTabText(idx, filename)
        self.tab_widget.currentWidget().setText(content)
        
        if self.project_dir:
            full_path = os.path.join(self.project_dir, filename)
            self.tab_dict[filename] = full_path
            self.lbl_current_file.setText(full_path)

    def get_current_file_info(self):
        idx = self.tab_widget.currentIndex()
        if idx == -1: return None, None, None, -1
        
        filename = self.tab_widget.tabText(idx)
        path = self.tab_dict.get(filename)
        content = self.tab_widget.widget(idx).text()
        return filename, path, content, idx

    def open_at_line(self, path, line_number):
        """Opens a file and jumps to a specific line."""
        self.open_file(path)
        
        # After open_file, the new tab should be active
        idx = self.tab_widget.currentIndex()
        if idx != -1:
            # Verify we are on the correct tab before jumping
            editor = self.tab_widget.widget(idx)
            tab_path = self.tab_dict.get(self.tab_widget.tabText(idx))
            
            # This check is important in case open_file failed silently
            if tab_path == path and editor:
                # QScintilla lines are 0-indexed, tracebacks are 1-indexed
                editor.setCursorPosition(line_number - 1, 0)
                editor.ensureLineVisible(line_number - 1)