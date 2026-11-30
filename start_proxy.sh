#!/usr/bin/env bash
# usage: ./start_proxy.sh groq|gemini|hybrid     (one proxy per lane, in its own tmux session)
set -euo pipefail
lane=${1:?usage: start_proxy.sh groq|gemini|hybrid}
cd "$(dirname "$0")"
mkdir -p logs proxy_state
tmux kill-session -t "proxy-$lane" 2>/dev/null || true
tmux new -d -s "proxy-$lane" "cd $(pwd) && ./proxy_main.sh $lane 2>&1 | tee logs/proxy_$lane.log"
sleep 2
cat "logs/proxy_$lane.log"
