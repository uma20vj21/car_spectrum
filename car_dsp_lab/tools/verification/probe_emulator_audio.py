"""Measure owned emulator PCM in Windows loopback; save numerical results only."""

import argparse
import json
import os
import subprocess
import time
import warnings
from pathlib import Path

import numpy as np
import soundcard as sc

ROOT = Path(__file__).resolve().parents[2]
STAGE = Path(os.environ["TEMP"]) / "car_dsp_android_app"
ADB = Path(os.environ["LOCALAPPDATA"]) / "Android/Sdk/platform-tools/adb.exe"


def adb(*args):
    return subprocess.check_output(
        [str(ADB), "-s", "emulator-5556", *args], creationflags=subprocess.CREATE_NO_WINDOW
    ).decode("utf-8", "replace")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", required=True, choices=["before", "after", "bridge"])
    parser.add_argument("--seconds", type=int, choices=[10, 30], default=10)
    options = parser.parse_args()
    if "car_dsp_phone_api36" not in adb("emu", "avd", "name"):
        raise RuntimeError("Use the owned CAR DSP LAB AVD")
    if STAGE.is_symlink() or (STAGE / "car_dsp_owner.txt").read_text(
        encoding="utf-8-sig"
    ).strip() != str(ROOT):
        raise RuntimeError("The staging folder is not owned")
    # Guard against another playing source. The instrumentation also checks this.
    if "state=PLAYING(3)" in adb("shell", "dumpsys", "media_session"):
        raise RuntimeError("Pause music before this synthetic test")
    test = (
        STAGE
        / "android/app/src/androidTest/kotlin/jp/cardsp/lab/car_spectrum/AudioStabilityProbe.kt"
    )
    if test.exists():
        raise RuntimeError("A probe is already staged")
    process = None
    report = {"audio_saved": False, "label": options.label, "rate": 48000}
    log = ROOT / f"logs/android_audio_probe_{options.label}.log"
    try:
        test.write_bytes((Path(__file__).parent / "android/AudioStabilityProbe.kt").read_bytes())
        # Only clear the fixture's distinctive marker by reading from a new logcat timestamp.
        since = adb("shell", "date '+%m-%d %H:%M:%S.000'").strip()
        env = os.environ | {
            "ANDROID_HOME": str(ADB.parents[1]),
            "ANDROID_SERIAL": "emulator-5556",
            "JAVA_HOME": r"C:\Program Files\Android\Android Studio\jbr",
        }
        with log.open("w", encoding="utf-8") as stream:
            process = subprocess.Popen(
                [
                    str(STAGE / "android/gradlew.bat"),
                    ":app:connectedFixtureAndroidTest",
                    "-Pandroid.testInstrumentationRunnerArguments.class=jp.cardsp.lab.car_spectrum.AudioStabilityProbe",
                    f"-Pandroid.testInstrumentationRunnerArguments.probe_seconds={options.seconds}",
                ],
                cwd=STAGE / "android",
                env=env,
                stdout=stream,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            deadline = time.monotonic() + 180
            while "AUDIO_STABILITY_READY" not in adb(
                "logcat", "-d", "-T", since, "-s", "System.out:I"
            ):
                if process.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError(f"No owned confirmation tone; inspect {log}")
                time.sleep(0.4)
            speaker = sc.default_speaker()
            report["output"] = speaker.name
            mic = sc.get_microphone(id=speaker.id, include_loopback=True)
            with warnings.catch_warnings(record=True) as notices:
                warnings.simplefilter("always")
                with mic.recorder(samplerate=48000, blocksize=4800) as capture:
                    capture.record(numframes=48000)  # Exclude startup.
                    pcm = capture.record(numframes=48000 * options.seconds)
                report["capture_warnings"] = sorted({str(w.message) for w in notices})
            chunks = pcm[: len(pcm) // 480 * 480].reshape(-1, 480, pcm.shape[1])
            channel = np.argmax(np.mean(pcm**2, axis=0))
            x = chunks[:, :, channel]
            phase = np.arange(480) * (2 * np.pi * 1000 / 48000)
            basis = np.stack([np.sin(phase), np.cos(phase), np.ones(480)], axis=1)
            fitted = (x @ np.linalg.pinv(basis).T) @ basis.T
            rms = np.sqrt(np.mean(x**2, axis=1))
            residual = np.sqrt(np.mean((x - fitted) ** 2, axis=1))
            median = float(np.median(rms))
            if median < 0.0001:
                raise RuntimeError(
                    "Confirmation tone is not audible at the Windows loopback output"
                )
            report |= {
                "windows": len(x),
                "window_ms": 10,
                "median_rms": median,
                "dropout_windows": int(np.sum(rms < median * 0.5)),
                "disturbed_windows": int(np.sum(residual > median * 0.1)),
                "residual_rms_ratio": float(np.sqrt(np.mean(residual**2)) / median),
                "minimum_rms_ratio": float(np.min(rms) / median),
                "maximum_rms_ratio": float(np.max(rms) / median),
                "median_tone_fraction": float(np.median(np.sqrt(np.mean(fitted**2, axis=1)) / rms)),
                "dominant_hz": float(np.argmax(np.abs(np.fft.rfft(pcm[:48000, channel])))),
            }
            code = process.wait(timeout=60)
        raw = adb("logcat", "-d", "-T", since, "-s", "System.out:I")
        report["android"] = [
            line.split("AUDIO_STABILITY_", 1)[1]
            for line in raw.splitlines()
            if "AUDIO_STABILITY_RESULT" in line or "AUDIO_STABILITY_KERNEL" in line
        ]
        if code:
            raise RuntimeError(f"Probe failed: {log}")
        print(json.dumps(report, ensure_ascii=False, indent=2))
    finally:
        if process is not None and process.poll() is None:
            process.wait(timeout=60)
        if test.is_relative_to(STAGE) and test.is_file():
            test.unlink()
        (ROOT / f"reports/android/audio_stability_{options.label}.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )


if __name__ == "__main__":
    main()
