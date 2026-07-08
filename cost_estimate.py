import json
import os
from typing import Dict, Any

# A very basic token counter.
# ~4 characters per token is a common rule of thumb.
TOKEN_CHAR_RATIO = 4

def count_tokens(text: str) -> int:
    """Estimates the number of tokens in a string."""
    if not text:
        return 0
    return len(text) // TOKEN_CHAR_RATIO

def load_pricing(filepath: str = "pricing.json") -> Dict[str, Any]:
    """Loads pricing data from a JSON file."""
    if not os.path.exists(filepath):
        print(f"Warning: Pricing file not found at {filepath}")
        return {}
    try:
        with open(filepath, 'r') as f:
            return json.load(f)
    except json.JSONDecodeError:
        print(f"Warning: Could not decode pricing file {filepath}")
        return {}

def calculate_cost(model_name: str, num_tokens: int, pricing_data: Dict[str, Any]) -> float:
    """
    Calculates the estimated input cost for a given model and token count.
    
    Args:
        model_name (str): The API name of the model (e.g., 'gemini-1.5-pro-latest').
        num_tokens (int): The total number of input tokens.
        pricing_data (Dict): The loaded pricing information from pricing.json.

    Returns:
        float: The estimated cost in USD.
    """
    if not pricing_data:
        return 0.0

    # Find the correct model pricing, with fallbacks
    model_pricing = pricing_data.get(model_name)
    if not model_pricing:
        if 'gemini' in model_name:
            model_pricing = pricing_data.get('default_gemini', {})
        else: # Ollama or other
            model_pricing = pricing_data.get('default_ollama', {})

    if not model_pricing:
        return 0.0

    # Extract pricing details
    base_cost_per_million = model_pricing.get('input_cost_per_million_tokens', 0.0)
    tier_boundary_k = model_pricing.get('tier_boundary_k', 0)
    long_context_cost = model_pricing.get('long_context_input_cost', base_cost_per_million)

    num_tokens_k = num_tokens / 1000.0
    
    # Check if we are in the long-context tier
    if tier_boundary_k > 0 and num_tokens_k > tier_boundary_k:
        cost_per_million = long_context_cost
    else:
        cost_per_million = base_cost_per_million

    cost = (num_tokens / 1_000_000) * cost_per_million
    return cost