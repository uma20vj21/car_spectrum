"""9000MJ visual artifacts and optional real mixer/Windows output verification.

Writes synthetic fixtures/screenshots/metadata under reports/reference_9000/.
Loopback PCM, when requested, remains in memory. Human listening is not inferred.
"""

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import wave
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame

from car_dsp_lab.audio.reference_audio import ReferenceOutput, read_wav, tone
from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.reference_motion import ReferenceMotion
from car_dsp_lab.processing.reference_spectrum import ReferenceSpectrum
from car_dsp_lab.views.reference_view import ReferenceRenderer


def verify_audio(fixture):
    import soundcard as sc

    speaker = sc.default_speaker()
    result = {
        "device": speaker.name,
        "endpoint": speaker.id,
        "audio_saved": False,
        "probe_output_multiplier": 0.1,
        "cases": [],
    }
    output = ReferenceOutput(volume=0.1)
    try:
        with sc.get_microphone(id=speaker.id, include_loopback=True).recorder(
            samplerate=48000, channels=[0, 1], blocksize=1024
        ) as recorder:
            recorder.record(numframes=4800)
            for mode, frequency in (
                ("tone_100", 100),
                ("tone_1000", 1000),
                ("tone_8000", 8000),
                ("wav", 1000),
            ):
                clip = read_wav(fixture) if mode == "wav" else tone(mode)
                output.play(clip)
                pcm = recorder.record(numframes=48000)
                output.stop()
                recorder.record(numframes=4800)
                data = pcm[12000:36000]
                spectrum = np.mean(
                    np.abs(np.fft.rfft(data * np.hanning(len(data))[:, None], axis=0)) ** 2, axis=1
                )
                peak_frequency = float(np.fft.rfftfreq(len(data), 1 / 48000)[np.argmax(spectrum)])
                rms = float(np.sqrt(np.mean(data**2)))
                result["cases"].append(
                    {
                        "mode": mode,
                        "expected_frequency": frequency,
                        "observed_frequency": peak_frequency,
                        "output_rms": rms,
                        "peak": float(np.max(np.abs(pcm))),
                        "passed": abs(peak_frequency - frequency) < 20
                        and rms > 1e-5
                        and np.isfinite(pcm).all().item(),
                    }
                )
        result["mixer_format"] = pygame.mixer.get_init()
        result["mixer_driver"] = (
            pygame.mixer.get_driver() if hasattr(pygame.mixer, "get_driver") else "SDL default"
        )
    finally:
        output.close()
    return result


def verify_lifecycle(folder):
    """Exercise the real event loop without opening another user-facing window."""
    log = PROJECT_ROOT / "logs/reference_lifecycle.log"
    log.write_text("", encoding="utf-8")
    environment = {
        **os.environ,
        "PYTHONUTF8": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "SDL_VIDEODRIVER": "dummy",
    }
    # Keep this test's logging separate from a prototype the user has open.
    command = [
        sys.executable,
        "-c",
        (
            "from car_dsp_lab.controllers import reference_app as app; "
            "from car_dsp_lab.common.runtime_logging import configure_logging; "
            "app.configure_logging=lambda **kw: configure_logging(filename='reference_lifecycle.log'); "
            "raise SystemExit(app.main())"
        ),
        "--no-audio",
    ]
    with (PROJECT_ROOT / "logs/reference_lifecycle_startup.log").open("wb") as stderr:
        child = subprocess.Popen(
            [*command, "--parent-pipe", "--wav", str(folder / "test_1khz.wav")],
            cwd=PROJECT_ROOT,
            env=environment,
            stdin=subprocess.PIPE,
            stdout=stderr,
            stderr=stderr,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        ready = False
        try:
            deadline = time.monotonic() + 10
            while child.poll() is None and time.monotonic() < deadline:
                if "Reference ready" in log.read_text(encoding="utf-8"):
                    ready = True
                    break
                time.sleep(0.05)
            child.stdin.close()
            child.wait(timeout=5)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)
        missing = subprocess.run(
            [*command, "--wav", str(folder / "intentionally_missing.wav")],
            cwd=PROJECT_ROOT,
            env=environment,
            stdout=stderr,
            stderr=stderr,
            timeout=10,
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    result = {
        "date": datetime.now(timezone(timedelta(hours=9))).isoformat(),
        "startup_with_valid_wav": ready,
        "parent_eof_exit_code": child.returncode,
        "missing_wav_exit_code": missing.returncode,
        "missing_wav_reason_logged": "WAVを読み込めません" in log.read_text(encoding="utf-8"),
        "mode": "real event loop; dummy display; no audio",
    }
    result["passed"] = (
        ready
        and child.returncode == 0
        and missing.returncode == 1
        and result["missing_wav_reason_logged"]
    )
    (folder / "lifecycle.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=True, indent=2))
    if not result["passed"]:
        raise SystemExit("Reference lifecycle verification failed")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", action="store_true")
    parser.add_argument("--reference-video", type=Path)
    parser.add_argument(
        "--output", type=Path, default=PROJECT_ROOT / "reports/reference_9000/live_revision"
    )
    parser.add_argument(
        "--lifecycle", action="store_true", help="Verify startup and parent EOF only"
    )
    args = parser.parse_args()
    folder = args.output
    folder.mkdir(parents=True, exist_ok=True)
    if args.lifecycle:
        verify_lifecycle(folder)
        return
    config, image = load_reference()
    renderer = ReferenceRenderer(config, image)
    report = {
        "date": datetime.now(timezone(timedelta(hours=9))).isoformat(),
        "os": platform.platform(),
        "python": sys.version,
        "pygame": pygame.version.ver,
        "numpy": np.__version__,
        "source_hash": hashlib.sha256(image.read_bytes()).hexdigest(),
        "reference": config.reference_id,
        "provenance": config.provenance,
        "numeric_cases": [],
        "human_listening": "NOT PERFORMED",
        "human_image_review_T6_T11": "PENDING; automated ROI/resize checks are separate",
    }
    silent_rgb = pygame.surfarray.array3d(renderer.canvas([0] * config.band_count)).astype(int)
    for mode in ("silence", "tone_100", "tone_1000", "tone_8000"):
        analyzer = ReferenceSpectrum(config)
        motion = ReferenceMotion(config)
        x = np.zeros((4096, 1)) if mode == "silence" else tone(mode).window(48000, 4096)
        target = analyzer.targets(x)
        for _ in range(120):
            analyzer.follow(target, 1 / 60)
            motion.follow(motion.measure(x), 1 / 60)
        canvas = renderer.canvas(analyzer.heights, frame_step=motion.step)
        rgb = pygame.surfarray.array3d(canvas).astype(int)
        active = (rgb[..., 1] - silent_rgb[..., 1] > 100) & (rgb[..., 2] > 150)
        _, ys = np.nonzero(active)
        width = 0
        if len(ys):
            tall = active[:, : int(np.quantile(ys, 0.2)) + 1].any(axis=1)
            xs = np.flatnonzero(tall)
            width = int(xs.max() - xs.min() + 1)
        pygame.image.save(canvas, folder / f"{mode}.png")
        pygame.image.save(
            renderer.fitted(analyzer.heights, (1280, 640), frame_step=motion.step),
            folder / f"{mode}_1280.png",
        )
        report["numeric_cases"].append(
            {
                "input": mode,
                "heights": analyzer.heights.tolist(),
                "peak_band": int(np.argmax(target)),
                "frame_step": motion.step,
                "peak_width_px": width,
            }
        )
    pygame.image.save(renderer.canvas(analyzer.heights, True), folder / "calibration.png")
    pygame.image.save(
        renderer.fitted(analyzer.heights, (960, 720)), folder / "letterbox_960x720.png"
    )
    # Static layout comparison only: these heights are not claimed to be video analysis.
    comparison = np.rint(
        np.interp(
            np.linspace(0, 1, config.band_count),
            np.linspace(0, 1, 16),
            [16, 14, 11, 9, 8, 6, 5, 8, 11, 12, 12, 13, 11, 12, 10, 11],
        )
    ).astype(int)
    pygame.image.save(renderer.fitted(comparison, (1280, 640)), folder / "music_1280.png")
    pygame.image.save(
        renderer.canvas([0] * config.band_count, frame_step=0), folder / "frame_thin.png"
    )
    pygame.image.save(
        renderer.canvas([0] * config.band_count, frame_step=8), folder / "frame_thick.png"
    )
    pygame.image.save(renderer.background, folder / "source_photo.png")
    drawing_times = []
    for frame in range(100):
        heights = (np.arange(config.band_count) * 3 + frame) % (config.steps + 1)
        started = time.perf_counter()
        renderer.fitted(heights, (1280, 640), frame_step=(frame // 3) % 9)
        drawing_times.append((time.perf_counter() - started) * 1000)
    report["drawing_1280x640_ms"] = {
        "frames": len(drawing_times),
        "median": float(np.median(drawing_times)),
        "p95": float(np.percentile(drawing_times, 95)),
        "max": max(drawing_times),
        "scope": "changing heights, photo composition and scaling; excludes OS presentation",
    }
    # A generated 1 kHz, stereo, 48 kHz PCM16 fixture for repeatable WAV playback.
    fixture = folder / "test_1khz.wav"
    t = np.arange(72000) / 48000
    signal = 0.16 * np.sin(2 * np.pi * 1000 * t)
    signal[:240] *= np.linspace(0, 1, 240)
    signal[-240:] *= np.linspace(1, 0, 240)
    with wave.open(str(fixture), "wb") as f:
        f.setparams((2, 2, 48000, len(signal), "NONE", "not compressed"))
        f.writeframes(np.repeat((signal * 32767).astype("<i2")[:, None], 2, axis=1).tobytes())
    if args.reference_video:
        if (
            hashlib.sha256(args.reference_video.read_bytes()).hexdigest()
            != "8aaf3b9e78d9e2de2b04b3b11ad6a5143968c0f50808562b0c0c67fd1cee6c7e"
        ):
            raise ValueError("Comparison video hash differs from the supplied specification")
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise RuntimeError("ffmpeg not available for reference-frame extraction")
        for second in (0, 2, 4, 6):
            subprocess.run(
                [
                    ffmpeg,
                    "-v",
                    "error",
                    "-y",
                    "-ss",
                    str(second),
                    "-i",
                    str(args.reference_video),
                    "-frames:v",
                    "1",
                    str(folder / f"reference_{second}s.png"),
                ],
                check=True,
                capture_output=True,
            )
        report["reference_frames"] = [0, 2, 4, 6]
    if args.audio:
        report["windows_output"] = verify_audio(fixture)
    (folder / "verification.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=True, indent=2))
    if args.audio and not all(c["passed"] for c in report["windows_output"]["cases"]):
        raise SystemExit(f"Windows output check failed; see {folder / 'verification.json'}")


if __name__ == "__main__":
    main()
