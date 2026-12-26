"""Settings, all from environment variables. Everything has a safe default, so the examples run with no setup."""
import os


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, "") or default)
    except ValueError:
        return default


GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_EMBED_MODEL = os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001")
GEMINI_BASE_URL = os.getenv("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta")
DATABASE_URL = os.getenv("DATABASE_URL", "").replace("postgresql+psycopg://", "postgresql://")
UPLOAD_CODE = os.getenv("UPLOAD_CODE", "").strip()      # if set, uploads need this code (examples never do)
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "").strip()      # needed to approve corrections
DAILY_LIMIT = _int("DAILY_LIMIT", 60)                   # model calls a day, to stay inside the free plan
MAX_FILES, MAX_BYTES, MAX_SIDE = 3, 6 * 1024 * 1024, 2600
