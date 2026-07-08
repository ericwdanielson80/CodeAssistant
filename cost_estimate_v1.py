import os
from pypdf import PdfReader

# --- CONFIGURATION ---
TARGET_DIR = os.getcwd()#"./my_project"  # Path to your codebase or biotech papers
EXCLUDE_DIRS = {'.git','.backups', 'venv', '__pycache__', 'node_modules', '.ipynb_checkpoints','archive','.ai_memory','forensics_report'}
FILE_EXTENSIONS = {'.txt', '.py', '.pdf', '.md', '.csv', '.json'}

# 2026 Pricing (per 1M tokens) - Tiered based on 200k context limit
PRICING = {
    "Gemini 3 Pro": {"in": (2.00, 4.00), "out": (12.00, 18.00)},
    "Gemini 2.5 Pro": {"in": (1.25, 2.50), "out": (10.00, 15.00)},
    "Gemini 3 Flash": {"in": (0.50, 0.50), "out": (3.00, 3.00)},
    "Gemini 3.1 Flash-Lite": {"in": (0.25, 0.25), "out": (1.50, 1.50)},
}

def count_tokens_local(text):
    """Estimation: ~4 characters per token."""
    return len(text) // 4

def get_file_content(file_path):
    ext = os.path.splitext(file_path)[1].lower()
    try:
        if ext in ['.pdf']:
            reader = PdfReader(file_path)
            return " ".join([page.extract_text() for page in reader.pages if page.extract_text()])
        else:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                return f.read()
    except Exception:
        return ""

def scan_directory(path):
    total_tokens = 0
    hogs = []

    for root, dirs, files in os.walk(path, topdown=True):
        # Prune excluded directories IN-PLACE
        dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
        
        for file in files:
            if any(file.endswith(ext) for ext in FILE_EXTENSIONS):
                full_path = os.path.join(root, file)
                content = get_file_content(full_path)
                tokens = count_tokens_local(content)
                
                if tokens > 0:
                    total_tokens += tokens
                    # Track files larger than 50k tokens (likely bill-killers)
                    if tokens > 50000:
                        hogs.append((file, tokens))
    
    return total_tokens, hogs

def display_report(total_tokens, hogs):
    print(f"\n{'='*50}")
    print(f"📊 TOKEN AUDIT FOR: {TARGET_DIR}")
    print(f"TOTAL ESTIMATED TOKENS: {total_tokens:,}")
    print(f"{'='*50}\n")

    if hogs:
        print("🚨 TOKEN HOGS (>50k tokens):")
        for name, count in sorted(hogs, key=lambda x: x[1], reverse=True):
            print(f"  - {name}: {count:,} tokens")
        print("-" * 50)

    print(f"{'Model':<20} | {'Context Tier':<15} | {'Est. Cost (Input)'}")
    print("-" * 55)
    
    for model, rates in PRICING.items():
        is_long = total_tokens > 200000
        price = rates["in"][1] if is_long else rates["in"][0]
        tier_label = "Long (>200k)" if is_long else "Standard"
        
        # Flash models usually don't have the 200k penalty, handle that here:
        if "Flash" in model:
            price = rates["in"][0]
            tier_label = "Flat Rate"

        cost = (total_tokens / 1_000_000) * price
        print(f"{model:<20} | {tier_label:<15} | ${cost:>10.2f}")

if __name__ == "__main__":
    if os.path.exists(TARGET_DIR):
        tokens, big_files = scan_directory(TARGET_DIR)
        display_report(tokens, big_files)
    else:
        print(f"Error: Path '{TARGET_DIR}' not found.")