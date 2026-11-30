#!/usr/bin/env bash
# usage: ./queue.sh LANE SEEDS GENS   -- alternates frozen/recursive for each seed, one after another.
# Resumable: finished runs are skipped quickly, interrupted ones continue from their archive.
lane=${1:?}; seeds=${2:?}; gens=${3:?}
cd "$(dirname "$0")"
for s in $(seq 0 $((seeds-1))); do
  for mode in frozen recursive; do
    echo "== $lane $mode seed=$s  $(date)"
    ./run_exp.sh "$lane" "$mode" "$s" "$gens" || { echo "stopped at: $lane $mode seed=$s"; exit 1; }
  done
done
echo "queue done  $(date)"
