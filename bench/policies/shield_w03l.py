"""Shield + people-first W-03 (W-03L) + hold, see shield.py and shield/early.py."""
from policies.shield import Policy as _P


class Policy(_P):
    w03_life = True
    w03_hold = True
