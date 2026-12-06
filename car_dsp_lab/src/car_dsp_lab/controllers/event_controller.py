"""Events operations."""

from __future__ import annotations

import queue
from tkinter import messagebox

from car_dsp_lab.common.audio_constants import TARGET_RATE
from car_dsp_lab.controllers.base_controller import BaseController
from car_dsp_lab.views.theme import AMBER, MINT


class EventController(BaseController):
    def poll(self):
        try:
            while True:
                kind, payload = self.state.events.get_nowait()
                if kind == "live":
                    session, state, message = payload
                    if session is self.state.live:
                        if state == "stopped":
                            self.app.playback.stop()
                        elif state in ("error", "update_error", "setup_required"):
                            self.app.playback.stop()
                            self.view.status.config(text=message, fg=AMBER)
                            if state == "setup_required":
                                self.app.pc_audio.show_pc_setup(message)
                            else:
                                messagebox.showerror("PC音声", message)
                        else:
                            self.view.status.config(text=message, fg=MINT)
                            self.view.file_label.config(text=message)
                elif kind == "device_setup":
                    success, message = payload
                    self.view.status.config(text=message, fg=MINT if success else AMBER)
                    if not success:
                        messagebox.showerror("出力機器の登録", message)
                elif kind == "progress":
                    self.view.status.config(text=payload + "…", fg=MINT)
                else:
                    self.state.busy = False
                    self.view.export_btn.config(state="normal")
                    if kind == "preview":
                        if self.state.preview_dirty:
                            self.view.status.config(text="最新の設定を自動反映しています…", fg=MINT)
                        else:
                            self.state.original, self.state.effect = payload
                            if self.state.player.playing:
                                self.state.player.replace_buffers(*payload)
                            duration = len(self.state.effect) / TARGET_RATE
                            self.view.status.config(
                                text=f"準備完了 · {duration:.1f}秒（余韻を含む） · ヘッドホン推奨",
                                fg=MINT,
                            )
                    elif kind == "export":
                        self.view.status.config(text="WAV保存完了: " + payload, fg=MINT)
                    else:
                        self.view.status.config(text="処理エラー: " + payload, fg=AMBER)
                        messagebox.showerror("処理エラー", payload)
                    if (
                        self.state.preview_dirty
                        and kind != "error"
                        and self.state.pending_apply is None
                    ):
                        self.root.after(0, self.app.settings.apply_live_settings)
        except queue.Empty:
            pass
        self.root.after(50, self.app.events.poll)
