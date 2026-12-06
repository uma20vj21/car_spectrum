"""Check a dry beep in Windows loopback, keeping only numerical measurements."""

import json
import time

import numpy as np

from car_dsp_lab.audio.button_sound import ButtonSound
from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.common.runtime_logging import configure_logging
from car_dsp_lab.models.sound_presets import Settings
from car_dsp_lab.windows.playback_session import WindowsInsertSession


def main():
    runtime = configure_logging(filename="beep_verification.log")
    session = WindowsInsertSession(Settings(preset_key="k_church"), lambda *_: None)
    sound = ButtonSound()
    report = {"audio_saved": False, "physical_listening": False, "programs": {}}

    def wait_applied():
        end = time.monotonic() + 12
        while session.applied_generation != session.generation:
            if session.failure:
                raise RuntimeError(session.failure)
            if time.monotonic() > end:
                raise TimeoutError("DSP attachment timed out")
            time.sleep(.02)

    def record(seconds):
        end = time.monotonic() + seconds
        chunks, previous = [], -1
        while time.monotonic() < end:
            stamp = session.last_capture_time
            if stamp != previous and session.last_block is not None:
                previous = stamp
                chunks.append(session.last_block.copy())
            time.sleep(.001)
        return np.concatenate(chunks) if chunks else np.zeros((0, 2))

    try:
        session.start()
        wait_applied()
        time.sleep(.8)
        background = record(.5)
        if len(background) and float(np.max(abs(background))) > .0002:
            report["skipped"] = "Other audio is playing; no samples were stored."
            return
        for key in ("k_church", "k_bypass"):
            session.request_settings(Settings(preset_key=key))
            wait_applied()
            time.sleep(.4)
            sound.play(post_dsp=True)
            pcm = record(1.5)
            peak = float(np.max(abs(pcm))) if len(pcm) else 0
            active = np.flatnonzero(np.max(abs(pcm), axis=1) > max(peak * .005, 1e-6))
            span = (active[-1] - active[0] + 1) / session.endpoint.rate if len(active) else 0
            report["programs"][key] = {"peak": peak, "audible_seconds": span,
                                        "passed": peak > .0001 and .045 <= span <= .085}
        report["passed"] = all(item["passed"] for item in report["programs"].values())
        assert report["passed"], report
    finally:
        sound.close()
        session.stop()
        target = PROJECT_ROOT / "reports/refinement/beep_output.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, indent=2), encoding="utf-8")
        runtime.close()


if __name__ == "__main__":
    main()
