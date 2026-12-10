import pytest

from app.core.config import settings


@pytest.fixture(autouse=True)
def _no_openai_key(monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", None)
