"""Strict WAV input and mixer playback for the independent reference display."""

import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

RATE = 48000
MODES = {"tone_100": 100, "tone_1000": 1000, "tone_8000": 8000}


@dataclass(frozen=True)
class ReferenceClip:
    samples: np.ndarray
    label: str
    loop: bool = False

    def window(self, end, size):
        """Causal, zero-padded window at an absolute PCM frame; positive offset delays it."""
        positions = np.arange(end - size, end)
        out = np.zeros((size, self.samples.shape[1]), np.float32)
        valid = positions >= 0
        if not self.loop:
            valid &= positions < len(self.samples)
        out[valid] = self.samples[positions[valid] % len(self.samples)]
        # The mixer applies the same 5 ms startup fade to the audible stream.
        out *= np.clip(positions / (RATE * 0.005), 0, 1)[:, None]
        if not self.loop:
            out *= np.clip((len(self.samples) - 1 - positions) / (RATE * 0.005), 0, 1)[:, None]
        return out


def tone(mode):
    frequency = MODES[mode]
    # Integral cycles: the repeating one-second buffer has no seam or periodic fade.
    x = 0.5 * np.sin(2 * np.pi * frequency * np.arange(RATE) / RATE)
    return ReferenceClip(x.astype(np.float32)[:, None], f"{frequency:g} Hz", True)


def read_wav(path):
    path = Path(path)
    try:
        with wave.open(str(path), "rb") as wav:
            if (
                wav.getframerate() != RATE
                or wav.getsampwidth() != 2
                or wav.getnchannels() not in (1, 2)
                or wav.getcomptype() != "NONE"
            ):
                raise ValueError("対応WAVは48 kHz・16 bit PCM・モノラル／ステレオです。")
            channels, frames = wav.getnchannels(), wav.getnframes()
            data = wav.readframes(frames)
            if not frames or len(data) != frames * channels * 2:
                raise ValueError("WAVが空か、PCMデータが途中で切れています。")
        pcm = np.frombuffer(data, dtype="<i2").astype(np.float32).reshape(-1, channels) / 32768.0
        return ReferenceClip(pcm, path.name)
    except (OSError, EOFError, wave.Error) as error:
        raise ValueError(f"WAVを読み込めません: {path.name} / {error}") from error


class ReferenceOutput:
    def __init__(self, no_audio=False, volume=1.0):
        self.no_audio = no_audio
        if not np.isfinite(volume) or not 0 <= volume <= 1:
            raise ValueError("再生倍率は0〜1です。")
        self.volume = volume
        self.channel = None
        self.sound = None
        self.channel_index = 0

    def play(self, clip):
        if self.no_audio:
            return
        import pygame

        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(
                    frequency=RATE, size=-16, channels=2, buffer=256, allowedchanges=0
                )
                pygame.mixer.set_num_channels(2)
            stereo = (
                np.repeat(clip.samples, 2, axis=1) if clip.samples.shape[1] == 1 else clip.samples
            )
            if not clip.loop:
                stereo = stereo.copy()
                fade = min(len(stereo), round(RATE * 0.005) + 1)
                stereo[-fade:] *= np.clip(np.arange(fade - 1, -1, -1) / (RATE * 0.005), 0, 1)[
                    :, None
                ]
            pcm = np.rint(np.clip(stereo, -1, 32767 / 32768) * 32768).astype(np.int16)
            sound = pygame.sndarray.make_sound(np.ascontiguousarray(pcm))
            self.stop()
            self.channel_index = 1 - self.channel_index
            self.channel = pygame.mixer.Channel(self.channel_index)
            self.channel.set_volume(self.volume)
            self.sound = sound
            self.channel.play(sound, loops=-1 if clip.loop else 0, fade_ms=5)
        except Exception as error:
            self.stop()
            raise RuntimeError(f"{clip.label} を再生できません: {error}") from error

    def stop(self):
        if self.channel is not None:
            self.channel.fadeout(5)
            self.channel = None

    def close(self):
        import pygame

        self.stop()
        if pygame.mixer.get_init():
            pygame.time.wait(15)
            pygame.mixer.quit()
