"""Map Windows audio devices to stable endpoint identities."""

import sys
from car_dsp_lab.models.audio_devices import OutputDevice, AudioSource


def _windows():
    if sys.platform != "win32":
        raise RuntimeError("PC音声モードはWindows 10/11専用です。")


def _name(name):
    return " ".join(name.casefold().split())


def _wasapi_devices():
    _windows()
    import sounddevice as sd

    apis = sd.query_hostapis()
    return [
        (i, d)
        for i, d in enumerate(sd.query_devices())
        if "wasapi" in apis[d["hostapi"]]["name"].casefold()
    ]


def available_outputs() -> list[OutputDevice]:
    _windows()
    import soundcard as sc

    devices = _wasapi_devices()
    endpoints = list(sc.all_speakers())
    result = []
    for index, d in devices:
        if d["max_output_channels"] < 1:
            continue
        matches = [s.id for s in endpoints if _name(s.name) == _name(d["name"])]
        # Never guess endpoint identity from a partial/truncated name.
        result.append(
            OutputDevice(
                index,
                d["name"],
                d["max_output_channels"],
                matches[0] if len(matches) == 1 else None,
            )
        )
    return result


def available_sources() -> list[AudioSource]:
    _windows()
    import soundcard as sc

    result = []
    for speaker in sc.all_speakers():
        channels = speaker.channels if isinstance(speaker.channels, int) else len(speaker.channels)
        if channels >= 2:
            result.append(AudioSource(speaker.id, speaker.name, "loopback", channels, speaker.id))
    for index, d in _wasapi_devices():
        if d["max_input_channels"] >= 2:
            result.append(AudioSource(index, d["name"], "input", d["max_input_channels"]))
    return result
