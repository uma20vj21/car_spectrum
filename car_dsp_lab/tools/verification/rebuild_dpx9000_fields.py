"""Rebuild DSP pictures from the larger HD tube used by the approved Club Disco.

Read narrow native phosphor cores on a fixed physical grid. Entry and normal
motion are separate tables; no generated in-between projector/arch shapes are
stored. Keep Club Disco's existing proven artwork byte-for-byte unchanged.
"""

import argparse
import base64
import json
import zlib

import numpy as np
import pygame
from rebuild_dpx9000_art import HD, WHITE_SITES, cores, decode, video

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.processing.dpx9000_modes import ASSETS

OUT = PROJECT_ROOT / "reports/reference_9000/dsp_review_20261113"
# Selection start, first fully revealed normal pose, last same-field pose.
SPANS = {
    "k_stadium": ("Stadium", 77.0, 78.0, 79.5),
    "k_hall": ("Concert", 80.0, 81.0, 82.6),
    "k_live": ("Live House", 84.0, 85.2, 87.2),
    "k_theater": ("Theater", 88.6, 89.5, 90.9),
    "k_disco": ("Disco", 92.3, 93.0, 95.6),
    "k_jazz": ("Jazz Club", 100.1, 101.1, 102.6),
    "k_studio": ("Studio", 103.3, 104.3, 105.9),
    "k_listening": ("Listening", 107.2, 108.8, 110.9),
    "k_church": ("Church", 112.0, 113.2, 114.5),
    "k_bypass": ("Bypass", 115.6, 116.7, 118.1),
}


def encode(frames, start, end):
    """Keep exact source timing and the lossless point table, with no audio."""
    return {
        "source": "youtube",
        "start_s": start,
        "end_s": end,
        "fps": 30,
        "quad_xy": HD,
        "shape": list(frames.shape),
        "packed": base64.b85encode(zlib.compress(frames.tobytes(), 9)).decode("ascii"),
    }


def classify(rgb):
    """Use the same native aperture and warm-white rule as approved Club Disco."""
    r, g, b = np.moveaxis(cores(rgb, HD, radius=1.2), -1, 0)
    white = WHITE_SITES & (g > 175) & (b > 150) & (g >= r * 0.8) & (b >= r * 0.75)
    red = ~WHITE_SITES & (r > 195) & (r - g > 20) & (r - b > 45)
    return red.astype(np.uint8) | (white.astype(np.uint8) << 1)


def main():
    """Export first/middle/last normal poses before installing the scoped asset."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    pygame.font.init()
    font = pygame.font.SysFont("arial", 17)
    previous = json.loads((ASSETS / "sound_fields.json").read_text(encoding="utf-8"))
    payload = {
        "version": 2,
        "hall_symbol": previous["hall_symbol"],
        "scenes": {},
        "scope": "Larger HD source; distinct entry and held observed poses; Club Disco unchanged",
    }
    sheet = pygame.Surface((4 * 640, 3 * 380))
    for i, (key, (name, start, normal_start, end)) in enumerate(SPANS.items()):
        frames = np.asarray([classify(rgb) for rgb in video(start, end)], np.uint8)
        split = round((normal_start - start) * 30)
        entry, normal = frames[:split], frames[split:]
        # The captured selection interval may begin with the *previous* field.
        # Start at the first complete curtain, never loop/replay that old icon.
        columns = ((entry & 2) > 0).sum(1)
        full = np.flatnonzero((columns >= 10).sum(1) >= 50)
        leading = int(full[0]) if len(full) else (21 if key == "k_stadium" else 0)
        # Studio's first white curtain exposure (103.6333s) still contains
        # the preceding Jazz saxophone as a camera ghost. It cannot establish
        # the new red shape; begin at the next observed curtain, not that ghost.
        excluded_exposures = []
        if key == "k_studio":
            excluded_exposures.append(
                {
                    "source_time_s": start + leading / 30,
                    "reason": "Previous-field camera ghost in first curtain; not a qualified shape",
                }
            )
            leading += 1
        entry = entry[leading:].copy()
        entry_start = start + leading / 30
        payload["scenes"][key] = {
            "name": name,
            "entry": encode(entry, start, normal_start),
            "motion": encode(normal, normal_start, end),
            "entry_s": len(entry) / 30,
        }
        payload["scenes"][key]["entry"]["start_s"] = entry_start
        payload["scenes"][key]["removed_previous_field_frames"] = leading
        if excluded_exposures:
            payload["scenes"][key]["excluded_exposures"] = excluded_exposures
        x, y = i % 4 * 640, i // 4 * 380
        sheet.blit(
            font.render(f"{name}: HD {normal_start:g}..{end:g}s", True, (240, 245, 245)), (x + 2, y)
        )
        for j, index in enumerate((0, len(normal) // 2, len(normal) - 1)):
            sheet.blit(
                pygame.transform.scale(decode(normal[index]), (212, 106)), (x + j * 213, y + 22)
            )
        sheet.blit(
            pygame.transform.scale(decode(normal[len(normal) // 2]), (512, 256)), (x + 50, y + 122)
        )
        print(key, len(entry), len(normal), flush=True)
    pygame.image.save(sheet, str(OUT / "normal_candidates.png"))
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    (OUT / "sound_fields.json").write_text(data, encoding="utf-8")
    if args.apply:
        (ASSETS / "sound_fields.json").write_text(data, encoding="utf-8")


if __name__ == "__main__":
    main()
