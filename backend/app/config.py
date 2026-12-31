"""Settings, all from environment variables. Everything has a safe default, so the example runs with no setup."""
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
SERPAPI_KEY = os.getenv("SERPAPI_KEY", "").strip()       # shop search; empty means only the example search works
SERPAPI_URL = os.getenv("SERPAPI_URL", "https://serpapi.com/search")
SEARCH_LIMIT = _int("SEARCH_LIMIT", 20)                 # shop searches a day (the free plan has 250 a month)
PUBLIC_SEARCHES = _int("PUBLIC_SEARCHES", 6)            # how many of them visitors without the code can use
DATABASE_URL = os.getenv("DATABASE_URL", "").replace("postgresql+psycopg://", "postgresql://")
UPLOAD_CODE = os.getenv("UPLOAD_CODE", "").strip()      # if set, photos need this code where the free AI plan isn't allowed
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "").strip()      # the owner page
DAILY_LIMIT = _int("DAILY_LIMIT", 60)                   # model calls a day, to stay inside the free plan
PUBLIC_PHOTOS = _int("PUBLIC_PHOTOS", 30)              # how many of them photos without the code can use
MEANING_LIMIT = _int("MEANING_LIMIT", 300)             # product searches by meaning a day
MAX_BYTES = 6 * 1024 * 1024
