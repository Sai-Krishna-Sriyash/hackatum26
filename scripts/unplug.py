"""Unplug test: Sriyash's batch runner, with the agent optionally replaced by one that never sends a command.

Needs bench/ from origin/sriyash/batch-runner and SIEMENS_SRC / SIEMENS_PYTHON set (see bench/README.md).
    python scripts/unplug.py <path to bench/> scripted|noop --setups none,shield --seeds 1-5 --ticks 1500 --out <dir>
Results of 28 Nov 23:55: runs/unplug/*.md (summaries; raw logs stay local).
Answers the mentor's test "if you unplug the agent and it still works, you did not solve the challenge".
"""
import sys
sys.path.insert(0, sys.argv[1])          # bench dir
import run_batch

class NoopAgent:
    def decide(self, view):
        return 0, "noop", []

if sys.argv[2] == "noop":
    run_batch.ScriptedHermes = NoopAgent
sys.argv = [sys.argv[0]] + sys.argv[3:]
run_batch.main()
