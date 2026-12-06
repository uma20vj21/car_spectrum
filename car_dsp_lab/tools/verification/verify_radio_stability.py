"""Exercise the real live engine; persist counters only, never audio."""

import argparse
import json
import time

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.radio_controller import RadioController


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--level-check', action='store_true')
    args = parser.parse_args()
    radio = RadioController()
    results = []
    try:
        stations = [("radiko", "FMT"), ("radiko", "TBS"),
                    ("jcba", "fmyamato"), ("jcba", "fmodawara")] if args.level_check else [
                        ("radiko", "FMT"), ("radiko", "TBS"), ("jcba", "fmblueshonan")]
        for service, identifier in stations:
            radio.play({"service": service, "id": identifier, "name": identifier})
            end = time.monotonic() + 18
            statuses, last = [], None
            playing_at = None
            while time.monotonic() < end:
                state = radio.state()
                if state['status'] != last:
                    last = state['status']
                    statuses.append(last)
                if state['playing'] and playing_at is None:
                    playing_at = time.monotonic()
                if playing_at is not None and time.monotonic() - playing_at > 12:
                    break
                time.sleep(.05)
            results.append({**radio.state(), 'transitions': statuses,
                            'seconds_playing': round(time.monotonic() - playing_at, 2)
                            if playing_at else 0})
            print(json.dumps(results[-1], ensure_ascii=False), flush=True)
        radio.stop()
    finally:
        radio.close()
    name = 'level_stability_20261014' if args.level_check else 'stability'
    path = PROJECT_ROOT / f'reports/native_radio/{name}.json'
    path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
    return 0 if all(r['playing'] and r.get('underruns') == 0 and
                   r.get('device_underruns') == 0 for r in results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
