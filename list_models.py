import os
from google import genai
from dotenv import load_dotenv

load_dotenv()

def list_models():
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        print("Error: GEMINI_API_KEY not found in .env file.")
        return

    client = genai.Client(api_key=api_key)
    
    print(f"{'Model Name':<40} {'Supported Methods'}")
    print("-" * 80)
    
    try:
        # The list_models method in the new SDK
        for model in client.models.list():
            # Check what's available on the model object
            methods = getattr(model, 'supported_methods', [])
            print(f"{model.name:<40} {methods}")
    except Exception as e:
        print(f"Error fetching models: {e}")

if __name__ == "__main__":
    list_models()
