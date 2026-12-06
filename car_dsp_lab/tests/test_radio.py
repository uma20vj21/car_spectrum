import threading
import time
import unittest
from contextlib import contextmanager
from unittest.mock import patch

import numpy as np

from car_dsp_lab.audio.radio_stream import RadioError, RadioStream, Station, resolve_radiko
from car_dsp_lab.controllers.radio_controller import RadioController


def wait_for(predicate):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.005)
    raise AssertionError("Radio state did not arrive")


class FakeDecoder:
    def __init__(self, stream, cancel):
        self.stream, self.cancel = stream, cancel

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def blocks(self):
        while not self.cancel.wait(0.005):
            yield np.full((32, 2), float(self.stream.url), np.float32)


class RadioTests(unittest.TestCase):
    def test_invalid_requests_cannot_pass_local_files_or_protocols_to_ffmpeg(self):
        for url in ("file:///C:/test", "pipe:0", "https://x/\r\nHeader: x",
                    "https://u:p@host/a", "https:///a"):
            with self.subTest(url=url), self.assertRaises(RadioError):
                Station.parse({"id": "test", "name": "test", "service": "direct", "url": url})
        with self.assertRaises(ValueError):
            Station.parse({"id": "../test", "service": "radiko"})

    def test_radiko_uses_auth_area_and_does_not_request_an_outside_station_stream(self):
        responses = [
            ("", {"X-Radiko-AuthToken": "temporary", "X-Radiko-KeyOffset": "1",
                  "X-Radiko-KeyLength": "16"}),
            ("JP9,area", {}),
            ("<stations><station><id>TBS</id></station></stations>", {}),
        ]
        with patch("car_dsp_lab.audio.radio_stream.fetch", side_effect=responses) as fetch:
            with self.assertRaisesRegex(RadioError, "エリア外"):
                resolve_radiko(Station("radiko", "OTHER", "Other"))
            self.assertEqual(fetch.call_count, 3)
            self.assertIn("JP9.xml", fetch.call_args.args[0])

    def test_latest_tune_wins_when_old_resolver_finishes_late(self):
        entered, release = threading.Event(), threading.Event()
        heard, active = [], []

        def resolve(station):
            if station.id == "1":
                entered.set()
                release.wait(2)
            return RadioStream(station.id)

        @contextmanager
        def output():
            self.assertFalse(active, "two outputs overlapped")
            active.append(True)
            try:
                yield type("Output", (), {"play": lambda _, data: heard.append(data[0, 0])})()
            finally:
                active.clear()

        radio = RadioController(resolver=resolve, decoder=FakeDecoder, output=output)
        try:
            radio.play(Station("radiko", "1", "First"))
            self.assertTrue(entered.wait(1))
            radio.play(Station("radiko", "2", "Second"))
            radio.play(Station("radiko", "3", "Third"))
            release.set()
            wait_for(lambda: radio.state()["playing"])
            self.assertEqual(radio.state()["id"], "3")
            self.assertEqual(set(heard), {3})
            radio.stop()
            wait_for(lambda: not active)
            count = len(heard)
            time.sleep(0.03)
            self.assertEqual(len(heard), count)
            self.assertEqual(radio.state()["status"], "stopped")
        finally:
            release.set()
            radio.close()

    def test_stop_during_connect_does_not_autoplay_after_resolve(self):
        entered, release = threading.Event(), threading.Event()

        def resolve(_):
            entered.set()
            release.wait(2)
            return RadioStream("1")

        radio = RadioController(resolver=resolve, decoder=FakeDecoder,
                                output=lambda: self.fail("Output opened after stop"))
        try:
            radio.play(Station("radiko", "1", "One"))
            self.assertTrue(entered.wait(1))
            radio.stop()
            release.set()
            time.sleep(0.04)
            self.assertEqual(radio.state()["status"], "stopped")
        finally:
            release.set()
            radio.close()

    def test_area_error_is_visible_and_next_station_can_recover(self):
        def resolve(station):
            if station.id == "outside":
                raise RadioError("聴取エリア外です。")
            return RadioStream("1")

        @contextmanager
        def output():
            yield type("Output", (), {"play": lambda _, data: None})()

        radio = RadioController(resolver=resolve, decoder=FakeDecoder, output=output)
        try:
            radio.play(Station("radiko", "outside", "Outside"))
            wait_for(lambda: radio.state()["status"] == "error")
            self.assertIn("エリア", radio.state()["error"])
            radio.play(Station("radiko", "valid", "Valid"))
            wait_for(lambda: radio.state()["playing"])
            self.assertIsNone(radio.state()["error"])
            radio.toggle()
            self.assertFalse(radio.state()["playing"])
            radio.toggle()
            wait_for(lambda: radio.state()["playing"])
        finally:
            radio.close()


if __name__ == "__main__":
    unittest.main()
