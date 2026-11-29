"""Shield + W-03 + hold + switch to gas once the rack is confirmed empty."""
from policies.shield import Policy as _P


class Policy(_P):
    w03 = True
    w03_hold = True
    w03_gas = True
