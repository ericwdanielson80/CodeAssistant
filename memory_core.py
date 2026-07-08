import os
import json
import numpy as np
import requests
from sentence_transformers import SentenceTransformer, util
from datetime import datetime
import re

class MemoryCore:
    def __init__(self, project_dir: str, model_name: str='all-MiniLM-L6-v2'):
        self.project_dir = project_dir
        
        # Create a hidden subdirectory for memory files
        self.memory_dir = os.path.join(project_dir, '.ai_memory')
        os.makedirs(self.memory_dir, exist_ok=True)
        
        self.memory_file = os.path.join(self.memory_dir, 'episodic_memory.json')
        self.facts_file = os.path.join(self.memory_dir, 'long_term_facts.json')
        
        self.model = SentenceTransformer(model_name)
        self.episodes = []
        self.facts = []
        
        # Increased capacity since we no longer compress into a single string
        self.max_episodes = 100 
        self.load_memory()

    def _sanitize_text(self, text: str) -> str:
        """Strips all markdown code blocks to keep memory lean and focused on narrative."""
        if not text:
            return ""
        sanitized = re.sub(r'```(?:.|\n)*?```', '\n[... code block removed ...]\n', text)
        sanitized = re.sub(r'(?:###\s*)?(?:FILE|FUNCTION|IMPORTS):\s*.*?\n', '', sanitized)
        return sanitized.strip()

    def _generate_fallback_summary(self, text: str) -> str:
        """Fallback if the AI forgets the [SUMMARY] tag. Extracts intro and conclusion."""
        paragraphs = [p.strip() for p in text.split('\n\n') if p.strip()]
        if not paragraphs:
            return "No summary available."
            
        if len(paragraphs) == 1:
            p = paragraphs[0]
            return p[:250] + "..." if len(p) > 250 else p
            
        first_p = paragraphs[0]
        last_p = paragraphs[-1]
        
        if len(first_p) > 150: first_p = first_p[:150] + "..."
        if len(last_p) > 150: last_p = last_p[:150] + "..."
        
        return f"{first_p}\n... [detailed explanation omitted] ...\n{last_p}"

    def load_memory(self):
        if os.path.exists(self.memory_file):
            try:
                with open(self.memory_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.episodes = data
                    for ep in self.episodes:
                        ep['vector'] = np.array(ep['vector'], dtype=np.float32)
            except (json.JSONDecodeError, TypeError) as e:
                print(f'Warning: Could not load episodic memory. Error: {e}')
                self.episodes = []
                
        if os.path.exists(self.facts_file):
            try:
                with open(self.facts_file, 'r', encoding='utf-8') as f:
                    self.facts = json.load(f)
            except (json.JSONDecodeError, TypeError) as e:
                print(f'Warning: Could not load facts. Error: {e}')
                self.facts = []

    def save_memory(self):
        serializable_episodes = []
        for ep in self.episodes:
            item = ep.copy()
            if isinstance(item.get('vector'), np.ndarray):
                item['vector'] = item['vector'].tolist()
            serializable_episodes.append(item)
        try:
            with open(self.memory_file, 'w', encoding='utf-8') as f:
                json.dump(serializable_episodes, f, indent=2)
            with open(self.facts_file, 'w', encoding='utf-8') as f:
                json.dump(self.facts, f, indent=2)
        except Exception as e:
            print(f'Error saving memory files: {e}')

    def add_episode(self, user_text: str, ai_text: str, ai_summary: str = None):
        """Adds a conversation turn with an intelligent summary."""
        clean_user = self._sanitize_text(user_text)
        clean_ai = self._sanitize_text(ai_text)
        
        final_summary = ai_summary if ai_summary else self._generate_fallback_summary(clean_ai)
        
        combined_text = f'User Request: {clean_user}\n\nAI Response: {clean_ai}'
        embedding = self.model.encode(combined_text)
        
        episode = {
            'vector': embedding, 
            'user': clean_user, 
            'ai': clean_ai,
            'summary': final_summary, 
            'timestamp': datetime.now().isoformat()
        }
        
        self.episodes.append(episode)
        
        if len(self.episodes) > self.max_episodes:
            self.episodes = self.episodes[-self.max_episodes:]
                
        self.save_memory()

    def get_initial_context_history(self) -> list[dict[str, str]]:
        context_history = []
        # Return the last few messages to populate the UI chat history upon opening
        recent_episodes = self.episodes[-5:] if len(self.episodes) > 5 else self.episodes
        for ep in recent_episodes:
            context_history.append({'role': 'user', 'content': ep['user']})
            context_history.append({'role': 'assistant', 'content': ep.get('summary', ep['ai'])})
        return context_history

    def get_full_chat_history(self) -> list[dict[str, str]]:
        chat_history = []
        for ep in self.episodes:
            chat_history.append({'role': 'user', 'content': ep['user']})
            chat_history.append({'role': 'assistant', 'content': ep.get('summary', ep['ai'])})
        return chat_history

    def retrieve_relevant_episodes(self, query: str, top_k: int=2) -> str:
        if not self.episodes:
            return ''
        query_vector = self.model.encode(query)
        scores = []
        for ep in self.episodes:
            if 'vector' in ep and isinstance(ep['vector'], np.ndarray):
                sim = util.cos_sim(query_vector, ep['vector']).item()
                scores.append((sim, ep))
        scores.sort(key=lambda x: x[0], reverse=True)
        context_str = ''
        found = False
        for score, ep in scores[:top_k]:
            if score > 0.4:
                found = True
                ai_response = ep.get('summary', ep.get('ai', '')[:200] + '... (truncated)')
                context_str += f"--- PAST RELEVANT CONVERSATION ({ep.get('timestamp', '...')[:10]}) ---\nUser: {ep['user']}\nAI: {ai_response}\n\n"
        if found:
            return context_str
        return ''

    def get_recent_history_for_prompt(self, count: int=4) -> str:
        if not self.episodes:
            return ''
        recent_episodes = self.episodes[-count:]
        history_str = ''
        for ep in recent_episodes:
            ai_response = ep.get('summary', ep.get('ai', '')[:300] + '... (truncated)')
            history_str += f"User: {ep['user']}\nAI: {ai_response}\n\n"
        if history_str:
            return f"--- RECENT CONVERSATION HISTORY ---\n{history_str.strip()}\n---------------------------------\n\n"
        return ''

    def add_fact(self, fact_text: str):
        if fact_text not in self.facts:
            self.facts.append(fact_text)
            self.save_memory()

    def get_long_term_facts(self) -> str:
        if not self.facts:
            return ''
        return 'LONG TERM MEMORY / USER PREFERENCES:\n' + '\n'.join([f'- {f}' for f in self.facts]) + '\n\n'

    def classify_intent(self, user_input: str) -> str:
        roles_file_path = 'roles.md'
        if not os.path.exists(roles_file_path): return 'default'
        try:
            with open(roles_file_path, 'r', encoding='utf-8') as f:
                content = f.read()
            role_sections = re.split(r'\n#\s+', '\n' + content.strip())
            prompt_categories, valid_roles = [], []
            for section in role_sections:
                if not section.strip(): continue
                lines = section.strip().split('\n')
                if len(lines) >= 2:
                    prompt_categories.append(f'- "{lines[0].strip().lower()}": {lines[1].strip()}')
                    valid_roles.append(lines[0].strip().lower())
            if not prompt_categories: return 'default'
            categories_str = '\n'.join(prompt_categories)
            prompt = f"Classify the user input into ONE of these categories based on descriptions:\n\nCategories:\n{categories_str}\n\nUser Input: \"{user_input}\"\n\nReturn ONLY the quoted category name."
            response = requests.post('http://localhost:11434/api/generate', json={'model': 'qwen2.5-coder:7b', 'prompt': prompt, 'stream': False}, timeout=60)
            response.raise_for_status()
            category = response.json().get('response', '').strip().lower().replace('"', '').replace("'", '')
            for role in valid_roles:
                if role in category: return role
            return 'default'
        except Exception as e:
            print(f'Intent classification failed: {e}')
            return 'default' # Failsafe return
