"""Offline access to the production live VST (validation tools only)."""

import _ctypes
import ctypes as ct

import numpy as np

from car_dsp_lab.common.paths import LIVE_DLL
from car_dsp_lab.processing.native_dynamics import Effect, FloatPointer


class LiveProcessor:
    def __init__(self, rate=48000, library=LIVE_DLL):
        self.library = ct.CDLL(str(library))
        self.library.VSTPluginMain.argtypes = [ct.c_void_p]
        self.library.VSTPluginMain.restype = ct.POINTER(Effect)
        self.library.CDLLoad.argtypes = [ct.POINTER(Effect), ct.c_wchar_p]
        self.library.CDLGeneration.argtypes = [ct.POINTER(Effect)]
        self.library.CDLGeneration.restype = ct.c_uint
        self.library.CDLBeep.argtypes = [ct.POINTER(Effect)]
        self.library.CDLBeep.restype = None
        self.pointer = self.library.VSTPluginMain(None)
        if not self.pointer:
            raise MemoryError("音声DSPを初期化できません。")
        self.effect = self.pointer.contents
        if not self.effect.dispatcher(self.pointer, 10, 0, 0, None, rate):
            self.close()
            raise ValueError("サンプリング周波数が不正です。")

    @property
    def generation(self):
        return self.library.CDLGeneration(self.pointer)

    def load(self, path):
        return bool(self.library.CDLLoad(self.pointer, str(path)))

    def beep(self):
        self.library.CDLBeep(self.pointer)

    def process(self, samples, block=480):
        x = np.asarray(samples, dtype=np.float32)
        if x.ndim != 2 or x.shape[1] != 2 or block <= 0:
            raise ValueError("ステレオ音声と正のブロック長が必要です。")
        y = np.empty_like(x)
        for offset in range(0, len(x), block):
            source = np.ascontiguousarray(x[offset : offset + block].T)
            output = np.empty_like(source)
            inp = (FloatPointer * 2)(*[c.ctypes.data_as(FloatPointer) for c in source])
            out = (FloatPointer * 2)(*[c.ctypes.data_as(FloatPointer) for c in output])
            self.effect.processReplacing(self.pointer, inp, out, source.shape[1])
            y[offset : offset + source.shape[1]] = output.T
        return y

    def close(self):
        if self.pointer:
            self.effect.dispatcher(self.pointer, 1, 0, 0, None, 0)
            self.pointer = None
            _ctypes.FreeLibrary(self.library._handle)
            self.library = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
