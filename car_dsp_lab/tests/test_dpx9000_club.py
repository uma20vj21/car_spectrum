"""Club Disco state, one-way sound-field messages and fixed-emitter regressions."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np

from car_dsp_lab.controllers.dpx9000_display import Display9000
from car_dsp_lab.controllers.dpx9000_parent import Parent9000
from car_dsp_lab.models.dpx9000_opening import DSP_RELEASE_TIME, RETURN_TIME
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.models.sound_presets import PRESETS
from car_dsp_lab.processing.dpx9000_club import ClubDisco
from car_dsp_lab.windows import reference_launcher as launcher


def packet(key="k_club", enabled=True):
    """Represent the real backend's version-one snapshot, including optional SFC."""
    return {
        "event": "display_9000",
        "version": 1,
        "dsp_enabled": enabled,
        "sound_field": key,
        "eq": {"enabled": False, "name": "Flat", "gains": [0.0] * 9},
        "playback": {"known": False, "playing": False, "position_s": 0},
    }


class ClubDisplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config, _ = load_reference()

    def display(self):
        """Skip only the normal opening, leaving every other state real."""
        display = Display9000(self.config)
        display.action("skip")
        return display

    def tick(self, display, second, strength=1):
        """Feed the same scalar source strength to the real display state machine."""
        return display.tick(second, [10] * 11, 3, np.full(11, strength))

    def test_initial_club_waits_for_opening_once_then_expires(self):
        d = Display9000(self.config)
        d.receive_parent(packet())
        self.assertTrue(d.club_pending)
        self.assertEqual(self.tick(d, 1).effect, "opening")
        self.assertEqual(self.tick(d, RETURN_TIME).effect, "colour_wipe")
        self.assertTrue(d.club_pending)
        frame = self.tick(d, DSP_RELEASE_TIME + 0.01)
        self.assertEqual(frame.effect, "club_disco")
        self.assertFalse(d.club_pending)
        started = d.club_started
        for second in range(1, 11):
            p = packet()
            p["playback"]["position_s"] = second
            d.receive_parent(p)
            self.tick(d, started + second - 0.01)
            self.assertEqual(d.club_started, started)
        self.assertEqual(self.tick(d, started + 10).effect, "")
        self.assertFalse(d.state.club_active)
        d.receive_parent(packet())
        self.assertFalse(d.state.club_active)

    def test_other_presets_use_their_own_scene_and_disco_is_distinct(self):
        d = self.display()
        for key in PRESETS:
            if key != "k_club":
                d.receive_parent(packet(key))
                self.assertFalse(d.state.club_active, key)
                self.assertTrue(d.state.dsp_active, key)
                self.assertEqual(d.state.dsp_scene, key)
        d.receive_parent(packet())
        self.assertEqual(self.tick(d, 0.7).info.text, "Club Disco")
        d.receive_parent(packet("k_disco"))
        self.assertFalse(d.state.club_active)
        self.assertEqual(d.state.dsp_scene, "k_disco")

    def test_dsp_off_bypass_and_reactivation_do_not_need_preset_change(self):
        d = self.display()
        d.receive_parent(packet(enabled=False))
        self.assertFalse(d.state.club_active)
        d.receive_parent(packet())
        self.assertTrue(d.state.club_active)
        self.tick(d, 1)
        d.receive_parent(packet(enabled=False))
        self.assertNotEqual(self.tick(d, 1.1).effect, "club_disco")
        d.receive_parent(packet())
        self.assertEqual(d.club_started, 1.1)
        self.assertEqual(self.tick(d, 1.2).effect, "club_disco")

    def test_eq_link_off_does_not_disable_dsp_link(self):
        d = self.display()
        d.action("parent")
        self.assertFalse(d.state.parent_linked)
        d.receive_parent(packet())
        self.assertTrue(d.state.club_active)
        self.assertFalse(d.state.parent_linked)

    def test_preview_and_dsp_link_are_independent_and_do_not_write_audio(self):
        d = self.display()
        d.receive_parent(packet("k_hall", False))
        before = json.dumps(d.parent, sort_keys=True)
        d.action("dsp_parent")
        d.action("club")
        self.assertTrue(d.club_preview)
        self.assertEqual(self.tick(d, 1).effect, "club_disco")
        d.receive_parent(packet("k_hall", False))
        self.assertTrue(d.state.club_active)
        self.assertEqual(json.dumps(d.parent, sort_keys=True), before)
        self.assertFalse(d.state.dsp_enabled)
        d.action("skip")
        d.receive_parent(packet())
        self.assertFalse(d.state.club_active)
        d.action("dsp_parent")
        self.assertTrue(d.state.club_active)

    def test_latest_explicit_page_operation_cancels_scene_and_pending(self):
        actions = (
            "eq",
            "eq_preset",
            "eq_band",
            "eq_more",
            "clock",
            "disp",
            "src",
            "mode_next",
            "mode_previous",
            "red",
            "white",
            "opening",
            "skip",
        )
        for action in actions:
            with self.subTest(action=action):
                d = self.display()
                d.receive_parent(packet())
                before = (d.state.analyzer, d.state.red, d.state.white, d.state.custom)
                self.tick(d, 0.7)
                d.action(action)
                self.assertFalse(d.state.club_active)
                self.assertFalse(d.club_pending)
                self.assertNotEqual(self.tick(d, 0.8).effect, "club_disco")
                d.receive_parent(packet())
                self.assertFalse(d.state.club_active)
                if action in ("clock", "disp", "eq", "src", "skip"):
                    self.assertEqual(
                        (d.state.analyzer, d.state.red, d.state.white, d.state.custom), before
                    )
        d = Display9000(self.config)
        d.receive_parent(packet())
        d.action("clock")
        self.assertFalse(d.club_pending)

    def test_all_off_prevents_preview_and_parent_start(self):
        d = self.display()
        d.action("source_ALL_OFF")
        d.action("club")
        self.assertFalse(d.state.club_active)
        d.receive_parent(packet())
        self.assertFalse(d.state.club_active)
        f = self.tick(d, 1)
        self.assertEqual(f.red.sum() + f.white.sum(), 0)

    def test_actual_parent_eq_change_preempts_club(self):
        d = self.display()
        d.receive_parent(packet())
        p = packet()
        p["eq"].update(name="User", gains=[1.5] + [0.0] * 8)
        d.receive_parent(p)
        self.assertFalse(d.state.club_active)
        self.assertEqual(self.tick(d, 1).info.kind, "eq_entry")

    def test_dsp_link_preference_survives_without_persisting_a_scene(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "display.json"
            d = Display9000(self.config, settings_path=path)
            d.action("skip")
            d.action("dsp_parent")
            d.action("club")
            saved = json.loads(path.read_text(encoding="utf8"))
            self.assertFalse(saved["dsp_linked"])
            self.assertNotIn("club_active", saved)
            self.assertNotIn("sound_field", saved)
            reopened = Display9000(self.config, settings_path=path)
            self.assertFalse(reopened.state.dsp_linked)
            self.assertFalse(reopened.state.club_active)


class ClubProtocolTests(unittest.TestCase):
    def test_optional_sound_field_is_atomic_bounded_and_old_packets_still_work(self):
        receiver = Parent9000()
        old = packet()
        del old["sound_field"]
        self.assertTrue(receiver.receive(json.dumps(old)))
        self.assertNotIn("sound_field", receiver.latest()[1])
        for key in PRESETS:
            self.assertTrue(receiver.receive(json.dumps(packet(key))))
            self.assertEqual(receiver.latest()[1]["sound_field"], key)
        generation, good = receiver.latest()
        for bad in (None, [], {}, 1, True, "", "k_unknown", "Club Disco"):
            self.assertFalse(receiver.receive(json.dumps(packet(bad))))
            self.assertEqual(receiver.latest(), (generation, good))

    def test_sender_emits_real_preset_changes_once_without_a_response(self):
        child = Mock()
        child.poll.return_value = None
        settings = SimpleNamespace(eq_mode="Flat", eq_gains=(0.0,) * 9, preset_key="k_disco")
        with patch.object(launcher, "_child", child), patch.object(launcher, "_last_9000", None):
            launcher.sync_reference_9000(settings, False, True)
            settings.preset_key = "k_club"
            launcher.sync_reference_9000(settings, False, True)
            launcher.sync_reference_9000(settings, False, True)
            self.assertEqual(child.stdin.write.call_count, 2)
            p = json.loads(child.stdin.write.call_args.args[0])
            self.assertEqual(p["sound_field"], "k_club")
            self.assertTrue(Parent9000().receive(json.dumps(p)))
            child.stdin.read.assert_not_called()


class ClubArtworkTests(unittest.TestCase):
    def test_emitters_and_known_hollow_shapes_survive_all_poses(self):
        art = ClubDisco()
        for seq in (art.master, art.rest, art.entry, art.motion):
            self.assertFalse((seq.frames[:, art.white_sites] & 1).any())
            self.assertFalse((seq.frames[:, ~art.white_sites] & 2).any())
        # The supplied corrected earcup is a ring, not a filled disc.
        self.assertEqual(int(art.master.frames[0, 15:18, 36:39].sum()), 0)
        self.assertGreater(
            len(np.unique(art.motion.frames.reshape(len(art.motion.frames), -1), axis=0)), 10
        )

    def test_quiet_holds_a_stable_shape_and_resumes_without_restarting_entry(self):
        art = ClubDisco()
        for t in np.arange(0, 2, 1 / 60):
            art.render(t, 1, 1 / 60)
        for t in np.arange(2, 3, 1 / 60):
            a = art.render(t, 0, 1 / 60)
        b = art.render(4, 0, 1)
        np.testing.assert_array_equal(a, b)
        self.assertFalse(art.active)
        old_phase = art.phase
        art.render(4.1, 1, 0.1)
        self.assertTrue(art.active)
        self.assertGreater(art.phase, old_phase)
        for mask in b:
            self.assertTrue(np.isin(mask, [0, 1]).all())

    def test_entry_reveals_from_centre_without_deleting_fixed_emitters(self):
        art = ClubDisco()
        totals = []
        for t in np.arange(0, art.entry.duration, 1 / 60):
            r, w = art.render(t, 0, 1 / 60)
            totals.append(r.sum() + w.sum())
            self.assertTrue(np.isin(r, [0, 1]).all())
            self.assertTrue(np.isin(w, [0, 1]).all())
        self.assertEqual(totals[0], 2048)
        self.assertTrue((np.diff(totals) <= 0).all())


if __name__ == "__main__":
    unittest.main()
