"""All untrusted code runs through here: no network, read-only root, dropped caps, limits."""
import os, subprocess, uuid
from pathlib import Path

IMAGE = "rsi-sandbox"
ROOT = Path(__file__).resolve().parent.parent
HARNESS = ROOT / "harness"
SOCKS = {"agent": os.environ.get("AGENT_SOCK", "/tmp/rsi_agent.sock"),
         "improver": os.environ.get("IMPROVER_SOCK", "/tmp/rsi_improver.sock")}

def run(args, stdin=None, mounts=(), llm=False, timeout=300):
    name = "rsi-" + uuid.uuid4().hex[:10]
    cmd = ["docker", "run", "--rm", "-i", "--name", name, "--network", "none", "--read-only",
           "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--pids-limit", "128",
           "--memory", "512m", "--cpus", "1", "--user", "1000:1000",
           "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
           "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "PYTHONPATH=/harness:/agent",
           "-v", f"{HARNESS}:/harness:ro"]
    for host, cont, mode in mounts:
        cmd += ["-v", f"{Path(host).resolve()}:{cont}:{mode}"]
    if llm:
        cmd += ["-v", f"{SOCKS['improver' if llm == 'improver' else 'agent']}:/run/llm.sock", "-e", "LLM_SOCK=/run/llm.sock"]
    cmd += [IMAGE] + list(args)
    try:
        p = subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "kill", name], capture_output=True)
        return 124, "", "timeout"
