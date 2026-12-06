"""Measure sound-field tails and exercise ATT through the real Windows bridge."""

import json
import time

import numpy as np

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.sound_presets import PRESETS, Settings
from car_dsp_lab.processing.effect_impulse import _effect_ir
from car_dsp_lab.windows.media import MediaMonitor


def main():
    report = {"programs": {}, "physical_speaker_listening": False}
    for key, preset in PRESETS.items():
        impulse = _effect_ir(Settings(preset_key=key), 48000)
        energy = np.sum(impulse.astype(np.float64) ** 2, axis=1)
        nonzero = np.flatnonzero(energy > 1e-12)
        report["programs"][key] = {
            "name": preset.name,
            "first_reflection_ms": round(nonzero[0] / 48, 2) if len(nonzero) else None,
            "tail_seconds": round(len(impulse) / 48000, 3),
            "tail_band_hz": preset.tail_hz,
            "energy_after_200ms": float(energy[9600:].sum() / max(energy.sum(), 1e-12)),
            "energy_after_800ms": float(energy[38400:].sum() / max(energy.sum(), 1e-12)),
        }
    monitor = MediaMonitor()

    def wait_ready():
        deadline = time.monotonic() + 8
        while not monitor.state().get("volume_available"):
            if time.monotonic() > deadline:
                raise TimeoutError("Windows volume unavailable")
            time.sleep(.05)

    def command():
        monitor.request("att")
        action, error = monitor.results.get(timeout=10)
        assert action == "att" and error is None, error
        return monitor._volume_snapshot()

    try:
        monitor.start()
        wait_ready()
        original = monitor._volume_snapshot()
        lowered = command()
        expected = max(original["volume_min_db"], original["volume_db"] - 20)
        assert abs(lowered["volume_db"] - expected) < .6
        assert monitor.state()["att"]
        # Include several independent watch samples, not only the command reply.
        time.sleep(1.3)
        assert monitor.state()["att"]
        restored = command()
        assert abs(restored["volume_db"] - original["volume_db"]) < .6
        assert not monitor.state()["att"]
        command()
        monitor.close()
        after_close = monitor._volume_snapshot()
        assert abs(after_close["volume_db"] - original["volume_db"]) < .6
        report["att"] = {
            "original_db": original["volume_db"], "attenuated_db": lowered["volume_db"],
            "restored_db": restored["volume_db"], "close_restored_db": after_close["volume_db"],
            "watch_state_retained": True, "passed": True,
        }
    finally:
        monitor.close()
        folder = PROJECT_ROOT / "reports/refinement"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "measurements.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Sound-field measurements and Windows ATT passed.")


if __name__ == "__main__":
    main()
