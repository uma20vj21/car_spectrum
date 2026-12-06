"""Mode cycling, legacy curve migration and automatic registration lifecycle."""

import json
import queue
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from car_dsp_lab.controllers.backend import dispatch
from car_dsp_lab.controllers.lab_controller import LabController
from car_dsp_lab.models.display_settings import MODES
from car_dsp_lab.models.equalizer import EQ_CYCLE, migrate_settings
from car_dsp_lab.models.windows_output import DefaultEndpoint, RegistrationRequired, SetupRequired
from car_dsp_lab.windows.device_setup import AutoRegistration


class ControlTests(unittest.TestCase):
    def test_att_replies_keep_controller_alive_and_process_later_commands(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("car_dsp_lab.controllers.lab_controller.PROJECT_ROOT", Path(folder)),
        ):
            lab = LabController(capture=False)
            try:
                for active, message in ((True, "ATTをオンにしました。"),
                                        (False, "ATTを解除しました。")):
                    with patch.object(lab.media, "state", return_value={"att": active}):
                        lab.media.results.put(("att", None))
                        lab.poll()
                        self.assertEqual(lab.status, message)
                        self.assertIsNone(lab.error)
                        self.assertFalse(lab.closed.is_set())
                lab.media.results.put(("att", "出力が変更されました。"))
                lab.poll()
                self.assertEqual(lab.error, "出力が変更されました。")
                lab.media.results.put(("volume_up", None))
                lab.poll()
                self.assertIsNone(lab.error)
                self.assertEqual(lab.status, "Windows出力の音量を上げました。")
                dispatch(lab, "eq_cycle", {})
                self.assertEqual(lab.settings.eq_mode, "User")
                lab.media.results.put(("future_command", None))
                lab.poll()
                self.assertFalse(lab.closed.is_set())
            finally:
                lab.close()

    def test_cycles_keep_dsp_user_curve_and_generate_only_operation_notices(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("car_dsp_lab.controllers.lab_controller.PROJECT_ROOT", Path(folder)),
        ):
            lab = LabController(capture=False)
            try:
                self.assertEqual(lab.display_notice, {"serial": 0})
                curve = (3, 0, -1.5, 0, 0, 0, 0, 0, 0)
                lab.update_settings({"eq_gains": curve, "preset_key": "k_hall"})
                visited = []
                for _ in EQ_CYCLE:
                    dispatch(lab, "eq_cycle", {})
                    visited.append(lab.settings.eq_mode)
                    self.assertEqual(lab.settings.preset_key, "k_hall")
                    self.assertTrue(lab.selection.dsp_enabled)
                self.assertEqual(tuple(visited), EQ_CYCLE)
                self.assertEqual(lab.settings.eq_gains, curve)
                serial = lab.display_notice["serial"]
                lab.poll()
                self.assertEqual(lab.display_notice["serial"], serial)
                original = lab.display.mode
                visited = []
                for _ in MODES:
                    dispatch(lab, "spectrum_cycle", {})
                    visited.append(lab.display.mode)
                self.assertEqual(set(visited), set(MODES))
                self.assertEqual(lab.display.mode, original)
                self.assertEqual(lab.settings.eq_gains, curve)
                self.assertEqual(lab.display_notice["serial"], serial + len(MODES))
                lab.update_display({"mode": "custom"})
                lab.update_display({"blue_pattern": 6})
                self.assertEqual(lab.display_notice["text"], "B-SCAN")
                lab.update_display({"white_pattern": 6})
                self.assertEqual(lab.display_notice["text"], "WH-OFF")
            finally:
                lab.close()

    def test_legacy_user_curve_migrates_without_losing_other_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "backups").mkdir()
            old = {
                "eq_model": "dpx7000",
                "eq_mode": "User",
                "eq_gains": [12, 4, 2, -1, 0, 0, 0, 0, 0],
                "nuance": "High",
            }
            (root / "backups/app_settings.json").write_text(json.dumps(old))
            (root / "backups/user_settings.json").write_text(
                json.dumps(
                    {
                        "key_sounds": False,
                        "eq_curves": {"dpx7000": old["eq_gains"], "kenwood": [0] * 9},
                    }
                )
            )
            with patch("car_dsp_lab.controllers.lab_controller.PROJECT_ROOT", root):
                lab = LabController(capture=False)
                try:
                    self.assertEqual(lab.settings.eq_model, "kenwood")
                    self.assertEqual(lab.settings.nuance, "High")
                    self.assertEqual(lab.settings.eq_gains[:4], (9, 4.5, 1.5, -1.5))
                    self.assertEqual(lab.user_settings.curve("kenwood"), lab.settings.eq_gains)
                    self.assertFalse(lab.user_settings.key_sounds)
                    self.assertEqual(lab.display_notice, {"serial": 0})
                    (root / "backups/eq_memories.json").write_text(
                        json.dumps({"dpx7000_1": old["eq_gains"], "pioneer_1": [0] * 13})
                    )
                    lab.eq_memory(1)
                    self.assertEqual(lab.settings.eq_gains[:4], (9, 4.5, 1.5, -1.5))
                finally:
                    lab.close()
        pioneer = migrate_settings(
            {"eq_model": "pioneer", "eq_mode": "Custom", "eq_gains": [3] * 13}
        )
        self.assertEqual(pioneer["eq_gains"], (3,) * 9)
        self.assertEqual(pioneer["eq_mode"], "User")


class RegistrationTests(unittest.TestCase):
    endpoint = DefaultEndpoint("device-a", "Test speaker", 48000, 2)

    def test_registration_runs_once_per_device_and_validates_success(self):
        events = queue.Queue()
        automatic = AutoRegistration(events)
        with (
            patch(
                "car_dsp_lab.windows.device_setup.check_endpoint",
                side_effect=[RegistrationRequired("new"), None],
            ),
            patch("car_dsp_lab.windows.device_setup.installation_path"),
            patch(
                "car_dsp_lab.windows.device_setup.register_output", return_value="registered"
            ) as register,
        ):
            automatic.observe(self.endpoint)
            self.assertEqual(events.get(timeout=2)[0], "registration_started")
            self.assertEqual(events.get(timeout=2)[0], "registered")
            automatic.active = None
            automatic.observe(self.endpoint)
            register.assert_called_once_with(self.endpoint)

    def test_cancel_does_not_repeat_elevation_and_new_output_can_register(self):
        events = queue.Queue()
        automatic = AutoRegistration(events)
        with (
            patch(
                "car_dsp_lab.windows.device_setup.check_endpoint",
                side_effect=RegistrationRequired("new"),
            ),
            patch("car_dsp_lab.windows.device_setup.installation_path"),
            patch(
                "car_dsp_lab.windows.device_setup.register_output",
                side_effect=RuntimeError("cancelled"),
            ) as register,
        ):
            with self.assertLogs("car_dsp_lab.windows.device_setup", level="ERROR"):
                automatic.observe(self.endpoint)
                events.get(timeout=2)
                self.assertEqual(events.get(timeout=2)[0], "registration_error")
            automatic.active = None
            for _ in range(10):
                automatic.observe(self.endpoint)
            self.assertEqual(register.call_count, 1)
            with self.assertLogs("car_dsp_lab.windows.device_setup", level="ERROR"):
                automatic.observe(DefaultEndpoint("device-b", "New speaker", 48000, 2))
                self.assertEqual(events.get(timeout=2)[0], "registration_started")
                events.get(timeout=2)
            self.assertEqual(register.call_count, 2)

    def test_unsupported_format_is_never_registered(self):
        events = queue.Queue()
        automatic = AutoRegistration(events)
        with (
            patch(
                "car_dsp_lab.windows.device_setup.check_endpoint",
                side_effect=SetupRequired("format"),
            ),
            patch("car_dsp_lab.windows.device_setup.register_output") as register,
        ):
            automatic.observe(self.endpoint)
            self.assertEqual(events.get(timeout=2)[0], "registration_error")
            automatic.observe(self.endpoint)
            register.assert_not_called()
