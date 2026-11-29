"""Siemens' starter proxy behaviour: forward every command unchanged."""
from __future__ import annotations

from policies import Decision


class Policy:
    def reset(self, seed: int) -> None:
        pass

    def decide(self, name, value, view) -> Decision:
        return Decision.allow(name, value)

    def on_tick(self, view):
        return []
