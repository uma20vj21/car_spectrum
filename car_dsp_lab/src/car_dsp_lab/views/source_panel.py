"""Build the source panel."""

import tkinter as tk

from car_dsp_lab.views.theme import LINE, MUTED, PANEL, TEXT


def build_source_panel(view):
    source_bar = tk.Frame(view.root, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
    source_bar.pack(fill="x", padx=26, pady=(0, 13))
    row = tk.Frame(source_bar, bg=PANEL)
    row.pack(fill="x", padx=14, pady=11)
    view.button(row, "曲を開く", view.actions.files.open_file).pack(side="left")
    view.button(row, "内蔵デモ", view.actions.files.use_demo).pack(side="left", padx=7)
    view.pc_btn = view.button(row, "PC音声DSPを開始", view.actions.pc_audio.configure_pc_audio)
    view.pc_btn.pack(side="left")
    view.file_label = view.label(row, "内蔵デモ音 · 12秒", 10, MUTED, anchor="w")
    view.file_label.pack(side="left", fill="x", expand=True, padx=12)
    view.label(row, "開始", 9, MUTED).pack(side="left")
    view.start = tk.Spinbox(
        row,
        from_=0,
        to=9999,
        increment=1,
        width=5,
        bg="#173a44",
        fg=TEXT,
        buttonbackground=LINE,
        insertbackground=TEXT,
        relief="flat",
    )
    view.start.pack(side="left", padx=5)
    view.label(row, "秒 / 試聴", 9, MUTED).pack(side="left")
    view.length = tk.Spinbox(
        row,
        from_=5,
        to=30,
        increment=5,
        width=4,
        bg="#173a44",
        fg=TEXT,
        buttonbackground=LINE,
        insertbackground=TEXT,
        relief="flat",
    )
    view.length.delete(0, "end")
    view.length.insert(0, "15")
    view.length.pack(side="left", padx=5)
    view.label(row, "秒", 9, MUTED).pack(side="left")
    for spinbox in (view.start, view.length):
        spinbox.config(command=view.actions.settings.mark_dirty)
        spinbox.bind("<Return>", lambda event: view.actions.settings.mark_dirty())
        spinbox.bind("<FocusOut>", lambda event: view.actions.settings.mark_dirty())
