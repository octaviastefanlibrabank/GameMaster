"""
Application configuration: model/API settings, chunking
and retrieval parameters, and token pricing.
"""

MODEL_NAME = "gpt-5-mini"
EMBEDDINGS_MODEL = "bge-m3:latest"
EMBEDDINGS_ENDPOINT = "http://localhost:11434/api/embed"
AZURE_ENDPOINT = "https://ai-academy-foundry.services.ai.azure.com/openai/v1"
# AZURE_ENDPOINT = "http://localhost:9999/v1"

# this key will be moved to a secure location in the future, but for now it's here for convenience
API_KEY = "1EYKyhlasi2lwmNG3QMeRhQbw9F04JRayuhEe2ve355nh9tWq2bIJQQJ99CFAC5T7U2XJ3w3AAAAACOG7vlM"

MODEL_ENDPOINT = (
    "http://localhost:11434/api/chat"
)
SYSTEM_PROMPT = ""

CHUNK_SIZE = 500
CHUNK_OVERLAP = 50

EMBEDDINGS_FILE = "embeddings.json"
SEMANTIC_SEARCH_TOP_N = 3
MIN_SIMILARITY = 0.45
INPUT_TOKEN_PRICE_PER_MILLION = 2.0
OUTPUT_TOKEN_PRICE_PER_MILLION = 10.0
