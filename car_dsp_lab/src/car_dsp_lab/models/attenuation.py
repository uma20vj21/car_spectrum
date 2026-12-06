"""Temporary per-device attenuation; later user volume changes take priority."""

import math
import time
from dataclasses import dataclass, field


@dataclass
class AttRecord:
    restore_db: float
    applied_db: float
    changed_at: float


@dataclass
class Attenuation:
    records: dict[str, AttRecord] = field(default_factory=dict)

    def active(self, state):
        return state.get("volume_id") in self.records

    def clear(self, endpoint):
        self.records.pop(endpoint, None)

    def observe(self, state, *, fresh=False):
        record = self.records.get(state.get("volume_id"))
        if not record or not state.get("volume_available"):
            return
        if ((fresh or time.monotonic() - record.changed_at > 1.0)
                and abs(state.get("volume_db", record.applied_db) - record.applied_db) > 0.6):
            self.clear(state["volume_id"])

    def request(self, state):
        endpoint, current = state.get("volume_id"), state.get("volume_db")
        if not endpoint or not isinstance(current, (int, float)) or not math.isfinite(current):
            raise ValueError("出力機器の音量を取得できません。")
        self.observe(state, fresh=True)
        record = self.records.get(endpoint)
        target = record.restore_db if record else max(state.get("volume_min_db", -96.0), current - 20.0)
        enabled = record is None
        # Remember before sending: even shutdown between the native write and
        # its response can restore the output, but only if its value still matches.
        if enabled:
            self.records[endpoint] = AttRecord(current, target, time.monotonic())
        return endpoint, target, enabled

    def applied(self, before, after, enabled):
        endpoint = before["volume_id"]
        if enabled:
            self.records[endpoint] = AttRecord(before["volume_db"], after["volume_db"], time.monotonic())
        else:
            self.clear(endpoint)
