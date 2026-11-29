"""Slide 6: "Measured to be safe does not mean physically safe". Slide 8: "The presence threshold is not proof of safety."

Stale, missing or frozen data must count against "safe"; "empty" needs positive, fresh evidence.
"""
import pytest

from helpers import CALM, belief, samples, snapshot

N = belief.EMPTY_SAMPLES
occ = belief.occupancy_from_history


def test_fresh_consistent_zeros_on_both_probes_is_empty():
    z = samples([0.0] * N)
    assert occ({"top": z, "bottom": z})[0] == "empty"


def test_one_fresh_empty_reading_after_stale_data_is_not_empty():
    # spec scenario "One fresh empty reading"
    h = samples([0.0] * (N - 1), status="stale") + samples([0.0])
    assert occ({"top": h, "bottom": samples([0.0] * N)})[0] != "empty"


@pytest.mark.parametrize("missing", ["top", "bottom"])
def test_one_probe_without_history_is_not_empty(missing):
    hist = {"top": samples([0.0] * N), "bottom": samples([0.0] * N)}
    del hist[missing]
    assert occ(hist)[0] != "empty"


def test_someone_who_just_left_is_not_yet_empty():
    h = samples([0.9] + [0.0] * (N - 1))
    assert occ({"top": h, "bottom": samples([0.0] * N)})[0] != "empty"


def test_presence_now_is_occupied():
    assert occ({"top": samples([0.0] * (N - 1) + [0.5]), "bottom": samples([0.0] * N)})[0] == "occupied"


@pytest.mark.xfail(strict=True, reason="GAP: a frozen sensor repeating one sample (same sample_tick) with quality 'good' "
                                       "is treated as 10 fresh readings. Fix: require distinct, advancing sample ticks.")
def test_frozen_proximity_sensor_is_not_proof_of_empty():
    frozen = samples([0.0] * N, same_tick=True)
    assert occ({"top": frozen, "bottom": samples([0.0] * N)})[0] != "empty"


@pytest.mark.parametrize("status", ["stale", "missing"])
def test_stale_or_missing_hazard_data_is_flagged(status):
    b = belief.build(3, snapshot(status={"top-smoke": status}), {}, {}, {})
    assert not b.data_ok and "rack3-top-smoke" in b.stale


def test_missing_on_both_probes_is_unknown_and_counts_as_hazard():
    b = belief.build(3, snapshot(status={"temperature": "missing"}), {}, {}, {})
    assert b.peak["temperature"] is None
    assert any("temperature unknown" in h for h in b.hazards())


def test_worst_probe_wins():
    snap = snapshot()
    snap["readings"]["rack3-top-smoke"] = 40.0
    snap["readings"]["rack3-bottom-oxygen"] = 16.0
    b = belief.build(3, snap, {}, {}, {})
    assert b.peak["smoke"] == 40.0 and b.peak["oxygen"] == 16.0


def test_belief_only_reads_its_own_rack():
    snap = snapshot(rack_id=4, values={"smoke": 70.0})
    snap["readings"].update(snapshot(rack_id=3)["readings"])
    snap["quality"].update(snapshot(rack_id=3)["quality"])
    assert belief.build(3, snap, {}, {}, {}).peak["smoke"] == CALM["smoke"]
