"""Prepare one DPX-770MD trial frame from the main app's display state."""

import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import numpy as np

from car_dsp_lab.models.aux_media import AuxMedia
from car_dsp_lab.processing.dpx770_spectrum import (
    BANDS,
    OPENING_SECONDS,
    VISIBLE_LEVEL,
    CrosslightFrame,
    Spectrum770,
)

_JAPAN = timezone(timedelta(hours=9))
_SILENCE = np.zeros(BANDS)


@dataclass(frozen=True)
class Frame770:
    crosslight: CrosslightFrame
    title: str
    time_text: str
    detail: str
    source: str
    tuner: bool
    playing: bool
    display_age: float
    title_age: float
    scroll_always: bool
    dolphin_age: float | None
    position: str
    attenuated: bool
    dsp_enabled: bool
    eq_enabled: bool
    red_enabled: bool
    blackout: bool


class Controller770:
    """Use the existing receiver commands, media samples, and stereo levels."""

    def __init__(self, play_opening):
        now = time.monotonic()
        self.spectrum = Spectrum770(now)
        self.started = now
        self.opening = play_opening
        self.opening_start = None
        self.targets = _SILENCE
        self.received = now
        self.title_identity = None
        self.title_start = now

    def apply(self, packet):
        now = time.monotonic()
        self.settings = packet["display"]
        self.spectrum.configure(self.settings, now)
        levels = np.asarray(packet["levels"], dtype=float)
        if levels.shape == (BANDS * 2,):
            levels = levels.reshape((BANDS, 2)).max(axis=1)
        if levels.shape != (BANDS,) or not np.isfinite(levels).all():
            raise ValueError("770MDの帯域レベルが不正です。")
        self.targets = np.clip(levels, 0, 1)
        self.received = now
        self.media = AuxMedia.from_wire(packet.get("media", {}))
        self.receiver = packet["receiver"]
        self.source = packet["source"]

    @staticmethod
    def _time_text(position):
        if position is None:
            return ""
        minutes, seconds = divmod(int(position), 60)
        return f"{minutes}:{seconds:02d}"

    def tick(self):
        now = time.monotonic()
        self.spectrum.advance(self.targets if now - self.received <= 0.30 else _SILENCE, now)
        if self.opening_start is None:
            self.opening_start = now
        age = now - self.opening_start
        opening = age if self.opening and age < OPENING_SECONDS else None
        top = self.settings["top_mode"]
        notice = self.receiver.get("notice", "")
        dolphin_age = None
        time_text = ""
        detail = ""
        if opening is not None:
            title = "welcome"
        elif notice:
            title = notice
        elif top == "clock":
            title = datetime.now(_JAPAN).strftime("%m/%d %H:%M")
        else:
            if self.source == "TUNER":
                title = self.receiver.get("radio_title") or "SELECT STATION"
                detail = self.receiver.get("radio_status", "")
            else:
                title = self.media.display_title(now, show_artist=self.settings["show_artist"])
                title = title or "PC AUDIO"
                elapsed = self.media.elapsed(now)
                time_text = self._time_text(elapsed)
                if time_text and self.media.duration_s:
                    detail = f"TOTAL {self._time_text(self.media.duration_s)}"
            if top == "dolphin":
                dolphin_age = now - self.started

        identity = (title, top, bool(notice), bool(time_text))
        if identity != self.title_identity:
            self.title_identity = identity
            self.title_start = now
        return Frame770(
            crosslight=self.spectrum.frame(now, opening),
            title=title,
            time_text=time_text,
            detail=detail,
            source=self.receiver.get("source_label") or self.source,
            tuner=self.source == "TUNER",
            playing=(self.media.playing and self.media.elapsed(now) is not None)
            or float(self.spectrum.levels.max()) > VISIBLE_LEVEL,
            display_age=now - self.started,
            title_age=now - self.title_start,
            scroll_always=(
                opening is None
                and not notice
                and top == "track"
                and self.settings["scroll_mode"] == "always"
            ),
            dolphin_age=dolphin_age,
            position=self.receiver["position"],
            attenuated=self.receiver["attenuated"],
            dsp_enabled=self.receiver["dsp_active"],
            eq_enabled=self.receiver["eq_active"],
            red_enabled=self.settings["red_enabled"],
            blackout=opening is not None and 2.05 <= opening < 2.32,
        )
