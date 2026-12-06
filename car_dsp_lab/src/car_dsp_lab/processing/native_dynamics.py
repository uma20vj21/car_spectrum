"""Use the same native level matcher and peak limiter for file previews/tests."""

from __future__ import annotations

import ctypes as ct

import numpy as np
from car_dsp_lab.common.paths import NATIVE_DLL


class Effect(ct.Structure):
    pass


Dispatcher = ct.CFUNCTYPE(
    ct.c_ssize_t, ct.POINTER(Effect), ct.c_int, ct.c_int, ct.c_ssize_t, ct.c_void_p, ct.c_float
)
FloatPointer = ct.POINTER(ct.c_float)
Processor = ct.CFUNCTYPE(
    None, ct.POINTER(Effect), ct.POINTER(FloatPointer), ct.POINTER(FloatPointer), ct.c_int
)
Setter = ct.CFUNCTYPE(None, ct.POINTER(Effect), ct.c_int, ct.c_float)
Getter = ct.CFUNCTYPE(ct.c_float, ct.POINTER(Effect), ct.c_int)
Effect._fields_ = [
    ("magic", ct.c_int),
    ("dispatcher", Dispatcher),
    ("process", Processor),
    ("setParameter", Setter),
    ("getParameter", Getter),
    ("numPrograms", ct.c_int),
    ("numParams", ct.c_int),
    ("numInputs", ct.c_int),
    ("numOutputs", ct.c_int),
    ("flags", ct.c_int),
    ("reserved1", ct.c_void_p),
    ("reserved2", ct.c_void_p),
    ("initialDelay", ct.c_int),
    ("reserved3", ct.c_int),
    ("reserved4", ct.c_int),
    ("ratio", ct.c_float),
    ("object", ct.c_void_p),
    ("user", ct.c_void_p),
    ("uniqueID", ct.c_int),
    ("version", ct.c_int),
    ("processReplacing", Processor),
]


class Dynamics:
    def __init__(self, rate=48000, compression=0, match=False):
        self.library = ct.CDLL(str(NATIVE_DLL))
        self.library.VSTPluginMain.argtypes = [ct.c_void_p]
        self.library.VSTPluginMain.restype = ct.POINTER(Effect)
        self.pointer = self.library.VSTPluginMain(None)
        if not self.pointer:
            raise MemoryError("DSPモジュールを初期化できませんでした。")
        self.effect = self.pointer.contents
        if self.effect.version != 2600 or self.effect.numInputs != 4:
            self.close()
            raise RuntimeError("DSPモジュールをv2.6に更新してください。")
        if not self.effect.dispatcher(self.pointer, 10, 0, 0, None, rate):
            self.close()
            raise ValueError("DSPモジュールのサンプリング周波数が不正です。")
        self.effect.setParameter(self.pointer, 0, compression / 3)
        self.effect.setParameter(self.pointer, 1, float(match))

    def process(self, samples, block=1024, reference=None):
        if not self.pointer:
            raise RuntimeError("DSPモジュールは終了しています。")
        samples = np.asarray(samples, dtype=np.float32)
        reference = samples if reference is None else np.asarray(reference, dtype=np.float32)
        if (
            samples.ndim != 2
            or samples.shape[1] != 2
            or reference.shape != samples.shape
            or block <= 0
        ):
            raise ValueError("DSPと比較用の入力は同じ長さのステレオ音声にしてください。")
        result = np.empty_like(samples)
        for offset in range(0, len(samples), block):
            source = np.ascontiguousarray(
                np.column_stack(
                    (samples[offset : offset + block], reference[offset : offset + block])
                ).T
            )
            output = np.zeros_like(source)
            inp = (FloatPointer * 4)(*[source[c].ctypes.data_as(FloatPointer) for c in range(4)])
            outp = (FloatPointer * 4)(*[output[c].ctypes.data_as(FloatPointer) for c in range(4)])
            self.effect.processReplacing(self.pointer, inp, outp, source.shape[1])
            result[offset : offset + source.shape[1]] = output[:2].T
        return result

    def close(self):
        if self.pointer:
            self.effect.dispatcher(self.pointer, 1, 0, 0, None, 0)
            self.pointer = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
