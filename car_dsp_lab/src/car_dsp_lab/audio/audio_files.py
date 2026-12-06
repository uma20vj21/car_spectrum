"""Inspect, decode and export local audio files."""

import numpy as np
from car_dsp_lab.common.audio_constants import TARGET_RATE
from car_dsp_lab.processing.demo_audio import make_demo
from car_dsp_lab.processing.audio_formats import to_stereo_48k


def source_info(path: str) -> tuple[float, int, int]:
    import soundfile as sf

    info = sf.info(path)
    if info.channels not in (1, 2):
        raise ValueError("モノラルまたはステレオのファイルを選んでください。")
    return info.duration, info.samplerate, info.channels


def read_source(path: str | None, start_s: float = 0, duration_s: float | None = 15) -> np.ndarray:
    if path is None:
        demo = make_demo()
        begin = int(start_s * TARGET_RATE)
        end = None if duration_s is None else begin + int(duration_s * TARGET_RATE)
        return demo[begin:end].copy()
    import soundfile as sf

    with sf.SoundFile(path) as file:
        if file.channels not in (1, 2):
            raise ValueError("モノラルまたはステレオのファイルを選んでください。")
        file.seek(min(file.frames, int(start_s * file.samplerate)))
        count = -1 if duration_s is None else int(duration_s * file.samplerate)
        source = file.read(count, dtype="float32", always_2d=True)
        if not len(source):
            raise ValueError("この位置には再生する音がありません。")
        rate = file.samplerate
    return to_stereo_48k(source, rate)


def write_wav(path: str, samples: np.ndarray) -> None:
    import soundfile as sf

    sf.write(path, samples, TARGET_RATE, subtype="PCM_24")
