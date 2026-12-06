"""Test the same-default-device DSP insert with quiet synthetic audio only."""

from pathlib import Path
import json
import ctypes
import threading
import time

import numpy as np
from scipy.signal import correlate, fftconvolve, butter, sosfilt
import soundcard as sc
import sounddevice as sd

BASE = Path(__file__).resolve().parents[2]
from car_dsp_lab.processing.windows_filter_graph import matrix_impulse
from car_dsp_lab.audio.playback_devices import available_outputs
from car_dsp_lab.models.sound_presets import Settings
from car_dsp_lab.windows.playback_session import WindowsInsertSession
from car_dsp_lab.windows.default_device import default_endpoint
from car_dsp_lab.processing.native_dynamics import Dynamics
from car_dsp_lab.common.paths import report_path


def main():
    settings = Settings()
    endpoint = default_endpoint()
    reports = []
    session = WindowsInsertSession(settings, lambda kind, message: reports.append([kind, message]))
    session.start()
    results = []
    try:
        deadline = time.monotonic() + 10
        while (
            session.applied_generation < 0 and not session.failure and time.monotonic() < deadline
        ):
            time.sleep(0.05)
        if session.failure or session.applied_generation < 0:
            raise RuntimeError(session.failure or "DSP setup timeout")
        rate = endpoint.rate
        destination = next(d for d in available_outputs() if d.endpoint_id == endpoint.id)
        ir, gain = matrix_impulse(settings, rate)
        rng = np.random.default_rng(721)
        source = np.zeros((rate * 4, 2), dtype=np.float32)
        burst = sosfilt(
            butter(6, 3500, fs=rate, output="sos"), rng.normal(0, 0.012, (rate // 2, 2)), axis=0
        )
        fade = int(0.020 * rate)
        envelope = np.ones(len(burst))
        envelope[:fade] = np.sin(np.linspace(0, np.pi / 2, fade)) ** 2
        envelope[-fade:] = envelope[:fade][::-1]
        source[rate // 4 : rate // 4 + len(burst)] = burst * envelope[:, None]
        for enabled in (False, True):
            session.set_effect(enabled)
            deadline = time.monotonic() + 8
            while (
                session.applied_generation != session.generation
                and not session.failure
                and time.monotonic() < deadline
            ):
                time.sleep(0.025)
            if session.failure:
                raise RuntimeError(session.failure)
            time.sleep(0.5)  # APO configuration reload/crossfade.
            captured = []
            stop = threading.Event()
            ready = threading.Event()
            failure = []

            def capture():
                initialized = False
                try:
                    result = ctypes.windll.ole32.CoInitializeEx(None, 0)
                    if result not in (0, 1):
                        raise RuntimeError(f"COM initialization failed: {result:#x}")
                    initialized = True
                    microphone = sc.get_microphone(id=endpoint.id, include_loopback=True)
                    with microphone.recorder(
                        samplerate=rate, channels=[0, 1], blocksize=1024
                    ) as recorder:
                        ready.set()
                        while not stop.is_set():
                            captured.append(recorder.record(numframes=1024).copy())
                except Exception as error:
                    failure.append(str(error))
                    ready.set()
                finally:
                    if initialized:
                        ctypes.windll.ole32.CoUninitialize()

            worker = threading.Thread(target=capture)
            worker.start()
            try:
                if not ready.wait(5) or failure:
                    raise RuntimeError(str(failure) or "Capture timeout")
                time.sleep(0.25)
                with sd.OutputStream(
                    device=destination.id,
                    samplerate=rate,
                    channels=2,
                    dtype="float32",
                    blocksize=1024,
                    extra_settings=sd.WasapiSettings(auto_convert=True),
                ) as stream:
                    stream.write(source)
                time.sleep(0.3)
            finally:
                stop.set()
                worker.join(timeout=3)
            if failure or not captured:
                raise RuntimeError(str(failure) or "No output captured")
            observed = np.concatenate(captured)
            if enabled:
                expected = np.column_stack(
                    [
                        fftconvolve(source[:, 0], ir[:, 0])[: len(source)]
                        + fftconvolve(source[:, 1], ir[:, 2])[: len(source)],
                        fftconvolve(source[:, 1], ir[:, 1])[: len(source)]
                        + fftconvolve(source[:, 0], ir[:, 3])[: len(source)],
                    ]
                ).astype(np.float32)
            else:
                expected = source * gain
            dynamics = Dynamics(rate, match=enabled)
            try:
                expected = dynamics.process(expected, block=1024, reference=source)
            finally:
                dynamics.close()
            lag = int(
                np.argmax(correlate(observed[:, 0], expected[:, 0], mode="full", method="fft"))
                - len(expected)
                + 1
            )
            start = max(0, lag)
            reference_start = max(0, -lag)
            count = min(len(expected) - reference_start, len(observed) - start)
            reference = expected[reference_start : reference_start + count].astype(np.float64)
            measured = observed[start : start + count].astype(np.float64)
            correlations, errors, gains = [], [], []
            for ch in range(2):
                fit = np.linalg.lstsq(
                    np.column_stack([reference[:, ch], np.ones(count)]), measured[:, ch], rcond=None
                )[0]
                fitted = reference[:, ch] * fit[0] + fit[1]
                correlations.append(float(np.corrcoef(reference[:, ch], measured[:, ch])[0, 1]))
                errors.append(
                    float(
                        np.linalg.norm(measured[:, ch] - fitted)
                        / max(np.linalg.norm(measured[:, ch] - fit[1]), 1e-20)
                    )
                )
                gains.append(float(fit[0]))
            results.append(
                {
                    "effect_enabled": enabled,
                    "correlation": correlations,
                    "relative_error": errors,
                    "observed_gain": gains,
                    "observed_peak": float(np.max(np.abs(observed))),
                    "passed": min(correlations) > 0.999
                    and max(errors) < 0.015
                    and min(gains) > 0.001,
                }
            )
        if default_endpoint() != endpoint:
            raise RuntimeError("Windows default device changed during this probe")
    finally:
        session.stop()
        report = {
            "endpoint": endpoint.__dict__,
            "same_input_and_output": True,
            "source": "quiet synthetic noise burst",
            "audio_saved": False,
            "tests": results,
            "events": reports,
            "diagnostics": session.diagnostics(),
        }
        report_path("windows_default_insert_probe.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    print(json.dumps(results, indent=2))
    if not results or not all(result["passed"] for result in results):
        raise SystemExit("The default-device DSP output did not match the expected signal.")


if __name__ == "__main__":
    main()
