"""Rebuild the approved batch from native optical cores, never movie textures.

All artwork stays on the measured alternating 64x32 emitter lattice. Source
movies and correction provenance remain in reports; the app receives only small
lossless point tables. Run the independent review after applying these assets.
"""

import argparse
import base64
import json
import os
import subprocess
import zlib

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from build_dpx9000_effects import ASSETS, AUX, SOURCES, coordinates
from dpx910_strokes import thin_strokes
from prepare_dpx9000_batch import OUT as RESEARCH
from rebuild_dpx9000_art import WHITE_SITES, decode, repair
from rebuild_dpx9000_followup import IG
from review_dpx9000_effects import rectify
from scipy.ndimage import gaussian_filter, map_coordinates

from car_dsp_lab.common.paths import PROJECT_ROOT

OUT = PROJECT_ROOT / "reports/reference_9000/final_batch"
# Stable, labelled normal poses. Entry curtains are reconstructed separately.
FIELDS = {
    "k_stadium": ("Stadium", 96.7, 99.0),
    "k_hall": ("Concert", 100.3, 103.0),
    "k_live": ("Live House", 105.2, 107.4),
    "k_theater": ("Theater", 109.2, 111.9),
    "k_disco": ("Disco", 113.5, 115.5),
    "k_jazz": ("Jazz Club", 122.3, 124.0),
    "k_studio": ("Studio", 125.6, 128.0),
    "k_listening": ("Listening", 129.7, 132.2),
    "k_church": ("Church", 134.0, 135.6),
    "k_bypass": ("Bypass", 138.7, 140.5),
}


def stream(path, start, end, crop):
    """Decode a bounded native RGB neighbourhood at original 30Hz timestamps."""
    x, y, w, h = crop
    proc = subprocess.Popen(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-ss",
            str(start),
            "-i",
            str(path),
            "-t",
            str(end - start),
            "-vf",
            f"fps=30,format=rgb24,crop={w}:{h}:{x}:{y}:exact=1",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "-",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    while raw := proc.stdout.read(w * h * 3):
        if len(raw) != w * h * 3:
            raise RuntimeError("Incomplete reference exposure")
        yield np.frombuffer(raw, np.uint8).reshape(h, w, 3)
    error = proc.stderr.read().decode("utf-8", errors="replace")
    if proc.wait():
        raise RuntimeError(error)


def observe(rgb, quad, origin, radius=0.65):
    """Read warm white inside a core, without broadening into adjacent bloom."""
    yy, xx = coordinates([(x - origin[0], y - origin[1]) for x, y in quad], 64, 32)
    smooth = gaussian_filter(rgb.astype(np.float32), (0.35, 0.35, 0))
    values = np.max(
        [
            np.stack(
                [map_coordinates(smooth[..., c], [yy + dy, xx + dx], order=1) for c in range(3)], -1
            )
            for dy, dx in ((0, 0), (radius, 0), (-radius, 0), (0, radius), (0, -radius))
        ],
        0,
    )
    r, g, b = np.moveaxis(values, -1, 0)
    white = (g > 180) & (b > 165) & WHITE_SITES
    red = (r > 205) & (r - b > 45) & ~WHITE_SITES
    return red.astype(np.uint8) | (white.astype(np.uint8) << 1)


def pack(frames, source, start, end, quad):
    """Store bounded point tables with the source and camera registration."""
    return {
        "source": source,
        "start_s": start,
        "end_s": end,
        "fps": 30,
        "quad_xy": np.asarray(quad).tolist(),
        "shape": list(frames.shape),
        "packed": base64.b85encode(zlib.compress(frames.tobytes(), 9)).decode("ascii"),
    }


def extracted(path, source, start, end, quad, crop):
    """Repair only a few isolated exposure losses in an otherwise stable pose."""
    raw = np.asarray(
        [observe(rgb, quad, crop[:2]) for rgb in stream(path, start, end, crop)], np.uint8
    )
    fixed = repair(raw, 1) | repair(raw, 2)
    return fixed, pack(fixed, source, start, end, quad)


def trim_wipes(data):
    """Remove known per-colour entry contamination without compressing time."""
    changes = {}
    for name, count in (("red_2", 4), ("white_1", 3), ("red_5", 3)):
        item = data["sequences"][name]
        frames = np.frombuffer(zlib.decompress(base64.b85decode(item["packed"])), np.uint8)
        frames = frames.reshape(item["shape"]).copy()
        frames[:count] = frames[count]
        # The last capture is also inside the RED-2 restart wipe.
        if name == "red_2":
            frames[-1] = frames[-2]
        replacement = {
            **item,
            "packed": base64.b85encode(zlib.compress(frames.tobytes(), 9)).decode("ascii"),
        }
        replacement["removed_entry_frames"] = list(range(count))
        changes[name] = replacement
    return changes


def main():
    """Build reviewable candidates, applying them only with the explicit flag."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    pygame.font.init()
    quad = json.loads((RESEARCH / "calibration.json").read_text(encoding="utf-8"))["quad_xy"]
    fields = {"version": 1, "scenes": {}}
    revision = json.loads((ASSETS / "review_art.json").read_text(encoding="utf-8"))
    sequences = trim_wipes(revision)
    rings = revision["sequences"]["white_5"]
    if "circles" in rings:
        frames = np.frombuffer(
            zlib.decompress(base64.b85decode(rings["residual"]["packed"])), np.uint8
        )
        frames = frames.reshape(rings["shape"]).copy()
        yy, xx = np.indices((32, 64))
        for frame, circles in zip(frames, rings["circles"]):
            for cx, cy, radius, thickness in circles:
                frame[(np.abs(np.hypot(xx - cx, yy - cy) - radius) <= thickness) & WHITE_SITES] = 2
        sequences["white_5"] = {
            **rings,
            "packed": base64.b85encode(zlib.compress(frames.tobytes(), 9)).decode("ascii"),
            "reconstruction": "Source-fitted rings plus observed residual cores",
        }
        sequences["white_5"].pop("circles", None)
        sequences["white_5"].pop("residual", None)
    sheet = pygame.Surface((4 * 640, 3 * 350))
    font = pygame.font.SysFont("arial", 19)
    for i, (key, (name, start, end)) in enumerate(FIELDS.items()):
        frames, item = extracted(
            RESEARCH / "instagram_new.mp4", "instagram_new", start, end, quad, (805, 510, 420, 220)
        )
        fields["scenes"][key] = {"name": name, "motion": item, "entry_s": 0.3}
        if key == "k_live":
            sequences["drumming"] = item
        x, y = i % 4 * 640, i // 4 * 350
        sheet.blit(font.render(f"{name}: first / middle / last", True, (235, 245, 245)), (x + 4, y))
        for j, ix in enumerate((0, len(frames) // 2, len(frames) - 1)):
            sheet.blit(
                pygame.transform.scale(decode(frames[ix]), (212, 106)), (x + j * 213, y + 28)
            )
        sheet.blit(
            pygame.transform.scale(decode(frames[len(frames) // 2]), (512, 256)), (x + 50, y + 88)
        )
        print(f"{key}: {len(frames)}", flush=True)
    pygame.image.save(sheet, str(OUT / "field_candidates.png"))
    # The legacy Dynamics reader rejected the warm white and mixed colour sites.
    frames, sequences["dynamics"] = extracted(
        SOURCES / "instagram.mp4", "instagram", 128.3, 129.7, IG, (590, 275, 280, 150)
    )
    for name, start, end in (("source_tuner", 381.4, 382.8), ("source_aux", 385.2, 386.2)):
        _, sequences[name] = extracted(
            SOURCES / "youtube.mp4", "youtube", start, end, AUX, (680, 495, 500, 265)
        )
    # Preserve the existing full source lengths when specified below in review.
    batch = {"version": 1, "lattice": "red odd, white even", "sequences": sequences}
    atlas_frames, _ = extracted(
        RESEARCH / "instagram_new.mp4", "instagram_new", 0, 0.4, quad, (805, 510, 420, 220)
    )
    base = ((atlas_frames & 2) > 0).mean(0) >= 0.5
    yy, xx = np.indices((32, 64))
    labels = np.zeros((32, 64), int)
    labels[(yy >= 17) & (xx < 19)] = 1
    labels[(yy >= 22) & (xx >= 19) & (xx < 43)] = 2
    labels[xx >= 42] = 3
    labels[(xx >= 42) & (yy >= 21)] = 4
    atlas = {
        "version": 1,
        "shape": [32, 64],
        "source": "instagram_new 0..0.4s",
        "mapping": "User-approved hypothesis, not factory frequency identification",
        "bands_hz": [[40, 180], [180, 600], [600, 2500], [2500, 12000]],
        "regions": [],
    }
    for i, (name, band, amplitude) in enumerate(
        (
            ("Eurasia", 2, 2.0),
            ("Africa", 0, 3.0),
            ("Oceania", 3, 1.5),
            ("North America", 1, 2.3),
            ("South America", 0, 3.0),
        )
    ):
        atlas["regions"].append(
            {
                "name": name,
                "band": band,
                "amplitude": amplitude,
                "points_yx": np.argwhere(base & (labels == i)).tolist(),
            }
        )
    # A graphical Hall symbol, separate from the approved Chaparral letters.
    from prepare_dpx9000_batch import frame

    header = rectify(frame(97.5), [(787, 455), (866, 455), (866, 493), (787, 493)], (33, 17))
    core = thin_strokes((header[..., 1] > 240) & (header[..., 2] > 225))
    symbol = np.pad(core, ((2, 2), (0, 0)))
    fields["hall_symbol"] = ["".join("1" if v else "0" for v in row) for row in symbol]
    for filename, payload in (
        ("batch_art.json", batch),
        ("sound_fields.json", fields),
        ("atlas.json", atlas),
    ):
        content = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        (OUT / filename).write_text(content, encoding="utf-8")
        if args.apply:
            if filename == "atlas.json" and (ASSETS / filename).is_file():
                current = json.loads((ASSETS / filename).read_text(encoding="utf-8"))
                if current.get("version", 0) >= 2:
                    # Keep the reviewed fixed markers and region boundaries.
                    continue
            if filename == "sound_fields.json":
                current = json.loads((ASSETS / filename).read_text(encoding="utf-8"))
                if current.get("version", 0) >= 2:
                    # The user's DSP review rejected these first candidates.
                    # Keep the separate, larger-HD DSP reconstruction intact.
                    continue
            (ASSETS / filename).write_text(content, encoding="utf-8")
    print("Candidates saved" + (" and applied" if args.apply else ""), flush=True)


if __name__ == "__main__":
    main()
