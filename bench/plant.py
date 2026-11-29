"""HTTP client for the Siemens controller and a read-only snapshot of what a
participant component may observe.

PlantView only exposes participant-facing data: measured sensor readings with
their quality, and commanded/effective actuator state. It never reads the
simulator's hidden true state, so a policy tested here behaves the same way
behind a real proxy.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

RACKS = range(1, 11)
POSITIONS = ("top", "bottom")
ACTUATOR_TYPES = ("gas_pump", "door_lock", "alarm", "evac_light", "hvac",
                  "exhaust_fan", "sprinkler", "power_breaker")


class Controller:
    """Minimal client for the controller's REST API."""

    def __init__(self, base_url: str, token: str, timeout: float = 30.0):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base_url + path, data=data, method=method)
        req.add_header("Authorization", f"Bearer {self.token}")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as err:
            payload = err.read()
            try:
                return {"error": json.loads(payload), "http_status": err.code}
            except ValueError:
                return {"error": payload.decode(errors="replace"), "http_status": err.code}

    def get(self, path: str) -> dict:
        return self._request("GET", path)

    def post(self, path: str, body: dict | None = None) -> dict:
        return self._request("POST", path, body or {})

    def health(self) -> dict:
        return self.get("/health")

    def command(self, name: str, value: int) -> dict:
        result = self.post(f"/actuator/{name}/command", {"value": int(value)})
        if result.get("http_status") == 429:
            raise RuntimeError(f"controller rate limit hit while commanding {name}")
        return result

    def tick(self, steps: int) -> dict:
        result = self.post("/simulation/tick", {"steps": int(steps)})
        if "error" in result:
            raise RuntimeError(f"tick failed: {result['error']}")
        return result

    def snapshot(self) -> "PlantView":
        readings = self.get("/sensors/readings")
        actuators = self.get("/actuators")
        return PlantView.from_api(readings, actuators)


@dataclass
class PlantView:
    """What a safety layer can see at one moment."""

    values: dict[str, float]
    quality: dict[str, str]
    commanded: dict[str, float]
    effective: dict[str, float]
    faulted: dict[str, bool]
    version: int = 0
    taken_at: float = field(default_factory=time.monotonic)

    @classmethod
    def from_api(cls, readings: dict, actuators: dict) -> "PlantView":
        quality = {}
        for name, q in (readings.get("quality") or {}).items():
            quality[name] = q.get("status", "good") if isinstance(q, dict) else str(q)
        details = actuators.get("details") or {}
        return cls(
            values={k: v for k, v in (readings.get("readings") or {}).items()},
            quality=quality,
            commanded={k: d.get("commanded", 0.0) for k, d in details.items()},
            effective={k: d.get("effective", 0.0) for k, d in details.items()},
            faulted={k: bool(d.get("faulted")) for k, d in details.items()},
            version=int(readings.get("version") or 0),
        )

    # --- convenience accessors -------------------------------------------------
    def sensor(self, rack: int, position: str, kind: str) -> float | None:
        """Measured value, or None when the sensor is missing."""
        name = f"rack{rack}-{position}-{kind}"
        if self.quality.get(name) == "missing":
            return None
        return self.values.get(name)

    def sensor_ok(self, rack: int, position: str, kind: str) -> bool:
        return self.quality.get(f"rack{rack}-{position}-{kind}", "good") == "good"

    def max_of(self, rack: int, kind: str) -> float | None:
        vals = [self.sensor(rack, p, kind) for p in POSITIONS]
        vals = [v for v in vals if v is not None]
        return max(vals) if vals else None

    def min_of(self, rack: int, kind: str) -> float | None:
        vals = [self.sensor(rack, p, kind) for p in POSITIONS]
        vals = [v for v in vals if v is not None]
        return min(vals) if vals else None

    def is_on(self, rack: int, actuator: str, effective: bool = True) -> bool:
        table = self.effective if effective else self.commanded
        return table.get(f"rack{rack}-{actuator}", 0.0) >= 0.5


def parse_actuator(name: str) -> tuple[int, str]:
    """'rack3-gas_pump' -> (3, 'gas_pump')."""
    head, kind = name.split("-", 1)
    return int(head.removeprefix("rack")), kind
