"""Reference-display state; monotonic PCM clock is independent of drawing/pause."""

import logging
import math
import time

import numpy as np

from car_dsp_lab.audio.reference_audio import MODES, ReferenceOutput, read_wav, tone
from car_dsp_lab.controllers.character_clock import CharacterClock
from car_dsp_lab.processing.reference_motion import ReferenceMotion
from car_dsp_lab.processing.reference_spectrum import ReferenceSpectrum

LOGGER = logging.getLogger(__name__)


class ReferenceController:
    def __init__(
        self,
        config,
        *,
        wav=None,
        no_audio=False,
        clock=time.monotonic,
        output=None,
        live_input=None,
        character_scene=None,
        display_preferences=None,
    ):
        self.config, self.clock = config, clock
        self.output = output if output is not None else ReferenceOutput(no_audio)
        self.no_audio = no_audio
        self.live_input = live_input
        self.character_scene = character_scene
        self.character_clock = CharacterClock(clock)
        self.character_state = character_scene.sample(0) if character_scene else None
        from car_dsp_lab.controllers.dpx9000_display import Display9000

        self.display = Display9000(config, settings_path=display_preferences)
        self.visual = None
        self.analyzer = ReferenceSpectrum(config)
        self.motion = ReferenceMotion(config)
        self.frame_target = 0.0
        self.frame_step = 0
        self.wav_path = wav
        self.wav = read_wav(wav) if wav else None
        self.clip = None
        self.mode = "silence"
        self.paused = self.calibration = self.finished = False
        self.sync_offset_ms = config.sync_offset_ms
        self.started = self.last_time = clock()
        self.last_hop = None
        self.target = np.zeros(config.band_count)
        self.notice = "P: PC音声 / 0〜3: 試験音 / W: WAV再生 / Space: 表示停止"

    @property
    def paused(self):
        return self._paused

    @paused.setter
    def paused(self, value):
        self._paused = bool(value)
        self.character_clock.pause(self._paused)

    def choose_wav(self, path):
        clip = read_wav(path)  # Validate before replacing a previously valid source.
        self.wav_path, self.wav = str(path), clip
        self.select("wav")

    def set_spectrum_response(self, step):
        """Use the shared speed for both the frequency bands and the bass-driven red frame."""
        if step != self.analyzer.response:
            self.analyzer.set_response(step)
            self.motion.set_response(step)

    def select(self, mode):
        if mode not in ("silence", "system", "wav", *MODES):
            raise ValueError("不明な入力モードです。")
        if mode == "system" and self.no_audio:
            self.notice = "音声デバイスを使わない検証モードでは、PC音声を取り込めません。"
            return
        if mode == "wav" and self.wav is None:
            self.notice = "WAV未指定です。「WAV選択」または起動引数 --wav を使ってください。"
            return
        clip = self.wav if mode == "wav" else tone(mode) if mode in MODES else None
        try:
            if self.live_input is not None:
                self.live_input.stop()
            if clip is None:
                self.output.stop()
            else:
                self.output.play(clip)
            if mode == "system":
                if self.live_input is None:
                    from car_dsp_lab.audio.reference_input import ReferenceInput

                    self.live_input = ReferenceInput(clock=self.clock)
                self.live_input.start()
                self.sync_offset_ms = max(0, self.sync_offset_ms)
        except Exception:
            if self.live_input is not None:
                self.live_input.stop()
            self.clip, self.mode = None, "silence"
            self.target.fill(0)
            self.frame_target = 0.0
            raise
        self.clip, self.mode = clip, mode
        self.motion.reset_source()
        self.display.patterns.bubbles.stop_emission()
        self.display.patterns.spiders.reset_tempo()
        self.started = self.clock()
        self.last_hop = None
        self.target.fill(0)
        self.frame_target = 0.0
        self.finished = False
        self.analyzer.atlas_target.fill(0)
        self.analyzer.atlas_motion_target.fill(0)
        self.analyzer.dragon_target.fill(0)
        self.notice = (
            "" if mode == "system" else "無音" if clip is None else f"{mode}: {clip.label}"
        )
        LOGGER.info("Reference input=%s; audio=%s", mode, not self.output.no_audio)

    def tick(self, *, display_notice=""):
        now = self.clock()
        dt, self.last_time = now - self.last_time, now
        if self.paused:
            return self.analyzer.heights
        if self.character_scene:
            self.character_state = self.character_scene.sample(self.character_clock.elapsed)
        if self.mode == "system":
            pcm = self.live_input.window(self.config.fft_size, self.sync_offset_ms)
            self.target = self.analyzer.targets(pcm)
            self.frame_target = self.motion.measure(pcm)
        elif self.clip is None:
            self.target.fill(0)
            self.analyzer.room_bars.band_levels.fill(0)
            self.analyzer.surface_target.fill(0)
            self.analyzer.peak_hold_target.fill(0)
            self.analyzer.dragon_target.fill(0)
            self.analyzer.atlas_target.fill(0)
            self.analyzer.atlas_motion_target.fill(0)
            self.frame_target = 0.0
        else:
            elapsed = max(0, now - self.started)
            end = math.floor((elapsed - self.sync_offset_ms / 1000) * self.config.sample_rate)
            hop = end // self.config.hop
            if hop != self.last_hop:
                self.last_hop = hop
                pcm = self.clip.window(hop * self.config.hop, self.config.fft_size)
                self.target = self.analyzer.targets(pcm)
                self.frame_target = self.motion.measure(pcm)
            if not self.clip.loop and elapsed * self.config.sample_rate >= len(self.clip.samples):
                self.finished = True
        self.frame_step = self.motion.follow(self.frame_target, dt)
        heights = self.analyzer.follow(self.target, dt)
        self.visual = self.display.tick(
            self.character_clock.elapsed,
            heights,
            self.frame_step,
            self.target,
            surface=self.analyzer.surface,
            peak_hold_targets=self.analyzer.peak_hold_target,
            white_bar_heights=self.analyzer.white_bar_heights,
            white_bar_quiet_s=self.analyzer.room_bars.quiet_s,
            atlas_targets=self.analyzer.atlas_target,
            atlas_motion_targets=self.analyzer.atlas_motion_target,
            dragon_targets=self.analyzer.dragon_target,
            display_notice=display_notice,
        )
        return heights

    def adjust_sync(self, delta_ms):
        value = self.sync_offset_ms + delta_ms
        if self.mode == "system" and value < 0:
            self.notice = "PC音声の表示遅延は0〜5000 msです。"
            return
        if not -5000 <= value <= 5000:
            raise ValueError("同期補正は±5000 msの範囲です。")
        self.sync_offset_ms = value
        self.last_hop = None

    def close(self):
        try:
            if self.live_input is not None:
                self.live_input.close()
        finally:
            self.output.close()
