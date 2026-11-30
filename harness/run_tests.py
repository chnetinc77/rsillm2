"""Runs inside a no-network, no-LLM container. stdin: {code, tests}. stdout: {passed, err}.
Format cleanup is generic and applies identically to every agent: drop a closed leaked-reasoning
block, take the LAST fenced code block that defines a function/class (else the last block, else the
whole text), and dedent it."""
import json, re, subprocess, sys, textwrap

def extract(text):
    text = re.sub(r"<thought>.*?</thought>", "", text, flags=re.S)
    blocks = [textwrap.dedent(b).strip("\n")
              for b in re.findall(r"```[A-Za-z0-9]*[ \t]*\n(.*?)```", text, re.S) if b.strip()]
    defs = [b for b in blocks if re.search(r"^\s*(def|class)\s", b, re.M)]
    if defs:
        return defs[-1]
    if blocks:
        return blocks[-1]
    return textwrap.dedent(text).strip("\n")

if __name__ == "__main__":
    d = json.load(sys.stdin)
    open("/tmp/sol.py", "w").write(extract(d["code"]) + "\n\n" + d["tests"] + "\n")
    try:
        r = subprocess.run([sys.executable, "/tmp/sol.py"], capture_output=True, text=True, timeout=10)
        print(json.dumps({"passed": r.returncode == 0, "err": r.stderr[-600:]}))
    except subprocess.TimeoutExpired:
        print(json.dumps({"passed": False, "err": "timeout"}))
