"""Trace public reference footage into small, independently coloured dot tables.

No audio or photographic movie is shipped to the display. Stored point masks
describe observed artwork; live input chooses its brightness and animation rate.
The runtime also has real FFT bars and an independent EQ curve renderer.
"""

import argparse
import base64
import hashlib
import json
import os
import subprocess
import zlib

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame
from dpx910_strokes import encoded, thin_strokes
from scipy.ndimage import gaussian_filter, map_coordinates

from car_dsp_lab.common.paths import PROJECT_ROOT

ASSETS = PROJECT_ROOT / "src/car_dsp_lab/assets/dpx9000"
SOURCES = PROJECT_ROOT / "reports/reference_9000/expanded_study"
REPORT = PROJECT_ROOT / "reports/reference_9000/effects_build"
HD = [(679, 376), (1225, 376), (1225, 656), (679, 656)]
AUX = [(702, 511), (1149, 509), (1151, 743), (701, 744)]
IG = [(604, 288), (847, 287), (849, 409.5), (603, 410.5)]
# Stable sections identified by the actual header, excluding diagonal wipes.
RED = [
    (204.7, 206),
    (207, 210),
    (211, 214),
    (215, 217),
    (218, 221.7),
    (223, 226),
    (227, 230.7),
    (232, 234.8),
    (236, 239.7),
    (241, 244.7),
]
WHITE = [
    (207, 210),
    (250, 252),
    (253, 257.7),
    (259, 261.7),
    (263, 264.7),
    (266, 269.7),
    (271, 274.7),
    (276, 279.7),
    (281, 282.8),
    (284, 288.5),
]
SPECIAL = {"drumming": (124.4, 126.7), "dynamics": (128.3, 129.7), "driving": (131.4, 133.4)}
PRESETS = {
    0: (90.9, 92.9),
    2: (97.2, 99.5),
    3: (101, 102.7),
    4: (104.5, 106.9),
    5: (108.5, 110),
    6: (111.3, 113),
    7: (114.8, 116),
    8: (117.2, 119),
    9: (120.6, 122.9),
}
ICONS = {
    "eq": (153.6, [(635.4, 288.5), (738.6, 288.5), (738.6, 339.5), (635.4, 339.5)]),
    "TUNER": (381.9, [(759, 438), (844, 438), (844, 485), (759, 485)]),
    "CD": (383.0, [(719, 437), (815, 437), (815, 485), (719, 485)]),
}


def coordinates(quad, columns, rows, extent=(0, 1, 0, 1)):
    """Locate dot centres through one perspective transform, not a stretched photo."""
    matrix, values = [], []
    for (u, v), (x, y) in zip(((0, 0), (1, 0), (1, 1), (0, 1)), quad):
        matrix.extend(([u, v, 1, 0, 0, 0, -x * u, -x * v], [0, 0, 0, u, v, 1, -y * u, -y * v]))
        values.extend((x, y))
    a = np.linalg.solve(matrix, values)
    u, v = np.meshgrid(
        extent[0] + (np.arange(columns) + 0.5) / columns * (extent[1] - extent[0]),
        extent[2] + (np.arange(rows) + 0.5) / rows * (extent[3] - extent[2]),
    )
    den = a[6] * u + a[7] * v + 1
    return (a[3] * u + a[4] * v + a[5]) / den, (a[0] * u + a[1] * v + a[2]) / den


def sequence(source, start, end, quad, *, fps=15, upper=False):
    """Decode in timestamp order and classify source-colour dot cores."""
    # Decode only the display neighbourhood to keep peak memory bounded.
    crop = (480, 230, 920, 550) if source == "youtube" else (510, 225, 420, 220)
    x0, y0, cw, ch = crop
    quad = [(x - x0, y - y0) for x, y in quad]
    yy, xx = coordinates(
        quad,
        265 if upper else 64,
        24 if upper else 32,
        (-0.25, 1.25, -0.37, -0.06) if upper else (0, 1, 0, 1),
    )
    process = subprocess.Popen(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-ss",
            str(start),
            "-i",
            str(SOURCES / f"{source}.mp4"),
            "-t",
            str(end - start),
            "-vf",
            # Crop in RGB. YUV420's default crop rounds an odd y=225 down to
            # 224, silently shifting the calibrated point grid by one pixel.
            f"fps={fps},format=rgb24,crop={cw}:{ch}:{x0}:{y0}:exact=1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    frames = []
    while True:
        raw = process.stdout.read(cw * ch * 3)
        if not raw:
            break
        if len(raw) != cw * ch * 3:
            raise RuntimeError("Truncated reference frame")
        rgb = np.frombuffer(raw, np.uint8).reshape(ch, cw, 3)
        smooth = gaussian_filter(rgb.astype(float), (0.35, 0.35, 0))
        samples = []
        # A core neighbourhood tolerates subpixel registration residuals while
        # remaining inside its own source cell. Never dilate to adjacent cells.
        radius = 0.7 if source == "instagram" or upper else 1.2
        for dy, dx in ((0, 0), (-radius, 0), (radius, 0), (0, -radius), (0, radius)):
            samples.append(
                np.stack(
                    [
                        map_coordinates(smooth[..., c], [yy + dy, xx + dx], order=1)
                        for c in range(3)
                    ],
                    axis=-1,
                )
            )
        colour = np.max(samples, axis=0)
        r, g, b = np.moveaxis(colour, -1, 0)
        # Purple unlit phosphor has substantial green/blue luminance. Require
        # the cyan-white colour relation as well as a bright core, rather than
        # classifying all illuminated glass as white artwork.
        white = (g > 175) & (b > 165) & (g >= r * 0.97) & (b >= r * 0.96)
        # Amber can clip R and G together; distinguish it by its lower blue.
        red = (r > (215 if source == "instagram" else 195)) & (r - g > 20) & (r - b > 45)
        if upper:
            white = (g > 130) & (b > 120) & (g >= r * 0.95)
            frames.append(white.astype(np.uint8))
        else:
            frames.append(red.astype(np.uint8) | (white.astype(np.uint8) << 1))
    error = process.stderr.read().decode("utf-8", errors="replace")
    if process.wait() != 0 or not frames:
        raise RuntimeError(error or "No reference frames decoded")
    result = np.asarray(frames, np.uint8)
    return result, {
        "source": source,
        "start_s": start,
        "end_s": end,
        "fps": fps,
        "source_uncertainty_s": 1 / 30,
        "quad_xy": [[x + x0, y + y0] for x, y in quad],
        "shape": list(result.shape),
        "packed": base64.b85encode(zlib.compress(result.tobytes(), 9)).decode("ascii"),
    }


def japanese():
    """Rasterise the approved standard Windows Meiryo face once at build time."""
    path = pygame.font.match_font("meiryo")
    if not path:
        raise RuntimeError("Windows standard Meiryo is required to build Japanese glyphs")
    font = pygame.font.Font(path, 18)
    characters = sorted(set("調整モード"))
    images = {c: font.render(c, True, (255, 255, 255)) for c in characters}
    rects = {c: im.get_bounding_rect() for c, im in images.items()}
    upper = min(r.top for r in rects.values())
    lower = max(r.bottom for r in rects.values())
    scale = 16 / (lower - upper)
    result = {}
    for char in characters:
        rect = rects[char]
        image = images[char].subsurface((rect.left, upper, rect.width, lower - upper))
        # Keep the full character at a shared cap; thin only this small grid.
        target = (max(1, round(rect.w * scale)), 16)
        # Transparent pixels still carry the foreground RGB. Sample coverage,
        # otherwise a Japanese glyph collapses into a thinned solid rectangle.
        mask = pygame.surfarray.array_alpha(pygame.transform.smoothscale(image, target)).T > 110
        mask = thin_strokes(mask)
        bank = np.zeros((21, mask.shape[1] + 2), bool)
        bank[2:18, 1:-1] = mask
        result[char] = encoded(bank)
    return {
        "family": "Meiryo",
        "file": str(path),
        "sha256": hashlib.sha256(open(path, "rb").read()).hexdigest(),
        "cap_dots": 16,
        "glyphs": result,
        "scope": "User-approved standard font, not the factory Japanese font",
    }


def upper_icons():
    """Trace the wide silhouettes at the observed point spacing and baseline."""
    result = {}
    for name, (second, quad) in ICONS.items():
        decoded = subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-ss",
                str(second),
                "-i",
                str(SOURCES / "youtube.mp4"),
                "-frames:v",
                "1",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-",
            ],
            capture_output=True,
            check=True,
        )
        rgb = np.frombuffer(decoded.stdout, np.uint8).reshape(1080, 1920, 3)
        smooth = gaussian_filter(rgb.astype(float), (0.35, 0.35, 0))
        columns, rows = (33, 17) if name == "eq" else (32, 16)
        yy, xx = coordinates(quad, columns, rows)
        radius = 0.3 if name == "eq" else 0.6
        samples = [
            np.stack(
                [map_coordinates(smooth[..., c], [yy + dy, xx + dx], order=1) for c in range(3)], -1
            )
            for dy, dx in ((0, 0), (-radius, 0), (radius, 0), (0, -radius), (0, radius))
        ]
        r, g, b = np.moveaxis(np.max(samples, 0), -1, 0)
        # Use the lower-exposure 153.6s EQ sample. Later frames clip the glow
        # between adjacent bars and no longer resolve the dark gaps reliably.
        green, blue = (175, 165) if name == "eq" else (140, 130)
        mask = (g > green) & (b > blue) & (g >= r * 0.95)
        bank = np.zeros((21, columns), bool)
        bank[2 : 2 + rows] = mask
        result[name] = {
            "source": "youtube",
            "time_s": second,
            "quad_xy": quad,
            "grid": [columns, rows],
            "rows": encoded(bank),
            "core_green_gt": green,
            "core_blue_gt": blue,
            "sample_radius": radius,
            "scope": "Observed icon silhouette; source pixel exposure is not factory scan data",
        }
    return result


def save_assets(output):
    """Write the single runtime asset and its reproducibility checksum together."""
    path = ASSETS / "effects.json"
    path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    (REPORT / "assets.json").write_text(
        json.dumps(
            {
                "sequences": len(output["sequences"]),
                "icons": len(output["icons"]),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "scope": output["scope"],
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def exclude_wipes(frames, data):
    """Remove global parallel-stripe transitions from normal motif libraries."""
    yy, xx = np.indices((32, 64))
    keep = []
    for index, frame in enumerate(frames):
        mask = frame > 0
        wipe = False
        if mask.sum() > 50:
            for sign in (-1, 1):
                for period in range(7, 17):
                    phase = (xx + sign * yy) % period
                    lit = np.bincount(phase[mask], minlength=period)
                    total = np.bincount(phase.ravel(), minlength=period)
                    if (
                        lit[np.argsort(lit)[-2:]].sum() / mask.sum() > 0.87
                        and (lit / total).max() > 0.55
                    ):
                        wipe = True
                        break
                if wipe:
                    break
        if not wipe:
            keep.append(index)
    if not keep:
        raise ValueError("Normal motif segment contains only a source-change wipe")
    data["source_frame_indices"] = keep
    data["excluded_wipe_frames"] = len(frames) - len(keep)
    result = frames[keep]
    data["shape"] = list(result.shape)
    data["packed"] = base64.b85encode(zlib.compress(result.tobytes(), 9)).decode("ascii")
    return result


def main():
    """Build the point-mask library and a review of every independent component."""
    pygame.font.init()
    REPORT.mkdir(parents=True, exist_ok=True)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--icons-only", action="store_true", help="Refresh only the traced upper icons"
    )
    args = parser.parse_args()
    if args.icons_only:
        output = json.loads((ASSETS / "effects.json").read_text(encoding="utf-8"))
        output["icons"] = upper_icons()
        save_assets(output)
        return
    output = {
        "version": 1,
        "scope": "Observed artwork; audio response and loop timing are approximations",
        "codec": "zlib+base85 uint8 row-major; bit0 red, bit1 white",
        "sequences": {},
    }
    samples = []
    for kind, spans in (("red", RED), ("white", WHITE)):
        for i, (start, end) in enumerate(spans, 1):
            frames, data = sequence("youtube", start, end, HD)
            # Store colours independently so user combinations do not inherit
            # the other colour's source pattern or its random phase.
            frames &= 1 if kind == "red" else 2
            frames = exclude_wipes(frames, data)
            output["sequences"][f"{kind}_{i}"] = data
            samples.append((f"{kind.upper()}-{i}", frames[len(frames) // 2]))
            print(f"Traced {kind}-{i}: {len(frames)} frames", flush=True)
    for name, (start, end) in SPECIAL.items():
        frames, data = sequence("instagram", start, end, IG)
        output["sequences"][name] = data
        samples.append((name, frames[len(frames) // 2]))
    for index, (start, end) in PRESETS.items():
        frames, data = sequence("instagram", start, end, IG)
        output["sequences"][f"preset_{index}"] = data
        samples.append((f"preset_{index}", frames[len(frames) // 2]))
    for name, start, end, quad in (
        ("opening", 12.4, 16.3, HD),
        ("source_tuner", 381.4, 382.8, AUX),
        ("source_disc", 382.8, 385.2, AUX),
        ("source_aux", 385.2, 386.2, AUX),
    ):
        frames, data = sequence("youtube", start, end, quad, fps=30)
        output["sequences"][name] = data
        if name == "opening":
            _, top = sequence("youtube", start, end, quad, fps=30, upper=True)
            output["sequences"]["opening_upper"] = top
        samples.append((name, frames[len(frames) // 2]))
    output["japanese"] = japanese()
    output["icons"] = upper_icons()
    output["source_sha256"] = {
        name: hashlib.sha256((SOURCES / f"{name}.mp4").read_bytes()).hexdigest()
        for name in ("youtube", "instagram")
    }
    save_assets(output)
    font = pygame.font.SysFont("meiryo", 18)
    sheet = pygame.Surface((5 * 330, 8 * 198))
    sheet.fill((4, 6, 10))
    for i, (name, mask) in enumerate(samples):
        rgb = np.zeros((32, 64, 3), np.uint8)
        rgb[mask & 1 > 0] = (255, 27, 21)
        rgb[mask & 2 > 0] = (220, 255, 255)
        image = pygame.surfarray.make_surface(rgb.transpose(1, 0, 2))
        x, y = i % 5 * 330, i // 5 * 198
        sheet.blit(font.render(name, True, (225, 235, 240)), (x + 5, y + 3))
        sheet.blit(pygame.transform.scale(image, (320, 160)), (x + 5, y + 29))
    pygame.image.save(sheet, str(REPORT / "traced_components.png"))
    pygame.quit()


if __name__ == "__main__":
    main()
