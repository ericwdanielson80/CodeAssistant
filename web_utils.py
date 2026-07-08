import requests
from bs4 import BeautifulSoup
from PyQt6.QtWidgets import QInputDialog, QApplication

def read_webpage(parent, display_callback, set_context_callback):
    """Scrapes a webpage and attaches it as context."""
    url, ok = QInputDialog.getText(parent, "Read Webpage", "Enter URL:")
    if not ok or not url: return

    # Temporary UI update via callback if possible, or just print
    # Using parent window title or status would be ideal, but here we just process.
    QApplication.processEvents()
    
    try:
        headers = {'User-Agent': 'Mozilla/5.0'}
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.content, 'html.parser')
        for script in soup(["script", "style", "nav", "footer"]):
            script.extract()
            
        raw_text = soup.get_text()
        lines = (line.strip() for line in raw_text.splitlines())
        clean_text = '\n'.join(line for line in lines if line)
        
        page_title = soup.title.string if soup.title else "webpage_dump"
        safe_title = "".join(x for x in page_title if x.isalnum())[:20]
        filename = f"scraped_{safe_title}.txt"
        
        with open(filename, "w", encoding="utf-8") as f:
            f.write(f"Source: {url}\n\n{clean_text}")
            
        # Call the callback to update the main window state
        set_context_callback(clean_text, filename)
        
    except Exception as e:
        print(f"Error fetching URL: {e}")