"""Inspect live app playback through DSP. Keep audio only in temporary RAM.

python tools/verification/probe_live_audio.py --source 18 --destination 17 --report apple_music_probe.json
The user must already be playing audio through source. Defaults, app routing and
volumes are not changed. Only numerical diagnostics are written to the report.
"""

from __future__ import annotations

import argparse
import ctypes
import json
from pathlib import Path
import sys
import threading
import time

import numpy as np
from scipy.signal import correlate

from car_dsp_lab.common.audio_constants import TARGET_RATE
from car_dsp_lab.models.audio_devices import AudioSource
from car_dsp_lab.legacy.loopback_session import LiveSession
from car_dsp_lab.audio.playback_devices import available_outputs
from car_dsp_lab.models.sound_presets import Settings
from car_dsp_lab.common.paths import requested_report_path


def compare_output(reference, observed):
    # Select five seconds entirely within the final DSP-on phase, excluding
    # teardown, and locate these exact transmitted samples in loopback PCM.
    template = reference[-6 * TARGET_RATE : -TARGET_RATE]
    if len(template) != 5 * TARGET_RATE or len(observed) < len(template):
        return {"passed": False, "reason": "Not enough output PCM"}
    a, b = template[:, 0].astype(np.float64), observed[:, 0].astype(np.float64)
    coarse = correlate(b[::4], a[::4], mode="valid", method="fft")
    center = int(np.argmax(coarse)) * 4
    candidates = range(max(0, center - 8), min(len(b) - len(a), center + 8) + 1)
    offset = max(candidates, key=lambda i: abs(float(np.dot(a, b[i : i + len(a)]))))
    actual = observed[offset : offset + len(template)].astype(np.float64)
    channels = []
    for ch in range(2):
        x, y = template[:, ch].astype(np.float64), actual[:, ch]
        x -= np.mean(x)
        y = y - np.mean(y)
        energy = float(np.dot(x, x))
        gain = float(np.dot(x, y) / max(energy, 1e-20))
        fitted = x * gain
        noise = float(np.linalg.norm(y - fitted))
        signal = float(np.linalg.norm(fitted))
        correlation = float(np.dot(x, y) / max(np.linalg.norm(x) * np.linalg.norm(y), 1e-20))
        channels.append(
            {
                "gain": gain,
                "correlation": correlation,
                "residual_snr_db": float(20 * np.log10(max(signal, 1e-12) / max(noise, 1e-12))),
                "observed_peak": float(np.max(abs(actual[:, ch]))),
                "reference_rms": float(np.sqrt(energy / len(x))),
            }
        )
    return {
        "aligned_offset_frames": offset,
        "compared_frames": len(template),
        "channels": channels,
        "passed": all(
            c["reference_rms"] > 1e-5 and c["gain"] > 1e-4 and c["correlation"] > 0.99
            for c in channels
        ),
    }


def probe(source, destination):
    import soundcard as sc

    events, reference, observed, snapshots, errors = [], [], [], [], []
    finished, monitor_ready = threading.Event(), threading.Event()
    session = LiveSession(
        AudioSource(source.endpoint_id, source.name),
        destination,
        Settings(preset_key="k_hall", nuance="High"),
        lambda k, m: events.append({"kind": k, "message": m}),
    )
    original_callback = session._output_callback

    def callback(out, frames, timing, status):
        original_callback(out, frames, timing, status)
        reference.append(out.copy())

    session._output_callback = callback

    def monitor():
        initialized = False
        try:
            hr = ctypes.windll.ole32.CoInitializeEx(None, 0)
            if hr not in (0, 1):
                raise OSError(f"COM initialization failed: {hr:#x}")
            initialized = True
            mic = sc.get_microphone(destination.endpoint_id, include_loopback=True)
            with mic.recorder(samplerate=TARGET_RATE, channels=[0, 1], blocksize=4096) as recorder:
                monitor_ready.set()
                while not finished.is_set():
                    observed.append(recorder.record(numframes=1024).copy())
        except Exception as error:
            errors.append(str(error))
            monitor_ready.set()
        finally:
            if initialized:
                ctypes.windll.ole32.CoUninitialize()

    worker = threading.Thread(target=monitor, daemon=True)
    worker.start()
    try:
        if not monitor_ready.wait(5) or errors:
            raise RuntimeError(f"Monitor unavailable: {errors}")
        session.start()
        started = time.monotonic()
        phase = 0
        while session.running and time.monotonic() - started < 24:
            elapsed = time.monotonic() - started
            new_phase = 2 if elapsed >= 14 else 1 if elapsed >= 8 else 0
            if new_phase != phase:
                phase = new_phase
                session.set_effect(phase != 1)
                snapshots.append(session.diagnostics())
            time.sleep(0.02)
    finally:
        session.stop()
        if session.thread:
            session.thread.join(timeout=3)
        finished.set()
        worker.join(timeout=3)
    diagnostic = session.last_diagnostics or session.diagnostics()
    comparison = (
        compare_output(np.concatenate(reference), np.concatenate(observed))
        if reference and observed
        else {"passed": False, "reason": "No output PCM"}
    )
    result = {
        "source_app": "User-supplied live playback",
        "diagnostics": diagnostic,
        "snapshots": snapshots,
        "events": events,
        "monitor_errors": errors,
        "comparison": comparison,
        "audio_saved": False,
        "physical_listening_verified": False,
        "phases": [
            {"seconds": [0, 8], "dsp": True},
            {"seconds": [8, 14], "dsp": False},
            {"seconds": [14, 24], "dsp": True},
        ],
    }
    result["passed"] = bool(
        comparison["passed"]
        and not errors
        and not diagnostic["error"]
        and diagnostic["max_input_peak"] > 1e-5
        and diagnostic["buffer_underruns"] == 0
        and diagnostic["wasapi_output_underflows"] == 0
        and diagnostic["capture_dropped_frames"] == 0
        and diagnostic["capture_discontinuities"] == 0
        and not worker.is_alive()
        and not session.running
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=int, required=True)
    parser.add_argument("--destination", type=int, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    args.report = requested_report_path(args.report)
    devices = available_outputs()
    source = next(d for d in devices if d.id == args.source)
    destination = next(d for d in devices if d.id == args.destination)
    if source.endpoint_id is None or destination.endpoint_id is None or source.id == destination.id:
        parser.error("Known, different WASAPI endpoints are required")
    result = probe(source, destination)
    args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=True))
    sys.exit(0 if result["passed"] else 1)
