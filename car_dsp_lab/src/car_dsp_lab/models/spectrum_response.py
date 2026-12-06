"""Timing of the shared display sensitivity control, separate from audio gain."""

from functools import lru_cache

STANDARD_RESPONSE = 4
# Skew the full Hann toward the present without introducing a sharp cutoff.
_TILT = (0.0, 0.15, 0.30, 0.45, 0.80)
_PACKET_HZ = (20, 24, 30, 30, 60)


def validate_response(step):
    """Accept only the five integer steps exposed by the receiver rail."""
    if type(step) is not int or not 1 <= step <= 5:
        raise ValueError("追従速度は1〜5の整数を指定してください。")
    return step


def envelope_times(step, attack, release):
    """Move from the deck's original time constants to the measured white-bar response."""
    fraction = (validate_response(step) - 1) / 3
    if step == 5:
        return 0.004, 0.007
    return attack * (0.011 / attack) ** fraction, release * (0.015 / release) ** fraction


@lru_cache(maxsize=20)
def analysis_window(size, step):
    """Weight fresher PCM for bars and onset-driven art while preserving FFT bin positions."""
    import numpy as np

    tilt = _TILT[validate_response(step) - 1]
    phase = np.linspace(-np.pi, np.pi, size)
    window = np.hanning(size) * (1 + tilt * np.sin(phase))
    window.flags.writeable = False
    return window


def packet_period(step):
    """Supply new audio snapshots at the selected display cadence."""
    return 1 / _PACKET_HZ[validate_response(step) - 1]
