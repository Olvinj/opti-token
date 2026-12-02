import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from app.main import optimize_text, count_tokens, cache_key

def test_optimizer_removes_polite_filler():
    original="Hola, necesito que me expliques qué es la inteligencia artificial, por favor."
    optimized=optimize_text(original)
    assert "por favor" not in optimized.lower()
    assert count_tokens(optimized) < count_tokens(original)

def test_cache_key_is_normalized():
    assert cache_key("Hola   mundo",None,"m") == cache_key("hola mundo",None,"m")
    assert cache_key("hola mundo",None,"m") != cache_key("hola mundo","system","m")
