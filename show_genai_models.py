from google import genai

def list_models():
    # Automatically uses os.environ["GOOGLE_API_KEY"] if not passed explicitly
    client = genai.Client()
    
    print(f"{'Model Name':<30} | {'Display Name'}")
    print("-" * 60)
    
    # The modern SDK uses a pager for listing models
    for model in client.models.list():
        # Filter for just Gemini models to keep the list clean
        if "gemini" in model.name.lower():
            print(f"{model.name.split('/')[-1]:<30} | {model.display_name}")

if __name__ == "__main__":
    list_models()