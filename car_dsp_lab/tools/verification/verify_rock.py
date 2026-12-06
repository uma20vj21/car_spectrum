"""Measure Rock vs Flat through native FIR and the actual Windows output."""

import ctypes
import json
import logging
import threading
import time

import numpy as np
import soundcard as sc
import sounddevice as sd

from car_dsp_lab.audio.playback_devices import available_outputs
from car_dsp_lab.common.atomic_files import atomic_write
from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.common.runtime_logging import configure_logging
from car_dsp_lab.controllers.lab_controller import LabController
from car_dsp_lab.models.equalizer import EQ_MODELS, preset_gains
from car_dsp_lab.models.sound_presets import Settings
from car_dsp_lab.processing.live_filters import snapshot
from car_dsp_lab.processing.live_processor import LiveProcessor
from car_dsp_lab.windows.default_device import default_endpoint

BANDS = EQ_MODELS['kenwood'].bands
REPORT = PROJECT_ROOT / 'reports/att_layout'


def tone(frames, rate, start=0):
    t = (np.arange(frames) + start) / rate
    signal = sum(.001 * np.sin(2 * np.pi * f * t) for f in BANDS)
    return np.repeat(signal[:, None], 2, axis=1).astype(np.float32)


def amplitudes(data, rate):
    t = np.arange(len(data)) / rate
    basis = np.column_stack([v for f in BANDS for v in
                             (np.sin(2 * np.pi * f * t), np.cos(2 * np.pi * f * t))]
                            + [np.ones(len(t))])
    fit = np.linalg.lstsq(basis, data[:, 0], rcond=None)[0]
    return np.hypot(fit[:-1:2], fit[1::2])


def native():
    rate = 48000
    results = {}
    for index, mode in enumerate(('Flat', 'Rock')):
        settings = Settings(preset_key='k_bypass', eq_mode=mode,
                            eq_gains=preset_gains('kenwood', mode))
        path = REPORT / 'eq_snapshot.bin'
        path.write_bytes(snapshot(settings, rate, True, index + 1))
        with LiveProcessor(rate) as processor:
            assert processor.load(path)
            processor.process(np.zeros((rate, 2), np.float32))
            output = processor.process(tone(rate * 2, rate))
            results[mode] = amplitudes(output[-rate:], rate)
    path.unlink()
    gains = 20 * np.log10(results['Rock'] / results['Flat'])
    assert gains[0] > 5.5 and gains[1] > 4 and abs(gains[5]) < .5, gains
    return gains.tolist()


def windows():
    saved = {p: p.read_bytes() if p.exists() else None for p in
             [PROJECT_ROOT / f'backups/{name}.json' for name in
              ('app_settings', 'user_settings', 'display_settings')]}
    endpoint = default_endpoint()
    destination = next(d for d in available_outputs() if d.endpoint_id == endpoint.id)
    rate = endpoint.rate
    lab = LabController(capture=False)
    lab.capture_enabled = True
    lab.media.start()
    captured, errors = [], []
    ready, stop = threading.Event(), threading.Event()
    sent = 0

    def output(outdata, frames, timing, status):
        nonlocal sent
        outdata[:] = tone(frames, rate, sent)
        sent += frames

    def capture():
        initialized = False
        try:
            result = ctypes.windll.ole32.CoInitializeEx(None, 0)
            if result not in (0, 1):
                raise RuntimeError(f'COM failed: {result:#x}')
            initialized = True
            microphone = sc.get_microphone(id=endpoint.id, include_loopback=True)
            with microphone.recorder(samplerate=rate, channels=[0, 1], blocksize=1024) as recorder:
                ready.set()
                while not stop.is_set():
                    captured.append((time.monotonic(), recorder.record(numframes=512).copy()))
        except Exception as error:
            logging.getLogger(__name__).exception('Output capture failed')
            errors.append(str(error))
            ready.set()
        finally:
            if initialized:
                ctypes.windll.ole32.CoUninitialize()

    def applied(mode):
        lab.update_settings({'eq_mode': mode})
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            lab.poll()
            if lab.error:
                raise RuntimeError(lab.error)
            if lab.live and lab.live.applied_generation == lab.live.generation:
                return
            if mode == 'Flat' and lab.live is None:
                return
            time.sleep(.02)
        raise TimeoutError('EQ was not applied')

    def measure():
        time.sleep(1.2)
        end = time.monotonic()
        data = np.concatenate([x for stamp, x in captured if end - .8 <= stamp <= end])
        return amplitudes(data, rate)

    def att(active):
        deadline = time.monotonic() + 10
        lab.media.request('att')
        while time.monotonic() < deadline:
            lab.poll()  # The path that previously terminated the backend.
            state = lab.state()
            if state['error']:
                raise RuntimeError(state['error'])
            if state['media'].get('att') == active and not state['media'].get('busy'):
                return lab.media._volume_snapshot()['volume_db']
            time.sleep(.02)
        raise TimeoutError('ATT reply was not processed')

    worker = threading.Thread(target=capture)
    try:
        lab.update_settings({'preset_key': 'k_bypass', 'eq_mode': 'Flat',
                             'bass_db': 0, 'treble_db': 0, 'compression': 0})
        worker.start()
        assert ready.wait(5) and not errors, errors
        with sd.OutputStream(device=destination.id, samplerate=rate, channels=2,
                             dtype='float32', blocksize=512, callback=output,
                             extra_settings=sd.WasapiSettings(auto_convert=True)):
            flat = measure()
            applied('Rock')
            rock = measure()
            applied('Flat')
            restored = measure()
            before = lab.media._volume_snapshot()['volume_db']
            lowered = att(True)
            after = att(False)
            applied('Rock')  # Subsequent EQ commands must continue to work.
            lab.poll()
            gains = 20 * np.log10(rock / flat)
            returned = 20 * np.log10(restored / flat)
            assert gains[0] > 5 and gains[1] > 3.5 and abs(gains[5]) < 1, gains
            assert np.max(np.abs(returned)) < .8, returned
            assert abs(lowered - max(before - 20, lab.media.state()['volume_min_db'])) < .6
            assert abs(before - after) < .6
            assert default_endpoint() == endpoint
            return {'rock_minus_flat_db': gains.tolist(), 'return_to_flat_db': returned.tolist(),
                    'att_db': [before, lowered, after], 'controller_alive_after_att': True,
                    'output': endpoint.name, 'passed': True}
    finally:
        stop.set()
        if worker.is_alive():
            worker.join(timeout=5)
        lab.close()
        for path, previous in saved.items():
            if previous is None:
                path.unlink(missing_ok=True)
            else:
                atomic_write(path, previous)


def main():
    REPORT.mkdir(parents=True, exist_ok=True)
    runtime = configure_logging(filename='rock_verification.log')
    report = {'bands_hz': BANDS, 'named_rock_gains_db': preset_gains('kenwood', 'Rock'),
              'audio_saved': False, 'physical_speaker_listening': False}
    try:
        report['native_rock_minus_flat_db'] = native()
        report['windows'] = windows()
        print(json.dumps(report, ensure_ascii=False))
    finally:
        (REPORT / 'rock_response.json').write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        runtime.close()


if __name__ == '__main__':
    main()
