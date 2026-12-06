"""Create search contact sheets from retained public videos, without audio.

Search timestamps are approximate filter samples. Verify any relevant shot with
source_frame() at its original timestamp before describing factory motion.
"""

import argparse
import json
import os
import subprocess

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from review_dpx9000_effects import rectify, save, source_frame

from car_dsp_lab.common.paths import PROJECT_ROOT

ROOT = PROJECT_ROOT / "reports/reference_9000"
OUT = ROOT / "mjh_headphones/research"
SECTIONS = {
    "youtube": {
        "id": "iz669ZA5A7g",
        "start": 91.0,
        "count": 18,
        "confirmed_club": [96.5, 99.5],
        "representative_s": 98.0,
        "quad": [(677.1, 375.5), (1225.25, 375.5), (1225.25, 654.35), (677.1, 654.35)],
        "header": [(542.5, 272.4), (1361.5, 272.4), (1361.5, 359.2), (542.5, 359.2)],
    },
    "instagram": {
        "id": "DWCE1yeE2ra",
        "start": 53.0,
        "count": 16,
        "confirmed_club": [54.5, 60.0],
        "representative_s": 56.0,
        "quad": [(604, 288), (847, 287), (849, 409.5), (603, 410.5)],
        "header": [(558, 253), (889, 253), (889, 283), (558, 283)],
    },
}


def contact(name, crop, step, width, height, per_sheet=48):
    """Sample the unit at low frequency for visual search, not acceptance."""
    result = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-i",
            str(ROOT / "expanded_study" / f"{name}.mp4"),
            "-vf",
            f"fps=1/{step},format=rgb24,crop={crop}:exact=1,scale={width}:{height}",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        capture_output=True,
        check=True,
    )
    frames = np.frombuffer(result.stdout, np.uint8).reshape(-1, height, width, 3)
    font = pygame.font.SysFont("meiryo", 16)
    outputs = []
    for start in range(0, len(frames), per_sheet):
        batch = frames[start : start + per_sheet]
        sheet = pygame.Surface((width * 6, (height + 22) * ((len(batch) + 5) // 6)))
        for index, frame in enumerate(batch):
            x, y = index % 6 * width, index // 6 * (height + 22)
            label = f"{name} approx {(start + index) * step:.1f}s"
            sheet.blit(font.render(label, True, (235, 245, 245)), (x + 3, y))
            sheet.blit(pygame.surfarray.make_surface(frame.transpose(1, 0, 2)), (x, y + 22))
        path = OUT / f"{name}_search_{start:03d}.png"
        pygame.image.save(sheet, str(path))
        outputs.append(str(path))
    return outputs


def exact_contact(name, section):
    """Decode each labelled timestamp independently at the original video size."""
    font = pygame.font.SysFont("meiryo", 18)
    count = section["count"]
    sheet = pygame.Surface((512 * 6, 320 * ((count + 5) // 6)))
    times = [section["start"] + i * 0.5 for i in range(count)]
    for index, second in enumerate(times):
        original = source_frame(name, second)
        panel = rectify(original, section["quad"], (512, 256))
        header = rectify(original, section["header"], (512, 38))
        x, y = index % 6 * 512, index // 6 * 320
        sheet.blit(font.render(f"{name} exact {second:.2f}s", True, (235, 245, 245)), (x, y))
        sheet.blit(pygame.surfarray.make_surface(header.transpose(1, 0, 2)), (x, y + 22))
        sheet.blit(pygame.surfarray.make_surface(panel.transpose(1, 0, 2)), (x, y + 62))
        if second == section["representative_s"]:
            save(original, OUT / f"{name}_club_original.png")
            save(panel, OUT / f"{name}_club_panel_aid.png")
    pygame.image.save(sheet, str(OUT / f"{name}_club_contact.png"))
    return {**section, "decoded_timestamps_s": times}


def main():
    """Export retained-source search sheets; no app settings are accessed."""
    pygame.display.init()
    pygame.font.init()
    OUT.mkdir(parents=True, exist_ok=True)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--search", action="store_true", help="Also regenerate coarse search sheets"
    )
    args = parser.parse_args()
    if args.search:
        contact("instagram", "400:220:520:230", 2, 400, 220)
        contact("youtube", "900:600:500:230", 5, 450, 300)
    identified = {name: exact_contact(name, section) for name, section in SECTIONS.items()}
    (OUT / "source_identification.json").write_text(
        json.dumps(identified, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("Club Disco: exact timestamp contacts and source calibration exported")
    pygame.quit()


if __name__ == "__main__":
    main()
