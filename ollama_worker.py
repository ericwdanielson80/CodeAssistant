#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Tue Dec 30 16:18:53 2025

@author: eric-danielson
"""

import json
import requests
from PyQt6.QtCore import QThread, pyqtSignal

# Constants for history management
MAX_HISTORY_MESSAGES = 15
COMPRESSION_THRESHOLD = 10 # Number of recent messages to keep un-summarized

class OllamaWorker(QThread):
    chunk_received = pyqtSignal(str)
    finished = pyqtSignal()
    error_occurred = pyqtSignal(str)

    def __init__(self, model_name, messages, memory_core=None):
        super().__init__()
        self.model_name = model_name
        self.messages = messages
        self.memory_core = memory_core # <-- NEW: MemoryCore instance
        self.is_running = True

    def run(self):
        """The main logic that runs in the background"""
        url = "http://localhost:11434/api/chat"
        
        # --- NEW: ROLLING SUMMARY LOGIC ---
        messages_to_send = self.messages
        if self.memory_core and len(self.messages) > MAX_HISTORY_MESSAGES:
            print(f"History length ({len(self.messages)}) exceeds max ({MAX_HISTORY_MESSAGES}). Compressing...")
            
            num_to_summarize = len(self.messages) - COMPRESSION_THRESHOLD
            to_summarize = self.messages[:num_to_summarize]
            to_keep = self.messages[num_to_summarize:]
            
            summary = self.memory_core.summarize_history(to_summarize)
            
            summary_message = {
                "role": "system",
                "content": f"A summary of the preceding conversation is as follows:\n{summary}"
            }
            messages_to_send = [summary_message] + to_keep
            print("History compressed successfully.")
        # --- END NEW LOGIC ---

        payload = {
            "model": self.model_name,
            "messages": messages_to_send, # <-- Use the potentially compressed history
            "stream": True
        }

        try:
            with requests.post(url, json=payload, stream=True, timeout=(3, None)) as response:
                response.raise_for_status()
                
                for line in response.iter_lines():
                    if not self.is_running: 
                        break
                    if line:
                        decoded_line = line.decode('utf-8')
                        data = json.loads(decoded_line)
                        
                        if "message" in data and "content" in data["message"]:
                            token = data["message"]["content"]
                            self.chunk_received.emit(token)
                            
                        if data.get("done", False):
                            break
                            
        except requests.exceptions.ConnectionError:
            self.error_occurred.emit("Error: Could not connect to Ollama. Is 'ollama serve' running?")
        except Exception as e:
            self.error_occurred.emit(f"Error: {str(e)}")
        finally:
            self.finished.emit()

    def stop(self):
        """Method to kill the thread if needed"""
        self.is_running = False