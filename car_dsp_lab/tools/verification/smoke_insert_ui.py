"""Hidden GUI smoke test of our own app, including real default-endpoint setup."""

import ctypes
import json
import logging
import time
import tkinter as tk
from unittest.mock import patch

from car_dsp_lab.common.paths import report_path
from car_dsp_lab.common.runtime_logging import configure_logging
from car_dsp_lab.controllers.application import ApplicationController


def main():
    root = tk.Tk()
    root.withdraw()
    app = ApplicationController(root)
    failures = []
    app.pc_audio.show_pc_setup = lambda reason: failures.append(reason)
    report = {}
    try:
        deadline = time.monotonic() + 12
        while app.state.effect is None and time.monotonic() < deadline:
            root.update()
            time.sleep(0.025)
        if app.state.effect is None:
            raise RuntimeError("Demo initialization failed")
        cycles = []
        # The first worker imports SoundCard. Subsequent workers must initialize
        # their own COM apartment rather than relying on that original worker.
        with patch(
            "tkinter.messagebox.showerror",
            side_effect=lambda title, message: failures.append(message),
        ):
            for preset_key in ("p_studio", "k_stadium", "k_church"):
                app.pc_audio.configure_pc_audio()
                session = app.state.live
                deadline = time.monotonic() + 8
                while (
                    app.state.live is not None
                    and (session.applied_generation < 0 or session.frames_played < 2048)
                    and time.monotonic() < deadline
                ):
                    root.update()
                    time.sleep(0.025)
                root.update()
                if (
                    failures
                    or app.state.live is None
                    or session.applied_generation < 0
                    or session.frames_played < 2048
                ):
                    raise RuntimeError(
                        str(failures)
                        or session.failure
                        or session.monitor_error
                        or "PC audio startup failed"
                    )
                generation = session.generation
                app.view.preset_var.set(
                    next(name for name, key in app.view.mode_map.items() if key == preset_key)
                )
                app.settings.preset_changed()
                deadline = time.monotonic() + 8
                while (
                    app.state.live is not None
                    and (
                        session.generation == generation
                        or session.applied_generation != session.generation
                    )
                    and time.monotonic() < deadline
                ):
                    root.update()
                    time.sleep(0.025)
                if (
                    failures
                    or app.state.live is None
                    or session.settings.preset_key != preset_key
                    or session.applied_generation != session.generation
                ):
                    raise RuntimeError(str(failures) or "Preset change failed")
                report = {
                    "pc_audio_started": True,
                    "preset_change_applied": True,
                    "console_window_present": bool(ctypes.windll.kernel32.GetConsoleWindow()),
                    "device_selection_dialog_count": len(
                        [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
                    ),
                    "same_input_output": session.diagnostics()["source_endpoint"]
                    == session.diagnostics()["destination_endpoint"],
                    "status": app.view.status.cget("text"),
                    "diagnostics": session.diagnostics(),
                }
                app.playback.stop()
                report["returned_to_file_mode"] = (
                    app.state.live is None and app.view.pc_btn.cget("text") == "PC音声DSPを開始"
                )
                report["filters_disabled_on_stop"] = (
                    "VSTPlugin:" not in session.store.active.read_text()
                )
                if session.thread.is_alive() or not report["filters_disabled_on_stop"]:
                    raise RuntimeError("PC audio shutdown failed")
                cycles.append(report.copy())
        report["startup_stop_cycles"] = cycles
        report["repeated_startup_passed"] = len(cycles) == 3
    finally:
        app.close()
    report_path("windows_insert_ui_smoke.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    runtime = configure_logging()
    try:
        main()
    except Exception:
        logging.exception("Windowless GUI smoke test failed")
        raise
    finally:
        runtime.close()
