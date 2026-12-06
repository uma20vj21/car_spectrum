"""Inspect the added 1080p movie before approving the combined visual repair.

Fit the periodic optical grid independently from app artwork. Do not write any
runtime assets. Movie audio is analysed in memory, never shipped with the app.
"""

import argparse
import hashlib
import json
import os
import subprocess

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ["SDL_VIDEODRIVER"] = "dummy"
import numpy as np
import pygame
from build_dpx9000_effects import coordinates
from review_dpx9000_effects import rectify, save
from scipy.ndimage import center_of_mass, gaussian_filter, label, map_coordinates, maximum_filter
from scipy.optimize import least_squares
from scipy.spatial import cKDTree

from car_dsp_lab.common.paths import PROJECT_ROOT

OUT = PROJECT_ROOT / "reports/reference_9000/final_batch_research"
VIDEO = OUT / "instagram_new.mp4"
INITIAL = np.array([(819, 520), (1208, 522), (1206, 716), (819, 715)], float)
HEADER = [(716, 446), (1303, 446), (1303, 501), (716, 501)]
YY, XX = np.indices((32, 64))
WHITE = (XX + YY) % 2 == 0


def frame(second):
    """Seek one labelled native RGB frame; retain the original source timing."""
    result = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-ss",
            str(second),
            "-i",
            str(VIDEO),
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
    return np.frombuffer(result.stdout, np.uint8).reshape(1080, 1920, 3)


def calibrate():
    """Register all emitter cores, anchored by the measured 64/32 pitch.

    Fitting only the sparse red bands can slip by a whole row. Use both colours
    geometrically, then inspect colour parity on a fourth, held-out exposure.
    """
    points = []
    for second in (4, 20, 35):
        rgb = frame(second)[518:717, 818:1208]
        smooth = gaussian_filter(rgb.astype(float), (0.4, 0.4, 0))
        response = (smooth * np.array([0.3, 0.5, 0.2])).sum(2)
        peaks = (response == maximum_filter(response, size=5)) & (response > 145)
        regions, count = label(peaks)
        centres = np.asarray(center_of_mass(response, regions, np.arange(1, count + 1)))[:, ::-1]
        points.extend(centres + (818, 518))
    points = np.asarray(points)
    rows, cols = np.indices((32, 64))
    solutions = []
    for dx, dy in ((0, 0), (0.5, 0), (-0.5, 0), (0, 0.5), (0, -0.5)):
        quad = INITIAL + (dx, dy)
        for _ in range(8):
            y, x = coordinates(quad, 64, 32)
            predicted = np.column_stack((x.ravel(), y.ravel()))
            distances, index = cKDTree(predicted).query(points)
            keep = distances < 2.1
            ry, cx = rows.ravel()[index[keep]], cols.ravel()[index[keep]]
            observed = points[keep]

            def residual(v, ry=ry, cx=cx, observed=observed):
                """One common plane for all phosphor sites, never per continent."""
                py, px = coordinates(v.reshape(4, 2), 64, 32)
                return (np.column_stack((px[ry, cx], py[ry, cx])) - observed).ravel()

            fit = least_squares(
                residual,
                quad.ravel(),
                loss="soft_l1",
                f_scale=0.5,
                bounds=(INITIAL.ravel() - 2.5, INITIAL.ravel() + 2.5),
            )
            quad = fit.x.reshape(4, 2)
        y, x = coordinates(quad, 64, 32)
        distances, _ = cKDTree(np.column_stack((x.ravel(), y.ravel()))).query(points)
        solutions.append(
            (int((distances < 1.3).sum()), -float(np.median(distances)), quad, distances)
        )
    _, _, quad, distances = max(solutions, key=lambda v: v[:2])
    y, x = coordinates(quad, 64, 32)
    holdout = frame(8)
    values = np.stack(
        [map_coordinates(holdout[..., c].astype(float), [y, x], order=1) for c in range(3)], -1
    )
    r, g, b = np.moveaxis(values, -1, 0)
    strong_white = (g > 180) & (b > 170)
    strong_red = (r > 210) & (r - b > 90) & (g < 250)
    report = {
        "quad_xy": quad.tolist(),
        "header_quad_xy": HEADER,
        "all_emitter_peaks": len(points),
        "within_1_3_px": int((distances < 1.3).sum()),
        "median_error_px": float(np.median(distances)),
        "p90_error_px": float(np.percentile(distances, 90)),
        "heldout_time_s": 8,
        "heldout_white_even_odd": [
            int((strong_white & WHITE).sum()),
            int((strong_white & ~WHITE).sum()),
        ],
        "heldout_red_even_odd": [int((strong_red & WHITE).sum()), int((strong_red & ~WHITE).sum())],
        "source_sha256": hashlib.sha256(VIDEO.read_bytes()).hexdigest(),
    }
    (OUT / "calibration.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))
    return quad


def cores(rgb, quad):
    """Separate native warm-white and red cores at their physical checker sites."""
    y, x = coordinates(quad, 64, 32)
    sm = gaussian_filter(rgb.astype(float), (0.35, 0.35, 0))
    samples = np.max(
        [
            np.stack([map_coordinates(sm[..., c], [y + dy, x + dx], order=1) for c in range(3)], -1)
            for dy, dx in ((0, 0), (0.55, 0), (-0.55, 0), (0, 0.55), (0, -0.55))
        ],
        0,
    )
    r, g, b = np.moveaxis(samples, -1, 0)
    return (r > 210) & (r - b > 40) & ~WHITE, (g > 180) & (b > 170) & WHITE


def contacts(quad):
    """Export exact time-labelled DSP examples and separate flat dot candidates."""
    cases = (
        ("Stadium", 97.5),
        ("Concert", 101),
        ("Live House", 106.5),
        ("Theater", 110),
        ("Disco", 114.5),
        ("Club Disco", 117.8),
        ("Jazz Club", 122.8),
        ("Studio", 127),
        ("Listening", 131),
        ("Church", 135),
        ("Bypass", 139),
        ("Rock", 149),
        ("Atlas", 168),
    )
    pygame.font.init()
    font = pygame.font.SysFont("arial", 17)
    sheet = pygame.Surface((4 * 640, 4 * 398))
    sheet.fill((0, 0, 0))
    details = []
    for i, (name, second) in enumerate(cases):
        rgb = frame(second)
        x = i % 4 * 640
        y = i // 4 * 398
        sheet.blit(
            font.render(f"{name} candidate / exact {second:g}s", True, (235, 245, 245)), (x + 3, y)
        )
        for top, q, size in ((23, HEADER, (640, 54)), (78, quad, (640, 320))):
            image = rectify(rgb, q, size)
            sheet.blit(pygame.surfarray.make_surface(image.transpose(1, 0, 2)), (x, y + top))
        details.append({"candidate_name": name, "time_s": second})
        save(
            rectify(rgb, quad, (1280, 640)),
            OUT / f"{name.lower().replace(' ', '_')}_reference_aid.png",
        )
    pygame.image.save(sheet, str(OUT / "dsp_exact_contact.png"))
    (OUT / "dsp_exact_times.json").write_text(json.dumps(details, indent=2), encoding="utf-8")
    # Enough temporal samples to inspect which landmasses move independently.
    times = (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11)
    sheet = pygame.Surface((4 * 640, 3 * 346))
    sheet.fill((0, 0, 0))
    for i, second in enumerate(times):
        red, white = cores(frame(second), quad)
        rgb = np.zeros((32, 64, 3), np.uint8)
        rgb[red] = (255, 38, 25)
        rgb[white] = (220, 255, 255)
        panel = pygame.transform.scale(
            pygame.surfarray.make_surface(rgb.transpose(1, 0, 2)), (640, 320)
        )
        x = i % 4 * 640
        y = i // 4 * 346
        sheet.blit(
            font.render(f"Atlas exact {second:g}s, core candidate", True, (235, 245, 245)),
            (x + 3, y),
        )
        sheet.blit(panel, (x, y + 25))
    pygame.image.save(sheet, str(OUT / "atlas_exact_contact.png"))


def atlas_audio_study():
    """Measure broad-band audio and photographic motion, without claiming ROM rules.

    Use native optical white pixels, not a guessed checker origin, for these
    region-level diagnostics. Captured music and the microphone response make
    correlations observational, not a unique frequency-to-continent solution.
    """
    regions = {
        "Eurasia": (0, 0, 41, 19),
        "Africa": (0, 16, 18, 32),
        "Oceania": (22, 23, 41, 32),
        "North America": (42, 0, 64, 21),
        "South America": (44, 21, 64, 32),
    }
    bands = ((40, 180), (180, 600), (600, 2500), (2500, 12000))
    duration, rate = 46, 48000
    raw = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-i",
            str(VIDEO),
            "-t",
            str(duration),
            "-vn",
            "-ac",
            "2",
            "-ar",
            str(rate),
            "-f",
            "f32le",
            "-",
        ],
        capture_output=True,
        check=True,
    ).stdout
    pcm = np.frombuffer(raw, np.float32).reshape(-1, 2)
    nfft = 4096
    window = np.hanning(nfft)
    hz = np.fft.rfftfreq(nfft, 1 / rate)
    bins = [(hz >= lo) & (hz < hi) for lo, hi in bands]
    crop = (810, 516, 406, 208)
    proc = subprocess.Popen(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-i",
            str(VIDEO),
            "-t",
            str(duration),
            "-vf",
            f"fps=30,format=rgb24,crop={crop[2]}:{crop[3]}:{crop[0]}:{crop[1]}:exact=1",
            "-an",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    y, x = np.indices((crop[3], crop[2]))
    gx = (x + crop[0] - 815) / 393 * 64
    gy = (y + crop[1] - 519) / 200 * 32
    masks = {
        name: (gx >= a) & (gx < b) & (gy >= c) & (gy < d) for name, (a, c, b, d) in regions.items()
    }
    features = []
    envelopes = []
    previous = None
    i = 0
    while raw := proc.stdout.read(crop[2] * crop[3] * 3):
        if len(raw) != crop[2] * crop[3] * 3:
            raise RuntimeError("Incomplete Atlas analysis frame")
        rgb = np.frombuffer(raw, np.uint8).reshape(crop[3], crop[2], 3).astype(float)
        r, g, b = np.moveaxis(rgb, -1, 0)
        white = (g > 180) & (b > 170) & (g >= r * 0.85) & (b >= r * 0.72)
        weights = np.minimum(g, b) * white
        metrics = []
        for name, mask in masks.items():
            w = weights * mask
            total = w.sum()
            cx = float((w * gx).sum() / max(1, total))
            cy = float((w * gy).sum() / max(1, total))
            flux = (
                0
                if previous is None
                else float((np.abs(weights - previous) * mask).sum() / max(1, mask.sum()))
            )
            metrics.append([cx, cy, float(white[mask].mean()), flux])
        previous = weights
        end = min(len(pcm), round((i / 30) * rate))
        start = max(0, end - nfft)
        block = np.zeros((nfft, 2))
        block[-(end - start) :] = pcm[start:end] if end > start else 0
        spectrum = np.abs(np.fft.rfft(block * window[:, None], axis=0)) ** 2
        envelopes.append([float(np.sqrt(spectrum[indices].sum())) for indices in bins])
        features.append(metrics)
        i += 1
    error = proc.stderr.read().decode("utf-8", errors="replace")
    if proc.wait():
        raise RuntimeError(error)
    env = np.asarray(envelopes)
    f = np.asarray(features)
    onset = np.maximum(0, np.diff(np.log1p(env), axis=0, prepend=np.log1p(env[:1])))
    valid = np.arange(len(env)) / 30 > 1
    scores = []
    for region, name in enumerate(regions):
        flux = f[:, region, 3]
        correlation = []
        for band in range(4):
            a, b = flux[valid], onset[valid, band]
            correlation.append(float(np.corrcoef(a, b)[0, 1]) if a.std() > 0 and b.std() > 0 else 0)
        scores.append(
            {
                "region": name,
                "same_time_onset_flux_correlations": correlation,
                "largest_correlation_band": list(bands[int(np.argmax(correlation))]),
            }
        )
    report = {
        "scope": "Exploratory proxy only; neither true PCM nor head-unit frequency rules recovered",
        "source_s": [0, duration],
        "fps": 30,
        "audio_rate": rate,
        "frames": i,
        "regions_in_display_coordinates": regions,
        "bands_hz": bands,
        "metrics": [
            "optical centroid x",
            "optical centroid y",
            "bright-white area fraction",
            "frame optical flux",
        ],
        "correlations": scores,
        "limitations": [
            "Microphone capture and mutually correlated musical bands",
            "Region windows are approximate and continents may cross their edges",
            "Optical brightness and exposure can alter flux",
            "No causal or unique frequency-to-region claim",
        ],
    }
    (OUT / "atlas_band_hypothesis.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    np.savez_compressed(OUT / "atlas_observations.npz", features=f, envelopes=env)
    # Labels on the corrected photo allow the proposed geographic interpretation to be reviewed.
    canvas = pygame.surfarray.make_surface(
        rectify(frame(20), INITIAL, (1280, 640)).transpose(1, 0, 2)
    )
    pygame.font.init()
    font = pygame.font.SysFont("arial", 21)
    colours = ((80, 255, 150), (255, 210, 50), (120, 200, 255), (255, 100, 200), (255, 170, 90))
    for (name, (a, c, b, d)), colour in zip(regions.items(), colours):
        pygame.draw.rect(canvas, colour, (a * 20, c * 20, (b - a) * 20, (d - c) * 20), 2)
        canvas.blit(font.render(name, True, colour), (a * 20 + 4, c * 20 + 4))
    pygame.image.save(canvas, str(OUT / "atlas_regions.png"))
    print(json.dumps({"frames": i, "bands_hz": bands, "correlations": scores}))


def main():
    """Prepare reviewable source evidence only, preserving installed app code."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--part", choices=("calibrate", "contacts", "atlas"), default="calibrate")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.part == "atlas":
        atlas_audio_study()
        pygame.quit()
        return
    if args.part == "calibrate":
        quad = calibrate()
    else:
        quad = np.asarray(json.loads((OUT / "calibration.json").read_text())["quad_xy"])
    contacts(quad)
    pygame.quit()


if __name__ == "__main__":
    main()
