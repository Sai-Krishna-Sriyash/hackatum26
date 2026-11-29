"""The zero-deaths default (29 Nov): shield + W-00 presence warning (alarm + evac_light) + W-03P brake + W-03-HOLD.
Mirrors shield/proxy.py defaults (SHIELD_WATCH_PERIOD=1, SHIELD_W03=P, SHIELD_PREWARN=both)."""
from policies.shield import Policy as _P


class Policy(_P):
    w03_pos = True
    w03_hold = True
    prewarn = "both"
