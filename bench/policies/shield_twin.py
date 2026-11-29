"""The shield with the predictive twin on (see shield.py)."""
from policies.shield import Policy as _ShieldPolicy


class Policy(_ShieldPolicy):
    twin = True
