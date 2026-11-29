"""Runs inside a no-network, no-LLM container. stdin: {code, tests}. stdout: {passed, err}."""
import json, re, subprocess, sys
d = json.load(sys.stdin)
code = d["code"]
m = re.search(r"```(?:python)?\n(.*?)```", code, re.S)
if m:
    code = m.group(1)
open("/tmp/sol.py", "w").write(code + "\n\n" + d["tests"] + "\n")
try:
    r = subprocess.run([sys.executable, "/tmp/sol.py"], capture_output=True, text=True, timeout=10)
    print(json.dumps({"passed": r.returncode == 0, "err": r.stderr[-600:]}))
except subprocess.TimeoutExpired:
    print(json.dumps({"passed": False, "err": "timeout"}))
