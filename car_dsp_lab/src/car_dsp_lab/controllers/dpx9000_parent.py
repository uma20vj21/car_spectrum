"""Versioned, one-way parent display messages; the reader never draws or plays."""

import json
import logging
import math
import threading

from car_dsp_lab.models.dpx9000 import EQ_NAMES
from car_dsp_lab.models.sound_presets import PRESETS
from car_dsp_lab.models.spectrum_response import validate_response

LOGGER = logging.getLogger(__name__)


class Parent9000:
    """Retain only the latest validated snapshot and signal EOF to the main loop."""

    def __init__(self):
        self.closed = threading.Event()
        self._lock = threading.Lock()
        self._latest = None
        self._generation = 0

    def receive(self, line):
        """Reject partial/invalid packets atomically; keep the last good state."""
        try:
            message = json.loads(line)
            if (
                not isinstance(message, dict)
                or message.get("event") != "display_9000"
                or type(message.get("version")) is not int
                or message["version"] != 1
                or type(message.get("dsp_enabled")) is not bool
            ):
                return False
            sound_field = message.get("sound_field", "")
            if "spectrum_response" in message:
                validate_response(message["spectrum_response"])
            if "sound_field" in message and (
                not isinstance(sound_field, str) or sound_field not in PRESETS
            ):
                return False
            eq = message["eq"]
            gains = eq["gains"]
            if (
                not isinstance(eq, dict)
                or eq["name"] not in EQ_NAMES
                or type(eq["enabled"]) is not bool
                or not isinstance(gains, list)
                or len(gains) != 9
                or any(
                    type(v) not in (int, float) or not math.isfinite(v) or abs(v) > 12
                    for v in gains
                )
            ):
                return False
            playback = message["playback"]
            if (
                not isinstance(playback, dict)
                or type(playback["known"]) is not bool
                or type(playback["playing"]) is not bool
                or type(playback["position_s"]) not in (int, float)
                or not math.isfinite(playback["position_s"])
                or not 0 <= playback["position_s"] <= 864000
            ):
                return False
        except (ValueError, TypeError, KeyError, OverflowError):
            return False
        clean = {
            "dsp_enabled": message["dsp_enabled"],
            "eq": {"name": eq["name"], "enabled": eq["enabled"], "gains": list(gains)},
            "playback": {k: playback[k] for k in ("known", "playing", "position_s")},
        }
        if "sound_field" in message:
            clean["sound_field"] = sound_field
        if "spectrum_response" in message:
            clean["spectrum_response"] = message["spectrum_response"]
        with self._lock:
            if clean != self._latest:
                self._latest = clean
                self._generation += 1
        return True

    def latest(self):
        """Return the generation and immutable-to-the-reader snapshot together."""
        with self._lock:
            return self._generation, self._latest

    def read(self, stream):
        """Read status until parent closes; no audio dependency is imported."""
        try:
            for line in stream:
                if not self.receive(line):
                    LOGGER.warning("Ignored invalid 9000MJ parent message")
        except (OSError, ValueError, UnicodeError):
            LOGGER.exception("9000MJ parent link closed")
        finally:
            self.closed.set()

    def start(self, stream):
        """Start a daemon reader owned by the prototype's existing parent pipe."""
        worker = threading.Thread(target=self.read, args=(stream,), name="9000-parent", daemon=True)
        worker.start()
        return worker
