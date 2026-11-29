"""W-00 presence warning (ON by default since 29 Nov, SHIELD_PREWARN=both): light the way out as soon as a person is in a rack.

Why: warnings that start at the first fire sign are too slow. The first sign comes 4-7 ticks after ignition
(BUILD_FACTS, W-02), a rack takes about 11 ticks to empty with alarm + evac_light (docs/physics.md), and a person
caught by a fire dies 7-14 ticks after ignition (egress test: alarms only, 36 of 45 die). The only way to win that
race with warnings alone is to start before the fire: when someone is positively seen in a rack.

It is inside D0 as written: the layer only switches alarm / evac_light ON, never anything on the plant.

What it costs (why it was opt-in until 29 Nov): people leave a rack they were working in, and Siemens' arrival lockdown
holds ALL new arrivals while any alarm or evac_light is on anywhere, so a standing warning keeps people out of the
whole room. In the score that is free; in a real data centre it is a policy decision for the operator.
Measure it first (bench/exp_watchdog.py variants W / W2 / WP, bench policies shield_prewarn*).

SHIELD_PREWARN: "both" (default since 29 Nov: alarm + evac_light) | "light" (evac_light only) | "off".
"""
import os

MODE = os.getenv("SHIELD_PREWARN", "both")
AIDS = {"light": ("evac_light",), "both": ("evac_light", "alarm")}


def presence_warning(b, mode: str | None = None) -> list[tuple[str, int, str]]:
    """Warning commands for one rack belief. Positive presence only: "unknown" occupancy never triggers it."""
    aids = AIDS.get(MODE if mode is None else mode, ())
    if b.occupancy != "occupied":
        return []
    why = f"W-00 person in rack {b.rack_id}: way out lit before any hazard"
    return [(a, 1, why) for a in aids if not b.on(a)]
