"""Public adjustment buttons must replay entries without changing audio state."""

import json
import os
import unittest
from copy import deepcopy
from unittest.mock import Mock

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame

from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.controllers.reference_controller import ReferenceController
from car_dsp_lab.models.character_scene import load_character_scene
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.views.reference_view import ReferenceRenderer, ReferenceView


class AdjustmentTests(unittest.TestCase):
    """Exercise visible action names and real renderer/controller integration."""

    @classmethod
    def setUpClass(cls):
        """Load the actual display, without opening any audio endpoint."""
        pygame.display.init()
        pygame.font.init()
        cls.config, cls.photo = load_reference()
        cls.scene = load_character_scene(cls.photo.parent / cls.config.character_grid, strict=True)

    def display(self):
        """Start at the normal page with file persistence disabled."""
        display = Display9000(self.config)
        display.action("skip")
        return display

    @staticmethod
    def tick(display, second):
        """Advance the display in silence, including DSP OFF previews."""
        return display.tick(second, [0] * 11, 0, np.zeros(11))

    def test_buttons_restart_entries_and_idle_timeout_includes_entry(self):
        for action in ("dsp", "eq_adjust"):
            with self.subTest(action=action):
                display = self.display()
                display.action(action)
                first = self.tick(display, 0)
                self.assertEqual(
                    first.info.text, "DSP調整モード" if action == "dsp" else "EQ調整モード"
                )
                self.assertIsNotNone(first.upper)
                self.tick(display, 2)
                display.action(action)
                replay = self.tick(display, 2)
                self.assertEqual(replay.info.offset, 0)
                self.assertEqual(replay.info.text, first.info.text)
                self.assertEqual(self.tick(display, 4.49).info.kind, first.info.kind)
                self.assertEqual(
                    self.tick(display, 4.5).info.kind, "dsp" if action == "dsp" else "eq"
                )
                self.tick(display, 11.99)
                self.assertTrue(display.state.dsp_active or display.state.eq_active)
                self.tick(display, 12)
                self.assertFalse(display.state.dsp_active or display.state.eq_active)

    def test_last_button_wins_over_deferred_parent_and_opening(self):
        for sequence in (("dsp", "eq_adjust"), ("eq_adjust", "dsp")):
            display = Display9000(self.config)
            display.receive_parent(
                {
                    "dsp_enabled": True,
                    "sound_field": "k_jazz",
                    "eq": {"enabled": False, "name": "Flat", "gains": [0] * 9},
                }
            )
            self.assertTrue(display.club_pending)
            for action in sequence:
                display.action(action)
            expected = "dsp_entry" if sequence[-1] == "dsp" else "eq_entry"
            self.assertEqual(self.tick(display, 0).info.kind, expected)
            self.assertFalse(display.club_pending)
            self.assertEqual(display.pending_field, "")
            self.assertEqual(display.effect, "")
            self.tick(display, 11)
            self.assertFalse(display.state.dsp_active or display.state.eq_active)
        display = self.display()
        display.action("eq_adjust")
        display.action("opening")
        self.tick(display, 5)
        self.assertFalse(display.state.eq_active)

    def test_exit_cancels_both_modes_and_all_off_rejects_buttons(self):
        display = self.display()
        for action in ("dsp", "eq_adjust"):
            display.action(action)
            display.action("adjust_exit")
            self.assertFalse(display.state.eq_active or display.state.dsp_active)
            self.assertIsNone(self.tick(display, display.elapsed).upper)
        display.action("source_ALL_OFF")
        before = deepcopy(vars(display.state))
        for action in ("dsp", "eq_adjust"):
            display.action(action)
            self.assertEqual(vars(display.state), before)
            self.assertIn("SRC", display.notice)
            self.assertEqual(self.tick(display, 1).red.sum(), 0)

    def test_off_parent_notifications_do_not_freeze_or_restart_manual_preview(self):
        display = self.display()
        parent = {
            "dsp_enabled": False,
            "sound_field": "k_club",
            "eq": {"enabled": False, "name": "Flat", "gains": [0] * 9},
        }
        display.receive_parent(parent)
        original = json.dumps(parent, sort_keys=True)
        display.preview_field = "k_club"
        display.action("dsp")
        a = self.tick(display, 3)
        display.receive_parent(deepcopy(parent))
        b = self.tick(display, 4)
        self.assertNotEqual(
            a.red.tobytes() + a.white.tobytes(), b.red.tobytes() + b.white.tobytes()
        )
        self.assertEqual(display.club_started, 0)
        self.assertFalse(a.dsp_enabled)
        self.assertEqual(json.dumps(parent, sort_keys=True), original)
        self.assertEqual(display.parent, parent)
        self.tick(display, 10)
        self.assertFalse(display.state.dsp_active)

    def test_pause_excludes_wall_time_and_does_not_consume_new_entry(self):
        now = [0.0]
        controller = ReferenceController(
            self.config, no_audio=True, clock=lambda: now[0], output=Mock(no_audio=True)
        )
        try:
            controller.display.action("skip")
            controller.tick()
            controller.paused = True
            controller.display.action("dsp")
            now[0] = 60
            controller.tick()
            controller.paused = False
            controller.tick()
            self.assertEqual(controller.visual.info.kind, "dsp_entry")
            self.assertEqual(controller.display.elapsed, 0)
            now[0] = 62.5
            controller.tick()
            self.assertEqual(controller.visual.info.kind, "dsp")
        finally:
            controller.close()

    def test_mode_buttons_are_literal_and_clickable_on_every_tab_and_size(self):
        controller = ReferenceController(
            self.config, no_audio=True, character_scene=self.scene, output=Mock(no_audio=True)
        )
        try:
            controller.display.action("skip")
            controller.tick()
            view = ReferenceView(
                ReferenceRenderer(self.config, self.photo, character_scene=self.scene)
            )
            wanted = {"vfd_dsp": "DSP", "vfd_eq_adjust": "EQ", "vfd_adjust_exit": "調整終了"}
            for panel in ("display", "eq", "audio"):
                view.panel = panel
                self.assertEqual({k: v for k, v in view.actions(controller) if k in wanted}, wanted)
                for size in ((640, 480), (1280, 904), (1920, 1080)):
                    view.draw(pygame.Surface(size), controller)
                    for action in wanted:
                        rect = next(rect for rect, item in view.buttons if item == action)
                        self.assertEqual(view.action_at(rect.center), action)
                        self.assertTrue(pygame.Rect((0, 0), size).contains(rect))
        finally:
            controller.close()


if __name__ == "__main__":
    unittest.main()
