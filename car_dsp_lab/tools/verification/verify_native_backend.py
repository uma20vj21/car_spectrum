"""Exercise the UI pipe protocol and real loopback without leaving DSP enabled."""

import json
import os
import queue
import subprocess
import sys
import threading
import time

import numpy as np
import sounddevice as sd

from car_dsp_lab.audio.playback_devices import available_outputs
from car_dsp_lab.common.paths import PROJECT_ROOT, report_path
from car_dsp_lab.windows.default_device import default_endpoint, installation_path


def main():
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--report", default="windows_merge")
    task_report = parser.parse_args().report
    if task_report not in ("windows_merge", "dpx7000", "dpx770"):
        raise ValueError("Unknown verification output directory")
    report_path(task_report).mkdir(parents=True, exist_ok=True)
    saved = PROJECT_ROOT / "backups/app_settings.json"
    previous = saved.read_bytes() if saved.exists() else None
    output = queue.Queue()
    started = time.monotonic()
    process = subprocess.Popen(
        [sys.executable, "-m", "car_dsp_lab", "--backend"],
        cwd=PROJECT_ROOT,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        env=os.environ | {"PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"},
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    thread = threading.Thread(
        target=lambda: [output.put(json.loads(line)) for line in process.stdout], daemon=True
    )
    thread.start()
    report = {
        "checks": [],
        "frames": 0,
        "signal_frames": 0,
        "maximum_peak": 0.0,
        "maximum_display_level": 0.0,
    }
    request_id = 0

    def wait(predicate, timeout=20):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            message = output.get(timeout=max(0.01, deadline - time.monotonic()))
            if message.get("event") == "spectrum":
                report["frames"] += 1
                report["maximum_peak"] = max(report["maximum_peak"], message["peak"])
                report["maximum_display_level"] = max(
                    report["maximum_display_level"], max(message["levels"])
                )
                if max(message["levels"]) > 0:
                    report["signal_frames"] += 1
            if predicate(message):
                return message
        raise TimeoutError("Backend response timed out")

    def command(method, params=None):
        nonlocal request_id
        request_id += 1
        process.stdin.write(
            json.dumps({"id": request_id, "method": method, "params": params or {}}) + "\n"
        )
        process.stdin.flush()
        response = wait(lambda m: m.get("id") == request_id)
        if response.get("error"):
            raise RuntimeError(response["error"])
        report["checks"].append(method)
        return response

    try:
        ready = wait(lambda m: m.get("event") == "ready")
        report["ready_seconds"] = round(time.monotonic() - started, 3)
        report["preset_count"] = len(ready["catalog"]["presets"])
        report_path(f"{task_report}/catalog.json").write_text(
            json.dumps(ready["catalog"], ensure_ascii=False, indent=2), encoding="utf-8"
        )
        wait(lambda m: m.get("event") == "state" and m["state"]["sample_rate"] is not None)
        # Quiet generated tone checks that the spectrum is responding to real output.
        rate = 48000
        t = np.arange(rate * 2) / rate
        signal = (0.004 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
        endpoint = default_endpoint()
        destination = next(d for d in available_outputs() if d.endpoint_id == endpoint.id)
        sd.play(
            np.column_stack((signal, signal)),
            rate,
            device=destination.id,
            extra_settings=sd.WasapiSettings(auto_convert=True),
        )
        wait(lambda m: m.get("event") == "spectrum" and max(m["levels"]) > 0)
        sd.wait()
        report["real_output_spectrum"] = True
        command("demo")
        wait(
            lambda m: (
                m.get("event") == "state" and not m["state"]["busy"] and m["state"]["file_loaded"]
            )
        )
        command("settings", {"preset_key": "p_studio", "eq_model": "kenwood"})
        wait(lambda m: m.get("event") == "state" and not m["state"]["busy"])
        command("preview", {"start": 1, "length": 5})
        wait(lambda m: m.get("event") == "state" and not m["state"]["busy"])
        command("compare")
        export = report_path(f"{task_report}/processed.wav")
        command("export", {"path": str(export)})
        wait(lambda m: m.get("event") == "state" and not m["state"]["busy"])
        if not export.exists() or export.stat().st_size < 1000:
            raise RuntimeError("WAV export failed")
        report["wav_bytes"] = export.stat().st_size
        command("open_file", {"path": str(export)})
        wait(lambda m: m.get("event") == "state" and not m["state"]["busy"])
        command("source", {"source": "pc"})
        command("pc_toggle")
        state = wait(
            lambda m: m.get("event") == "state" and (m["state"]["connected"] or m["state"]["error"])
        )["state"]
        if not state["connected"]:
            raise RuntimeError(state["error"])
        command("settings", {"preset_key": "k_hall"})
        wait(lambda m: m.get("event") == "state" and m["state"]["configuration_applied"])
        command("compare")
        wait(lambda m: m.get("event") == "state" and m["state"]["configuration_applied"])
        command("pc_toggle")
        report["pc_dsp_start_update_ab_stop"] = True
        command("diagnostics")
        command("pc_toggle")
        wait(lambda m: m.get("event") == "state" and m["state"]["configuration_applied"])
    finally:
        sd.stop()
        process.stdin.close()  # Abrupt UI disappearance must also clean up DSP.
        try:
            report["backend_exit"] = process.wait(timeout=12)
        except subprocess.TimeoutExpired:
            process.kill()
            report["backend_exit"] = "timeout"
        report["elapsed_seconds"] = round(time.monotonic() - started, 2)
        config = installation_path() / "car_dsp_lab"
        report["eof_releases_active_dsp"] = not (config / "owner.json").exists() and "stopped" in (
            config / "active.txt"
        ).read_text("utf-8")
        report_path(f"{task_report}/backend.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if previous is not None:
            saved.write_bytes(previous)
        else:
            saved.unlink(missing_ok=True)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
