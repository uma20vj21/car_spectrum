"""Validate an authorized local audio fixture; never save its audio.

Usage: python tools/verification/validate_audio.py path/to/fixture.wav --report quality.json
Numerical validation does not verify a user's physical Windows playback device.
"""

import argparse
import json
import time

import numpy as np

from car_dsp_lab.audio.audio_files import read_source
from car_dsp_lab.common.audio_constants import TARGET_RATE
from car_dsp_lab.common.audio_constants import BLOCK
from car_dsp_lab.processing.crossfade import Crossfade
from car_dsp_lab.processing.streaming_processor import StreamingDSP
from car_dsp_lab.audio.peak_limiter import LookaheadLimiter
from car_dsp_lab.models.sound_presets import Settings
from car_dsp_lab.common.paths import requested_report_path


def validate(source):
    n = len(source)
    source = np.pad(source, ((0, (-n) % BLOCK), (0, 0)))
    peak = float(np.max(abs(source)))
    fixtures = [("recorded_level", source)]
    if peak > 1e-6:
        fixtures.append(("stress_peak_0.95", source * (0.95 / peak)))
    cases = [
        Settings(preset_key="k_bypass"),
        Settings(preset_key="p_studio"),
        Settings(preset_key="k_hall", nuance="High"),
        Settings(preset_key="k_stadium", nuance="High"),
        Settings(
            preset_key="k_church",
            nuance="High",
            room="Large",
            bass_db=6,
            treble_db=6,
            early_pct=200,
            late_pct=200,
            echo_pct=200,
            rear_pct=200,
        ),
    ]
    results = []
    for label, audio in fixtures:
        for settings in cases:
            processor = StreamingDSP(settings)
            limiter = LookaheadLimiter(BLOCK, TARGET_RATE)
            fade = Crossfade(True)
            times, chunks = [], []
            for i in range(0, len(audio), BLOCK):
                # Switch continuously every five seconds, without resetting FIR.
                fade.set_wet((i // (5 * TARGET_RATE)) % 2 == 0)
                begin = time.perf_counter()
                dry, wet = processor.process(audio[i : i + BLOCK])
                out = limiter.process(fade.mix(dry, wet))
                times.append((time.perf_counter() - begin) * 1000)
                chunks.append(out)
            output = np.concatenate(chunks)
            output_peak = float(np.max(abs(output)))
            finite = bool(np.isfinite(output).all())
            assert finite and output_peak <= 0.940001
            # Source ends in silence: the finite FIR/limiter must settle to zero.
            for _ in range(600):
                dry, wet = processor.process(np.zeros((BLOCK, 2), np.float32))
                tail = limiter.process(wet)
            tail_peak = float(np.max(abs(tail)))
            assert tail_peak < 1e-6
            results.append(
                {
                    "fixture": label,
                    "preset": settings.preset_key,
                    "finite": finite,
                    "output_peak": round(output_peak, 6),
                    "samples_over_ceiling": int(np.count_nonzero(abs(output) > 0.940001)),
                    "mean_process_ms": round(float(np.mean(times)), 3),
                    "p99_process_ms": round(float(np.percentile(times, 99)), 3),
                    "max_process_ms": round(max(times), 3),
                    "settled_tail_peak": tail_peak,
                }
            )
    return {
        "source_seconds": round(n / TARGET_RATE, 3),
        "source_peak": round(peak, 6),
        "audio_saved": False,
        "physical_playback_verified": False,
        "block_deadline_ms": BLOCK / TARGET_RATE * 1000,
        "cases": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio")
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    audio = read_source(args.audio, duration_s=None)
    report = validate(audio)
    requested_report_path(args.report).write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
