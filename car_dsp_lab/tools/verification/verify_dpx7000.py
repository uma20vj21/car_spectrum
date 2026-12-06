"""Record real SMTC reads and the absolute bass/treble gain of both signal paths."""

import json
import time
from dataclasses import replace

import numpy as np

from car_dsp_lab.common.paths import report_path
from car_dsp_lab.models.sound_presets import Settings
from car_dsp_lab.processing.file_renderer import render_audio
from car_dsp_lab.processing.live_filters import snapshot
from car_dsp_lab.processing.live_processor import LiveProcessor
from car_dsp_lab.windows.media import MediaMonitor


def main():
    folder = report_path("dpx7000")
    folder.mkdir(parents=True, exist_ok=True)
    report = {}
    media = MediaMonitor()
    media.start()
    previous = 0
    samples = []
    deadline = time.monotonic() + 8
    try:
        while len(samples) < 3 and time.monotonic() < deadline:
            if media.received > previous:
                previous = media.received
                samples.append(media.state())
            time.sleep(0.05)
        process = media.process
    finally:
        media.close()
    report["media_samples"] = samples
    report["media_closed"] = process is not None and process.poll() is not None
    assert report["media_closed"]
    assert len(samples) == 3
    if samples[0].get("available") and all(not s.get("playing") for s in samples):
        report["paused_clock_spread"] = max(s["position"] for s in samples) - min(
            s["position"] for s in samples
        )
        assert report["paused_clock_spread"] < 0.05

    rate = 48000
    t = np.arange(rate * 3) / rate
    mono = 0.03 * (np.sin(2 * np.pi * 60 * t) + np.sin(2 * np.pi * 8000 * t))
    source = np.repeat(mono[:, None], 2, axis=1).astype(np.float32)
    settings = Settings(preset_key="k_bypass", eq_mode="User", eq_gains=(12,) + (0,) * 8)
    original, effected = render_audio(source, settings)
    path = folder / "eq_snapshot.bin"
    path.write_bytes(snapshot(settings, rate, True, 1))
    with LiveProcessor(rate) as processor:
        assert processor.load(path)
        processor.process(np.zeros((rate, 2), np.float32))
        live = processor.process(np.pad(source, ((0, 4096), (0, 0))))
        live = live[processor.effect.initialDelay :]
    path.unlink()

    def amplitude(signal, frequency):
        piece = signal[rate : rate * 2, 0]
        return abs(np.dot(piece, np.exp(-2j * np.pi * frequency * t[:rate]))) * 2 / rate

    for name, signal in (("preview", effected), ("live", live)):
        bass = 20 * np.log10(amplitude(signal, 60) / amplitude(original, 60))
        treble = 20 * np.log10(amplitude(signal, 8000) / amplitude(original, 8000))
        report[name] = {"bass_gain_db": float(bass), "treble_gain_db": float(treble)}
        assert abs(bass - 12) < 0.02 and abs(treble) < 0.02
    _, hot = render_audio(source * 12, replace(settings, compression=0))
    report["overload_peak"] = float(np.abs(hot).max())
    assert report["overload_peak"] <= 0.940002
    (folder / "audio_media.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({k: v for k, v in report.items() if k != "media_samples"}, indent=2))


if __name__ == "__main__":
    main()
