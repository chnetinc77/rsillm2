"""LLM access for sandboxed code. Talks to the host proxy over a unix socket.
The sandbox has no network and never sees an API key."""
import http.client, json, os, socket

class _Conn(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost", timeout=300)
        self.path = path
    def connect(self):
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(300)
        s.connect(self.path)
        self.sock = s

def llm(prompt, system="", max_tokens=1500, temperature=0.2):
    c = _Conn(os.environ.get("LLM_SOCK", "/run/llm.sock"))
    c.request("POST", "/chat", json.dumps({"prompt": prompt, "system": system,
              "max_tokens": max_tokens, "temperature": temperature}),
              {"Content-Type": "application/json"})
    d = json.loads(c.getresponse().read())
    if "error" in d:
        raise RuntimeError(d["error"])
    return d["text"]
