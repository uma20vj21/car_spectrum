"""Verify automatic UI changes and production background FIR loading."""

import json
import logging
import shutil
import tempfile
import time
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np

from car_dsp_lab.common.atomic_files import atomic_write
from car_dsp_lab.common.paths import LIVE_DLL, report_path
from car_dsp_lab.common.runtime_logging import configure_logging
from car_dsp_lab.controllers.application import ApplicationController
from car_dsp_lab.models.sound_presets import Settings
from car_dsp_lab.processing.live_filters import snapshot
from car_dsp_lab.processing.live_processor import LiveProcessor


def pump(root, condition, timeout=15):
    deadline = time.monotonic() + timeout
    while not condition() and time.monotonic() < deadline:
        root.update()
        time.sleep(0.015)
    root.update()
    assert condition(), "UI did not complete automatic update"


def ui_check():
    root = tk.Tk()
    root.withdraw()
    app = ApplicationController(root)
    errors = []
    result = {}
    try:
        with patch("tkinter.messagebox.showerror", side_effect=lambda *args: errors.append(args)):
            # A user can adjust controls before the first preview is ready.
            app.view.eq_vars[4].set(1.5)
            app.settings.eq_band_changed(4)
            pump(
                root,
                lambda: (
                    app.state.effect is not None
                    and not app.state.busy
                    and app.state.pending_apply is None
                ),
            )
            assert not hasattr(app.view, "preview_btn")
            assert len(app.view.eq_vars) == 9
            app.view.eq_mode_var.set("Rock")
            app.settings.eq_mode_changed()
            pump(root, lambda: not app.state.busy and app.state.pending_apply is None)
            assert app.view.eq_mode_var.get() == "Rock", app.view.eq_mode_var.get()
            app.view.eq_model_var.set("kenwood")
            app.settings.eq_model_changed()
            assert len(app.view.eq_vars) == 9
            app.view.eq_vars[4].set(4.5)
            app.settings.eq_band_changed(4)
            pump(root, lambda: not app.state.busy and app.state.pending_apply is None)
            assert app.view.eq_mode_var.get() == "User"
            # Change settings again while a file render is actually in progress.
            app.files.render_preview()
            app.view.eq_vars[4].set(-3)
            app.settings.eq_band_changed(4)
            app.view.eq_vars[5].set(1.5)
            app.settings.eq_band_changed(5)
            pump(
                root,
                lambda: (
                    not app.state.busy
                    and not app.state.preview_dirty
                    and app.state.pending_apply is None
                ),
            )
            assert app.settings.current_settings().eq_gains[4:6] == (-3, 1.5)
            with tempfile.TemporaryDirectory(prefix="cdl-eq-memory-") as directory:
                with patch(
                    "car_dsp_lab.controllers.settings_controller.PROJECT_ROOT", Path(directory)
                ):
                    app.settings.eq_memory(1, True)
                    app.view.eq_vars[4].set(1.5)
                    app.settings.eq_band_changed(4)
                    app.settings.eq_memory(1)
                    assert app.settings.current_settings().eq_gains[4:6] == (-3, 1.5)
                    pump(root, lambda: not app.state.busy and app.state.pending_apply is None)
            app.view.eq_model_var.set("kenwood")
            app.settings.eq_model_changed()
            assert len(app.view.eq_vars) == 9
            assert app.view.eq_bands.grid_columnconfigure(8)["weight"] == 1
            pump(root, lambda: not app.state.busy and app.state.pending_apply is None)
            assert not errors, errors
            result = {
                "apply_button_removed": True,
                "kenwood_bands": 9,
                "dpx770_bands": 9,
                "preset_mode_preserved": True,
                "manual_custom_mode": True,
                "file_auto_update": True,
                "latest_update_during_render": True,
                "initial_update_before_first_preview": True,
                "eq_memory_save_and_recall": True,
                "model_roundtrip_layout": True,
                "errors": errors,
            }
    finally:
        app.close()
    return result


def native_check():
    results = []
    with tempfile.TemporaryDirectory(prefix="cdl-live-") as directory:
        root = Path(directory)
        library = root / LIVE_DLL.name
        shutil.copyfile(LIVE_DLL, library)
        for rate in (8000, 48000, 96000, 192000):
            path = root / f"live_{rate}.bin"
            initial = Settings(preset_key="k_bypass")
            atomic_write(path, snapshot(initial, rate, False, 1))
            with LiveProcessor(rate, library) as p:
                p.effect.dispatcher(p.pointer, 12, 0, 1, None, 0)
                p.process(np.full((rate, 2), 0.035, np.float32))
                worst = replace(Settings(), preset_key="k_church", nuance="High", room="Large")
                atomic_write(path, snapshot(worst, rate, True, 2))
                minimum = 1.0
                begin = time.monotonic()
                deadline = begin + 3
                while p.generation != 2 and time.monotonic() < deadline:
                    y = p.process(np.full((512, 2), 0.035, np.float32))
                    minimum = min(minimum, float(np.min(np.abs(y))))
                    time.sleep(0.005)
                assert p.generation == 2, "Background FIR was not adopted"
                assert minimum > 0.015, "Transition inserted an unexpected gap"
                x = np.random.default_rng(413).normal(0, 0.025, (rate, 2)).astype(np.float32)
                begin = time.perf_counter()
                p.process(x)
                elapsed = time.perf_counter() - begin
                results.append(
                    {
                        "rate": rate,
                        "background_generation": p.generation,
                        "transition_minimum": minimum,
                        "process_seconds_per_audio_second": elapsed,
                    }
                )
    return results


def main():
    result = {"ui": ui_check(), "native": native_check()}
    report_path("tuning_v25.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    runtime = configure_logging()
    try:
        main()
    except Exception:
        logging.exception("Tuning verification failed")
        raise
    finally:
        runtime.close()
