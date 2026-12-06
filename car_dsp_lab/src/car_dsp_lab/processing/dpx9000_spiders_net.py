"""The Spider's Net entrance, sound-driven frame and moving white strokes."""

import math
from functools import cache
from typing import NamedTuple

import numpy as np

from car_dsp_lab.processing.dpx9000_beat import BeatClock
from car_dsp_lab.processing.dpx9000_geometry import WHITE

_FPS = 30
_Y, _X = np.indices(WHITE.shape)
_NORMAL_START = 34  # White timing is measured in 30 Hz ticks from the wipe.
_LEFT_PERIOD = 235
_RIGHT_PERIOD = 248
_REFERENCE_BEAT = 0.49
_TEMPO_TOLERANCE = 0.065
_RED_BODY_LIMIT = 4.9  # The widest steps are available for short accents.


class _SweepTiming(NamedTuple):
    """Time and brief pairs of neighboring positions for a single sweep."""

    start: int
    length: int
    overlap: tuple[tuple[int, int], ...]
    delays: tuple[tuple[int, int, int], ...] = ()
    initial_step: int = 0
    repeat_thirds_until: int = 0


# Ranges are relative to each sweep and end before the last index. Positive
# delays hold the outline back. The outline itself comes from _white_pass.
_LEFT_SWEEPS = (
    _SweepTiming(34, 30, ((1, 3), (19, 21), (22, 25)),
                 ((0, 1, 1), (20, 22, 1), (23, 24, 1), (25, 30, 1),
                  (26, 27, 1), (29, 30, 1)), repeat_thirds_until=18),
    _SweepTiming(64, 29, ((0, 1), (12, 13), (18, 19), (21, 23)),
                 ((19, 21, 1), (20, 21, 1), (22, 29, 1), (23, 29, 1)),
                 initial_step=1, repeat_thirds_until=18),
    _SweepTiming(94, 28, ((0, 1), (9, 10), (12, 13), (15, 16)),
                 ((14, 15, 1), (16, 28, 1)), initial_step=1),
    _SweepTiming(123, 28, ((0, 1), (21, 27)), ((26, 28, 1),), initial_step=1),
    _SweepTiming(152, 28, ((0, 1), (13, 14), (18, 23), (25, 26)),
                 ((23, 25, 1), (26, 28, 1)), initial_step=1),
    _SweepTiming(181, 28, ((0, 1),), ((3, 4, 1), (5, 28, 1)), initial_step=1),
    _SweepTiming(211, 28, ((0, 2), (9, 11), (12, 16)),
                 ((1, 2, 1), (11, 12, 1), (16, 28, 1)), initial_step=1),
    _SweepTiming(240, 28, ((0, 1), (3, 4), (8, 13), (14, 15)),
                 ((13, 14, 1), (15, 28, 1)), initial_step=1),
)
_RIGHT_SWEEPS = (
    _SweepTiming(82, 31, ((0, 3), (21, 22), (23, 24), (25, 26)),
                 ((0, 1, -1), (2, 3, 1), (4, 31, 1), (24, 25, 1), (26, 31, 1))),
    _SweepTiming(124, 29, ((17, 18), (20, 22)), ((18, 19, 1), (22, 29, 1), (25, 26, 1))),
    _SweepTiming(182, 28, ((0, 1), (24, 25)), ((0, 2, -1), (3, 4, -1))),
    _SweepTiming(214, 30, ((6, 8), (9, 10), (28, 29)),
                 ((8, 9, 1), (10, 30, 1), (29, 30, 1))),
)

# For a horizontal silhouette each pair gives the inclusive span of one row.
_DOWNWARD = (
    (3, ((14, 50), (14, 50))),
    (5, ((18, 46), (18, 46))),
    (9, ((26, 38), (26, 38))),
    (11, ((30, 34), (31, 33), (32, 32))),
    (17, ((32, 32), (31, 33), (30, 34))),
    (20, ((26, 38), (26, 38))),
    (20, ((26, 38), (26, 38), (22, 41), (22, 41))),
    (22, ((27, 41), (28, 40), (18, 46), (18, 46))),
    (24, ((31, 45), (32, 46), (15, 50), (15, 50))),
    (26, ((15, 50), (15, 50), (11, 53), (10, 54), (9, 55))),
    (0, ()),
)

# The horizontal passage uses vertical spans, from the left edge to the right.
_TO_THE_RIGHT_EDGE = (
    (5, 21), (4, 20), (3, 21), (2, 20), (3, 27), (2, 28), (1, 29), (0, 30), (1, 29), (0, 30),
)
_ACROSS = (
    (2, ((1, 29), (0, 30), (1, 29), (2, 28), (3, 27))),
    (1, ((0, 30), (1, 29), (0, 30), (1, 29), (2, 28), (3, 27), (2, 28), (3, 27), (4, 26), (5, 25))),
    (7, ((2, 28), (3, 27), (4, 26), (5, 25), (4, 26), (5, 25), (6, 24), (7, 23))),
    (11, ((4, 26), (5, 25), (6, 24), (7, 23))),
    (15, ((12, 24), (9, 23), (10, 20), (9, 17))),
    (19, ((10, 18), (9, 19), (10, 20), (11, 19))),
    (23, ((12, 16), (13, 17), (12, 16))),
    (26, ((11, 17), (12, 18), (13, 17))),
    (29, ((12, 18), (13, 17), (14, 16))),
    (33, ((14, 16), (13, 17), (12, 18))),
    (36, ((13, 17), (12, 18), (11, 19))),
    (39, ((12, 18), (11, 19), (10, 20))),
    (42, ((11, 19), (10, 20), (9, 21), (8, 22))),
    (46, ((9, 21), (8, 22), (7, 23), (6, 24))),
    (50, ((7, 23), (6, 24), (5, 25), (4, 26))),
    (54, ((5, 25), (4, 26), (3, 27), (2, 28))),
    (54, _TO_THE_RIGHT_EDGE),
    (54, _TO_THE_RIGHT_EDGE),
)


def _spans(first, spans, *, vertical=False):
    """Fill a geometric silhouette on the red emitter grid."""
    cells = np.zeros(WHITE.shape, bool)
    view = cells.T if vertical else cells
    for row, (lo, hi) in enumerate(spans, start=first):
        view[row, lo : hi + 1] = True
    return (cells & ~WHITE).astype(np.float32)


def _entrance():
    """Build the downward passage, the sideways passage and the four edge pulses."""
    left = _spans(1, ((0, 13), (1, 15), (0, 10)), vertical=True)
    right = _spans(61, ((0, 15),) * 3, vertical=True)
    bottom_left = _spans(28, ((9, 31), (0, -1), (0, -1), (10, 30)))
    bottom_right = _spans(28, ((32, 54), (0, -1), (0, -1), (32, 54)))
    top_left = _spans(0, ((9, 31),) * 2)
    top_right = _spans(0, ((32, 55),) * 2)
    return (
        *(_spans(first, spans) for first, spans in _DOWNWARD),
        *(_spans(first, spans, vertical=True) for first, spans in _ACROSS),
        left, left, bottom_left, bottom_right, bottom_right, right, top_right, top_right, top_left,
    )


@cache
def _red_widths():
    """Build the four edge bars from the corner slopes in the hardware footage."""
    # Column 0 and row 31 lie outside the red artwork on this staggered grid.
    row = np.minimum(_Y, 30 - _Y)
    col = np.minimum(_X, 64 - _X)
    sites = ~WHITE & (row >= 0) & (col >= 1)
    # Each successive row cuts about two columns from the end of a horizontal
    # bar. The side bars have a separate bevel, leaving the diagonal gap open.
    horizontal = sites & (col >= np.maximum(9, 7 + 2 * row))
    vertical = sites & (col <= 3 + 2 * row)
    frames = []
    for depth in range(2, 10):
        lit = (horizontal & (row < depth)) | (vertical & (col <= depth + 3))
        frame = lit.astype(np.float32)
        frame.flags.writeable = False
        frames.append(frame)
    return tuple(frames)


@cache
def _white_pass(mid, apex, half_height, *, right=False):
    """Build three expanding chevrons that leave individually at the edge."""
    distance = abs(_Y - mid)
    axis = 64 - _X if right else _X
    return np.stack(
        [
            np.logical_or.reduce(
                [
                    (axis == apex - 2 * (age - start) + distance)
                    & (0 < distance)
                    & (distance <= min(15, half_height + 2 * (age - start)))
                    for start in (0, 3, 7) if age >= start
                ]
            )
            & WHITE
            for age in range(_FPS)
        ]
    ).astype(np.float32)


def _schedule(timings, poses, length, empty, *, origin=0):
    """Select the rendered positions for each tick, joining only adjacent ones."""
    timeline = [empty] * length
    for timing, motion in zip(timings, poses, strict=True):
        stage = np.arange(timing.length) + timing.initial_step
        stage[2 : timing.repeat_thirds_until : 3] -= 1
        for start, stop, delay in timing.delays:
            stage[start:stop] -= delay
        paired = np.zeros(timing.length, dtype=bool)
        for start, stop in timing.overlap:
            paired[start:stop] = True
        for tick, step in enumerate(stage):
            if 0 <= step < len(motion):
                mask = motion[step]
                if paired[tick] and step > 0:
                    mask = np.maximum(mask, motion[step - 1])
                timeline[timing.start - origin + tick] = mask
    return tuple(timeline)


@cache
def _white_timelines():
    """Share the timed chevrons between display instances and color selections."""
    empty = np.zeros(WHITE.shape, dtype=np.float32)
    left = _white_pass(15, 29, 2)
    right = (
        _white_pass(16, 30, 1, right=True),
        _white_pass(14, 28, 3, right=True),
        _white_pass(15, 29, 1, right=True),
        _white_pass(14, 28, 2, right=True),
    )
    return (
        _schedule(_LEFT_SWEEPS, (left,) * len(_LEFT_SWEEPS), _LEFT_PERIOD, empty, origin=_NORMAL_START),
        _schedule(_RIGHT_SWEEPS, right, _RIGHT_PERIOD, empty),
    )


class SpidersNet:
    """Advance audio response and render the two colours on their own grids."""

    def __init__(self):
        """Prepare the eight edge-anchored red widths and the white paths."""
        self.red_frames = _red_widths()
        self.entrance = _entrance()
        self.entry_duration = len(self.entrance) / _FPS
        self.left_entry = _white_pass(14, 28, 3)
        self.left, self.right = _white_timelines()
        self.empty = np.zeros(WHITE.shape, dtype=np.float32)
        self.energy = None  # Legacy direct display callers may supply only a frame step.
        self.bass_floor = 0.0
        self.bass_detail_average = 0.0  # Recent level around 120 Hz, on the 0..1 panel scale.
        self.red_average = 0.0  # Recent broadband level before compression.
        self.beat = BeatClock()
        self.white_rate = 1.0
        self.white_offset = 0.0

    def advance(self, levels, dt, *, bass_detail=None):
        """Follow bass and broadband attacks and limit travel to the measured row speeds."""
        if levels is None:
            self.energy = None
            self.bass_floor = 0.0
            self.bass_detail_average = 0.0
            self.red_average = 0.0
            return
        dt = min(0.1, max(0.0, dt))
        low, punch, middle, _, highs = levels
        bass = max(low, punch)
        self.bass_floor += -math.expm1(-dt / 0.2) * (bass - self.bass_floor)
        onset = 5.24 * max(0.0, bass - self.bass_floor)
        wide = max(0.0, 6.95 * low + 4.87 * punch + 6.21 * middle + 30.26 * highs - 12.82)
        self.red_average += -math.expm1(-dt / 0.34) * (wide - self.red_average)
        # Reserve the widest bands for attacks and retract the inner edge on a drop.
        body = -_RED_BODY_LIMIT * math.expm1(-wide / 22)
        accent = min(2.1, max(-1.3, 0.19 * (wide - self.red_average)))
        drive = body + accent
        if bass_detail is not None:
            self.bass_detail_average += -math.expm1(-dt / 0.9) * (
                bass_detail - self.bass_detail_average
            )
            # A kick can widen the bars even when louder neighboring bass notes
            # hide it in the broad band. Sustained loud passages keep headroom.
            floor = max(0.29, self.bass_detail_average - 0.055)
            compression = 1.0 + max(0.0, self.red_average - 7.0) / 4.0
            rise = max(0.0, bass_detail - floor)
            retreat = min(0.0, bass_detail - self.bass_detail_average)
            drive += 42.0 * (rise + retreat) / compression**2
        target = max(onset, drive)
        if self.energy is None:
            self.energy = 0.0
        if target <= self.energy:
            tau = 0.085
        elif onset >= drive:
            tau = 0.055
        else:
            tau = 0.10
        travel = min(dt, 1 / _FPS)
        change = -math.expm1(-dt / tau) * (target - self.energy)
        change = max(-36 * travel, min(42 * travel, change))
        self.energy = min(len(self.red_frames) - 1, max(0.0, self.energy + change))

    def reset_tempo(self):
        """Forget the old track's tempo while preserving the visible phase."""
        self.beat.reset()
        self.white_rate = 1.0

    def advance_white(self, levels, dt, motion_dt, *, audible):
        """Change the sweep speed gradually once the beat estimate is stable."""
        if motion_dt is None:
            if self.beat.levels is not None:
                self.beat.reset()
            self.white_rate = 1.0
            self.white_offset = 0.0
            return
        self.beat.advance(dt, levels, audible=audible)
        period = self.beat.period
        shift = _REFERENCE_BEAT / period - 1 if period else 0.0
        # Small fluctuations around the measured pace leave the drawing in phase.
        shift = math.copysign(max(0.0, abs(shift) - _TEMPO_TOLERANCE), shift)
        target = min(1.50, max(0.65, 1.0 + shift))
        self.white_rate += -math.expm1(-dt / 0.28) * (target - self.white_rate)
        if dt <= 0.30:
            self.white_offset += motion_dt * (self.white_rate - 1.0)

    def red_at(self, frame_step):
        """Select the width of the four bands at the current audio level."""
        last = len(self.red_frames) - 1
        level = frame_step * last / 8 if self.energy is None else self.energy
        return self.red_frames[max(0, min(last, round(level)))]

    def entry_at(self, elapsed):
        """Show a held entrance pose once, with the controller owning its lifetime."""
        index = max(0, min(len(self.entrance) - 1, int(elapsed * _FPS + 1e-7)))
        return self.entrance[index]

    def white_at(self, elapsed, *, selected=False):
        """Move both groups independently, with single and paired white poses."""
        ticks = math.floor(elapsed * _FPS + 1e-7)
        if selected and ticks < _NORMAL_START:
            step = ticks - 5
            return self.left_entry[step] if 0 <= step < len(self.left_entry) else self.empty
        left_tick = (ticks - _NORMAL_START if selected else max(0, ticks)) % _LEFT_PERIOD
        right_tick = (ticks if selected else max(0, ticks) + _NORMAL_START) % _RIGHT_PERIOD
        return np.maximum(self.left[left_tick], self.right[right_tick])
