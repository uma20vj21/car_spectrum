"""Read a playback meter independently of the system DSP insert."""

import logging
import time

import numpy as np

LOGGER = logging.getLogger(__name__)


class OutputMonitor:
    def __init__(self, soundcard, session):
        self.soundcard = soundcard
        self.session = session
        self.recorder = None

    def close(self):
        recorder, self.recorder = self.recorder, None
        self.session.last_block = None
        self.session.current_peak = 0
        self.session.last_capture_time = 0.0
        on_block = getattr(self.session, "on_block", None)
        if on_block is not None:
            on_block(None)
        if recorder is not None:
            try:
                recorder.__exit__(None, None, None)
            except Exception:
                LOGGER.exception("Playback meter cleanup failed")

    def read(self):
        session = self.session
        try:
            if self.recorder is None:
                mic = self.soundcard.get_microphone(id=session.endpoint.id, include_loopback=True)
                # SoundCard's Windows backend has a known single-channel issue.
                # Capture the render loopback in stereo, even for HFP mono;
                # Windows shared mode performs the required channel conversion.
                candidate = mic.recorder(
                    samplerate=getattr(session, "capture_rate", None) or session.endpoint.rate,
                    channels=[0, 1],
                    blocksize=2048,
                )
                try:
                    candidate.__enter__()
                except Exception:
                    try:
                        candidate.__exit__(None, None, None)
                    except Exception:
                        LOGGER.debug("Partially opened playback meter cleanup failed", exc_info=True)
                    raise
                self.recorder = candidate
            data = np.asarray(self.recorder.record(numframes=2048), dtype=np.float32)
            session.last_block = data
            session.last_capture_time = time.monotonic()
            session.current_peak = float(np.max(np.abs(data))) if len(data) else 0
            session.frames_played += len(data)
            session.monitor_error = None
            on_block = getattr(session, "on_block", None)
            if on_block is not None:
                on_block(data)
        except Exception as error:
            if session.monitor_error != str(error):
                LOGGER.warning("Playback meter unavailable: %s", error, exc_info=True)
            session.monitor_error = str(error)
            self.close()
            session.stop_requested.wait(0.1)
