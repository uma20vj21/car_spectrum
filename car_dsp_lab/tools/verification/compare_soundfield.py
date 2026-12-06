"""Compare the same synthesized music through the sample and Windows insert.

No music from another application is read or saved by this offline test.
"""

import json
import sys

import numpy as np
from scipy.signal import butter, fftconvolve, sosfilt

from car_dsp_lab.common.paths import report_path
from car_dsp_lab.models.sound_presets import Settings
from car_dsp_lab.processing.demo_audio import make_demo
from car_dsp_lab.processing.file_renderer import render_audio
from car_dsp_lab.processing.native_dynamics import Dynamics
from car_dsp_lab.processing.windows_filter_graph import matrix_impulse


def rms(x):
    return float(np.sqrt(np.mean(np.asarray(x, dtype=np.float64) ** 2)))


def describe(x, reference):
    mid, side = x.mean(axis=1), (x[:, 0] - x[:, 1]) / 2
    return {
        "rms_db_vs_input": float(20 * np.log10(rms(x) / rms(reference))),
        "side_to_mid_db": float(20 * np.log10(max(rms(side), 1e-20) / rms(mid))),
        "peak": float(np.max(np.abs(x))),
    }


def fixtures():
    rate = 48000
    yield "built_in_demo", make_demo(8), rate
    # Persistent, correlated stereo material, rather than isolated demo notes.
    n = rate * 8
    rng = np.random.default_rng(462)
    common = sosfilt(butter(3, 5000, fs=rate, output="sos"), rng.normal(0, 0.10, n))
    stereo = rng.normal(0, 0.025, (n, 2))
    t = np.arange(n) / rate
    source = common[:, None] + stereo
    source[:, 0] += 0.045 * np.sin(2 * np.pi * 261.63 * t)
    source[:, 1] += 0.04 * np.sin(2 * np.pi * 329.63 * t)
    yield "dense_synthetic_stereo", source.astype(np.float32), rate
    yield "dense_stereo_peak_095", (source * 0.95 / np.max(np.abs(source))).astype(np.float32), rate
    yield "compressed_synthetic_stereo", (np.tanh(source * 12) * 0.92).astype(np.float32), rate


def compare(label):
    results = []
    for name, x, rate in fixtures():
        settings = Settings()
        original, sample = render_audio(x, settings, rate)
        h, gain = matrix_impulse(settings, rate)
        padded = np.pad(x, ((0, len(sample) - len(x)), (0, 0)))
        linear = np.column_stack(
            [
                fftconvolve(padded[:, 0], h[:, 0])[: len(padded)]
                + fftconvolve(padded[:, 1], h[:, 2])[: len(padded)],
                fftconvolve(padded[:, 1], h[:, 1])[: len(padded)]
                + fftconvolve(padded[:, 0], h[:, 3])[: len(padded)],
            ]
        ).astype(np.float32)
        p = Dynamics(rate, match=True)
        try:
            output = p.process(linear, reference=padded)
            delay = p.effect.initialDelay
        finally:
            p.close()
        # Exclude the causal gain matcher settling interval and the final tail.
        segment = slice(rate * 2, len(x))
        processed = output[delay:][segment]
        results.append(
            {
                "fixture": name,
                "input": describe(x[segment], x[segment]),
                "sample": describe(sample[segment], x[segment]),
                "windows": describe(processed, x[segment]),
                "dry_gain": gain,
            }
        )
    path = report_path(f"soundfield_comparison_{label}.json")
    path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    compare(sys.argv[1] if len(sys.argv) > 1 else "current")
