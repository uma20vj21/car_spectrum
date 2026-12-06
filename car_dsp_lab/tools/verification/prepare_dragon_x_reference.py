"""Preserve and measure the new Dragon evidence before changing the runtime.

Photometric aids and discrete core observations are saved separately. The aids
reduce broad glow; they cannot recover detail lost to clipping or compression.
"""

import hashlib
import json
import os
import shutil
import subprocess
from itertools import pairwise
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame
from build_dpx9000_effects import coordinates
from review_dpx9000_effects import rectify, save
from scipy.ndimage import center_of_mass, gaussian_filter, label, map_coordinates
from scipy.optimize import least_squares
from scipy.spatial import cKDTree

from car_dsp_lab.common.paths import PROJECT_ROOT

OUT = PROJECT_ROOT / "reports/reference_9000/dragon_x_2013487260453486814_20261117"
YY, XX = np.indices((32, 64))
WHITE = (YY + XX) % 2 == 0
ATTACHMENTS = (
    ("89e0f89f-aec0-4c5e-bc65-559982a686b3", "0m30s",
     [(483, 273), (1220, 252), (1230, 623), (489, 644)]),
    ("6146eae2-30af-4e34-b4fe-8c3177f40d11", "0m32s",
     [(502, 299), (1232, 283), (1240, 652), (513, 672)]),
    ("8765a536-71b9-4194-b754-a148cacc5369", "0m37s",
     [(494, 266), (1225, 244), (1240, 615), (502, 638)]),
)


def read(path):
    """Decode the preserved source, with rows first and no display rescaling."""
    return pygame.surfarray.array3d(pygame.image.load(path)).transpose(1, 0, 2)


def core_values(rgb, quad):
    """Sample small phosphor cores in the original image, excluding broad glow."""
    y, x = coordinates(quad, 64, 32)
    smooth = gaussian_filter(rgb.astype(np.float32), (0.35, 0.35, 0))
    values = np.stack([
        map_coordinates(smooth[..., c], [y, x], order=1) for c in range(3)
    ], -1)
    r, g, b = np.moveaxis(values, -1, 0)
    white = (g > 125) & (b > 115) & (g > r * 0.7) & WHITE
    red = (r > 145) & (r - g > 38) & (r - b > 45) & ~WHITE
    return red, white, values


def fit_grid(rgb, initial, *, multistart=True):
    """Fit only the camera plane to local optical peaks of the known lattice."""
    initial = np.asarray(initial, float)
    pitch = np.linalg.norm(initial[1] - initial[0]) / 64
    smooth = gaussian_filter(rgb.astype(np.float32), (0.45, 0.45, 0))
    r, g, b = np.moveaxis(smooth, -1, 0)
    colour_masks = ((r > 190) & (r - g > 38) & (r - b > 45),
                    (g > 155) & (b > 140) & (g > r * 0.7))
    responses = (r, .5 * (g + b))
    observations = []
    for colour, (allowed, response) in enumerate(zip(colour_masks, responses)):
        peaks = allowed.copy()
        # A broad neighbourhood is safe here: the nearest-grid-distance filter
        # below rejects side scales, text and the separate frequency legend.
        y, x = np.indices(peaks.shape)
        peaks &= (x > initial[:, 0].min() - pitch) & (x < initial[:, 0].max() + pitch)
        peaks &= (y > initial[:, 1].min() - pitch) & (y < initial[:, 1].max() + pitch)
        regions, count = label(peaks)
        if not count:
            continue
        sizes = np.bincount(regions.ravel(), minlength=count + 1)[1:]
        points = np.asarray(center_of_mass(response, regions, np.arange(1, count + 1)))[:, ::-1]
        points = points[(sizes >= 2) & (sizes < pitch * pitch)]
        observations.append((colour, points))

    def refine(seed):
        """Resolve the sub-cell camera phase before selecting the global fit."""
        quad = seed.copy()
        assignments = []
        for _ in range(5):
            assignments = []
            py, px = coordinates(quad, 64, 32)
            for colour, points in observations:
                sites = WHITE if colour == 1 else ~WHITE
                rows, cols = np.nonzero(sites)
                distance, index = cKDTree(np.column_stack((px[sites], py[sites]))).query(points)
                valid = distance < pitch * .52
                assignments.append((rows[index[valid]], cols[index[valid]], points[valid]))
            if sum(len(v[0]) for v in assignments) < 20:
                return None

            def residual(flat, selected=assignments):
                """Keep every optical core tied to the same projective plane."""
                fy, fx = coordinates(flat.reshape(4, 2), 64, 32)
                return np.concatenate([
                    (np.column_stack((fx[rows, cols], fy[rows, cols])) - points).ravel()
                    for rows, cols, points in selected
                ])

            fit = least_squares(residual, quad.ravel(), loss="soft_l1", f_scale=.4,
                                bounds=(initial.ravel() - pitch * 1.7,
                                        initial.ravel() + pitch * 1.7))
            quad = fit.x.reshape(4, 2)
        error = np.linalg.norm(residual(quad.ravel()).reshape(-1, 2), axis=1)
        return quad, error

    candidates = []
    seeds = ((0, 0), (0, .5), (0, -.5), (.5, 0), (-.5, 0),
             (.5, .5), (-.5, -.5), (.5, -.5), (-.5, .5)) if multistart else ((0, 0),)
    for dy, dx in seeds:
        result = refine(initial + np.array([dx, dy]) * pitch)
        if result is not None:
            quad, error = result
            candidates.append((np.count_nonzero(error < pitch * .12),
                               -float(np.median(error)), quad, error))
    if not candidates:
        raise ValueError("Too few optical cores for a camera-plane fit")
    _, _, quad, error = max(candidates, key=lambda v: v[:2])
    return quad, {"core_count": len(error), "median_error_px": float(np.median(error)),
                  "p90_error_px": float(np.percentile(error, 90)), "pitch_px": float(pitch)}


def sharp(red, white, scale=20):
    """Show measured emitters on black, without reproducing the camera bloom."""
    image = pygame.Surface((64 * scale, 32 * scale))
    image.fill((0, 0, 0))
    for mask, colour in ((red, (255, 32, 32)), (white, (225, 250, 250))):
        for row, col in zip(*np.nonzero(mask)):
            size = max(2, round(scale * .55))
            pygame.draw.rect(image, colour,
                             (round((col + .5) * scale - size / 2),
                              round((row + .5) * scale - size / 2), size, size))
    return image


def corrected(rgb, quad, size=(1280, 640)):
    """Reduce wide glow and noise before rectification and cubic enlargement."""
    clean = gaussian_filter(rgb.astype(np.float32), (.45, .45, 0))
    pitch = np.linalg.norm(np.asarray(quad[1]) - quad[0]) / 64
    glow = gaussian_filter(clean, (pitch * .9, pitch * .9, 0))
    clean = np.clip((clean - .38 * glow) * 1.16, 0, 255).astype(np.uint8)
    return rectify(clean, quad, size)


def native_frames():
    """Retain each real source exposure once and its exact presentation time."""
    folder = OUT / "native_frames"
    manifest_path = OUT / "native_frames.json"
    if manifest_path.exists():
        return json.loads(manifest_path.read_text(encoding="utf-8"))
    folder.mkdir(exist_ok=True)
    if any(folder.iterdir()):
        raise RuntimeError("Unfinished native extraction exists; inspect it before retrying")
    source = OUT / "source.mkv"
    frames = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_frames",
        "-show_entries", "frame=best_effort_timestamp_time", "-of", "json", str(source),
    ]))["frames"]
    subprocess.run([
        "ffmpeg", "-v", "error", "-nostdin", "-i", str(source), "-map", "0:v:0", "-an",
        "-fps_mode", "passthrough", "-start_number", "0", "-threads", "2",
        str(folder / "%06d.png"),
    ], check=True)
    files = sorted(folder.glob("*.png"))
    if len(files) != len(frames):
        raise RuntimeError("Native source timestamps and image count differ")
    records = [{"index": i, "source_pts_s": float(frame["best_effort_timestamp_time"]),
                "file": f"native_frames/{i:06d}.png"} for i, frame in enumerate(frames)]
    if any(b["source_pts_s"] <= a["source_pts_s"] for a, b in pairwise(records)):
        raise RuntimeError("Native source times are not strictly increasing")
    manifest_path.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
    return records


def track_motion():
    """Measure red columns at 0.1s intervals, retaining sparse-exposure flags."""
    quad = np.asarray([(417, 275), (829, 260), (832, 464), (424, 478)], float)
    records, reds, whites = [], [], []
    for index in range(70, 183):
        rgb = read(OUT / "frames" / f"{index:06d}.png")
        try:
            quad, stats = fit_grid(rgb, quad, multistart=index < 77)
        except ValueError:
            stats = {"core_count": 0, "median_error_px": None,
                     "registration": "Prior camera plane retained during sparse exposure"}
        red, white, _ = core_values(rgb, quad)
        # The fixed frequency legend is excluded from the animated motif.
        red[31] = white[31] = False
        records.append({"requested_s": index / 10, "quad_xy": quad.tolist(), **stats})
        reds.append(red)
        whites.append(white)
    np.savez_compressed(OUT / "motion_0p1s.npz", red=reds, white=whites)
    (OUT / "motion_0p1s.json").write_text(json.dumps(records, indent=2) + "\n",
                                         encoding="utf-8")
    sheet = pygame.Surface((1280, len(reds) * 6))
    sheet.fill("black")
    for row, red in enumerate(reds):
        for column in np.flatnonzero(red.any(axis=0)):
            pygame.draw.rect(sheet, (255, 55, 55), (int(column) * 20, row * 6, 18, 5))
    pygame.image.save(sheet, OUT / "red_space_time.png")
    return records


def native_detail(records, tracked):
    """Show the start of Dragon at the source frame rate, without interpolation."""
    chosen = [item for item in records if 7.4 <= item["source_pts_s"] < 7.94][:16]
    quad = np.asarray(tracked[4]["quad_xy"])
    sheet = pygame.Surface((1280, 4 * 185))
    sheet.fill("black")
    font = pygame.font.SysFont("meiryo", 15)
    for index, item in enumerate(chosen):
        rgb = read(OUT / item["file"])
        try:
            quad, _ = fit_grid(rgb, quad, multistart=False)
        except ValueError:
            pass
        aid = corrected(rgb, quad, (640, 320))
        pic = pygame.surfarray.make_surface(aid.transpose(1, 0, 2))
        x, y = index % 4 * 320, index // 4 * 185
        sheet.blit(pygame.transform.smoothscale(pic, (320, 160)), (x, y + 25))
        sheet.blit(font.render(f"元動画 {item['source_pts_s']:.3f}s", True, "white"), (x + 3, y + 2))
    pygame.image.save(sheet, OUT / "entry_native_frames.png")


def main():
    """Prepare the three supplied stills and the source exposure sequence."""
    pygame.font.init()
    originals = OUT / "attachments"
    originals.mkdir(exist_ok=True)
    items = []
    for number, (identifier, title, initial) in enumerate(ATTACHMENTS, 1):
        target = originals / f"{number}_{title}_original.png"
        source = Path("C:/Users/34gtr/AppData/Local/Temp") / f"codex-clipboard-{identifier}.png"
        if not target.exists():
            shutil.copy2(source, target)
        rgb = read(target)
        quad, registration = fit_grid(rgb, initial)
        red, white, values = core_values(rgb, quad)
        save(corrected(rgb, quad), originals / f"{number}_{title}_corrected_1280x640.png")
        pygame.image.save(sharp(red, white), originals / f"{number}_{title}_observed_cores.png")
        np.savez_compressed(originals / f"{number}_{title}_cores.npz", red=red, white=white,
                            rgb=values, quad=quad)
        items.append({"number": number, "time_label": title, "quad_xy": quad.tolist(),
                      "registration": registration, "red_sites": int(red.sum()),
                      "white_sites": int(white.sum()),
                      "sha256": hashlib.sha256(target.read_bytes()).hexdigest()})
    (OUT / "attachments.json").write_text(json.dumps(items, indent=2) + "\n", encoding="utf-8")
    frames = native_frames()
    tracked = track_motion()
    native_detail(frames, tracked)
    print(json.dumps({"attachments": items, "native_frame_count": len(frames)}))


if __name__ == "__main__":
    main()
