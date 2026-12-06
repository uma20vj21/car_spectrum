"""Chaparral point letters and separate canonical numeral placements."""

import json

import numpy as np

from car_dsp_lab.models.dpx910 import INFO_COLUMNS, INFO_ROWS, Numeric910


class Text910:
    """Compose one-dot letters and reference numeral placements in the upper field."""

    def __init__(self, profile):
        """Load the glyph shapes and field positions generated for this skin."""
        self.profile = profile
        data = json.loads((profile.folder / "glyphs.json").read_text(encoding="utf-8"))
        if data.get("text_grid") != [INFO_COLUMNS, INFO_ROWS]:
            raise ValueError("共通文字の表示格子が一致しません。")
        self.glyphs = {
            char: np.array([[v == "1" for v in row] for row in rows])
            for char, rows in data["glyphs"].items()
        }
        self.photo_glyphs = {
            char: np.array([[v == "1" for v in row] for row in rows])
            for char, rows in data["photo_glyphs"].items()
        }
        self.main_glyphs = self._bank(data["main_glyphs"])
        self.volume_glyphs = self._bank(data["volume_glyphs"])
        self.time_badges = self._bank(data["time_badges"])
        self.layout = data["field_layout"]
        self.clock_glyphs = self._bank(data["clock_glyphs"])
        self.clock_periods = self._bank(data["clock_periods"])
        self.clock_icon = self._bank({"clock": data["clock_icon"]})["clock"]
        self.clock_layout = data["clock_layout"]
        self.numeric = data.get("numeric_atlas")
        self.numbers = []
        self.space_columns = data.get("space_columns", 10)
        self.japanese = None

    def title_glyph(self, char):
        """Use shared Latin masters and native Japanese cells, with _ fallback."""
        if char in self.glyphs:
            return self.glyphs[char]
        if self.japanese is None:
            from car_dsp_lab.processing.japanese_text import JapaneseText

            self.japanese = JapaneseText()
        rows = self.japanese.glyph(char)
        return (
            np.array([[v == "1" for v in row] for row in rows])
            if rows
            else self.glyphs.get("_", np.pad(np.ones((1, 10), bool), ((18, 2), (0, 0))))
        )

    def character(self, canvas, bank, char, column):
        """Keep canonical numerals separate from the Latin one-dot point grid."""
        if self.numeric and char in "0123456789" and len(char) == 1:
            self.numbers.append(Numeric910(bank, char, int(column)))
        else:
            glyph = getattr(self, bank).get(char, self.glyphs.get(char, self.glyphs["□"]))
            self._put(canvas, glyph, column)

    @staticmethod
    def _bank(bank):
        """Decode stored 0/1 rows into boolean pixel grids."""
        return {
            char: np.array([[v == "1" for v in row] for row in lines])
            for char, lines in bank.items()
        }

    @staticmethod
    def _put(canvas, glyph, column):
        """Place a glyph without writing outside the 256-column display."""
        left, right = max(0, column), min(256, column + glyph.shape[1])
        if right > left:
            canvas[:, left:right] = np.maximum(
                canvas[:, left:right], glyph[:, left - column : right - column]
            )

    def _right_columns(self, text, bank):
        """Place extended elapsed times without squeezing their shared font."""
        letters = getattr(self, bank)
        widths = [
            self.numeric["roles"][bank]["digits"][char]["advance_columns"]
            if char.isdecimal()
            else letters[char].shape[1] + 1
            for char in text
        ]
        column = 253 - sum(widths)
        columns = []
        for width in widths:
            columns.append(column)
            column += width
        return columns

    def playback(self, state, value, *, show_time=True):
        """Place source, track, time badge and clock in measured separate fields."""
        canvas = np.zeros((INFO_ROWS, INFO_COLUMNS), float)
        self.numbers = []
        for char, col in zip(state.source, self.layout["source_columns"]):
            self._put(canvas, self.main_glyphs.get(char, self.glyphs["□"]), col)
        for char, col in zip(f"-{state.track:02d}"[-3:], self.layout["track_columns"]):
            self.character(canvas, "main_glyphs", char, col)
        self._put(canvas, self.time_badges[state.page], self.layout["badge_column"])
        if show_time:
            text = f"{max(0, int(value)) // 60}:{max(0, int(value)) % 60:02d}"
            columns = self.layout["time_columns"]
            if len(text) <= 5:
                text = text.rjust(5)
            else:
                columns = self._right_columns(text, "main_glyphs")
            for char, col in zip(text, columns):
                if char != " ":
                    self.character(canvas, "main_glyphs", char, col)
        return canvas

    def volume(self, db):
        """Place the Chaparral word and reference numerals at every valid volume."""
        canvas = np.zeros((INFO_ROWS, INFO_COLUMNS), float)
        self.numbers = []
        for char, col in zip("Volume", self.layout["volume_word_columns"]):
            self._put(canvas, self.volume_glyphs[char], col)
        value = f"{int(db)}dB"
        advance = self.layout["volume_value_advance"]
        right = self.layout["volume_value_right"]
        for i, char in enumerate(value):
            self.character(
                canvas, "volume_glyphs", char, right - 14 - advance * (len(value) - 1 - i)
            )
        return canvas

    def clock(self, state, local_time):
        """Fixed clock-mode symbol and a live 12-hour AM/PM digital display."""
        canvas = np.zeros((INFO_ROWS, INFO_COLUMNS), float)
        self.numbers = []
        source = "" if state.source == "ALL_OFF" else state.source
        for i, char in enumerate(source):
            glyph = self.clock_glyphs.get(char)
            if glyph is None:
                glyph = self.glyphs.get(char, self.glyphs["□"])
                active = np.where(glyph.any(1))[0]
                shift = 15 - int(active[-1]) if len(active) else 0
                if shift > 0:
                    glyph = np.pad(glyph[:-shift], ((shift, 0), (0, 0)))
            self._put(canvas, glyph, self.clock_layout["source_columns"][0] + i * 16)
        self._put(canvas, self.clock_icon, self.clock_layout["icon_column"])
        period = "AM" if local_time.hour < 12 else "PM"
        self._put(canvas, self.clock_periods[period], self.clock_layout["period_column"])
        value = f"{local_time.hour % 12 or 12}:{local_time.minute:02d}".rjust(5)
        for char, column in zip(value, self.clock_layout["time_columns"]):
            if char != " ":
                # Clock digits use the same reference sprites as FM and EQ.
                self.character(canvas, "clock_glyphs", char, column)
        return canvas

    def raster(self, text):
        """Reserve numeral widths while joining point letters with empty columns."""
        parts = []
        self.numbers = []
        column = 0
        for char in text:
            if self.numeric and char in "0123456789" and len(char) == 1:
                self.numbers.append(Numeric910("glyphs", char, column))
                width = self.numeric["roles"]["glyphs"]["digits"][char]["advance_columns"]
                glyph = np.zeros((INFO_ROWS, width), bool)
            else:
                glyph = (
                    np.zeros((INFO_ROWS, self.space_columns), bool)
                    if char == " "
                    else self.title_glyph(char)
                )
            parts.append(glyph)
            parts.append(np.zeros((INFO_ROWS, 1), bool))
            column += glyph.shape[1] + 1
        return np.concatenate(parts, axis=1) if parts else np.zeros((INFO_ROWS, 1), bool)

    def aux(self, title, elapsed, scroll_age):
        """Keep source/time in measured fixed slots; scroll only the title box."""
        canvas = np.zeros((INFO_ROWS, INFO_COLUMNS), float)
        self.numbers = []
        value = "--:--" if elapsed is None else f"{int(elapsed) // 60}:{int(elapsed) % 60:02d}"
        time_text = value.rjust(5)
        columns = (
            self.layout["time_columns"]
            if len(time_text) <= 5
            else self._right_columns(time_text, "main_glyphs")
        )
        left, right = 0, min(174, columns[0]) - 4
        glyph = self.raster(title or "No Info")
        runs = tuple(self.numbers)
        delay = self.profile.approx["scroll_start_delay_s"]
        moved = max(0, int((scroll_age - delay) * self.profile.approx["scroll_dots_per_s"]))
        offset = moved % (glyph.shape[1] + 24) if glyph.shape[1] > right - left else 0
        width = min(right - left, max(0, glyph.shape[1] - offset))
        if width:
            canvas[:, left : left + width] = glyph[:, offset : offset + width]
        self.numbers = [
            Numeric910(run.bank, run.digit, run.column + left - offset, (left, right))
            for run in runs
            if left - 32 < run.column + left - offset < right
        ]
        for char, col in zip(time_text, columns):
            if char != " ":
                self.character(canvas, "main_glyphs", char, col)
        return canvas

    def tuner(self, state):
        """Place frequency artwork and natural-width Chaparral unit letters."""
        frame = np.zeros((INFO_ROWS, INFO_COLUMNS), float)
        self.numbers = []
        chars = [
            "F",
            "M",
            str(state.tuner_band),
            "-",
            *f"{state.frequency_mhz:04.1f}",
            "M_small",
            "H",
            "z",
        ]
        for char, col in zip(chars, self.profile.data["info_tuner_columns"]):
            # The supplied Chaparral M is wider than the previous photo glyph.
            # Lay out the unit letters at their natural width, without squeezing.
            if char == "M_small":
                unit_column = col
            if char in ("M_small", "H", "z"):
                col = unit_column
                unit_column += self.photo_glyphs[char].shape[1] + 1
            self.character(frame, "photo_glyphs", char, col)
        return frame

    def render(self, text, elapsed=0, *, auto=True, once=False):
        """Scroll/crop the same dot grid without making a second raster font."""
        canvas = np.zeros((INFO_ROWS, INFO_COLUMNS), float)
        glyph = self.raster(text)
        offset = 0
        delay = self.profile.approx["scroll_start_delay_s"]
        if glyph.shape[1] > 252 and (auto or once) and elapsed > delay:
            moved = int((elapsed - delay) * self.profile.approx["scroll_dots_per_s"])
            offset = (
                0
                if once and not auto and moved >= glyph.shape[1] + 32
                else moved % (glyph.shape[1] + 32)
            )
        width = min(254, max(0, glyph.shape[1] - offset))
        if width:
            canvas[:, 2 : 2 + width] = glyph[:, offset : offset + width]
        self.numbers = [
            Numeric910(run.bank, run.digit, run.column + 2 - offset)
            for run in self.numbers
            if -32 < run.column + 2 - offset < 256
        ]
        return canvas
