"""Reconstruct colour-separated 9000MJ artwork from the retained HD reference.

This is a reproducible asset build, not a comparison oracle. Independent frames
and manually inspected emitter sites belong in the visual review. No audio is
read or shipped. A measured checker lattice separates red cores from white glow.
After a full rebuild, run rebuild_dpx9000_followup.py --apply to install the
approved central opening, clean stripe-only transition and Driving corrections.
"""

import base64
import json
import os
import subprocess
import zlib

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame
from build_dpx9000_effects import ASSETS, RED, SOURCES, WHITE, coordinates
from scipy.ndimage import convolve, gaussian_filter, label, map_coordinates
from scipy.optimize import least_squares

from car_dsp_lab.common.paths import PROJECT_ROOT

OUT = PROJECT_ROOT / "reports/reference_9000/review_revision"
HEADER = [(542.5, 272.4), (1361.5, 272.4), (1361.5, 359.2), (542.5, 359.2)]
# Global optical calibration from the periodic emitter grid, independent of
# motif contours. This also accounts for the slight horizontal/vertical pitch
# difference. Never fit a separate warp to make each picture score better.
HD = [(677.1, 375.5), (1225.25, 375.5), (1225.25, 654.35), (677.1, 654.35)]
YY, XX = np.indices((32, 64))
WHITE_SITES = (XX + YY) % 2 == 0


def video(start, end):
    """Yield native RGB samples, using exact RGB cropping before enlargement."""
    process = subprocess.Popen(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-ss",
            str(start),
            "-i",
            str(SOURCES / "youtube.mp4"),
            "-t",
            str(end - start),
            "-vf",
            "fps=30,format=rgb24,crop=920:550:480:230:exact=1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    while raw := process.stdout.read(920 * 550 * 3):
        if len(raw) != 920 * 550 * 3:
            raise RuntimeError("Reference decoder returned an incomplete frame")
        yield np.frombuffer(raw, np.uint8).reshape(550, 920, 3)
    error = process.stderr.read().decode("utf-8", errors="replace")
    if process.wait():
        raise RuntimeError(error)


def cores(rgb, quad, shape=(32, 64), radius=0.65):
    """Sample a core, not its neighbouring bloom, after weak optical denoising."""
    yy, xx = coordinates([(x - 480, y - 230) for x, y in quad], shape[1], shape[0])
    smooth = gaussian_filter(rgb.astype(np.float32), (0.35, 0.35, 0))
    return np.max(
        [
            np.stack(
                [map_coordinates(smooth[..., c], [yy + dy, xx + dx], order=1) for c in range(3)], -1
            )
            for dy, dx in ((0, 0), (radius, 0), (-radius, 0), (0, radius), (0, -radius))
        ],
        axis=0,
    )


def classify(rgb):
    """Keep warm white cores; reject purple glass and halos of the other colour."""
    r, g, b = np.moveaxis(cores(rgb, HD), -1, 0)
    white = (g > 170) & (b > 155) & WHITE_SITES
    red = (r > 190) & (r - g > 16) & (r - b > 42) & ~WHITE_SITES
    return red.astype(np.uint8) | (white.astype(np.uint8) << 1)


def repair(frames, bit, *, filled=False):
    """Repair a lost core, preserving the opposite colour and hollow outlines.

    A one-frame dropout must be at most three cores in an otherwise stationary
    pose. Filled hearts additionally permit four same-colour diagonal neighbours to
    restore a single interior core. No dilation or general hole fill is used.
    """
    masks = (frames & bit) > 0
    previous = masks.copy()
    for i in range(1, len(masks) - 1):
        before, now, after = previous[i - 1 : i + 2]
        missing = before & after & ~now
        if (
            0 < missing.sum() <= 3
            and np.count_nonzero(before ^ after) <= 3
            and np.count_nonzero(before ^ now) <= 3
        ):
            masks[i] |= missing
    if filled:
        kernel = np.array([[1, 0, 1], [0, 0, 0], [1, 0, 1]], np.uint8)
        for mask in masks:
            mask |= convolve(mask.astype(np.uint8), kernel, mode="constant") == 4
    return masks.astype(np.uint8) * bit


def is_wipe(frame):
    """Recognise global diagonal stripes; hearts and tiled rings are retained."""
    mask = frame > 0
    if mask.sum() < 150:
        return False
    for sign in (-1, 1):
        for period in range(7, 17):
            phase = (XX + sign * YY) % period
            count = np.bincount(phase[mask], minlength=period)
            if count[np.argsort(count)[-3:]].sum() / mask.sum() > 0.83:
                return True
    return False


def packed(frames, start, end, *, quad=HD):
    """Retain timestamps, calibration and the bounded lossless runtime table."""
    return {
        "source": "youtube",
        "start_s": start,
        "end_s": end,
        "fps": 30,
        "quad_xy": quad,
        "shape": list(frames.shape),
        "packed": base64.b85encode(zlib.compress(frames.tobytes(), 9)).decode("ascii"),
    }


def circles(frames):
    """Fit isolated bubble rings; leave intersecting rings and tiny seeds intact."""
    result, residual = [], frames.copy()
    cross = np.array([[0, 1, 0], [1, 0, 1], [0, 1, 0]])
    for frame, leftovers in zip(frames, residual):
        mask = (frame & 2) > 0
        full = mask | (~WHITE_SITES & (convolve(mask.astype(int), cross) >= 2))
        regions, count = label(full, np.ones((3, 3)))
        found = []
        for component in range(1, count + 1):
            points = mask & (regions == component)
            y, x = np.nonzero(points)
            if len(x) < 12 or np.ptp(x) < 4 or np.ptp(y) < 4:
                continue
            fit = least_squares(
                lambda p, x=x, y=y: np.hypot(x - p[0], y - p[1]) - p[2],
                [x.mean(), y.mean(), (np.ptp(x) + np.ptp(y)) / 4],
            )
            cx, cy, radius = fit.x
            if not 1.5 < radius < 14 or np.mean(fit.fun**2) ** 0.5 > 0.65:
                continue
            distance = np.abs(np.hypot(XX - cx, YY - cy) - radius)
            best = None
            for thickness in (0.50, 0.60, 0.70, 0.80):
                candidate = (distance <= thickness) & WHITE_SITES
                score = 2 * np.count_nonzero(candidate & points) / (candidate.sum() + points.sum())
                if best is None or score > best[0]:
                    best = score, thickness, candidate
            if best[0] >= 0.90:
                found.append([round(cx, 4), round(cy, 4), round(radius, 4), best[1]])
                leftovers[points] = 0
        result.append(found)
    return result, residual


def decode(frames):
    """Make red and white at their physical sites visible in inspection sheets."""
    rgb = np.full((*frames.shape, 3), (18, 11, 22), np.uint8)
    rgb[frames & 1 > 0] = (255, 30, 20)
    rgb[frames & 2 > 0] = (220, 255, 255)
    return pygame.surfarray.make_surface(rgb.transpose(1, 0, 2))


def main():
    """Build HD masters, transition and header candidates; leave originals intact."""
    pygame.font.init()
    OUT.mkdir(parents=True, exist_ok=True)
    data = {
        "version": 2,
        "fps": 30,
        "lattice": "red odd, white even",
        "scope": "HD artwork reconstruction; factory PCM response remains approximate",
        "sequences": {},
        "header": {},
    }
    sheet = pygame.Surface((5 * 520, 4 * 295))
    sheet.fill((5, 7, 10))
    font = pygame.font.SysFont("meiryo", 18)
    for kind, spans, bit in (("red", RED, 1), ("white", WHITE, 2)):
        for number, (start, end) in enumerate(spans, 1):
            raw = np.asarray([classify(rgb) for rgb in video(start, end)], np.uint8)
            keep = [i for i, f in enumerate(raw) if not is_wipe(f)]
            if not keep:
                raise ValueError(f"Only transition found: {kind} {number}")
            # Do not compress time when removing a scan wipe. Substitute a
            # neighbouring normal pose, keeping original source frame times.
            normal = raw.copy()
            for index in range(len(raw)):
                if index not in keep:
                    normal[index] = raw[min(keep, key=lambda k: abs(k - index))]
            masks = repair(normal, bit, filled=number == 3)
            item = packed(masks, start, end)
            if kind == "white" and number == 5:
                fitted, residual = circles(masks)
                item["circles"] = fitted
                item["residual"] = packed(residual, start, end)
            item["transition_frame_indices"] = [i for i in range(len(raw)) if i not in keep]
            data["sequences"][f"{kind}_{number}"] = item
            index = (0 if kind == "red" else 10) + number - 1
            left, top = index % 5 * 520, index // 5 * 295
            sheet.blit(
                font.render(f"{kind.upper()}-{number}", True, (230, 245, 245)), (left + 5, top + 4)
            )
            sheet.blit(
                pygame.transform.scale(decode(masks[len(masks) // 2]), (512, 256)),
                (left + 4, top + 33),
            )
            print(
                f"{kind}-{number}: {len(raw)} source samples, {len(raw) - len(keep)} wipe samples",
                flush=True,
            )
    # The selected wipe has both diagonals, before settling into RED-3.
    start, end = 210.03, 210.97
    wipes = np.asarray([classify(rgb) for rgb in video(start, end)], np.uint8)
    data["sequences"]["colour_wipe"] = packed(wipes, start, end)
    # The header logo is sampled at a high core threshold: the old G>130 gate
    # turned its bloom into an unreadable solid polygon.
    start, end = 12.4, 16.3
    headers = []
    for rgb in video(start, end):
        r, g, b = np.moveaxis(cores(rgb, HEADER, (24, 265), 0.25), -1, 0)
        headers.append(((g > 215) & (b > 190) & (g > r * 0.90)).astype(np.uint8))
    data["sequences"]["opening_upper"] = packed(np.asarray(headers), start, end, quad=HEADER)
    # Dedicated cheetah poses: the right half is text-free in this interval.
    poses, observations = [], []
    for index, rgb in enumerate(video(151.77, 152.27)):
        _, green, blue = np.moveaxis(cores(rgb, HEADER, (24, 265), 0.20), -1, 0)
        mask = (green > 215) & (blue > 190)
        mask[:, :130] = False
        ys, xs = np.nonzero(mask)
        if not len(xs):
            continue
        left, right = int(xs.min()), int(xs.max()) + 1
        if right - left > 46:
            raise ValueError("Cheetah crop contains another header element")
        bank = np.zeros((24, 46), np.uint8)
        bank[:, : right - left] = mask[:, left:right]
        poses.append(["".join(str(v) for v in row) for row in bank])
        observations.append({"time_s": 151.77 + index / 30, "left": left, "right": right})
    data["header"]["cheetah"] = {
        "poses": poses,
        "observations": observations,
        "fps": 30,
        "run_delay_s": 0.77,
        "end_s": 2.5,
        "left_at_run_start": 216,
        "columns_per_s": 146,
        "direction": "right_to_left",
    }
    # Keep a complete, time-stamped traversal too. Source-held 16/17-column
    # jumps must not be replaced by a smooth guessed trajectory.
    traversal, left_edges = [], []
    for index, rgb in enumerate(video(151.6, 153.3)):
        second = 151.6 + index / 30
        _, green, blue = np.moveaxis(cores(rgb, HEADER, (24, 265), 0.20), -1, 0)
        mask = (green > 215) & (blue > 190)
        mask[:, : max(0, round(130 - max(0, second - 152.2) * 200))] = False
        xs = np.nonzero(mask)[1]
        left_edges.append(int(xs.min()) if len(xs) else (left_edges[-1] if left_edges else 265))
        traversal.append(mask.astype(np.uint8))
    data["sequences"]["cheetah_upper"] = packed(np.asarray(traversal), 151.6, 153.3, quad=HEADER)
    data["header"]["cheetah"]["left_edges"] = left_edges
    data["header"]["cheetah"]["traversal_delay_s"] = 0.6
    # Bold EQ only, from the user's enlarged source. Its rectangular strokes
    # occupy the same cap height as the common font, not a bold whole page.
    image = pygame.image.load(str(OUT / "user_originals/eq_logo.png"))
    rgb = pygame.surfarray.array3d(image).transpose(1, 0, 2).astype(float)
    r, g, b = np.moveaxis(gaussian_filter(rgb, (0.35, 0.35, 0)), -1, 0)
    mask = (r > 110) & (g > 145) & (b > 130)
    mask[:7] = False
    mask[:, :5] = False
    ys, xs = np.nonzero(mask)
    mask = mask[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    data["header"]["bold_eq"] = {
        "rows": ["".join("1" if v else "0" for v in row) for row in mask],
        "cap_rows": 16,
        "source": "user eq_logo.png; native optical core silhouette",
        "uncertainty": "Physical font grid is unresolved; no claim of factory-ROM 99%",
    }
    (ASSETS / "review_art.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    pygame.image.save(sheet, str(OUT / "rebuilt_motifs.png"))
    pygame.image.save(
        pygame.transform.scale(decode(np.asarray(headers)[24] * 2), (1325, 120)),
        str(OUT / "opening_rebuilt_points.png"),
    )
    print("Saved HD revision masters", flush=True)


if __name__ == "__main__":
    main()
