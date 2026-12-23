"""Settings and planning assumptions. The API key lives in .env, never in code."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
load_dotenv(BASE_DIR / ".env")

for _needed in ("data/knowledge", "static/index.html"):
    if not (BASE_DIR / _needed).exists():
        raise SystemExit(f"Missing '{_needed}' next to app.py. Copy the whole project, including its folders.")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
if GEMINI_API_KEY == "PASTE_YOUR_API_KEY_HERE":
    GEMINI_API_KEY = ""
MODEL_ID = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")

MAX_TOOL_ROUNDS = 5          # agent loop limit
MAX_HISTORY_MESSAGES = 16    # conversation memory window
MAX_INPUT_CHARS = 1500
RAG_TOP_K = 3
RAG_MIN_SCORE = 0.08         # TF-IDF floor; a word-coverage check in rag.py does the main relevance filtering

# Planning assumptions (labelled as assumptions whenever a tool uses them)
DEFAULT_RATE_PHP_PER_KWH = 12.0
DEFAULT_PEAK_SUN_HOURS = 4.5
DEFAULT_SOLAR_COST_PER_KW_PHP = 55000
SYSTEM_PERFORMANCE_RATIO = 0.78
EXPORT_CREDIT_RATIO = 0.5    # exported kWh credited at ~50% of retail (assumption)
