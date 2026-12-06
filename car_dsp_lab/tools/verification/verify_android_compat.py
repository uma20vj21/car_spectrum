"""Install and regress our app on explicitly owned Android 13/17 AVDs."""
import json
import argparse
import os
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[2]
ADB = Path(os.environ['LOCALAPPDATA']) / 'Android/Sdk/platform-tools/adb.exe'
STAGE = Path(os.environ['TEMP']) / 'car_dsp_android_build_20261026'
OUT = ROOT / 'reports/android/compatibility_20261026'


def run(serial, *args, timeout=45):
    return subprocess.run([str(ADB), '-s', serial, *args], check=True, capture_output=True,
                          timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW).stdout


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--api',type=int,choices=[33,34,35,37],nargs='+',default=[33,34,35,37])
    selected=parser.parse_args().api
    if (STAGE / 'car_dsp_owner.txt').read_text(encoding='utf-8-sig').strip() != str(ROOT):
        raise RuntimeError('Fixture stage owner mismatch')
    OUT.mkdir(parents=True, exist_ok=True)
    path=OUT/'results.json'
    results=json.loads(path.read_text(encoding='utf-8')) if path.exists() else []
    devices=[('emulator-5582','car_dsp_compat_api33',33),('emulator-5586','car_dsp_compat_api34',34),('emulator-5588','car_dsp_compat_api35_16k',35),('emulator-5584','car_dsp_compat_api37',37)]
    for serial, avd, sdk in devices:
        if sdk not in selected: continue
        if avd not in run(serial,'emu','avd','name').decode().splitlines():
            raise RuntimeError('Refusing to modify an unrelated device')
        actual = int(run(serial,'shell','getprop','ro.build.version.sdk'))
        if actual != sdk:
            raise RuntimeError('Unexpected Android version')
        item = {'serial':serial,'avd':avd,'sdk':sdk,
                'app_version':'3.3.2+9',
                'release':run(serial,'shell','getprop','ro.build.version.release').decode().strip(),
                'page_size':int(run(serial,'shell','getconf','PAGESIZE'))}
        if sdk==35 and item['page_size']!=16384:
            raise RuntimeError('The selected 16-KiB image must actually report 16384-byte pages')
        for apk in [ROOT/'reports/android/car_dsp_lab.apk', STAGE/'build/app/outputs/apk/fixture/app-fixture.apk',
                    STAGE/'build/app/outputs/apk/androidTest/fixture/app-fixture-androidTest.apk']:
            text = run(serial,'install','-r',str(apk),timeout=120).decode()
            if 'Success' not in text:
                raise RuntimeError(text)
        launch = run(serial,'shell','am','start','-W','-n','jp.cardsp.lab.app/jp.cardsp.lab.car_spectrum.MainActivity').decode()
        item['launched'] = 'Status: ok' in launch
        item['pid'] = run(serial,'shell','pidof','jp.cardsp.lab.app').decode().strip()
        # The optional Android platform reverb is a distinct implementation,
        # not part of the authored/shared-kernel compatibility claim. Its full
        # diagnostic runs (and failures) remain in android_compat_*_tests logs.
        classes = ','.join('jp.cardsp.lab.car_spectrum.'+name for name in [
            'ExternalEqTest','HomeShortcutTest','KeySoundTest','LibraryPlaybackTest',
            'MusicLauncherTest','MusicRemoteTest','SystemCoreTest'])
        text = run(serial,'shell','am','instrument','-w','-e','class',classes,
                   'jp.cardsp.lab.app.fixture.test/androidx.test.runner.AndroidJUnitRunner',timeout=180).decode(errors='replace')
        (ROOT / f'logs/android_compat_{sdk}_core_20261026.log').write_text(text,encoding='utf-8')
        item['scope'] = 'app playback, controls, authored DSP core; not system module / optional platform reverb'
        item['optional_platform_reverb'] = 'not equivalent to the authored DSP; not certified'
        matched = re.search(r'OK \((\d+) tests?\)',text)
        item['tests'] = int(matched.group(1)) if matched else 0
        item['ok'] = bool(matched and item['launched'] and item['pid'] and 'FAILURES!!!' not in text and 'Process crashed' not in text)
        results=[old for old in results if old['sdk']!=sdk]+[item]
        results.sort(key=lambda old: old['sdk'])
        (OUT/'results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(item),flush=True)
    return 0 if all(item['ok'] for item in results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
