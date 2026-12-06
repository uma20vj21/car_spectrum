"""Pc audio operations."""

from __future__ import annotations

import logging
import threading
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox

from car_dsp_lab.controllers.base_controller import BaseController
from car_dsp_lab.views.theme import AMBER, MINT, MUTED, PANEL
from car_dsp_lab.windows.device_setup import register_output
from car_dsp_lab.windows.playback_session import WindowsInsertSession

LOGGER = logging.getLogger(__name__)


class PCAudioController(BaseController):
    def configure_pc_audio(self):
        if self.state.busy:
            self.view.status.config(
                text="現在の音場計算が終わってからPC音声を開始してください。", fg=AMBER
            )
            return
        if self.state.live is not None:
            self.app.playback.stop()
            return
        self.app.playback.stop()
        session = WindowsInsertSession(
            self.app.settings.current_settings(),
            lambda kind, msg: self.state.events.put(("live", (session, kind, msg))),
        )
        session.set_effect(not self.state.reference)
        self.state.live = session
        self.view.pc_btn.config(text="■ PC音声DSPを停止")
        self.view.play_btn.config(state="disabled")
        self.view.export_btn.config(state="disabled")
        self.view.file_label.config(text="PC再生音 → DSP → Windowsの既定出力")
        self.view.status.config(text="Windowsの既定出力へDSPを準備中…", fg=MINT)
        session.start()

    def show_pc_setup(self, reason):
        dialog = tk.Toplevel(self.root)
        dialog.title("PC音声DSPの初期設定")
        dialog.configure(bg=PANEL)
        dialog.transient(self.root)
        self.view.label(dialog, reason, 11, AMBER, justify="left", wraplength=550).pack(
            padx=20, pady=18
        )
        self.view.label(
            dialog,
            "初期設定後は、入力・出力を選ばず「PC音声DSPを開始」で使えます。\n"
            "Windowsの既定出力に流れる再生音へ効果を加えます。\n"
            "導入手順は docs/WINDOWS_DEFAULT_DSP.md を確認してください。",
            10,
            MUTED,
            justify="left",
        ).pack(padx=20, pady=(0, 14))
        endpoint = (
            (self.state.last_live.setup_endpoint or self.state.last_live.endpoint)
            if self.state.last_live
            else None
        )
        if endpoint is not None:
            self.view.label(
                dialog,
                "機器の登録にはWindowsの管理者確認が表示されます。\n登録時に再生音が一時停止します。",
                10,
                MUTED,
            ).pack(padx=20, pady=5)
            self.view.button(
                dialog, "この出力機器をDSPに登録", lambda: self.register_device(dialog, endpoint)
            ).pack(padx=20, pady=5)
        self.view.button(
            dialog,
            "Equalizer APOの公式導入手順を開く",
            lambda: webbrowser.open("https://sourceforge.net/p/equalizerapo/wiki/Documentation/"),
        ).pack(padx=20, pady=5)
        self.view.button(dialog, "閉じる", dialog.destroy).pack(padx=20, pady=12)

    def register_device(self, dialog, endpoint):
        dialog.destroy()
        self.view.status.config(text="Windowsの管理者確認後、出力機器を登録します…", fg=MINT)

        def work():
            try:
                self.state.events.put(("device_setup", (True, register_output(endpoint))))
            except Exception as error:
                LOGGER.exception("Audio device registration failed")
                self.state.events.put(("device_setup", (False, str(error))))

        threading.Thread(target=work, name="audio-device-setup", daemon=True).start()

    def save_diagnostics(self):
        session = self.state.live or self.state.last_live
        if session is None:
            messagebox.showinfo("音声診断", "PC音声を開始すると診断を保存できます。")
            return
        path = filedialog.asksaveasfilename(
            title="音声診断を保存",
            defaultextension=".json",
            initialfile="audio_diagnostics.json",
            filetypes=[("JSON", "*.json")],
        )
        if path:
            try:
                session.save_diagnostics(path)
                self.view.status.config(
                    text="音声診断を保存しました（音楽データは含みません）。", fg=MINT
                )
            except Exception as error:
                messagebox.showerror("音声診断", str(error))
