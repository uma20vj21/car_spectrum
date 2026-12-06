"""Read the default playback endpoint even while PC DSP is disabled."""

import ctypes
import logging
import threading
import time

from car_dsp_lab.windows.default_device import default_endpoint
from car_dsp_lab.windows.output_monitor import OutputMonitor

LOGGER = logging.getLogger(__name__)


class SpectrumMonitor:
    def __init__(self, *, on_block=None, capture_rate=None):
        self.on_block = on_block
        self.capture_rate = capture_rate
        self.stop_requested = threading.Event()
        self.paused = threading.Event()
        self.endpoint = None
        self.last_block = None
        self.last_capture_time = 0.0
        self.current_peak = 0.0
        self.frames_played = 0
        self.monitor_error = None
        self.thread = None

    def start(self):
        self.thread = threading.Thread(target=self._run, name="spectrum-loopback", daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_requested.set()
        if self.thread:
            self.thread.join(timeout=2)

    def _run(self):
        monitor = None
        initialized = False
        try:
            import soundcard as sc

            ole32 = ctypes.WinDLL("ole32")
            ole32.CoInitializeEx.restype = ctypes.c_long
            result = ole32.CoInitializeEx(None, 0)
            if result not in (0, 1):
                raise RuntimeError("出力監視の初期化に失敗しました。")
            initialized = True
            monitor = OutputMonitor(sc, self)
            checked = 0.0
            while not self.stop_requested.is_set():
                if self.paused.is_set():
                    if monitor.recorder is not None:
                        monitor.close()
                    self.stop_requested.wait(0.1)
                    continue
                if time.monotonic() - checked > 0.5:
                    checked = time.monotonic()
                    try:
                        endpoint = default_endpoint()
                        if self.endpoint != endpoint:
                            monitor.close()
                            self.endpoint = endpoint
                    except (OSError, RuntimeError) as error:
                        self.monitor_error = str(error)
                        monitor.close()
                        self.endpoint = None
                if self.endpoint is not None:
                    monitor.read()
                else:
                    self.stop_requested.wait(0.1)
        except Exception as error:
            self.monitor_error = str(error)
            LOGGER.exception("Spectrum capture failed")
        finally:
            if monitor is not None:
                monitor.close()
            if initialized:
                ole32.CoUninitialize()
