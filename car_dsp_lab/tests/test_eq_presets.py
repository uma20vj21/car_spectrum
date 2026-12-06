"""KBS manual-diagram audit and persistence regressions."""

import unittest

from car_dsp_lab.models.equalizer import EQ_MODELS, migrate_settings, preset_gains
from car_dsp_lab.models.settings_validation import validate_settings
from car_dsp_lab.models.sound_presets import Settings


class EqualizerPresetTests(unittest.TestCase):
    def test_band_levels_match_measured_manual_marks(self):
        # Main segment y-centres measured on the user-supplied p.38 figure.
        # The Flat baseline is 140.5 px; bottom-row diagrams are 217 px lower.
        # Adjacent illustrated levels are approximately 6.8 px apart.
        marks = {
            "Rock": (113.5, 120.5, 134, 147.5, 140.5, 140.5, 140.5, 140.5, 134),
            "Pops": (140.5, 120.5, 133.5, 140.5, 127, 113.5, 133.5, 127, 127),
            "Dance": (127.5, 113.5, 134, 147.5, 154.5, 134, 127.5, 127.5, 120.5),
            "Vocal": (161, 154.5, 147.5, 127, 106.5, 113.5, 120.5, 147.5, 161),
            "Flat": (140.5,) * 9,
        }
        for mode, positions in marks.items():
            with self.subTest(mode=mode):
                gains = preset_gains("kenwood", mode)
                self.assertEqual(len(gains), 9)
                levels = [gain / EQ_MODELS["kenwood"].step_db for gain in gains]
                for level, y in zip(levels, positions):
                    self.assertAlmostEqual(140.5 - level * 6.8, y, delta=0.8)
                validate_settings(Settings(), {"eq_mode": mode, "eq_gains": gains})

    def test_saved_named_preset_refreshes_without_changing_user_curve(self):
        old = {"eq_model": "kenwood", "eq_mode": "Rock", "eq_gains": [4.5] * 9}
        migrated = migrate_settings(old)
        self.assertEqual(migrated["eq_gains"], preset_gains("kenwood", "Rock"))
        self.assertEqual(old["eq_gains"], [4.5] * 9)
        user = {**old, "eq_mode": "User", "eq_gains": [3, 0, -1.5, 0, 0, 0, 1.5, 0, 0]}
        self.assertEqual(migrate_settings(user), user)

    def test_removed_sound_field_preserves_eq_and_other_saved_adjustments(self):
        for key in ("p_studio", "p_jazz", "p_club"):
            with self.subTest(key=key):
                saved = {
                    "preset_key": key,
                    "eq_model": "kenwood",
                    "eq_mode": "User",
                    "eq_gains": [3, 0, -1.5, 0, 0, 0, 1.5, 0, 0],
                    "nuance": "High",
                    "late_pct": 73,
                }
                migrated = migrate_settings(saved)
                self.assertEqual(migrated, {**saved, "preset_key": "k_bypass"})
                self.assertEqual(saved["preset_key"], key)
                validate_settings(Settings(), migrated)

    def test_legacy_named_eq_uses_current_curve_and_legacy_user_keeps_shape(self):
        named = migrate_settings(
            {"eq_model": "pioneer", "eq_mode": "Vocal", "eq_gains": [0] * 13}
        )
        self.assertEqual(named["eq_model"], "kenwood")
        self.assertEqual(named["eq_gains"], preset_gains("kenwood", "Vocal"))
        user = migrate_settings(
            {"eq_model": "pioneer", "eq_mode": "Custom", "eq_gains": [3] * 13}
        )
        self.assertEqual(user["eq_mode"], "User")
        self.assertEqual(user["eq_gains"], (3,) * 9)
