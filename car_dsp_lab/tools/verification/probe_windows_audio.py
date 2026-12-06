"""Exercise real WASAPI endpoints with a quiet synthetic tone, not music.

python tools/verification/probe_windows_audio.py --list
python tools/verification/probe_windows_audio.py --source 16 --destination 17 --report probe.json
The source and destination must be different WASAPI output devices. No device
defaults or volumes are changed. Playback and monitoring last a bounded time.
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
from scipy.optimize import minimize_scalar

from car_dsp_lab.common.audio_constants import TARGET_RATE
from car_dsp_lab.models.audio_devices import AudioSource
from car_dsp_lab.legacy.loopback_session import LiveSession
from car_dsp_lab.audio.playback_devices import available_outputs, available_sources
from car_dsp_lab.models.sound_presets import Settings
from car_dsp_lab.common.paths import requested_report_path


def tone_metrics(audio):
    """Fit each tone allowing clock drift; residual includes noise/dropouts."""
    if len(audio) < TARGET_RATE:
        raise RuntimeError("Output monitoring did not return enough samples")
    segment = audio[-TARGET_RATE * 3 :].astype(np.float64)
    metrics = []
    t = np.arange(len(segment)) / TARGET_RATE
    for ch, frequency in enumerate((440, 660)):
        y = segment[:, ch]

        def residual(hz, details=False):
            other_hz = hz * ((660 if ch == 0 else 440) / frequency)
            basis = np.column_stack(
                (
                    np.sin(2 * np.pi * hz * t),
                    np.cos(2 * np.pi * hz * t),
                    np.sin(2 * np.pi * other_hz * t),
                    np.cos(2 * np.pi * other_hz * t),
                    np.ones(len(t)),
                )
            )
            coefficients = np.linalg.lstsq(basis, y, rcond=None)[0]
            error = y - basis @ coefficients
            if details:
                rms = float(np.sqrt(np.mean(error**2)))
                amplitude = float(np.hypot(*coefficients[:2]))
                return {
                    "frequency_hz": hz,
                    "amplitude": amplitude,
                    "crossfeed_amplitude": float(np.hypot(*coefficients[2:4])),
                    "residual_rms": rms,
                    "peak": float(np.max(abs(y))),
                    "snr_db": float(
                        20 * np.log10(max(amplitude / np.sqrt(2), 1e-12) / max(rms, 1e-12))
                    ),
                }
            return float(np.mean(error**2))

        # The least-squares objective has sidelobes: bracket the best grid cell.
        grid = np.linspace(frequency - 3, frequency + 3, 61)
        best = int(np.argmin([residual(hz) for hz in grid]))
        fit = minimize_scalar(
            residual,
            bounds=(grid[max(best - 1, 0)], grid[min(best + 1, len(grid) - 1)]),
            method="bounded",
            options={"xatol": 1e-7},
        )
        metrics.append(residual(float(fit.x), True))
    if len(segment) > TARGET_RATE:
        # A fixed-frequency three-second fit includes slow clock correction as
        # residual. One-second fits separate this expected phase motion from
        # clicks, harmonic distortion and broadband noise. Keep both measures.
        windows = [
            tone_metrics(segment[i : i + TARGET_RATE])
            for i in range(0, len(segment) - TARGET_RATE + 1, TARGET_RATE)
        ]
        for ch, metric in enumerate(metrics):
            metric["min_window_snr_db"] = min(w[ch]["snr_db"] for w in windows)
            frequencies = [w[ch]["frequency_hz"] for w in windows]
            metric["frequency_span_hz"] = max(frequencies) - min(frequencies)
    return metrics


def probe(source, destination, preset, seconds=10):
    import soundcard as sc
    import sounddevice as sd

    reports, chunks, monitor_errors = [], [], []
    stop = threading.Event()
    monitor_ready = threading.Event()
    session = LiveSession(
        AudioSource(source.endpoint_id, source.name),
        destination,
        Settings(preset_key=preset),
        lambda kind, message: reports.append({"kind": kind, "message": message}),
    )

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
                while not stop.is_set():
                    chunks.append(recorder.record(numframes=1024).copy())
        except Exception as error:
            monitor_errors.append(str(error))
            monitor_ready.set()
        finally:
            if initialized:
                ctypes.windll.ole32.CoUninitialize()

    worker = threading.Thread(target=monitor, daemon=True)
    worker.start()
    if not monitor_ready.wait(5) or monitor_errors:
        stop.set()
        raise RuntimeError(f"Output monitor unavailable: {monitor_errors}")
    position = 0

    def play_tone(out, frames, timing, status):
        nonlocal position
        t = (position + np.arange(frames)) / TARGET_RATE
        # -32 dBFS per channel with a 50 ms startup fade.
        envelope = np.minimum(t / 0.05, 1)
        out[:, 0] = 0.025 * np.sin(2 * np.pi * 440 * t) * envelope
        out[:, 1] = 0.025 * np.sin(2 * np.pi * 660 * t) * envelope
        position += frames

    try:
        session.start()
        with sd.OutputStream(
            device=source.id,
            samplerate=TARGET_RATE,
            channels=2,
            dtype="float32",
            blocksize=0,
            latency=0.1,
            extra_settings=sd.WasapiSettings(auto_convert=True),
            callback=play_tone,
        ):
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline and session.running and not monitor_errors:
                time.sleep(0.02)
            # End the monitor while the tone is still running to avoid including
            # shutdown silence in the steady-state measurement.
            stop.set()
            worker.join(timeout=2)
    finally:
        stop.set()
        session.stop()
        session.thread.join(timeout=3)
        worker.join(timeout=2)
    audio = np.concatenate(chunks) if chunks else np.empty((0, 2), np.float32)
    diagnostic = session.last_diagnostics or session.diagnostics()
    result = {
        "preset": preset,
        "diagnostics": diagnostic,
        "events": reports,
        "monitor_errors": monitor_errors,
        "monitor_frames": len(audio),
        "audio_saved": False,
        "physical_listening_verified": False,
        "thread_stopped": not session.thread.is_alive(),
        "monitor_stopped": not worker.is_alive(),
    }
    if len(audio) >= TARGET_RATE:
        result["output_tones"] = tone_metrics(audio)
    result["passed"] = bool(
        not diagnostic["error"]
        and not monitor_errors
        and result["thread_stopped"]
        and result["monitor_stopped"]
        and diagnostic["capture_frames"] > TARGET_RATE
        and diagnostic["buffer_underruns"] == 0
        and diagnostic["capture_dropped_frames"] == 0
        and diagnostic["wasapi_output_underflows"] == 0
        and all(
            t["amplitude"] > 1e-5
            and t.get("min_window_snr_db", t["snr_db"]) > 30
            and t.get("frequency_span_hz", 0) < 0.5
            for t in result.get("output_tones", [])
        )
        and len(result.get("output_tones", [])) == 2
    )
    return result


def probe_input(source):
    """Read input PCM without playing microphone audio through speakers."""
    import sounddevice as sd

    frames, peak, failure = 0, 0.0, None
    overflows = 0

    def receive(data, count, timing, status):
        nonlocal frames, peak, failure, overflows
        if status and status.input_overflow:
            overflows += 1
        if data.shape != (count, 2) or not np.isfinite(data).all():
            failure = "Input is not finite stereo PCM"
            return
        frames += count
        peak = max(peak, float(np.max(abs(data))))

    try:
        with sd.InputStream(
            device=source.id,
            samplerate=TARGET_RATE,
            channels=2,
            dtype="float32",
            blocksize=0,
            latency=0.1,
            extra_settings=sd.WasapiSettings(auto_convert=True),
            callback=receive,
        ):
            time.sleep(2)
    except Exception as error:
        failure = str(error)
    return {
        "device_id": source.id,
        "device_name": source.name,
        "frames": frames,
        "peak": peak,
        "overflows": overflows,
        "error": failure,
        "audio_saved": False,
        "audio_played": False,
        "passed": failure is None and frames >= TARGET_RATE and overflows == 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--source", type=int)
    parser.add_argument("--destination", type=int)
    parser.add_argument(
        "--all-outputs",
        action="store_true",
        help="Use source for all other outputs, plus one reverse route",
    )
    parser.add_argument("--check-inputs", action="store_true")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    outputs = available_outputs()
    if args.list:
        for device in outputs:
            print(device.id, device.name)
        sys.exit(0)
    if (
        args.report is None
        or args.source is None
        or (args.destination is None and not args.all_outputs)
    ):
        parser.error("--source, --report and --destination or --all-outputs are required")
    args.report = requested_report_path(args.report)
    source = next(d for d in outputs if d.id == args.source)
    destinations = (
        [d for d in outputs if d.id != source.id]
        if args.all_outputs
        else [next(d for d in outputs if d.id == args.destination)]
    )
    routes = [(source, d) for d in destinations]
    if args.all_outputs and destinations:
        routes.append((destinations[0], source))
    for src, dst in routes:
        if src.endpoint_id is None or dst.endpoint_id is None:
            parser.error("Both endpoint identities must be known")
        if src.endpoint_id == dst.endpoint_id:
            parser.error("Source and destination must be different")
    results = []
    inputs = []

    def save():
        args.report.write_text(
            json.dumps(
                {"synthetic_output_tests": True, "cases": results, "input_checks": inputs},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    for src, dst in routes:
        for preset in ("k_bypass", "k_hall"):
            result = probe(src, dst, preset)
            results.append(result)
            save()
            print(
                json.dumps(
                    {
                        "source": src.name,
                        "destination": dst.name,
                        "preset": preset,
                        "passed": result["passed"],
                        "output_tones": result.get("output_tones"),
                        "error": result["diagnostics"]["error"],
                    },
                    ensure_ascii=True,
                ),
                flush=True,
            )
    if args.check_inputs:
        for source in available_sources():
            if source.kind == "input":
                result = probe_input(source)
                inputs.append(result)
                save()
                print(json.dumps(result, ensure_ascii=True), flush=True)
    sys.exit(0 if all(r["passed"] for r in results + inputs) else 1)
