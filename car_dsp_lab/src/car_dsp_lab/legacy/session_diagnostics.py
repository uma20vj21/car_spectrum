"""Legacy capture session diagnostics helper."""

import time
from dataclasses import asdict
from car_dsp_lab.common.audio_constants import TARGET_RATE, BLOCK


def collect_diagnostics(self):
    return {
        "version": "2.1-buffered",
        "sample_rate": TARGET_RATE,
        "dsp_block": BLOCK,
        "source": asdict(self.source),
        "destination": asdict(self.destination),
        "settings": asdict(self.settings),
        "effect_enabled": bool(self.compare.target),
        "elapsed_seconds": round(time.monotonic() - self.started_at, 2) if self.started_at else 0,
        "capture_frames": self.capture_frames,
        "processed_frames": self.processed_frames,
        "output_frames": self.frames_played,
        "raw_buffer_frames": self.raw.available,
        "ready_buffer_frames": self.ready.available,
        "capture_dropped_frames": self.raw.dropped,
        "clock_target_frames": self.clock.target,
        "clock_buffer_frames": self.raw.available + self.ready.available,
        "output_buffer_dropped_frames": self.ready.dropped,
        "buffer_underruns": self.renderer.underruns,
        "wasapi_output_underflows": self.output_underflows,
        "wasapi_input_overflows": self.input_overflows,
        "capture_discontinuities": self.capture_discontinuities,
        "clock_correction_ppm": round((self.clock.ratio - 1) * 1e6, 1),
        "limiter_reduction_db": round(self.limiter.last_reduction_db, 3),
        "max_callback_frames": self.max_callback_frames,
        "max_process_ms": round(self.max_process_ms, 3),
        "max_capture_gap_ms": round(self.max_capture_gap_ms, 3),
        "max_input_peak": round(self.max_input_peak, 6),
        "current_input_peak": round(self.current_input_peak, 6),
        "input_signal_present": bool(
            self.last_signal_at is not None and time.monotonic() - self.last_signal_at < 2
        ),
        "max_output_peak": round(self.max_output_peak, 6),
        "max_limiter_reduction_db": round(self.max_limiter_reduction_db, 3),
        "output_latency_seconds": self.output_latency,
        "error": self.failure,
        "audio_recorded": False,
        "runtime_versions": self.runtime_versions,
    }
