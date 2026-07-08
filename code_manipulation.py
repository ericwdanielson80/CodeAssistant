import ast
import textwrap

def modify_function(source_code: str, func_name: str, new_code: str, class_name: str = None) -> str:
    """
    Finds a function or method by name and replaces it.
    If not found:
      - Global: Appends to the end of the file.
      - Class: Appends to the end of the class (if class exists).
    Preserves indentation and formatting.
    """
    import ast
    import textwrap

    try:
        tree = ast.parse(source_code)
    except SyntaxError:
        return source_code

    class FunctionLocator(ast.NodeVisitor):
        def __init__(self, target_func, target_class):
            self.target_func = target_func
            self.target_class = target_class
            self.current_class = None
            self.target_node = None

        def visit_ClassDef(self, node):
            # Push class context
            previous_class = self.current_class
            self.current_class = node.name
            self.generic_visit(node)
            # Pop class context
            self.current_class = previous_class

        def visit_FunctionDef(self, node):
            if node.name == self.target_func:
                # Match logic:
                # 1. User specified a class, and we are in that class.
                # 2. User specified NO class, and we are in NO class (global).
                if self.target_class == self.current_class:
                    self.target_node = node

            # Continue searching (in case of nested functions/classes)
            self.generic_visit(node)

        def visit_AsyncFunctionDef(self, node):
            if node.name == self.target_func:
                if self.target_class == self.current_class:
                    self.target_node = node
            self.generic_visit(node)

    locator = FunctionLocator(func_name, class_name)
    locator.visit(tree)

    # --- SCENARIO 1: REPLACEMENT (Node Found) ---
    if locator.target_node:
        node = locator.target_node

        # 1. Find start line
        start_line_idx = node.lineno - 1
        if node.decorator_list:
            start_line_idx = node.decorator_list[0].lineno - 1

        # 2. Find end line
        end_line_idx = node.end_lineno

        # 3. Capture Indentation
        lines = source_code.split('\n')
        if 0 <= start_line_idx < len(lines):
            original_line = lines[start_line_idx]
            indentation = original_line[:len(original_line) - len(original_line.lstrip())]
        else:
            indentation = ""

        # 4. Re-indent New Code
        dedented_code = textwrap.dedent(new_code)
        indented_lines = []
        for line in dedented_code.splitlines():
            if line.strip():
                indented_lines.append(indentation + line)
            else:
                indented_lines.append("")

        final_new_code = "\n".join(indented_lines)

        # 5. Splice
        prefix = lines[:start_line_idx]
        suffix = lines[end_line_idx:]

        return '\n'.join(prefix) + '\n' + final_new_code + '\n' + '\n'.join(suffix)

    # --- SCENARIO 2: INSERTION (Node Not Found) ---

    # Case A: Method insertion into Class
    if class_name:
        class ClassLocator(ast.NodeVisitor):
            def __init__(self, target_class):
                self.target_class = target_class
                self.class_node = None
            def visit_ClassDef(self, node):
                if node.name == self.target_class:
                    self.class_node = node
                self.generic_visit(node)

        class_loc = ClassLocator(class_name)
        class_loc.visit(tree)

        if class_loc.class_node:
            node = class_loc.class_node
            lines = source_code.split('\n')

            # Determine Indentation
            indent = "    " # Default
            if 0 <= node.lineno - 1 < len(lines):
                class_def_line = lines[node.lineno - 1]
                class_indent = class_def_line[:len(class_def_line) - len(class_def_line.lstrip())]
                indent = class_indent + "    "

            # Indent the new code
            indented_new_code = textwrap.indent(textwrap.dedent(new_code), indent)

            # Insert at the end of the class
            # end_lineno is 1-based, lines list is 0-based.
            # Inserting at index 'end_lineno' puts it AFTER the last line of the class.
            insert_idx = node.end_lineno
            lines.insert(insert_idx, "\n" + indented_new_code)
            return "\n".join(lines)
        else:
            # Class not found, cannot insert method.
            return source_code

    # Case B: Global Function Insertion
    else:
        # Just append to the end
        if not source_code.endswith('\n'):
            source_code += '\n'
        return source_code + "\n" + new_code + "\n"


def modify_imports(source_code: str, new_imports: str) -> str:
    """
    Removes all top-level imports from the source code and prepends the new ones.
    """
    try:
        tree = ast.parse(source_code)
    except SyntaxError:
        # If the code currently has a syntax error, be safe and just prepend
        return new_imports.strip() + "\n\n" + source_code
        
    import_lines = set()
    for node in tree.body:
        # Only target top-level imports, ignore imports inside functions/classes
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for i in range(node.lineno, node.end_lineno + 1):
                import_lines.add(i)
                
    lines = source_code.split('\n')
    
    # Filter out the old import lines (ast line numbers are 1-indexed)
    kept_lines = [line for i, line in enumerate(lines, 1) if i not in import_lines]
    
    # Combine the AI's new imports with the rest of the file
    final_code = new_imports.strip() + "\n\n" + '\n'.join(kept_lines).lstrip()
    return final_code


def get_function_at_line(source_code: str, line_number: int):
    """
    Used by your MainWindow to request docstrings for whatever function 
    the cursor is currently sitting inside.
    """
    try:
        tree = ast.parse(source_code)
    except Exception:
        return None
        
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.lineno <= line_number <= node.end_lineno:
                return node.name
                
    return None

def replace_class_with_import(source_code: str, class_name: str, import_statement: str) -> str:
    """
    Removes a class definition and replaces it (or prepends the file) with an import statement.
    Used for the 'Facade Pattern' refactoring.
    """
    import ast
    
    try:
        tree = ast.parse(source_code)
    except SyntaxError:
        return source_code

    class ClassRemover(ast.NodeTransformer):
        def __init__(self, target_class):
            self.target_class = target_class
            self.found = False

        def visit_ClassDef(self, node):
            if node.name == self.target_class:
                self.found = True
                return None # Delete the node
            return node

    remover = ClassRemover(class_name)
    new_tree = remover.visit(tree)

    if not remover.found:
        return source_code

    # Verify the import statement
    clean_import = import_statement.strip()
    
    # Re-generate code (simplistic approach via string slicing is safer to preserve formatting)
    # We locate the class in the original source to remove it exactly
    
    # 1. Locate the class lines
    lines = source_code.splitlines(keepends=True)
    class_node = None
    
    # We re-parse to get location info which might be lost in NodeTransformer
    temp_tree = ast.parse(source_code)
    for node in ast.walk(temp_tree):
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            class_node = node
            break
            
    if not class_node: return source_code
    
    # 2. Determine start/end lines (1-based)
    start = class_node.lineno - 1
    # Handle decorators
    if class_node.decorator_list:
        start = class_node.decorator_list[0].lineno - 1
        
    end = class_node.end_lineno
    
    # 3. Construct new source
    # We prepend the import at the very top of the file, or keep it if provided
    
    # Remove the class body
    new_lines = lines[:start] + lines[end:]
    
    # Check if import already exists
    content_without_class = "".join(new_lines)
    if clean_import not in content_without_class:
        # Add import at the top (after potential shebang/encoding)
        insert_idx = 0
        for i, line in enumerate(new_lines):
            if not line.startswith('#') and line.strip():
                insert_idx = i
                break
        
        new_lines.insert(insert_idx, f"{clean_import}\n")
        
    return "".join(new_lines)
