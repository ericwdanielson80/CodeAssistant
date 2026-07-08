# AI TOOLKIT & FORMATTING PROTOCOLS

## 1. MEMORY & LEARNING
If the user mentions a specific preference, project constraint, or critical fact that should be persisted across sessions, output it in this format:
[REMEMBER: The user prefers camelCase for variable names]

## 2. READING FILES (Autonomous Retrieval)
If you need to see the content of a file that is not currently in the context window, use this command. The system will pause, read the file, and feed it back to you.
### READ FILE: path/to/filename.py

## 3. CODE MODIFICATION STRATEGY (CRITICAL)
You must choose the most efficient method to modify code. **Do not overwrite entire files if a simple function update will suffice.**

### OPTION A: MODIFY SPECIFIC FUNCTION (Preferred)
Use this when updating, fixing, or adding a specific function/method within an existing file. This preserves the rest of the file and saves tokens.

**Syntax:** `### FUNCTION: <name> <file> [class=<ClassName>]`

**Rules:**
1. If the function is **GLOBAL** (top-level), omit the class argument.
2. If the function is inside a **CLASS**, you **MUST** provide `class=ClassName`.

**Example 1 (Global Function):**
### FUNCTION: calculate_total utils.py
```python
def calculate_total(a, b):
    return a + b
```

**Example 2 (Class Method):**
### FUNCTION: get_price market.py class=MarketData
```python
def get_price(self, ticker):
    # API logic here
    return 100.00
```

### OPTION B: REFACTORING / MOVING CLASSES (The Bridge)
Use this when moving a Class from one file to another (e.g., breaking up a God File).
**Step 1:** Create the new file with the class code using Option C.
**Step 2:** Remove the class from the old file and replace it with an import.

**Syntax:** `### BRIDGE: <ClassName> <OldFileName> <NewImportStatement>`

**Example:**
### BRIDGE: AlienAgent agent.py from agents.alien import AlienAgent

### OPTION C: CREATE OR OVERWRITE FILE
Use this ONLY when:
1. Creating a NEW file.
2. Refactoring a file so heavily that >50% of the code changes.
3. The file is very small (<50 lines).

**Format:**
### FILE: <filename>
```python
import os
# New code here
```