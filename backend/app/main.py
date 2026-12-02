import os, re, json, hashlib, sqlite3, time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
import httpx
import tiktoken
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

DB = os.getenv("DATABASE_PATH", "opti_token.db")
API_KEY = os.getenv("APP_API_KEY", "")
PROVIDER_KEY = os.getenv("AI_API_KEY", "")
BASE_URL = os.getenv("AI_BASE_URL", "https://api.openai.com/v1")
DEFAULT_MODEL = os.getenv("AI_MODEL", "gpt-4o-mini")
PRICE_INPUT = float(os.getenv("PRICE_INPUT_PER_1M", "0.15"))
PRICE_OUTPUT = float(os.getenv("PRICE_OUTPUT_PER_1M", "0.60"))
CACHE_TTL = int(os.getenv("CACHE_TTL_SECONDS", "86400"))

app = FastAPI(title="OPTI-TOKEN API", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("CORS_ORIGINS","http://localhost:5173").split(","), allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS requests(
          id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,
          model TEXT NOT NULL, input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL,
          original_tokens INTEGER NOT NULL, optimized_tokens INTEGER NOT NULL,
          cost REAL NOT NULL, estimated_baseline_cost REAL NOT NULL,
          cache_hit INTEGER NOT NULL DEFAULT 0, prompt TEXT NOT NULL, answer TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS cache(
          key TEXT PRIMARY KEY, prompt TEXT NOT NULL, answer TEXT NOT NULL,
          model TEXT NOT NULL, expires REAL NOT NULL, created REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        """)
init_db()

def enc_for(model):
    try: return tiktoken.encoding_for_model(model)
    except Exception: return tiktoken.get_encoding("cl100k_base")

def count_tokens(text, model=DEFAULT_MODEL):
    return len(enc_for(model).encode(text or ""))

def optimize_text(s):
    # Conservative deterministic cleanup: removes polite filler and repeated whitespace,
    # while preserving the substantive request. No generative rewrite is claimed here.
    t = re.sub(r'\s+', ' ', s).strip()
    replacements = [
        (r'\bpor favor\b[,.!]*', ''),
        (r'\bsi es posible\b', ''),
        (r'\bme gustaría que me\b', ''),
        (r'\bnecesito que me\b', ''),
        (r'\bpodrías\b', ''),
        (r'\bpuedes por favor\b', ''),
    ]
    for pat, rep in replacements: t = re.sub(pat, rep, t, flags=re.I)
    t = re.sub(r'\s+([,.!?;:])', r'\1', t)
    t = re.sub(r'([.!?])\s*([A-ZÁÉÍÓÚ])', r'\1 \2', t)
    return t.strip()

def price(inp, out):
    return inp * PRICE_INPUT / 1_000_000 + out * PRICE_OUTPUT / 1_000_000

def auth(x_api_key):
    if API_KEY and PROVIDER_KEY and x_api_key != API_KEY:
        raise HTTPException(401, "API key de aplicación inválida")

class OptimizeIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=30000)
    model: str = DEFAULT_MODEL

class ChatIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=30000)
    model: Optional[str] = None
    use_cache: bool = True
    optimize: bool = True
    cache_ttl_seconds: int = Field(default=CACHE_TTL, ge=0, le=2592000)
    fresh_data: bool = False
    system: Optional[str] = Field(default=None, max_length=10000)

@app.get("/api/health")
def health():
    return {"status":"ok", "provider_configured": bool(PROVIDER_KEY), "database": "sqlite", "tokenizer":"tiktoken"}

@app.post("/api/optimize")
def optimize(body: OptimizeIn, x_api_key: Optional[str] = Header(None)):
    auth(x_api_key)
    before = count_tokens(body.prompt, body.model)
    result = optimize_text(body.prompt)
    after = count_tokens(result, body.model)
    return {"original":body.prompt, "optimized":result, "tokens_before":before, "tokens_after":after,
            "tokens_saved":max(0,before-after), "reduction_percent":round(max(0,before-after)/before*100,2) if before else 0,
            "note":"Conteo tiktoken; el tokenizador exacto depende del modelo seleccionado."}

def cache_key(prompt, system, model):
    # Exact normalized match only. Semantic reuse is intentionally not enabled without
    # embeddings + relevance validation, to avoid returning a wrong answer.
    raw = json.dumps([re.sub(r'\s+',' ',prompt).strip().lower(), system or "", model], ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()

@app.post("/api/chat")
async def chat(body: ChatIn, x_api_key: Optional[str] = Header(None)):
    auth(x_api_key)
    if not PROVIDER_KEY:
        raise HTTPException(503, "Configura AI_API_KEY en backend/.env para habilitar llamadas reales al proveedor.")
    model = body.model or DEFAULT_MODEL
    sent_prompt = optimize_text(body.prompt) if body.optimize else body.prompt
    original_tokens = count_tokens(body.prompt, model)
    optimized_tokens = count_tokens(sent_prompt, model)
    key = cache_key(sent_prompt, body.system, model)
    if body.use_cache and not body.fresh_data:
        with db() as c:
            hit = c.execute("SELECT answer FROM cache WHERE key=? AND expires>?", (key,time.time())).fetchone()
            if hit:
                answer = hit["answer"]
                out_tokens = count_tokens(answer, model)
                with db() as c2:
                    c2.execute("""INSERT INTO requests(created_at,model,input_tokens,output_tokens,original_tokens,optimized_tokens,cost,estimated_baseline_cost,cache_hit,prompt,answer)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?)""",(datetime.now(timezone.utc).isoformat(),model,0,out_tokens,original_tokens,optimized_tokens,0,price(original_tokens,out_tokens),1,sent_prompt,answer))
                return {"answer":answer,"model":model,"cache_hit":True,"input_tokens":0,"output_tokens":out_tokens,
                        "original_tokens":original_tokens,"optimized_tokens":optimized_tokens,"tokens_saved":original_tokens,
                        "cost":0,"estimated_cost_without_cache":price(optimized_tokens,out_tokens)}
    messages=[]
    if body.system: messages.append({"role":"system","content":body.system})
    messages.append({"role":"user","content":sent_prompt})
    try:
        async with httpx.AsyncClient(timeout=90) as client:
            r=await client.post(BASE_URL.rstrip("/")+"/chat/completions",
              headers={"Authorization":f"Bearer {PROVIDER_KEY}","Content-Type":"application/json"},
              json={"model":model,"messages":messages})
        r.raise_for_status()
        data=r.json()
        answer=data["choices"][0]["message"]["content"]
        usage=data.get("usage",{})
        inp=int(usage.get("prompt_tokens",count_tokens(sent_prompt,model)))
        out=int(usage.get("completion_tokens",count_tokens(answer,model)))
    except httpx.HTTPStatusError as e:
        raise HTTPException(e.response.status_code, f"Error del proveedor: {e.response.text[:1000]}")
    except Exception as e:
        raise HTTPException(502, f"No se pudo completar la solicitud: {str(e)}")
    cost=price(inp,out); baseline=price(original_tokens,out)
    if body.use_cache and body.cache_ttl_seconds>0 and not body.fresh_data:
        with db() as c:
            c.execute("INSERT OR REPLACE INTO cache(key,prompt,answer,model,expires,created) VALUES(?,?,?,?,?,?)",
                      (key,sent_prompt,answer,model,time.time()+body.cache_ttl_seconds,time.time()))
    with db() as c:
        c.execute("""INSERT INTO requests(created_at,model,input_tokens,output_tokens,original_tokens,optimized_tokens,cost,estimated_baseline_cost,cache_hit,prompt,answer)
        VALUES(?,?,?,?,?,?,?,?,?,?,?)""",(datetime.now(timezone.utc).isoformat(),model,inp,out,original_tokens,optimized_tokens,cost,baseline,0,sent_prompt,answer))
    return {"answer":answer,"model":model,"cache_hit":False,"input_tokens":inp,"output_tokens":out,
            "original_tokens":original_tokens,"optimized_tokens":optimized_tokens,
            "tokens_saved":max(0,original_tokens-inp),"cost":round(cost,10),
            "estimated_cost_without_optimization":round(baseline,10)}

@app.get("/api/stats")
def stats(x_api_key: Optional[str] = Header(None)):
    auth(x_api_key)
    with db() as c:
        rows=c.execute("SELECT * FROM requests ORDER BY id DESC LIMIT 500").fetchall()
        totals=c.execute("""SELECT COUNT(*) n, COALESCE(SUM(input_tokens+output_tokens),0) used,
          COALESCE(SUM(MAX(0,original_tokens-optimized_tokens)),0) saved,
          COALESCE(SUM(cost),0) spent, COALESCE(SUM(MAX(0,estimated_baseline_cost-cost)),0) saved_cost,
          COALESCE(SUM(cache_hit),0) hits FROM requests""").fetchone()
    history=[{"id":r["id"],"date":r["created_at"],"model":r["model"],"input_tokens":r["input_tokens"],
      "output_tokens":r["output_tokens"],"cost":r["cost"],"cache_hit":bool(r["cache_hit"]),
      "prompt":r["prompt"][:160],"answer":r["answer"][:300]} for r in rows]
    return {"totals":dict(totals),"history":history}

@app.get("/api/cache")
def cache_stats(x_api_key: Optional[str] = Header(None)):
    auth(x_api_key)
    with db() as c:
        n=c.execute("SELECT COUNT(*) FROM cache WHERE expires>?",(time.time(),)).fetchone()[0]
        c.execute("DELETE FROM cache WHERE expires<=?",(time.time(),))
    return {"active_entries":n,"policy":"Coincidencia exacta normalizada; no reutiliza consultas semánticas."}

@app.delete("/api/history")
def clear_history(x_api_key: Optional[str] = Header(None)):
    auth(x_api_key)
    with db() as c: c.execute("DELETE FROM requests")
    return {"cleared":True}
