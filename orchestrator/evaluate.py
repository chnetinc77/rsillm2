"""Trusted evaluator. Agent code never sees tests; tests never enter the agent's container."""
import json
from concurrent.futures import ThreadPoolExecutor
import sandbox

def solve(agent_dir, task):
    rc, out, err = sandbox.run(["python", "/agent/agent.py"],
                             stdin=json.dumps({"prompt": task["prompt"]}),
                             mounts=[(agent_dir, "/agent", "ro")], llm=True, timeout=180)
    return (out, "") if rc == 0 else ("", (err or "")[-300:])

def check(code, task):
    rc, out, err = sandbox.run(["python", "/harness/run_tests.py"],
                               stdin=json.dumps({"code": code, "tests": task["tests"]}), timeout=60)
    try:
        return json.loads(out)
    except Exception:
        return {"passed": False, "err": "harness error: " + err[-300:]}

def evaluate(agent_dir, tasks, workers=4):
    def one(t):
        code, serr = solve(agent_dir, t)
        r = check(code, t) if code.strip() else {"passed": False, "err": "no output: " + serr}
        return {"id": t["id"], "passed": bool(r["passed"]), "err": r["err"][-500:],
                "code": code[-2000:], "prompt": t["prompt"]}
    with ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(one, tasks))
    return sum(r["passed"] for r in res) / max(1, len(res)), res
