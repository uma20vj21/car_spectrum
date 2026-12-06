"""Main view: constructs widgets and binds explicit controller actions."""

import tkinter as tk
from tkinter import ttk

from car_dsp_lab.views.playback_panel import build_playback_panel
from car_dsp_lab.views.preset_panel import build_preset_panel
from car_dsp_lab.views.sound_controls import build_sound_controls
from car_dsp_lab.views.source_panel import build_source_panel
from car_dsp_lab.views.theme import BG, LINE, MINT, MUTED, PANEL, TEXT, configure_style
from car_dsp_lab.views.widgets import button, label


class MainWindow:
    label = staticmethod(label)
    button = staticmethod(button)

    def __init__(self, root, settings, actions):
        self.root, self.settings, self.actions = root, settings, actions
        self.mode_map = {}
        self.slider_vars, self.slider_values = {}, {}
        root.title("90s CAR DSP LAB v2.5 — Windows default output")
        root.geometry("1120x800")
        root.minsize(890, 650)
        root.configure(bg=BG)
        configure_style()
        top = tk.Frame(self.root, bg=BG)
        top.pack(fill="x", padx=26, pady=(19, 10))
        self.label(top, "▥  CAR AUDIO  /  DSP LAB", 12, MINT, True).pack(side="left")
        self.label(top, "1990s sound field study  ·  stereo headphone preview", 9, MUTED).pack(
            side="right"
        )
        self.label(
            self.root, "音場の反射と残響を、曲で聴き比べる", 21, TEXT, True, anchor="w"
        ).pack(fill="x", padx=26, pady=(0, 11))

        build_source_panel(self)
        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=26)
        body.grid_columnconfigure(0, weight=3)
        body.grid_columnconfigure(1, weight=2)
        body.grid_rowconfigure(0, weight=1)
        left = tk.Frame(body, bg=BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        right = tk.Frame(body, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
        right.grid(row=0, column=1, sticky="nsew")

        build_playback_panel(self, left)
        build_sound_controls(self, left)
        build_preset_panel(self, right)

    def _choice(self, parent, title, values, initial):
        self.label(parent, title, 9, MUTED, True).pack(anchor="w", padx=17, pady=(0, 4))
        var = tk.StringVar(value=initial)
        cb = ttk.Combobox(
            parent, textvariable=var, values=values, state="readonly", style="Retro.TCombobox"
        )
        cb.pack(fill="x", padx=17, pady=(0, 16))
        cb.bind("<<ComboboxSelected>>", lambda e: self.actions.settings.mark_dirty())
        return var
