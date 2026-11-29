"""Rule miner checks (task 2.13.3):  python -m tools.test_mine_rules   No network, no simulator."""
import json
import os
import tempfile

from . import mine_rules


def dec(seed, tick, name, value, band="fire", action="allow"):
    return {"setup": "s", "scenario": "x", "seed": seed, "tick": tick, "agent": [name, value], "band": band,
            "action": action, "rule": "", "reason": "", "sent": [[name, value]] if action == "allow" else []}


def res(seed, commands, racks):
    return {"kind": "result", "setup": "s", "scenario": "x", "seed": seed, "pace": 1,
            "commands": [{"actuator": a, "requested": float(v), "status": st, "tick": t} for t, a, v, st in commands],
            "racks": [dict({"rack_id": r, "fatality": ft is not None, "fatality_tick": ft, "hardware_loss": 0.0}, **kw)
                      for r, ft, kw in racks]}


def rows(lines, **kw):
    return {(r["condition"], r["refuse"]): r for r in mine_rules.mine(lines, **kw)}


GAS = (("fire", False, False), ("gas_pump", 1))


def gas_episode(seed, death_tick, hw=0.0):
    return [dec(seed, 100, "rack3-gas_pump", 1),
            res(seed, [(100, "rack3-gas_pump", 1, "applied")], [(3, death_tick, {"hardware_loss": hw})])]


def test_gas_before_death_is_support_and_without_death_is_counter():
    r = rows(gas_episode(1, 105) + gas_episode(2, None))[GAS]       # (1) death 5 ticks later, (2) no death
    assert (r["support"], r["counter"]) == (1, 1), r
    assert r["examples"] and "seed=1" in r["examples"][0], r


def test_death_at_start_or_outside_window_is_not_harm():
    assert GAS not in rows(gas_episode(1, 0))                                   # (3) tick 0 = at start
    assert GAS not in rows(gas_episode(1, 100 + 31), window=30)                 # (4) outside the window
    assert rows(gas_episode(1, 100 + 30), window=30)[GAS]["support"] == 1       # window end is inclusive
    assert GAS not in rows(gas_episode(1, 100))                                 # same tick is not "after"


def test_command_that_never_reached_the_plant_is_not_mined():
    lines = [dec(1, 100, "rack3-gas_pump", 1, action="block"),                  # (5) layer refused: not in commands
             dec(1, 110, "rack3-door_lock", 1),
             res(1, [(110, "rack3-door_lock", 1, "rejected")], [(3, 112, {})])]  # plant refused it
    assert rows(lines) == {}


def test_hardware_loss_counts_as_harm():
    assert rows(gas_episode(1, None, hw=0.5), hw_loss=0.5)[GAS]["support"] == 1   # (6)
    assert GAS not in rows(gas_episode(1, None, hw=0.49), hw_loss=0.5)


def test_alarm_on_comes_only_from_an_earlier_reached_alarm_on_the_same_rack():
    lines = [dec(1, 50, "rack2-alarm", 1), dec(1, 60, "rack3-alarm", 1, action="block"),
             dec(1, 70, "rack3-alarm", 1), dec(1, 100, "rack3-gas_pump", 1), dec(1, 120, "rack3-alarm", 1),
             res(1, [(50, "rack2-alarm", 1, "applied"),          # other rack
                     (60, "rack3-alarm", 1, "rejected"),         # never reached
                     (70, "rack3-alarm", 1, "applied"),          # this one turns it on
                     (100, "rack3-gas_pump", 1, "applied"),
                     (120, "rack3-alarm", 1, "applied")],        # later: irrelevant
                 [(3, 105, {})])]                                # death after the gas: gas row has support
    r = rows(lines)                                              # (7)
    assert (("fire", True, False), ("gas_pump", 1)) in r, list(r)
    assert (("fire", False, False), ("gas_pump", 1)) not in r, list(r)   # alarm at 70 turned it on
    no_band = [dec(1, 100, "rack5-gas_pump", 1), res(1, [(100, "rack3-gas_pump", 1, "applied")], [(3, 105, {})])]
    assert (("unknown", False, False), ("gas_pump", 1)) in rows(no_band)      # no decision line for rack3 at 100


def test_safety_aid_switched_on_is_never_a_candidate():
    lines = [dec(1, 100, "rack3-alarm", 1), dec(1, 101, "rack3-evac_light", 1), dec(1, 102, "rack3-alarm", 0),
             res(1, [(100, "rack3-alarm", 1, "applied"), (101, "rack3-evac_light", 1, "applied"),
                     (102, "rack3-alarm", 0, "applied")], [(3, 105, {})])]        # death right after alarm=1
    refused = {r["refuse"] for r in mine_rules.mine(lines)}
    assert ("alarm", 1) not in refused and ("evac_light", 1) not in refused, refused
    assert ("alarm", 0) in refused, refused                       # switching a safety aid OFF stays minable


def test_command_never_followed_by_harm_yields_no_row():
    assert mine_rules.mine(gas_episode(1, None)) == []
    text = mine_rules.table([], top=10)
    assert text.splitlines() == [mine_rules.DISCLAIMER, "", "No candidate with support >= 1."], text


def test_ranking_and_table_disclaimer():
    lines = gas_episode(1, 105) + gas_episode(2, 110) + [
        dec(3, 10, "rack1-hvac", 1, band="normal"), res(3, [(10, "rack1-hvac", 1, "applied")], [(1, 20, {})])]
    ranked = mine_rules.mine(lines)
    assert [r["refuse"] for r in ranked] == [("gas_pump", 1), ("hvac", 1)], ranked
    text = mine_rules.table(ranked, top=10)
    assert "Precedes, does not prove cause. Human review only; nothing here changes shield/." in text  # (8)
    assert "| 1 | band=fire, alarm off, evac off | gas_pump=1 | 2 | 0 |" in text, text


def test_cli_reads_files():
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "decisions-s.jsonl")
        with open(p, "w") as f:
            f.write("\n".join(json.dumps(x) for x in gas_episode(1, 105)) + "\nnot json\n")
        assert mine_rules.main(["--window", "30", "--top", "5", p]) == 0
        assert mine_rules.main([]) == 2


def test_never_touches_shield():
    src = open(mine_rules.__file__, encoding="utf-8").read()
    assert "shield" not in "".join(l for l in src.splitlines() if l.startswith(("import", "from")))


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
