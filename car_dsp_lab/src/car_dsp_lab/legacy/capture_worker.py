"""Legacy capture loopback; separate endpoints only."""

import numpy as np
import time
from car_dsp_lab.common.audio_constants import TARGET_RATE


def capture_loopback(session):
    initialized = False
    try:
        import ctypes

        result = ctypes.windll.ole32.CoInitializeEx(None, 0)
        if result not in (0, 1):
            raise OSError(f"Windows音声の初期化に失敗しました: {result:#x}")
        initialized = True
        import soundcard as sc
        import warnings

        source = sc.get_speaker(session.source.id)
        # Destination identity must be known to safely use loopback.
        if session.destination.endpoint_id is None:
            raise RuntimeError(
                "再生先の端点を照合できません。録音入力方式を選ぶか、デバイス名を確認してください。"
            )
        if source.id == session.destination.endpoint_id:
            raise ValueError("同じ音声デバイスには出力できません。")
        loopback = sc.get_microphone(source.id, include_loopback=True)
        if not loopback.isloopback:
            raise RuntimeError("選択したデバイスのループバック入力がありません。")
        previous = time.monotonic()
        # SoundCard can warn about input discontinuity. Count it rather than
        # interpreting the damaged input as a DSP problem.
        with warnings.catch_warnings(record=True) as notices:
            warnings.simplefilter("always")
            with loopback.recorder(
                samplerate=TARGET_RATE, channels=[0, 1], blocksize=4096
            ) as recorder:
                while not session.stop_requested.is_set():
                    data = np.asarray(recorder.record(numframes=1024), dtype=np.float32)
                    now = time.monotonic()
                    session.max_capture_gap_ms = max(
                        session.max_capture_gap_ms, (now - previous) * 1000
                    )
                    previous = now
                    if notices:
                        session.capture_discontinuities += sum(
                            "discontinu" in str(n.message).casefold() for n in notices
                        )
                        notices.clear()
                    if not session.stop_requested.is_set():
                        session._accept_capture(data)
    except Exception as error:
        session._fail(error)
    finally:
        if initialized:
            ctypes.windll.ole32.CoUninitialize()
