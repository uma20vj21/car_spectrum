"""Build the approved provisional Japanese bank without altering other artwork."""

import argparse
import hashlib
import json

import pygame
from study_dpx9000_japanese_font import FONTS, OUT, TEXT, bounds, rows, ttf

from car_dsp_lab.common.paths import PROJECT_ROOT

ASSETS = PROJECT_ROOT / "src/car_dsp_lab/assets/dpx9000"


def build():
    """Keep the original native 16-cell bits; only pad the shared 21-row band."""
    pygame.font.init()
    filename = "KH-Dot-Akihabara-16.ttf"
    font_hash = hashlib.sha256((FONTS / filename).read_bytes()).hexdigest()
    study = json.loads((OUT / "comparison.json").read_text(encoding="utf-8"))
    if font_hash != study["font_data_sha256"][filename]:
        raise ValueError("合意した候補と異なる元フォントです。比較からやり直してください。")
    bank = ttf(filename, 16)
    measured = next(item for item in study["candidates"] if item["font"] == filename[:-4])
    result = {}
    for char in TEXT:
        if rows(bank[char]) != measured["glyphs"][char]:
            raise ValueError("比較時と候補フォントの点灯表が異なります。")
        result[char] = ["0" * 16] * 2 + rows(bank[char]) + ["0" * 16] * 3
    metadata = json.loads((OUT / "font_name_metadata.json").read_text(encoding="utf-8"))
    return {
        "version": 1,
        "asset_name": "DPX9000 Japanese Prototype",
        "provisional": True,
        "source_family": metadata["1"],
        "source_file": filename,
        "source_sha256": font_hash,
        "copyright": metadata["0"],
        "license": "OFL-1.1",
        "license_file": "licenses/KH_DOT_OFL.txt",
        "original_readme": "licenses/KH_DOT_README.txt",
        "cell_grid": [16, 16],
        "text_rows": 21,
        "cell_top_row": 2,
        "ink_bounds_xywh_in_cell": {char: bounds(bank[char]) for char in TEXT},
        "glyphs": result,
        "scope": "User-approved provisional substitute, 2026-11-15. Factory dot count and 99% glyph identity remain unverified. No thinning, scaling or bloom is added to these bits.",
    }


def main():
    """Preview by default; install only the new Japanese bank with --apply."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    arguments = parser.parse_args()
    data = build()
    target = ASSETS if arguments.apply else OUT
    (target / "japanese.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if arguments.apply:
        licenses = ASSETS / "licenses"
        licenses.mkdir(exist_ok=True)
        (licenses / "KH_DOT_OFL.txt").write_text(
            data["copyright"]
            + "\n\n"
            + (FONTS / "SIL_Open_Font_License_1.1.txt.utf8").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        (licenses / "KH_DOT_README.txt").write_text(
            (FONTS / "README_KHDotFont.txt.utf8").read_text(encoding="utf-8"), encoding="utf-8"
        )
    print(
        json.dumps(
            {
                "installed": arguments.apply,
                "glyphs": len(data["glyphs"]),
                "source_sha256": data["source_sha256"],
            }
        )
    )


if __name__ == "__main__":
    main()
