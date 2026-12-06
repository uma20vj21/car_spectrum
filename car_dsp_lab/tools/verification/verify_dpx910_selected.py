"""Compare the live selected-skin renderer with the user's retained source image."""

import hashlib
import json
import os
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.dpx910_controller import Controller910
from car_dsp_lab.models.dpx910 import Profile910
from car_dsp_lab.views.dpx910_skin import Skin910

REPORT = PROJECT_ROOT / "reports/reference_910/selected_skin"


def rgb(surface):
    """Use row-major arrays when comparing independent image files."""
    return pygame.surfarray.array3d(surface).transpose(1, 0, 2)


def save(name, surface):
    """Retain review evidence beside the measured results."""
    pygame.image.save(surface, str(REPORT / name))


def main():
    """Review fixed pixels, overlays, all modes and actual changing PCM frames."""
    REPORT.mkdir(parents=True, exist_ok=True)
    pygame.display.init()
    pygame.display.set_mode((1, 1))
    profile = Profile910()
    now = [0.0]
    output = Mock()
    c = Controller910(
        profile,
        no_audio=True,
        clock=lambda: now[0],
        output=output,
        wall_clock=lambda: datetime(2026, 11, 7, 11, 43, tzinfo=timezone(timedelta(hours=9))),
    )
    try:
        skin = Skin910(profile)
        data = skin.selected.data
        size = skin.selected.size
        source_path = PROJECT_ROOT / data["source"]
        source = pygame.image.load(str(source_path)).convert(32)
        expected = rgb(source)
        c.set_dsp_enabled(True)
        current = skin.fitted(c.tick(), size)
        actual = rgb(current)
        save("current_dsp_on.png", current)
        overlay = source.copy()
        half = current.copy()
        half.set_alpha(128)
        overlay.blit(half, (0, 0))
        save("overlay.png", overlay)
        difference = np.abs(actual.astype(int) - expected.astype(int))
        save(
            "difference.png",
            pygame.surfarray.make_surface(
                np.clip(difference * 3, 0, 255).astype(np.uint8).transpose(1, 0, 2)
            ),
        )
        regions = {}
        for name, (x, y, w, h) in data["review_regions"].items():
            a, b = actual[y : y + h, x : x + w], expected[y : y + h, x : x + w]
            ma, mb = a.max(2) > 30, b.max(2) > 30
            union = ma | mb
            equal = np.all(a == b, axis=2)
            regions[name] = {
                "rect": [x, y, w, h],
                "foreground_iou": float((ma & mb).sum() / union.sum()),
                "foreground_rgb_equal": float(equal[union].mean()),
                "all_pixels_equal": bool(equal.all()),
                "bounds_equal": bool(
                    np.array_equal(np.argwhere(ma).min(0), np.argwhere(mb).min(0))
                    and np.array_equal(np.argwhere(ma).max(0), np.argwhere(mb).max(0))
                ),
            }
        c.set_dsp_enabled(False)
        save("current_dsp_off.png", skin.fitted(c.tick(), size))
        modes = {}
        c.handle("provider_manual")
        contact = pygame.Surface((1280, 5 * 298))
        for i in range(10):
            c.state.analyzer_mode = i
            frame = c.tick()
            view = skin.fitted(frame, (640, 298))
            contact.blit(view, ((i % 2) * 640, (i // 2) * 298))
            modes[str(i)] = int(frame.main_cells.sum())
        save("modes.png", contact)
        c.handle("provider_procedural")
        c.state.analyzer_mode = 0
        tones = {}
        tone_contact = pygame.Surface((1280, 595 * 3))
        for i, name in enumerate(("tone_100", "tone_1000", "tone_8000")):
            c.select_input(name)
            now[0] += 0.2
            frame = c.tick()
            tones[name] = {
                "cells": int(frame.main_cells.sum()),
                "peak_band": int(c.spectrum.values.argmax()),
            }
            tone_contact.blit(skin.fitted(frame, (1280, 595)), (0, i * 595))
        save("tones.png", tone_contact)
        c.select_input("silence")
        for _ in range(100):
            now[0] += 0.1
            c.tick()
        silence_clear = not c.frame.main_cells.any()
        c.handle("source_CD")
        c.state.source_info_page = 5
        save("clock.png", skin.fitted(c.tick(), size))
        c.handle("volume_more")
        save("volume.png", skin.fitted(c.tick(), size))
        c.select_input("tone_1000")
        durations = []
        for i in range(80):
            now[0] += 1 / 60
            started = time.perf_counter()
            skin.fitted(c.tick(), (1280, 595))
            if i > 9:
                durations.append((time.perf_counter() - started) * 1000)
        result = {
            "source": data["source"],
            "source_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
            "basis": "Selected enhanced image; not an original-hardware fidelity claim",
            "comparison": "Same source coordinates; no per-region alignment, dilation or tolerance",
            "upper_info": "Approved Chaparral + restored-aid digits; intentionally different from sample",
            "regions": regions,
            "fixed_body_rgb_equal": bool(np.array_equal(actual[160:], expected[160:])),
            "cells": len(data["cells"]),
            "sides": {k: len(v) for k, v in data["sides"].items()},
            "official_modes": modes,
            "tones": tones,
            "silence_clears": silence_clear,
            "render_1280_ms": {
                "median": float(np.median(durations)),
                "p95": float(np.percentile(durations, 95)),
            },
        }
        result["pass"] = (
            result["fixed_body_rgb_equal"]
            and all(r["foreground_iou"] >= 0.99 and r["bounds_equal"] for r in regions.values())
            and silence_clear
            and len({r["peak_band"] for r in tones.values()}) == 3
        )
        (REPORT / "verification.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(
            json.dumps(
                {
                    k: result[k]
                    for k in (
                        "pass",
                        "fixed_body_rgb_equal",
                        "cells",
                        "sides",
                        "tones",
                        "render_1280_ms",
                    )
                }
            )
        )
        if not result["pass"]:
            raise SystemExit(1)
    finally:
        c.close()
        pygame.quit()


if __name__ == "__main__":
    main()
