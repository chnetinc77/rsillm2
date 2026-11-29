"""Trusted LLM proxy. Holds the API key, enforces a hard call budget and rate limit.
Run it OUTSIDE the sandbox:  LLM_API_KEY=... python orchestrator/llm_proxy.py
Any OpenAI-compatible endpoint works (Groq, Gemini's OpenAI-compat URL, ...)."""
import json, os, socketserver, threading, time, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler

SOCK = os.environ.get("LLM_SOCK", "/tmp/rsi_llm.sock")
BASE = os.environ.get("LLM_BASE_URL", "https://api.groq.com/openai/v1")
MODEL = os.environ.get("LLM_MODEL", "llama-3.1-8b-instant")
KEY = os.environ["LLM_API_KEY"]
MAX_CALLS = int(os.environ.get("MAX_CALLS", "5000"))        # hard cap per proxy lifetime
MIN_INTERVAL = float(os.environ.get("MIN_INTERVAL", "2.0"))  # seconds between upstream calls
LOG = os.environ.get("PROXY_LOG", "proxy_calls.jsonl")

lock = threading.Lock()
state = {"calls": 0, "last": 0.0}

def call_upstream(req):
    msgs = [{"role": "system", "content": ((req.get("system") or "") + "\n\nRespond in plain text only. Never call tools or functions.").strip()}]
    msgs.append({"role": "user", "content": req["prompt"]})
    body = json.dumps({"model": MODEL, "messages": msgs,
                       "max_tokens": min(int(req.get("max_tokens", 1500)), 4000),
                       "temperature": req.get("temperature", 0.2), **({"reasoning_effort": os.environ["REASONING_EFFORT"]} if os.environ.get("REASONING_EFFORT") else {})}).encode()
    for attempt in range(6):
        with lock:
            if state["calls"] >= MAX_CALLS:
                return {"error": "budget exhausted"}
            wait = state["last"] + MIN_INTERVAL - time.time()
            if wait > 0:
                time.sleep(wait)
            state["last"] = time.time()
            state["calls"] += 1
        r = urllib.request.Request(BASE + "/chat/completions", body, {
            "Authorization": "Bearer " + KEY, "Content-Type": "application/json",
            "User-Agent": "rsi-lab/0.1"})
        try:
            with urllib.request.urlopen(r, timeout=120) as resp:
                d = json.load(resp)
            text = d["choices"][0]["message"]["content"] or ""
            with open(LOG, "a") as f:
                f.write(json.dumps({"t": time.time(), "usage": d.get("usage")}) + "\n")
            return {"text": text}
        except urllib.error.HTTPError as e:
            msg = e.read().decode()[:400]
            if e.code in (429, 500, 502, 503):
                time.sleep(2 ** attempt * 3)
                continue
            if e.code == 400 and "tool_use_failed" in msg:
                d = json.loads(body)
                d["temperature"] = min(1.0, d["temperature"] + 0.25)
                body = json.dumps(d).encode()
                continue
            return {"error": f"upstream {e.code}: " + msg[:200]}
        except Exception as e:
            return {"error": f"upstream {type(e).__name__}"}
    return {"error": "upstream retries exhausted"}

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        out = json.dumps(call_upstream(req)).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

class S(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

if __name__ == "__main__":
    if os.path.exists(SOCK):
        os.remove(SOCK)
    srv = S(SOCK, H)
    os.chmod(SOCK, 0o666)
    print(f"proxy on {SOCK}, model={MODEL}, max_calls={MAX_CALLS}")
    srv.serve_forever()
