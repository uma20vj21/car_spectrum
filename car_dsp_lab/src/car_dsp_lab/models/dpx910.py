"""910MD display-only state and validated, photo-calibrated assets."""

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

ASSETS = Path(__file__).resolve().parents[1] / "assets/dpx910"
INFO_ROWS = 21
INFO_COLUMNS = 256
MODES = (
    "peak_hold",
    "jump_up",
    "block_falls",
    "rocket",
    "blizzard",
    "half_reverse",
    "kiss",
    "rain_drop",
    "dancing",
    "eq_curve",
)
MODE_NAMES = (
    "Peak Hold",
    "Jump Up",
    "Block Falls",
    "Rocket",
    "Blizzard",
    "Half Reverse",
    "Kiss",
    "Rain Drop",
    "Dancing",
    "EQ Curve",
)
PAGES = {
    "AUX": ("Track Title", "Clock"),
    "CD": ("P-TIME", "A-TIME", "DNPS", "Disc Title", "Track Title", "Clock"),
    "MD": ("P-TIME", "Disc Title", "Track Title", "Clock"),
    "TUNER": ("Frequency", "SNPS", "Clock"),
    "ALL_OFF": ("Clock",),
}


class Profile910:
    sample_rate, fft_size, hop, band_count = 48000, 4096, 480, 9
    freq_min, freq_max, steps = 60, 16000, 26

    def __init__(self, path=ASSETS / "profile.json"):
        path = Path(path)
        self.folder = path.parent
        self.data = json.loads(path.read_text(encoding="utf-8"))
        d = self.data
        if d["version"] != 1 or d["canvas"] != [1600, 744] or (d["rows"], d["columns"]) != (26, 18):
            raise ValueError("DPX-910MDの表示寸法が不正です。")
        self.cells = tuple(tuple(c) for c in d["cells"])
        if len(self.cells) != 468 or len({c[:2] for c in self.cells}) != 468:
            raise ValueError("中央セルは18列×26段です。")
        for row, col, x, y, w, h in self.cells:
            if (
                any(type(v) is not int for v in (row, col, x, y, w, h))
                or not 0 <= row < 26
                or not 0 <= col < 18
                or not (0 <= x < x + w <= 1600 and 0 <= y < y + h <= 744)
            ):
                raise ValueError("中央セルの座標が不正です。")
        if d["info_grid"] != [INFO_COLUMNS, INFO_ROWS] or len(d["frequencies"]) != 9:
            raise ValueError("情報格子または周波数群が不正です。")
        self.approx = d["approximation"]
        for key in (
            "attack_s",
            "release_s",
            "peak_hold_s",
            "peak_fall_rows_per_s",
            "scroll_dots_per_s",
            "pause_blink_period_s",
            "demo_dwell_s",
            "scroll_start_delay_s",
            "volume_display_s",
        ):
            value = self.approx[key]
            if type(value) not in (int, float) or not np.isfinite(value) or value <= 0:
                raise ValueError(f"近似値が不正です: {key}")
        self.attack_s, self.release_s = self.approx["attack_s"], self.approx["release_s"]
        if any(
            d[k] is not None
            for k in ("opening_sequence", "opening_duration_s", "opening_trigger_conditions")
        ):
            raise ValueError("未確認の起動演出は使用しません。")
        source = self.folder / "reference.png"
        if hashlib.sha256(source.read_bytes()).hexdigest() != d["provenance"]["reference_sha256"]:
            raise ValueError("DPX-910MDの参照画像が一致しません。")
        examples = json.loads((self.folder / "mode_examples.json").read_text(encoding="utf-8"))
        self.examples = {}
        for mode in MODES:
            rows = examples["modes"][mode]["rows_top_to_bottom"]
            if len(rows) != 26 or any(len(row) != 18 or set(row) - {"0", "1"} for row in rows):
                raise ValueError("公式静止例の点灯表が不正です。")
            mask = np.array([[v == "1" for v in row] for row in rows], dtype=float)
            if int(mask.sum()) != examples["modes"][mode]["on_cells"]:
                raise ValueError("公式静止例のセル数が一致しません。")
            self.examples[mode] = mask


@dataclass
class State910:
    source: str = "TUNER"
    last_source: str = "TUNER"
    source_info_page: int = 0
    analyzer_mode: int = 0
    eq_adjust_active: bool = False
    last_eq_action: float = 0.0
    traffic_info: bool = False
    fm_multi: bool = False
    demo_started: float | None = None
    analyzer_before_demo: int = 0
    panel_position: float = 0.0
    side_left_override: tuple | None = None
    side_right_override: tuple | None = None
    elapsed_s: float = 55.0
    disc_elapsed_s: float = 1320.0
    total_s: float = 3600.0
    paused: bool = False
    track: int = 7
    disc_title: str | None = None
    track_title: str | None = None
    dnps: str | None = None
    snps: str | None = None
    tuner_band: int = 2
    frequency_mhz: float = 78.0
    volume_db: int = -56
    volume_until: float = 0.0
    loading: bool = False
    brand: bool = False
    auto_scroll: bool = True
    scroll_started: float = 0.0
    scroll_once: bool = False
    eq_band: int = 4
    eq_levels: list = field(default_factory=lambda: [0] * 9)
    dsp_enabled: bool = False
    attenuated: bool = False

    @property
    def page(self):
        return PAGES[self.source][self.source_info_page % len(PAGES[self.source])]

    def source_to(self, source, now):
        if source not in PAGES:
            raise ValueError("不明な表示ソースです。")
        if source == "ALL_OFF" and self.source != "ALL_OFF":
            self.last_source = self.source
        self.source = source
        self.source_info_page = 0
        self.eq_adjust_active = False
        self.scroll_started = now
        self.loading = self.brand = False

    def stop_demo(self):
        if self.demo_started is not None:
            self.analyzer_mode = self.analyzer_before_demo
            self.demo_started = None

    def interaction(self, action, now, hold_s=0, volume_display_s=1.5):
        """Returns a notice; any hardware-style button first exits an active demo."""
        if self.demo_started is not None:
            self.stop_demo()
            return "デモを終了しました。"
        self.last_eq_action = now
        if action == "eq":
            if self.traffic_info:
                return "交通情報中はEQ操作できません。"
            self.eq_adjust_active = not self.eq_adjust_active
        elif action == "disp":
            if self.eq_adjust_active:
                self.analyzer_mode = (self.analyzer_mode + 1) % 10
            else:
                self.source_info_page = (self.source_info_page + 1) % len(PAGES[self.source])
                self.scroll_started = now
                self.scroll_once = self.source == "MD" and self.page in (
                    "Disc Title",
                    "Track Title",
                )
        elif action in ("mode_next", "mode_prev"):
            self.analyzer_mode = (self.analyzer_mode + (1 if action == "mode_next" else -1)) % 10
        elif action == "demo":
            if hold_s < 1:
                return "DEMOは1秒以上長押ししてください。"
            if self.source == "ALL_OFF" or self.traffic_info or self.fm_multi:
                return "現在の状態ではデモを開始できません。"
            self.analyzer_before_demo = self.analyzer_mode
            self.demo_started = now
        elif action.startswith("source_"):
            self.source_to(action[7:], now)
        elif action == "power":
            self.source_to(self.last_source if self.source == "ALL_OFF" else "ALL_OFF", now)
        elif action == "info_pause":
            self.paused = not self.paused
        elif action == "scroll":
            self.scroll_once = True
            self.scroll_started = now
        elif action == "auto_scroll":
            self.auto_scroll = not self.auto_scroll
        elif action in ("panel_less", "panel_more"):
            self.panel_position = float(
                np.clip(self.panel_position + (-0.1 if action == "panel_less" else 0.1), 0, 1)
            )
        elif action in ("volume_less", "volume_more"):
            self.volume_db = int(
                np.clip(self.volume_db + (-8 if action == "volume_less" else 8), -80, 0)
            )
            self.volume_until = now + volume_display_s
        elif action == "traffic":
            self.traffic_info = not self.traffic_info
            self.eq_adjust_active = False
        elif action == "fm_multi":
            self.fm_multi = not self.fm_multi
        elif action == "eq_band":
            self.eq_band = (self.eq_band + 1) % 9
        elif action in ("eq_less", "eq_more"):
            if self.traffic_info:
                return "交通情報中はEQ操作できません。"
            self.eq_levels[self.eq_band] = int(
                np.clip(self.eq_levels[self.eq_band] + (-1 if action == "eq_less" else 1), -6, 6)
            )
            self.eq_adjust_active = True
        elif action == "loading":
            loading = not self.loading
            self.source_to("MD", now)
            self.loading = loading
        elif action == "brand":
            self.brand = not self.brand
        elif action == "info_sample":
            if self.track_title is None:
                self.track_title = "夜のドライブ / MIDNIGHT DRIVE 1998 KENWOOD"
                self.disc_title = "RETRO STEREO"
                self.dnps = "DRIVE MIX"
                self.snps = "FM STATION"
            else:
                self.track_title = self.disc_title = self.dnps = self.snps = None
            self.scroll_started = now
        return ""

    def advance(self, dt, now, dwell):
        if self.source in ("CD", "MD") and not self.paused and not self.loading:
            self.elapsed_s += dt
            self.disc_elapsed_s += dt
        if self.eq_adjust_active and now - self.last_eq_action >= 10:
            self.eq_adjust_active = False
        if self.demo_started is not None:
            if self.source == "ALL_OFF" or self.traffic_info or self.fm_multi:
                self.stop_demo()
            else:
                self.analyzer_mode = (
                    self.analyzer_before_demo + int((now - self.demo_started) / dwell)
                ) % 10


@dataclass(frozen=True)
class Numeric910:
    """Place a canonical numeral sprite in an upper-field logical column."""

    bank: str
    digit: str
    column: int
    clip_columns: tuple | None = None


@dataclass
class Frame910:
    main_cells: np.ndarray
    info_pixels: np.ndarray
    side_left: np.ndarray
    side_right: np.ndarray
    indicators: dict
    info_text: str
    observed_index: int | None = None
    numbers: tuple = ()

    def validate(self):
        for number in self.numbers:
            if (
                not isinstance(number, Numeric910)
                or number.bank
                not in ("glyphs", "main_glyphs", "clock_glyphs", "volume_glyphs", "photo_glyphs")
                or not isinstance(number.digit, str)
                or number.digit not in "0123456789"
                or len(number.digit) != 1
                or type(number.column) is not int
                or not -256 <= number.column <= 256
                or (
                    number.clip_columns is not None
                    and (
                        len(number.clip_columns) != 2
                        or not 0 <= number.clip_columns[0] < number.clip_columns[1] <= 256
                    )
                )
            ):
                raise ValueError("910MD数値の描画位置が不正です。")
        if self.observed_index is not None and not 0 <= self.observed_index < 60:
            raise ValueError("資料映像のフレーム番号が不正です。")
        for value, shape in (
            (self.main_cells, (26, 18)),
            (self.info_pixels, (INFO_ROWS, INFO_COLUMNS)),
            (self.side_left, (17,)),
            (self.side_right, (17,)),
        ):
            a = np.asarray(value)
            if a.shape != shape or not np.isfinite(a).all() or np.any(a < 0) or np.any(a > 1):
                raise ValueError("910MD表示フレームの寸法・明るさが不正です。")
