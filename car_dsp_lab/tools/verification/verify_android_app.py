"""Install/launch and inspect our Android app using Android SDK development APIs."""

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = 'jp.cardsp.lab.app'
ACTIVITY = f'{PACKAGE}/jp.cardsp.lab.car_spectrum.MainActivity'
REPORTS = ROOT / 'reports/android'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial', default='emulator-5556')
    parser.add_argument('--install', action='store_true')
    parser.add_argument('--capture', action='store_true')
    parser.add_argument('--ui-only', action='store_true',
                        help='Capture UI without private PCM logs (for release APKs).')
    options = parser.parse_args()
    sdk = Path(os.environ.get('ANDROID_HOME',
                              str(Path(os.environ['LOCALAPPDATA']) / 'Android/Sdk')))
    adb = sdk / 'platform-tools/adb.exe'

    def run(*args, timeout=20):
        result = subprocess.run([str(adb), '-s', options.serial, *args],
                                capture_output=True, timeout=timeout,
                                creationflags=subprocess.CREATE_NO_WINDOW, check=False)
        if result.returncode:
            raise RuntimeError(result.stderr.decode('utf-8', errors='replace').strip())
        return result.stdout

    REPORTS.mkdir(parents=True, exist_ok=True)
    report = {'serial': options.serial, 'package': PACKAGE}
    try:
        if run('shell', 'getprop', 'sys.boot_completed').strip() != b'1':
            raise RuntimeError('Android is not booted. Run start_emulator.vbs first.')
        if options.serial.startswith('emulator-'):
            avd = run('emu', 'avd', 'name').decode().splitlines()
            owned_avds = {'emulator-5556': 'car_dsp_phone_api36', 'emulator-5580': 'car_dsp_system_api36',
                          'emulator-5582': 'car_dsp_compat_api33', 'emulator-5584': 'car_dsp_compat_api37',
                          'emulator-5586': 'car_dsp_compat_api34', 'emulator-5588': 'car_dsp_compat_api35_16k'}
            if owned_avds.get(options.serial) not in avd:
                raise RuntimeError('This is not the CAR DSP LAB test emulator.')
        report['android_api'] = run('shell', 'getprop', 'ro.build.version.sdk').decode().strip()
        report['abis'] = run('shell', 'getprop', 'ro.product.cpu.abilist').decode().strip()
        if options.install:
            apk = REPORTS / 'car_dsp_lab.apk'
            if not apk.is_file():
                raise RuntimeError('APK is missing. Run build_app.ps1 first.')
            report['apk_sha256'] = hashlib.sha256(apk.read_bytes()).hexdigest()
            installed = run('install', '-r', str(apk), timeout=90).decode().strip()
            if 'Success' not in installed:
                raise RuntimeError(installed)
            report['installed'] = True
            launch = run('shell', 'am', 'start', '-W', '-n', ACTIVITY, timeout=40).decode()
            if 'Status: ok' not in launch:
                raise RuntimeError(launch)
            report['launched'] = True
        report['pid'] = run('shell', 'pidof', PACKAGE).decode().strip()
        if not report['pid']:
            raise RuntimeError('App process is not running.')
        if options.capture:
            (REPORTS / 'app_current.png').write_bytes(run('exec-out', 'screencap', '-p'))
            report['pcm_checked'] = False
        if options.capture and not options.ui_only:
            raw = run('shell', 'run-as', PACKAGE, 'cat', 'files/logs/audio_diagnostics.json')
            diagnostic = json.loads(raw)
            if diagnostic.get('process_id') != int(report['pid']):
                raise RuntimeError('No fresh audio diagnostic for this process. Select FM and retry.')
            (REPORTS / 'app_pcm_current.json').write_text(
                json.dumps(diagnostic, ensure_ascii=False, indent=2), encoding='utf-8')
            report['pcm'] = diagnostic['pcm']
            report['radio'] = diagnostic['radio']
            report['pcm_checked'] = True
            report['paired_bars'] = all(diagnostic['levels'][i] == diagnostic['levels'][i + 1]
                                        for i in range(0, 18, 2))
        report['ok'] = True
    except (OSError, RuntimeError, subprocess.TimeoutExpired, ValueError) as error:
        report.update(ok=False, error=str(error))
    name = 'app_verification.json' if options.serial == 'emulator-5556' else f'app_verification_{options.serial}.json'
    (REPORTS / name).write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
