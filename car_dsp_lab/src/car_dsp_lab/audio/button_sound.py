"""Nonblocking confirmation sound, independent of the music player lifecycle."""

import ctypes
import io
import logging
import struct
import wave
from pathlib import Path

import numpy as np

from car_dsp_lab.common.atomic_files import atomic_write
from car_dsp_lab.common.paths import LIVE_DIRECTORY

LOGGER = logging.getLogger(__name__)


def beep_wav() -> bytes:
    """Authored approximation, not a recording or a measured DPX-770MD tone."""
    rate, duration, frequency = 48000, 0.060, 2000
    t = np.arange(round(rate * duration)) / rate
    envelope = np.minimum(1, np.minimum(t / 0.004, (duration - t) / 0.004))
    pcm = (np.sin(2 * np.pi * frequency * t) * envelope * 0.063 * 32767).astype("<i2")
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams((1, 2, rate, len(pcm), "NONE", "not compressed"))
        wav.writeframes(pcm.tobytes())
    return output.getvalue()


class ButtonSound:
    def __init__(self, runtime=LIVE_DIRECTORY):
        self.path = Path(__file__).parents[1] / "assets/button.wav"
        self.runtime = Path(runtime)
        self.silence_path = self.runtime / "button_silence.wav"

    def play(self, *, post_dsp=False):
        try:
            import winsound

            path = self.path
            if post_dsp:
                self.runtime.mkdir(parents=True, exist_ok=True)
                if not self.silence_path.exists():
                    output = io.BytesIO()
                    with wave.open(output, "wb") as wav:
                        wav.setparams((1, 2, 48000, 14400, "NONE", "not compressed"))
                        wav.writeframes(bytes(14400 * 2))
                    atomic_write(self.silence_path, output.getvalue())
                tick = ctypes.windll.kernel32.GetTickCount64
                tick.restype = ctypes.c_ulonglong
                atomic_write(self.runtime / "button.bin", struct.pack("<8sQ", b"CDLBEEP1", tick()))
                # Keep an idle endpoint processing until the native dry tone ends.
                # Device registration enables APO silent-buffer modification.
                path = self.silence_path
            winsound.PlaySound(
                str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
            )
        except (ImportError, OSError, RuntimeError):
            # Never fall back to the wet route if a post-DSP request fails.
            # A missing sound device must never cancel a user's operation.
            LOGGER.exception("Button confirmation sound unavailable")

    def close(self):
        try:
            import winsound

            winsound.PlaySound(None, 0)
        except (ImportError, OSError, RuntimeError):
            LOGGER.exception("Button sound cleanup failed")
