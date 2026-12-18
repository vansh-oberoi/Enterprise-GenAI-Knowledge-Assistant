import os
from dotenv import load_dotenv

load_dotenv()
CHROMA_DIR = os.getenv('CHROMA_DIR', './chroma_db')
EMBEDDING_MODEL = os.getenv('EMBEDDING_MODEL', 'sentence-transformers/all-MiniLM-L6-v2')
CHUNK_SIZE = int(os.getenv('CHUNK_SIZE', '900'))
CHUNK_OVERLAP = int(os.getenv('CHUNK_OVERLAP', '150'))
TOP_K = int(os.getenv('TOP_K', '5'))

# Ollama runs locally and exposes an OpenAI-compatible API. Non-empty .env
# values override these defaults; blank values fall back to local Ollama.
LLM_BASE_URL = os.getenv('LLM_BASE_URL', '').strip() or 'http://localhost:11434/v1'
LLM_API_KEY = os.getenv('LLM_API_KEY', '').strip() or 'ollama'
LLM_MODEL = os.getenv('LLM_MODEL', '').strip() or 'qwen2.5:3b'
LOG_LEVEL = os.getenv('LOG_LEVEL', 'INFO')

# Semantic RAG is the default. Explicit offline modes are useful for
# deterministic integration tests and demonstrations without model downloads.
RETRIEVAL_BACKEND = os.getenv('RETRIEVAL_BACKEND', 'chroma').strip().lower()
GENERATION_MODE = os.getenv('GENERATION_MODE', 'llm').strip().lower()
MAX_DISTANCE = float(os.getenv('MAX_DISTANCE', '0.80' if RETRIEVAL_BACKEND == 'chroma' else '0.82'))
MAX_OUTPUT_TOKENS = int(os.getenv('MAX_OUTPUT_TOKENS', '512'))
CONTEXT_CHAR_LIMIT = int(os.getenv('CONTEXT_CHAR_LIMIT', '12000'))
LLM_TIMEOUT_SECONDS = float(os.getenv('LLM_TIMEOUT_SECONDS', '60'))
API_TOKEN = os.getenv('API_TOKEN', '').strip()

if RETRIEVAL_BACKEND not in {'chroma', 'sqlite-hash'}:
    raise ValueError('RETRIEVAL_BACKEND must be chroma or sqlite-hash')
if GENERATION_MODE not in {'llm', 'extractive'}:
    raise ValueError('GENERATION_MODE must be llm or extractive')
if not 0 <= MAX_DISTANCE <= 2:
    raise ValueError('MAX_DISTANCE must be between 0 and 2')
if MAX_OUTPUT_TOKENS < 1 or CONTEXT_CHAR_LIMIT < 100 or LLM_TIMEOUT_SECONDS <= 0:
    raise ValueError('Invalid generation limits')
GENERATION_TOP_K = int(os.getenv('GENERATION_TOP_K', '3'))
ENABLE_EXTRACTIVE_FALLBACK = os.getenv('ENABLE_EXTRACTIVE_FALLBACK', 'true').lower() in {'1','true','yes'}
if not 1 <= GENERATION_TOP_K <= 10:
    raise ValueError('GENERATION_TOP_K must be between 1 and 10')

# The governed pilot is opt-in. Legacy local/demo mode stays compatible.
WORKSPACE_POLICY_FILE = os.getenv("WORKSPACE_POLICY_FILE", "").strip()
