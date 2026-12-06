"""Compare owned synthetic audio with the radio EQ target; never change the installed app."""

import argparse
import hashlib
import json
import math
import os
import subprocess
import uuid
from pathlib import Path

import numpy as np
from scipy.signal import freqz

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "src/car_dsp_lab/views/spectrum"
REPORTS = ROOT / "reports/android/source_effects_audit"
CENTERS = np.array([60, 120, 250, 500, 1000, 2000, 4000, 8000, 16000], dtype=float)


def radio_curve(gains, frequencies):
    """RBJ peaking cascade used by the radio, evaluated without AGC/limiting."""
    result = np.ones(len(frequencies), dtype=complex)
    for center, gain in zip(CENTERS, gains):
        amplitude = 10 ** (gain / 40)
        w = 2 * math.pi * center / 48000
        alpha = math.sin(w) / (2 * 1.25)
        b = [1 + alpha * amplitude, -2 * math.cos(w), 1 - alpha * amplitude]
        a = [1 + alpha / amplitude, -2 * math.cos(w), 1 - alpha / amplitude]
        result *= freqz(b, a, worN=frequencies, fs=48000)[1]
    return 20 * np.log10(np.maximum(np.abs(result), 1e-12))


def make_plan():
    catalog = json.loads(
        (FRONTEND / "android/app/src/main/assets/catalog.json").read_text(encoding="utf-8")
    )
    curves = catalog["eq_curves"]
    dense = np.geomspace(20, 20000, 63)
    middle = np.sqrt(np.concatenate(([1], dense[:-1])) * dense)
    grid = np.geomspace(30, 20000, 1200)
    current = np.array([85, 173, 354, 707, 1414, 2828, 5657, 11314, 20000])
    metrics = {}
    for mode, gains in curves.items():
        target = radio_curve(gains, grid)
        old = np.array(gains)[np.searchsorted(current, grid).clip(0, 8)]
        new = radio_curve(gains, middle)[np.searchsorted(dense, grid).clip(0, 62)]
        metrics[mode] = {
            "radio_centers_db": radio_curve(gains, CENTERS).tolist(),
            "current_ideal_rms_error_db": float(np.sqrt(np.mean((old - target) ** 2))),
            "current_ideal_max_error_db": float(np.max(np.abs(old - target))),
            "candidate_ideal_rms_error_db": float(np.sqrt(np.mean((new - target) ** 2))),
        }
    plan = {
        "run": uuid.uuid4().hex,
        "frequencies": CENTERS.tolist(),
        "current_cutoffs": current.tolist(),
        "current_gains": curves,
        "dense_cutoffs": dense.tolist(),
        "dense_gains": {m: radio_curve(g, middle).tolist() for m, g in curves.items()},
        "theory": metrics,
    }
    return plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--device", action="store_true", help="Music must be paused on the owned AVD"
    )
    parser.add_argument(
        "--frame-ms",
        type=int,
        choices=(10, 20, 40, 80),
        default=40,
        help="Requested FFT frame duration for the candidate only",
    )
    options = parser.parse_args()
    REPORTS.mkdir(parents=True, exist_ok=True)
    plan = make_plan()
    plan["candidate_frame_ms"] = options.frame_ms
    (REPORTS / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    if not options.device:
        print(json.dumps(plan["theory"], indent=2))
        return 0
    sdk = Path(os.environ["LOCALAPPDATA"]) / "Android/Sdk"
    adb = sdk / "platform-tools/adb.exe"
    avd = subprocess.check_output(
        [str(adb), "-s", "emulator-5556", "emu", "avd", "name"],
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if b"car_dsp_phone_api36" not in avd:
        raise RuntimeError("Use only the CAR DSP LAB owned AVD")
    stage = Path(os.environ["TEMP"]) / "car_dsp_android_app"
    if stage.is_symlink() or (stage / "car_dsp_owner.txt").read_text(
        encoding="utf-8-sig"
    ).strip() != str(ROOT):
        raise RuntimeError("Build staging is not owned by this project")
    # The audit must measure the current implementation, not an older staging copy.
    for rel in ["DspKernel.kt", "OutputDsp.kt", "PcmProcessor.kt", "ExternalEq.kt"]:
        sub = Path("android/app/src/main/kotlin/jp/cardsp/lab/car_spectrum") / rel
        if (
            hashlib.sha256((FRONTEND / sub).read_bytes()).digest()
            != hashlib.sha256((stage / sub).read_bytes()).digest()
        ):
            raise RuntimeError("Run build_app.ps1 first: staging differs from current source")
    test = (
        stage
        / "android/app/src/androidTest/kotlin/jp/cardsp/lab/car_spectrum/SourceEffectsAudit.kt"
    )
    asset = stage / "android/app/src/fixture/assets/source_effect_audit.json"
    if test.exists() or asset.exists():
        raise RuntimeError("An audit is already staged")
    try:
        test.write_text(
            (Path(__file__).parent / "android/SourceEffectsAudit.kt").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        asset.parent.mkdir(parents=True, exist_ok=True)
        asset.write_text(json.dumps(plan), encoding="utf-8")
        env = os.environ | {
            "ANDROID_HOME": str(sdk),
            "ANDROID_SDK_ROOT": str(sdk),
            "ANDROID_SERIAL": "emulator-5556",
            "JAVA_HOME": r"C:\Program Files\Android\Android Studio\jbr",
        }
        log = ROOT / "logs/android_source_effects_audit.log"
        with log.open("w", encoding="utf-8") as stream:
            result = subprocess.run(
                [
                    str(stage / "android/gradlew.bat"),
                    ":app:connectedFixtureAndroidTest",
                    "-Pandroid.testInstrumentationRunnerArguments.class=jp.cardsp.lab.car_spectrum.SourceEffectsAudit",
                ],
                cwd=stage / "android",
                env=env,
                stdout=stream,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,
                check=False,
            )
        raw = subprocess.check_output(
            [str(adb), "-s", "emulator-5556", "logcat", "-d", "-s", "System.out:I"],
            creationflags=subprocess.CREATE_NO_WINDOW,
        ).decode("utf-8", "replace")
        records = []
        for line in raw.splitlines():
            if "SOURCE_EFFECT_AUDIT " not in line:
                continue
            record = json.loads(line.split("SOURCE_EFFECT_AUDIT ", 1)[1])
            if record.get("run") == plan["run"]:
                records.append(record)
        report = {
            "records": records,
            "theory": plan["theory"],
            "frequencies": plan["frequencies"],
            "note": "Owned synthetic PCM; 8-bit Visualizer RMS; not a recording of music or a global post-effect capture",
        }
        for record in records:
            if record["kind"] == "eq":
                target = plan["theory"][record["mode"]]["radio_centers_db"]
                record["error_to_radio_db"] = (np.array(record["gain_db"]) - target).tolist()
                record["rms_error_to_radio_db"] = float(
                    np.sqrt(np.mean(np.array(record["error_to_radio_db"]) ** 2))
                )
        (REPORTS / "device.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (REPORTS / f"device_{options.frame_ms}ms.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if result.returncode:
            raise RuntimeError(f"Audit failed; see {log}")
        eq_records = [record for record in records if record["kind"] == "eq"]
        expected = {
            (candidate, mode) for candidate in (False, True) for mode in plan["current_gains"]
        }
        measured = {(record["candidate"], record["mode"]) for record in eq_records}
        if len(records) != 11 or measured != expected:
            raise RuntimeError(
                "Incomplete audit output; do not use this report as a successful measurement"
            )
        for record in records:
            print(json.dumps(record, ensure_ascii=False))
        return 0
    finally:
        # Exact files created above only, within the verified, owned staging path.
        for file in (test, asset):
            if file.is_relative_to(stage) and file.is_file():
                file.unlink()


if __name__ == "__main__":
    raise SystemExit(main())
