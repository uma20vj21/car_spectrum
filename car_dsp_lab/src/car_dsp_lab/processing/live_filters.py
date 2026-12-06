"""Atomic FIR snapshots for the persistent native playback insert."""

import re
import struct
from pathlib import Path

import numpy as np


def snapshot(settings, rate, enabled, generation):
    """Build the filter payload on demand, after the audio session starts."""
    if enabled:
        from car_dsp_lab.processing.windows_filter_graph import matrix_impulse

        impulse, _ = matrix_impulse(settings, rate)
    else:
        impulse = np.array([[1, 1, 0, 0]], dtype=np.float32)
    # EQ boosts must not lower unrelated bands through a global RMS matcher.
    # The native look-ahead peak limiter remains active for overload protection.
    match = False
    header = struct.pack(
        "<8s6I",
        b"CDLFIR5\0",
        2500,
        rate,
        len(impulse),
        settings.compression if enabled else 0,
        int(bool(match)),
        generation,
    )
    return header + np.asarray(impulse, dtype="<f4").tobytes()


def live_config(endpoint_id: str, plugin: Path) -> str:
    guid = re.search(r"\{[0-9a-fA-F-]{36}\}$", endpoint_id)
    if not guid or any(c in str(plugin) for c in ('"', "\n", "\r")):
        raise ValueError("PC音声DSPの出力識別子またはパスが不正です。")
    return "\n".join(
        [
            "# CAR DSP LAB: persistent insert; FIR snapshots do not reload this graph.",
            f"Device: {guid[0]}",
            "Stage: post-mix",
            "If: inputChannelCount == 1",
            "    Copy: CDL_OUT_L=1 CDL_OUT_R=1",
            "Else:",
            "    Copy: CDL_OUT_L=1 CDL_OUT_R=2",
            "EndIf:",
            "Channel: CDL_OUT_L CDL_OUT_R",
            f'VSTPlugin: Library "{plugin}"',
            "If: inputChannelCount == 1",
            "    Copy: 1=0.5*CDL_OUT_L+0.5*CDL_OUT_R",
            "Else:",
            "    Copy: 1=CDL_OUT_L 2=CDL_OUT_R",
            "EndIf:",
            "Device: all",
            "Stage: post-mix",
            "Channel: all",
            "",
        ]
    )
