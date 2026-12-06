"""Small consistent widget factories."""

import tkinter as tk
from car_dsp_lab.views.theme import BG, TEXT, MINT, AMBER


def label(parent, text, size=11, color=TEXT, bold=False, **kw):
    return tk.Label(
        parent,
        text=text,
        bg=parent.cget("bg"),
        fg=color,
        font=("Yu Gothic UI", size, "bold" if bold else "normal"),
        **kw,
    )


def button(parent, text, command, primary=False):
    bg, fg = (MINT, BG) if primary else ("#17414a", TEXT)
    return tk.Button(
        parent,
        text=text,
        command=command,
        bg=bg,
        fg=fg,
        activebackground=AMBER,
        activeforeground=BG,
        relief="flat",
        padx=15,
        pady=8,
        font=("Yu Gothic UI", 10, "bold"),
        cursor="hand2",
    )
