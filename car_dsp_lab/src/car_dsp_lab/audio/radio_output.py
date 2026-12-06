"""Shared-mode playback follows the Windows default endpoint and its DSP."""

import time

import numpy as np

from car_dsp_lab.audio.radio_buffer import RadioBuffer
from car_dsp_lab.audio.radio_stream import RadioError


class RadioOutput:
    def __init__(self, normalize=True):
        self.buffer = RadioBuffer()
        self.leveler = None
        if normalize:
            from car_dsp_lab.audio.radio_level import RadioLeveler

            self.leveler = RadioLeveler()
        self.cancel = None
        self.device_underruns = 0
        self.callback_error = None

    def __enter__(self):
        import sounddevice as sd

        from car_dsp_lab.audio.playback_devices import available_outputs
        from car_dsp_lab.windows.default_device import default_endpoint

        self.endpoint = default_endpoint()
        self.checked = time.monotonic()
        self.mono = self.endpoint.channels == 1
        destination = next((d for d in available_outputs()
                            if d.endpoint_id == self.endpoint.id), None)
        if destination is None:
            # The previous radio stream is already closed by the single worker.
            # Refresh PortAudio's cached list for a newly connected USB device.
            sd._terminate()
            sd._initialize()
            destination = next((d for d in available_outputs()
                                if d.endpoint_id == self.endpoint.id), None)
        if destination is None:
            raise RadioError("既定の音声出力が見つかりません。アプリを再起動してください。")

        def callback(out, frames, timing, status):
            if status.output_underflow:
                self.device_underruns += 1
            if self.cancel is not None and self.cancel.is_set():
                out.fill(0)
                raise sd.CallbackStop
            try:
                if self.mono:
                    stereo = np.empty((frames, 2), np.float32)
                    self.buffer.pull(stereo)
                    out[:, 0] = stereo.mean(axis=1)
                else:
                    self.buffer.pull(out)
            except Exception as error:  # noqa: BLE001 -- never return uninitialized audio
                out.fill(0)
                self.callback_error = type(error).__name__
                raise sd.CallbackAbort from None

        # PortAudio owns frame counts. Never release a larger WASAPI buffer than
        # the PCM supplied, as SoundCard's Windows play() can do for short writes.
        self.player = sd.OutputStream(
            samplerate=48000, device=destination.id, channels=1 if self.mono else 2,
            dtype="float32", blocksize=0, latency=0.15, callback=callback,
            extra_settings=sd.WasapiSettings(auto_convert=True),
        )
        try:
            self.player.start()
        except Exception:
            self.player.close()
            raise
        return self

    def play(self, data):
        if self.callback_error or not self.player.active:
            if self.cancel is not None and self.cancel.is_set():
                return
            raise RadioError("ラジオの音声出力が停止しました。再接続します。")
        if time.monotonic() - self.checked > 1:
            from car_dsp_lab.windows.default_device import default_endpoint

            self.checked = time.monotonic()
            if default_endpoint().id != self.endpoint.id:
                raise RadioError("出力機器が切り替わりました。再接続します。")
        if self.leveler is not None:
            data = self.leveler.process(data)
        self.buffer.push(data, self.cancel)

    def state(self):
        return {**self.buffer.state(), "device_underruns": self.device_underruns,
                **(self.leveler.state() if self.leveler is not None else {})}

    def __exit__(self, *args):
        self.buffer.close()
        try:
            self.player.abort()
        finally:
            self.player.close()
