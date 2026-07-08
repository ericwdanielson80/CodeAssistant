import subprocess
import os
import re
from PyQt6.QtWidgets import QMessageBox


def run_python_script(parent, file_manager, display_callback):
    """
    Runs the currently open Python file.
    Args:
        parent: The MainWindow (for popups)
        file_manager: The FileManager instance
        display_callback: Function to print output to the UI
    """
    filename, filepath, _, _ = file_manager.get_current_file_info()
    if not filename:
        QMessageBox.warning(parent, 'Warning', 'No tab selected.')
        return
    if not filepath:
        QMessageBox.warning(parent, 'Warning',
            'File not saved. Please save the file first.')
        return
    try:
        result = subprocess.run(['python', filepath], capture_output=True,
            text=True, check=True)
        output = result.stdout
        display_callback(
            f'**System:** Executed `{filepath}`\n**Output:**\n```\n{output}\n```'
            )
    except subprocess.CalledProcessError as e:
        error_output = e.stderr
        display_callback(
            f"""**System:** Error executing `{filepath}`
**Error:**
```
{error_output}
```"""
            )
        _handle_runtime_error_jump(parent, file_manager, error_output)
    except FileNotFoundError as e:
        display_callback(
            f'**System:** File not found: `{filepath}`\n**Error:**\n```\n{e}\n```'
            )


def run_clipboard_command(display_callback, clipboard_text):
    """Executes a shell command from the clipboard."""
    try:
        res = subprocess.run(clipboard_text, shell=True, capture_output=
            True, text=True)
        display_callback(
            f"""**CMD:** `{clipboard_text}`
**OUT:**
```
{res.stdout}
```
**ERR:**
```
{res.stderr}
```"""
            )
    except Exception as e:
        display_callback(
            f'**System:** Error running command\n**Error:**\n```\n{e}\n```')


def _handle_runtime_error_jump(parent, file_manager, error_output):
    """Parses stack trace and offers to jump to line."""
    matches = list(re.finditer('File "([^"]+)", line (\\d+)', error_output))
    target_file = None
    target_line = None
    project_dir = file_manager.project_dir
    if project_dir and matches:
        for match in reversed(matches):
            path_in_trace = match.group(1)
            line_num = int(match.group(2))
            abs_path_trace = os.path.abspath(path_in_trace)
            abs_project_dir = os.path.abspath(project_dir)
            if abs_path_trace.startswith(abs_project_dir):
                target_file = abs_path_trace
                target_line = line_num
                break
    if target_file:
        reply = QMessageBox.question(parent, 'Runtime Error',
            f"""Error in {os.path.basename(target_file)} at line {target_line}.
Jump there?"""
            , QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            file_manager.open_at_line(target_file, target_line)
