"""Compare old/new SFC levels against Bypass through the shipping peak limiter."""
import json
from dataclasses import replace

import numpy as np
from scipy.signal import oaconvolve

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.sound_presets import PRESETS, Settings
from car_dsp_lab.processing.demo_audio import make_demo
from car_dsp_lab.processing.native_dynamics import Dynamics
from car_dsp_lab.processing.windows_filter_graph import matrix_impulse


def render(source, impulse):
    linear = np.column_stack([
        oaconvolve(source[:, 0], impulse[:, 0]) + oaconvolve(source[:, 1], impulse[:, 2]),
        oaconvolve(source[:, 1], impulse[:, 1]) + oaconvolve(source[:, 0], impulse[:, 3]),
    ])
    with Dynamics() as dynamics:
        delay = dynamics.effect.initialDelay
        return dynamics.process(np.pad(linear, ((0, delay), (0, 0))))[delay:]


def main():
    source = make_demo(4)
    source *= .9 / np.max(abs(source))
    reference = np.linalg.norm(source)
    old_levels = {'Low': .45, 'Mid': 1., 'High': 4.}
    new_levels = {'Low': 1., 'Mid': 2.5, 'High': 4.}
    result = {}
    for key in PRESETS:
        if key == 'k_bypass':
            continue
        settings = Settings(preset_key=key)
        dry, _ = matrix_impulse(replace(settings, early_pct=0, late_pct=0, echo_pct=0), 48000)
        result[key] = {}
        for level, multiplier in new_levels.items():
            impulse, _ = matrix_impulse(replace(settings, nuance=level), 48000)
            old = (dry + (impulse-dry) * old_levels[level]/multiplier) * 2**-.5
            before, after = render(source, old), render(source, impulse)
            assert np.isfinite(after).all() and np.max(abs(after)) <= .940002
            result[key][level] = {
                'old_rms_vs_bypass_db': float(20*np.log10(np.linalg.norm(before)/reference)),
                'new_rms_vs_bypass_db': float(20*np.log10(np.linalg.norm(after)/reference)),
                'new_sample_peak': float(np.max(abs(after))),
            }
    target = PROJECT_ROOT / 'reports/ui_revision/audio_balance.json'
    target.write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result['k_hall'], indent=2))


if __name__ == '__main__':
    main()
