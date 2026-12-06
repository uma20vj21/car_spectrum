"""Play previews and swap their sound field without restarting position."""

import threading
import numpy as np
from car_dsp_lab.common.audio_constants import TARGET_RATE
from car_dsp_lab.processing.crossfade import Crossfade


class Player:
    def __init__(self):
        self.stream = None
        self.buffers = (None, None)
        self.previous_buffers = None
        self.buffer_fade = None
        self.position = 0
        self.compare = Crossfade()
        self.pending_buffers = None
        self.pending_lock = threading.Lock()

    @property
    def original(self):
        return self.buffers[0]

    @property
    def effect(self):
        return self.buffers[1]

    @property
    def use_effect(self):
        return bool(self.compare.target)

    @use_effect.setter
    def use_effect(self, enabled):
        self.compare.set_wet(enabled)

    @property
    def playing(self) -> bool:
        return self.stream is not None and self.stream.active

    def play(self, original: np.ndarray, effect: np.ndarray, use_effect: bool) -> None:
        import sounddevice as sd

        self.stop()
        if len(original) != len(effect):
            raise ValueError("比較する音声の長さが一致しません。")
        self.buffers = (original, effect)
        self.previous_buffers = None
        self.buffer_fade = None
        self.pending_buffers = None
        self.position, self.compare = 0, Crossfade(use_effect)

        def callback(outdata, frames, time_info, status):
            outdata.fill(0)
            data, finished = self.pull(frames)
            outdata[:] = data.mean(axis=1, keepdims=True) if outdata.shape[1] == 1 else data
            if finished:
                raise sd.CallbackStop

        from car_dsp_lab.windows.default_device import default_endpoint
        from car_dsp_lab.audio.playback_devices import available_outputs

        endpoint = default_endpoint()
        destination = next((d for d in available_outputs() if d.endpoint_id == endpoint.id), None)
        if destination is None:
            # PortAudio's device list is cached. Refresh only with no local stream.
            sd._terminate()
            sd._initialize()
            destination = next(
                (d for d in available_outputs() if d.endpoint_id == endpoint.id), None
            )
        if destination is None:
            raise RuntimeError("Windowsの既定出力を開けませんでした。")
        channels = min(2, getattr(destination, "channels", 2))
        self.stream = sd.OutputStream(
            device=destination.id,
            samplerate=TARGET_RATE,
            channels=channels,
            dtype="float32",
            blocksize=1024,
            callback=callback,
            extra_settings=sd.WasapiSettings(auto_convert=True),
        )
        self.stream.start()

    def replace_buffers(self, original: np.ndarray, effect: np.ndarray) -> None:
        """Keep the sample position and crossfade when a new preview is ready."""
        if len(original) != len(effect):
            raise ValueError("比較する音声の長さが一致しません。")
        if self.playing and self.original is not None:
            # The audio thread owns all fade state. Queue one atomic buffer pair.
            with self.pending_lock:
                self.pending_buffers = (original, effect)
        else:
            self.buffers = (original, effect)

    @staticmethod
    def _slice(buffers, start, frames):
        dry, wet = buffers
        out_dry = np.zeros((frames, 2), dtype=np.float32)
        out_wet = np.zeros_like(out_dry)
        end = min(start + frames, len(dry))
        if start < end:
            out_dry[: end - start] = dry[start:end]
            out_wet[: end - start] = wet[start:end]
        return out_dry, out_wet

    def pull(self, frames: int) -> tuple[np.ndarray, bool]:
        """Render frames without hardware, making continuous playback testable."""
        if self.previous_buffers is None:
            with self.pending_lock:
                pending, self.pending_buffers = self.pending_buffers, None
            if pending is not None:
                self.previous_buffers = self.buffers
                self.buffers = pending
                self.buffer_fade = Crossfade(False, frames=2400)
                self.buffer_fade.set_wet(True)
        start = self.position
        dry, wet = self._slice(self.buffers, start, frames)
        result = self.compare.mix(dry, wet)
        if self.previous_buffers is not None:
            old_dry, old_wet = self._slice(self.previous_buffers, start, frames)
            gains = self.compare.last_gains[:, None]
            old = old_dry * (1 - gains) + old_wet * gains
            result = self.buffer_fade.mix(old, result)
            if self.buffer_fade.amount == 1:
                self.previous_buffers = None
                self.buffer_fade = None
        self.position += frames
        return result, self.position >= len(self.original)

    def stop(self) -> None:
        if self.stream is not None:
            try:
                self.stream.stop()
            finally:
                self.stream.close()
                self.stream = None
