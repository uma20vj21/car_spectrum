"""Pygame entry and event loop. The existing Windows frontend launches this window."""

import argparse
import logging
import os
import sys
from dataclasses import replace

from car_dsp_lab.common.runtime_logging import configure_logging
from car_dsp_lab.models.reference_config import DEFAULT_CONFIG, load_reference

TITLE = "DPX-9000MJ | reference_9000_01"
LOGGER = logging.getLogger(__name__)


def main(argv=None):
    runtime = configure_logging(filename="reference_9000.log")
    controller = None
    pygame = None
    parser = argparse.ArgumentParser(description="DPX-9000MJ 実写スペアナ試作（仮設定）")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--wav")
    parser.add_argument("--no-audio", action="store_true", help="音声デバイスを開かず同じPCMを解析")
    parser.add_argument("--sync-offset-ms", type=float)
    parser.add_argument("--parent-pipe", action="store_true", help=argparse.SUPPRESS)
    args = argparse.Namespace(no_audio="--no-audio" in (argv or []))
    try:
        args = parser.parse_args(argv)
        config, image = load_reference(args.config)
        if args.sync_offset_ms is not None:
            config = replace(config, sync_offset_ms=args.sync_offset_ms)
            config.validate()
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        import pygame as pg

        pygame = pg
        from car_dsp_lab.controllers.dpx9000_display import display_settings_path
        from car_dsp_lab.controllers.dpx9000_parent import Parent9000
        from car_dsp_lab.controllers.reference_controller import ReferenceController
        from car_dsp_lab.models.character_scene import load_character_scene
        from car_dsp_lab.views.reference_view import ReferenceRenderer, ReferenceView

        scene = load_character_scene(image.parent / config.character_grid)
        controller = ReferenceController(
            config,
            wav=args.wav,
            no_audio=args.no_audio,
            character_scene=scene,
            display_preferences=display_settings_path(),
        )
        if not args.no_audio:
            controller.select("system")
        pygame.display.init()
        pygame.font.init()
        photo_height = round(1280 * config.source_height / config.source_width)
        screen = pygame.display.set_mode((1280, photo_height + 232), pygame.RESIZABLE)
        pygame.display.set_caption(TITLE)
        renderer = ReferenceRenderer(config, image, character_scene=scene)
        view = ReferenceView(renderer)
        from car_dsp_lab.controllers.render_timing import RenderTiming

        timing = RenderTiming()
        keys = {
            pygame.K_p: "system",
            pygame.K_0: "silence",
            pygame.K_1: "tone_100",
            pygame.K_2: "tone_1000",
            pygame.K_3: "tone_8000",
            pygame.K_w: "wav",
            pygame.K_r: "calibrate",
            pygame.K_SPACE: "pause",
            pygame.K_ESCAPE: "quit",
            pygame.K_LEFTBRACKET: "sync_less",
            pygame.K_RIGHTBRACKET: "sync_more",
            pygame.K_s: "vfd_src",
            pygame.K_d: "vfd_disp",
            pygame.K_c: "vfd_clock",
            pygame.K_e: "vfd_eq_adjust",
            pygame.K_m: "vfd_mode_next",
            pygame.K_o: "vfd_opening",
            pygame.K_RETURN: "vfd_skip",
        }
        running = True
        parent = Parent9000()
        parent_generation = 0
        if args.parent_pipe:
            parent.start(sys.stdin)
        LOGGER.info(
            "Reference ready; pygame=%s; driver=%s; no_audio=%s; provenance=%s",
            pygame.version.ver,
            pygame.display.get_driver(),
            args.no_audio,
            config.provenance,
        )
        LOGGER.info("Upper characters=%s", renderer.characters is not None)
        if controller.display.effect == "opening":
            controller.display.effect_started = controller.character_clock.elapsed
        while running and not parent.closed.is_set():
            import time

            work_started = time.perf_counter()
            generation, message = parent.latest()
            if message is not None and generation != parent_generation:
                if "spectrum_response" in message:
                    controller.set_spectrum_response(message["spectrum_response"])
                controller.display.receive_parent(message)
                parent_generation = generation
            for event in pygame.event.get():
                action = None
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.VIDEORESIZE:
                    screen = pygame.display.set_mode(
                        (max(640, event.w), max(480, event.h)), pygame.RESIZABLE
                    )
                elif event.type == pygame.KEYDOWN and not getattr(event, "repeat", False):
                    action = keys.get(event.key)
                elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                    action = view.action_at(event.pos)
                try:
                    if action == "quit":
                        running = False
                    elif action == "pause":
                        controller.paused = not controller.paused
                    elif action == "calibrate":
                        controller.calibration = not controller.calibration
                    elif action and action.startswith("tab_"):
                        view.panel = action[4:]
                    elif action and action.startswith("vfd_"):
                        controller.display.action(action[4:])
                    elif action in ("sync_less", "sync_more"):
                        controller.adjust_sync(-10 if action == "sync_less" else 10)
                    elif action == "open":
                        from car_dsp_lab.windows.file_dialog import choose_file

                        path = choose_file(wav_only=True, owner_title=TITLE)
                        if path:
                            controller.choose_wav(path)
                    elif action:
                        controller.select(action)
                except Exception as error:
                    LOGGER.exception("Reference action %s failed", action)
                    controller.notice = str(error)
            controller.tick()
            view.draw(screen, controller)
            pygame.display.flip()
            timing.finish(work_started, screen.get_size(), controller.display.mode_label())
        return 0
    except Exception as error:
        LOGGER.exception("DPX-9000MJ startup/runtime failure")
        if not args.no_audio:
            import tkinter as tk
            from tkinter import messagebox

            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(
                "DPX-9000MJ",
                f"{error}\n\nlogs/reference_9000.log を確認してください。",
                parent=root,
            )
            root.destroy()
        return 1
    finally:
        if controller:
            controller.close()
        if pygame:
            pygame.quit()
        runtime.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
