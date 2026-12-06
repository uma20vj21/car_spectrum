"""Live audio deformations of measured Dragon and Circle Beams dot contours.

The stored poses supply line thickness and texture, not animation clocks.
Band assignments and envelopes are an approved approximation of factory motion.
"""

import math

import numpy as np


class ColumnArt:
    """Retain each column's measured emitters while moving a complete contour."""

    def __init__(self, mask, *, sequence=None, hidden=False):
        """Read a bounded native mask and cache legal whole-lattice shifts."""
        mask = np.asarray(mask, bool)
        if mask.shape != (32, 64) or not mask.any():
            raise ValueError("音反応の基準図形には32×64の点灯表が必要です。")
        self.rows, self.columns = np.nonzero(mask)
        active = np.flatnonzero(mask.any(axis=0))
        self.known_columns = mask.any(axis=0)
        self.reference_count = len(self.rows)
        if sequence is not None:
            # A photographed curve can leave the glass before reaching the last
            # band. Complete those columns from other normal observed poses so
            # high-frequency input is not forced into a permanently blank area.
            for column in np.flatnonzero(~self.known_columns):
                candidates = [np.flatnonzero(frame[:, column]) for frame in sequence]
                candidates = [rows for rows in candidates if len(rows)]
                if not candidates:
                    continue
                typical = np.median([len(rows) for rows in candidates])
                rows = min(candidates, key=lambda values: abs(len(values) - typical)).copy()
                if hidden:
                    # Start outside the glass; the zero-deformation fixture
                    # must retain the source's actual clipping, not add dots.
                    rows += 36 + column % 2 - int(rows.min())
                self.rows = np.concatenate((self.rows, rows))
                self.columns = np.concatenate((self.columns, np.full(len(rows), column)))
        centres = [np.median(np.flatnonzero(mask[:, col])) for col in active]
        self.centres = np.interp(np.arange(64), active, centres)
        for column in np.flatnonzero(~self.known_columns):
            rows = self.rows[self.columns == column]
            if len(rows):
                self.centres[column] = np.median(rows)
        self.low = np.zeros(64, int)
        self.high = np.zeros(64, int)
        for column in np.unique(self.columns):
            rows = self.rows[self.columns == column]
            # Negative division rounds down: use the number of complete steps
            # above zero so an odd-row dot can never move to row -1.
            self.low[column] = -(int(rows.min()) // 2)
            self.high[column] = (31 - int(rows.max())) // 2
        self.inside_low = self.low.copy()
        self.inside_high = self.high.copy()
        if hidden:
            self.low[~self.known_columns] = -64
            self.high[~self.known_columns] = 64
        self.last_key = None
        self.last_mask = mask.astype(np.float32)

    def shifted(self, centres):
        """Translate entire columns by two rows, preserving every contour dot."""
        delta = np.clip(np.rint((centres - self.centres) / 2), self.low, self.high).astype(int)
        entering = ~self.known_columns & (centres >= 0) & (centres <= 31)
        delta[entering] = np.clip(delta[entering], self.inside_low[entering],
                                  self.inside_high[entering])
        key = delta.tobytes()
        if key != self.last_key:
            result = np.zeros((32, 64), np.float32)
            rows = self.rows + 2 * delta[self.columns]
            visible = (rows >= 0) & (rows < 32)
            result[rows[visible], self.columns[visible]] = 1
            self.last_key, self.last_mask = key, result
        return self.last_mask

    def scaled(self, scales):
        """Compress the measured red texture toward the floor with audio levels."""
        scale = np.clip(np.asarray(scales, float), 0, 1)[self.columns]
        parity = self.rows % 2
        desired = 31 - (31 - self.rows) * scale
        rows = parity + 2 * np.rint((desired - parity) / 2).astype(int)
        keep = (scale >= 0.025) & (rows >= 0) & (rows < 32)
        result = np.zeros((32, 64), np.float32)
        result[rows[keep], self.columns[keep]] = 1
        return result


class AudioContours9000:
    """Follow current spectral levels and onsets; a steady tone holds its pose."""

    def __init__(self, config, sequences):
        """Use three fixed, normal HD poses whose source times remain traceable."""
        self.steps = config.steps
        # HD source positions: WHT-6 268.0s, WHT-9 282.0s, RED-6 224.2s.
        self.dragon = ColumnArt(
            (sequences["white_6"].at(2.0, loop=False) & 2) > 0,
            sequence=(sequences["white_6"].frames & 2) > 0, hidden=True,
        )
        self.beams = ColumnArt((sequences["white_9"].at(1.0, loop=False) & 2) > 0)
        self.red = ColumnArt(
            (sequences["red_6"].at(1.2, loop=False) & 1) > 0,
            sequence=(sequences["red_6"].frames & 1) > 0,
        )
        self.envelope = np.zeros(64)
        self.previous = np.zeros(64)
        self.attacks = np.zeros(64)
        self.bands = np.zeros(4)
        self.previous_bands = np.zeros(4)
        self.band_attacks = np.zeros(4)
        self.shear = np.linspace(-1, 1, 64)
        columns = np.arange(64)
        self.slope = np.abs(columns[:, None] - columns[None, :]) * (2 / 26)

    def advance(self, targets, dt, *, surface=None, bands=None):
        """Reuse the shared FFT, smoothing position rather than lamp brightness."""
        if not math.isfinite(dt):
            raise ValueError("音反応の更新間隔が不正です。")
        dt = min(0.2, max(0.0, float(dt)))
        targets = np.asarray(targets, float)
        if targets.shape != (11,) or not np.isfinite(targets).all():
            raise ValueError("音反応には有限の11帯域が必要です。")
        if surface is None:
            values = np.interp(np.linspace(0, 10, 64), np.arange(11), targets)
        else:
            values = np.asarray(surface, float) / self.steps
        bands = np.asarray(bands, float)
        if (
            values.shape != (64,) or not np.isfinite(values).all()
            or bands.shape != (4,) or not np.isfinite(bands).all()
        ):
            raise ValueError("音反応には有限の64列と4帯域が必要です。")
        # Peak-preserving interpolation joins narrow high tones as well as bass.
        # Limit the contour's slope to two display rows per column; averaging
        # FFT intervals would make an equal-amplitude high tone look too small.
        values = np.maximum(0, np.max(np.clip(values, 0, 1)[None, :] - self.slope, axis=1))
        bands = np.clip(bands, 0, 1)
        tau = np.where(values > self.envelope, 0.035, 0.20)
        self.envelope += -np.expm1(-dt / tau) * (values - self.envelope)
        self.attacks = np.maximum(
            self.attacks * math.exp(-dt / 0.12), np.maximum(0, values - self.previous)
        )
        tau = np.where(bands > self.bands, 0.035, 0.20)
        self.bands += -np.expm1(-dt / tau) * (bands - self.bands)
        self.band_attacks = np.maximum(
            self.band_attacks * math.exp(-dt / 0.12),
            np.maximum(0, bands - self.previous_bands),
        )
        self.previous, self.previous_bands = values.copy(), bands.copy()

    def dragon_white(self):
        """Place the native ribbon on a low-to-high, currently measured contour."""
        centres = 31 - 26 * np.clip(self.envelope + self.attacks * 0.22, 0, 1)
        return self.dragon.shifted(centres)

    def dragon_red(self):
        """Expand the red texture in the same bands that move the white ribbon."""
        return self.red.scaled(self.envelope + self.attacks * 0.30)

    def circle_white(self):
        """Open measured curves with bass, and bend/shift them with middle/highs."""
        low, lower_mid, upper_mid, high = self.bands
        onset = self.band_attacks.max(initial=0)
        opening = 0.70 + 0.60 * low + 0.12 * onset
        centres = (
            15.5 + (self.beams.centres - 15.5) * opening
            + 3 * ((lower_mid + upper_mid) / 2 - high)
            + 2 * self.shear * (upper_mid - lower_mid)
        )
        return self.beams.shifted(centres)
