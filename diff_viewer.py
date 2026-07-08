import difflib
from PyQt6.QtWidgets import QDialog, QVBoxLayout, QTextEdit, QDialogButtonBox

class DiffViewer(QDialog):
    def __init__(self, original, modified, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Review Code Changes")
        self.resize(800, 600)
        layout = QVBoxLayout()
        
        self.text_area = QTextEdit()
        self.text_area.setReadOnly(True)
        
        # Generate Diff
        diff = difflib.unified_diff(
            original.splitlines(), 
            modified.splitlines(), 
            fromfile='Original', 
            tofile='New', 
            lineterm=''
        )
        self.text_area.setPlainText("\n".join(diff))
        
        layout.addWidget(self.text_area)
        
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.setLayout(layout)