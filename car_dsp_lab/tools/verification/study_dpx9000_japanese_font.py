"""Compare Japanese font candidates without changing the running application.

Photographs cannot prove the factory's dot count where exposure joins cells.
Scores are fixed-threshold photographic silhouette diagnostics, not ROM identity.
Every fit uses one transform for the complete phrase, never per-letter warping.
"""

import hashlib
import json
import os
import re
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from rebuild_dpx9000_art import HEADER
from review_dpx9000_effects import rectify, source_frame
from scipy.ndimage import gaussian_filter, map_coordinates
from scipy.optimize import differential_evolution

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.dpx9000 import Info9000
from car_dsp_lab.views.dpx9000_text import Text9000

OUT = PROJECT_ROOT / "reports/reference_9000/japanese_font_20261115"
FONTS = OUT / "fonts"
TEXT = "調整モード"
TIMES = (151.6, 151.7, 151.8)
# Bounds are fixed from the full HD header, including the entire five letters.
ROI = (208, 20, 522, 122)
ATTACHMENTS = {
    "app": Path(
        "C:/Users/34gtr/AppData/Local/Temp/codex-clipboard-516069bc-8053-4d4f-b8cb-24cc77f6d71e.png"
    ),
    "reference": Path(
        "C:/Users/34gtr/AppData/Local/Temp/codex-clipboard-1cd27e75-1bf3-48ec-96a0-bb6e4eaafb42.png"
    ),
}


def surface(rgb):
    """Turn measured row-major pixels into a report surface."""
    return pygame.surfarray.make_surface(np.asarray(rgb, np.uint8).transpose(1, 0, 2))


def rows(mask):
    """Keep exact candidate bits for reproducibility, including blank bearings."""
    return ["".join("1" if value else "0" for value in row) for row in mask]


def bounds(mask):
    """Measure ink width and height separately from the nominal character cell."""
    yy, xx = np.nonzero(mask)
    return [int(xx.min()), int(yy.min()), int(np.ptp(xx) + 1), int(np.ptp(yy) + 1)]


def bdf(filename):
    """Read the author's original JIS bitmap, without thinning or resizing it."""
    result = {}
    for block in (
        (FONTS / filename).read_text(encoding="ascii", errors="replace").split("STARTCHAR ")[1:]
    ):
        code = int(re.search(r"ENCODING (\d+)", block)[1])
        high, low = divmod(code, 256)
        try:
            char = bytes([27, 36, 66, high, low, 27, 40, 66]).decode("iso2022_jp")
        except (ValueError, UnicodeError):
            continue
        if char not in TEXT:
            continue
        width, height, _, _ = map(int, re.search(r"BBX ([\d -]+)", block)[1].split())
        lines = block.split("BITMAP\n")[1].split("ENDCHAR")[0].strip().splitlines()
        mask = np.array(
            [
                [
                    value == "1"
                    for value in bin(int(line, 16))[2:].zfill(((width + 7) // 8) * 8)[:width]
                ]
                for line in lines
            ]
        )
        assert mask.shape == (height, width)
        result[char] = mask
    assert set(result) == set(TEXT)
    return result


def ttf(filename, size):
    """Sample the font at its native dot size; use one baseline for all letters."""
    font = pygame.font.Font(str(FONTS / filename), size)
    raw = {
        char: pygame.surfarray.array_alpha(font.render(char, True, (255, 255, 255))).T > 127
        for char in TEXT
    }
    top = min(np.nonzero(mask)[0].min() for mask in raw.values())
    bottom = max(np.nonzero(mask)[0].max() for mask in raw.values()) + 1
    assert bottom - top <= size
    result = {}
    for char, mask in raw.items():
        target = np.zeros((size, size), bool)
        target[: bottom - top, : mask.shape[1]] = mask[top:bottom]
        result[char] = target
    return result


def phrase(bank):
    """Keep native full-width cells; do not stretch each kana to its ink bounds."""
    height = max(mask.shape[0] for mask in bank.values())
    result = np.zeros((height, sum(bank[char].shape[1] for char in TEXT)), bool)
    left = 0
    for char in TEXT:
        mask = bank[char]
        result[: mask.shape[0], left : left + mask.shape[1]] = mask
        left += mask.shape[1]
    return result


def score(actual, expected):
    """Use foreground F1 so black margins cannot inflate the result."""
    tp = int((actual & expected).sum())
    fp = int((actual & ~expected).sum())
    fn = int((~actual & expected).sum())
    return {"f1": 2 * tp / max(1, 2 * tp + fp + fn), "tp": tp, "fp": fp, "fn": fn}


def project(mask, transform, *, step=1):
    """Project all cells using one fixed horizontal and vertical pitch."""
    x0, y0, px, py = transform
    x, y, width, height = ROI
    yy, xx = np.mgrid[y : y + height : step, x : x + width : step]
    return (
        map_coordinates(
            mask.astype(float), [(yy - y0) / py, (xx - x0) / px], order=0, mode="constant", cval=0
        )
        > 0.5
    )


def fit(mask, reference):
    """Align the whole phrase; optical reconstruction remains an uncertain aid."""
    expected = (reference[..., 1] > 235) & (reference[..., 2] > 235)
    result = differential_evolution(
        lambda values: 1 - score(project(mask, values, step=2), expected[::2, ::2])["f1"],
        ((198, 230), (18, 42), (5.0, 7.4), (5.0, 8.0)),
        seed=9000,
        maxiter=55,
        popsize=8,
        polish=False,
        tol=0.0001,
    )
    return result.x


def attachment_reference(hd):
    """Register the supplied photograph to the HD phrase before comparing fonts.

    The affine fit is between photographs and is independent of every candidate.
    It corrects scale and slight tilt, without fitting individual glyphs.
    """
    inputs = OUT / "inputs"
    inputs.mkdir(exist_ok=True)
    hashes = {}
    for name, source in ATTACHMENTS.items():
        target = inputs / f"{name}.png"
        if not target.exists():
            target.write_bytes(source.read_bytes())
        hashes[name] = hashlib.sha256(target.read_bytes()).hexdigest()
    raw = pygame.surfarray.array3d(pygame.image.load(str(inputs / "reference.png"))).transpose(
        1, 0, 2
    )
    yy, xx = np.indices(raw.shape[:2])
    gray = hd[..., 1:3].mean(axis=2)
    expected = raw[..., 1:3].mean(axis=2)
    expected -= gaussian_filter(expected, 4)
    expected -= expected.mean()
    norm = np.linalg.norm(expected)

    def loss(values):
        tx, ty, sx, sy, shx, shy = values
        model = map_coordinates(gray, [ty + sy * yy + shy * xx, tx + sx * xx + shx * yy], order=1)
        model -= gaussian_filter(model, 4)
        model -= model.mean()
        return 1 - np.sum(model * expected) / max(1, norm * np.linalg.norm(model))

    result = differential_evolution(
        loss,
        ((195, 230), (10, 38), (2.6, 3.2), (2.4, 3.2), (-0.15, 0.15), (-0.10, 0.10)),
        seed=9016,
        popsize=8,
        maxiter=50,
        tol=1e-5,
    )
    tx, ty, sx, sy, shx, shy = result.x
    x, y, width, height = ROI
    dy, dx = np.mgrid[y : y + height, x : x + width]
    matrix = np.array([[sx, shx], [shy, sy]])
    coordinates = np.linalg.solve(matrix, np.stack([dx.ravel() - tx, dy.ravel() - ty])).reshape(
        2, height, width
    )
    ux, uy = coordinates
    valid = (ux >= 0) & (ux < raw.shape[1] - 1) & (uy >= 0) & (uy < raw.shape[0] - 1)
    smooth = gaussian_filter(raw.astype(float), (0.35, 0.35, 0))
    corrected = np.stack(
        [
            map_coordinates(smooth[..., channel], [uy, ux], order=1, mode="constant")
            for channel in range(3)
        ],
        -1,
    )
    pygame.image.save(
        pygame.transform.smoothscale(surface(corrected), (1044, 244)),
        str(OUT / "reference_attachment_corrected_aid.png"),
    )
    return (
        corrected,
        valid,
        {
            "input_sha256": hashes,
            "photo_to_HD_affine_tx_ty_sx_sy_shx_shy": result.x.tolist(),
            "high_pass_photo_correlation": 1 - result.fun,
            "valid_fraction_of_fixed_ROI": float(valid.mean()),
            "scope": "One affine registration between photographs, not a candidate font fit or proof of physical emitter count.",
        },
    )


def preview(bank, reference):
    """Render a memory-only proposal with the actual app's phosphor renderer."""
    font = Text9000()
    # Load the historical substitute explicitly: runtime now uses japanese.json.
    legacy = json.loads(
        (PROJECT_ROOT / "src/car_dsp_lab/assets/dpx9000/effects.json").read_text(encoding="utf-8")
    )["japanese"]["glyphs"]
    for char in TEXT:
        font.bank[char] = legacy[char]
    font.glyphs.clear()
    font.frames.clear()
    preserved_pages = (
        Info9000("tuner"),
        Info9000("clock", source="TUNER", period="AM", value="11:43"),
        Info9000("eq", "Pops"),
        Info9000("dsp", "Hall"),
        Info9000("text", "Club Disco"),
    )
    original = [
        hashlib.sha256(pygame.image.tobytes(font.render(info), "RGB")).hexdigest()
        for info in preserved_pages
    ]
    before = font.render(Info9000("eq_entry", "EQ調整モード")).copy()
    for char, mask in bank.items():
        cell = np.zeros((21, 16), bool)
        cell[2:18] = mask
        font.bank[char] = rows(cell)
    font.glyphs.clear()
    font.frames.clear()
    after = font.render(Info9000("eq_entry", "EQ調整モード"))
    unchanged = [
        hashlib.sha256(pygame.image.tobytes(font.render(info), "RGB")).hexdigest() == digest
        for info, digest in zip(preserved_pages, original)
    ]
    assert all(unchanged), "The Japanese-only proposal must preserve ordinary letters and numbers"
    sheet = pygame.Surface((1560, 510))
    label = pygame.font.SysFont("arial", 22)
    for index, (name, image) in enumerate(
        (
            (
                "HD reference / corrected (not a ROM reconstruction)",
                pygame.transform.smoothscale(surface(reference), (1560, 131)),
            ),
            ("Previous application / Meiryo reduced + thinned", before),
            ("Memory-only proposal / KH Dot Akihabara 16 / no thinning", after),
        )
    ):
        sheet.blit(label.render(name, True, (220, 245, 240)), (8, index * 170 + 4))
        sheet.blit(image, (0, index * 170 + 32))
    pygame.image.save(sheet, str(OUT / "proposal_app_header.png"))
    return {
        "unchanged_non_japanese_page_checks": unchanged,
        "application_asset_files_written": False,
    }


def main():
    """Export original data, equal-cell candidates, overlays and honest limits."""
    OUT.mkdir(parents=True, exist_ok=True)
    pygame.display.init()
    pygame.font.init()
    x, y, width, height = ROI
    corrected = [rectify(source_frame("youtube", second), HEADER, (1640, 174)) for second in TIMES]
    # Temporal median removes transient camera noise while the phrase is held.
    median = gaussian_filter(np.median(corrected, axis=0), (0.35, 0.35, 0))
    reference = median[y : y + height, x : x + width]
    attachment, attachment_valid, registration = attachment_reference(median)
    pygame.image.save(surface(median), str(OUT / "reference_HD_corrected_aid.png"))
    core = (reference[..., 1] > 235) & (reference[..., 2] > 235)
    pygame.image.save(
        surface(core[..., None] * np.array((160, 255, 240))),
        str(OUT / "reference_core_diagnostic.png"),
    )
    old = json.loads(
        (PROJECT_ROOT / "src/car_dsp_lab/assets/dpx9000/effects.json").read_text(encoding="utf-8")
    )["japanese"]
    candidates = {
        "Current_Meiryo_thinned": (
            {
                char: np.array([[v == "1" for v in row] for row in old["glyphs"][char]])[2:18]
                for char in TEXT
            },
            "Existing substitute, not a redistribution candidate",
            False,
        ),
        "Shinonome_Gothic16": (bdf("shnmk16.bdf"), "Public domain / original efont license", True),
        "Shinonome_Gothic16_Bold": (
            bdf("shnmk16b.bdf"),
            "Public domain / original efont license",
            True,
        ),
        "Shinonome_Mincho16": (
            bdf("shnmk16min.bdf"),
            "Public domain / original efont license",
            True,
        ),
        "Shinonome_Mincho16_Bold": (
            bdf("shnmk16minb.bdf"),
            "Public domain / original efont license",
            True,
        ),
        "DotGothic16": (ttf("DotGothic16-Regular.ttf", 16), "SIL OFL 1.1", True),
        "Shinonome_Gothic14": (bdf("shnmk14.bdf"), "Public domain; 14-cell control only", False),
        "Shinonome_Gothic14_Bold": (
            bdf("shnmk14b.bdf"),
            "Public domain; 14-cell control only",
            False,
        ),
        "PixelMplus12": (
            ttf("PixelMplus12-Regular.ttf", 12),
            "M+ FONT LICENSE; 12-cell control only",
            False,
        ),
        "PixelMplus12_Bold": (
            ttf("PixelMplus12-Bold.ttf", 12),
            "M+ FONT LICENSE; 12-cell control only",
            False,
        ),
        "Xorg_JIS16_diagnostic": (
            bdf("jiskan16.bdf"),
            "Distribution notice only; commercial embedding terms not independently established, excluded",
            False,
        ),
        "Xorg_JIS24_diagnostic": (
            bdf("jiskan24.bdf"),
            "Different cell size and unresolved permission; excluded",
            False,
        ),
    }
    for path in sorted(FONTS.glob("KH-Dot-*-16*.ttf")):
        candidates[path.stem] = (
            ttf(path.name, 16),
            "SIL OFL 1.1 / original archive README and license",
            True,
        )
    records, fitted = [], {}
    for name, (bank, license_name, eligible) in candidates.items():
        mask = phrase(bank)
        transform = fit(mask, reference)
        projected = project(mask, transform)
        diagnostics = {}
        for threshold in (225, 235, 245):
            diagnostics[str(threshold)] = [
                score(
                    projected,
                    (frame[y : y + height, x : x + width, 1] > threshold)
                    & (frame[y : y + height, x : x + width, 2] > threshold),
                )["f1"]
                for frame in corrected
            ]
        record = {
            "font": name,
            "license": license_name,
            "eligible_16_cell_commercial_candidate": eligible,
            "one_dot_dash_ink_height": bounds(bank["ー"])[3],
            "preserves_16_cell_and_one_dot_dash": eligible and bounds(bank["ー"])[3] == 1,
            "native_cell_or_current_bank_wh": [list(bank[char].shape[::-1]) for char in TEXT],
            "glyph_ink_bounds_xywh": {char: bounds(bank[char]) for char in TEXT},
            "whole_phrase_transform_xy_pitch": transform.tolist(),
            "median_core_silhouette": score(projected, core),
            "source_exposure_threshold_sensitivity": diagnostics,
            "supplied_photo_threshold_silhouette": {
                str(threshold): score(
                    projected[attachment_valid],
                    ((attachment[..., 1] > threshold) & (attachment[..., 2] > threshold))[
                        attachment_valid
                    ],
                )
                for threshold in (225, 235, 245)
            },
            "glyphs": {char: rows(bank[char]) for char in TEXT},
        }
        records.append(record)
        fitted[name] = projected
        print(
            json.dumps(
                {"font": name, "f1": record["median_core_silhouette"]["f1"], "eligible": eligible}
            ),
            flush=True,
        )
    records.sort(key=lambda record: record["median_core_silhouette"]["f1"], reverse=True)
    # One physical dot has one display size across all candidate rows.
    display_font = pygame.font.SysFont("arial", 20)
    sheet = pygame.Surface((1320, len(records) * 180 + 170))
    sheet.fill((5, 7, 9))
    sheet.blit(
        display_font.render(
            "HD reference / denoised + rectified / counts not ROM-confirmed", True, (230, 240, 245)
        ),
        (12, 6),
    )
    sheet.blit(surface(reference), (350, 35))
    for i, record in enumerate(records):
        name = record["font"]
        bank = candidates[name][0]
        mask = phrase(bank)
        label = f"{name} | F1={record['median_core_silhouette']['f1']:.3f}"
        sheet.blit(display_font.render(label, True, (220, 245, 240)), (12, 175 + i * 180))
        rgb = mask[..., None] * np.array((160, 255, 240))
        image = surface(rgb)
        sheet.blit(
            pygame.transform.scale(image, (mask.shape[1] * 6, mask.shape[0] * 6)),
            (350, 205 + i * 180),
        )
        overlap = np.zeros((*core.shape, 3), np.uint8)
        overlap[core] += np.array((170, 60, 0), np.uint8)
        overlap[fitted[name]] += np.array((0, 150, 220), np.uint8)
        sheet.blit(pygame.transform.smoothscale(surface(overlap), (348, 81)), (960, 205 + i * 180))
    pygame.image.save(sheet, str(OUT / "font_candidates_equal_dot_pitch.png"))
    compatible = [record for record in records if record["preserves_16_cell_and_one_dot_dash"]]
    recommended = compatible[0]
    assert recommended["font"] == "KH-Dot-Akihabara-16"
    preview_checks = preview(candidates[recommended["font"]][0], median)
    report = {
        "text": TEXT,
        "source": "Existing HD Youtube iz669ZA5A7g, EQ entry",
        "source_times_s": TIMES,
        "header_quad": HEADER,
        "analysis_size": [1640, 174],
        "fixed_roi_xywh": ROI,
        "preprocessing": "Projective rectification, original-resolution mild Gaussian then enlargement, temporal median of three held exposures, Gaussian sigma .35 in enlarged space. No AI-invented dot reconstruction.",
        "dot_count_status": "16x16 is a comparison hypothesis, not a factory measurement. Individual emitters remain unresolved in clipped/blurred strokes. Native 12, 14 and 24-cell controls are retained; counts are not confirmed.",
        "score_scope": "Foreground photographic silhouette F1, one global transform per phrase. Exposure/threshold sensitivity retained. This is not 99% per-glyph dot identity.",
        "runtime_changed": False,
        "preview_checks": preview_checks,
        "font_data_sha256": {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for pattern in ("*.ttf", "*.bdf")
            for path in sorted(FONTS.glob(pattern))
        },
        "recommended_provisional_candidate": recommended["font"],
        "recommendation_constraint": "Maintain the current 16-cell cap and the user's upper-display one-dot stroke rule. Higher raw silhouette scores with 2/3-dot dash strokes must not turn optical bloom into thickened font data. The factory cell count is still unresolved.",
        "supplied_photograph_registration": registration,
        "candidates": records,
        "runtime_japanese_asset_sha256": hashlib.sha256(
            (PROJECT_ROOT / "src/car_dsp_lab/assets/dpx9000/effects.json").read_bytes()
        ).hexdigest(),
    }
    (OUT / "comparison.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
