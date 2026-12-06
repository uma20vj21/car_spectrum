"""Partitioned stereo FIR convolution for streaming audio."""

import numpy as np
from car_dsp_lab.common.audio_constants import BLOCK


class PartitionedConvolver:
    """Two output FIRs driven by mono input with persistent overlap-add state."""

    def __init__(self, ir: np.ndarray, block: int = BLOCK):
        self.block = block
        partitions = (len(ir) + block - 1) // block
        padded = np.pad(ir, ((0, partitions * block - len(ir)), (0, 0)))
        chunks = padded.reshape(partitions, block, 2)
        self.filters = np.fft.rfft(chunks, n=2 * block, axis=1).astype(np.complex64)
        self.history = np.zeros((partitions, block + 1), dtype=np.complex64)
        self.overlap = np.zeros((block, 2), dtype=np.float32)
        self.head = 0

    def process(self, mono: np.ndarray) -> np.ndarray:
        if mono.shape != (self.block,):
            raise ValueError("畳み込みの入力ブロック長が違います。")
        self.head = (self.head - 1) % len(self.history)
        self.history[self.head] = np.fft.rfft(mono, n=2 * self.block)
        # Ring order starts at the newest block, matching impulse partitions.
        ordered = np.concatenate((self.history[self.head :], self.history[: self.head]))
        spectrum = np.einsum("pf,pfc->fc", ordered, self.filters, optimize=False)
        signal = np.fft.irfft(spectrum, n=2 * self.block, axis=0).astype(np.float32)
        result = signal[: self.block] + self.overlap
        self.overlap = signal[self.block :].copy()
        return result
