"""Match independent capture/playback clocks without dropping blocks."""

import numpy as np
from car_dsp_lab.audio.frame_buffer import FrameRing


class ClockMatcher:
    """Continuous fractional resampling for independent device clocks.

    A 16-tap windowed-sinc phase table avoids dropping/repeating complete blocks.
    The queue controller only moves the rate gradually (maximum +/- 0.5%).
    """

    def __init__(self, block: int, target: int, control_frames: int | None = None):
        self.block, self.target = block, target
        self.control_frames = target if control_frames is None else control_frames
        self.ratio = 1.0
        self.integral = 0.0
        self.filtered_error = 0.0
        self.phase = 0.0
        self.offsets = np.arange(-7, 9)
        phases = np.arange(1024) / 1024
        distance = self.offsets[None, :] - phases[:, None]
        kernel = np.sinc(distance) * np.hamming(16)[None, :]
        self.kernel = (kernel / kernel.sum(axis=1, keepdims=True)).astype(np.float32)
        self.history = np.zeros((8, 2), np.float32)
        self.scratch = np.zeros((int(block * 1.01) + 32, 2), np.float32)

    def pull(self, ring: FrameRing, buffered_frames: int = 0):
        # Include already processed audio when capture and DSP run separately.
        # Moving PCM between FIFOs must not look like device clock drift.
        error = (ring.available + buffered_frames - self.target) / max(self.control_frames, 1)
        # Capture packets and output callbacks arrive in bursts. Suppress those
        # fluctuations before deciding that the hardware clocks differ.
        next_error = self.filtered_error + 0.01 * (error - self.filtered_error)
        # PI tuning is near critical damping at a 4096-frame reserve. A weak
        # proportional-only controller drifted toward empty with a slow source.
        next_integral = float(np.clip(self.integral + next_error * 0.000002, -0.005, 0.005))
        wanted = 1 + np.clip(next_error * 0.008 + next_integral, -0.005, 0.005)
        # Normal packet jitter must not modulate pitch or the reverb tail. A
        # larger rate slew is reserved for a genuinely depleted/excess queue.
        slew = 0.00001 if abs(next_error) > 0.5 else 0.000001
        next_ratio = self.ratio + np.clip(wanted - self.ratio, -slew, slew)
        positions = self.phase + np.arange(self.block) * next_ratio
        consumed = int(self.phase + self.block * next_ratio)
        need = max(consumed, int(positions[-1]) + 9)
        if ring.available < need:
            return None
        self.ratio = float(next_ratio)
        self.integral = next_integral
        self.filtered_error = next_error
        ring.peek(self.scratch[:need])
        joined = np.concatenate((self.history, self.scratch[:need]))
        integer = positions.astype(np.int64)
        fractional = positions - integer
        coefficients = self.kernel[np.minimum((fractional * 1024).astype(int), 1023)]
        indices = integer[:, None] + 8 + self.offsets[None, :]
        result = np.einsum("nt,ntc->nc", coefficients, joined[indices], optimize=False)
        self.history[:] = joined[consumed : consumed + 8]
        ring.read += consumed
        self.phase = float(self.phase + self.block * self.ratio - consumed)
        return result.astype(np.float32)
