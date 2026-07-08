import subprocess
from PyQt6.QtWidgets import QMessageBox, QInputDialog

def git_snapshot(parent, project_dir, display_callback):
    """Commits all changes with a timestamp."""
    if not project_dir:
        QMessageBox.warning(parent, "Error", "No project open.")
        return

    message, ok = QInputDialog.getText(parent, "Git Snapshot", "Commit Message:", text="Work in progress")
    if not ok: return

    try:
        subprocess.run(["git", "add", "."], cwd=project_dir, check=True)
        subprocess.run(["git", "commit", "-m", message], cwd=project_dir, check=True)
        display_callback(f"**System:** Git Snapshot saved: '{message}'")
    except subprocess.CalledProcessError as e:
        QMessageBox.critical(parent, "Git Error", f"Failed to commit: {e}")

def git_revert_file(parent, project_dir, tab_widget, tab_dict, display_callback):
    """Reverts the currently open file to HEAD."""
    current_index = tab_widget.currentIndex()
    if current_index == -1: return
    
    filename = tab_widget.tabText(current_index)
    filepath = tab_dict.get(filename)
    
    if not filepath: return

    confirm = QMessageBox.question(
        parent, "Confirm Revert", 
        f"Are you sure you want to revert '{filename}'?\nAll unsaved changes will be lost.",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
    )
    if confirm != QMessageBox.StandardButton.Yes: return

    try:
        subprocess.run(["git", "checkout", "HEAD", "--", filepath], cwd=project_dir, check=True)
        with open(filepath, 'r', encoding='utf-8') as f:
            content = f.read()
        tab_widget.widget(current_index).setText(content)
        display_callback(f"**System:** Reverted {filename} to last snapshot.")
    except subprocess.CalledProcessError as e:
        QMessageBox.critical(parent, "Git Error", f"Failed to revert: {e}")