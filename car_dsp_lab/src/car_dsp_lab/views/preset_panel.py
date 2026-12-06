"""Build the preset panel."""

import tkinter as tk
from tkinter import ttk
from car_dsp_lab.models.sound_presets import PRESETS
from car_dsp_lab.views.theme import LINE, TEXT, MUTED, MINT, AMBER


def build_preset_panel(view, right):
    view.label(right, "SELECT A SOUND FIELD", 9, MINT, True).pack(anchor="w", padx=17, pady=(17, 4))
    view.label(right, "当時のプリセット名から選ぶ", 14, TEXT, True).pack(
        anchor="w", padx=17, pady=(0, 12)
    )
    displays = []
    for key, p in PRESETS.items():
        display_name = f"{p.maker.split()[0]}  /  {p.name}"
        displays.append(display_name)
        view.mode_map[display_name] = key
    view.preset_var = tk.StringVar(
        value=next(name for name, key in view.mode_map.items() if key == view.settings.preset_key)
    )
    view.preset_combo = ttk.Combobox(
        right,
        textvariable=view.preset_var,
        values=displays,
        state="readonly",
        style="Retro.TCombobox",
    )
    view.preset_combo.pack(fill="x", padx=17)
    view.preset_combo.bind("<<ComboboxSelected>>", view.actions.settings.preset_changed)
    view.description = view.label(
        right,
        PRESETS[view.settings.preset_key].description,
        10,
        MUTED,
        anchor="w",
        justify="left",
        wraplength=300,
    )
    view.description.pack(fill="x", padx=17, pady=(11, 17))
    tk.Frame(right, bg=LINE, height=1).pack(fill="x", padx=17, pady=(0, 15))
    view.nuance_var = view._choice(
        right, "NUANCE / 効果音の大きさ", ("Low", "Mid", "High"), view.settings.nuance
    )
    view.room_var = view._choice(
        right, "ROOM / スピーカー間隔", ("Small", "Medium", "Large"), view.settings.room
    )
    view.position_var = view._choice(
        right,
        "POSITION / 聴く座席",
        ("All", "Front Right", "Front Left", "Front", "Rear"),
        view.settings.position,
    )
    view.label(
        right,
        "Nuance は効果音量、Room は車室内のスピーカー配置に対応した当時の操作項目です。",
        9,
        MUTED,
        anchor="nw",
        justify="left",
        wraplength=300,
    ).pack(fill="x", padx=17, pady=(7, 18))
    tk.Frame(right, bg=LINE, height=1).pack(fill="x", padx=17)
    view.label(right, "音の作り方", 10, AMBER, True).pack(anchor="w", padx=17, pady=(16, 7))
    view.label(
        right,
        "直音 → 反射タップ → 独立した反響 → 密な残響。\nリア側に効果音を寄せ、ヘッドホン向けに左右へ合成。",
        10,
        TEXT,
        anchor="nw",
        justify="left",
        wraplength=310,
    ).pack(fill="x", padx=17)
    view.label(
        right,
        "※ 実機の内部プログラムを複製したものではありません。",
        9,
        MUTED,
        anchor="nw",
        wraplength=310,
    ).pack(fill="x", padx=17, pady=(18, 16))
