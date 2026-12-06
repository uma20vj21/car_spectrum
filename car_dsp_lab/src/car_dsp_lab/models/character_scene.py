"""Validated photo-space dot artwork and independent, deterministic animation tracks."""

import json
import logging
import math
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from types import MappingProxyType

LOGGER = logging.getLogger(__name__)


def number(value, low, high):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError("上部表示の数値が範囲外です。")
    return value


def local_file(folder, name):
    if (
        not isinstance(name, str)
        or not name
        or Path(name).name != name
        or name in (".", "..")
        or ":" in name
        or "\\" in name
    ):
        raise ValueError("上部表示の素材名が不正です。")
    return folder / name


@dataclass(frozen=True)
class CharacterShape:
    rows: tuple
    confidence: tuple
    points: tuple
    anchor: tuple
    source: dict


@dataclass(frozen=True)
class CharacterItem:
    shape: str
    x: float
    y: float
    level: float = 1.0


@dataclass(frozen=True)
class CharacterState:
    actors: tuple
    scenery: tuple


class CharacterScene:
    def __init__(self, path):
        path = Path(path)
        grid = json.loads(path.read_text(encoding="utf-8"))
        if grid["version"] != 1 or not grid.get("provenance"):
            raise ValueError("上部表示の版・根拠が不足しています。")
        self.roi = tuple(grid["roi"])
        if len(self.roi) != 4 or any(type(v) is not int for v in self.roi):
            raise ValueError("上部表示の範囲が不正です。")
        x, y, w, h = self.roi
        if x < 0 or y < 0 or w < 1 or h < 1 or x + w > 1774 or y + h > 200:
            raise ValueError("上部表示が描画範囲を超えています。")
        self.pitch = tuple(number(v, 3, 16) for v in grid["pitch"])
        if len(self.pitch) != 2:
            raise ValueError("上部表示の点間隔が不正です。")
        self.columns, self.rows = grid["columns"], grid["rows"]
        if (
            type(self.columns) is not int
            or type(self.rows) is not int
            or not 1 <= self.columns <= 512
            or not 1 <= self.rows <= 64
        ):
            raise ValueError("上部表示の格子数が不正です。")
        self.render_scale = number(grid["render_scale"], 0.5, 1)
        self.texture_path = local_file(path.parent, grid["texture"])
        self.texture_sha256 = grid["texture_sha256"]
        if (
            not isinstance(self.texture_sha256, str)
            or len(self.texture_sha256) != 64
            or set(self.texture_sha256) - set("0123456789abcdef")
        ):
            raise ValueError("上部の発光素材の照合値が不正です。")
        self.x_centers = tuple(number(v, 0, w - 1) for v in grid["x_centers"])
        self.y_centers = tuple(number(v, 0, h - 1) for v in grid["y_centers"])
        if (
            len(self.x_centers) != self.columns
            or len(self.y_centers) != self.rows
            or any(a >= b for a, b in pairwise(self.x_centers))
            or any(a >= b for a, b in pairwise(self.y_centers))
        ):
            raise ValueError("上部の格子座標が不正です。")
        self.ground = tuple(tuple(p) for p in grid["ground_steps"])
        if not 2 <= len(self.ground) <= 512:
            raise ValueError("地面の座標が不正です。")
        for p in self.ground:
            if len(p) != 2:
                raise ValueError("地面の座標が不正です。")
            number(p[0], x, x + w)
            number(p[1], y, y + h)
        if any(a[0] >= b[0] for a, b in pairwise(self.ground)):
            raise ValueError("地面の座標順が不正です。")
        art = json.loads(local_file(path.parent, grid["shapes"]).read_text(encoding="utf-8"))
        if art["version"] != 1 or not 1 <= len(art["shapes"]) <= 128:
            raise ValueError("上部の点灯表が不正です。")
        shapes = {}
        for name, values in art["shapes"].items():
            rows, confidence = tuple(values["rows"]), tuple(values["confidence"])
            if not rows or not 1 <= len(rows) <= 64 or not 1 <= len(rows[0]) <= 512:
                raise ValueError("点灯表の寸法が不正です。")
            width = len(rows[0])
            if any(len(row) != width or set(row) - {"0", "1"} for row in rows):
                raise ValueError("点灯表の行が不正です。")
            if len(confidence) != len(rows) or any(
                len(row) != width or set(row) - {"0", "1", "2"} for row in confidence
            ):
                raise ValueError("点灯表の確度が不正です。")
            points, occupied = [], set()
            for col, row, px, py in values["points"]:
                if (
                    type(col) is not int
                    or type(row) is not int
                    or not 0 <= col < width
                    or not 0 <= row < len(rows)
                    or rows[row][col] != "1"
                    or (col, row) in occupied
                ):
                    raise ValueError("点灯座標と点灯表が一致しません。")
                number(px, -3, width * self.pitch[0] + 3)
                number(py, -3, len(rows) * self.pitch[1] + 3)
                occupied.add((col, row))
                points.append((px, py))
            if len(points) != sum(row.count("1") for row in rows):
                raise ValueError("点灯座標が不足しています。")
            anchor = tuple(values["anchor"])
            if len(anchor) != 2 or not values["source"].get("type"):
                raise ValueError("姿勢の基準点・根拠が不足しています。")
            for v in anchor:
                number(v, 0, 4096)
            shapes[name] = CharacterShape(rows, confidence, tuple(points), anchor, values["source"])
        self.shapes = MappingProxyType(shapes)
        motion = json.loads(local_file(path.parent, grid["motion"]).read_text(encoding="utf-8"))
        if motion["version"] != 1 or not motion.get("provenance"):
            raise ValueError("上部の動作設定が不正です。")
        self.speed = number(motion["speed_width_per_s"], 0.001, 0.25) * w
        # Video shows a held pose and a multi-dot position change together.
        self.hold_s = number(motion.get("hold_s", 0.495), 0.1, 2)
        self.step_dots = number(motion.get("step_dots", 8), 1, 32)
        # Eight dots on every update accumulates a visible 2.7% lead in a
        # long clip. Round cumulative travel on each held tick instead: the
        # observed mean speed gives mostly eight-dot, occasional seven-dot
        # jumps, while positions always remain on whole dots.
        self.mean_step_dots = min(self.step_dots, self.speed * self.hold_s / self.pitch[0])
        self.spacing = number(motion["spacing_px"], 200, 2000)
        self.origin = tuple(motion["origin_anchor"])
        if len(self.origin) != 2:
            raise ValueError("ラクダの初期位置が不正です。")
        number(self.origin[0], x, x + w)
        number(self.origin[1], y, y + h)
        self.alternate_y = number(motion["alternate_y"], -30, 30)
        self.gait = tuple((number(d, 0.05, 10), self.check_shape(s)) for d, s in motion["gait"])
        if not 1 <= len(self.gait) <= 16:
            raise ValueError("歩行の姿勢数が不正です。")
        self.gait_period = sum(d for d, _ in self.gait)
        self.period = number(motion["background_period_s"], 0.5, 120)
        self.background_offset = number(motion["background_offset_s"], 0, self.period)
        self.tracks = {}
        for name in ("moon", "pyramid"):
            frames = tuple((number(t, 0, 0.999999), self.check_shape(s)) for t, s in motion[name])
            if not frames or frames[0][0] != 0 or any(a[0] >= b[0] for a, b in pairwise(frames)):
                raise ValueError("背景の時間列が不正です。")
            self.tracks[name] = frames
            position = tuple(motion[name + "_position"])
            if len(position) != 2:
                raise ValueError("背景の位置が不正です。")
            number(position[0], x, x + w)
            number(position[1], y, y + h)
            setattr(self, name + "_position", position)
        self.stars = tuple(tuple(s) for s in motion["stars"])
        if not 1 <= len(self.stars) <= 64:
            raise ValueError("星の数が不正です。")
        for sx, sy, name in self.stars:
            number(sx, x, x + w)
            number(sy, y, y + h)
            self.check_shape("star_" + name)

    def check_shape(self, name):
        if name not in self.shapes:
            raise ValueError(f"上部の姿勢が見つかりません: {name}")
        return name

    def sample(self, elapsed):
        elapsed = number(elapsed, 0, 1e12)
        tick = math.floor(elapsed / self.hold_s + 1e-9)
        elapsed = tick * self.hold_s
        x, _y, w, _h = self.roi
        displacement = round(tick * self.mean_step_dots) * self.pitch[0]
        left = math.ceil((x - 220 - self.origin[0] + displacement) / self.spacing)
        right = math.floor((x + w + 220 - self.origin[0] + displacement) / self.spacing)
        actors = []
        for index in range(left, right + 1):
            phase = (elapsed + (index % 2) * self.gait_period / 2) % self.gait_period
            shape = self.gait[-1][1]
            for duration, candidate in self.gait:
                if phase < duration - 1e-9:
                    shape = candidate
                    break
                phase -= duration
            px = round(self.origin[0] + index * self.spacing - displacement, 3)
            art = self.shapes[shape]
            if art.points:
                minimum = px - art.anchor[0] + min(p[0] for p in art.points) - 8
                maximum = px - art.anchor[0] + max(p[0] for p in art.points) + 8
                if maximum >= x and minimum < x + w:
                    actors.append(
                        CharacterItem(shape, px, self.origin[1] + (index % 2) * self.alternate_y)
                    )
        phase = ((elapsed + self.background_offset) % self.period) / self.period
        scenery = []
        for name in ("moon", "pyramid"):
            shape = self.tracks[name][0][1]
            for start, candidate in self.tracks[name]:
                if start > phase:
                    break
                shape = candidate
            scenery.append(CharacterItem(shape, *getattr(self, name + "_position")))
        for index, (sx, sy, kind) in enumerate(self.stars):
            step = (tick + index) % 6 if tick else 0
            if step == 3 and kind != "dot":
                kind = "diamond" if kind == "cross" else "cross"
            scenery.append(CharacterItem("star_" + kind, sx, sy, 0.6 if step in (2, 4) else 1.0))
        return CharacterState(tuple(actors), tuple(scenery))


def load_character_scene(path, *, strict=False):
    try:
        return CharacterScene(path)
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as error:
        if strict:
            raise ValueError(f"上部表示の素材を読み込めません: {error}") from error
        LOGGER.warning("Upper display unavailable; using static photo: %s", error)
        return None
