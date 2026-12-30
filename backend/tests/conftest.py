import os

os.environ.setdefault("GEMINI_API_KEY", "")
import pytest                                   # noqa: E402
from fastapi.testclient import TestClient       # noqa: E402

from app import config, gemini, main, memory    # noqa: E402
from tests.fake_gemini import Fake              # noqa: E402

DB = os.getenv("TEST_DATABASE_URL", "")


@pytest.fixture
def client():
    main._hits.clear()
    return TestClient(main.app)


@pytest.fixture
def ai(monkeypatch):
    fake = Fake()
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(config, "GEMINI_BASE_URL", fake.url)
    gemini._used["n"] = 0
    monkeypatch.setattr(gemini, "WAITS", [0, 0])
    yield fake
    fake.server.shutdown()


@pytest.fixture
def db(monkeypatch):
    if not DB:
        pytest.skip("TEST_DATABASE_URL is not set")
    monkeypatch.setattr(config, "DATABASE_URL", DB)
    monkeypatch.setattr(memory, "_ready", False)
    with memory._db() as c:
        c.execute("DELETE FROM corrections")
