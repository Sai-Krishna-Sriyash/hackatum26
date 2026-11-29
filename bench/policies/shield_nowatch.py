"""Moderation only: the shield's checkpoint (static gate, belief, D-QUALITY, rule floor, repair), no watchdog at all.
The layer never acts on its own; it only answers agent commands (allow / block / safer repair)."""
from policies.shield import Policy as _P


class Policy(_P):
    def on_tick(self, view):
        return []
