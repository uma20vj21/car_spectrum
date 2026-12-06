"""Read output level only while the official radio player is manually tested.

No playback, endpoint changes, microphone capture or audio files are performed.
"""
import argparse
import json
import time

import numpy as np

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.windows.spectrum_monitor import SpectrumMonitor


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('phase')
    args = parser.parse_args()
    monitor = SpectrumMonitor()
    monitor.start()
    peaks, rms = [], []
    previous = 0.0
    try:
        end = time.monotonic() + 5
        while time.monotonic() < end:
            stamp = monitor.last_capture_time
            block = monitor.last_block
            if stamp != previous and block is not None:
                previous = stamp
                peaks.append(float(np.max(abs(block))))
                rms.append(float(np.sqrt(np.mean(block.astype(np.float64) ** 2))))
            time.sleep(.02)
        result = {'blocks': len(peaks), 'peak': max(peaks, default=0),
                  'rms_mean': float(np.mean(rms)) if rms else 0,
                  'endpoint': monitor.endpoint.name if monitor.endpoint else None,
                  'error': monitor.monitor_error, 'audio_saved': False,
                  'physical_listening': False}
    finally:
        monitor.stop()
    path = PROJECT_ROOT / 'reports/radio_text/live_output.json'
    data = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    data[args.phase] = result
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps({args.phase: result}, ensure_ascii=False))


if __name__ == '__main__':
    main()
