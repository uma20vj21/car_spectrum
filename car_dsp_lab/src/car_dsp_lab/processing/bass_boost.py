"""Original bass added to the virtual rear bus (authored Hz/gain values)."""
import numpy as np
from scipy.signal import lfilter

DBB_CORNERS = {1: 70, 2: 140, 3: 280}


def bass_impulse(step: int, rate: int) -> np.ndarray:
    pole = np.exp(-2 * np.pi * DBB_CORNERS[step] / rate)
    unit = np.zeros(max(2048, rate // 5))
    unit[0] = 1
    return lfilter([1 - pole], [1, -pole], unit) * 0.20
