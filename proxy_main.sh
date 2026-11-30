#!/usr/bin/env bash
# Loads a lane's config and the right API key(s), then runs the proxy. Used by start_proxy.sh.
set -euo pipefail
lane=${1:?usage: proxy_main.sh LANE}
cd "$(dirname "$0")"
. "lanes/$lane.env"
if [ -n "${KEY_FILE:-}" ]; then . "$KEY_FILE"; fi
if [ -n "${AGENT_KEY_FILE:-}" ]; then AGENT_API_KEY=$(. "$AGENT_KEY_FILE"; printf %s "$LLM_API_KEY"); export AGENT_API_KEY; fi
if [ -n "${IMPROVER_KEY_FILE:-}" ]; then IMPROVER_API_KEY=$(. "$IMPROVER_KEY_FILE"; printf %s "$LLM_API_KEY"); export IMPROVER_API_KEY; fi
export PROXY_LOG="logs/${lane}_calls.jsonl"
exec python3 orchestrator/llm_proxy.py
