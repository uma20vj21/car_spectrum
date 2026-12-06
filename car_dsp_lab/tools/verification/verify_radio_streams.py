"""Check actual live decoding without recording or changing speaker volume."""

import json
import threading
import time

import numpy as np

from car_dsp_lab.audio.radio_decoder import RadioDecoder
from car_dsp_lab.audio.radio_stream import Station, resolve
from car_dsp_lab.common.paths import PROJECT_ROOT


def main():
    results = []
    for service, station in [("radiko", "FMT"), ("radiko", "TBS"),
                             ("jcba", "fmedogawa"), ("jcba", "fmblueshonan")]:
        cancel = threading.Event()
        started = time.monotonic()
        timer = threading.Timer(40, cancel.set)
        timer.start()
        result = {"service": service, "station": station, "audio_saved": False}
        try:
            stream = resolve(Station(service, station, station))
            frames, peak, energy = 0, 0, 0
            with RadioDecoder(stream, cancel) as decoder:
                for data in decoder.blocks():
                    frames += len(data)
                    peak = max(peak, float(np.max(np.abs(data))))
                    energy += float(np.sum(data ** 2))
                    if frames >= 48000 * 2:
                        break
            result.update(ok=frames >= 48000, frames=frames, peak=peak,
                          rms=(energy / max(1, frames * 2)) ** 0.5, area=stream.area)
        except Exception as error:  # noqa: BLE001 -- verification report
            result.update(ok=False, error=type(error).__name__)
        finally:
            timer.cancel()
            result["seconds"] = round(time.monotonic() - started, 2)
        results.append(result)
        print(json.dumps(result, ensure_ascii=False), flush=True)
    report = PROJECT_ROOT / "reports/native_radio/streams.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
