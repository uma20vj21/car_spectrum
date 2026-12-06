"""Initialize playback buffers and fade gaps."""

import numpy as np
from car_dsp_lab.audio.frame_buffer import FrameRing


class BufferedOutput:
    """Fill every hardware buffer; fade gaps and resume after prebuffering."""

    def __init__(self, ring: FrameRing, prefill: int):
        self.ring, self.prefill = ring, prefill
        self.waiting = True
        self.last = np.zeros(2, np.float32)
        self.fade = np.linspace(0, 1, 128, dtype=np.float32)
        self.fade_position = 128
        self.gap_position = 128
        self.gap_start = np.zeros(2, np.float32)
        self.underruns = 0
        self.frames = 0

    def render(self, out):
        out.fill(0)
        self.frames += len(out)
        if self.waiting:
            if self.ring.available < max(self.prefill, len(out)):
                n = min(128 - self.gap_position, len(out))
                if n:
                    out[:n] = self.gap_start * (
                        1 - self.fade[self.gap_position : self.gap_position + n, None]
                    )
                    self.gap_position += n
                self.last[:] = out[-1]
                return
            self.waiting = False
            self.fade_position = 0
            self.gap_position = 128
        count = self.ring.take(out)
        n = min(128 - self.fade_position, count)
        if n:
            out[:n] *= self.fade[self.fade_position : self.fade_position + n, None]
            self.fade_position += n
        if count < len(out):
            self.underruns += 1
            n = min(128, len(out) - count)
            self.gap_start[:] = out[count - 1] if count else self.last
            out[count : count + n] = self.gap_start * (1 - self.fade[:n, None])
            self.gap_position = n
            self.waiting = True
        self.last[:] = out[-1]
