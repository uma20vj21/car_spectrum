"""Rebuild only the approved central opening, diagonal wipe and Driving layers.

Source movies remain in reports. Runtime assets contain emitter states rather
than photographs or audio. Optical grid calibration is fixed for each movie;
light bloom is never used to widen a reconstructed line.
"""

import argparse
import base64
import json
import os
import subprocess
import zlib

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame
from build_dpx9000_effects import ASSETS, SOURCES, coordinates
from rebuild_dpx9000_art import HD, WHITE_SITES, decode, repair
from scipy.ndimage import gaussian_filter, map_coordinates

from car_dsp_lab.common.paths import PROJECT_ROOT

OUT = PROJECT_ROOT / "reports/reference_9000/followup"
# Fixed emitter-pitch calibration, measured across four separate source times.
IG = [(604.625, 288.589), (844.417, 287.595), (846.391, 409.421), (603.638, 410.415)]
YY, XX = np.indices((32, 64))


def video(source, start, end):
    """Decode native timestamp-ordered RGB crops without changing source audio."""
    crop = (650, 360, 600, 320) if source == "youtube" else (590, 275, 280, 150)
    x0, y0, width, height = crop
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
            f"fps=30,format=rgb24,crop={width}:{height}:{x0}:{y0}:exact=1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    while raw := process.stdout.read(width * height * 3):
        if len(raw) != width * height * 3:
            raise RuntimeError("Incomplete reference frame")
        yield np.frombuffer(raw, np.uint8).reshape(height, width, 3), (x0, y0)
    error = process.stderr.read().decode("utf-8", errors="replace")
    if process.wait():
        raise RuntimeError(error)


def cores(rgb, quad, origin):
    """Read narrow emitter cores after weak denoising, before any enlargement."""
    y, x = coordinates([(u - origin[0], v - origin[1]) for u, v in quad], 64, 32)
    smooth = gaussian_filter(rgb.astype(np.float32), (0.35, 0.35, 0))
    return np.max(
        [
            np.stack(
                [map_coordinates(smooth[..., c], [y + dy, x + dx], order=1) for c in range(3)], -1
            )
            for dy, dx in ((0, 0), (0.35, 0), (-0.35, 0), (0, 0.35), (0, -0.35))
        ],
        0,
    )


def classify(rgb, source, origin):
    """Separate warm white from red at their calibrated physical sites."""
    r, g, b = np.moveaxis(cores(rgb, HD if source == "youtube" else IG, origin), -1, 0)
    if source == "youtube":
        white = (g > 200) & (b > 190) & WHITE_SITES
        red = (r > 225) & (r - b > 40) & ~WHITE_SITES
    else:
        white = (g > 215) & (b > 205) & WHITE_SITES
        red = (r > 225) & (r - b > 40) & ~WHITE_SITES
    return red.astype(np.uint8) | (white.astype(np.uint8) << 1)


def packed(frames, source, start, end, quad):
    """Store the bounded lossless table and its reproducible source registration."""
    return {
        "source": source,
        "start_s": start,
        "end_s": end,
        "fps": 30,
        "quad_xy": quad,
        "shape": list(frames.shape),
        "packed": base64.b85encode(zlib.compress(frames.tobytes(), 9)).decode("ascii"),
    }


def stripes(frame, bit):
    """Complete a dim point along a measured diagonal, retaining wipe fronts.

    Both orientations coexist while the sweep changes direction. Completing
    whole-screen parallel lines would erase that front. Only supported finite
    segments are reconstructed. The input interval excludes normal artwork.
    """
    sites = WHITE_SITES if bit == 2 else ~WHITE_SITES
    seen = (frame & bit) > 0
    result = seen.copy()
    segments = []
    for sign in (-1, 1):
        diagonal = XX + sign * YY
        for offset in np.unique(diagonal[seen]):
            points = np.flatnonzero(seen & (diagonal == offset))
            if len(points) < 4:
                continue
            low, high = np.unravel_index([points.min(), points.max()], seen.shape)[0]
            segment = (diagonal == offset) & (YY >= low) & (YY <= high) & sites
            if np.count_nonzero(segment & seen) / segment.sum() >= 0.9:
                result |= segment
                segments.append([sign, int(offset), int(low), int(high)])
    score = 2 * np.count_nonzero(result & seen) / max(1, result.sum() + seen.sum())
    return result.astype(np.uint8) * bit, {
        "bit": bit,
        "f1_to_cores": float(score),
        "segments": segments,
    }


def complete_strokes(frames, observations, source):
    """Repair an isolated dim core only along an observed same-colour stroke.

    Neighbouring lit sites on both sides and a remaining visible core are
    required. This cannot flood-fill a ring or turn its bloom into a thick edge.
    """
    repaired = frames.copy()
    for frame, rgb in zip(repaired, observations):
        r, g, b = np.moveaxis(rgb, -1, 0)
        for bit, sites, dim in (
            (1, ~WHITE_SITES, (r > 200) & (r - b > 35)),
            (2, WHITE_SITES, (g > (185 if source == "youtube" else 190)) & (b > 180)),
        ):
            mask = (frame & bit) > 0
            support = np.zeros_like(mask)
            for dy, dx in ((0, 2), (2, 0), (1, 1), (1, -1)):
                a = np.roll(mask, (dy, dx), (0, 1))
                z = np.roll(mask, (-dy, -dx), (0, 1))
                support |= a & z
            support[:2] = support[-2:] = False
            support[:, :2] = support[:, -2:] = False
            missing = support & sites & dim & ~mask
            # Many dim sites at once describe glow or a changing pose, not
            # isolated recording loss. Never turn those sites into new art.
            if np.count_nonzero(missing) <= 3:
                frame[missing] |= bit
    return repaired


def candidates():
    """Build candidate layers while leaving all approved header assets untouched."""
    layers = {}
    for name, source, start, end in (
        ("opening", "youtube", 12.4, 16.3),
        ("colour_wipe", "youtube", 210.03, 210.63),
        ("driving", "instagram", 131.0, 133.4),
    ):
        decoded = list(video(source, start, end))
        observations = [
            cores(rgb, HD if source == "youtube" else IG, origin) for rgb, origin in decoded
        ]
        frames = np.asarray([classify(rgb, source, origin) for rgb, origin in decoded], np.uint8)
        frames = repair(frames, 1) | repair(frames, 2)
        if name != "colour_wipe":
            frames = complete_strokes(frames, observations, source)
        metadata = {}
        if name == "opening":
            flashes = []
            for i, frame in enumerate(frames):
                if np.count_nonzero(frame & 1) > 970 and np.count_nonzero(frame & 2) > 970:
                    frames[i] = (~WHITE_SITES).astype(np.uint8) | (
                        WHITE_SITES.astype(np.uint8) << 1
                    )
                    flashes.append(i)
            metadata["full_plane_flash_indices"] = flashes
        elif name == "colour_wipe":
            measurements = []
            for i, frame in enumerate(frames):
                red, rm = stripes(frame, 1)
                white, wm = stripes(frame, 2)
                measurements.append({"frame": i, "red": rm, "white": wm})
                frames[i] = red | white
            metadata["diagonal_models"] = measurements
            print(
                "wipe fit",
                [
                    (
                        i["frame"],
                        round(i["red"]["f1_to_cores"], 3),
                        round(i["white"]["f1_to_cores"], 3),
                    )
                    for i in measurements
                ],
            )
        layers[name] = (
            packed(frames, source, start, end, HD if source == "youtube" else IG) | metadata
        )
        print(f"{name}: {len(frames)} frames", flush=True)
    return layers


def main():
    """Write a review candidate; --apply explicitly installs only these three layers."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    options = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    layers = candidates()
    (OUT / "candidate_layers.json").write_text(json.dumps(layers, indent=2), encoding="utf-8")
    if options.apply:
        target = ASSETS / "review_art.json"
        data = json.loads(target.read_text(encoding="utf-8"))
        data["sequences"].update(layers)
        data["followup"] = {
            "specification": "DPX9000_TRANSITION_OPENING_DRIVING.md",
            "date": "2026-11-09",
            "bloom_in_shape": False,
        }
        target.write_text(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
        )
    pygame.font.init()
    font = pygame.font.SysFont("meiryo", 16)
    sheet = pygame.Surface((1280, 4 * 345))
    sheet.fill((0, 0, 0))
    for row, (name, index) in enumerate(
        (("opening", 24), ("opening", 33), ("colour_wipe", 8), ("driving", 30))
    ):
        item = layers[name]
        frames = np.frombuffer(zlib.decompress(base64.b85decode(item["packed"])), np.uint8).reshape(
            item["shape"]
        )
        second = item["start_s"] + index / 30
        from review_dpx9000_effects import rectify, source_frame

        rgb = rectify(source_frame(item["source"], second), item["quad_xy"], (640, 320))
        sheet.blit(
            font.render(f"{name} {second:.3f}s / source", True, (230, 240, 240)), (4, row * 345)
        )
        sheet.blit(pygame.surfarray.make_surface(rgb.transpose(1, 0, 2)), (0, row * 345 + 25))
        sheet.blit(pygame.transform.scale(decode(frames[index]), (640, 320)), (640, row * 345 + 25))
    pygame.image.save(sheet, str(OUT / "candidate_core_review.png"))


if __name__ == "__main__":
    main()
