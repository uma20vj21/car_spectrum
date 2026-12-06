"""Validate installed dependencies without initializing SoundCard's COM state."""

from importlib.metadata import version

import numpy
import scipy
import soundfile
import sounddevice

version("SoundCard")

version("car-dsp-lab")
import car_dsp_lab
