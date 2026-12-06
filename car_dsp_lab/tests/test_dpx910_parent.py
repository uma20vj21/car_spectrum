"""910 parent DSP lifecycle, independent indicators and continuous artwork."""

import io
import json
import os
import threading
import types
import unittest
from unittest.mock import Mock, patch

from car_dsp_lab.controllers.backend import dispatch
from car_dsp_lab.controllers.dpx910_controller import Controller910
from car_dsp_lab.controllers.dpx910_parent import ParentLink910
from car_dsp_lab.models.dpx910 import Profile910
from car_dsp_lab.views.dpx910_skin import Skin910
from car_dsp_lab.windows import reference_launcher as launcher


class Parent910Tests(unittest.TestCase):
    """Use real message decoding and drawing; no sound hardware is required."""

    def controller(self):
        """Create a silent independent display controller."""
        output = Mock()
        c = Controller910(Profile910(), no_audio=True, clock=lambda: 0, output=output)
        self.addCleanup(c.close)
        return c, output

    def test_unconnected_starts_off_and_only_accepts_boolean_state(self):
        """Strings such as false and integers must never accidentally light DSP."""
        parent = ParentLink910()
        self.assertFalse(parent.dsp_enabled)
        for enabled in (True, False, True):
            self.assertTrue(
                parent.receive(json.dumps({"event": "dsp_state", "version": 1, "enabled": enabled}))
            )
            self.assertIs(parent.dsp_enabled, enabled)
        for invalid in (
            "bad json",
            "[]",
            "null",
            "{}",
            '{"event":"dsp_state","version":true,"enabled":false}',
            '{"event":"dsp_state","version":1.0,"enabled":false}',
            '{"event":"other","version":1,"enabled":false}',
            '{"event":"dsp_state","version":2,"enabled":false}',
            '{"event":"dsp_state","version":1,"enabled":"false"}',
            '{"event":"dsp_state","version":1,"enabled":0}',
        ):
            self.assertFalse(parent.receive(invalid), invalid)
            self.assertTrue(parent.dsp_enabled)

    def test_eof_clears_state_and_requests_normal_exit(self):
        """Parent lifetime still controls child lifetime after adding messages."""
        parent = ParentLink910()
        parent.read(io.StringIO('{"event":"dsp_state","version":1,"enabled":true}\n'))
        self.assertTrue(parent.closed.is_set())
        self.assertFalse(parent.dsp_enabled)

    def test_pipe_publishes_before_eof_without_waiting_for_parent_exit(self):
        """Exercise a real pipe and live reader instead of a decoder-only mock."""
        parent = ParentLink910()
        received = threading.Event()
        receive = parent.receive

        def observed(line):
            """Signal after the reader has published a complete message."""
            accepted = receive(line)
            received.set()
            return accepted

        read_fd, write_fd = os.pipe()
        with (
            os.fdopen(read_fd, encoding="utf-8") as reader,
            os.fdopen(write_fd, "wb") as writer,
            patch.object(parent, "receive", side_effect=observed),
        ):
            worker = parent.start(reader)
            writer.write(b'{"event":"dsp_state","version":1,"enabled":true}\n')
            writer.flush()
            self.assertTrue(received.wait(2))
            self.assertTrue(parent.dsp_enabled)
            self.assertFalse(parent.closed.is_set())
            writer.close()
            worker.join(2)
            self.assertFalse(worker.is_alive())
        self.assertTrue(parent.closed.is_set())
        self.assertFalse(parent.dsp_enabled)

    def test_display_pause_keeps_analyzer_frozen_but_lamp_follows_parent(self):
        """DSP truth must not freeze along with the animation."""
        c, output = self.controller()
        before = c.tick()
        self.assertFalse(before.indicators["dsp"])
        c.handle("display_pause")
        for enabled in (True, False):
            c.set_dsp_enabled(enabled)
            frame = c.tick()
            self.assertIs(frame.indicators["dsp"], enabled)
            self.assertIs(frame.main_cells, before.main_cells)
            self.assertIs(frame.info_pixels, before.info_pixels)
            self.assertIs(frame.numbers, before.numbers)
        output.play.assert_not_called()

    def test_dsp_changes_only_the_lamp_in_all_providers_and_comparison(self):
        """Even a recorded photo cannot leave a burned-in lamp on."""
        c, output = self.controller()
        skin = Skin910(c.profile)
        for provider, index in (("procedural", None), ("manual", None), ("observed", 0)):
            c.provider = provider
            x, y, w, h = (
                c.profile.data["symbols"]["dsp"]["rect"]
                if index is not None
                else skin.selected.prepare((1600, 744))["lamps"]["dsp"][1]
            )
            for overlay in (False, True):
                with self.subTest(provider=provider, overlay=overlay):
                    c.set_dsp_enabled(False)
                    off = skin.render(c.tick(), overlay=overlay).copy()
                    c.set_dsp_enabled(True)
                    on = skin.render(c.tick(), overlay=overlay).copy()
                    import pygame

                    a = pygame.surfarray.array3d(off)
                    b = pygame.surfarray.array3d(on)
                    delta = (a != b).any(axis=2)
                    self.assertTrue(delta[x : x + w, y : y + h].any())
                    delta[x : x + w, y : y + h] = False
                    self.assertFalse(delta.any())
                    self.assertLess(a[x : x + w, y : y + h, 1].max(), 60)
                    self.assertGreater(b[x : x + w, y : y + h, 1].max(), 170)
        output.play.assert_not_called()

    def test_parent_selected_dsp_and_comparison_define_initial_lamp(self):
        """EQ-only, stopped playback and comparison are distinct from DSP ON."""
        for dsp, reference, eq, playing in (
            (False, False, True, True),
            (True, False, False, False),
            (True, False, True, True),
            (True, True, True, True),
        ):
            c = types.SimpleNamespace(
                selection=types.SimpleNamespace(dsp_enabled=dsp, eq_enabled=eq),
                reference=reference,
                playing=playing,
                changed=Mock(),
            )
            with patch.object(launcher, "open_reference_910", return_value="opened") as start:
                dispatch(c, "reference_910", {})
            start.assert_called_once_with(dsp_enabled=dsp and not reference)

    def test_launch_sends_initial_and_changed_states_only(self):
        """A newly opened child receives ON immediately; duplicates do not queue."""
        child = Mock()
        child.poll.return_value = None
        with (
            patch.object(launcher, "_child_910", None),
            patch.object(launcher, "_last_dsp_910", None),
            patch.object(launcher, "_launch", return_value=child),
        ):
            launcher.open_reference_910(True)
            launcher.sync_reference_910(True)
            launcher.sync_reference_910(False)
            messages = [json.loads(call.args[0]) for call in child.stdin.write.call_args_list]
        self.assertEqual(
            messages,
            [
                {"event": "dsp_state", "version": 1, "enabled": True},
                {"event": "dsp_state", "version": 1, "enabled": False},
            ],
        )

    def test_child_closing_never_interrupts_main_audio(self):
        """Handle a broken or already closed pipe without propagating to backend."""
        for error in (BrokenPipeError(), ValueError("closed")):
            child = Mock()
            child.poll.return_value = None
            child.stdin.write.side_effect = error
            with (
                patch.object(launcher, "_child_910", child),
                patch.object(launcher, "_last_dsp_910", None),
            ):
                launcher.sync_reference_910(True)
                self.assertIsNone(launcher._last_dsp_910)


if __name__ == "__main__":
    unittest.main()
