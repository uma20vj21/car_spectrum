"""Preserve the user's review and prepare independent source inspection aids.

This is research only: no application asset or runtime code is modified. Camera
quads are inspection calibrations, not an acceptance mask or recovered ROM.
"""

import json
import os
import subprocess
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame
from build_dpx9000_effects import HD
from review_dpx9000_effects import rectify, save, source_frame

from car_dsp_lab.common.paths import PROJECT_ROOT

OUT = PROJECT_ROOT / "reports/reference_9000/review_revision"
ATTACHMENTS = (
    ("eq_logo", "6b830e61-134d-4a36-8f3e-72bb2b6cbb32", None),
    (
        "red_switch",
        "d884f765-968d-4b5d-b7d2-cc055cdcc73d",
        [(153, 82), (536, 81), (538, 281), (153, 282)],
    ),
    (
        "red3_current",
        "95a68c0d-6af2-49df-b84e-d2629e4e714b",
        [(318, 194), (1470, 194), (1470, 766), (318, 766)],
    ),
    (
        "wht2_reference",
        "6c54a1cb-3a0e-405f-bbdc-435cbf96f594",
        [(155, 98), (535, 98), (537, 291), (156, 292)],
    ),
    (
        "wht2_current",
        "bc69a114-355a-4ef3-8403-70d1d24f9cb4",
        [(0, 0), (1158, 0), (1158, 568), (0, 568)],
    ),
    ("cheetah_right", "c7c5cadc-807b-44e8-9bb3-b30786a02a88", None),
    ("cheetah_left", "a73d340d-ffdc-40cc-8e89-abb21461be6e", None),
)


def attachments():
    """Retain original bytes and separately denoise, rectify and enlarge aids."""
    temp = Path("C:/Users/34gtr/AppData/Local/Temp")
    original = OUT / "user_originals"
    original.mkdir(parents=True, exist_ok=True)
    result = []
    for name, identifier, quad in ATTACHMENTS:
        path = temp / f"codex-clipboard-{identifier}.png"
        (original / f"{name}.png").write_bytes(path.read_bytes())
        image = pygame.image.load(path)
        rgb = pygame.surfarray.array3d(image).transpose(1, 0, 2)
        height, width = rgb.shape[:2]
        if quad is None:
            quad = [(0, 0), (width - 1, 0), (width - 1, height - 1), (0, height - 1)]
            scale = 8 if name == "eq_logo" else 2
            size = (width * scale, height * scale)
        else:
            size = (1280, 640)
        save(rectify(rgb, quad, size), OUT / f"{name}_restored_aid.png")
        result.append(
            {
                "name": name,
                "source_size": [width, height],
                "quad_xy": quad,
                "aid_size": size,
                "use": "Inspection only; no generated fine detail treated as observed dots",
            }
        )
    return result


def video_examples():
    """Use the independent HD recording rather than re-reading extracted masks."""
    result = []
    header = [(542.5, 272.4), (1361.5, 272.4), (1361.5, 359.2), (542.5, 359.2)]
    for name, second in (
        ("opening", 13.2),
        ("atlas_white1", 208.0),
        ("red3", 212.0),
        ("wht2", 251.0),
        ("wht5", 264.0),
        ("wht10", 287.0),
        ("red_wipe", 210.5),
    ):
        raw = source_frame("youtube", second)
        save(rectify(raw, HD, (1280, 640)), OUT / f"video_{name}_panel.png")
        save(rectify(raw, header, (1638, 174)), OUT / f"video_{name}_header.png")
        result.append(
            {
                "name": name,
                "source": "youtube",
                "time_s": second,
                "quad_xy": HD,
                "header_quad_xy": header,
            }
        )
    return result


def cadence_metadata():
    """Distinguish source sampling from the current artificial slow point clock."""
    result = {}
    for name in ("youtube", "instagram"):
        path = PROJECT_ROOT / f"reports/reference_9000/expanded_study/{name}.mp4"
        probe = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height,r_frame_rate,avg_frame_rate",
                "-of",
                "json",
                str(path),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        result[name] = json.loads(probe.stdout)["streams"][0]
    data = json.loads(
        (PROJECT_ROOT / "src/car_dsp_lab/assets/dpx9000/effects.json").read_text(encoding="utf-8")
    )
    result["current_material_fps"] = {name: v["fps"] for name, v in data["sequences"].items()}
    result["current_normal_motif_nominal_updates_s"] = [15 * 0.25, 15 * 1.25]
    result["current_rendered_brightness_levels"] = [0, 0.25, 0.5, 0.75, 1]
    result["factory_60hz_confirmed"] = False
    return result


def main():
    """Save source provenance and explicitly avoid an implementation acceptance claim."""
    OUT.mkdir(parents=True, exist_ok=True)
    report = {
        "attachments": attachments(),
        "video_examples": video_examples(),
        "cadence": cadence_metadata(),
        "application_modified": False,
        "acceptance_claimed": False,
        "cheetah_observation": "151.0s text appears; 152.0s cheetah at right, 152.5s at centre, 153.0s at left. Right-to-left in the source.",
    }
    (OUT / "source_study.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "attachments": len(report["attachments"]),
                "video_examples": len(report["video_examples"]),
                "cadence": report["cadence"],
                "application_modified": False,
            },
            ensure_ascii=True,
        )
    )


if __name__ == "__main__":
    main()
