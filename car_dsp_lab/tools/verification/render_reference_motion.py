"""Make a repeatable video from real generated PCM, with no speaker device opened."""

import json
import os
import subprocess
import wave

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame

from car_dsp_lab.audio.reference_audio import ReferenceClip
from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.reference_controller import ReferenceController
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.views.reference_view import ReferenceRenderer


def main():
    folder = PROJECT_ROOT / "reports/reference_9000/motion_revision"
    folder.mkdir(parents=True, exist_ok=True)
    sample_rate, seconds, fps = 48000, 7.2, 30
    t = np.arange(round(seconds * sample_rate)) / sample_rate
    pcm = np.zeros_like(t)
    for start, end, hz in (
        (0, 1.4, 100),
        (1.8, 3.2, 1000),
        (3.6, 5, 8000),
        (5.4, 5.7, 100),
        (6, 6.3, 100),
        (6.6, 6.9, 100),
    ):
        envelope = np.minimum(np.clip((t - start) / 0.005, 0, 1), np.clip((end - t) / 0.005, 0, 1))
        pcm += 0.5 * np.sin(2 * np.pi * hz * t) * envelope
    fixture = folder / "demo_signal.wav"
    with wave.open(str(fixture), "wb") as wav:
        wav.setparams((1, 2, sample_rate, len(pcm), "NONE", "not compressed"))
        wav.writeframes(np.rint(pcm * 32767).astype("<i2").tobytes())
    config, image = load_reference()
    renderer = ReferenceRenderer(config, image)
    now = [0.0]
    controller = ReferenceController(config, no_audio=True, clock=lambda: now[0])
    controller.wav = ReferenceClip(
        pcm.astype(np.float32)[:, None], "generated tones and bass pulses"
    )
    controller.select("wav")
    pygame.font.init()
    font = pygame.font.SysFont("meiryo", 18)
    video = folder / "motion_demo.mp4"
    with (PROJECT_ROOT / "logs/reference_motion_render.log").open("wb") as log:
        encoder = subprocess.Popen(
            [
                "ffmpeg",
                "-v",
                "warning",
                "-y",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-s",
                "1280x688",
                "-r",
                str(fps),
                "-i",
                "-",
                "-i",
                str(fixture),
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-af",
                "volume=0.2",
                "-shortest",
                str(video),
            ],
            stdin=subprocess.PIPE,
            stdout=log,
            stderr=log,
        )
        history = []
        try:
            for frame in range(round(seconds * fps)):
                now[0] = frame / fps
                heights = controller.tick()
                surface = pygame.Surface((1280, 688))
                surface.blit(
                    renderer.fitted(heights, (1280, 640), frame_step=controller.frame_step), (0, 0)
                )
                title = (
                    "100 Hz"
                    if now[0] < 1.8
                    else "1 kHz"
                    if now[0] < 3.6
                    else "8 kHz"
                    if now[0] < 5.4
                    else "100 Hz pulses"
                )
                text = f"Generated PCM: {title}  |  Red frame: {controller.frame_step}/8"
                surface.blit(font.render(text, True, (170, 225, 230)), (18, 654))
                encoder.stdin.write(pygame.image.tobytes(surface, "RGB"))
                history.append(controller.frame_step)
            encoder.stdin.close()
            if encoder.wait(timeout=30) != 0:
                raise RuntimeError("Demo encoding failed; see logs/reference_motion_render.log")
        finally:
            controller.close()
            if encoder.poll() is None:
                encoder.kill()
                encoder.wait(timeout=5)
    (folder / "demo.json").write_text(
        json.dumps(
            {
                "fps": fps,
                "seconds": seconds,
                "audio": "generated PCM only; encoded gain 0.2",
                "frame_steps": sorted(set(history)),
                "speaker_device_opened": False,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(video)


if __name__ == "__main__":
    main()
