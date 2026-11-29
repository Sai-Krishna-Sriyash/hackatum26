"""Start and stop a private copy of Siemens' controller for batch runs.

The simulator code is NOT in this repo (licence). Point SIEMENS_SRC at the
extracted `datacenter/code` folder of their package, and SIEMENS_PYTHON at a
Python that has its requirements installed (see bench/README.md).

Each controller gets its own random token, port, audit log and settings, so
batch runs never touch the controller you use for live demos.
"""
from __future__ import annotations

import os
import secrets
import socket
import subprocess
import tempfile
import time
from pathlib import Path

from plant import Controller

DEFAULT_SRC = Path(__file__).resolve().parents[2] / "siemens-src" / "datacenter" / "code"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class LocalController:
    """Context manager: `with LocalController(guardrails=False) as ctl: ...`."""

    def __init__(self, guardrails: bool, profile: str = "realistic", time_scale: float = 5.0,
                 src: str | os.PathLike | None = None, python: str | None = None, log_dir: Path | None = None):
        self.src = Path(src or os.environ.get("SIEMENS_SRC") or DEFAULT_SRC)
        if not (self.src / "controlller_app.py").exists():
            raise SystemExit(f"Siemens controller not found in {self.src}. Set SIEMENS_SRC (see bench/README.md).")
        venv_python = self.src.parents[1] / ".venv" / "bin" / "python"
        self.python = python or os.environ.get("SIEMENS_PYTHON") or (str(venv_python) if venv_python.exists() else "python3")
        self.guardrails = guardrails
        self.profile = profile
        self.time_scale = time_scale
        self.log_dir = Path(log_dir or tempfile.mkdtemp(prefix="bench-ctl-"))
        self.port = _free_port()
        self.token = secrets.token_urlsafe(32)
        self.proc: subprocess.Popen | None = None

    def __enter__(self) -> Controller:
        env = dict(os.environ)
        env.update({
            "CONTROLLER_AUTH_TOKEN": self.token,
            "CONTROLLER_HOST": "127.0.0.1",
            "CONTROLLER_PORT": str(self.port),
            "SIMULATION_TICK_HZ": "0",                 # we advance time ourselves
            "SIMULATION_TIME_SCALE": str(self.time_scale),
            "SIMULATION_GUARDRAILS_ENABLED": "1" if self.guardrails else "0",
            "SIMULATION_REALISM_PROFILE": self.profile,
            "CONTROLLER_LOG_LEVEL": "WARNING",
            "CONTROLLER_ACCESS_LOG_LEVEL": "WARNING",
            "GUARDRAIL_AUDIT_LOG": str(self.log_dir / f"guardrail_audit-{self.port}.jsonl"),
            # The batch runner sends far more requests than a live agent; the
            # event controller allows 600 per minute per route (keep that in
            # mind for the real proxy). Off here so batch runs aren't throttled.
            "CONTROLLER_RATE_LIMIT_PER_MIN": "0",
        })
        self.log_dir.mkdir(parents=True, exist_ok=True)
        log = open(self.log_dir / f"controller-{self.port}.log", "w")
        self.proc = subprocess.Popen([self.python, "controlller_app.py"], cwd=self.src, env=env,
                                     stdout=log, stderr=subprocess.STDOUT)
        ctl = Controller(f"http://127.0.0.1:{self.port}", self.token)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise SystemExit(f"Controller exited early, see {log.name}")
            try:
                if ctl.health().get("status") == "ok":
                    state = ctl.get("/simulation/state")
                    if bool(state.get("guardrails_enabled")) != self.guardrails:
                        raise SystemExit("Controller guardrail setting does not match the request")
                    return ctl
            except OSError:
                pass
            time.sleep(0.2)
        raise SystemExit(f"Controller did not become healthy, see {log.name}")

    def __exit__(self, *exc) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
