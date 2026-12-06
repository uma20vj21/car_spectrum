"""Spectrum operations."""

from __future__ import annotations
import numpy as np
from car_dsp_lab.common.audio_constants import TARGET_RATE
from car_dsp_lab.views.theme import MUTED, MINT, AMBER
from car_dsp_lab.controllers.base_controller import BaseController


class SpectrumController(BaseController):
    def draw_spectrum(self):
        c = self.view.canvas
        c.delete("all")
        width = max(c.winfo_width(), 400)
        height = max(c.winfo_height(), 175)
        for y in range(4):
            c.create_line(0, (y + 1) * height / 5, width, (y + 1) * height / 5, fill="#153640")
        live_running = self.state.live is not None and self.state.live.running
        data = (
            self.state.player.effect if self.state.player.use_effect else self.state.player.original
        )
        pointer = self.state.player.position
        if live_running and self.state.live.last_block is not None:
            block = self.state.live.last_block
        elif data is not None and self.state.player.playing and pointer < len(data):
            block = data[max(0, pointer - 2048) : pointer]
        else:
            block = None
        if block is not None:
            if len(block) < 2048:
                block = np.pad(block, ((2048 - len(block), 0), (0, 0)))
            else:
                block = block[-2048:]
            spectrum = np.abs(np.fft.rfft(block.mean(axis=1) * np.hanning(2048)))
            rate = (
                self.state.live.endpoint.rate
                if live_running and self.state.live.endpoint
                else TARGET_RATE
            )
            freq = np.fft.rfftfreq(2048, 1 / rate)
            bars = []
            for i in range(42):
                lo, hi = 50 * (160 ** (i / 42)), 50 * (160 ** ((i + 1) / 42))
                select = spectrum[(freq >= lo) & (freq < hi)]
                bars.append(float(np.max(select)) if len(select) else 0)
            values = np.clip(np.log1p(np.array(bars)) / 3.3, 0, 1)
        else:
            values = np.array([0.08 + 0.035 * np.sin(i * 0.63) ** 2 for i in range(42)])
        bar_w = width / 42
        for i, value in enumerate(values):
            bar_h = max(5, value * (height - 16))
            c.create_rectangle(
                i * bar_w + 2,
                height - bar_h,
                (i + 1) * bar_w - 2,
                height,
                fill=AMBER if value > 0.69 else MINT,
                outline="",
            )
        if live_running:
            self.view.time_label.config(text="PC AUDIO / LIVE")
            d = self.state.live.diagnostics()
            signal = "出力信号あり" if d["input_signal_present"] else "出力信号なし"
            applied = "DSP設定反映済み" if d["configuration_applied"] else "DSP設定を更新中"
            self.view.diagnostic_label.config(
                text=f"{applied} · {signal}\nWindows既定: {d['output_device']}\n"
                + (
                    "出力の監視エラー（音声処理とは独立）"
                    if d["monitor_error"]
                    else "再生音 → DSP → 同じ出力機器 · 効果は原音比較で確認"
                ),
                fg=AMBER if d["monitor_error"] else MUTED,
            )
        elif self.state.effect is not None:
            elapsed = pointer / TARGET_RATE if self.state.player.playing else 0
            total = len(self.state.effect) / TARGET_RATE
            self.view.time_label.config(
                text=f"{int(elapsed // 60):02d}:{int(elapsed % 60):02d} / "
                f"{int(total // 60):02d}:{int(total % 60):02d}"
            )
            if self.state.player.stream and not self.state.player.playing:
                self.app.playback.stop()
        self.root.after(65, self.app.spectrum.draw_spectrum)
