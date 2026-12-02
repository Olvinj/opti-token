import os, sys
import pytest
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from app import main
from app.main import optimize_text, count_tokens, cache_key

def test_optimizer_removes_polite_filler():
    original="Hola, necesito que me expliques qué es la inteligencia artificial, por favor."
    optimized=optimize_text(original)
    assert "por favor" not in optimized.lower()
    assert count_tokens(optimized) < count_tokens(original)

def test_cache_key_is_normalized():
    assert cache_key("Hola   mundo",None,"m") == cache_key("hola mundo",None,"m")
    assert cache_key("hola mundo",None,"m") != cache_key("hola mundo","system","m")

def test_auth_allows_use_without_provider_configured(monkeypatch):
    monkeypatch.setattr(main, "API_KEY", "app-secret")
    monkeypatch.setattr(main, "PROVIDER_KEY", "")
    main.auth(None)

def test_auth_requires_app_key_when_provider_is_configured(monkeypatch):
    monkeypatch.setattr(main, "API_KEY", "app-secret")
    monkeypatch.setattr(main, "PROVIDER_KEY", "provider-secret")
    with pytest.raises(main.HTTPException):
        main.auth(None)
    main.auth("app-secret")
