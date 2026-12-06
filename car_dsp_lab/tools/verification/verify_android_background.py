"""Check our test AVD's live radio across Home and screen OFF using SDK APIs."""

import argparse
import json
import os
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = 'jp.cardsp.lab.app'
ACTIVITY = f'{PACKAGE}/jp.cardsp.lab.car_spectrum.MainActivity'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=int, default=30, choices=range(15, 61))
    options = parser.parse_args()
    sdk = Path(os.environ.get('ANDROID_HOME', str(Path(os.environ['LOCALAPPDATA']) / 'Android/Sdk')))
    adb = sdk / 'platform-tools/adb.exe'
    output = ROOT / 'reports/android/background_screen_off.json'

    def run(*args):
        result = subprocess.run([str(adb), '-s', 'emulator-5556', *args],
                                capture_output=True, timeout=15,
                                creationflags=subprocess.CREATE_NO_WINDOW, check=True)
        return result.stdout.decode('utf-8', errors='replace')

    def diagnostic():
        return json.loads(run('shell', 'run-as', PACKAGE, 'cat', 'files/logs/audio_diagnostics.json'))

    report = {'package': PACKAGE, 'seconds': options.seconds, 'ok': False}
    asleep = False
    try:
        if 'car_dsp_phone_api36' not in run('emu', 'avd', 'name').splitlines():
            raise RuntimeError('Only the dedicated CAR DSP LAB AVD may run this check.')
        before = diagnostic()
        pid = int(run('shell', 'pidof', PACKAGE).strip())
        if before['process_id'] != pid or before['radio']['status'] != 'playing':
            raise RuntimeError('Select a live FM station in the app before running this check.')
        report['before'] = before
        run('shell', 'input', 'keyevent', 'KEYCODE_HOME')
        run('shell', 'input', 'keyevent', 'KEYCODE_SLEEP')
        asleep = True
        power = run('shell', 'dumpsys', 'power')
        # Pixel may pass through Dozing before the display reaches full sleep.
        for _ in range(12):
            if 'mWakefulness=Asleep' in power:
                break
            time.sleep(.5)
            power = run('shell', 'dumpsys', 'power')
        started = time.monotonic()
        report['asleep'] = 'mWakefulness=Asleep' in power
        report['power_state'] = [line.strip() for line in power.splitlines()
                                 if 'mWakefulness=' in line]
        report['wake_locks'] = [line.strip() for line in power.splitlines()
                                if 'ExoPlayer' in line or 'WakeLockManager' in line]
        while time.monotonic() - started < options.seconds:
            time.sleep(1)
        after = diagnostic()
        services = run('shell', 'dumpsys', 'activity', 'services', PACKAGE)
        report['after'] = after
        report['foreground'] = 'isForeground=true' in services
        report['frames_advanced'] = after['pcm']['frames'] - before['pcm']['frames']
        report['measured_seconds'] = (after['captured_at_ms'] - before['captured_at_ms']) / 1000
        report['same_process'] = pid == after['process_id'] == int(run('shell', 'pidof', PACKAGE).strip())
        report['ok'] = (report['asleep'] and report['foreground'] and report['same_process']
                        and after['radio']['status'] == 'playing'
                        and report['measured_seconds'] >= options.seconds - 6
                        and report['frames_advanced'] >= before['pcm']['rate'] * (options.seconds - 8))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        report['error'] = str(error)
    finally:
        if asleep:
            # Wake only: never dismiss or bypass a secure keyguard.
            try:
                run('shell', 'input', 'keyevent', 'KEYCODE_WAKEUP')
                run('shell', 'am', 'start', '-n', ACTIVITY)
            except subprocess.SubprocessError as error:
                report['restore_error'] = str(error)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in report.items() if k not in ('before', 'after')},
                     ensure_ascii=False, indent=2))
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
