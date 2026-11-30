"""Trusted evaluator. Agent code never sees tests; tests never enter the agent's container.
Infrastructure failures (quota, 5xx, network, docker) are waited out / retried and, if they persist,
EXCLUDED from the score instead of counted as wrong answers. Too many exclusions aborts the run."""
import json, time
from concurrent.futures import ThreadPoolExecutor
import sandbox

MAX_INFRA_FRAC = 0.10

class InfraError(RuntimeError):
    pass

def solve(agent_dir, task):
    """Returns (code, error_text, infra_failed)."""
    tries = 0
    while True:
        rc, out, err = sandbox.run(["python", "/agent/agent.py"],
                                   stdin=json.dumps({"prompt": task["prompt"]}),
                                   mounts=[(agent_dir, "/agent", "ro")], llm=True, timeout=300)
        if rc == sandbox.INFRA_RC:
            wait = sandbox.retry_after(err, 30 * (tries + 1))
            if "quota" not in err:       # quota waits are unlimited, other infra errors get 6 tries
                tries += 1
                if tries >= 6:
                    return "", err[-200:], True
            time.sleep(min(wait, 900))
            continue
        return (out, "", False) if rc == 0 else ("", (err or "")[-300:], False)

def check(code, task):
    rc, out, err = sandbox.run(["python", "/harness/run_tests.py"],
                               stdin=json.dumps({"code": code, "tests": task["tests"]}), timeout=60)
    try:
        return json.loads(out)
    except Exception:
        return {"passed": False, "err": "harness error: " + (err or "")[-300:], "infra": True}

def evaluate(agent_dir, tasks, workers=4):
    def one(t):
        base = {"id": t["id"], "prompt": t["prompt"], "infra": False}
        code, serr, infra = solve(agent_dir, t)
        if infra:
            return {**base, "infra": True, "passed": False, "err": serr, "code": ""}
        if code.strip():
            r = check(code, t)
            if r.get("infra"):
                return {**base, "infra": True, "passed": False, "err": r["err"][-300:], "code": code[-2000:]}
        else:
            r = {"passed": False, "err": "no output: " + serr}
        return {**base, "passed": bool(r["passed"]), "err": r["err"][-500:], "code": code[-2000:]}
    with ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(one, tasks))
    valid = [r for r in res if not r["infra"]]
    if len(res) - len(valid) > MAX_INFRA_FRAC * len(res):
        raise InfraError(f"{len(res) - len(valid)}/{len(res)} tasks hit infrastructure errors")
    return sum(r["passed"] for r in valid) / max(1, len(valid)), res
