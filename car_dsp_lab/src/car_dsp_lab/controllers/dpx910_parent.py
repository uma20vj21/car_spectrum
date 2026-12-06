"""Read parent DSP status without touching Pygame or audio on the reader thread."""

import json
import logging
import threading

from car_dsp_lab.models.spectrum_response import STANDARD_RESPONSE, validate_response

LOGGER = logging.getLogger(__name__)


class ParentLink910:
    """Keep the latest parent status and close on the existing pipe's EOF."""

    def __init__(self):
        """An unconnected or standalone prototype starts with its DSP lamp off."""
        self.closed = threading.Event()
        self._lock = threading.Lock()
        self._dsp_enabled = False
        self.response = STANDARD_RESPONSE

    @property
    def dsp_enabled(self):
        """Return a consistent boolean for the display thread."""
        with self._lock:
            return self._dsp_enabled

    def receive(self, line):
        """Accept only versioned, boolean DSP messages; ignore malformed input."""
        try:
            message = json.loads(line)
        except (ValueError, TypeError):
            return False
        if (
            not isinstance(message, dict)
            or message.get("event") != "dsp_state"
            or type(message.get("version")) is not int
            or message["version"] != 1
            or type(message.get("enabled")) is not bool
        ):
            return False
        try:
            speed = validate_response(message.get("spectrum_response", STANDARD_RESPONSE))
        except ValueError:
            return False
        with self._lock:
            self._dsp_enabled = message["enabled"]
            self.response = speed
        return True

    def read(self, stream):
        """Consume status lines until the parent closes, keeping no message queue."""
        try:
            for line in stream:
                if not self.receive(line):
                    LOGGER.warning("Ignored invalid 910 parent status")
        except (OSError, ValueError, UnicodeError):
            LOGGER.exception("910 parent status pipe closed")
        finally:
            with self._lock:
                self._dsp_enabled = False
            self.closed.set()

    def start(self, stream):
        """Start a daemon reader; all display changes remain on the main thread."""
        worker = threading.Thread(target=self.read, args=(stream,), name="910-parent", daemon=True)
        worker.start()
        return worker
