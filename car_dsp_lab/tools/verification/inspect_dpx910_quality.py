"""Read-only font and photographic-skin diagnostics; never overwrite app assets."""

import argparse
import hashlib
import json
import os
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame
from scipy.ndimage import label

from car_dsp_lab.common.paths import PROJECT_ROOT

REPORT = PROJECT_ROOT / "reports/reference_910/skin_quality"
REFERENCES = PROJECT_ROOT / "docs/reference/dpx910"


def decode(rows):
    """Read a stored dot pattern without depending on the runtime text composer."""
    return np.array([[v == "1" for v in row] for row in rows], bool)


def draw_mask(canvas, mask, position, color):
    """Magnify individual display dots for a readable source comparison."""
    left, top = position
    for y, x in np.ndindex(mask.shape):
        pygame.draw.circle(
            canvas, color if mask[y, x] else (12, 22, 24), (left + x * 6, top + y * 6), 2
        )


def font_review():
    """Compare the supplied OTF, pre-fix dots, corrected dots, and their overlay."""
    identity = json.loads((REFERENCES / "chaparral_source.json").read_text(encoding="utf-8"))
    source = Path(identity["path"])
    font = pygame.font.Font(str(source), 128)
    asset = Path("src/car_dsp_lab/assets/dpx910/glyphs.json")
    current = json.loads((PROJECT_ROOT / asset).read_text(encoding="utf-8"))
    old = json.loads(
        (PROJECT_ROOT / "backups/dpx910_font_quality_20261107" / asset).read_text(encoding="utf-8")
    )
    chars = "FMHzCDVolume"
    image = pygame.Surface((1080, 80 + len(chars) * 142))
    image.fill((0, 0, 0))
    caption = pygame.font.SysFont("meiryo", 19)
    for title, x in (
        ("OTF (provided)", 5),
        ("Before fix v7", 265),
        ("Corrected v8", 525),
        ("Overlay v7 / v8", 785),
    ):
        image.blit(caption.render(title, True, (195, 220, 220)), (x, 5))
    details = []
    for i, char in enumerate(chars):
        bank = "photo_glyphs" if i < 4 else "main_glyphs" if i < 6 else "volume_glyphs"
        y = 70 + i * 142
        rendered = font.render(char, True, (126, 239, 210))
        rect = rendered.get_bounding_rect()
        image.blit(rendered, (20 - rect.x, y - rect.y))
        a, b = decode(old[bank][char]), decode(current[bank][char])
        draw_mask(image, a, (275, y), (235, 190, 105))
        draw_mask(image, b, (535, y), (126, 239, 210))
        for py, px in np.ndindex(b.shape):
            color = (
                (245, 222, 170)
                if a[py, px] and b[py, px]
                else (235, 100, 175)
                if a[py, px]
                else (130, 235, 200)
                if b[py, px]
                else (12, 22, 24)
            )
            pygame.draw.circle(image, color, (795 + px * 6, y + py * 6), 2)
        image.blit(caption.render(char + " / " + bank, True, (185, 205, 210)), (10, y + 103))
        details.append(
            {
                "bank": bank,
                "char": char,
                "changed_from_v7": not np.array_equal(a, b),
                "current_dimensions": current["glyph_dimensions"][bank][char],
                "components": label(b, np.ones((3, 3), bool))[1],
            }
        )
    pygame.image.save(image, str(REPORT / "letters_comparison.png"))
    pygame.image.save(image.subsurface((0, 0, 1080, 638)), str(REPORT / "letters_summary.png"))
    return {
        "version": current["version"],
        "otf_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "entries": details,
        "note": "Font fix implements the previously agreed Chaparral dot conversion. Photographic replacements are not adopted.",
    }


def lit_shape(image, *, negative=False):
    """Read the chromatic silhouette for comparison, without editing a source photo."""
    rgb = pygame.surfarray.array3d(image).transpose(1, 0, 2).astype(float)
    chroma = np.maximum(
        rgb[..., 1] - rgb[..., 0], np.minimum(rgb[..., 0], rgb[..., 1]) - rgb[..., 2]
    )
    # Photo reflections are broad and brown; reference light is saturated cyan/yellow.
    threshold = max(45, float(np.percentile(chroma, 97)) * 0.45)
    green = rgb[..., 1]
    low, high = np.percentile(green, (5, 95))
    bright = (chroma > threshold) & (green > low + 0.48 * (high - low))
    # Filled badges are judged by their dark letter cutouts, never their large
    # flat cyan area. Otherwise a changed font could falsely score over 99%.
    return ~bright if negative else bright


def skin_review():
    """Overlay candidates at the frozen photo scale; never warp individual letters to fit."""
    reference_path = (
        PROJECT_ROOT / "reports/reference_910/research/rectified/ameba_close_display_front.png"
    )
    original = pygame.transform.smoothscale(pygame.image.load(str(reference_path)), (1600, 744))
    regions = json.loads((REFERENCES / "fixed_regions.json").read_text(encoding="utf-8"))["regions"]
    caption = pygame.font.SysFont("meiryo", 17)
    results = {}
    for name in ("candidate_01", "candidate_02"):
        candidate_path = REPORT / (name + ".png")
        if not candidate_path.is_file():
            record = REPORT / ("imagegen_" + name[-2:] + ".json")
            candidate_path = Path(json.loads(record.read_text(encoding="utf-8"))["generated"])
        candidate = pygame.transform.smoothscale(
            pygame.image.load(str(candidate_path)), (1600, 744)
        )
        over = original.copy()
        translucent = candidate.copy()
        translucent.set_alpha(128)
        over.blit(translucent, (0, 0))
        pygame.image.save(over, str(REPORT / (name + "_overlay.png")))
        catalog = pygame.Surface((1300, 35 + len(regions) * 102))
        catalog.fill((0, 0, 0))
        catalog.blit(
            caption.render(
                "Original / enhanced candidate / overlay (fixed photo coordinates, 3x detail)",
                True,
                (210, 225, 225),
            ),
            (5, 5),
        )
        measured = []
        for i, region in enumerate(regions):
            rect = pygame.Rect(region["rect"])
            a, b = original.subsurface(rect).copy(), candidate.subsurface(rect).copy()
            ma, mb = (lit_shape(patch, negative=region.get("negative", False)) for patch in (a, b))
            union = int((ma | mb).sum())
            iou = (
                float((ma & mb).sum() / union)
                if union and not region.get("always_dim", False)
                else None
            )
            measured.append(
                {
                    "name": region["name"],
                    "text": region["text"],
                    "rect": region["rect"],
                    "lit_silhouette_iou": iou,
                    "always_dim": region.get("always_dim", False),
                }
            )
            top = 30 + i * 102
            catalog.blit(
                caption.render(
                    region["name"] + (f"  IoU {iou:.1%}" if iou is not None else "  unmeasurable"),
                    True,
                    (210, 225, 225),
                ),
                (5, top),
            )
            for x, patch in ((320, a), (640, b), (960, over.subsurface(rect))):
                scaled = pygame.transform.scale(patch, (rect.w * 3, rect.h * 3))
                catalog.blit(scaled, (x, top))
        pygame.image.save(catalog, str(REPORT / (name + "_regions.png")))
        results[name] = {
            "source_sha256": hashlib.sha256(reference_path.read_bytes()).hexdigest(),
            "candidate_sha256": hashlib.sha256(candidate_path.read_bytes()).hexdigest(),
            "regions": measured,
            "criteria": "Fixed original photo coordinates; chromatic lit silhouette IoU. Dim text cannot be certified by this measure. No per-glyph registration or background-padding score.",
        }
    return results


def main():
    """Create review artifacts only; app and audio state remain untouched."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--trials", action="store_true", help="Also regenerate the rejected AI-photo comparison"
    )
    args = parser.parse_args()
    REPORT.mkdir(parents=True, exist_ok=True)
    pygame.display.init()
    pygame.display.set_mode((1, 1))
    pygame.font.init()
    result = font_review()
    (REPORT / "font_diagnosis.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if args.trials:
        skin = skin_review()
        (REPORT / "skin_diagnosis.json").write_text(
            json.dumps(skin, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    print(
        json.dumps(
            {
                "version": result["version"],
                "compared": len(result["entries"]),
                "changed": sum(e["changed_from_v7"] for e in result["entries"]),
            }
        )
    )
    pygame.quit()


if __name__ == "__main__":
    main()
