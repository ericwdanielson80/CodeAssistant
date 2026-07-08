from PyQt6.QtCore import QThread, pyqtSignal

class SummaryWorker(QThread):
    finished = pyqtSignal(str)

    def __init__(self, bg_agent, history_to_summarize):
        super().__init__()
        self.bg_agent = bg_agent 
        self.history = history_to_summarize

    def run(self):
        summary_prompt = (
            "Summarize the following conversation history concisely. "
            "Focus only on key decisions, code filenames mentioned, and user preferences. "
            f"\n\nHistory:\n{self.history}"
        )
        try:
            # Note: Ensure bg_agent is thread-safe or instantiated per thread if needed.
            # Using Gemini client here.
            response = self.bg_agent.models.generate_content(
                model='gemini-2.0-flash', contents=summary_prompt
            )
            self.finished.emit(response.text)
        except Exception as e:
            self.finished.emit(f"Summarization error: {str(e)}")