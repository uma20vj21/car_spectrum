"""Build the sound controls."""

import tkinter as tk
from tkinter import ttk

from car_dsp_lab.views.eq_panel import build_equalizer
from car_dsp_lab.views.help_text import HELP_TEXT
from car_dsp_lab.views.theme import AMBER, MINT, PANEL, TEXT


def build_sound_controls(view, left):
    tabs = ttk.Notebook(left, style="Retro.TNotebook")
    tabs.pack(fill="both", expand=True)
    sound_tab = tk.Frame(tabs, bg=PANEL)
    notes_tab = tk.Frame(tabs, bg=PANEL)
    eq_tab = tk.Frame(tabs, bg=PANEL)
    tabs.add(sound_tab, text="音場の調整")
    tabs.add(eq_tab, text="グラフィックEQ")
    tabs.add(notes_tab, text="資料と実装の違い")
    build_equalizer(view, eq_tab)
    sliders = tk.Frame(sound_tab, bg=PANEL)
    sliders.pack(fill="both", expand=True, padx=17, pady=14)
    sliders.grid_columnconfigure(0, weight=1)
    sliders.grid_columnconfigure(1, weight=1)
    specs = [
        ("early_pct", "初期反射", 0, 200, "%"),
        ("late_pct", "後期残響", 0, 200, "%"),
        ("echo_pct", "反響の繰り返し", 0, 200, "%"),
        ("rear_pct", "リア効果の量", 0, 200, "%"),
        ("bass_db", "低域 EQ", -6, 6, "dB"),
        ("treble_db", "高域 EQ", -6, 6, "dB"),
        ("compression", "圧縮", 0, 3, "step"),
    ]
    for i, (key, title, lo, hi, unit) in enumerate(specs):
        frame = tk.Frame(sliders, bg=PANEL)
        frame.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0, 18), pady=(0, 10))
        labels = tk.Frame(frame, bg=PANEL)
        labels.pack(fill="x")
        view.label(labels, title, 10, TEXT).pack(side="left")
        value_label = view.label(labels, "", 9, AMBER)
        value_label.pack(side="right")
        view.slider_values[key] = value_label
        var = tk.DoubleVar(value=getattr(view.settings, key))
        view.slider_vars[key] = var
        scale = tk.Scale(
            frame,
            variable=var,
            from_=lo,
            to=hi,
            orient="horizontal",
            showvalue=False,
            resolution=1,
            length=190,
            bg=PANEL,
            fg=MINT,
            troughcolor="#315c64",
            activebackground=MINT,
            highlightthickness=0,
            sliderrelief="flat",
            borderwidth=0,
            command=lambda val, k=key, u=unit: view.actions.settings.slider_changed(k, u),
        )
        scale.pack(fill="x")
        value_label.config(text=f"{getattr(view.settings, key):g} {unit}")

    notes = tk.Text(
        notes_tab,
        wrap="word",
        height=10,
        bg=PANEL,
        fg=TEXT,
        insertbackground=TEXT,
        relief="flat",
        padx=15,
        pady=13,
        font=("Yu Gothic UI", 10),
        spacing2=5,
    )
    notes.insert("1.0", HELP_TEXT)
    notes.configure(state="disabled")
    notes.pack(fill="both", expand=True)
