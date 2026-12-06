"""Build the playback panel."""

import tkinter as tk

from car_dsp_lab.views.theme import AMBER, BG, DISPLAY, LINE, MINT, MUTED


def build_playback_panel(view, left):
    display = tk.Frame(left, bg=DISPLAY, highlightbackground=LINE, highlightthickness=1)
    display.pack(fill="x")
    line = tk.Frame(display, bg=DISPLAY)
    line.pack(fill="x", padx=15, pady=(11, 0))
    view.label(line, "SFC / SPECTRUM ANALYZER", 9, MINT, True).pack(side="left")
    view.mode_label = view.label(line, "CONCERT HALL", 9, AMBER, True)
    view.mode_label.pack(side="right")
    view.canvas = tk.Canvas(display, height=175, bg=DISPLAY, highlightthickness=0)
    view.canvas.pack(fill="x", padx=14, pady=8)
    view.time_label = view.label(display, "00:00 / 00:12", 9, MUTED, anchor="e")
    view.time_label.pack(fill="x", padx=15, pady=(0, 10))
    controls = tk.Frame(left, bg=BG)
    controls.pack(fill="x", pady=(13, 13))
    view.play_btn = view.button(controls, "▶ 再生", view.actions.playback.toggle_play)
    view.play_btn.pack(side="left", padx=(0, 7))
    view.compare_btn = view.button(controls, "原音と比較", view.actions.playback.toggle_compare)
    view.compare_btn.pack(side="left")
    view.export_btn = view.button(controls, "WAV保存", view.actions.files.export)
    view.export_btn.pack(side="right")

    view.status = view.label(left, "最初のデモ音を準備しています。", 10, MUTED, anchor="w")
    view.status.pack(fill="x", pady=(0, 14))
    diagnostic_row = tk.Frame(left, bg=BG)
    diagnostic_row.pack(fill="x", pady=(0, 8))
    view.diagnostic_label = view.label(
        diagnostic_row, "PC音声の診断: 未開始", 9, MUTED, anchor="w", justify="left", wraplength=400
    )
    view.diagnostic_label.pack(side="left", fill="x", expand=True)
    view.button(diagnostic_row, "診断を保存", view.actions.pc_audio.save_diagnostics).pack(
        side="right"
    )
