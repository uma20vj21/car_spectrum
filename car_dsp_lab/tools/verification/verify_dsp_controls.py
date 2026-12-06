"""Measure authored DSP controls through the shipping native DLL, without playback."""
import json
import tempfile
from pathlib import Path

import numpy as np
from scipy.signal import freqz, oaconvolve

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.sound_presets import PRESETS, Settings
from car_dsp_lab.processing.bass_boost import bass_impulse
from car_dsp_lab.processing.demo_audio import make_demo
from car_dsp_lab.processing.live_filters import snapshot
from car_dsp_lab.processing.live_processor import LiveProcessor
from car_dsp_lab.processing.native_dynamics import Dynamics
from car_dsp_lab.processing.windows_filter_graph import matrix_impulse


def main():
    report = PROJECT_ROOT / 'reports/dsp_controls'
    report.mkdir(parents=True, exist_ok=True)
    rate = 48000
    source = make_demo(4)
    source *= .90 / np.max(abs(source))
    results = {'sample_rate': rate, 'programs': {}, 'compression': {}, 'dbb': {}}
    with tempfile.TemporaryDirectory(dir=report) as directory:
        for i, key in enumerate(PRESETS):
            settings = Settings(preset_key=key, nuance='High', dbb_step=3)
            h, headroom = matrix_impulse(settings, rate)
            linear = np.column_stack([
                oaconvolve(source[:, 0], h[:, 0]) + oaconvolve(source[:, 1], h[:, 2]),
                oaconvolve(source[:, 1], h[:, 1]) + oaconvolve(source[:, 0], h[:, 3])])
            with Dynamics() as dynamics:
                delay = dynamics.effect.initialDelay
                expected = dynamics.process(np.pad(linear, ((0, delay), (0, 0))))[delay:]
            fixture = Path(directory) / 'fixture.bin'
            fixture.write_bytes(snapshot(settings, rate, True, i+1))
            with LiveProcessor() as processor:
                processor.load(fixture)
                processor.process(np.zeros((rate, 2)))
                latency = processor.effect.initialDelay
                x = np.pad(source, ((0, len(linear)-len(source)+latency), (0, 0)))
                actual = processor.process(x)[latency:]
            difference = float(np.max(abs(actual-expected)))
            assert difference < 3e-6, (key, difference)
            assert np.max(abs(actual)) <= .940002
            rms_reduction = float(20*np.log10(np.linalg.norm(actual)/np.linalg.norm(linear)))
            crest_ratio = float((np.max(abs(actual))/np.linalg.norm(actual)) /
                                (np.max(abs(linear))/np.linalg.norm(linear)))
            results['programs'][key] = {
                'headroom_db': float(20*np.log10(headroom)),
                'native_peak': float(np.max(abs(actual))),
                'limiter_rms_change_db': rms_reduction,
                'crest_retained': crest_ratio,
                'native_reference_max_error': difference,
                'reflection_seconds': round(len(h)/rate, 3)}
        for step in range(4):
            levels = {}
            for peak in (.001, .01, .6, 1e-6):
                t = np.arange(rate*2)/rate
                x = np.repeat((peak*np.sin(2*np.pi*1000*t))[:, None], 2, axis=1)
                with Dynamics(compression=step) as dynamics:
                    y = dynamics.process(x)
                    delay = dynamics.effect.initialDelay
                    ratio = np.linalg.norm(y[-rate:])/np.linalg.norm(x[-rate-delay:-delay])
                levels[str(peak)] = float(20*np.log10(ratio))
            results['compression'][step] = levels
        frequencies = [30, 70, 140, 280, 1000]
        for step in (1, 2, 3):
            _, response = freqz(bass_impulse(step, rate), worN=frequencies, fs=rate)
            results['dbb'][step] = dict(zip(frequencies, np.round(abs(response), 5).tolist()))
    (report/'measurements.json').write_text(json.dumps(results, indent=2), 'utf-8')
    print(json.dumps(results, indent=2))


if __name__ == '__main__':
    main()
