"""Shield + W-03 + hold agent commands that undo it."""
from policies.shield import Policy as _P


class Policy(_P):
    w03 = True
    w03_hold = True
