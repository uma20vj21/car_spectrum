"""Check only the newly created AVD using Android SDK's development commands."""

import json
import os
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SDK = Path(os.environ.get('ANDROID_HOME', Path(os.environ['LOCALAPPDATA']) / 'Android/Sdk'))
ADB = SDK / 'platform-tools/adb.exe'
SERIAL = 'emulator-5556'


def adb(*args, timeout=10):
    result = subprocess.run(
        [str(ADB), '-s', SERIAL, *args], capture_output=True, timeout=timeout,
        creationflags=subprocess.CREATE_NO_WINDOW, check=False,
    )
    return result.returncode, result.stdout.decode('utf-8', errors='replace').strip()


def main():
    started = time.monotonic()
    result = {'serial': SERIAL, 'booted': False, 'probe_installed': False,
              'probe_launched': False}
    deadline = started + 240
    last = None
    while time.monotonic() < deadline:
        try:
            code, boot = adb('shell', 'getprop', 'sys.boot_completed', timeout=8)
        except subprocess.TimeoutExpired:
            code, boot = 1, ''
        status = 'booted' if code == 0 and boot == '1' else 'waiting'
        if status != last:
            print(status, flush=True)
            last = status
        if status == 'booted':
            result['booted'] = True
            break
        time.sleep(5)
    result['seconds'] = round(time.monotonic() - started, 1)
    if result['booted']:
        code, avd = adb('emu', 'avd', 'name')
        result['avd_confirmed'] = code == 0 and 'car_dsp_phone_api36' in avd.splitlines()
        result['android_release'] = adb('shell', 'getprop', 'ro.build.version.release')[1]
        result['resolution'] = adb('shell', 'wm', 'size')[1]
        apk = ROOT / 'reports/android/car_dsp_environment_probe.apk'
        if apk.exists() and result['avd_confirmed']:
            code, installed = adb('install', '-r', str(apk), timeout=60)
            result['probe_installed'] = code == 0 and 'Success' in installed
            if result['probe_installed']:
                code, launch = adb('shell', 'am', 'start', '-W', '-n',
                                   'jp.cardsp.lab.car_dsp_android_probe/.MainActivity', timeout=30)
                result['probe_launched'] = code == 0 and 'Status: ok' in launch
                time.sleep(3)
                result['activity'] = adb('shell', 'dumpsys', 'activity', 'top')[1][-3000:]
    report = ROOT / 'reports/android/emulator_verification.json'
    report.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps({k: v for k, v in result.items() if k != 'activity'}, ensure_ascii=False), flush=True)
    return 0 if result['booted'] and result['probe_installed'] and result['probe_launched'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
