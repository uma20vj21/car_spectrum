"""Export the shared Python model to the Android host without importing Windows."""
import json
from dataclasses import asdict
from pathlib import Path

from car_dsp_lab.models.audio_selection import DSP_CYCLE
from car_dsp_lab.models.display_settings import MODE_LABELS, MODES, DisplaySettings
from car_dsp_lab.models.equalizer import EQ_CYCLE, EQ_MODELS, PRESET_STEPS
from car_dsp_lab.models.settings_validation import CHOICES, RANGES
from car_dsp_lab.models.sound_presets import PRESETS, Settings

ROOT = Path(__file__).resolve().parents[2]
target = ROOT / 'src/car_dsp_lab/views/spectrum/android/app/src/main/assets/catalog.json'
target.parent.mkdir(parents=True, exist_ok=True)
target.write_text(json.dumps({
    'presets': [{'key': k, **asdict(v)} for k, v in PRESETS.items()],
    'eq_models': {k: asdict(v) for k, v in EQ_MODELS.items()},
    'choices': CHOICES, 'ranges': RANGES, 'dsp_cycle': DSP_CYCLE,
    'eq_cycle': EQ_CYCLE, 'spectrum_cycle': MODES, 'mode_labels': MODE_LABELS,
    'defaults': asdict(Settings()), 'display_defaults': asdict(DisplaySettings()),
    'eq_curves': {key: [step * 1.5 for step in values] for key, values in PRESET_STEPS.items()},
}, ensure_ascii=False, indent=2), encoding='utf-8')
print(f'Android model exported: {target}')
