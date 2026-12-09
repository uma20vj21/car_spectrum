"""Per-deck image choices, kept separate from every audio/EQ setting."""

from dataclasses import dataclass, replace

from car_dsp_lab.models.spectrum_response import STANDARD_RESPONSE, validate_response

MODES = (
    "crossWave",
    "blueCurtain",
    "peakHold",
    "boomerang",
    "plasma",
    "custom",
)
MODE_LABELS = dict(
    zip(MODES, ("Cross Wave", "Blue Curtain", "Peak Hold", "Boomerang", "Plasma", "User"))
)
DPX770_PYGAME = "dpx770_pygame"
MODELS = ("dpx770", DPX770_PYGAME, "dpx9000", "dpx910")


@dataclass(frozen=True)
class DisplaySettings:
    model: str = "dpx770"
    mode: str = "peakHold"
    top_mode: str = "track"
    scroll_mode: str = "long"
    show_artist: bool = True
    red_enabled: bool = True
    brightness: int = 13
    dimmed: bool = False
    blue_pattern: int = 2
    white_pattern: int = 2
    analyzer_9000: int = 1
    red_9000: int = 6
    white_9000: int = 9
    custom_9000: bool = True
    top_9000: str = "track"
    analyzer_910: int = 0
    top_910: str = "track"
    opening_on_start: bool = True
    opening_on_switch: bool = True
    spectrum_gain_db: int = 12  # Display sensitivity only; never changes playback.
    spectrum_response: int = STANDARD_RESPONSE  # Shared by all audio-driven displays.
    beat_sync_9000: bool = False  # Trial animation timing for the 9000MJ display.

    @classmethod
    def load(cls, data):
        # Never reinterpret the old deck's B/WH numbers as 770MD patterns.
        if isinstance(data, dict) and data.get("model") not in MODELS:
            data = {
                key: value
                for key, value in data.items()
                if key in ("red_enabled", "brightness", "dimmed")
            }
        if isinstance(data, dict) and data.get("top_mode") == "alternate":
            data = {**data, "top_mode": "track"}
        return cls().update(data)

    def update(self, patch):
        if not isinstance(patch, dict) or set(patch) - {
            "mode",
            "model",
            "top_mode",
            "scroll_mode",
            "show_artist",
            "red_enabled",
            "brightness",
            "dimmed",
            "blue_pattern",
            "white_pattern",
            "analyzer_9000",
            "red_9000",
            "white_9000",
            "custom_9000",
            "top_9000",
            "analyzer_910",
            "top_910",
            "opening_on_start",
            "opening_on_switch",
            "spectrum_gain_db",
            "spectrum_response",
            "beat_sync_9000",
        }:
            raise ValueError("表示設定が不正です。")
        value = replace(self, **patch)
        validate_response(value.spectrum_response)
        if type(value.spectrum_gain_db) is not int or not -12 <= value.spectrum_gain_db <= 30:
            raise ValueError("スペアナ感度は−12〜＋30 dBの整数にしてください。")
        if (
            value.model not in MODELS
            or value.mode not in MODES
            or value.top_mode not in ("track", "dolphin", "clock")
            or value.scroll_mode not in ("long", "always")
            or type(value.brightness) is not int
            or not 1 <= value.brightness <= 13
        ):
            raise ValueError("表示モードまたは明るさの範囲が不正です。")
        if any(
            type(v) is not bool
            for v in (
                value.red_enabled,
                value.dimmed,
                value.show_artist,
                value.custom_9000,
                value.opening_on_start,
                value.opening_on_switch,
                value.beat_sync_9000,
            )
        ):
            raise TypeError("表示のON/OFFが不正です。")
        for name, maximum in (
            ("analyzer_9000", 12),
            ("red_9000", 11),
            ("white_9000", 11),
            ("analyzer_910", 9),
        ):
            index = getattr(value, name)
            if type(index) is not int or not 0 <= index <= maximum:
                raise ValueError("選択機種のスペアナ番号が不正です。")
        if value.top_9000 not in ("track", "character", "clock") or value.top_910 not in (
            "track",
            "clock",
        ):
            raise ValueError("選択機種の上部表示が不正です。")
        for pattern, maximum in ((value.blue_pattern, 7), (value.white_pattern, 6)):
            if type(pattern) is not int or not 0 <= pattern <= maximum:
                raise ValueError("青は1〜6、白は1〜5、スキャン、OFFから選んでください。")
        return value
