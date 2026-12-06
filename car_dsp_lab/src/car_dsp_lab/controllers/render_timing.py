"""Pace the prototype at 60Hz and record bounded, audio-free render diagnostics."""

import json
import logging
import time
from collections import Counter

import numpy as np

from car_dsp_lab.common.atomic_files import atomic_write
from car_dsp_lab.common.paths import PROJECT_ROOT

LOGGER = logging.getLogger(__name__)


class RenderTiming:
    """Separate actual frame intervals from work time and OS/frame-limit waits."""

    def __init__(self):
        """Start a fresh 20-second measurement after two seconds of warm-up."""
        self.started = self.deadline = time.perf_counter()
        self.previous = self.started
        self.samples = []
        self.identities = Counter()
        self.window_started = None

    def finish(self, work_started, size, label):
        """Wait for the next deadline and persist one completed diagnostic window."""
        worked = time.perf_counter() - work_started
        self.deadline += 1 / 60
        remaining = self.deadline - time.perf_counter()
        if remaining > 0:
            time.sleep(remaining)
        elif remaining < -1 / 60:
            self.deadline = time.perf_counter()
        now = time.perf_counter()
        interval, self.previous = now - self.previous, now
        if now - self.started < 2:
            return
        if self.window_started is None:
            self.window_started = now - interval
        self.samples.append((worked, interval))
        self.identities[f"{size[0]}x{size[1]} {label}"] += 1
        duration = now - self.window_started
        if duration < 20:
            return
        values = np.asarray(self.samples) * 1000
        result = {
            "duration_s": duration,
            "frames": len(values),
            "fps": len(values) / duration,
            "work_mean_ms": float(values[:, 0].mean()),
            "work_p95_ms": float(np.percentile(values[:, 0], 95)),
            "interval_p95_ms": float(np.percentile(values[:, 1], 95)),
            "interval_max_ms": float(values[:, 1].max()),
            "over_25ms": int(np.count_nonzero(values[:, 1] > 25)),
            "viewports_modes": dict(self.identities),
            "pcm_saved": False,
        }
        try:
            atomic_write(
                PROJECT_ROOT / "logs/reference_9000_performance.json",
                json.dumps(result, indent=2).encode("utf-8"),
            )
        except OSError:
            LOGGER.warning("Render diagnostics could not be saved", exc_info=True)
        LOGGER.info(
            "9000MJ rendering %.2f fps; work p95=%.2fms; late=%s/%s",
            result["fps"],
            result["work_p95_ms"],
            result["over_25ms"],
            len(values),
        )
        self.samples.clear()
        self.identities.clear()
        self.window_started = None
