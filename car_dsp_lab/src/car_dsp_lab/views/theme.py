"""Shared colors and native ttk styling."""

from tkinter import ttk

BG = "#071921"
PANEL = "#0d2a34"
DISPLAY = "#081c25"
LINE = "#32616a"
TEXT = "#dcefed"
MUTED = "#a3c0bf"
MINT = "#67e1c6"
AMBER = "#edb276"


def configure_style():
    style = ttk.Style()
    style.theme_use("clam")
    style.configure(
        "Retro.TCombobox",
        fieldbackground="#173a44",
        background="#173a44",
        foreground=TEXT,
        arrowcolor=MINT,
        bordercolor=LINE,
        lightcolor=LINE,
        darkcolor=LINE,
        padding=7,
    )
    style.map(
        "Retro.TCombobox",
        fieldbackground=[("readonly", "#173a44")],
        foreground=[("readonly", TEXT)],
    )
    style.configure("Retro.TNotebook", background=BG, borderwidth=0)
    style.configure("Retro.TNotebook.Tab", background="#173942", foreground=MUTED, padding=(18, 9))
    style.map(
        "Retro.TNotebook.Tab", background=[("selected", PANEL)], foreground=[("selected", MINT)]
    )
