from google import genai
from google.genai import types
from PyQt6.QtCore import QThread, pyqtSignal

# Use a sliding window of the last N messages
SLIDING_WINDOW_SIZE = 20

class GeminiWorker(QThread):
    chunk_received = pyqtSignal(str)
    finished = pyqtSignal()
    error_occurred = pyqtSignal(str)

    def __init__(self, api_key, model_name, history, user_input,
                 system_instruction, memory_core=None):
        super().__init__()
        self.api_key = api_key
        self.model_name = model_name
        self.history = history
        self.user_input = user_input
        self.system_instruction = system_instruction
        self.memory_core = memory_core  
        self.is_running = True

    def run(self):
        try:
            client = genai.Client(api_key=self.api_key)
            config = types.GenerateContentConfig(system_instruction=self.system_instruction)

            # --- NEW: SLIDING WINDOW LOGIC ---
            # Keep only the last N messages to prevent context bloat
            if len(self.history) > SLIDING_WINDOW_SIZE:
                history_to_send = self.history[-SLIDING_WINDOW_SIZE:]
            else:
                history_to_send = self.history
            # ---------------------------------

            gemini_history = []
            for msg in history_to_send:
                if msg['role'] == 'system':
                    continue 
                role = 'model' if msg['role'] == 'assistant' else 'user'
                gemini_history.append({'role': role, 'parts': [{'text': msg['content']}]})
            
            chat = client.chats.create(model=self.model_name, config=config, history=gemini_history)
            response = chat.send_message_stream(self.user_input)
            
            for chunk in response:
                if not self.is_running:
                    break
                if chunk.text:
                    self.chunk_received.emit(chunk.text)

        except Exception as e:
            self.error_occurred.emit(f'Gemini Error: {str(e)}')
        finally:
            self.finished.emit()

    def stop(self):
        self.is_running = False