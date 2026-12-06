"""Deck-style graphic equalizer controls."""

import tkinter as tk
from tkinter import ttk

from car_dsp_lab.models.equalizer import EQ_MODELS
from car_dsp_lab.views.theme import AMBER, MINT, MUTED, PANEL, TEXT


def build_equalizer(view, parent):
    view.eq_model_var = tk.StringVar(value=view.settings.eq_model)
    view.eq_mode_var = tk.StringVar(value=view.settings.eq_mode)
    selectors = tk.Frame(parent, bg=PANEL)
    selectors.pack(fill="x", padx=15, pady=(10, 6))
    models = ttk.Combobox(
        selectors,
        textvariable=view.eq_model_var,
        values=tuple(EQ_MODELS),
        state="readonly",
        style="Retro.TCombobox",
    )
    models.pack(side="left", fill="x", expand=True, padx=(0, 7))
    models.bind("<<ComboboxSelected>>", view.actions.settings.eq_model_changed)
    view.eq_mode_combo = ttk.Combobox(
        selectors, textvariable=view.eq_mode_var, state="readonly", style="Retro.TCombobox"
    )
    view.eq_mode_combo.pack(side="left", fill="x", expand=True)
    view.eq_mode_combo.bind("<<ComboboxSelected>>", view.actions.settings.eq_mode_changed)
    view.eq_title = view.label(parent, "", 9, MINT)
    view.eq_title.pack(anchor="w", padx=15)
    view.eq_bands = tk.Frame(parent, bg=PANEL)
    view.eq_bands.grid_rowconfigure(0, weight=1)
    view.eq_vars, view.eq_values = [], []
    rebuild_bands(view, view.settings.eq_model, view.settings.eq_gains)
    view.label(parent, "変更は自動反映 · 音色プリセットの曲線は近似値", 9, MUTED).pack(
        side="bottom", anchor="w", padx=15, pady=8
    )
    memory = tk.Frame(parent, bg=PANEL)
    memory.pack(side="bottom", fill="x", padx=12)
    for slot in range(1, 4):
        call = view.button(
            memory, f"M{slot} 呼出", lambda n=slot: view.actions.settings.eq_memory(n)
        )
        call.config(padx=5, pady=3, font=("Yu Gothic UI", 9))
        call.pack(side="left", padx=2)
        save = view.button(
            memory, f"保存{slot}", lambda n=slot: view.actions.settings.eq_memory(n, True)
        )
        save.config(padx=5, pady=3, font=("Yu Gothic UI", 9))
        save.pack(side="left", padx=2)
    view.eq_bands.pack(fill="both", expand=True, padx=10, pady=5)


def rebuild_bands(view, model, gains):
    spec = EQ_MODELS[model]
    for index in range(len(view.eq_vars)):
        view.eq_bands.grid_columnconfigure(index, weight=0)
    for child in view.eq_bands.winfo_children():
        child.destroy()
    view.eq_vars, view.eq_values = [], []
    view.eq_mode_combo.config(values=spec.presets)
    limit = spec.limit * spec.step_db
    text = f"{spec.name} · ±{limit:g} dB / {spec.step_db:g} dB刻み（換算は近似）"
    view.eq_title.config(text=text)
    for index, (frequency, gain) in enumerate(zip(spec.bands, gains)):
        frame = tk.Frame(view.eq_bands, bg=PANEL)
        frame.grid(row=0, column=index, sticky="nsew")
        view.eq_bands.grid_columnconfigure(index, weight=1)
        var = tk.DoubleVar(value=gain)
        view.eq_vars.append(var)
        view.label(
            frame, f"{frequency / 1000:g}k" if frequency >= 1000 else str(frequency), 8, TEXT
        ).pack()
        scale = tk.Scale(
            frame,
            variable=var,
            from_=limit,
            to=-limit,
            resolution=spec.step_db,
            orient="vertical",
            showvalue=False,
            length=150,
            width=9,
            bg=PANEL,
            fg=MINT,
            troughcolor="#315c64",
            highlightthickness=0,
            sliderrelief="flat",
            borderwidth=0,
            command=lambda value, i=index: view.actions.settings.eq_band_changed(i),
        )
        scale.pack(fill="y", expand=True)
        value = view.label(frame, f"{gain:+g}", 8, AMBER)
        value.pack()
        view.eq_values.append(value)
