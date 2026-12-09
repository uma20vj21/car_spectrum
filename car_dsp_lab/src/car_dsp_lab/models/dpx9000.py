"""9000MJ display identities and immutable render data, separate from audio."""

from dataclasses import dataclass, field

import numpy as np

from car_dsp_lab.models.dpx9000_opening import OpeningLights

VOLUME_MAX = 35
MODE_NAMES = (
    "Atlas",
    "Peak Hold",
    "Heart Flash",
    "Illusion",
    "Aquamarine",
    "Dragon",
    "Spider's Net",
    "Thunder",
    "Circle Beams",
    "Dimension Room",
    "Drumming",
    "Dynamics",
    "Driving",
)
SOURCES = ("TUNER", "AUX", "ALL_OFF")
SOURCE_NAMES = {
    "TUNER": "Tuner",
    "AUX": "Aux Mode",
    "ALL_OFF": "All Off",
}
PAGES = {
    "TUNER": ("Frequency", "Character", "Clock"),
    "AUX": ("Source", "Character", "Clock"),
    "ALL_OFF": ("Character", "Clock"),
}
FREQUENCIES = (60, 120, 250, 500, 1000, 2000, 4000, 8000, 16000)
EQ_NAMES = ("Rock", "Pops", "Dance", "Vocal", "Flat", "User")
# Display-only readings on the -12..12 axis. Pops/Dance/Vocal/Flat marks were
# calibrated in named source sections. The added source shows Rock together
# with its curve and a Flat zero line at row 14. None are measured filters.
EQ_EXAMPLES = {
    "Rock": (6, 6, 2, -2, 0, 0, 0, 0, 2),
    "Pops": (0, 4, 0, 0, 2, 4, 6, 0, 2),
    "Dance": (2, 6, 2, 0, -2, 2, 4, 4, 4),
    "Vocal": (-4, -2, 0, 4, 6, 6, 6, 0, -4),
    "Flat": (0,) * 9,
}
SOUND_FIELDS = {
    "k_stadium": "Stadium",
    "k_hall": "Concert",
    "k_live": "Live House",
    "k_theater": "Theater",
    "k_disco": "Disco",
    "k_club": "Club Disco",
    "k_jazz": "Jazz Club",
    "k_studio": "Studio",
    "k_listening": "Listening",
    "k_church": "Church",
    "k_bypass": "Bypass",
}


@dataclass(frozen=True)
class Info9000:
    """Content identity for the upper band; equality keeps cached glyphs stable."""

    kind: str = "characters"
    text: str = ""
    source: str = "TUNER"
    track: int = 1
    badge: str = "P-TIME"
    value: str = " 0:00"
    period: str = "AM"
    offset: int = 0


@dataclass
class State9000:
    """Prototype display choices and sample information, never an audio route."""

    source: str = "TUNER"
    page: str = "Character"
    analyzer: int = 1
    red: int = 6
    white: int = 9
    custom: bool = True
    opening_enabled: bool = True
    external_sources: bool = True
    eq_active: bool = False
    eq_name: str = "Flat"
    eq_gains: tuple = (0.0,) * 9
    eq_band: int = 0
    eq_show_band: bool = False
    parent_linked: bool = True
    parent_connected: bool = False
    dsp_enabled: bool = False
    dsp_linked: bool = True
    sound_field: str = ""
    club_active: bool = False
    dsp_active: bool = False
    dsp_scene: str = ""
    volume: int = 22
    memories: dict = field(default_factory=dict)
    attenuated: bool = False


@dataclass(frozen=True)
class Visual9000:
    """One composited state; masks are 32x64 and upper artwork is 24x265."""

    info: Info9000
    red: np.ndarray | None = None
    white: np.ndarray | None = None
    upper: np.ndarray | None = None
    effect: str = ""
    status: str = ""
    legacy_bars: bool = False
    dsp_enabled: bool | None = None
    source: str = ""
    opening_lights: OpeningLights | None = None
    text_brightness: int = 255
    attenuated: bool = False

    @property
    def key(self):
        """Compare content, including held masks, without ndarray truth tests."""
        return (
            self.info,
            self.effect,
            self.legacy_bars,
            self.dsp_enabled,
            self.attenuated,
            self.source,
            self.opening_lights,
            self.text_brightness,
            *(a.tobytes() if a is not None else None for a in (self.red, self.white, self.upper)),
        )
