#!/usr/bin/env bash
# Stop everything local_up.sh started (by pid file; never touches other processes).
RUN="$(cd "$(dirname "$0")/.." && pwd)/runs/local"
for s in agent dashboard proxy controller; do
  f="$RUN/$s.pid"
  if [ -f "$f" ] && kill "$(cat "$f")" 2>/dev/null; then echo "stopped $s"; fi
  rm -f "$f"
done
