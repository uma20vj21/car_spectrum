"""Validated, provisional display calibration for one supplied DPX-9000MJ frame."""

import hashlib
import json
import math
import struct
from dataclasses import MISSING, dataclass, fields
from pathlib import Path

DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "assets/dpx9000/reference_9000_01.json"
FRAME_HASH = "88196dd4d48148eaac3b27397e15f8881184911a61889204545fa73d3e75ab0d"
FRAME_SIZE = (1774, 887)


@dataclass(frozen=True)
class ReferenceAppearance:
    """Photo-calibrated drawing choices, not manufacturer display specifications."""

    unlit_color: tuple
    floor_markers: bool
    staggered_lights: bool
    render_scale: float
    softness_px: float
    glow_strength: float
    grain_strength: float
    edge_fade_px: int
    seam_feather_px: int
    bar_width_cols: int
    lit_radius_gain: float

    def validate(self):
        if len(self.unlit_color) != 3 or any(
            type(c) is not int or not 0 <= c <= 255 for c in self.unlit_color
        ):
            raise ValueError("unlit_color: RGBの整数0〜255が必要です。")
        for key in (
            "edge_fade_px",
            "seam_feather_px",
            "bar_width_cols",
        ):
            if type(getattr(self, key)) is not int or not 0 <= getattr(self, key) <= 128:
                raise ValueError(f"{key}: 0〜128の整数が必要です。")
        for key in ("floor_markers", "staggered_lights"):
            if type(getattr(self, key)) is not bool:
                raise ValueError(f"{key}: 真偽値が必要です。")
        for key, low, high in (
            ("render_scale", 0.25, 1),
            ("softness_px", 0, 4),
            ("glow_strength", 0, 1),
            ("grain_strength", 0, 8),
            ("lit_radius_gain", 1, 1.8),
        ):
            value = getattr(self, key)
            if (
                type(value) not in (int, float)
                or not math.isfinite(value)
                or not low <= value <= high
            ):
                raise ValueError(f"{key}: {low}〜{high}の有限数が必要です。")


@dataclass(frozen=True)
class ReferenceConfig:
    reference_id: str
    source_image: str
    source_sha256: str
    source_width: int
    source_height: int
    center_roi: tuple
    grid_cols: int
    grid_rows: int
    band_count: int
    bar_grid_x0: int
    bar_grid_x1: int
    bar_grid_y0: int
    bar_grid_y1: int
    dots_per_band: int
    color_off: tuple
    color_red: tuple
    color_white: tuple
    dot_radius_ratio: float
    draw_peak_marker: bool
    sample_rate: int
    freq_min: float
    freq_max: float
    fft_size: int
    hop: int
    attack_s: float
    release_s: float
    sync_offset_ms: float
    red_mask: tuple | None
    appearance: ReferenceAppearance
    provenance: dict
    character_grid: str = "character_grid.json"

    @property
    def steps(self):
        return self.bar_grid_y1 - self.bar_grid_y0

    def validate(self):
        if (
            not isinstance(self.character_grid, str)
            or not self.character_grid
            or Path(self.character_grid).name != self.character_grid
            or "\\" in self.character_grid
            or ":" in self.character_grid
        ):
            raise ValueError("character_grid: 同じ素材フォルダー内のファイル名が必要です。")
        integer_names = [
            "source_width",
            "source_height",
            "grid_cols",
            "grid_rows",
            "band_count",
            "bar_grid_x0",
            "bar_grid_x1",
            "bar_grid_y0",
            "bar_grid_y1",
            "dots_per_band",
            "sample_rate",
            "fft_size",
            "hop",
        ]
        for key in integer_names:
            if type(getattr(self, key)) is not int:
                raise ValueError(f"{key}: 整数が必要です。")
        for key in (
            "dot_radius_ratio",
            "freq_min",
            "freq_max",
            "attack_s",
            "release_s",
            "sync_offset_ms",
        ):
            value = getattr(self, key)
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError(f"{key}: 有限の数値が必要です。")
        if self.reference_id != "reference_9000_01" or self.source_sha256 != FRAME_HASH:
            raise ValueError("指定の実写フレーム reference_9000_01 を使用してください。")
        if (self.source_width, self.source_height) != FRAME_SIZE:
            raise ValueError("基準画像は1774×887の提供写真です。")
        if len(self.center_roi) != 4 or any(type(v) is not int for v in self.center_roi):
            raise ValueError("center_roi: x, y, w, h の整数4個が必要です。")
        x, y, w, h = self.center_roi
        if (
            x < 0
            or y < 0
            or w <= 0
            or h <= 0
            or x + w > self.source_width
            or y + h > self.source_height
        ):
            raise ValueError("center_roiが画像の範囲外です。")
        if not (1 <= self.grid_cols <= 256 and 1 <= self.grid_rows <= 128):
            raise ValueError("試作グリッドの範囲が不正です。")
        if not (
            0 <= self.bar_grid_x0 < self.bar_grid_x1 <= self.grid_cols
            and 0 <= self.bar_grid_y0 < self.bar_grid_y1 <= self.grid_rows
        ):
            raise ValueError("バー領域がグリッドの範囲外です。")
        if not (1 <= self.band_count <= 128 and 1 <= self.dots_per_band <= self.grid_cols):
            raise ValueError("帯域数またはドット数が不正です。")
        starts = [self.band_column(i) for i in range(self.band_count)]
        if any(a + self.dots_per_band > b for a, b in zip(starts, starts[1:] + [self.bar_grid_x1])):
            raise ValueError("帯域のドットが重なるか描画域からはみ出します。")
        for key in ("color_off", "color_red", "color_white"):
            value = getattr(self, key)
            if len(value) != 3 or any(type(c) is not int or not 0 <= c <= 255 for c in value):
                raise ValueError(f"{key}: RGBの整数0〜255が必要です。")
        if not 0 < self.dot_radius_ratio < 0.5 or self.draw_peak_marker is not False:
            raise ValueError("点半径は0〜0.5未満、未検証のピーク表示はfalseにしてください。")
        if (
            self.sample_rate != 48000
            or not 0 < self.freq_min < self.freq_max <= self.sample_rate / 2
        ):
            raise ValueError("解析は48 kHz、周波数は0 Hz超〜ナイキスト周波数の範囲内です。")
        if not 128 <= self.fft_size <= 32768 or not 1 <= self.hop <= self.fft_size:
            raise ValueError("FFTサイズまたはホップが不正です。")
        if not (
            0 < self.attack_s <= 10
            and 0 < self.release_s <= 10
            and abs(self.sync_offset_ms) <= 5000
        ):
            raise ValueError("時定数または同期補正（±5000 ms）が不正です。")
        if self.red_mask is not None:
            for point in self.red_mask:
                if (
                    len(point) != 2
                    or any(type(v) is not int for v in point)
                    or not 0 <= point[0] < self.grid_cols
                    or not 0 <= point[1] < self.grid_rows
                ):
                    raise ValueError("red_maskの点がグリッド範囲外です。")
        if not isinstance(self.provenance, dict) or not self.provenance.get(
            "prototype_assumptions"
        ):
            raise ValueError("実機の確定値と仮値の区別をprovenanceへ記録してください。")
        if not isinstance(self.appearance, ReferenceAppearance):
            raise TypeError("appearanceの表示設定が不正です。")
        self.appearance.validate()
        a = self.appearance
        if not 1 <= a.bar_width_cols <= self.grid_cols:
            raise ValueError("バーの表示幅が格子の範囲外です。")

    def band_column(self, i):
        return math.floor(
            self.bar_grid_x0 + i * (self.bar_grid_x1 - self.bar_grid_x0) / self.band_count
        )


def load_reference(path=DEFAULT_CONFIG):
    path = Path(path)
    try:
        values = json.loads(path.read_text(encoding="utf-8"))
        known = {f.name for f in fields(ReferenceConfig)}
        required = {f.name for f in fields(ReferenceConfig) if f.default is MISSING}
        if not isinstance(values, dict) or set(values) - known or required - set(values):
            raise ValueError("設定項目の不足、または未知の項目があります。")
        for key in ("center_roi", "color_off", "color_red", "color_white"):
            values[key] = tuple(values[key])
        if values["red_mask"] is not None:
            values["red_mask"] = tuple(tuple(point) for point in values["red_mask"])
        appearance = dict(values["appearance"])
        appearance["unlit_color"] = tuple(appearance["unlit_color"])
        values["appearance"] = ReferenceAppearance(**appearance)
        config = ReferenceConfig(**values)
        config.validate()
        if not isinstance(config.source_image, str) or not config.source_image:
            raise ValueError("source_imageが不正です。")
        image = path.parent / config.source_image
        data = image.read_bytes()
        if hashlib.sha256(data).hexdigest() != config.source_sha256:
            raise ValueError("提供写真のSHA-256が設定と一致しません。")
        if data[:8] != b"\x89PNG\r\n\x1a\n" or struct.unpack(">II", data[16:24]) != FRAME_SIZE:
            raise ValueError("基準PNGのサイズが不正です。")
        return config, image
    except (OSError, TypeError, KeyError, struct.error) as error:
        raise ValueError(f"DPX-9000MJの素材・設定を読み込めません: {error}") from error
