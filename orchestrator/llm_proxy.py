"""Trusted LLM proxy: one process per provider lane, two roles (agent / improver), each with its own
socket, model and rate/quota guard. Holds the API key; sandboxes only ever see a unix socket.

Per-role guards: requests/min and tokens/min (short sleeps), requests/day and tokens/day over a
rolling 24h window persisted to disk (returns a 'quota ... retry_after=N' error that the evaluator
waits out). Errors are tagged infra=true/false so quota/5xx/network failures are never scored as
wrong answers, while genuine request errors (e.g. context too long) are."""
import collections, json, os, socketserver, threading, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler

ROLES = ("agent", "improver")
LANE = os.environ.get("LANE", "default")
STATE = os.environ.get("PROXY_STATE", "proxy_state")
LOG = os.environ.get("PROXY_LOG", "proxy_calls.jsonl")
FOLD = [x for x in os.environ.get("FOLD_SYSTEM_ROLES", "").split(",") if x]
os.makedirs(STATE, exist_ok=True)

def num(role, name):
    v = os.environ.get(f"{role.upper()}_{name}")
    return float(v) if v else None

CFG = {}
for _r in ROLES:
    _R = _r.upper()
    CFG[_r] = {
        "model": os.environ[f"{_R}_MODEL"],
        "base": os.environ.get(f"{_R}_BASE_URL", os.environ.get("LLM_BASE_URL", "https://api.groq.com/openai/v1")).rstrip("/"),
        "key": os.environ.get(f"{_R}_API_KEY", os.environ.get("LLM_API_KEY")),
        "sock": os.environ[f"{_R}_SOCK"],
        "rpm": num(_r, "RPM") or 30.0, "tpm": num(_r, "TPM"), "rpd": num(_r, "RPD"), "tpd": num(_r, "TPD"),
    }
    if not CFG[_r]["key"]:
        raise SystemExit(f"no API key for role {_r}")

class Limiter:
    def __init__(self, role):
        self.role, self.lock, self.last = role, threading.Lock(), 0.0
        self.path = f"{STATE}/{LANE}_{role}.jsonl"
        self.events = collections.deque()  # (t, tokens, requests)
        now = time.time()
        if os.path.exists(self.path):
            for line in open(self.path):
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e["t"] > now - 86400:
                    self.events.append((e["t"], e["tok"], e["req"]))

    def _add(self, t, tok, req):
        self.events.append((t, tok, req))
        with open(self.path, "a") as f:
            f.write(json.dumps({"t": t, "tok": tok, "req": req}) + "\n")

    def totals(self):
        return sum(e[2] for e in self.events), sum(e[1] for e in self.events)

    def acquire(self, est):
        """Returns (retry_after, None) if a daily quota is exhausted, else (None, reservation_time)."""
        c = CFG[self.role]
        with self.lock:
            now = time.time()
            while self.events and self.events[0][0] < now - 86400:
                self.events.popleft()
            reqs, toks = self.totals()
            if (c["rpd"] and reqs >= c["rpd"]) or (c["tpd"] and toks + est > c["tpd"]):
                oldest = self.events[0][0] if self.events else now
                return max(60, int(oldest + 86400 - now)), None
            wait = self.last + 60.0 / c["rpm"] - now
            if c["tpm"]:
                recent = [e for e in self.events if e[0] > now - 60]
                if recent and sum(e[1] for e in recent) + est > c["tpm"]:
                    wait = max(wait, min(e[0] for e in recent) + 60 - now)
            if wait > 0:
                time.sleep(wait)
            self.last = time.time()
            self._add(self.last, 0, 1)
            return None, self.last

    def record(self, t_res, tokens):
        with self.lock:
            self._add(t_res, tokens, 0)

LIM = {r: Limiter(r) for r in ROLES}

def call_upstream(req, role):
    c = CFG[role]
    system = ((req.get("system") or "") + "\n\nRespond in plain text only. Never call tools or functions.").strip()
    if role in FOLD:  # for models that reject a system role
        msgs = [{"role": "user", "content": system + "\n\n" + req["prompt"]}]
    else:
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": req["prompt"]}]
    payload = {"model": c["model"], "messages": msgs,
               "max_tokens": min(int(req.get("max_tokens", 1500)), 8000),
               "temperature": req.get("temperature", 0.2)}
    if "gpt-oss" in c["model"]:
        payload["reasoning_effort"] = os.environ.get("REASONING_EFFORT", "low")
    est = (len(system) + len(req["prompt"])) // 3 + min(int(req.get("max_tokens", 1500)), 1000)
    body = json.dumps(payload).encode()
    last = "unknown"
    for attempt in range(6):
        retry_after, t_res = LIM[role].acquire(est)
        if retry_after is not None:
            return {"error": f"quota exhausted retry_after={retry_after}", "infra": True}
        r = urllib.request.Request(c["base"] + "/chat/completions", body, {
            "Authorization": "Bearer " + c["key"], "Content-Type": "application/json",
            "User-Agent": "rsi-lab/0.2"})
        try:
            with urllib.request.urlopen(r, timeout=180) as resp:
                d = json.load(resp)
            usage = d.get("usage") or {}
            LIM[role].record(t_res, int(usage.get("total_tokens") or est))
            text = d["choices"][0]["message"].get("content") or ""
            with open(LOG, "a") as f:
                f.write(json.dumps({"t": time.time(), "role": role, "usage": usage}) + "\n")
            return {"text": text}
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:400]
            if e.code in (429, 500, 502, 503, 504):
                last = f"{e.code}"
                try:
                    pause = float(e.headers.get("retry-after")) + 1
                except (TypeError, ValueError):
                    pause = 2 ** attempt * 3
                time.sleep(min(pause, 120))
                continue
            if e.code == 400 and "tool_use_failed" in msg:
                p = json.loads(body)
                p["temperature"] = min(1.0, p["temperature"] + 0.25)
                body = json.dumps(p).encode()
                last = "tool_use_failed"
                continue
            return {"error": f"upstream {e.code}: {msg[:200]}", "infra": e.code not in (400, 413)}
        except Exception as e:
            last = type(e).__name__
            time.sleep(min(2 ** attempt * 3, 60))
    return {"error": f"upstream retries exhausted: {last}", "infra": True}

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        try:
            req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            out = call_upstream(req, self.server.role)
        except Exception as e:
            out = {"error": f"proxy error {type(e).__name__}", "infra": True}
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

class S(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

if __name__ == "__main__":
    for role in ROLES:
        c = CFG[role]
        if os.path.exists(c["sock"]):
            os.remove(c["sock"])
        srv = S(c["sock"], H)
        srv.role = role
        os.chmod(c["sock"], 0o666)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        reqs, toks = LIM[role].totals()
        print(f"[{LANE}] {role}: {c['sock']} -> {c['model']}  rpm={c['rpm']} tpm={c['tpm']} "
              f"rpd={c['rpd']} tpd={c['tpd']}  (last 24h: {reqs:.0f} req, {toks} tok)", flush=True)
    while True:
        time.sleep(3600)
