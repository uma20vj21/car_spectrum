"""Reproduce the old frame-count defect and measure the replacement output.

The reference is a quiet generated 997 Hz tone. Neither radio nor microphone
audio is stored. The real Windows loopback is reduced to numeric statistics.
"""

import json
import threading
import time
from unittest.mock import patch

import numpy as np

from car_dsp_lab.audio.radio_output import RadioOutput
from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.windows.spectrum_monitor import SpectrumMonitor


def old_overrelease():
    import soundcard.mediafoundation as mf

    player = mf._Player.__new__(mf._Player)
    player.channelmap = [0, 1]
    released, copied = [], []
    player._render_available_frames = lambda: 1056
    player._render_buffer = lambda count: [None]
    player._render_release = released.append
    with patch.object(mf._ffi, "memmove", side_effect=lambda dst, data, n: copied.append(n)):
        player.play(np.zeros((1024, 2), np.float32))
    return {"written": sum(copied) // 8, "released": sum(released),
            "unwritten_frames": sum(released) - sum(copied) // 8}


def main():
    monitor = SpectrumMonitor()
    monitor.start()
    frequency = 997
    t = np.arange(4 * 48000) / 48000
    tone = np.tile((0.01 * np.sin(2 * np.pi * frequency * t))[:, None], (1, 2)).astype("float32")
    reference = np.column_stack((np.sin(2 * np.pi * frequency * np.arange(2048) / 48000),
                                 np.cos(2 * np.pi * frequency * np.arange(2048) / 48000),
                                 np.ones(2048)))
    snrs, peaks = [], []
    prior = 0
    result = {"old_defect": old_overrelease(), "audio_saved": False}
    try:
        with RadioOutput() as output:
            # Fill asynchronously so the main thread continuously samples the meter.
            def feed():
                for i in range(0, len(tone), 1024):
                    output.play(tone[i:i + 1024])
            thread = threading.Thread(target=feed)
            thread.start()
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                stamp, block = monitor.last_capture_time, monitor.last_block
                if stamp != prior and block is not None and len(block) == 2048:
                    prior = stamp
                    y = block[:, 0].astype(float)
                    peaks.append(float(abs(y).max()))
                    rms = float(np.sqrt(np.mean(y * y)))
                    if rms > 0.00001:
                        fitted = reference @ np.linalg.lstsq(reference, y, rcond=None)[0]
                        residual = float(np.sqrt(np.mean((y - fitted) ** 2)))
                        snrs.append(float(20 * np.log10(rms / max(1e-15, residual))))
                time.sleep(0.005)
            thread.join(1)
            result.update(output.state())
        stable = snrs[4:-4]
        result.update(endpoint=monitor.endpoint.name if monitor.endpoint else None,
                      signal_blocks=len(snrs), stable_blocks=len(stable),
                      median_snr_db=float(np.median(stable)) if stable else None,
                      lowest_snr_db=min(stable, default=None), peak=max(peaks, default=0),
                      monitor_error=monitor.monitor_error,
                      note="Only generated reference tone; no listening claim")
    finally:
        monitor.stop()
    path = PROJECT_ROOT / "reports/native_radio/noise_check.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if (result.get("median_snr_db") or 0) > 60 else 1


if __name__ == "__main__":
    raise SystemExit(main())
