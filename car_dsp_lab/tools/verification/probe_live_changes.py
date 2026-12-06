"""Check live APO changes with quiet synthetic tones; never save captured audio."""

import ctypes
import json
import logging
import threading
import time
from dataclasses import replace

import numpy as np
import soundcard as sc
import sounddevice as sd

from car_dsp_lab.audio.playback_devices import available_outputs
from car_dsp_lab.common.paths import report_path
from car_dsp_lab.common.runtime_logging import configure_logging
from car_dsp_lab.models.sound_presets import Settings
from car_dsp_lab.windows.default_device import default_endpoint
from car_dsp_lab.windows.playback_session import WindowsInsertSession


def wait_applied(session):
    deadline = time.monotonic() + 10
    while session.applied_generation != session.generation and time.monotonic() < deadline:
        if session.failure:
            raise RuntimeError(session.failure)
        time.sleep(0.02)
    if session.applied_generation != session.generation:
        raise RuntimeError("Live DSP update timed out")


def tree_state(root):
    return {
        str(p.relative_to(root)): (p.stat().st_mtime_ns, p.read_bytes())
        for p in root.rglob("*")
        if p.is_file()
    }


def main():
    endpoint = default_endpoint()
    destination = next(d for d in available_outputs() if d.endpoint_id == endpoint.id)
    rate = endpoint.rate
    settings = Settings(preset_key="k_bypass")
    session = WindowsInsertSession(settings, lambda *args: None)
    captured, errors, output_status = [], [], []
    ready, stop = threading.Event(), threading.Event()
    frames_sent = 0

    def output(outdata, frames, timing, status):
        nonlocal frames_sent
        if status:
            output_status.append(str(status))
        t = (np.arange(frames) + frames_sent) / rate
        outdata[:, 0] = 0.009 * np.sin(2 * np.pi * 420 * t)
        outdata[:, 1] = 0.009 * np.sin(2 * np.pi * 1260 * t)
        frames_sent += frames

    def capture():
        initialized = False
        try:
            result = ctypes.windll.ole32.CoInitializeEx(None, 0)
            if result not in (0, 1):
                raise RuntimeError(f"COM failed: {result:#x}")
            initialized = True
            microphone = sc.get_microphone(id=endpoint.id, include_loopback=True)
            with microphone.recorder(samplerate=rate, channels=[0, 1], blocksize=1024) as recorder:
                ready.set()
                while not stop.is_set():
                    captured.append((time.monotonic(), recorder.record(numframes=256).copy()))
        except Exception as error:
            errors.append(str(error))
            ready.set()
        finally:
            if initialized:
                ctypes.windll.ole32.CoUninitialize()

    worker = threading.Thread(target=capture)
    worker.start()
    try:
        if not ready.wait(5) or errors:
            raise RuntimeError(str(errors) or "Output capture timed out")
        with sd.OutputStream(
            device=destination.id,
            samplerate=rate,
            channels=2,
            dtype="float32",
            blocksize=512,
            callback=output,
            extra_settings=sd.WasapiSettings(auto_convert=True),
        ):
            session.start()
            wait_applied(session)
            time.sleep(1)
            before = tree_state(session.store.root)
            begin = time.monotonic()
            changes = []
            for preset in ("p_studio", "k_church", "k_bypass", "k_hall"):
                session.request_settings(replace(settings, preset_key=preset))
                wait_applied(session)
                time.sleep(0.65)
                changes.append(preset)
            for enabled in (False, True):
                session.set_effect(enabled)
                wait_applied(session)
                time.sleep(0.65)
                changes.append(f"effect={enabled}")
            session.request_settings(
                replace(settings, eq_mode="User", eq_gains=(0, 0, 0, 0, 6, 0, 0, 0, 0))
            )
            wait_applied(session)
            time.sleep(1)
            end = time.monotonic()
            unchanged = tree_state(session.store.root) == before
            if default_endpoint() != endpoint:
                raise RuntimeError("Default endpoint changed during validation")
    finally:
        stop.set()
        worker.join(timeout=3)
        session.stop()
    blocks = [x for stamp, x in captured if begin <= stamp <= end]
    if errors or not blocks:
        raise RuntimeError(str(errors) or "No steady playback captured")
    rms = np.array([np.sqrt(np.mean(x.astype(np.float64) ** 2)) for x in blocks])
    median = float(np.median(rms))
    silent = int(np.count_nonzero(rms < max(1e-6, median * 0.2)))
    eq_blocks = [x for stamp, x in captured if end - 0.4 <= stamp <= end]
    y = np.concatenate(eq_blocks)
    # EQ at 1 kHz must change the balance of the 420/1260 Hz test tones.
    eq_ratio_db = float(20 * np.log10(np.linalg.norm(y[:, 1]) / np.linalg.norm(y[:, 0])))
    result = {
        "endpoint": endpoint.__dict__,
        "source": "quiet 420/1260 Hz synthetic tones",
        "audio_saved": False,
        "changes": changes + ["graphic EQ"],
        "config_tree_unchanged_during_updates": unchanged,
        "runtime_outside_config_tree": not session.store.runtime.resolve().is_relative_to(
            session.store.root.resolve()
        ),
        "window_frames": 256,
        "window_ms": 256 / rate * 1000,
        "minimum_rms": float(rms.min()),
        "median_rms": median,
        "low_signal_windows": silent,
        "eq_tone_balance_db": eq_ratio_db,
        "output_callback_status": output_status,
        "capture_errors": errors,
        "passed": unchanged
        and silent == 0
        and median > 1e-5
        and eq_ratio_db > 2
        and not output_status,
    }
    report_path("live_changes_v25.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    assert result["passed"], "Live preset transition or independent EQ failed"


if __name__ == "__main__":
    runtime = configure_logging(filename="live_changes.log")
    try:
        main()
    except Exception:
        logging.exception("Live change probe failed")
        raise
    finally:
        runtime.close()
