"""Local LLM providers (Ollama, OpenAI-compatible): wire format, tokens, selection, offline."""
import json

import pytest

from canon import llm
from canon.integrations import config, registry

OLLAMA_REPLY = {"model": "llama3.1:8b", "message": {"role": "assistant", "content": '{"checks": [], "missed": []}'},
                "done": True, "prompt_eval_count": 123, "eval_count": 45}
OAI_REPLY = {"model": "qwen-local", "choices": [{"message": {"role": "assistant", "content": "hello"}}],
             "usage": {"prompt_tokens": 11, "completion_tokens": 7}}


@pytest.fixture(autouse=True)
def fresh_provider():
    llm.set_provider(None)
    yield
    llm.set_provider(None)


def test_ollama_provider_request_and_tokens(web, monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.1:8b")
    monkeypatch.setenv("OLLAMA_MODEL_BULK", "tiny:1b")
    web.add("localhost", lambda r: OLLAMA_REPLY)
    p = llm.get_provider()
    assert p.name == "ollama" and p.model == "llama3.1:8b" and p.bulk_model == "tiny:1b"
    out = p.complete("sys", "hi", bulk=True, max_tokens=50)
    assert (out.input_tokens, out.output_tokens, out.cost_usd) == (123, 45, 0.0)
    assert out.model == "tiny:1b" and out.text.startswith("{")
    req = web.calls[0]
    body = json.loads(req.content)
    assert req.url.path == "/api/chat" and str(req.url).startswith("http://localhost:11434")
    assert body["stream"] is False and body["model"] == "tiny:1b" and body["options"]["num_predict"] == 50
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert p.complete("s", "p", bulk=False).model == "llama3.1:8b"


def test_ollama_defaults_and_bulk_falls_back_to_model(monkeypatch):
    monkeypatch.setenv("OLLAMA_URL", "http://gpu-box:11434/")
    p = llm.get_provider()
    assert p.name == "ollama" and p.url == "http://gpu-box:11434"
    assert p.model == llm.OLLAMA_DEFAULT_MODEL and p.bulk_model == p.model


def test_openai_compat_provider(web, monkeypatch):
    monkeypatch.setenv("CANON_LLM_PROVIDER", "openai_compat")
    monkeypatch.setenv("OPENAI_COMPAT_URL", "http://localhost:1234/v1")
    monkeypatch.setenv("OPENAI_COMPAT_MODEL", "qwen-local")
    monkeypatch.setenv("OPENAI_COMPAT_API_KEY", "sk-local")
    web.add("localhost", lambda r: OAI_REPLY)
    p = llm.get_provider()
    out = p.complete("sys", "hi")
    assert p.name == "openai_compat" and (out.text, out.input_tokens, out.output_tokens, out.cost_usd) == ("hello", 11, 7, 0.0)
    req = web.calls[0]
    assert req.url.path == "/v1/chat/completions" and req.headers["authorization"] == "Bearer sk-local"
    assert json.loads(req.content)["model"] == "qwen-local"


def test_selection_rules(monkeypatch):
    assert llm.get_provider().name == "none"  # nothing configured
    monkeypatch.setenv("OLLAMA_MODEL", "x")
    assert llm.get_provider().name == "ollama"  # implicit, because explicitly configured
    monkeypatch.setenv("CANON_LLM_PROVIDER", "none")
    assert llm.get_provider().name == "none"
    monkeypatch.setenv("CANON_LLM_PROVIDER", "openai_compat")
    assert llm.get_provider().name == "openai_compat" and not llm.get_provider().available()
    monkeypatch.delenv("CANON_LLM_PROVIDER")
    monkeypatch.delenv("OLLAMA_MODEL")
    import sys
    import types

    fake = types.ModuleType("anthropic")
    fake.Anthropic = lambda **kw: object()
    monkeypatch.setitem(sys.modules, "anthropic", fake)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    assert llm.get_provider().name == "anthropic"  # today's behaviour is kept
    monkeypatch.setenv("OLLAMA_MODEL", "x")
    assert llm.get_provider().name == "anthropic"  # an Anthropic key still wins when nothing is chosen


def test_selection_by_saved_setting_and_rebuild_on_change():
    assert llm.get_provider().name == "none"
    config.save({"OLLAMA_MODEL": "mistral:7b"})
    p = llm.get_provider()
    assert p.name == "ollama" and p.model == "mistral:7b"
    assert llm.get_provider() is p  # unchanged settings: same object
    config.save({"OLLAMA_MODEL": "qwen3:8b"})
    assert llm.get_provider().model == "qwen3:8b"
    config.save({"CANON_LLM_PROVIDER": "none"})
    assert llm.get_provider().name == "none"


def test_set_provider_pins_until_cleared(monkeypatch):
    class Fake(llm.Provider):
        name = "fake"

    llm.set_provider(Fake())
    monkeypatch.setenv("OLLAMA_MODEL", "x")
    assert llm.get_provider().name == "fake"
    llm.set_provider(None)
    assert llm.get_provider().name == "ollama"


def test_sources_exposed_settings_and_check(web, client):
    reg = registry()
    assert reg["ollama"].local and reg["openai_compat"].local and "llm" in reg["ollama"].capabilities
    assert reg["ollama"].status() == "needs_key"
    r = client.put("/api/integrations/settings", json={"values": {"OLLAMA_URL": "http://localhost:11434",
                                                                  "OPENAI_COMPAT_URL": "http://localhost:1234/v1"}})
    assert r.status_code == 200, r.text
    web.add("localhost", lambda r: {"models": [{"name": "llama3.1:8b"}]} if r.url.path == "/api/tags"
            else {"data": [{"id": "qwen-local"}]})
    assert client.post("/api/integrations/ollama/test").json()["detail"]["models"] == ["llama3.1:8b"]
    assert client.post("/api/integrations/openai_compat/test").json()["detail"]["models"] == ["qwen-local"]


def test_extract_endpoint_with_mocked_ollama(web, client, monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.1:8b")
    web.add("localhost", lambda r: {"message": {"content": '{"checks": [], "missed": [{"person": "Hobsbawm, Eric", '
                                                  '"year": 1962, "form": "not_named", "quote": "the age of revolution"}]}'},
                                    "prompt_eval_count": 200, "eval_count": 30})
    client.post("/api/ingest/sample")
    r = client.post("/api/thinkers/2/extract", json={"use_llm": True}).json()
    assert r["method"] == "rules+llm" and r["llm_calls"] > 0 and r["cost_usd"] == 0
    runs = client.get("/api/ai/runs").json()
    assert runs[0]["provider"] == "ollama" and runs[0]["input_tokens"] == 200 and runs[0]["cost_usd"] == 0


def test_local_llm_works_offline_but_anthropic_style_remote_does_not(web, client, monkeypatch):
    monkeypatch.setenv("CANON_OFFLINE", "1")
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.1:8b")
    web.add("localhost", lambda r: OLLAMA_REPLY)
    assert llm.get_provider().complete("s", "p").input_tokens == 123
    assert registry()["ollama"].status() == "ready"
    assert registry()["openalex"].status() == "offline"


def test_anthropic_key_saved_from_settings(monkeypatch):
    import sys
    import types

    seen = {}
    fake = types.ModuleType("anthropic")
    fake.Anthropic = lambda **kw: seen.update(kw) or object()
    monkeypatch.setitem(sys.modules, "anthropic", fake)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    config.save({"ANTHROPIC_API_KEY": "sk-saved"})
    try:
        assert llm.get_provider().name == "anthropic" and seen == {"api_key": "sk-saved"}
    finally:
        config.save({"ANTHROPIC_API_KEY": None})
