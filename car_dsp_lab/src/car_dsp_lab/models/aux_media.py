"""Normalize one media owner and extrapolate its elapsed time exactly once."""

import math
import unicodedata
from dataclasses import asdict, dataclass


def finite(value):
    """Accept finite nonnegative seconds, excluding booleans and NaN."""
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def clean_title(value):
    """Keep Unicode clusters, discard control characters and bound stored text."""
    if not isinstance(value, str):
        return ""
    value = unicodedata.normalize("NFC", value[:2048])
    return "".join(
        " " if c in "\r\n\t" else c
        for c in value
        if c in "\r\n\t" or not unicodedata.category(c).startswith("C")
    )[:512].strip()


@dataclass(frozen=True)
class AuxMedia:
    """An immutable, atomic title/timeline sample from a single session."""

    title: str = ""
    artist: str = ""
    session_id: str = ""
    owner: str = "none"
    title_known: bool = False
    artist_known: bool = False
    position_s: float = 0.0
    position_known: bool = False
    duration_s: float = 0.0
    playing: bool = False
    playback_rate: float = 1.0
    sample_mono_s: float = 0.0

    @classmethod
    def read(cls, value, now, *, owner="native", sampled_at=None):
        """Use an already interpolated OS sample as the new time anchor."""
        if not isinstance(value, dict):
            return cls(sample_mono_s=now)
        title = clean_title(value.get("title"))
        artist = clean_title(value.get("artist"))
        position = value.get("position")
        duration = value.get("duration")
        rate = value.get("playback_rate", 1.0)
        known = value.get("timeline_available") is True and finite(position)
        return cls(
            title=title,
            artist=artist,
            session_id=str(value.get("app_id", value.get("session_id", owner)))[:256],
            owner=owner,
            title_known=bool(title) and value.get("available") is not False,
            artist_known=bool(artist) and value.get("available") is not False,
            position_s=float(position) if known else 0.0,
            position_known=known,
            duration_s=float(duration) if finite(duration) else 0.0,
            playing=value.get("playing") is True,
            playback_rate=float(rate) if finite(rate) and rate <= 8 else 1.0,
            sample_mono_s=sampled_at if finite(sampled_at) and sampled_at <= now else now,
        )

    def elapsed(self, now):
        """Hold paused samples, expire lost sessions and clamp valid durations."""
        age = max(0, now - self.sample_mono_s)
        if not self.position_known or age > 3:
            return None
        value = self.position_s + (age * self.playback_rate if self.playing else 0)
        return min(value, self.duration_s) if self.duration_s > 0 else value

    def visible_title(self, now):
        """Never leave an old song on screen after its source disappears."""
        return self.title if self.title_known and now - self.sample_mono_s <= 3 else ""

    def visible_artist(self, now):
        """Expire the artist together with its title and never borrow another owner."""
        return self.artist if self.artist_known and now - self.sample_mono_s <= 3 else ""

    def display_title(self, now, *, show_artist=True):
        """Join bounded native text in the same order as the 770MD display."""
        title = self.visible_title(now)
        artist = self.visible_artist(now) if show_artist else ""
        return f"{title or 'No Info'} / {artist}" if artist else title

    def wire(self):
        """Keep process communication plain, versioned JSON data."""
        return {"version": 1, **asdict(self)}

    @classmethod
    def from_wire(cls, value):
        """Accept only the normalized fields sent by the owning backend."""
        keys = cls.__dataclass_fields__
        if not isinstance(value, dict) or value.get("version") != 1:
            return cls()
        return cls(**{key: value[key] for key in keys if key in value})
