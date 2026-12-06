"""Check real EQ-only activation and continuous mode changes with quiet tones."""

import ctypes
import json
import logging
import threading
import time

import numpy as np
import soundcard as sc
import sounddevice as sd

from car_dsp_lab.audio.playback_devices import available_outputs
from car_dsp_lab.common.atomic_files import atomic_write
from car_dsp_lab.common.paths import PROJECT_ROOT, report_path
from car_dsp_lab.common.runtime_logging import configure_logging
from car_dsp_lab.controllers.lab_controller import LabController
from car_dsp_lab.windows.default_device import default_endpoint

LOGGER = logging.getLogger(__name__)


def main():
    report_path("independent_audio").mkdir(parents=True, exist_ok=True)
    saved = {}
    for name in ("app_settings", "user_settings"):
        path = PROJECT_ROOT / f"backups/{name}.json"
        saved[path] = path.read_bytes() if path.exists() else None
    endpoint = default_endpoint()
    destination = next(d for d in available_outputs() if d.endpoint_id == endpoint.id)
    rate = endpoint.rate
    lab = LabController(capture=False)
    lab.capture_enabled = True
    captured, errors, output_status = [], [], []
    ready, stop = threading.Event(), threading.Event()
    frames_sent = 0
    report = {
        "source": "quiet 83/8033 Hz synthetic tones",
        "audio_saved": False,
        "endpoint": endpoint.__dict__,
    }

    def output(outdata, frames, timing, status):
        nonlocal frames_sent
        if status:
            output_status.append(str(status))
        t = (np.arange(frames) + frames_sent) / rate
        outdata[:, 0] = 0.009 * np.sin(2 * np.pi * 83 * t)
        outdata[:, 1] = 0.009 * np.sin(2 * np.pi * 8033 * t)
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
            LOGGER.exception("Output capture failed")
            errors.append(str(error))
            ready.set()
        finally:
            if initialized:
                ctypes.windll.ole32.CoUninitialize()

    def applied():
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            lab.poll()
            if lab.error:
                raise RuntimeError(lab.error)
            if lab.live and lab.live.applied_generation == lab.live.generation:
                return
            time.sleep(0.02)
        raise RuntimeError("Independent audio activation timed out")

    def window():
        time.sleep(0.8)
        end = time.monotonic()
        return np.concatenate([x for stamp, x in captured if end - 0.5 <= stamp <= end])

    def amplitudes(data):
        # Fit each test frequency rather than measuring unrelated music RMS.
        t = np.arange(len(data)) / rate
        values = []
        for channel, frequency in enumerate((83, 8033)):
            basis = np.column_stack(
                (
                    np.sin(2 * np.pi * frequency * t),
                    np.cos(2 * np.pi * frequency * t),
                    np.ones(len(t)),
                )
            )
            fit = np.linalg.lstsq(basis, data[:, channel], rcond=None)[0]
            values.append(float(np.hypot(*fit[:2])))
        return np.array(values)

    worker = threading.Thread(target=capture)
    try:
        lab.update_settings(
            {
                "preset_key": "k_bypass",
                "eq_model": "kenwood",
                "eq_mode": "Flat",
                "bass_db": 0,
                "treble_db": 0,
                "compression": 0,
            }
        )
        worker.start()
        if not ready.wait(5) or errors:
            raise RuntimeError(str(errors) or "Capture timed out")
        with sd.OutputStream(
            device=destination.id,
            samplerate=rate,
            channels=2,
            dtype="float32",
            blocksize=512,
            callback=output,
            extra_settings=sd.WasapiSettings(auto_convert=True),
        ):
            baseline = amplitudes(window())
            lab.update_settings({"eq_gains": [6, 0, 0, 0, 0, 0, 0, 0, 0]})
            applied()
            session = lab.live
            report["eq_only_started"] = session is not None and not lab.selection.dsp_enabled
            eq = amplitudes(window())
            report["eq_gain_db"] = (20 * np.log10(eq / baseline)).tolist()
            begin = time.monotonic()
            lab.cycle_dsp()
            applied()
            window()
            lab.toggle_pc()
            applied()
            stopped = amplitudes(window())
            end = time.monotonic()
            report["same_session_after_start_stop"] = lab.live is session
            report["eq_retained_after_dsp_stop_db"] = (20 * np.log10(stopped / baseline)).tolist()
            report["dsp_off_eq_remains"] = not lab.selection.dsp_enabled and any(
                session.settings.eq_gains
            )
            rms = np.array(
                [
                    np.sqrt(np.mean(x.astype(np.float64) ** 2))
                    for stamp, x in captured
                    if begin <= stamp <= end
                ]
            )
            report["low_signal_windows"] = int(np.count_nonzero(rms < np.median(rms) * 0.2))
            report["window_ms"] = 256 / rate * 1000
            report["beep_file_exists"] = lab.button_sound.path.exists()
            lab.key_sound()
            time.sleep(0.15)
            lab.update_user_settings({"key_sounds": False})
            lab.key_sound()
            report["beep_off"] = not lab.user_settings.key_sounds
            if default_endpoint() != endpoint:
                raise RuntimeError("Output changed during check")
        report["capture_errors"] = errors
        report["output_callback_status"] = output_status
        report["passed"] = (
            report["eq_only_started"]
            and report["same_session_after_start_stop"]
            and report["dsp_off_eq_remains"]
            and report["eq_gain_db"][0] > 3
            and abs(report["eq_gain_db"][1]) < 0.5
            and abs(report["eq_retained_after_dsp_stop_db"][0] - report["eq_gain_db"][0]) < 0.5
            and report["low_signal_windows"] == 0
            and not errors
            and not output_status
        )
    except Exception as error:
        report.update(passed=False, error=str(error))
        LOGGER.exception("Independent audio check failed")
    finally:
        stop.set()
        if worker.is_alive():
            worker.join(timeout=3)
        lab.close()
        for path, data in saved.items():
            if data is None:
                path.unlink(missing_ok=True)
            else:
                atomic_write(path, data)
        report_path("independent_audio/live_output.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    assert report["passed"], "EQ-only activation or seamless soundfield change failed"


if __name__ == "__main__":
    runtime = configure_logging(filename="independent_audio_live.log")
    try:
        main()
    finally:
        runtime.close()
