"""Reuse each approved Pygame renderer offscreen, with no audio device access."""

import base64
import math
import time
from dataclasses import replace

import numpy as np
import pygame

from car_dsp_lab.models.aux_media import AuxMedia
from car_dsp_lab.models.display_settings import DPX770_PYGAME
from car_dsp_lab.models.spectrum_response import STANDARD_RESPONSE, validate_response

ATT_NOTICE_SECONDS = 3.0


class MemoryInput:
    """Provide the latest already-captured stereo analysis window at 48 kHz."""

    def __init__(self):
        self.pcm = np.zeros((4096, 2), np.float32)
        self.updated = 0.0
        self.gain_db = 0  # Applied to the display's private copy only.
        self.status = "本体の音声データを表示しています。"

    def accept(self, encoded, rate):
        """Validate bounded samples and perform rate conversion in this worker."""
        if type(rate) is not int or not 8000 <= rate <= 384000 or len(encoded) > 400000:
            raise ValueError("表示用PCMの形式が不正です。")
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) % 8 or len(raw) > 32768 * 8:
            raise ValueError("表示用PCMの長さが不正です。")
        values = np.frombuffer(raw, "<f4").reshape(-1, 2)
        if not np.isfinite(values).all():
            raise ValueError("表示用PCMに有限でない値があります。")
        if rate != 48000:
            from scipy.signal import resample_poly

            divisor = math.gcd(rate, 48000)
            values = resample_poly(values, 48000 // divisor, rate // divisor)
        self.pcm.fill(0)
        values = values[-4096:]
        if len(values):
            self.pcm[-len(values) :] = values
        self.updated = time.monotonic()

    def window(self, size, delay_ms=0):
        """Expire a lost capture while allowing existing particles to finish."""
        result = np.zeros((size, 2), np.float32)
        if time.monotonic() - self.updated <= 0.3:
            count = min(size, len(self.pcm))
            result[-count:] = self.pcm[-count:] * (10 ** (self.gain_db / 20))
        return result

    def close(self):
        """Discard display-only samples; no audio endpoint exists here."""
        self.pcm.fill(0)


class EmbeddedEngine:
    """One selected device's state machine, renderer and input adapter."""

    def __init__(self, packet):
        """Create the original render path; independent demo controls stay out."""
        self.model = packet["model"]
        self.epoch = packet["epoch"]
        if self.model != DPX770_PYGAME:
            self.input = MemoryInput()
        self.previous = None
        self.parent = None
        self.volume_serial = 0
        self.att_notice = ""
        self.att_notice_until = 0.0
        self.started = time.monotonic()
        if self.model == DPX770_PYGAME:
            from car_dsp_lab.controllers.dpx770_controller import Controller770
            from car_dsp_lab.views.dpx770_view import View770

            self.controller = Controller770(play_opening=packet.get("play_opening", False))
            self.renderer = View770()
        elif self.model == "dpx9000":
            from car_dsp_lab.controllers.reference_controller import ReferenceController
            from car_dsp_lab.models.character_scene import load_character_scene
            from car_dsp_lab.models.reference_config import load_reference
            from car_dsp_lab.views.reference_view import ReferenceRenderer

            config, photo = load_reference()
            scene = load_character_scene(photo.parent / config.character_grid)
            self.controller = ReferenceController(
                config, no_audio=True, live_input=self.input, character_scene=scene
            )
            self.controller.mode = "system"
            self.controller.display.effect = "opening" if packet.get("play_opening") else ""
            self.renderer = ReferenceRenderer(config, photo, character_scene=scene)
            # Photographed CD letters must not claim that AUX is a CD input.
            self.renderer.aux_source = True
        elif self.model == "dpx910":
            from car_dsp_lab.controllers.dpx910_controller import Controller910
            from car_dsp_lab.models.dpx910 import Profile910
            from car_dsp_lab.views.dpx910_skin import Skin910

            profile = Profile910()
            self.controller = Controller910(profile, no_audio=True, live_input=self.input)
            self.controller.input_mode = "system"
            self.renderer = Skin910(profile)
        else:
            raise ValueError("本体内表示の機種が不正です。")
        self.apply(packet)
        if self.model == "dpx9000" and self.controller.display.effect == "opening":
            # First-time PCM conversion is part of preparation, before any opening frames.
            self.controller.display.effect_started = self.controller.character_clock.elapsed

    def apply(self, packet):
        """Apply changed controls once; metadata refreshes never replay effects."""
        settings = packet["display"]
        if self.model == DPX770_PYGAME:
            self.controller.apply(packet)
            self.previous = settings.copy()
            return
        parent = packet["parent"]
        gain = settings.get("spectrum_gain_db", 12)
        if type(gain) is not int or not -12 <= gain <= 30:
            raise ValueError("スペアナ感度の範囲が不正です。")
        self.input.gain_db = gain
        response = validate_response(settings.get("spectrum_response", STANDARD_RESPONSE))
        self.controller.set_spectrum_response(response)
        now = time.monotonic()
        self.input.accept(packet["pcm"], packet["pcm_rate"])
        media = AuxMedia.from_wire(packet.get("media", {}))
        source = packet.get("source", "AUX")
        source = source if source in ("AUX", "TUNER") else "AUX"
        attenuated = packet.get("attenuated") is True
        if self.model == "dpx9000":
            display = self.controller.display
            state = display.state
            state.attenuated = attenuated
            beat_sync = settings.get("beat_sync_9000", False)
            if type(beat_sync) is not bool:
                raise TypeError("拍連動のON/OFFが不正です。")
            display.patterns.configure_beat(
                beat_sync, (source, media.owner, media.session_id, media.title, media.artist)
            )
            if self.previous is not None and state.source != source:
                display.action("source_" + source)
            else:
                state.source = source
            state.page = {"clock": "Clock", "character": "Character"}.get(
                settings["top_9000"], "Source" if source == "AUX" else "Frequency"
            )
            changed = self.previous is not None and any(
                settings[key] != self.previous[key]
                for key in ("analyzer_9000", "red_9000", "white_9000", "custom_9000")
            )
            state.analyzer = settings["analyzer_9000"]
            state.red, state.white = settings["red_9000"], settings["white_9000"]
            state.custom = settings["custom_9000"]
            if changed:
                display.begin_analyzer_transition()
            display.receive_media(media, now, show_artist=settings["show_artist"])
            if parent != self.parent:
                display.receive_parent(parent)
            self.renderer.aux_source = source == "AUX"
        else:
            state = self.controller.state
            if state.source != source:
                state.source_to(source, now)
            state.source_info_page = 1 if settings["top_910"] == "clock" else 0
            if source == "TUNER":
                state.source_info_page = 2 if settings["top_910"] == "clock" else 0
            if (
                self.previous is not None
                and settings["analyzer_910"] != self.previous["analyzer_910"]
            ):
                state.eq_adjust_active = True
                state.last_eq_action = now
                state.scroll_started = now
            state.analyzer_mode = settings["analyzer_910"]
            state.dsp_enabled = parent["dsp_enabled"]
            state.attenuated = attenuated
            state.eq_levels = [round(gain) for gain in parent["eq"]["gains"]]
            if self.parent is not None and parent["eq"] != self.parent["eq"]:
                state.eq_adjust_active = True
                state.last_eq_action = state.scroll_started = now
            self.controller.receive_media(media, now, show_artist=settings["show_artist"])
        self._apply_volume_feedback(packet.get("volume_feedback"), now)
        self.parent = parent
        self.previous = settings.copy()

    def _apply_volume_feedback(self, feedback, now):
        """Consume each Windows confirmation once and expire it at its original time."""
        if not isinstance(feedback, dict):
            return
        serial = feedback.get("serial")
        if type(serial) is not int or serial <= self.volume_serial:
            return
        self.volume_serial = serial
        value, confirmed = feedback.get("volume"), feedback.get("confirmed_at")
        if type(value) not in (int, float) or not 0 <= value <= 1 or type(confirmed) is not float:
            return

        age = now - confirmed
        action = feedback.get("action")
        if action == "att":
            message = feedback.get("text")
            if 0 <= age < ATT_NOTICE_SECONDS and message in ("ATT ON", "ATT OFF"):
                self.att_notice = message
                self.att_notice_until = confirmed + ATT_NOTICE_SECONDS
            return
        if action not in ("volume_up", "volume_down"):
            return
        if 0 <= age < ATT_NOTICE_SECONDS:
            self.att_notice_until = 0.0
        if self.model != "dpx9000":
            return

        from car_dsp_lab.models.dpx9000 import VOLUME_MAX
        from car_dsp_lab.processing.dpx9000_volume import HOLD_SECONDS

        if not 0 <= age < HOLD_SECONDS:
            return
        elapsed = self.controller.character_clock.elapsed
        self.controller.display.show_volume(int(value * VOLUME_MAX + 0.5), elapsed - age)

    def render(self, size):
        """Return only the device display, preserving all approved silhouettes."""
        notice = self.att_notice if time.monotonic() < self.att_notice_until else ""
        if self.model == DPX770_PYGAME:
            result = self.renderer.fitted(self.controller.tick(), size)
        elif self.model == "dpx9000":
            heights = self.controller.tick(display_notice=notice)
            result = self.renderer.fitted(
                heights,
                size,
                frame_step=self.controller.frame_step,
                character_state=self.controller.character_state,
                visual=self.controller.visual,
            )
        else:
            frame = self.controller.tick(display_notice=notice)
            if self.controller.state.source == "AUX":
                frame = replace(frame, indicators={**frame.indicators, "source": False})
            result = self.renderer.fitted(frame, size)
        strength = self.previous["brightness"] / 13
        if self.model == DPX770_PYGAME:
            strength = 0.22 + 0.78 * strength
        if self.previous["dimmed"]:
            strength *= 0.35
        if strength < 1:
            result = result.copy()
            value = round(strength * 255)
            result.fill((value, value, value), special_flags=pygame.BLEND_RGB_MULT)
        return result
