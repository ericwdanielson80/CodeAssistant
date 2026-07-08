import os
import fnmatch
import json
from google import genai
from google.genai import types
from cost_estimate import count_tokens

def load_ignore_patterns(project_dir):
    """
    Loads default ignore patterns and appends user-defined patterns 
    from a .aiignore file in the project directory.
    """
    # System Defaults
    patterns = [
        ".git", "__pycache__", "*.pyc", "*.json", "Pipfile", 
        "Pipfile.lock", "README.md", ".gitignore", "node_modules",
        "package.json", "package-lock.json", "venv", "env", ".ai_memory",
        "archive", ".backups", ".DS_Store", "Thumbs.db"
    ]
    
    if project_dir:
        ignore_path = os.path.join(project_dir, ".aiignore")
        if os.path.exists(ignore_path):
            try:
                with open(ignore_path, 'r', encoding='utf-8') as f:
                    for line in f:
                        clean_line = line.strip()
                        # Ignore comments and empty lines
                        if clean_line and not clean_line.startswith('#'):
                            patterns.append(clean_line)
                            #print(clean_line)
            except Exception as e:
                print(f"Error reading .aiignore: {e}")
                
    return patterns

def get_all_project_content(directory, ignore_patterns=None):
    if ignore_patterns is None:
        ignore_patterns = load_ignore_patterns(directory)

    all_content = []
    for root, dirs, files in os.walk(directory):
        # Filter directories in-place to prevent traversal
        # We must check if the directory NAME matches any pattern
        dirs[:] = [d for d in dirs if not any(fnmatch.fnmatch(d, p) for p in ignore_patterns)]

        for file in files:
            if any(fnmatch.fnmatch(file, p) for p in ignore_patterns):
                continue

            file_path = os.path.join(root, file)
            relative_path = os.path.relpath(file_path, directory)
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                    all_content.append(f"--- {relative_path} ---\n{content}\n")
            except Exception as e:
                print(f"Could not read file {file_path}: {e}")

    return "\n".join(all_content)

def sanitize_and_extract_code(response_text):
    """
    Sanitizes the LLM response and extracts code blocks.
    Handles various formats like ```python, ```, etc.
    """
    if "```" in response_text:
        parts = response_text.split("```")
        code_blocks = []
        for i, part in enumerate(parts):
            if i % 2 == 1:  # Odd indices are code blocks
                # Remove potential language specifier (e.g., "python\n")
                if part.startswith("python\n"):
                    code_blocks.append(part[len("python\n"):])
                elif part.startswith("json\n"):
                    code_blocks.append(part[len("json\n"):])
                else:
                    code_blocks.append(part)
        return "\n".join(code_blocks).strip()
    return response_text.strip() # Return as is if no ``` found

def sanitize_and_extract_code_old(response_text):
    if "```python" in response_text:
        start = response_text.find("```python") + len("```python\n")
        end = response_text.rfind("```")
        return response_text[start:end].strip()
    return response_text

def get_project_tree(directory, level=0, limit=3, ignore_patterns=None):
    if ignore_patterns is None:
        ignore_patterns = load_ignore_patterns(directory)

    if level >= limit:
        return ""

    tree_str = ""
    try:
        items = sorted(os.listdir(directory))
    except PermissionError:
        return ""

    for item in items:
        path = os.path.join(directory, item)

        # Check if item should be ignored
        if any(fnmatch.fnmatch(item, p) for p in ignore_patterns):
            continue

        if os.path.isdir(path):
            tree_str += "    " * level + f"📁 {item}/\n"
            tree_str += get_project_tree(path, level + 1, limit, ignore_patterns)
        else:
            tree_str += "    " * level + f"📄 {item}\n"
    return tree_str
    
def get_project_skeleton(directory, ignore_patterns=None):
    if ignore_patterns is None:
        ignore_patterns = load_ignore_patterns(directory)

    skeleton = ""
    for root, dirs, files in os.walk(directory):
        # Filter directories
        dirs[:] = [d for d in dirs if not any(fnmatch.fnmatch(d, p) for p in ignore_patterns)]

        for file in files:
            if any(fnmatch.fnmatch(file, p) for p in ignore_patterns):
                continue

            file_path = os.path.join(root, file)
            relative_path = os.path.relpath(file_path, directory)
            skeleton += f"// File: {relative_path}\n"
            # Here you could add function signatures if you have a parser
            skeleton += "\n"

    return skeleton

def parse_and_inject_context(project_dir, file_paths):
    context_str = ""
    for file_path in file_paths:
        full_path = os.path.join(project_dir, file_path)
        if os.path.exists(full_path):
            try:
                with open(full_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                    context_str += f"--- {file_path} ---\n{content}\n\n"
            except Exception as e:
                context_str += f"--- Error reading {file_path}: {e} ---\n\n"
        else:
            context_str += f"--- File not found: {file_path} ---\n\n"
    return context_str

def call_gemini_api(prompt, model_name="gemini-2.5-pro", temperature=0.2):
    """
    Makes a non-streaming API call to a Gemini model using the new google.genai format.
    Ensures 'from google import genai' is used.

    Args:
        prompt (str): The prompt to send to the model.
        model_name (str): The name of the model to use.
        temperature (float): The generation temperature.

    Returns:
        str: The text content of the model's response, or an error message.
    """
    print(f"--- Calling Gemini API ({model_name}) ---")
    try:
        # The genai.Client() will automatically pick up the API key from 
        # GOOGLE_API_KEY or GEMINI_API_KEY environment variables.
        client = genai.Client()

        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=temperature
            )
        )
        print("--- Gemini API Call Successful ---")
        return response.text
    except Exception as e:
        error_message = f"Error calling Gemini API: {e}"
        print(error_message)
        return error_message

def get_project_token_counts(directory: str) -> dict[str, int]:
    """
    Scans a project, respects .aiignore, and returns token counts for each file.
    """
    if not directory or not os.path.isdir(directory):
        return {}

    ignore_patterns = load_ignore_patterns(directory)
    token_counts = {}

    for root, dirs, files in os.walk(directory):
        # Filter directories in-place
        dirs[:] = [d for d in dirs if not any(fnmatch.fnmatch(d, p) for p in ignore_patterns)]

        for file in files:
            if any(fnmatch.fnmatch(file, p) for p in ignore_patterns):
                continue

            file_path = os.path.join(root, file)
            relative_path = os.path.relpath(file_path, directory)
            try:
                with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                    content = f.read()
                    token_counts[relative_path] = count_tokens(content)
            except Exception:
                # Could be a binary file, etc.
                token_counts[relative_path] = 0
    
    return token_counts
