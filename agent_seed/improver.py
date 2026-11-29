"""Self-improvement module. Reads /agent (its own source tree) and /work/feedback.json,
asks the LLM for ONE focused change, and writes it into /agent. May edit any file, including itself."""
import json, os, re, sys
from llm import llm

AGENT_DIR = "/agent"

PROMPT = """You are the self-improvement module of a coding agent.
The agent solves Python coding tasks: it receives {{"prompt": ...}} on stdin and prints Python code to stdout.
It is scored by hidden unit tests. It can only use the Python standard library and `from llm import llm`.
You may edit ANY file in /agent, including improver.py (this module). Keep everything working.

Current source files:
{files}

Recent failures (task prompt, the agent's code, test error):
{failures}

Propose ONE focused change likely to raise the pass rate (e.g. better prompting, self-testing, retries,
output cleanup, or a better improvement procedure). Output a one-line rationale, then the FULL new
contents of each changed file in exactly this format:

RATIONALE: <one line>
=== FILE: <relative path> ===
<full file contents>
=== END ===
"""

def read_agent():
    out = {}
    for root, _, names in os.walk(AGENT_DIR):
        for n in names:
            if n.endswith((".py", ".md", ".txt", ".json")):
                p = os.path.join(root, n)
                out[os.path.relpath(p, AGENT_DIR)] = open(p).read()
    return out

def parse(text):
    return re.findall(r"=== FILE: (.+?) ===\n(.*?)\n=== END ===", text, re.S)

def apply(edits):
    for path, content in edits:
        path = path.strip()
        full = os.path.normpath(os.path.join(AGENT_DIR, path))
        if path.startswith("/") or not full.startswith(AGENT_DIR + "/"):
            continue
        os.makedirs(os.path.dirname(full), exist_ok=True)
        open(full, "w").write(content + "\n")

def main():
    files = read_agent()
    fails = json.load(open("/work/feedback.json"))
    ftxt = "\n".join(f"- PROMPT: {f['prompt'][:300]}\n  CODE: {f['code'][:500]}\n  ERROR: {f['err'][:300]}" for f in fails)
    ctxt = "\n".join(f"--- {k} ---\n{v}" for k, v in files.items())
    reply = llm(PROMPT.format(files=ctxt, failures=ftxt), max_tokens=6000, temperature=0.7)
    edits = parse(reply)
    if not edits:
        print("no edits parsed"); sys.exit(1)
    apply(edits)
    print(reply.split("\n")[0][:200])

if __name__ == "__main__":
    main()
