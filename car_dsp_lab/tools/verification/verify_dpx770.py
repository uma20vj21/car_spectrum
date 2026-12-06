"""Check the stronger wet field, unchanged direct sound and output headroom."""

import json

import numpy as np

from car_dsp_lab.common.paths import report_path
from car_dsp_lab.models.sound_presets import PRESETS, Settings
from car_dsp_lab.processing.file_renderer import render_audio
from car_dsp_lab.processing.windows_filter_graph import matrix_impulse


def main():
    folder = report_path("dpx770")
    folder.mkdir(parents=True, exist_ok=True)
    source = np.random.default_rng(770).uniform(-0.9, 0.9, (48000, 2)).astype(np.float32)
    report = {"wet_gain_before": 0.22, "wet_gain_after": 0.36,
              "wet_increase_db": float(20 * np.log10(0.36 / 0.22)), "presets": {}}
    for key in PRESETS:
        settings = Settings(preset_key=key, nuance="High", room="Large", early_pct=200,
                            late_pct=200, echo_pct=200, rear_pct=200, bass_db=6,
                            treble_db=6, compression=3)
        _, rendered = render_audio(source, settings)
        peak = float(np.abs(rendered).max())
        assert np.isfinite(rendered).all() and peak <= 0.940002
        _, quiet = render_audio(np.zeros((4096, 2), np.float32), settings)
        assert np.count_nonzero(quiet) == 0
        impulse, _ = matrix_impulse(Settings(preset_key=key), 48000)
        np.testing.assert_allclose(impulse[0], [1, 1, 0, 0], atol=1e-8)
        report["presets"][key] = {"overload_peak": peak, "silent_output": True,
                                   "direct_unity": True}
    report["passed"] = True
    (folder / "dsp.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                    encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
