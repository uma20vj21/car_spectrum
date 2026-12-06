"""Measure only authored synthetic PCM on the dedicated system-DSP AVD.

The SDK's post-mix streamAudio API observes the actual OS effect output. No
microphone, service content, credentials, capture-policy changes or DRM are used.
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import threading
import time
import wave

import grpc
import numpy as np
from scipy.signal import correlate, correlation_lags

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'reports/android/system_dsp/measurement'
ADB = Path(os.environ['LOCALAPPDATA']) / 'Android/Sdk/platform-tools/adb.exe'
SERIAL = 'emulator-5580'
PACKAGE = 'jp.cardsp.lab.app.fixture'


def adb(*args, timeout=40):
    return subprocess.run([str(ADB), '-s', SERIAL, *args], capture_output=True,
                          timeout=timeout, check=True, creationflags=subprocess.CREATE_NO_WINDOW).stdout


def sdk_protocol():
    spec = importlib.util.spec_from_file_location('bridge', ROOT / 'scripts/android/audio_bridge.py')
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    definitions, services = bridge.protocol()
    for file in (Path(os.environ['LOCALAPPDATA']) / 'Temp/avd/running').glob('pid_*.ini'):
        info = dict(line.split('=', 1) for line in file.read_text().splitlines() if '=' in line)
        info = {k.strip(): v.strip() for k, v in info.items()}
        if info.get('avd.name') == 'car_dsp_system_api36' and info.get('port.serial') == '5580' and info.get('grpc.port') == '8556':
            return definitions, services, info['grpc.token']
    raise RuntimeError('Dedicated AVD authenticated audio RPC is not running')


def measure(phase, definitions, services, token):
    channel = grpc.insecure_channel('127.0.0.1:8556')
    stream = services.EmulatorControllerStub(channel).streamAudio(
        definitions.AudioFormat(samplingRate=48000, channels=definitions.AudioFormat.Stereo,
                                format=definitions.AudioFormat.AUD_FMT_S16),
        metadata=[('authorization', 'Bearer ' + token)])
    chunks = []
    def receive():
        try:
            for packet in stream:
                chunks.append(packet.audio)
        except grpc.RpcError:
            pass
    receiver = threading.Thread(target=receive, daemon=True)
    receiver.start()
    time.sleep(.3)
    try:
        result = adb('shell', 'am', 'instrument', '-w', '-e', 'class',
                     'jp.cardsp.lab.car_spectrum.SystemOutputTest', '-e', 'phase', phase,
                     f'{PACKAGE}.test/androidx.test.runner.AndroidJUnitRunner', timeout=90).decode(errors='replace')
        (ROOT / f'logs/system_output_{phase}.log').write_text(result, encoding='utf-8')
        if 'OK (1 test)' not in result:
            raise RuntimeError(f'Instrumentation failed: see logs/system_output_{phase}.log')
        time.sleep(.3)
    finally:
        stream.cancel(); receiver.join(5); channel.close()
    pcm = b''.join(chunks)
    with wave.open(str(OUT / f'{phase}.wav'), 'wb') as output:
        output.setparams((2, 2, 48000, 0, 'NONE', 'not compressed'))
        output.writeframes(pcm)
    if len(pcm) < 48000 * 7 * 4:
        raise RuntimeError(f'{phase}: incomplete SDK post-mix stream; do not treat missing host packets as a DSP response')
    return analyze(phase, pcm)


def analyze(phase, pcm):
    actual = np.frombuffer(pcm, dtype='<i2').reshape(-1, 2).astype(float) / 32768
    expected = np.frombuffer(adb('exec-out', 'run-as', PACKAGE, 'cat', f'files/system_test/{phase}.expected.f64'), dtype='<f8').reshape(-1, 2)
    state = json.loads(adb('exec-out', 'run-as', PACKAGE, 'cat', f'files/system_test/{phase}.json'))
    correlation = correlate(actual[:, 0], expected[:, 0], mode='full', method='fft')
    lag = int(correlation_lags(len(actual), len(expected))[np.argmax(correlation)])
    start_a, start_e = max(0, lag), max(0, -lag)
    count = min(len(actual) - start_a, len(expected) - start_e)
    observed, reference = actual[start_a:start_a + count], expected[start_e:start_e + count]
    gain = float(np.sum(observed * reference) / max(1e-30, np.sum(reference ** 2)))
    error = observed - gain * reference
    snr = float(10 * np.log10(max(1e-30, np.sum((gain * reference) ** 2)) / max(1e-30, np.sum(error ** 2))))
    tail = observed[48000:240000]
    steady_rms = float(np.sqrt(np.mean(observed[9600:19200] ** 2)))
    reference_rms = float(np.sqrt(np.mean(expected[9600:19200] ** 2)))
    reference_tail = float(np.sqrt(np.mean(expected[48000:240000] ** 2)))
    tail_rms = float(np.sqrt(np.mean(tail ** 2)))
    metrics = {'phase': phase, 'alignment_frames': lag, 'captured_frames': len(actual),
               'gain': gain, 'reference_snr_db': snr, 'peak': float(np.max(np.abs(actual))),
               'steady_rms': steady_rms, 'steady_level_error_db': float(20*np.log10(steady_rms/reference_rms)),
               'tail_rms': tail_rms, 'reference_tail_rms': reference_tail,
               'tail_level_error_db': float(20*np.log10(tail_rms/reference_tail)) if reference_tail > 1e-8 else None,
               'state': state}
    print(json.dumps({k: v for k, v in metrics.items() if k != 'state'}), flush=True)
    return metrics, observed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phases', default='dry,bypass,church,own_church,rock,att')
    parser.add_argument('--analyze-existing', action='store_true')
    args = parser.parse_args()
    if 'car_dsp_system_api36' not in adb('emu', 'avd', 'name').decode().splitlines():
        raise RuntimeError('Only the owned dedicated AVD is permitted')
    if adb('shell','getprop','ro.build.type').strip() != b'userdebug':
        raise RuntimeError('Dedicated userdebug image required')
    adb('shell', 'am', 'force-stop', 'jp.cardsp.lab.app')
    OUT.mkdir(parents=True, exist_ok=True)
    definitions, services, token = (None, None, None) if args.analyze_existing else sdk_protocol()
    results, waveforms = {}, {}
    for phase in args.phases.split(','):
        if args.analyze_existing:
            with wave.open(str(OUT / f'{phase}.wav'), 'rb') as source:
                metrics, signal = analyze(phase, source.readframes(source.getnframes()))
        else:
            metrics, signal = measure(phase, definitions, services, token)
        results[phase], waveforms[phase] = metrics, signal
    report = {'serial': SERIAL, 'synthetic_only': True, 'phases': results,
              'comparison': 'Core sample equivalence is tested separately. SDK host PCM is checked by level, tail and EQ; its waveform is not bit-exact.',
              'checks': {}}
    if 'church' in results and 'own_church' in results:
        a, b = waveforms['church'], waveforms['own_church']
        count = min(len(a), len(b))
        difference = np.sum((a[:count] - b[:count]) ** 2)
        report['foreign_vs_own_snr_db'] = float(10 * np.log10(max(1e-30, np.sum(a[:count] ** 2)) / max(1e-30, difference)))
        report['foreign_vs_own_tail_db'] = float(20*np.log10(results['church']['tail_rms']/results['own_church']['tail_rms']))
        report['checks']['same_tail_across_uids'] = abs(report['foreign_vs_own_tail_db']) < .5
        report['checks']['same_internal_peak_across_uids'] = abs(results['church']['state']['peak'] - results['own_church']['state']['peak']) < 1e-6
    report['checks']['reference_levels'] = all(abs(m['steady_level_error_db']) < .5 for m in results.values())
    report['checks']['reference_tails'] = all(abs(m['tail_level_error_db']) < .5 for m in results.values() if m['tail_level_error_db'] is not None)
    if 'dry' in results and 'church' in results:
        report['checks']['real_reflected_tail'] = results['church']['tail_rms'] > results['dry']['tail_rms'] + 1e-4
    if 'bypass' in results and 'att' in results:
        report['att_db'] = float(20*np.log10(results['att']['steady_rms']/results['bypass']['steady_rms']))
        report['checks']['att_minus_20_db'] = abs(report['att_db'] + 20) < .5
    if 'bypass' in results and 'rock' in results:
        report['eq_rock_rms_change_db'] = float(20*np.log10(results['rock']['steady_rms']/results['bypass']['steady_rms']))
        report['checks']['eq_changes_audio'] = report['eq_rock_rms_change_db'] > 3
    report['ok'] = all(report['checks'].values())
    (OUT / 'results.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'ok': report['ok'], 'foreign_vs_own_snr_db': report.get('foreign_vs_own_snr_db')}), flush=True)
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
