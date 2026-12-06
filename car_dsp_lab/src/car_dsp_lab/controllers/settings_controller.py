"""Settings operations."""

from __future__ import annotations

import json
import logging
from dataclasses import replace

from car_dsp_lab.common.atomic_files import atomic_write
from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.base_controller import BaseController
from car_dsp_lab.models.equalizer import EQ_MODELS, preset_gains
from car_dsp_lab.models.sound_presets import PRESETS, Settings, with_preset
from car_dsp_lab.views.eq_panel import rebuild_bands
from car_dsp_lab.views.theme import AMBER, MINT


class SettingsController(BaseController):
    def slider_changed(self, key, unit):
        value = self.view.slider_vars[key].get()
        self.view.slider_values[key].config(text=f"{value:g} {unit}")
        if not self.state.hydrating:
            self.app.settings.mark_dirty()

    def current_settings(self) -> Settings:
        data = {key: round(var.get()) for key, var in self.view.slider_vars.items()}
        return replace(
            self.state.settings,
            preset_key=self.view.mode_map[self.view.preset_var.get()],
            nuance=self.view.nuance_var.get(),
            room=self.view.room_var.get(),
            position=self.view.position_var.get(),
            eq_model=self.view.eq_model_var.get(),
            eq_mode=self.view.eq_mode_var.get(),
            eq_gains=tuple(var.get() for var in self.view.eq_vars),
            **data,
        )

    def preset_changed(self, event=None):
        key = self.view.mode_map[self.view.preset_var.get()]
        self.state.settings = with_preset(self.current_settings(), key)
        self.state.hydrating = True
        for name, var in self.view.slider_vars.items():
            var.set(getattr(self.state.settings, name))
        self.state.hydrating = False
        self.view.description.config(text=PRESETS[key].description)
        self.view.mode_label.config(text=PRESETS[key].name.upper())
        self.app.settings.mark_dirty()

    def mark_dirty(self):
        if self.state.hydrating:
            return
        self.state.preview_dirty = True
        if self.state.pending_apply is not None:
            self.root.after_cancel(self.state.pending_apply)
        self.state.pending_apply = self.root.after(140, self.app.settings.apply_live_settings)
        self.view.status.config(text="設定を自動反映しています…", fg=MINT)

    def apply_live_settings(self):
        self.state.pending_apply = None
        self.app.files.render_preview()

    def eq_model_changed(self, event=None):
        model = self.view.eq_model_var.get()
        self.state.hydrating = True
        self.view.eq_mode_var.set("Flat")
        rebuild_bands(self.view, model, (0,) * len(EQ_MODELS[model].bands))
        self.state.hydrating = False
        self.mark_dirty()

    def eq_mode_changed(self, event=None):
        gains = preset_gains(self.view.eq_model_var.get(), self.view.eq_mode_var.get())
        self._set_eq_gains(gains)
        self.mark_dirty()

    def _set_eq_gains(self, gains):
        self.state.hydrating = True
        for var, value, gain in zip(self.view.eq_vars, self.view.eq_values, gains):
            var.set(gain)
            value.config(text=f"{gain:+g}")
        self.state.hydrating = False

    def eq_band_changed(self, index):
        self.view.eq_values[index].config(text=f"{self.view.eq_vars[index].get():+g}")
        if self.state.hydrating:
            return
        model = self.view.eq_model_var.get()
        self.view.eq_mode_var.set("User")
        self.mark_dirty()

    def eq_memory(self, slot, save=False):
        path = PROJECT_ROOT / "backups/eq_memories.json"
        try:
            memories = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            key = f"{self.view.eq_model_var.get()}_{slot}"
            if save:
                memories[key] = [var.get() for var in self.view.eq_vars]
                path.parent.mkdir(exist_ok=True)
                atomic_write(path, json.dumps(memories).encode("utf-8"))
                self.view.status.config(text=f"EQをM{slot}に保存しました。", fg=MINT)
            elif key in memories:
                gains = memories[key]
                spec = EQ_MODELS[self.view.eq_model_var.get()]
                if len(gains) != len(spec.bands) or any(
                    not isinstance(gain, (int, float)) or not abs(gain) <= spec.limit * spec.step_db
                    for gain in gains
                ):
                    raise ValueError("保存されたEQの値が不正です。")
                self._set_eq_gains(gains)
                self.view.eq_mode_var.set("User")
                self.mark_dirty()
            else:
                self.view.status.config(text=f"M{slot}は未登録です。", fg=AMBER)
        except (OSError, ValueError, TypeError):
            logging.getLogger(__name__).exception("EQ memory failed")
            self.view.status.config(
                text="EQメモリーを読み書きできません。logsを確認してください。", fg=AMBER
            )
