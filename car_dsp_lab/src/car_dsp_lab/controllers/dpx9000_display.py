"""9000MJ display state machine: effects, information, EQ and independent PCM."""

import json
import logging
from collections import deque
from dataclasses import replace
from datetime import datetime

import numpy as np

from car_dsp_lab.common.atomic_files import atomic_write
from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.dpx9000 import (
    EQ_EXAMPLES,
    FREQUENCIES,
    MODE_NAMES,
    PAGES,
    SOUND_FIELDS,
    SOURCE_NAMES,
    SOURCES,
    VOLUME_MAX,
    Info9000,
    State9000,
    Visual9000,
)
from car_dsp_lab.models.dpx9000_opening import (
    DSP_RELEASE_TIME,
    FIRST_LIT_FRAME,
    RECORDING_FPS,
    RETURN_TIME,
    opening_lights,
)
from car_dsp_lab.processing.dpx9000_club import ClubDisco
from car_dsp_lab.processing.dpx9000_fields import load_sound_fields
from car_dsp_lab.processing.dpx9000_modes import Patterns9000
from car_dsp_lab.processing.dpx9000_volume import HOLD_SECONDS, volume_frame

LOGGER = logging.getLogger(__name__)
TEXT_FADE_TIMES = (0.0, 0.07, 0.17, 0.27, 0.40)
TEXT_FADE_LEVELS = (0, 103, 132, 169, 255)


def minutes(value):
    """Keep integer seconds unchanged until the next exact second boundary."""
    second = max(0, int(value + 1e-8))
    return f"{second // 60}:{second % 60:02d}"


class Display9000:
    """Drive display-only controls without starting, stopping or routing audio."""

    def __init__(self, config, *, wall_clock=datetime.now, settings_path=None):
        """Load optional display preferences and prepare one opening sequence."""
        self.state = State9000()
        self.patterns = Patterns9000(config)
        self.club = ClubDisco()
        self.sound_fields = load_sound_fields(self.club)
        self.preview_field = "k_theater"
        self.pending_field = ""
        self.wall_clock = wall_clock
        self.settings_path = settings_path
        self.elapsed = self.last_elapsed = 0.0
        self.effect = ""
        self.effect_started = self.last_action = self.page_started = 0.0
        self.volume_until = 0.0
        self.volume_pulses = deque(maxlen=24)
        self.eq_context = "curve"
        self.entry_until = 0.0
        self.entry_started = 0.0
        self.dsp_entry_started = self.dsp_entry_until = 0.0
        self.wipe_started = None
        self.club_started = 0.0
        self.club_preview = self.club_pending = False
        self.eq_sweep_started = None
        self.eq_previous = tuple(self.state.eq_gains)
        self.memory_slot = 1
        self.notice = "Tuner／Auxは表示演出の試作です。音声入力はPC音声・試験音・WAVから選びます。"
        self.parent = None
        self.aux_media = None
        self.aux_now = self.aux_started = 0.0
        self.aux_identity = None
        self.aux_visible = False
        self.aux_show_artist = True
        self.frame = None
        self.effect_previous_info = Info9000()
        self.text_content = None
        self.text_started = 0.0
        self._load()
        if self.state.opening_enabled:
            self.effect = "opening"

    def _load(self):
        """Accept only bounded display preferences; never load audio settings."""
        if self.settings_path is None:
            return
        try:
            data = json.loads(self.settings_path.read_text(encoding="utf-8"))
            s = self.state
            for key, maximum in (("analyzer", 12), ("red", 11), ("white", 11)):
                value = data.get(key, getattr(s, key))
                if type(value) is int and 0 <= value <= maximum:
                    setattr(s, key, value)
            for key in ("custom", "opening_enabled", "external_sources", "dsp_linked"):
                if type(data.get(key)) is bool:
                    setattr(s, key, data[key])
            for slot, item in data.get("memories", {}).items():
                if slot in ("1", "2", "3") and isinstance(item, dict):
                    gains = item.get("gains", [])
                    if self.valid_gains(gains):
                        s.memories[int(slot)] = {
                            "name": str(item.get("name", "User"))[:24],
                            "gains": tuple(gains),
                        }
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError):
            LOGGER.warning("9000MJ display preferences could not be read", exc_info=True)

    @staticmethod
    def valid_gains(values):
        """Reject malformed and non-finite EQ data before any state changes."""
        return (
            isinstance(values, (list, tuple))
            and len(values) == 9
            and all(type(v) in (int, float) and np.isfinite(v) and abs(v) <= 12 for v in values)
        )

    def save(self):
        """Persist only this prototype's choices in its own display file."""
        if self.settings_path is None:
            return
        s = self.state
        data = {
            key: getattr(s, key)
            for key in (
                "analyzer",
                "red",
                "white",
                "custom",
                "opening_enabled",
                "external_sources",
                "dsp_linked",
            )
        }
        data["memories"] = s.memories
        try:
            atomic_write(self.settings_path, json.dumps(data, ensure_ascii=False).encode("utf-8"))
        except OSError:
            LOGGER.warning("9000MJ display preferences could not be saved", exc_info=True)
            self.notice = (
                "表示設定を保存できませんでした。logs/reference_9000.logを確認してください。"
            )

    def begin_eq(self, *, band=False, mode="curve", entry=False, sweep=False, previous=None):
        """Start the measured EQ page and reset its ten-second idle timeout."""
        self.cancel_club()
        self.state.eq_active = True
        self.state.eq_show_band = band
        self.eq_context = "band" if band else mode
        self.entry_started = self.elapsed
        self.entry_until = self.elapsed + 2.5 if entry else 0.0
        self.wipe_started = None
        self.last_action = self.page_started = self.elapsed
        self.effect = ""
        self.eq_previous = tuple(self.state.eq_gains if previous is None else previous)
        self.eq_sweep_started = self.elapsed if sweep or entry else None

    def cancel_club(self):
        """Cancel any DSP scene and its queued visit; retain the old method API."""
        self.state.club_active = False
        self.state.dsp_active = False
        self.state.dsp_scene = ""
        self.club_pending = False
        self.pending_field = ""
        self.club_preview = False
        self.dsp_entry_started = self.dsp_entry_until = 0.0

    def begin_analyzer_transition(self):
        """Start the shared wipe and anchor the selected mode's entrance."""
        self.begin_eq(mode="analyzer")
        self.wipe_started = self.elapsed
        if self._heart_selected():
            wipe = self.patterns.sequences["colour_wipe"]
            self.patterns.start_heart(self.elapsed + wipe.duration + self.patterns.heart_entry.duration)
        self.patterns.start_spiders(
            self.elapsed + self.patterns.sequences["colour_wipe"].duration
            if self._spiders_selected() else None
        )

    def begin_dsp_adjust(self):
        """Replay the DSP entry and selected scene, including its idle timeout."""
        if self.state.source == "ALL_OFF":
            self.notice = "DSP／EQの調整確認はSRCでTuner／Aux表示に戻してから開始してください。"
            return
        self.begin_scene(self.preview_field, preview=True)
        self.dsp_entry_started = self.elapsed
        self.dsp_entry_until = self.elapsed + 2.5

    def begin_club(self, *, preview=False):
        """Open a ten-second display visit without changing the main sound field."""
        self.begin_scene("k_club", preview=preview)

    def begin_scene(self, key, *, preview=False):
        """Open one of eleven measured scenes; never change audio or parent data."""
        if key not in self.sound_fields:
            raise ValueError("不明なDSP表示です。")
        if self.state.source == "ALL_OFF":
            self.notice = "DSP表示はTuner／Auxの表示中に確認できます。"
            return
        self.sound_fields[key].reset()
        self.state.club_active = key == "k_club"
        self.state.dsp_active = True
        self.state.dsp_scene = key
        self.state.eq_active = False
        self.club_started = self.elapsed
        self.club_preview, self.club_pending = preview, False
        self.pending_field = ""
        self.dsp_entry_started = self.dsp_entry_until = 0.0
        self.effect = ""
        self.entry_until = 0.0
        self.wipe_started = None
        self.volume_until = 0.0
        self.eq_sweep_started = None
        self.notice = (
            f"{SOUND_FIELDS[key]}の表示確認です。本体の音場・DSP設定は変更しません。"
            if preview
            else f"本体の{SOUND_FIELDS[key]}選択を表示しています。"
        )

    def receive_parent(self, message):
        """Apply already validated parent data, preserving display-only edits."""
        s = self.state
        previous = self.parent
        self.parent = message
        LOGGER.info(
            "9000MJ parent state; EQ=%s; enabled=%s; gains=%s; playback_known=%s; sound_field=%s; dsp=%s",
            message["eq"]["name"],
            message["eq"]["enabled"],
            message["eq"]["gains"],
            message.get("playback", {}).get("known", False),
            message.get("sound_field", "unknown"),
            message["dsp_enabled"],
        )
        s.parent_connected = True
        s.dsp_enabled = message["dsp_enabled"]
        s.sound_field = message.get("sound_field", "")
        selected = s.sound_field if s.dsp_enabled and s.sound_field in self.sound_fields else ""
        previous_selected = (
            previous.get("sound_field", "")
            if (previous is not None and previous["dsp_enabled"])
            else ""
        )
        sound_changed = previous is not None and (
            s.sound_field != previous.get("sound_field", "")
            or s.dsp_enabled != previous["dsp_enabled"]
        )
        if s.dsp_linked:
            if selected and selected != previous_selected:
                if self.effect == "opening":
                    self.club_pending = s.source != "ALL_OFF"
                    self.pending_field = selected
                else:
                    self.begin_scene(selected)
            elif not selected and (not self.club_preview or sound_changed):
                self.cancel_club()
        eq = message["eq"]
        if s.parent_linked:
            changed = previous is not None and eq != previous["eq"]
            previous_gains = s.eq_gains
            s.eq_name = eq["name"]
            s.eq_gains = tuple(eq["gains"])
            if changed:
                differences = np.flatnonzero(np.abs(np.asarray(previous_gains) - s.eq_gains) > 1e-8)
                if len(differences) == 1:
                    s.eq_band = int(differences[0])
                self.begin_eq(
                    band=len(differences) == 1,
                    entry=not s.eq_active,
                    sweep=len(differences) != 1 or not s.eq_show_band,
                    previous=previous_gains,
                )
                self.notice = "本体EQの実際のdB値を表示しています。"
        # The v1 packet's optional playback object remains accepted for 910MD
        # compatibility, but 9000MJ no longer invents CD/MD playback pages.

    def action(self, action):
        """Handle one visible control; input capture remains in ReferenceController."""
        s = self.state
        now = self.elapsed
        if action in ("dsp", "eq_adjust") and s.source == "ALL_OFF":
            self.notice = "DSP／EQの調整確認はSRCでTuner／Aux表示に戻してから開始してください。"
            return
        if action not in (
            "club",
            "dsp_preview",
            "dsp_next",
            "dsp_previous",
            "dsp_parent",
            "opening_setting",
            "external",
            "volume_less",
            "volume_more",
        ):
            self.cancel_club()
        if action == "dsp":
            self.begin_dsp_adjust()
        elif action == "eq_adjust":
            self.volume_until = 0.0
            self.begin_eq(entry=True)
        elif action == "adjust_exit":
            s.eq_active = False
            self.entry_until = self.volume_until = 0.0
            self.effect = ""
            self.wipe_started = None
            self.notice = "調整表示を終了しました。本体の音声設定は変更していません。"
        elif action == "club":
            self.begin_club(preview=True)
        elif action in ("dsp_preview", "dsp_next", "dsp_previous"):
            if action != "dsp_preview":
                keys = tuple(SOUND_FIELDS)
                delta = 1 if action == "dsp_next" else -1
                self.preview_field = keys[(keys.index(self.preview_field) + delta) % len(keys)]
            self.begin_scene(self.preview_field, preview=True)
        elif action == "dsp_parent":
            s.dsp_linked = not s.dsp_linked
            if not s.dsp_linked and not self.club_preview:
                self.cancel_club()
            elif s.dsp_linked and s.dsp_enabled and s.sound_field in self.sound_fields:
                self.begin_scene(s.sound_field)
            self.notice = "本体DSP表示連動 " + ("ON" if s.dsp_linked else "OFF")
        elif action.startswith("source_"):
            selected = action[7:]
            if selected not in SOURCES:
                raise ValueError("不明な表示ソースです。")
            if selected == s.source:
                return
            s.source = selected
            self.effect_previous_info = self.frame.info if self.frame is not None else Info9000()
            s.page = PAGES[selected][0]
            s.eq_active = False
            self.entry_until = 0.0
            self.wipe_started = None
            self.effect = {
                "TUNER": "source_tuner",
                "AUX": "source_aux",
            }.get(selected, "")
            self.effect_started = self.page_started = now
        elif action == "src":
            available = SOURCES if s.external_sources else ("TUNER", "ALL_OFF")
            self.action("source_" + available[(available.index(s.source) + 1) % len(available)])
            return
        elif action == "disp":
            pages = PAGES[s.source]
            s.page = pages[(pages.index(s.page) + 1) % len(pages)]
            s.eq_active = False
            self.effect = ""
            self.wipe_started = None
            self.page_started = now
        elif action == "clock":
            s.page = "Clock" if s.page != "Clock" else "Character"
            s.eq_active = False
            self.effect = ""
            self.wipe_started = None
            self.page_started = now
        elif action == "opening":
            s.eq_active = False
            self.entry_until = 0.0
            self.effect = "opening"
            self.effect_started = now
            self.wipe_started = None
        elif action == "skip":
            self.effect = ""
            self.entry_until = 0.0
            if self.wipe_started is not None:
                self.patterns.start_spiders(None)
            self.wipe_started = None
        elif action == "opening_setting":
            s.opening_enabled = not s.opening_enabled
            self.notice = "次回起動の演出: " + ("ON" if s.opening_enabled else "OFF")
        elif action == "external":
            s.external_sources = not s.external_sources
            if not s.external_sources and s.source == "AUX":
                self.action("source_TUNER")
        elif action == "eq":
            self.wipe_started = None
            if s.eq_active:
                s.eq_active = False
            else:
                self.begin_eq(entry=True)
        elif action in ("mode_next", "mode_previous"):
            s.analyzer = (
                (0 if action == "mode_next" else 12)
                if s.custom
                else (s.analyzer + (1 if action == "mode_next" else -1)) % 13
            )
            s.custom = False
            if s.analyzer < 10:
                s.red = s.white = s.analyzer
            self.begin_analyzer_transition()
        elif action in ("red", "white"):
            if s.analyzer >= 10 and not s.custom:
                self.notice = "Drumming／Dynamics／Drivingは赤・白を独立変更できません。"
                return
            setattr(s, action, (getattr(s, action) + 1) % 12)
            s.custom = True
            self.begin_analyzer_transition()
        elif action == "eq_preset":
            s.parent_linked = False
            previous_gains = s.eq_gains
            presets = tuple(EQ_EXAMPLES)
            s.eq_name = (
                presets[(presets.index(s.eq_name) + 1) % len(presets)]
                if s.eq_name in presets
                else presets[0]
            )
            s.eq_gains = tuple(float(v) for v in EQ_EXAMPLES.get(s.eq_name, (0,) * 9))
            self.begin_eq(sweep=True, previous=previous_gains)
        elif action == "eq_band":
            first_band_page = not (s.eq_active and s.eq_show_band)
            s.eq_band = (s.eq_band + 1) % 9
            self.begin_eq(band=True, sweep=first_band_page)
        elif action in ("eq_less", "eq_more"):
            s.parent_linked = False
            gains = list(s.eq_gains)
            gains[s.eq_band] = float(
                np.clip(gains[s.eq_band] + (-1 if action == "eq_less" else 1), -12, 12)
            )
            s.eq_gains = tuple(gains)
            s.eq_name = "User"
            self.begin_eq(band=True)
        elif action in ("memory_1", "memory_2", "memory_3"):
            slot = int(action[-1])
            if slot not in (1, 2, 3):
                raise ValueError("EQメモリーは1〜3です。")
            self.memory_slot = slot
            item = s.memories.get(slot)
            if item:
                previous_gains = s.eq_gains
                s.parent_linked = False
                s.eq_name = "User"
                s.eq_gains = tuple(item["gains"])
                self.begin_eq(sweep=True, previous=previous_gains)
            else:
                self.notice = f"M{slot}は未登録です。保存ボタンで現在の表示用EQを登録できます。"
        elif action == "memory_save":
            s.memories[self.memory_slot] = {"name": s.eq_name, "gains": s.eq_gains}
            self.effect = "memory"
            self.effect_started = now
            self.begin_eq()
            self.effect = "memory"
        elif action == "parent":
            s.parent_linked = not s.parent_linked
            if s.parent_linked and self.parent:
                previous_gains = s.eq_gains
                s.eq_name = self.parent["eq"]["name"]
                s.eq_gains = tuple(self.parent["eq"]["gains"])
                self.begin_eq(sweep=True, previous=previous_gains)
            self.notice = (
                "本体EQ連動" if s.parent_linked else "実機表示確認用です。本体の音は変更しません。"
            )
        elif action in ("volume_less", "volume_more"):
            self.show_volume(s.volume + (-1 if action == "volume_less" else 1), now)
            return
        else:
            raise ValueError("不明な9000MJ表示操作です。")
        self.save()

    def show_volume(self, level, started):
        """Extend the temporary readout and give each accepted press its own ripple."""
        if started >= self.volume_until:
            self.volume_pulses.clear()
        self.state.volume = max(0, min(VOLUME_MAX, level))
        self.volume_until = started + HOLD_SECONDS
        self.volume_pulses.append(started)

    def normal_info(self):
        """Use the real wall clock; display demos never imply an audio route."""
        s = self.state
        if s.page == "Character":
            return Info9000()
        if s.page == "Clock":
            time = self.wall_clock()
            return Info9000(
                "clock",
                source=s.source,
                value=f"{time.hour % 12 or 12:2d}:{time.minute:02d}",
                period="AM" if time.hour < 12 else "PM",
            )
        if s.page == "Frequency":
            return Info9000("tuner")
        if s.source == "AUX" and self.aux_media is not None:
            title = self.aux_media.display_title(self.aux_now, show_artist=self.aux_show_artist)
            position = self.aux_media.elapsed(self.aux_now)
            return Info9000(
                "aux", title or "No Info", source="AUX",
                value=minutes(position) if position is not None else "--:--",
                offset=max(0, int((self.aux_now - self.aux_started - 0.7) * 18)),
            )
        return Info9000("source", SOURCE_NAMES[s.source], source=s.source)

    def receive_media(self, media, now, *, show_artist=True):
        """Anchor scrolling to title/artist/source changes, never to clock ticks."""
        identity = (
            media.owner, media.session_id, media.display_title(now, show_artist=show_artist),
            show_artist,
        )
        if identity != self.aux_identity:
            self.aux_identity, self.aux_started = identity, now
        self.aux_media, self.aux_now = media, now
        self.aux_show_artist = show_artist

    def mode_label(self):
        """Name either the selected factory preset or independent colour choices."""
        s = self.state
        if not s.custom:
            return MODE_NAMES[s.analyzer]

        def label(value):
            return "scn" if value == 10 else "off" if value == 11 else str(value + 1)

        return f"RED-{label(s.red)}/WHT-{label(s.white)}"

    def source_info(self, effect, age):
        """Hold then translate the banner by the measured source-video trajectory.

        A 670.5px tube corresponds to the common 256-column text space. The
        two measured banners move about 363 source pixels/s (139 columns/s).
        The upper-band fade follows the selected text independently.
        """
        delay = 4 / 15
        if age < delay:
            return self.effect_previous_info
        if effect == "source_tuner":
            leading = 65 - max(0, age - 43 / 60) * 139
        else:
            leading = 0
        return Info9000(
            "source",
            SOURCE_NAMES[self.state.source],
            source=self.state.source,
            offset=-round(leading),
        )

    def _text_brightness(self, info):
        """Light new labels once while allowing clocks and scroll offsets to advance."""
        if info.kind in ("empty", "characters", "volume", "notice"):
            self.text_content = None
            return 255
        content = (info.kind, info.source, info.text, info.track, info.badge)
        if info.kind == "eq_band":
            content += (info.value,)
        if content != self.text_content:
            self.text_content = content
            self.text_started = self.elapsed
        age = self.elapsed - self.text_started
        if age >= TEXT_FADE_TIMES[-1]:
            return 255
        return round(float(np.interp(age, TEXT_FADE_TIMES, TEXT_FADE_LEVELS)))

    def _atlas_selected(self):
        """Select the pass for the named mode or the independently chosen WHT-1."""
        s = self.state
        return s.white == 0 if s.custom else s.analyzer == 0

    def _heart_selected(self):
        """Identify the named mode that plays the complete enlargement."""
        return not self.state.custom and self.state.analyzer == 2

    def _spiders_selected(self):
        """Identify the named Spider's Net mode for its single entrance pass."""
        return not self.state.custom and self.state.analyzer == 6

    def _spectrum_transition(self, age, wipe, red, white, *, analyzer_change=False):
        """Play the diagonal table before exposing the current analyzer."""
        if age + 1e-8 < wipe.duration:
            cells = wipe.at(age, loop=False)
            return (
                ((cells & 1) > 0).astype(np.float32),
                ((cells & 2) > 0).astype(np.float32),
                "colour_wipe",
            )
        entry_age = age - wipe.duration
        atlas = self.patterns.atlas
        if self._atlas_selected() and entry_age + 1e-8 < atlas.entry_duration:
            return red, atlas.entry(entry_age), "atlas_entry"
        heart = self.patterns.heart_entry
        if analyzer_change and self._heart_selected() and entry_age + 1e-8 < heart.duration:
            return (heart.at(entry_age, loop=False) & 1).astype(np.float32), self.patterns.empty, "heart_entry"
        spiders = self.patterns.spiders
        if analyzer_change and self._spiders_selected() and entry_age + 1e-8 < spiders.entry_duration:
            return spiders.entry_at(entry_age), spiders.white_at(entry_age, selected=True), "spiders_entry"
        return red, white, ""

    def tick(self, elapsed, heights, frame_step, targets, *, surface=None, atlas_targets=None,
             atlas_motion_targets=None, dragon_targets=None, peak_hold_targets=None,
             white_bar_heights=None, white_bar_quiet_s=None, display_notice=""):
        """Resolve precedence and held source frames at one monotonic timestamp."""
        s = self.state
        self.last_elapsed, self.elapsed = self.elapsed, float(elapsed)
        dt = max(0, self.elapsed - self.last_elapsed)
        if s.eq_active and self.elapsed - self.last_action >= 10:
            s.eq_active = False
        if s.dsp_active and self.elapsed - self.club_started >= 10:
            self.cancel_club()
        white_choice = self.patterns.white_choice(s, self.elapsed)
        spiders_white_dt = None
        if white_choice == 6 and s.source != "ALL_OFF":
            spiders_white_dt = dt
            start = self.patterns.spiders_started
            if start is not None:
                normal_age = self.elapsed - start - self.patterns.spiders.entry_duration
                spiders_white_dt = min(dt, max(0.0, normal_age))
        self.patterns.advance(heights, targets, dt, surface=surface, atlas_targets=atlas_targets,
                              atlas_motion_targets=atlas_motion_targets, dragon_targets=dragon_targets,
                              peak_hold_targets=peak_hold_targets,
                              peak_hold_selected=white_choice == 1, spiders_white_dt=spiders_white_dt)
        if s.dsp_active:
            red = white = self.patterns.empty
        elif not s.custom and s.analyzer == 12:
            # Resolve overlays first so a hidden Driving frame cannot replace the held road.
            red = white = None
        else:
            red, white = self.patterns.render(s, self.elapsed, heights, frame_step, targets,
                                              white_bar_heights=white_bar_heights,
                                              white_bar_quiet_s=white_bar_quiet_s)
        info = self.normal_info()
        upper = None
        effect = self.effect
        age = max(0, self.elapsed - self.effect_started)
        lighting = None
        if effect == "opening":
            if age + 1e-8 < RETURN_TIME:
                lighting = opening_lights(age)
                if lighting.brightness:
                    art_age = age - FIRST_LIT_FRAME / RECORDING_FPS
                    cells = self.patterns.opening_center.at(art_age, loop=False)
                    red = ((cells & 1) > 0).astype(np.float32)
                    white = ((cells & 2) > 0).astype(np.float32)
                    upper = self.patterns.opening_upper.at(art_age, loop=False)
                else:
                    red = white = self.patterns.empty
                    upper = self.patterns.sequences["opening_upper"].frames[0]
                info = Info9000("empty")
            elif s.source == "ALL_OFF":
                self.effect = effect = ""
            else:
                red, white, effect = self._spectrum_transition(
                    age - RETURN_TIME, self.patterns.return_wipe, red, white
                )
                release = DSP_RELEASE_TIME
                if self._atlas_selected():
                    release += self.patterns.atlas.entry_duration
                if not effect and (not self.club_pending or age >= release):
                    self.effect = ""
        elif effect in self.patterns.sequences:
            seq = self.patterns.sequences[effect]
            if age < seq.duration:
                cells = seq.at(age, loop=False)
                red = ((cells & 1) > 0).astype(np.float32)
                white = ((cells & 2) > 0).astype(np.float32)
                info = self.source_info(effect, age)
            else:
                self.effect = effect = ""
        elif effect == "memory":
            if age < 0.8:
                info = Info9000(
                    "text", f"EQ Memory{self.memory_slot}" if int(age / 0.4) % 2 == 0 else ""
                )
            else:
                self.effect = effect = ""
        if not self.effect and self.club_pending:
            if s.dsp_linked and s.dsp_enabled and s.sound_field in self.sound_fields:
                self.begin_scene(s.sound_field)
            else:
                self.cancel_club()
        if not effect and s.dsp_active:
            age_club = max(0, self.elapsed - self.club_started)
            red, white = self.sound_fields[s.dsp_scene].render(
                age_club, float(np.max(targets, initial=0)), dt, animate=True
            )
            info = Info9000("dsp", SOUND_FIELDS[s.dsp_scene])
            if self.elapsed < self.dsp_entry_until:
                age_entry = self.elapsed - self.dsp_entry_started
                info = Info9000(
                    "dsp_entry", "DSP調整モード", offset=self.patterns.entry_offset(age_entry)
                )
                upper = self.patterns.cheetah(age_entry)
            effect = "club_disco" if s.club_active else "sound_field"
        if not effect and s.eq_active:
            if self.elapsed < self.entry_until:
                age_entry = self.elapsed - self.entry_started
                info = Info9000(
                    "eq_entry",
                    "EQ調整モード",
                    offset=self.patterns.entry_offset(age_entry),
                )
                upper = self.patterns.cheetah(age_entry)
            elif s.eq_show_band:
                freq = FREQUENCIES[s.eq_band]
                gain = s.eq_gains[s.eq_band]
                value = f"{int(gain):+03d}" if gain == int(gain) else f"{gain:+g}"
                frequency = f"{freq // 1000}kHz" if freq >= 1000 else f"{freq}Hz"
                info = Info9000(
                    "eq_band",
                    frequency,
                    value=value,
                    offset=max(0, int((self.elapsed - self.page_started - 0.8) * 8)),
                )
            elif self.eq_context == "curve":
                info = Info9000("eq", s.eq_name)
            else:
                label = self.mode_label()
                offset = (
                    max(0, int((self.elapsed - self.page_started - 0.8) * 8))
                    if len(label) > 20
                    else 0
                )
                info = Info9000("text", label, offset=offset)
            if self.eq_context in ("curve", "band"):
                red, white = self.patterns.eq_curve(
                    s.eq_gains,
                    s.eq_band if s.eq_show_band else None,
                    pulse=int((self.elapsed - self.page_started) * 4) % 2 == 0,
                )
                if self.eq_sweep_started is not None:
                    age_sweep = self.elapsed - self.eq_sweep_started
                    if age_sweep < 1 / 6:
                        red, white = self.patterns.eq_sweep(
                            self.eq_previous, s.eq_gains, age_sweep, red, white
                        )
                    else:
                        self.eq_sweep_started = None
        if s.source == "ALL_OFF" and not effect:
            red = white = self.patterns.empty
        elif self.wipe_started is not None and not effect:
            age_wipe = self.elapsed - self.wipe_started
            wipe = self.patterns.sequences["colour_wipe"]
            red, white, effect = self._spectrum_transition(age_wipe, wipe, red, white, analyzer_change=True)
            if not effect:
                self.wipe_started = None
        if s.source != "ALL_OFF" and self.elapsed < self.volume_until:
            red, white = volume_frame(s.volume, (self.elapsed - t for t in self.volume_pulses))
            info = Info9000("volume", "Volume", value=f"{s.volume:02d}")
            upper = lighting = None
            effect = "volume"
        if display_notice:
            info = Info9000("notice", display_notice)
            upper = None
        if red is None:
            red, white = self.patterns.render(s, self.elapsed, heights, frame_step, targets)
        else:
            self.patterns.motion["driving"].pause()
        if info.kind == "aux":
            if not self.aux_visible:
                self.aux_started = self.aux_now
                info = replace(info, offset=0)
            self.aux_visible = True
        else:
            self.aux_visible = False
        status = "本体EQ連動" if s.parent_linked and s.parent_connected else "実機表示確認"
        if s.dsp_active:
            name = SOUND_FIELDS[s.dsp_scene]
            status = f"{name}表示確認" if self.club_preview else f"本体DSP連動: {name}"
        self.frame = Visual9000(
            info,
            red,
            white,
            upper,
            effect,
            status,
            dsp_enabled=s.dsp_enabled if s.parent_connected else None,
            source=s.source,
            opening_lights=lighting,
            text_brightness=self._text_brightness(info),
            attenuated=s.attenuated,
        )
        return self.frame


def display_settings_path():
    """Keep runtime preference storage out of source and generated assets."""
    return PROJECT_ROOT / "backups/reference9000_display.json"
