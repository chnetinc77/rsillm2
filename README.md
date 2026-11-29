# rsi-lab: frozen vs recursive self-improvement (coding domain)

## Setup (on the Contabo VPS, dedicated, nothing else on it)
1. Install Docker (rootless preferred; add gVisor `runsc` as runtime if you can), Python 3.12.
2. `docker build -t rsi-sandbox .`
3. `pip install datasets && python benchmark/make_tasks.py`
4. Start the proxy in tmux (key lives only here):
   `LLM_API_KEY=... LLM_BASE_URL=https://api.groq.com/openai/v1 LLM_MODEL=llama-3.1-8b-instant MAX_CALLS=3000 python orchestrator/llm_proxy.py`
   (Gemini: `https://generativelanguage.googleapis.com/v1beta/openai/`, check current model names and free limits.)
5. Smoke test with 2 generations, then real runs:
   `cd orchestrator && python loop.py --mode recursive --gens 2`
   `python loop.py --mode frozen --gens 40 --seed 0` and same with `--mode recursive`, seeds 0..4
6. `cd .. && python orchestrator/report.py`

## Trust boundaries
- Untrusted: everything in agent_*/ (agent.py, improver.py, anything the improver writes).
- Trusted: orchestrator/, harness/, benchmark/, the proxy. Never mounted writable into a sandbox.
- Sandbox: no network, read-only root, caps dropped, pids/mem/cpu limits, only an LLM unix socket.
- Tests are only ever executed in a separate container with no LLM socket.
- Selection uses val; heldout is report-only.

## What counts as evidence for RSI
Compare frozen vs recursive over >= 5 seeds each at equal LLM-call budget:
(a) best heldout score, (b) generations needed to reach a given score, (c) whether improvement
continues after the frozen runs plateau, (d) the rate of "improver_edits" that precede
above-average child gains. Beware reward hacking and noise (val is only 100 tasks: +/-5% is noise).
