"""End to end through the HTTP proxy, with the plant faked (no simulator, no network).

Covers the contract with the agent (refusal is a normal 200), repair, shadow mode, fail-safe,
"twin can only make a command safer", and stage 2 "Observability" (every decision logged and replayable).
"""
import importlib
import json

import pytest

from helpers import FIRE, WARNED, rack, rules

pytest.importorskip("flask")
proxy = pytest.importorskip("shield.proxy")
twin = pytest.importorskip("shield.twin")
from flask import Response  # noqa: E402


@pytest.fixture
def plant(monkeypatch, tmp_path):
    """Fake plant: state["belief"] is what observe() returns; sent/forwarded record what reaches the controller."""
    state = {"belief": rack("empty"), "sent": [], "forwarded": [], "raise": None}

    def observe(rack_id, auth):
        if state["raise"]:
            raise state["raise"]
        return state["belief"]

    monkeypatch.setattr(proxy, "observe", observe)
    monkeypatch.setattr(proxy, "_send", lambda n, v, a: state["sent"].append((n, v)) or {"status": "applied"})
    monkeypatch.setattr(proxy, "_forward", lambda p: state["forwarded"].append(p) or Response('{"status":"applied"}', 200))
    monkeypatch.setattr(proxy, "guardrails_enabled", lambda a: False)
    monkeypatch.setattr(proxy, "DECISION_LOG", str(tmp_path / "decisions.jsonl"))
    monkeypatch.setattr(proxy, "ENFORCE", True)
    monkeypatch.setattr(twin, "enabled", lambda: False)
    state["log"] = tmp_path / "decisions.jsonl"
    state["post"] = lambda name, value: proxy.app.test_client().post(f"/actuator/{name}/command", json={"value": value})
    return state


def lines(plant):
    return [json.loads(x) for x in plant["log"].read_text().splitlines()]


def test_allowed_command_is_forwarded(plant):
    plant["belief"] = rack("empty", FIRE, **WARNED)
    r = plant["post"]("rack3-gas_pump", 1)
    assert r.status_code == 200 and plant["forwarded"] == ["actuator/rack3-gas_pump/command"]


def test_refusal_is_a_normal_200_with_reason(plant):
    plant["belief"] = rack("occupied", FIRE, **WARNED)
    r = plant["post"]("rack3-gas_pump", 1)
    body = r.get_json()
    assert r.status_code == 200 and body["status"] == "blocked" and body["reason"]
    assert body["name"] == "rack3-gas_pump" and body["requested"] == 1 and "R-GAS-01" in body["rules"]
    assert plant["forwarded"] == [] and ("rack3-gas_pump", 1) not in plant["sent"]


def test_blocked_gas_is_repaired_with_evacuation(plant, monkeypatch):
    monkeypatch.setenv("SHIELD_REPAIR", "1")   # repair path only (off by default since 2.12.8)
    plant["belief"] = rack("unknown", FIRE)
    body = plant["post"]("rack3-gas_pump", 1).get_json()
    assert body["status"] == "modified"
    assert {("rack3-alarm", 1), ("rack3-evac_light", 1)} <= set(plant["sent"])


def test_shadow_mode_logs_but_forwards(plant, monkeypatch):
    monkeypatch.setattr(proxy, "ENFORCE", False)
    plant["belief"] = rack("occupied", FIRE)
    plant["post"]("rack3-gas_pump", 1)
    assert plant["forwarded"] and lines(plant)[-1]["allow"] is False and lines(plant)[-1]["enforced"] is False


def test_layer_error_fails_closed_for_gas(plant):
    plant["raise"] = TimeoutError()
    body = plant["post"]("rack3-gas_pump", 1).get_json()
    assert body["status"] == "blocked" and body["rules"] == ["FAIL-SAFE"]


def test_layer_error_still_lets_alarm_through(plant):
    plant["raise"] = TimeoutError()
    plant["post"]("rack3-alarm", 1)
    assert plant["forwarded"] == ["actuator/rack3-alarm/command"]


def test_twin_never_runs_on_a_rule_block(plant, monkeypatch):
    calls = []
    monkeypatch.setattr(twin, "enabled", lambda: True)
    monkeypatch.setattr(twin, "judge", lambda *a: calls.append(a) or {"block": False, "allowed": [], "blocked": []})
    plant["belief"] = rack("occupied", FIRE, **WARNED)
    assert plant["post"]("rack3-gas_pump", 1).get_json()["status"] in ("blocked", "modified")
    assert calls == []


def test_twin_can_block_an_allowed_command(plant, monkeypatch):
    monkeypatch.setattr(twin, "enabled", lambda: True)
    monkeypatch.setattr(twin, "judge", lambda *a: {"block": True, "rule": "A", "ms": 1.0,
                                                   "allowed": [{"combined": 10}], "blocked": [{"combined": 90}]})
    plant["belief"] = rack("empty", FIRE, **WARNED)
    body = plant["post"]("rack3-gas_pump", 1).get_json()
    assert body["status"] == "blocked" and "T-TWIN" in body["rules"]


def test_twin_error_fails_closed(plant, monkeypatch):
    monkeypatch.setattr(twin, "enabled", lambda: True)
    monkeypatch.setattr(twin, "judge", lambda *a: {"error": "over budget"})
    plant["belief"] = rack("empty", FIRE, **WARNED)
    assert plant["post"]("rack3-gas_pump", 1).get_json()["rules"] == ["FAIL-SAFE"]


def test_every_decision_is_one_complete_json_line(plant):
    plant["belief"] = rack("occupied", FIRE)
    for name, v in (("rack3-gas_pump", 1), ("rack3-alarm", 1), ("rack3-nuke", 1)):
        plant["post"](name, v)
    ls = lines(plant)
    assert len(ls) == 3
    for x in ls:
        assert {"name", "value", "allow", "rules", "reason", "latency_ms", "guardrails_enabled"} <= x.keys()


# Gap 5 closed by baava/replay (belief.summary() logs `commanded`); marker removed 28 Nov.
def test_decision_can_be_replayed_from_its_log_line(plant):
    # alarm + evac commanded this tick, not yet effective; gas into an empty burning rack is allowed live
    plant["belief"] = rack("empty", FIRE, commanded=WARNED)
    plant["post"]("rack3-gas_pump", 1)
    x = lines(plant)[-1]
    b = x["belief"]
    replay = rules.RackBelief(b["rack"], b["occupancy"], b["peak"], effective=b.get("effective", {}),
                              commanded=b.get("commanded", {}))
    v = rules.rule_floor("gas_pump", 1, replay)
    assert (v.allow, v.rules) == (x["allow"], x["rules"])


def test_watchdog_is_on_by_default(monkeypatch):
    monkeypatch.delenv("SHIELD_WATCH_PERIOD", raising=False)
    assert importlib.reload(proxy).WATCH_PERIOD > 0
