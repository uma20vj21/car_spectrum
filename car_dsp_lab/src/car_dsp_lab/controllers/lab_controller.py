"""UI-independent application operations shared with the Windows frontend."""

import json
import logging
import math
import queue
import threading
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np

from car_dsp_lab.audio.audio_files import read_source, source_info, write_wav
from car_dsp_lab.audio.button_sound import ButtonSound
from car_dsp_lab.audio.display_pcm import DisplayPcm
from car_dsp_lab.audio.file_player import Player
from car_dsp_lab.common.atomic_files import atomic_write
from car_dsp_lab.common.paths import PROJECT_ROOT, report_path
from car_dsp_lab.controllers.embedded_service import EmbeddedService
from car_dsp_lab.controllers.radio_controller import RadioController
from car_dsp_lab.models.audio_selection import DSP_CYCLE, AudioSelection
from car_dsp_lab.models.aux_media import AuxMedia, clean_title
from car_dsp_lab.models.display_settings import DPX770_PYGAME, MODE_LABELS, MODES, DisplaySettings
from car_dsp_lab.models.equalizer import (
    EQ_CYCLE,
    EQ_MODELS,
    migrate_curve,
    migrate_settings,
    preset_gains,
)
from car_dsp_lab.models.settings_validation import CHOICES, RANGES, validate_settings
from car_dsp_lab.models.sound_presets import PRESETS, Settings, with_preset
from car_dsp_lab.models.user_settings import UserSettings
from car_dsp_lab.processing.file_renderer import render_audio
from car_dsp_lab.processing.spectrum import Spectrum
from car_dsp_lab.windows.device_setup import AutoRegistration
from car_dsp_lab.windows.media import MediaMonitor
from car_dsp_lab.windows.playback_session import WindowsInsertSession
from car_dsp_lab.windows.spectrum_monitor import SpectrumMonitor

LOGGER = logging.getLogger(__name__)


class LabController:
    def __init__(self, capture=True):
        self.settings = Settings()
        self.selection = AudioSelection()
        self.capture_enabled = capture
        self.button_sound = ButtonSound()
        self.user_settings = UserSettings()
        self.display = DisplaySettings()
        self.player = Player()
        self.radio = RadioController()
        self.live = self.last_live = None
        self.monitor = SpectrumMonitor()
        self.display_pcm = DisplayPcm()
        self.monitor.on_block = lambda data: self._display_capture(self.monitor, data)
        self.embedded = EmbeddedService()
        self.display_context = {"source": "AUX", "provider": "apple", "receiver": {}}
        self.web_media = AuxMedia()
        self.spectrum = Spectrum(bands=9, size=4096, mirrored=False, paired=True)
        self.media = MediaMonitor()
        self.events = queue.Queue()
        self.registration = AutoRegistration(self.events)
        self._setup_poll_at = 0.0
        self.display_notice = {"serial": 0}
        self.source = "pc"
        self.source_path = None
        self.file_loaded = False
        self.duration = 12.0
        self.preview_start, self.preview_length = 0.0, 12.0
        self.original = self.effect = None
        self.reference = False
        self.busy = False
        self.exporting = False
        self.status = "Windowsの再生音を表示します。DSPを開始すると効果が加わります。"
        self.error = None
        self.setup_required = False
        self.version = 0
        self.render_generation = 0
        self.rendering = False
        self.render_lock = threading.Lock()
        self.closed = threading.Event()
        self._loaded_eq_model = "kenwood"
        self._load_settings()
        try:
            self.user_settings = UserSettings.load(
                PROJECT_ROOT / "backups/user_settings.json", self._loaded_eq_model
            )
        except (ValueError, TypeError, OSError, KeyError):
            LOGGER.exception("Saved user settings ignored")
        # Migrate a currently selected user curve from earlier versions.
        if (
            self.settings.eq_mode in ("User", "Custom")
            and self.settings.eq_model not in self.user_settings.eq_curves
        ):
            self.user_settings.store_curve(self.settings.eq_model, self.settings.eq_gains)
        display_path = PROJECT_ROOT / "backups/display_settings.json"
        saved_display = {}
        if display_path.exists():
            try:
                saved_display = json.loads(display_path.read_text("utf-8"))
                self.display = DisplaySettings.load(saved_display)
            except (ValueError, TypeError, OSError):
                LOGGER.exception("Saved display settings ignored")
        legacy_path = PROJECT_ROOT / "backups/reference9000_display.json"
        if isinstance(saved_display, dict) and "analyzer_9000" not in saved_display and legacy_path.exists():
            try:
                previous = json.loads(legacy_path.read_text("utf-8"))
                fields = {name + "_9000": previous[name]
                          for name in ("analyzer", "red", "white", "custom") if name in previous}
                self.display = self.display.update(fields)
            except (ValueError, TypeError, OSError):
                LOGGER.warning("Old 9000 image preferences could not be migrated", exc_info=True)
        if capture:
            self.monitor.start()
            self.media.start()
            if self.selection.eq_active(self.settings):
                self._apply_pc_settings()

    def _load_settings(self):
        path = PROJECT_ROOT / "backups/app_settings.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            try:
                saved = json.loads(path.read_text("utf-8"))
                self.settings = validate_settings(self.settings, migrate_settings(saved))
                self._loaded_eq_model = saved.get("eq_model", "kenwood")
            except (ValueError, TypeError, OSError):
                LOGGER.exception("Saved settings ignored")

    def catalog(self):
        return {
            "presets": [
                {"key": k, "name": v.name,
                 "maker": v.maker, "description": v.description}
                for k, v in PRESETS.items()
            ],
            "eq_models": {k: asdict(v) for k, v in EQ_MODELS.items()},
            "choices": CHOICES,
            "ranges": RANGES,
            "dsp_cycle": DSP_CYCLE,
            "eq_cycle": EQ_CYCLE,
            "spectrum_cycle": MODES,
        }

    def state(self):
        session = self.live
        endpoint = session.endpoint if session and session.endpoint else self.monitor.endpoint
        return {
            "settings": asdict(self.settings),
            "user_settings": asdict(self.user_settings),
            "dsp_enabled": self.selection.dsp_enabled,
            "eq_active": self.selection.eq_active(self.settings),
            "media": self.media.state(),
            "radio": self.radio.state(),
            "display": asdict(self.display),
              "embedded_display": self.embedded.state(),
            "display_notice": dict(self.display_notice),
            "source": self.source,
            "source_path": self.source_path,
            "source_name": (Path(self.source_path).name if self.source_path else "LAB内蔵音")
            if self.source != "pc"
            else "Windows再生音",
            "duration": self.duration,
            "preview_start": self.preview_start,
            "preview_length": self.preview_length,
            "file_loaded": self.file_loaded,
            "position": self.player.position / 48000,
            "playing": self.player.playing,
            "pc_active": session is not None,
            "connected": bool(session and session.connection_state == "connected"),
            "configuration_applied": bool(
                session and session.applied_generation == session.generation
            ),
            "reference": self.reference,
            "busy": self.busy,
            "exporting": self.exporting,
            "status": self.status,
            "error": self.error,
            "setup_required": self.setup_required,
            "registering": self.registration.active is not None,
            "output_name": endpoint.name if endpoint else "出力の接続を待っています",
            "sample_rate": endpoint.rate if endpoint else None,
            "monitor_error": (session.monitor_error if session else self.monitor.monitor_error),
            "revision": self.version,
        }

    def changed(self, message=None):
        if message is not None:
            self.status = message
        self.version += 1

    def update_display(self, patch):
        previous = self.display
        self.display = self.display.update(patch)
        atomic_write(
            PROJECT_ROOT / "backups/display_settings.json",
            json.dumps(asdict(self.display)).encode("utf-8"),
        )
        if previous.mode != self.display.mode:
            self.notice(MODE_LABELS[self.display.mode])
        elif self.display.mode == "custom":
            for attribute, prefix, count in (("blue_pattern", "B", 6), ("white_pattern", "WH", 5)):
                index = getattr(self.display, attribute)
                if getattr(previous, attribute) != index:
                    label = str(index + 1) if index < count else "SCAN" if index == count else "OFF"
                    self.notice(f"{prefix}-{label}")
        self.changed()

    def update_display_context(self, value):
        """Accept the selected frontend source and its current official player."""
        source, provider = value.get("source"), value.get("provider")
        if source not in ("AUX", "TUNER") or provider not in (
            "apple", "spotify", "line", "local", "radio", "community", "direct"
        ):
            raise ValueError("曲情報の取得元が不正です。")
        now = time.monotonic()
        raw = value.get("media", {})
        if not isinstance(raw, dict):
            raise TypeError("曲情報が不正です。")
        receiver = value.get("receiver", {})
        if not isinstance(receiver, dict):
            raise TypeError("表示用の曲情報が不正です。")
        age = raw.get("sample_age_ms", 0)
        age = min(100000, max(0, age)) / 1000 if type(age) in (float, int) and math.isfinite(age) else 4
        self.web_media = AuxMedia.read(raw if raw.get("web") is True else {}, now,
                                       owner="web:" + provider, sampled_at=max(0, now - age))
        self.display_context = {
            "source": source,
            "provider": provider,
            "receiver": {
                name: clean_title(receiver.get(name))
                for name in ("source_label", "radio_title", "radio_status", "notice")
            },
        }
        self.media.prefer(provider)

    def _display_capture(self, owner, data):
        """Observe only the active meter, without rerouting or reproducing audio."""
        if owner is not (self.live or self.monitor):
            return
        rate = owner.endpoint.rate if owner.endpoint is not None else 48000
        self.display_pcm.push(data, rate)

    def sync_embedded(self, spectrum=None):
        """Publish display input and controls outside both audio capture callbacks."""
        self.embedded.select(self.display.model, on_start=self.display.opening_on_start,
                             on_switch=self.display.opening_on_switch)
        if self.display.model == "dpx770":
            return
        now = time.monotonic()
        native = self.media.state()
        media = AuxMedia.read(native, now, sampled_at=self.media.received)
        web = self.web_media
        if web.visible_title(now) or web.visible_artist(now) or web.elapsed(now) is not None:
            media = web
        if self.source != "pc":
            media = AuxMedia.read({
                "available": True, "title": Path(self.source_path).stem if self.source_path else "LAB Demo",
                "app_id": "internal-file", "playing": bool(self.player.playing),
                "position": self.player.position / 48000, "duration": self.duration,
                "timeline_available": True,
            }, now, owner="file")
        packet = {
            "display": asdict(self.display),
            "media": media.wire(),
            "source": self.display_context["source"],
        }
        dsp_enabled = self.selection.dsp_enabled and not self.reference
        if self.display.model == DPX770_PYGAME:
            frame = self.spectrum_frame() if spectrum is None else spectrum
            packet["levels"] = frame["levels"]
            packet["receiver"] = {
                **self.display_context["receiver"],
                "position": self.settings.position,
                "attenuated": native.get("att") is True,
                "dsp_active": dsp_enabled and (self.live is not None or self.player.playing),
                "eq_active": self.settings.eq_mode != "Flat",
            }
            self.embedded.publish(packet)
            return
        bands = EQ_MODELS[self.settings.eq_model].bands
        gains = np.interp(np.log((60, 120, 250, 500, 1000, 2000, 4000, 8000, 16000)),
                          np.log(bands), self.settings.eq_gains).tolist()
        packet["parent"] = {
            "dsp_enabled": dsp_enabled,
            "sound_field": self.settings.preset_key,
            "eq": {"name": self.settings.eq_mode, "gains": gains,
                   "enabled": self.selection.eq_active(self.settings) and not self.reference},
        }
        packet["attenuated"] = native.get("att") is True
        packet["volume_feedback"] = native.get("volume_feedback")
        pcm, rate = self.display_pcm.snapshot()
        self.embedded.publish(packet, pcm, rate)

    def notice(self, text):
        self.display_notice = {"serial": self.display_notice["serial"] + 1, "text": text}

    def update_settings(self, patch):
        if self.exporting:
            raise ValueError("WAVの保存が完了してから設定を変更してください。")
        patch = dict(patch)
        previous = self.settings
        base = self.settings
        if patch.get("preset_key", base.preset_key) == "k_bypass" and any(
            k in patch and patch[k] != getattr(base, k) for k in ("nuance", "dbb_step")
        ):
            raise ValueError("BypassではSFCレベルとDSPバスブーストを調整できません。")
        if "preset_key" in patch and patch["preset_key"] != base.preset_key:
            base = with_preset(base, patch["preset_key"])
        model = patch.get("eq_model", base.eq_model)
        if model not in EQ_MODELS:
            raise ValueError("不明なEQモデルです。")
        if model != base.eq_model:
            patch.setdefault("eq_mode", "Flat")
            if patch["eq_mode"] not in ("User", "Custom"):
                patch.setdefault("eq_gains", (0,) * len(EQ_MODELS[model].bands))
        if "eq_mode" in patch and patch["eq_mode"] not in ("User", "Custom"):
            patch.setdefault("eq_gains", preset_gains(model, patch["eq_mode"]))
        elif patch.get("eq_mode") in ("User", "Custom"):
            patch.setdefault("eq_gains", self.user_settings.curve(model))
        if "eq_gains" in patch and "eq_mode" not in patch:
            patch["eq_mode"] = "User"
        self.settings = validate_settings(base, patch)
        if self.settings.eq_mode in ("User", "Custom"):
            self.user_settings.store_curve(model, self.settings.eq_gains)
            self.user_settings.save(PROJECT_ROOT / "backups/user_settings.json")
        if "preset_key" in patch:
            self.selection.dsp_enabled = True
        atomic_write(
            PROJECT_ROOT / "backups/app_settings.json",
            json.dumps(asdict(self.settings)).encode("utf-8"),
        )
        self.error = None
        if "preset_key" in patch:
            preset = PRESETS[self.settings.preset_key]
            label = preset.name
            self.notice(label)
        elif previous.eq_mode != self.settings.eq_mode:
            self.notice(self.settings.eq_mode)
        else:
            for key, prefix in (("nuance", "SFC"), ("dbb_step", "DBB STEP"),
                                ("position", "POSI"), ("compression", "COMP")):
                value = getattr(self.settings, key)
                if getattr(previous, key) != value:
                    if key == "compression":
                        value = f"STEP{value}" if value else "OFF"
                    self.notice(f"{prefix} {value}")
                    break
        if self.file_loaded and self.source != "pc":
            self.render_preview()
        else:
            self._apply_pc_settings()

    def update_user_settings(self, patch):
        self.user_settings.update(patch)
        self.user_settings.save(PROJECT_ROOT / "backups/user_settings.json")
        self.changed()

    def key_sound(self):
        if self.user_settings.key_sounds:
            self.button_sound.play(post_dsp=self.live is not None)

    def cycle_dsp(self):
        self.update_settings({"preset_key": self.selection.next_mode(self.settings)})

    def dsp_off(self):
        if self.exporting:
            raise ValueError("WAVの保存が完了してから設定を変更してください。")
        self.selection.dsp_enabled = False
        if self.file_loaded and self.source != "pc":
            self.render_preview()
        else:
            self._apply_pc_settings()
        self.notice("DSP OFF")
        self.changed("DSPを停止しました。EQは継続します。")

    def cycle_eq(self):
        index = EQ_CYCLE.index(self.settings.eq_mode)
        self.update_settings({"eq_mode": EQ_CYCLE[(index + 1) % len(EQ_CYCLE)]})

    def cycle_spectrum(self):
        if self.display.model == "dpx9000":
            index = (self.display.analyzer_9000 + 1) % 13
            patch = {"analyzer_9000": index, "custom_9000": False}
            if index < 10:
                patch.update(red_9000=index, white_9000=index)
            self.update_display(patch)
            return
        if self.display.model == "dpx910":
            self.update_display({"analyzer_910": (self.display.analyzer_910 + 1) % 10})
            return
        self.update_display({"mode": MODES[(MODES.index(self.display.mode) + 1) % len(MODES)]})

    def _apply_pc_settings(self):
        effective = self.selection.effective(self.settings)
        if self.live is not None:
            # Keep the same insert alive, including when both effects are flat.
            # Native FIR crossfading handles the transition without a graph restart.
            self.live.request_settings(effective)
        elif self.capture_enabled and (
            self.selection.dsp_enabled or self.selection.eq_active(self.settings)
        ):
            self.player.stop()
            self.source = "pc"
            self.monitor.paused.set()
            session = WindowsInsertSession(
                effective, lambda kind, message: self.events.put(("live", session, kind, message))
            )
            session.on_block = lambda data: self._display_capture(session, data)
            session.set_effect(not self.reference)
            self.live = session
            self.setup_required = False
            session.start()
        self.changed("EQと音場を反映しました。")

    def stop_pc(self):
        if self.live is not None:
            session, self.live = self.live, None
            session.stop()
            self.last_live = session
        self.monitor.paused.clear()

    def toggle_pc(self):
        if self.exporting:
            raise ValueError("WAVの保存が完了してからPC音声へ切り替えてください。")
        self.selection.dsp_enabled = not self.selection.dsp_enabled
        self.source = "pc"
        self.error = None
        self._apply_pc_settings()
        self.notice(
            PRESETS[self.settings.preset_key].name if self.selection.dsp_enabled else "DSP OFF"
        )
        self.changed(
            "音場を開始しました。"
            if self.selection.dsp_enabled
            else "音場を停止しました。EQは継続します。"
        )

    def toggle_compare(self):
        self.reference = not self.reference
        self.player.use_effect = not self.reference
        if self.live is not None:
            self.live.set_effect(not self.reference)
        self.changed("原音と比較中" if self.reference else "DSP音に戻しました")

    def select_source(self, source):
        if self.exporting:
            raise ValueError("WAVの保存が完了してから音源を変更してください。")
        if source not in ("pc", "file", "demo"):
            raise ValueError("不明な音源です。")
        self.stop_pc()
        self.selection.dsp_enabled = False
        self.player.stop()
        self.source = source
        self.radio.stop()
        with self.render_lock:
            self.render_generation += 1
        self.busy = False
        self.changed(
            "Windows再生音を表示します。" if source == "pc" else "音源を選択してください。"
        )

    def open_file(self, path):
        duration, _, _ = source_info(path)
        if duration <= 0:
            raise ValueError("空の音声ファイルです。")
        self.select_source("file")
        self.source_path, self.duration = str(Path(path).resolve()), duration
        self.preview_start = 0.0
        self.file_loaded = True
        self.render_preview()

    def use_demo(self):
        self.select_source("demo")
        self.source_path, self.duration = None, 12.0
        self.preview_start = 0.0
        self.file_loaded = True
        self.render_preview()

    def set_preview(self, start, length):
        start, length = float(start), float(length)
        if not math.isfinite(start) or not math.isfinite(length):
            raise ValueError("開始位置と長さは数値で指定してください。")
        if not 0 <= start < self.duration or not 5 <= length <= 30:
            raise ValueError("開始位置を曲の長さ以内、プレビューを5〜30秒にしてください。")
        self.preview_start, self.preview_length = start, length
        if self.file_loaded and self.source != "pc":
            self.render_preview()
        else:
            self.changed()

    def render_preview(self):
        self.busy = True
        self.changed("プレビューを準備中…")
        with self.render_lock:
            self.render_generation += 1
            if self.rendering:
                return
            self.rendering = True

        def work():
            while not self.closed.is_set():
                with self.render_lock:
                    generation = self.render_generation
                    settings, path = self.selection.effective(self.settings), self.source_path
                    start, length = self.preview_start, self.preview_length
                try:
                    samples = read_source(path, start, length)
                    result = render_audio(samples, settings)
                    self.events.put(("preview", generation, result))
                except Exception as error:
                    LOGGER.exception("Preview failed")
                    self.events.put(("preview_error", generation, str(error)))
                with self.render_lock:
                    if generation == self.render_generation:
                        self.rendering = False
                        return
            with self.render_lock:
                self.rendering = False

        threading.Thread(target=work, name="file-preview", daemon=True).start()

    def toggle_play(self):
        if self.source == "pc":
            raise ValueError("音声ファイルまたはLAB内蔵音を選択してください。")
        if self.player.playing:
            self.player.stop()
            self.changed("再生を停止しました。")
            return
        if self.original is None or self.effect is None or self.busy:
            raise ValueError("音声の準備が完了するまでお待ちください。")
        self.player.play(self.original, self.effect, not self.reference)
        self.changed("原音を再生中" if self.reference else "DSP音を再生中")

    def eq_memory(self, slot, save=False):
        if slot not in (1, 2, 3):
            raise ValueError("EQメモリーは1〜3を選択してください。")
        path = PROJECT_ROOT / "backups/eq_memories.json"
        memories = json.loads(path.read_text("utf-8")) if path.exists() else {}
        key = f"{self.settings.eq_model}_{slot}"
        if save:
            memories[key] = self.settings.eq_gains
            atomic_write(path, json.dumps(memories).encode("utf-8"))
            self.changed(f"EQをM{slot}に保存しました。")
        elif key in memories:
            self.update_settings({"eq_gains": memories[key]})
        else:
            legacy = next(
                (
                    m
                    for m in dict.fromkeys((self._loaded_eq_model, "dpx7000", "pioneer"))
                    if m != "kenwood" and f"{m}_{slot}" in memories
                ),
                None,
            )
            if legacy:
                self.update_settings(
                    {"eq_gains": migrate_curve(legacy, memories[f"{legacy}_{slot}"])}
                )
            else:
                self.changed(f"M{slot}は未登録です。")

    def export(self, path):
        if self.source == "pc" or not self.file_loaded or self.busy:
            raise ValueError("音声ファイルの準備が完了してから保存してください。")
        source_path, settings = self.source_path, self.selection.effective(self.settings)
        self.busy = True
        self.exporting = True
        self.changed("曲全体をWAVに保存中…")

        def work():
            try:
                samples = read_source(source_path, 0, None)
                _, effected = render_audio(samples, settings)
                write_wav(path, effected)
                self.events.put(("export", path))
            except Exception as error:
                LOGGER.exception("Export failed")
                self.events.put(("export_error", str(error)))

        threading.Thread(target=work, name="file-export", daemon=True).start()

    def diagnostics(self):
        session = self.live or self.last_live
        report = (
            session.diagnostics()
            if session
            else {
                "mode": "spectrum-monitor",
                "settings": asdict(self.settings),
                "output_device": self.state()["output_name"],
                "monitor_error": self.monitor.monitor_error,
            }
        )
        report["radio"] = self.radio.state()
        path = report_path(f"audio_diagnostics_{time.strftime('%Y%m%d_%H%M%S')}.json")
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        self.changed(f"診断を保存しました: {path.name}")
        return str(path)

    def register_device(self):
        session = self.live or self.last_live
        endpoint = (
            (session.setup_endpoint or session.endpoint) if session else self.monitor.endpoint
        )
        if endpoint is None:
            raise ValueError("Windowsの既定出力が見つかりません。")
        self.registration.observe(endpoint, retry=True)

    def poll(self):
        if (
            self.capture_enabled
            and not self.closed.is_set()
            and time.monotonic() >= self._setup_poll_at
        ):
            self._setup_poll_at = time.monotonic() + 1
            endpoint = (
                self.live.endpoint if self.live and self.live.endpoint else self.monitor.endpoint
            )
            self.registration.observe(endpoint)
        while True:
            try:
                action, error = self.media.results.get_nowait()
            except queue.Empty:
                break
            self.error = error
            self.changed(
                error
                or {
                    "toggle": "Apple Musicの再生を切り替えました。",
                    "next": "次の曲へ切り替えました。",
                    "previous": "前の曲へ切り替えました。",
                    "volume_up": "Windows出力の音量を上げました。",
                    "volume_down": "Windows出力の音量を下げました。",
                    "att": "ATTをオンにしました。" if self.media.state().get("att")
                    else "ATTを解除しました。",
                }.get(action, "音声操作が完了しました。")
            )
        while True:
            try:
                item = self.events.get_nowait()
            except queue.Empty:
                return
            kind = item[0]
            if kind == "live":
                _, session, state, message = item
                if session is not self.live:
                    continue
                if state in ("error", "setup_required", "update_error", "stopped"):
                    self.stop_pc()
                    if state != "stopped":
                        self.error = message
                        self.setup_required = state == "setup_required"
                        if self.setup_required:
                            self.registration.observe(session.setup_endpoint)
                self.changed(message)
            elif kind == "preview":
                if item[1] != self.render_generation:
                    continue
                self.busy = False
                if self.source == "pc":
                    self.changed()
                    continue
                self.original, self.effect = item[2]
                if self.player.playing:
                    self.player.replace_buffers(self.original, self.effect)
                self.error = None
                self.changed("プレビューの準備が完了しました。")
            elif kind == "preview_error":
                if item[1] != self.render_generation or self.source == "pc":
                    continue
                self.busy = False
                self.error = item[2]
                self.changed(item[2])
            elif kind in ("task_error", "export_error"):
                if kind == "export_error":
                    self.exporting = self.busy = False
                self.error = item[1]
                self.changed(item[1])
            elif kind == "export":
                self.exporting = self.busy = False
                self.changed(f"WAV保存完了: {item[1]}")
            elif kind == "registration_started":
                self.error = None
                self.changed(f"「{item[1]}」を自動登録中… Windowsの管理者確認を許可してください。")
            elif kind == "registration_error":
                self.registration.active = None
                self.setup_required = True
                self.error = item[1]
                self.changed(item[1])
            elif kind == "registered":
                self.registration.active = None
                self.setup_required = False
                self.error = None
                if self.source == "pc" and not self.closed.is_set():
                    self._apply_pc_settings()
                self.changed(item[1])

    def spectrum_frame(self):
        monitor = self.live or self.monitor
        data = monitor.last_block
        if (
            data is None
            or monitor.endpoint is None
            or time.monotonic() - monitor.last_capture_time > 0.3
        ):
            return {"levels": [0.0] * 18, "peak": 0.0}
        # A short capture callback padded to 4096 samples loses energy at the
        # Hann window's edge. Analyse the captured history, as 9000/910 do.
        rate = monitor.endpoint.rate
        if time.monotonic() - self.display_pcm.updated <= 0.25:
            data, rate = self.display_pcm.snapshot()
        levels, peak = self.spectrum.levels(data, rate, gain_db=self.display.spectrum_gain_db,
                                            response=self.display.spectrum_response)
        return {"levels": levels, "peak": peak}

    def close(self):
        self.closed.set()
        self.embedded.close()
        self.radio.close()
        self.player.stop()
        self.stop_pc()
        self.monitor.stop()
        self.media.close()
        self.button_sound.close()
