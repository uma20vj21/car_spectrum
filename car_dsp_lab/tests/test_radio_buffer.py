import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from car_dsp_lab.audio.radio_buffer import RadioBuffer
from car_dsp_lab.audio.radio_output import RadioOutput


class RadioBufferTests(unittest.TestCase):
    def test_every_requested_frame_is_initialized_even_before_audio_arrives(self):
        buffer = RadioBuffer(rate=1000, prebuffer=0.02, capacity=0.1)
        out = np.full((31, 2), np.nan, np.float32)
        buffer.pull(out)
        self.assertTrue(np.array_equal(out, np.zeros_like(out)))
        self.assertEqual(buffer.underruns, 0)

    def test_variable_device_blocks_preserve_order_across_ring_wrap(self):
        buffer = RadioBuffer(rate=1000, prebuffer=0.02, capacity=0.1)
        expected = np.column_stack((np.arange(180), -np.arange(180))).astype(np.float32)
        buffer.push(expected[:70])
        first = np.empty((51, 2), np.float32)
        buffer.pull(first)
        buffer.push(expected[70:150])
        second = np.empty((67, 2), np.float32)
        buffer.pull(second)
        buffer.push(expected[150:])
        third = np.empty((62, 2), np.float32)
        buffer.pull(third)
        actual = np.concatenate((first, second, third))
        np.testing.assert_array_equal(actual[5:], expected[5:])
        self.assertEqual(buffer.frames, 0)
        self.assertEqual(buffer.underruns, 0)

    def test_network_gap_fades_to_zero_then_waits_for_prebuffer(self):
        buffer = RadioBuffer(rate=1000, prebuffer=0.02, capacity=0.1)
        buffer.push(np.ones((30, 2), np.float32) * 0.1)
        out = np.full((43, 2), np.nan, np.float32)
        buffer.pull(out)
        self.assertTrue(np.isfinite(out).all())
        self.assertEqual(buffer.underruns, 1)
        self.assertTrue(buffer.buffering)
        self.assertEqual(out[-1, 0], 0)
        self.assertLess(np.max(abs(np.diff(out[29:, 0]))), 0.03)
        buffer.push(np.ones((10, 2), np.float32))
        buffer.pull(out)
        self.assertEqual(np.max(abs(out)), 0)
        self.assertEqual(buffer.frames, 10)
        buffer.push(np.ones((30, 2), np.float32))
        small = np.empty((8, 2), np.float32)
        buffer.pull(small)
        self.assertFalse(buffer.buffering)
        np.testing.assert_allclose(small[:5, 0], [.2, .4, .6, .8, 1.])

    def test_stop_unblocks_full_network_queue_without_waiting_for_device(self):
        buffer = RadioBuffer(rate=1000, prebuffer=0.02, capacity=0.1)
        buffer.push(np.ones((100, 2), np.float32))
        completed = threading.Event()
        thread = threading.Thread(target=lambda: (
            buffer.push(np.ones((40, 2), np.float32)), completed.set()))
        thread.start()
        time.sleep(0.02)
        self.assertFalse(completed.is_set())
        buffer.close()
        thread.join(0.3)
        self.assertTrue(completed.is_set())
        out = np.ones((10, 2), np.float32)
        buffer.pull(out)
        self.assertEqual(np.max(abs(out)), 0)

    def test_device_requests_more_than_input_without_uninitialized_samples(self):
        endpoint = SimpleNamespace(id='endpoint', channels=2)
        output_device = SimpleNamespace(endpoint_id='endpoint', id=7)
        callbacks = []

        class Stream:
            active = True

            def __init__(self, **options):
                callbacks.append(options['callback'])

            def start(self):
                pass

            def abort(self):
                self.active = False

            def close(self):
                pass

        with (patch('car_dsp_lab.windows.default_device.default_endpoint', return_value=endpoint),
              patch('car_dsp_lab.audio.playback_devices.available_outputs',
                    return_value=[output_device]),
              patch('sounddevice.OutputStream', Stream), RadioOutput(normalize=False) as output):
            output.buffer = RadioBuffer(rate=1000, prebuffer=.02, capacity=.1)
            output.play(np.ones((32, 2), np.float32) * .01)
            out = np.full((55, 2), np.nan, np.float32)
            callbacks[0](out, 55, None, SimpleNamespace(output_underflow=False))
            self.assertTrue(np.isfinite(out).all())
            self.assertLessEqual(float(abs(out).max()), .010001)
            self.assertTrue(np.array_equal(out[-10:], np.zeros((10, 2))))


if __name__ == "__main__":
    unittest.main()
