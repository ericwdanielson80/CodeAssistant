import os
import json
from datetime import datetime
from PyQt6.QtWidgets import QApplication, QMessageBox
from utils import get_project_skeleton

def run_librarian_step(project_dir, user_prompt, bg_agent, display_callback):
    """Identifies relevant files using Gemini Flash."""
    if not project_dir: return []
    
    skeleton = get_project_skeleton(project_dir)
    audit_context = ""
    audit_path = os.path.join(project_dir, "PROJECT_AUDIT.md")
    
    if os.path.exists(audit_path):
        try:
            with open(audit_path, "r", encoding="utf-8") as f:
                audit_context = f.read()
        except Exception: pass

    librarian_prompt = (
        "You are a Senior Technical Librarian. "
        "Your goal is to identify which files the Engineer needs to read to fulfill the User Request.\n\n"
        f"USER REQUEST: {user_prompt}\n\n"
        "--- PROJECT INTENT (Audit Logs) ---\n"
        f"{audit_context}\n"
        "-----------------------------------\n\n"
        f"PROJECT SKELETON (File Structure):\n{skeleton}\n\n"
        "INSTRUCTIONS:\n"
        "1. Analyze the Audit to understand what files actually DO.\n"
        "2. Analyze the Skeleton to find their exact paths.\n"
        "3. Return ONLY a JSON list of relative file paths needed for the task.\n"
        "Example: [\"utils.py\", \"core/database.py\"]\n"
    )

    try:
        display_callback(f"**Librarian:** 📚 Scanning Skeleton & Audit...")
        QApplication.processEvents()
        
        response = bg_agent.models.generate_content(
            model="gemini-2.0-flash", 
            contents=librarian_prompt,
            config={'response_mime_type': 'application/json'}
        )
        
        needed_files = json.loads(response.text)
        valid_files = []
        for f_path in needed_files:
            full_path = os.path.join(project_dir, f_path)
            if os.path.exists(full_path):
                valid_files.append(f_path)
        
        if valid_files:
            display_callback(f"**Librarian:** 📂 Opening: {valid_files}")
        return valid_files

    except Exception as e:
        print(f"Librarian failed: {e}")
        return []

def generate_project_audit(parent, project_dir, bg_agent, display_callback, open_file_callback):
    """Generates a markdown audit of the project."""
    if not project_dir:
        QMessageBox.warning(parent, "Error", "No project open.")
        return

    display_callback("**System:** 🕵️ Starting Project Audit... this may take a moment.")
    QApplication.processEvents()

    audit_report = ["# Project Audit & TODOs\n"]
    audit_report.append(f"**Date:** {datetime.now().strftime('%Y-%m-%d %H:%M')}\n")
    
    for root, _, files in os.walk(project_dir):
        for file in files:
            if file.endswith(('.py', '.js', '.html', '.css', '.md')): 
                full_path = os.path.join(root, file)
                rel_path = os.path.relpath(full_path, project_dir)
                try:
                    with open(full_path, 'r', encoding='utf-8') as f:
                        content = f.read()
                    
                    prompt = (
                        f"Act as a Senior Code Reviewer. Analyze this file: '{rel_path}'\n"
                        f"CODE:\n```\n{content}\n```\n" 
                        "OUTPUT FORMAT (Markdown):\n"
                        "1. **Summary**: 1 sentence explaining the file's purpose.\n"
                        "2. **Analysis**: Brief bullet points on code quality, security, or logic issues.\n"
                        "3. **TODOs**: specific, actionable items to improve this file (start with '- [ ]').\n"
                        "If the file is perfect, simply state 'No issues found.' in Analysis."
                    )
                    response = bg_agent.models.generate_content(
                        model="gemini-2.0-flash", contents=prompt
                    )
                    audit_report.append(f"## File: `{rel_path}`")
                    audit_report.append(response.text)
                    audit_report.append("\n---\n")
                    
                    display_callback(f"Analyzed: {rel_path}")
                    QApplication.processEvents() 

                except Exception as e:
                    print(f"Failed to audit {rel_path}: {e}")

    report_path = os.path.join(project_dir, "PROJECT_AUDIT.md")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(audit_report))
        
    display_callback(f"**System:** ✅ Audit Complete! Saved to `PROJECT_AUDIT.md`.")
    open_file_callback(report_path)