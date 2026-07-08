import ast
import os
import networkx as nx
from sentence_transformers import SentenceTransformer, util
import torch

class ProjectGraph:
    def __init__(self):
        self.graph = nx.DiGraph()
        self.project_root = None
        # Load a small, fast model optimized for code/semantic search
        self.model = None#SentenceTransformer('all-MiniLM-L6-v2') 


    def build_graph(self, root_dir):
        """Scans the project and builds the graph from scratch."""
        self.project_root = root_dir
        print(root_dir)
        self.graph.clear()

        # --- NEW: Define directories to ignore ---
        # Added 'archive' and '.backups' to the set
        ignore_dirs = {'.ai_memory', '.git', '__pycache__', 'venv', 'env', 'node_modules', 'archive', '.backups'}

        for root, dirs, files in os.walk(root_dir):
            # Modify dirs in-place to prevent os.walk from entering them
            dirs[:] = [d for d in dirs if d not in ignore_dirs and not d.startswith('.')]

            for file in files:
                if file.endswith(".py"):
                    full_path = os.path.join(root, file)
                    self._parse_file(full_path)
        print(f"Graph built: {len(self.graph.nodes)} nodes.")

    def update_file(self, file_path):
        """Updates the graph for a single file (call this on Save)."""
        # Remove existing nodes for this file to avoid duplicates
        nodes_to_remove = [n for n, d in self.graph.nodes(data=True) if d.get('file') == file_path]
        self.graph.remove_nodes_from(nodes_to_remove)
        self._parse_file(file_path)

    def _parse_file(self, file_path):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                source = f.read()
            
            tree = ast.parse(source)
            rel_path = os.path.relpath(file_path, self.project_root)

            # Map classes and functions
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    node_name = node.name
                    # Store source code in the node
                    code_segment = ast.get_source_segment(source, node)
                    
                    # 1. Embed the code snippet
                    embedding = self._get_model().encode(code_segment)
                    
                    self.graph.add_node(
                        node_name, 
                        type=type(node).__name__, 
                        code=code_segment, 
                        file=rel_path,
                        embedding=embedding
                    )
                    
                    # --- NEW LOGIC: Build Edges (Who calls whom?) ---
                    # We walk the BODY of this function to find calls
                    for child in ast.walk(node):
                        if isinstance(child, ast.Call) and isinstance(child.func, ast.Name):
                            called_func_name = child.func.id
                            # Add an edge from 'node_name' -> 'called_func_name'
                            # This lets the agent trace execution flow
                            self.graph.add_edge(node_name, called_func_name)
                    # -----------------------------------------------

        except Exception as e:
            print(f"Error parsing {file_path}: {e}")
            
    def get_relevant_context(self, user_query, top_k=3):
        """Finds nodes semantically related to the user's query + their dependencies."""
        query_embedding = self._get_model().encode(user_query)
        
        # Calculate cosine similarity with all nodes
        scores = []
        for node, data in self.graph.nodes(data=True):
            if 'embedding' in data:
                sim = util.cos_sim(query_embedding, data['embedding'])
                scores.append((sim.item(), node, data))
        
        # Sort by highest similarity
        scores.sort(key=lambda x: x[0], reverse=True)
        
        # Return top K results
        relevant_code = []
        visited_nodes = set()

        for score, node, data in scores[:top_k]:
            if node in visited_nodes: continue
            visited_nodes.add(node)

            # Add the Main Match
            relevant_code.append(f"# Match ({score:.2f}) From {data['file']}\n{data['code']}")
            
            # --- NEW LOGIC: Fetch Dependencies (Children) ---
            # If this function calls others, show them too!
            # Limit to 2 levels deep or immediate neighbors to save tokens
            for neighbor in self.graph.successors(node):
                if neighbor not in visited_nodes and neighbor in self.graph.nodes:
                    n_data = self.graph.nodes[neighbor]
                    # Ensure the neighbor has code (it might be an external lib import)
                    if 'code' in n_data:
                        relevant_code.append(f"# Dependency (called by {node}) From {n_data['file']}\n{n_data['code']}")
                        visited_nodes.add(neighbor)
            # -----------------------------------------------
            
        return "\n\n".join(relevant_code)

    def _get_model(self):
        """Loads the model only when needed."""
        if self.model is None:
            from sentence_transformers import SentenceTransformer
            self.model = SentenceTransformer('all-MiniLM-L6-v2')
        return self.model