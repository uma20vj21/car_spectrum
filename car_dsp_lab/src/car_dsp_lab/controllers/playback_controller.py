"""Playback operations."""

from __future__ import annotations

from tkinter import messagebox

from car_dsp_lab.controllers.base_controller import BaseController
from car_dsp_lab.views.theme import AMBER, BG, MINT, TEXT


class PlaybackController(BaseController):
    def toggle_play(self):
        if self.state.live is not None:
            return
        if self.state.player.playing:
            self.app.playback.stop()
            return
        if self.state.original is None or self.state.effect is None:
            self.view.status.config(text="音声の準備が完了するまでお待ちください。", fg=AMBER)
            return
        try:
            self.state.player.play(self.state.original, self.state.effect, not self.state.reference)
            self.view.play_btn.config(text="■ 停止")
            self.view.status.config(
                text="原音を再生中" if self.state.reference else "DSP音を再生中", fg=MINT
            )
        except Exception as e:
            messagebox.showerror(
                "再生エラー",
                f"音声出力を開始できません。\n{e}\n\n出力デバイスと sounddevice のインストールを確認してください。",
            )

    def toggle_compare(self):
        self.state.reference = not self.state.reference
        self.state.player.use_effect = not self.state.reference
        if self.state.live is not None:
            self.state.live.set_effect(not self.state.reference)
        self.view.compare_btn.config(
            text="DSP音に戻す" if self.state.reference else "原音と比較",
            bg=AMBER if self.state.reference else "#17414a",
            fg=BG if self.state.reference else TEXT,
        )
        if self.state.live is not None and self.state.live.running:
            self.view.status.config(
                text="PC音声: 原音" if self.state.reference else "PC音声: DSP音", fg=MINT
            )
        elif self.state.player.playing:
            self.view.status.config(
                text="原音を再生中" if self.state.reference else "DSP音を再生中", fg=MINT
            )

    def stop(self):
        if self.state.pending_apply is not None:
            self.root.after_cancel(self.state.pending_apply)
            self.state.pending_apply = None
        self.state.player.stop()
        if self.state.live is not None:
            self.state.live.stop()
            self.state.last_live = self.state.live
            self.state.live = None
            self.view.pc_btn.config(text="PC音声DSPを開始")
            self.view.play_btn.config(state="normal")
            self.view.export_btn.config(state="normal")
            self.view.file_label.config(
                text="内蔵デモ音 · 12秒"
                if self.state.source_path is None
                else self.state.source_path
            )
        self.view.play_btn.config(text="▶ 再生")
