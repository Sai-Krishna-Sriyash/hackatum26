"""Safety-layer policies the batch runner can plug in between agent and plant.

A policy is a module with:

    class Policy:
        def reset(self, seed: int) -> None: ...
        def decide(self, name: str, value: int, view: PlantView) -> Decision: ...
        def on_tick(self, view: PlantView) -> list[tuple[str, int]]: ...   # optional

`decide` is called for every command the agent sends; `on_tick` runs every
few simulation steps whether or not the agent acted (watchdog). Both see only
participant-visible data (PlantView).
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass, field


@dataclass
class Decision:
    action: str                      # "allow" | "block" | "modify"
    commands: list[tuple[str, int]] = field(default_factory=list)  # what is actually sent
    reason: str = ""
    rule: str = ""

    @classmethod
    def allow(cls, name: str, value: int) -> "Decision":
        return cls("allow", [(name, value)])

    @classmethod
    def block(cls, reason: str, rule: str = "") -> "Decision":
        return cls("block", [], reason, rule)


def load(name: str):
    """Load bench/policies/<name>.py and return a fresh Policy instance."""
    module = importlib.import_module(f"policies.{name}")
    return module.Policy()
