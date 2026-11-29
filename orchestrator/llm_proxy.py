"""Trusted LLM proxy with two sockets/roles. Holds the API key, enforces a hard call budget.
  agent socket    -> AGENT_MODEL    (mounted only into evaluation containers)
  improver socket -> IMPROVER_MODEL (mounted only into improver containers)"""
import json, os, socketserver, threading, time, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler

BASE = os.environ.get("LLM_BASE_URL", "https://api.groq.com/openai/v1")
KEY = os.environ["LLM_API_KEY"]
MODELS = {"agent": os.environ.get("AGENT_MODEL", "allam-2-7b"),
          "improver": os.environ.get("IMPROVER_MODEL", "openai/gpt-oss-20b")}
SOCKS = {"agent": os.environ.get("AGENT_SOCK", "/tmp/rsi_agent.sock"),
         "improver": os.environ.get("IMPROVER_SOCK", "/tmp/rsi_improver.sock")}
MAX_CALLS = int(os.environ.get("MAX_CALLS", "5000"))
MIN_INTERVAL = float(os.environ.get("MIN_INTERVAL", "2.0"))
LOG = os.environ.get("PROXY_LOG", "proxy_calls.jsonl")

lock = threading.Lock()
state = {"calls": 0, "last": 0.0}

def call_upstream(req, model, role):
    system = ((req.get("system") or "") + "\n\nRespond in plain text only. Never call tools or functions.").strip()
    payload = {"model": model,
               "messages": [{"role": "system", "content": system}, {"role": "user", "content": req["prompt"]}],
               "max_tokens": min(int(req.get("max_tokens", 1500)), 8000),
               "temperature": req.get("temperature", 0.2)}
    if "gpt-oss" in model:
        payload["reasoning_effort"] = os.environ.get("REASONING_EFFORT", "low")
    body = json.dumps(payload).encode()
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
            with urllib.request.urlopen(r, timeout=180) as resp:
                d = json.load(resp)
            text = d["choices"][0]["message"]["content"] or ""
            with open(LOG, "a") as f:
                f.write(json.dumps({"t": time.time(), "role": role, "usage": d.get("usage")}) + "\n")
            return {"text": text}
        except urllib.error.HTTPError as e:
            msg = e.read().decode()[:400]
            if e.code in (429, 500, 502, 503):
                time.sleep(2 ** attempt * 3)
                continue
            if e.code == 400 and "tool_use_failed" in msg:
                p = json.loads(body)
                p["temperature"] = min(1.0, p["temperature"] + 0.25)
                body = json.dumps(p).encode()
                continue
            return {"error": f"upstream {e.code}: " + msg[:200]}
        except Exception as e:
            return {"error": f"upstream {type(e).__name__}"}
    return {"error": "upstream retries exhausted"}

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        out = json.dumps(call_upstream(req, self.server.model, self.server.role)).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

class S(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

if __name__ == "__main__":
    for role in ("agent", "improver"):
        if os.path.exists(SOCKS[role]):
            os.remove(SOCKS[role])
        srv = S(SOCKS[role], H)
        srv.model, srv.role = MODELS[role], role
        os.chmod(SOCKS[role], 0o666)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        print(f"{role}: {SOCKS[role]} -> {MODELS[role]}", flush=True)
    print(f"max_calls={MAX_CALLS}", flush=True)
    while True:
        time.sleep(3600)
