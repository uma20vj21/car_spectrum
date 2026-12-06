"""Prepare traceable, rectified research frames without changing the prototype.

The quadrilaterals are visual measurements for reading the source, not approved
pixel calibration. Spatial denoising preserves timing; no AI detail is added.
"""

import hashlib
import json
import os
import subprocess

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame
from scipy.ndimage import gaussian_filter, map_coordinates

from car_dsp_lab.common.paths import PROJECT_ROOT

ROOT = PROJECT_ROOT / "reports/reference_9000/expanded_study"
OUT = ROOT / "evidence"
# Clockwise corners of the central 64 by 32 display, measured in source pixels.
QUADS = {
    "opening": [(679, 376), (1225, 376), (1225, 656), (679, 656)],
    "eq": [(679, 376), (1225, 376), (1225, 656), (679, 656)],
    "source": [(702, 511), (1149, 509), (1151, 743), (701, 744)],
    "instagram": [(603, 287), (848, 286), (851, 418), (602, 419)],
}
OBSERVATIONS = [
    ("youtube", 12.5, "opening", "Opening 1"),
    ("youtube", 12.8, "opening", "Opening 2"),
    ("youtube", 13.2, "opening", "Opening model"),
    ("youtube", 14.7, "opening", "Opening dissolve"),
    ("youtube", 154.0, "eq", "EQ Pops"),
    ("youtube", 162.0, "eq", "EQ Vocal"),
    ("youtube", 168.0, "eq", "EQ 60Hz"),
    ("youtube", 382.2, "source", "Tuner transition"),
    ("youtube", 383.6, "source", "DISC-CH transition"),
    ("youtube", 385.5, "source", "Aux Mode wipe"),
    ("instagram", 91.5, "instagram", "Atlas"),
    ("instagram", 94.5, "instagram", "Peak Hold"),
    ("instagram", 98.5, "instagram", "Heart Flash"),
    ("instagram", 101.5, "instagram", "Illusion"),
    ("instagram", 105.5, "instagram", "Aquamarine"),
    ("instagram", 109.5, "instagram", "Dragon"),
    ("instagram", 111.5, "instagram", "Spider's Net"),
    ("instagram", 115.5, "instagram", "Thunder"),
    ("instagram", 118.0, "instagram", "Circle Beams"),
    ("instagram", 121.5, "instagram", "Dimension Room"),
    ("instagram", 125.5, "instagram", "Drumming"),
    ("instagram", 129.0, "instagram", "Dynamics"),
    ("instagram", 132.0, "instagram", "Driving"),
]


def decode(source, second):
    """Seek a source frame with at most one video-frame sampling uncertainty."""
    size = (1920, 1080) if source == "youtube" else (1276, 720)
    process = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-ss",
            str(second),
            "-i",
            str(ROOT / f"{source}.mp4"),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        check=True,
        capture_output=True,
    )
    return np.frombuffer(process.stdout, np.uint8).reshape(size[1], size[0], 3)


def rectify(rgb, corners, size=(1280, 640), extent=(0, 1, 0, 1)):
    """Map a measured quadrilateral to a front-facing rectangle for inspection."""
    matrix, values = [], []
    for (u, v), (x, y) in zip(((0, 0), (1, 0), (1, 1), (0, 1)), corners):
        matrix.extend(([u, v, 1, 0, 0, 0, -x * u, -x * v], [0, 0, 0, u, v, 1, -y * u, -y * v]))
        values.extend((x, y))
    a = np.linalg.solve(matrix, values)
    u, v = np.meshgrid(
        np.linspace(extent[0], extent[1], size[0]),
        np.linspace(extent[2], extent[3], size[1]),
    )
    den = a[6] * u + a[7] * v + 1
    xx, yy = (a[0] * u + a[1] * v + a[2]) / den, (a[3] * u + a[4] * v + a[5]) / den
    filtered = gaussian_filter(rgb.astype(float), (0.4, 0.4, 0))
    result = np.stack(
        [map_coordinates(filtered[..., c], [yy, xx], order=3) for c in range(3)], axis=2
    )
    return np.clip(result, 0, 255).astype(np.uint8)


def surface(rgb):
    """Convert row-major RGB to a Pygame surface without changing its pixels."""
    return pygame.surfarray.make_surface(rgb.transpose(1, 0, 2))


def main():
    """Save source crops, corrected inspection views, and an indexed sheet."""
    pygame.font.init()
    OUT.mkdir(parents=True, exist_ok=True)
    font = pygame.font.SysFont("meiryo", 14)
    sheet = pygame.Surface((4 * 360, 6 * 260))
    sheet.fill((5, 7, 10))
    records = []
    for i, (source, second, geometry, label) in enumerate(OBSERVATIONS):
        rgb = decode(source, second)
        name = f"{i:02d}_{source}_{second:06.2f}"
        quad = QUADS[geometry]
        x0, y0 = np.min(quad, axis=0) - 8
        x1, y1 = np.max(quad, axis=0) + 9
        original = rgb[y0:y1, x0:x1]
        restored = rectify(rgb, quad)
        header = rectify(rgb, quad, (1280, 120), (-0.25, 1.25, -0.37, -0.06))
        pygame.image.save(surface(original), str(OUT / f"{name}_crop.png"))
        pygame.image.save(surface(restored), str(OUT / f"{name}_restored.png"))
        pygame.image.save(surface(header), str(OUT / f"{name}_header.png"))
        left, top = (i % 4) * 360, (i // 4) * 260
        sheet.blit(
            font.render(f"{label}  [{source} {second:.2f}s]", True, (216, 231, 239)),
            (left + 8, top + 5),
        )
        sheet.blit(pygame.transform.smoothscale(surface(header), (344, 40)), (left + 8, top + 29))
        sheet.blit(
            pygame.transform.smoothscale(surface(restored), (344, 172)), (left + 8, top + 73)
        )
        records.append(
            {
                "label": label,
                "source": source,
                "seek_time_s": second,
                "sampling_uncertainty_s": 1 / 29.99,
                "corners_xy": quad,
                "geometry_scope": "Manual reading aid; per-frame overlay not calibrated yet",
                "raw_crop": f"{name}_crop.png",
                "restored_aid": f"{name}_restored.png",
                "header_aid": f"{name}_header.png",
            }
        )
    pygame.image.save(sheet, str(OUT / "observations.png"))
    manifest = {
        "version": 1,
        "processing": "Spatial Gaussian sigma=0.4 source pixel; projective rectification; cubic 1280x640 inspection scaling",
        "limits": "No recovered detail, temporal blending, AI drawing, or measured application similarity. Manual geometry may drift between frames.",
        "source_sha256": {
            name: hashlib.sha256((ROOT / f"{name}.mp4").read_bytes()).hexdigest()
            for name in ("youtube", "instagram")
        },
        "observations": records,
    }
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {"frames": len(records), "sheet": str(OUT / "observations.png")}, ensure_ascii=False
        )
    )
    pygame.quit()


if __name__ == "__main__":
    main()
