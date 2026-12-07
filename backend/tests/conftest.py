import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@pytest.fixture()
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from canon import db as dbmod

    eng = dbmod.make_engine(f"sqlite:///{tmp_path/'t.db'}")
    monkeypatch.setattr(dbmod, "engine", eng)
    dbmod.SessionLocal.configure(bind=eng)
    from canon.api import app

    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------- outside services: never live in tests

class FakeWeb:
    """Routes requests to handlers by host. Any request with no handler fails the test, so CI never goes live.

    web.add("api.openalex.org", handler) where handler(request) -> httpx.Response | dict | (status, body)
    web.calls lists every request made.
    """

    def __init__(self):
        self.handlers = {}
        self.calls = []

    def add(self, host, handler):
        self.handlers[host] = handler

    def __call__(self, request):
        import httpx

        self.calls.append(request)
        h = self.handlers.get(request.url.host)
        if h is None:
            raise AssertionError(f"unexpected live HTTP call in a test: {request.method} {request.url}")
        out = h(request)
        if isinstance(out, httpx.Response):
            return out
        if isinstance(out, tuple):
            status, body = out
            if isinstance(body, (dict, list)):
                return httpx.Response(status, json=body)
            return httpx.Response(status, content=body if isinstance(body, bytes) else str(body).encode())
        return httpx.Response(200, json=out)


@pytest.fixture(autouse=True)
def web(monkeypatch, tmp_path):
    """Every test gets a fake web and a fresh database for the HTTP cache and settings."""
    import httpx
    from canon import db as dbmod
    from canon.integrations import config, http

    for k in [k for k in os.environ if k.startswith("CANON_") or k.endswith("_API_KEY") or k.startswith("ZOTERO_")
              or k.startswith("OLLAMA") or k.startswith("GROBID")]:
        if k not in ("CANON_SAMPLE_CORPUS", "CANON_FRONTEND_DIST"):
            monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CANON_OLLAMA_AUTODETECT", "0")  # never probe a real local Ollama from tests
    eng = dbmod.make_engine(f"sqlite:///{tmp_path/'w.db'}")
    monkeypatch.setattr(dbmod, "engine", eng)
    dbmod.SessionLocal.configure(bind=eng)
    dbmod.init_db(eng)
    fake = FakeWeb()
    http.set_transport(httpx.MockTransport(fake))
    monkeypatch.setattr(http, "_sleep", lambda s: None)
    config.invalidate()
    yield fake
    http.set_transport(None)
    config.invalidate()
