"""910MD Pygame window, launched independently by the Windows settings selector."""

import argparse
import logging
import os
import sys
import time

from car_dsp_lab.audio.reference_audio import read_wav
from car_dsp_lab.common.runtime_logging import configure_logging
from car_dsp_lab.models.dpx910 import ASSETS, Profile910

TITLE = "DPX-910MD | 表示試作"
LOGGER = logging.getLogger(__name__)


def main(argv=None):
    runtime = configure_logging(filename="reference_910.log")
    controller = pg = None
    parser = argparse.ArgumentParser(description="DPX-910MD 表示試作")
    parser.add_argument("--profile", default=str(ASSETS / "profile.json"))
    parser.add_argument("--no-audio", action="store_true")
    parser.add_argument("--parent-pipe", action="store_true")
    parser.add_argument("--wav")
    args = argparse.Namespace(no_audio="--no-audio" in (argv or []))
    try:
        args = parser.parse_args(argv)
        profile = Profile910(args.profile)
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        import pygame

        pg = pygame
        from car_dsp_lab.controllers.dpx910_controller import Controller910
        from car_dsp_lab.controllers.dpx910_input import Input910
        from car_dsp_lab.controllers.dpx910_parent import ParentLink910
        from car_dsp_lab.views.dpx910_skin import Skin910
        from car_dsp_lab.views.dpx910_view import View910

        pg.display.init()
        pg.font.init()
        screen = pg.display.set_mode((1280, 850), pg.RESIZABLE)
        pg.display.set_caption(TITLE)
        view = View910(Skin910(profile))
        controller = Controller910(profile, no_audio=args.no_audio)
        if args.wav:
            controller.wav = read_wav(args.wav)
        if not args.no_audio:
            try:
                controller.select_input("system")
            except Exception as error:
                LOGGER.exception("910 PC audio unavailable")
                controller.notice = f"PC音声を取得できませんでした。{error}"
        parent = ParentLink910() if args.parent_pipe else None
        if args.parent_pipe:
            parent.start(sys.stdin)
        frame_clock = pg.time.Clock()
        inputs = Input910()
        running = True
        LOGGER.info(
            "910 ready; 18x26 cells; 10 modes; procedural approximations; no_audio=%s",
            args.no_audio,
        )
        while running and not (parent and parent.closed.is_set()):
            for event in pg.event.get():
                action = None
                duration = 0
                if event.type == pg.QUIT:
                    running = False
                elif event.type == pg.VIDEORESIZE:
                    screen = pg.display.set_mode(
                        (max(800, event.w), max(600, event.h)), pg.RESIZABLE
                    )
                else:
                    action, duration = inputs.handle(event, view, time.monotonic())
                try:
                    if action == "quit":
                        running = False
                    elif action == "open":
                        from car_dsp_lab.windows.file_dialog import choose_file

                        path = choose_file(wav_only=True, owner_title=TITLE)
                        if path:
                            controller.choose_wav(path)
                    elif action:
                        controller.handle(action, duration)
                except Exception as error:
                    LOGGER.exception("910 action failed: %s", action)
                    controller.notice = str(error)
            if parent:
                controller.set_dsp_enabled(parent.dsp_enabled)
                controller.set_spectrum_response(parent.response)
            controller.tick()
            view.draw(screen, controller)
            pg.display.flip()
            frame_clock.tick(60)
        return 0
    except Exception as error:
        LOGGER.exception("910 startup/runtime failure")
        if not args.no_audio:
            import tkinter as tk
            from tkinter import messagebox

            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(
                "DPX-910MD", f"{error}\n\nlogs/reference_910.log を確認してください。", parent=root
            )
            root.destroy()
        return 1
    finally:
        if controller:
            controller.close()
        if pg:
            pg.quit()
        runtime.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
