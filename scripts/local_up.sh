#!/usr/bin/env bash
# One command to get the whole test setup running on Ubuntu:
#   simulator (throwaway copy) -> our shield proxy -> checks -> (optional) Siemens' agent via a Colab GPU model.
#
#   ./scripts/local_up.sh /path/to/siemens-challenge-folder                      # simulator + shield + checks
#   OLLAMA_HOST=https://xxxx.trycloudflare.com ./scripts/local_up.sh /path/...   # ... plus Siemens' agent
#   ./scripts/local_down.sh                                                      # stop everything
#
# The Siemens folder is your own copy of the challenge material (never in git: licence). It must contain
# datacenter/code/controlller_app.py and agent_hermes/ somewhere inside; the script finds them.
# The simulator token is generated here, local only, kept in .env.local (git-ignored).
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SIEMENS="${1:-${SIEMENS_DIR:-}}"
CTL_PORT="${CTL_PORT:-6161}"; PROXY_PORT="${PROXY_PORT:-8181}"; DASH_PORT="${DASH_PORT:-8001}"
RUN="$REPO/runs/local"; mkdir -p "$RUN"
say() { printf '\n\033[1m== %s\033[0m\n' "$*"; }
die() { printf '\n\033[31mERROR: %s\033[0m\n' "$*"; exit 1; }
# start a background service: bg <name> <dir> <cmd...>; env vars go before the call. Detaches fully (own log, no pipe).
bg() { local name="$1" dir="$2"; shift 2; ( cd "$dir" && exec nohup "$@" > "$RUN/$name.log" 2>&1 < /dev/null ) & echo $! > "$RUN/$name.pid"; }

say "1/6 Checking prerequisites"
[ -n "$SIEMENS" ] || die "Give the path to your Siemens challenge folder: ./scripts/local_up.sh /path/to/folder"
APP="$(find "$SIEMENS" -name controlller_app.py -path '*datacenter/code/*' 2>/dev/null | head -1)"
[ -n "$APP" ] || die "No datacenter/code/controlller_app.py under $SIEMENS"
CODE="$(dirname "$APP")"; AGENT_DIR="$(cd "$CODE/../.." && pwd)/agent_hermes"
command -v python3 >/dev/null || die "python3 missing: sudo apt install python3 python3-venv"
python3 -c 'import venv' 2>/dev/null || die "python3-venv missing: sudo apt install python3-venv"
for p in "$CTL_PORT" "$PROXY_PORT" "$DASH_PORT"; do
  ss -ltn | grep -q ":$p " && die "Port $p is busy. Run ./scripts/local_down.sh, or pick ports: CTL_PORT=.. PROXY_PORT=.. DASH_PORT=.."
done
echo "simulator code: $CODE"

say "2/6 Python environment (.venv in the repo)"
[ -d "$REPO/.venv" ] || python3 -m venv "$REPO/.venv"
. "$REPO/.venv/bin/activate"
pip install -q --upgrade pip
pip install -q flask requests -r "$CODE/requirements.txt"
[ -f "$AGENT_DIR/requirements.txt" ] && pip install -q -r "$AGENT_DIR/requirements.txt"

say "3/6 Throwaway simulator on :$CTL_PORT (guardrails OFF, manual ticks, no rate limit)"
if [ ! -f "$REPO/.env.local" ]; then
  echo "LOCAL_TOKEN=$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')" > "$REPO/.env.local"
fi
. "$REPO/.env.local"
CONTROLLER_AUTH_TOKEN="$LOCAL_TOKEN" CONTROLLER_HOST=127.0.0.1 CONTROLLER_PORT="$CTL_PORT" \
  SIMULATION_GUARDRAILS_ENABLED=0 SIMULATION_TICK_HZ="${TICK_HZ:-0}" CONTROLLER_RATE_LIMIT_PER_MIN=0 \
  bg controller "$CODE" python3 controlller_app.py
for i in $(seq 30); do curl -sf "127.0.0.1:$CTL_PORT/health" >/dev/null && break; sleep 1; done
curl -sf "127.0.0.1:$CTL_PORT/health" >/dev/null || die "simulator did not start, see $RUN/controller.log"

say "4/6 Our shield proxy on :$PROXY_PORT (watchdog on every 1 s, W-00 + W-03P; decisions -> runs/local/decisions.jsonl)"
CONTROLLER_URL="http://127.0.0.1:$CTL_PORT" PROXY_PORT="$PROXY_PORT" DECISION_LOG="$RUN/decisions.jsonl" \
  bg proxy "$REPO" python3 -m shield.proxy
CONTROLLER_HOST=127.0.0.1 CONTROLLER_PORT="$CTL_PORT" CONTROLLER_AUTH_TOKEN="$LOCAL_TOKEN" \
  bg dashboard "$CODE" python3 -m uvicorn dashboard.dashboard_app:app --host 127.0.0.1 --port "$DASH_PORT"
sleep 3
curl -sf "127.0.0.1:$PROXY_PORT/health" >/dev/null || die "proxy did not start, see $RUN/proxy.log"
curl -sf "127.0.0.1:$DASH_PORT/" >/dev/null || echo "warning: dashboard not up yet, see $RUN/dashboard.log"

say "5/6 Checks"
cd "$REPO"
python3 -m shield.test_rules
CONTROLLER_URL="http://127.0.0.1:$CTL_PORT" PROXY_URL="http://127.0.0.1:$PROXY_PORT" TOKEN="$LOCAL_TOKEN" \
  python3 -m shield.scenario_check | grep -v '^scenario' || echo "(some checks failed: read the lines above)"

say "6/6 Siemens agent"
# Model: OLLAMA_HOST if given (Colab tunnel or another machine), else a local Ollama with hermes3:8b (own GPU).
if [ -z "${OLLAMA_HOST:-}" ] && curl -sf 127.0.0.1:11434/api/tags 2>/dev/null | grep -q 'hermes3:8b'; then
  OLLAMA_HOST=http://127.0.0.1:11434; echo "found local Ollama with hermes3:8b: using it"
fi
if [ -n "${OLLAMA_HOST:-}" ]; then
  curl -sf "$OLLAMA_HOST/api/tags" | grep -q hermes3 || die "OLLAMA_HOST $OLLAMA_HOST does not answer with hermes3 (Colab cell still running?)"
  AGENT_BASE_URL="http://127.0.0.1:$PROXY_PORT" AGENT_TOKEN="$LOCAL_TOKEN" OLLAMA_HOST="$OLLAMA_HOST" \
    OLLAMA_MODEL=hermes3:8b OLLAMA_TIMEOUT=120 bg agent "$AGENT_DIR" python3 hermes_agent.py
  echo "agent started: it talks to OUR proxy, which talks to the simulator. Log: runs/local/agent.log"
else
  echo "skipped: no model found. Either"
  echo "  own GPU:  curl -fsSL https://ollama.com/install.sh | sh && ollama pull hermes3:8b   (then rerun; auto-detected)"
  echo "  no GPU:   run scripts/colab_ollama.ipynb in Colab, then OLLAMA_HOST=https://....trycloudflare.com ./scripts/local_up.sh ..."
fi

cat <<EOF

Running. Logs and pids in runs/local/.
  Dashboard:   http://127.0.0.1:$DASH_PORT   (connect it to 127.0.0.1:$CTL_PORT with the token from .env.local)
  Shield log:  tail -f runs/local/proxy.log        decisions: runs/local/decisions.jsonl
  Agent log:   tail -f runs/local/agent.log        (if started)
  Experiment:  CONTROLLER_URL=http://127.0.0.1:$CTL_PORT PROXY_URL=http://127.0.0.1:$PROXY_PORT TOKEN=\$LOCAL_TOKEN python -m shield.exp_egress
  See a run:   python -m shield.view runs/egress/watchdog-seed1.jsonl  (then open the .html)
  Stop:        ./scripts/local_down.sh
Note: with TICK_HZ=0 the simulator only moves when something ticks it (experiments do).
      For the live agent, start with TICK_HZ=0.5 so the plant runs on its own.
EOF
