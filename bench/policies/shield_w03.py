"""The shield with the proposed W-03 watchdog playbook (power cut + water mist on fire evidence), see shield.py."""
from policies.shield import Policy as _ShieldPolicy


class Policy(_ShieldPolicy):
    w03 = True
