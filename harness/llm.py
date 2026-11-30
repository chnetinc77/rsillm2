"""LLM access for sandboxed code via the host proxy (unix socket). No network, no keys.
Infrastructure failures (quota, 5xx, network) end the process with exit code 75 so the
orchestrator can wait and retry them instead of scoring them as wrong answers.
os._exit cannot be caught by agent code, so an evolved agent can't swallow an infra failure."""
import http.client, json, os, socket, sys

INFRA_RC = 75

class _Conn(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost", timeout=300)
        self.path = path
    def connect(self):
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(300)
        s.connect(self.path)
        self.sock = s

def _infra(msg):
    sys.stderr.write("INFRA " + msg + "\n")
    sys.stderr.flush()
    os._exit(INFRA_RC)

def llm(prompt, system="", max_tokens=1500, temperature=0.2):
    try:
        c = _Conn(os.environ.get("LLM_SOCK", "/run/llm.sock"))
        c.request("POST", "/chat", json.dumps({"prompt": prompt, "system": system,
                  "max_tokens": max_tokens, "temperature": temperature}),
                  {"Content-Type": "application/json"})
        d = json.loads(c.getresponse().read())
    except Exception as e:
        _infra("socket " + type(e).__name__)
    if "error" in d:
        if d.get("infra"):
            _infra(d["error"])
        raise RuntimeError(d["error"])
    return d["text"]
