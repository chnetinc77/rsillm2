#!/usr/bin/env bash
# usage: ./run_exp.sh LANE MODE SEED GENS      (resumable; no API keys are loaded here)
set -euo pipefail
lane=${1:?}; mode=${2:?}; seed=${3:?}; gens=${4:?}
cd "$(dirname "$0")"
. "lanes/$lane.env"
unset LLM_API_KEY AGENT_API_KEY IMPROVER_API_KEY
cd orchestrator
exec python3 loop.py --lane "$lane" --mode "$mode" --seed "$seed" --gens "$gens"
