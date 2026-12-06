"""Independent sound-field selection; EQ remains in the direct audio path."""

from dataclasses import dataclass, replace

from car_dsp_lab.models.sound_presets import PRESETS, Settings

# Bypass is an enabled SFC program; DSP OFF is a separate long-press action.
DSP_CYCLE = (
    *[k for k in PRESETS if k.startswith("k_") and k != "k_bypass"],
    "k_bypass",
)


@dataclass
class AudioSelection:
    dsp_enabled: bool = False

    def effective(self, settings: Settings) -> Settings:
        if self.dsp_enabled:
            return settings
        return replace(settings, preset_key="k_bypass", position="All", compression=0)

    def next_mode(self, settings: Settings) -> str:
        if not self.dsp_enabled:
            return settings.preset_key
        current = settings.preset_key
        return DSP_CYCLE[(DSP_CYCLE.index(current) + 1) % len(DSP_CYCLE)]

    @staticmethod
    def eq_active(settings: Settings) -> bool:
        return bool(any(settings.eq_gains) or settings.bass_db or settings.treble_db)
