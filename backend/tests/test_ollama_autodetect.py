import io
import json

from canon import llm


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _tags(names):
    return lambda url, timeout=None: _Resp(json.dumps({"models": [{"name": n} for n in names]}).encode())


def test_picks_first_chat_model(monkeypatch):
    monkeypatch.setenv("CANON_OLLAMA_AUTODETECT", "1")
    monkeypatch.setattr(llm, "_detected", (0.0, None))
    monkeypatch.setattr("urllib.request.urlopen", _tags(["nomic-embed-text:latest", "granite4:3b"]))
    assert llm.detect_local_ollama() == "granite4:3b"
    llm.set_provider(None)
    monkeypatch.setattr(llm, "_provider", None)
    p = llm.get_provider()
    assert p.name == "ollama" and p.model == "granite4:3b"
    monkeypatch.setattr(llm, "_provider", None)


def test_no_ollama_means_no_provider(monkeypatch):
    monkeypatch.setenv("CANON_OLLAMA_AUTODETECT", "1")
    monkeypatch.setattr(llm, "_detected", (0.0, None))

    def refuse(url, timeout=None):
        raise OSError("refused")

    monkeypatch.setattr("urllib.request.urlopen", refuse)
    assert llm.detect_local_ollama() is None


def test_off_switch(monkeypatch):
    monkeypatch.setattr(llm, "_detected", (0.0, None))
    assert llm.detect_local_ollama() is None  # conftest sets CANON_OLLAMA_AUTODETECT=0
