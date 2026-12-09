"""910MD prototype: PCM input, device-like display controls and logical frames."""

import math
import time
from dataclasses import replace
from datetime import datetime

import numpy as np

from car_dsp_lab.audio.reference_audio import MODES as INPUT_MODES
from car_dsp_lab.audio.reference_audio import ReferenceOutput, read_wav, tone
from car_dsp_lab.models.dpx910 import MODE_NAMES, Frame910, State910
from car_dsp_lab.processing.dpx910_modes import (
    ManualExampleProvider,
    ObservedVideoProvider,
    ProceduralAnalyzerProvider,
)
from car_dsp_lab.processing.dpx910_text import Text910
from car_dsp_lab.processing.reference_spectrum import ReferenceSpectrum


def minutes(seconds):
    value = max(0, int(seconds))
    return f"{value // 60}:{value % 60:02d}"


class Controller910:
    def __init__(
        self,
        profile,
        *,
        no_audio=False,
        clock=time.monotonic,
        wall_clock=datetime.now,
        output=None,
        live_input=None,
    ):
        self.profile = profile
        self.clock = clock
        self.wall_clock = wall_clock
        self.no_audio = no_audio
        self.output = output if output is not None else ReferenceOutput(no_audio)
        self.live_input = live_input
        self.spectrum = ReferenceSpectrum(profile)
        self.manual = ManualExampleProvider(profile)
        self.observed = ObservedVideoProvider()
        self.procedural = ProceduralAnalyzerProvider(profile)
        self.text = Text910(profile)
        self.state = State910()
        self.provider = "procedural"
        self.input_mode = "silence"
        self.clip = self.wav = None
        self.last_time = self.input_started = self.provider_started = clock()
        self.state.last_eq_action = self.state.scroll_started = self.last_time
        self.display_paused = self.calibration = self.overlay = False
        self.notice = "表示情報はサンプルです。PC音声は録音・再出力しません。"
        self.frame = None
        self.aux_media = None
        self.aux_identity = None
        self.aux_started = self.last_time
        self.aux_visible = False
        self.aux_show_artist = True
        self.tick()

    def receive_media(self, media, now, *, show_artist=True):
        """Reset a changed title/artist/session's scroll, keeping time independent."""
        identity = (
            media.owner, media.session_id, media.display_title(now, show_artist=show_artist),
            show_artist,
        )
        if identity != self.aux_identity:
            self.aux_identity, self.aux_started = identity, now
        self.aux_media = media
        self.aux_show_artist = show_artist

    def set_spectrum_response(self, step):
        """Carry a live speed change into each procedural analyzer without restarting it."""
        if step != self.spectrum.response:
            self.spectrum.set_response(step)

    def set_dsp_enabled(self, enabled):
        """Reflect the parent DSP state without starting or modifying audio."""
        if type(enabled) is not bool:
            raise TypeError("DSP状態は真偽値で指定してください。")
        self.state.dsp_enabled = enabled

    def select_input(self, mode):
        if mode not in ("system", "silence", "wav", *INPUT_MODES):
            raise ValueError("不明な入力です。")
        if mode == "system" and self.no_audio:
            self.notice = "音声を使わない検証モードです。"
            return
        if mode == "wav" and self.wav is None:
            self.notice = "先にWAVを選択してください。"
            return
        if self.live_input:
            self.live_input.stop()
        self.output.stop()
        self.clip = None
        self.input_mode = "silence"
        try:
            clip = self.wav if mode == "wav" else tone(mode) if mode in INPUT_MODES else None
            if clip is not None:
                self.output.play(clip)
            if mode == "system":
                if self.live_input is None:
                    from car_dsp_lab.audio.reference_input import ReferenceInput

                    self.live_input = ReferenceInput(clock=self.clock)
                self.live_input.start()
            self.clip = clip
        except Exception:
            if self.live_input:
                self.live_input.stop()
            self.output.stop()
            self.spectrum.values.fill(0)
            raise
        self.input_mode = mode
        self.input_started = self.clock()
        self.provider = "procedural"
        self.spectrum.values.fill(0)
        self.procedural = ProceduralAnalyzerProvider(self.profile)
        self.notice = (
            "PC音声を表示中。表示情報はサンプルです。"
            if mode == "system"
            else "表示情報はサンプルです。"
        )

    def choose_wav(self, path):
        self.wav = read_wav(path)
        self.select_input("wav")

    def handle(self, action, hold_s=0):
        now = self.clock()
        if self.state.demo_started is not None:
            self.state.stop_demo()
            self.notice = "デモを終了しました。"
            return
        if action in ("system", "silence", "wav", *INPUT_MODES):
            self.select_input(action)
            return
        if action == "display_pause":
            self.display_paused = not self.display_paused
            return
        if action == "calibrate":
            self.calibration = not self.calibration
            return
        if action == "overlay":
            self.overlay = not self.overlay
            return
        if action.startswith("provider_"):
            provider = action[9:]
            if provider not in ("manual", "observed", "procedural"):
                raise ValueError("不明な表示方式です。")
            if self.live_input:
                self.live_input.stop()
            self.provider = provider
            self.provider_started = now
            if provider == "procedural" and self.input_mode == "system":
                self.live_input.start()
            self.procedural = ProceduralAnalyzerProvider(self.profile)
            self.notice = {
                "manual": "公式の静止例を表示しています。",
                "observed": "実機資料：スペアナ不調の個体です。正常動作の基準ではありません。",
                "procedural": "PC音声／試験音に合わせた試作の近似動作です。",
            }[provider]
            return
        self.notice = self.state.interaction(
            action, now, hold_s, self.profile.approx["volume_display_s"]
        )

    def info(self, now, display_notice=""):
        s = self.state
        was_aux_visible = self.aux_visible
        self.aux_visible = False
        if display_notice:
            return display_notice, self.text.render(display_notice, auto=False)
        tuner = False
        volume = playback = False
        clock_time = None
        show_time = True
        if now < s.volume_until:
            text = f"Volume  {s.volume_db}dB"
            volume = True
        elif self.provider == "manual" or s.demo_started is not None:
            text = MODE_NAMES[s.analyzer_mode]
        elif s.eq_adjust_active:
            text = (
                f"{self.profile.data['frequencies'][s.eq_band]}Hz  {s.eq_levels[s.eq_band]:+d}"
                if s.analyzer_mode == 9
                else MODE_NAMES[s.analyzer_mode]
            )
        elif s.brand:
            text = "ADVANCED KENWOOD"
        elif s.source == "ALL_OFF" or s.page == "Clock":
            clock_time = self.wall_clock()
            period = "AM" if clock_time.hour < 12 else "PM"
            prefix = "" if s.source == "ALL_OFF" else s.source + "  "
            text = f"{prefix}{period}{clock_time.hour % 12 or 12}:{clock_time.minute:02d}"
        elif s.loading:
            text = f"MD -{s.track:02d} Loading"
        elif s.source == "AUX" and self.aux_media is not None:
            if not was_aux_visible:
                self.aux_started = now
            self.aux_visible = True
            title = self.aux_media.display_title(now, show_artist=self.aux_show_artist)
            elapsed = self.aux_media.elapsed(now)
            return (f"AUX {title or 'No Info'}  {minutes(elapsed) if elapsed is not None else '--:--'}",
                    self.text.aux(title, elapsed, now - self.aux_started))
        elif s.page == "Frequency":
            text = f"FM{s.tuner_band}- {s.frequency_mhz:04.1f}MHz"
            tuner = True
        elif s.page == "SNPS":
            text = s.snps or "No Name"
        elif s.page == "DNPS":
            text = s.dnps or "No Name"
        elif s.page == "Disc Title":
            text = s.disc_title or ("No Title" if s.source == "MD" else "No Text")
        elif s.page == "Track Title":
            text = s.track_title or ("No Title" if s.source == "MD" else "No Text")
        else:
            value = s.disc_elapsed_s if s.page == "A-TIME" else s.elapsed_s
            text = f"{s.source} -{s.track:02d}  {s.page}  {minutes(value)}"
            playback = True
            if s.paused and int(now / (self.profile.approx["pause_blink_period_s"] / 2)) % 2:
                text = f"{s.source} -{s.track:02d}  {s.page}"
                show_time = False
        pixels = (
            self.text.tuner(s)
            if tuner
            else self.text.volume(s.volume_db)
            if volume
            else self.text.playback(s, value, show_time=show_time)
            if playback
            else self.text.clock(s, clock_time)
            if clock_time is not None
            else self.text.render(
                text, now - s.scroll_started, auto=s.auto_scroll, once=s.scroll_once
            )
        )
        return text, pixels

    def tick(self, *, display_notice=""):
        now = self.clock()
        dt = max(0, now - self.last_time)
        self.last_time = now
        self.state.advance(dt, now, self.profile.approx["demo_dwell_s"])
        lamps = {"dsp": self.state.dsp_enabled, "att": self.state.attenuated}
        if self.display_paused and self.frame is not None:
            if any(self.frame.indicators.get(name) != lit for name, lit in lamps.items()):
                self.frame = replace(
                    self.frame, indicators={**self.frame.indicators, **lamps}
                )
            return self.frame
        mode = self.state.analyzer_mode
        observed_index = None
        if self.provider == "procedural":
            if self.input_mode == "system":
                pcm = self.live_input.window(self.profile.fft_size)
                self.notice = self.live_input.status
            elif self.clip is not None:
                end = math.floor((now - self.input_started) * self.profile.sample_rate)
                pcm = self.clip.window(end, self.profile.fft_size)
            else:
                pcm = np.zeros((self.profile.fft_size, 1))
            target = self.spectrum.targets(pcm)
            self.spectrum.follow(target, dt)
            cells = self.procedural.frame(
                mode, self.spectrum.values, dt, now - self.provider_started, self.state.eq_levels
            )
        elif self.provider == "manual":
            cells = self.manual.frame(mode)
        else:
            cells = np.zeros((26, 18))
            observed_index = self.observed.index(now - self.provider_started)
        text, pixels = self.info(now, display_notice)
        count = round(17 * (1 - self.state.panel_position))
        left = (
            np.arange(17) < count
            if self.state.side_left_override is None
            else np.array(self.state.side_left_override, bool)
        )
        right = (
            np.arange(17) < count
            if self.state.side_right_override is None
            else np.array(self.state.side_right_override, bool)
        )
        indicators = {
            **lamps,
            "loudness": True,
            "repeat": True,
            "scan": True,
            "random": True,
            "source": True,
            "tuner": self.state.source == "TUNER",
        }
        for name in (
            "close_left",
            "close_right",
            "open_left",
            "open_right",
            "front_left",
            "front_right",
            "rear_left",
            "rear_right",
            "seat_left",
            "seat_right",
            "lr_left",
            "lr_right",
        ):
            indicators[name] = True
        self.frame = Frame910(
            cells, pixels, left, right, indicators, text, observed_index, tuple(self.text.numbers)
        )
        self.frame.validate()
        return self.frame

    def close(self):
        try:
            if self.live_input:
                self.live_input.close()
        finally:
            self.output.close()
