"""Offline check against the official Equalizer APO binary, without installation.

The test copy's configuration registry root is redirected to a temporary HKCU
key. No machine registry keys, audio endpoint settings or services are changed.
Only generated synthetic input/output WAVs are written.
"""

import json
import shutil
import subprocess
import tempfile
import uuid
import winreg
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import fftconvolve

from car_dsp_lab.common.paths import LIVE_DLL, report_path
from car_dsp_lab.models.sound_presets import Settings
from car_dsp_lab.processing.live_filters import live_config, snapshot
from car_dsp_lab.processing.native_dynamics import Dynamics
from car_dsp_lab.processing.windows_filter_graph import matrix_impulse

BASE = Path(__file__).resolve().parents[2]


def main():
    runtime = BASE / "vendor/equalizer_apo/equalizerapo-runtime"
    original = (runtime / "Benchmark.exe").read_bytes()
    registry = "HKEY_CURRENT_USER\\SOFTWARE\\CDLB" + uuid.uuid4().hex[:6]
    before = "HKEY_LOCAL_MACHINE\\SOFTWARE\\EqualizerAPO".encode("utf-16-le")
    after = registry.encode("utf-16-le")
    if len(after) > len(before) or original.count(before) == 0:
        raise RuntimeError("Portable benchmark redirection was not found.")
    patched = original.replace(before, after + bytes(len(before) - len(after)))
    binary = runtime / "Benchmark-car-dsp-test.exe"
    binary.write_bytes(patched)
    key_name = registry.split("\\", 1)[1]
    results = []
    try:
        with tempfile.TemporaryDirectory(prefix="car-dsp-engine-") as directory:
            root = Path(directory) / "config"
            root.mkdir()
            live_root = Path(directory) / "live"
            live_root.mkdir()
            plugin_path = live_root / LIVE_DLL.name
            shutil.copyfile(LIVE_DLL, plugin_path)
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_name) as handle:
                winreg.SetValueEx(handle, "ConfigPath", 0, winreg.REG_SZ, str(root))
                winreg.SetValueEx(handle, "InstallPath", 0, winreg.REG_SZ, str(runtime))
            endpoint = "{0.0.0.00000000}.{59557360-27d1-4a31-b782-14e3571765d6}"
            for rate, channels, compression, enabled in [
                (8000, 1, 0, True),
                (16000, 1, 3, True),
                (24000, 1, 0, True),
                (32000, 2, 0, True),
                (44100, 2, 0, True),
                (48000, 2, 0, True),
                (48000, 2, 3, True),
                (96000, 2, 0, True),
                (192000, 2, 3, True),
                (16000, 1, 0, False),
                (48000, 2, 0, False),
            ]:
                settings = Settings(
                    position="Front Right",
                    bass_db=3,
                    treble_db=-2,
                    compression=compression,
                    eq_gains=(0, 0, 0, 0, 3, 0, 0, 0, 0),
                    eq_mode="User",
                )
                ir, gain = matrix_impulse(settings, rate)
                subdirectory = root / "car_dsp_lab"
                subdirectory.mkdir(exist_ok=True)
                (live_root / f"live_{rate}.bin").write_bytes(snapshot(settings, rate, enabled, 1))
                config = live_config(endpoint, plugin_path)
                (subdirectory / "active.txt").write_text(config, encoding="utf-8")
                (root / "config.txt").write_text(
                    "Include: car_dsp_lab\\active.txt\n", encoding="utf-8"
                )
                x = np.zeros((rate * 2, channels), dtype=np.float32)
                x[: rate // 3] = np.random.default_rng(938).normal(0, 0.08, (rate // 3, channels))
                sf.write(root / "input.wav", x, rate, subtype="FLOAT")
                p = subprocess.run(
                    [
                        str(binary),
                        "--nopause",
                        "-v",
                        "--guid",
                        endpoint.rsplit(".", 1)[-1],
                        "--batchsize",
                        "480",
                        "-i",
                        str(root / "input.wav"),
                        "-o",
                        str(root / "output.wav"),
                    ],
                    capture_output=True,
                    check=False,
                    timeout=60,
                )
                log = (p.stdout + p.stderr).decode("utf-8", errors="replace")
                if p.returncode:
                    raise RuntimeError(log)
                y, _ = sf.read(root / "output.wav", dtype="float32", always_2d=True)
                stereo = np.repeat(x, 2, axis=1) if channels == 1 else x
                if enabled:
                    reference = np.column_stack(
                        [
                            fftconvolve(stereo[:, 0], ir[:, 0])[: len(x)]
                            + fftconvolve(stereo[:, 1], ir[:, 2])[: len(x)],
                            fftconvolve(stereo[:, 1], ir[:, 1])[: len(x)]
                            + fftconvolve(stereo[:, 0], ir[:, 3])[: len(x)],
                        ]
                    ).astype(np.float32)
                else:
                    reference = stereo * gain
                plugin = Dynamics(rate, compression if enabled else 0, match=enabled)
                try:
                    reference = plugin.process(reference, block=480, reference=stereo)
                finally:
                    plugin.close()
                delay = 2048 if rate >= 192000 else 1024 if rate >= 96000 else 512
                reference = np.pad(reference, ((delay, 0), (0, 0)))[: len(x)]
                if channels == 1:
                    reference = reference.mean(axis=1, keepdims=True)
                error = float(np.max(np.abs(y - reference)))
                # Benchmark output is PCM16; allow quantization + FIR rounding.
                result = {
                    "sample_rate": rate,
                    "channels": channels,
                    "compression": compression,
                    "enabled": enabled,
                    "maximum_error": error,
                    "output_peak": float(np.max(np.abs(y))),
                    "passed": error < 5e-5,
                }
                results.append(result)
                if not result["passed"]:
                    report_path("insert_engine_failure.txt").write_text(log, encoding="utf-8")
                    raise RuntimeError(str(result))
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key_name)
        binary.unlink(missing_ok=True)
    report_path("windows_insert_engine_v25.json").write_text(
        json.dumps(results, indent=2), encoding="utf-8"
    )
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
