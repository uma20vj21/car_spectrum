"""Exercise real hidden-process image IPC using inaudible synthetic PCM only."""

import argparse
import json
import os
import struct
import time
from dataclasses import asdict, replace

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.embedded_service import EmbeddedService
from car_dsp_lab.models.aux_media import AuxMedia
from car_dsp_lab.models.display_settings import DisplaySettings

OUT = PROJECT_ROOT / "reports/embedded_spectrum_20261115"


def unpack(message, model, epoch):
    """Validate the header and exact BGRA length without trusting its sizes."""
    if isinstance(message, str):
        raise TypeError(message)
    length = struct.unpack_from("<I", message)[0]
    meta = json.loads(message[4 : 4 + length])
    raw = message[4 + length :]
    assert meta["model"] == model and meta["epoch"] == epoch
    assert meta["format"] == "BGRA8888" and len(raw) == meta["width"] * meta["height"] * 4
    return meta, raw


def main():
    """Report process lifecycle, mode coverage and full Python-client delivery."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", type=int, default=180)
    parser.add_argument("--sweep", action="store_true")
    arguments = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    service = EmbeddedService()
    report = {
        "scope": "Actual hidden worker + WebSocket + Python client. Inaudible; no audio device or actual player controls. Flutter/native paint FPS is a separate check."
    }
    x = np.arange(4096) / 48000
    wave = (0.13 * np.sin(2 * np.pi * 1000 * x)).astype(np.float32)
    pcm = np.column_stack((wave, wave))
    parent = {
        "dsp_enabled": False,
        "sound_field": "k_bypass",
        "eq": {"name": "Flat", "gains": [0.0] * 9, "enabled": False},
    }
    began = time.monotonic()
    processes = []

    def publish(settings):
        """Refresh one atomic synthetic song/timeline and the latest PCM."""
        now = time.monotonic()
        media = AuxMedia.read(
            {
                "title": "夜のドライブ / Midnight 1998",
                "available": True,
                "position": 121 + now - began,
                "timeline_available": True,
                "playing": True,
                "app_id": "verification-only",
            },
            now,
        )
        service.publish(
            {"display": asdict(settings), "parent": parent, "media": media.wire(), "source": "AUX"},
            pcm,
            48000,
        )

    try:
        for model, size, count in (("dpx9000", (756, 378), 13), ("dpx910", (756, 352), 10)):
            settings = replace(DisplaySettings(), model=model, custom_9000=False)
            service.select(model, on_start=False, on_switch=False)
            publish(settings)
            if service.process.pid not in processes:
                processes.append(service.process.pid)
            deadline = time.monotonic() + 8
            while not service.state().get("url") and time.monotonic() < deadline:
                time.sleep(0.01)
            endpoint = service.state().get("url")
            assert endpoint, service.state()
            forbidden = False
            try:
                with connect(endpoint.split("token=")[0] + "token=wrong", proxy=None):
                    pass
            except InvalidStatus as error:
                forbidden = error.response.status_code == 403
            assert forbidden
            times, render_ms = [], []
            with connect(endpoint, max_size=10_000_000, proxy=None) as connection:
                request = {
                    "width": size[0],
                    "height": size[1],
                    "model": model,
                    "epoch": service.generation,
                    "client": "python-verification",
                }
                for index in range(arguments.frames):
                    if index % 3 == 0:
                        publish(settings)
                    connection.send(json.dumps(request))
                    meta, raw = unpack(connection.recv(timeout=5), model, service.generation)
                    if index >= 30:
                        times.append(time.perf_counter())
                        render_ms.append(meta["render_ms"])
                    if index == arguments.frames - 1:
                        pygame.image.save(
                            pygame.image.frombytes(raw, size, "BGRA"), str(OUT / f"{model}_aux.png")
                        )
                modes = []
                if arguments.sweep:
                    for mode in range(count):
                        settings = replace(
                            settings,
                            **{
                                "analyzer_9000" if model == "dpx9000" else "analyzer_910": mode,
                                **(
                                    {"red_9000": mode, "white_9000": mode}
                                    if model == "dpx9000" and mode < 10
                                    else {}
                                ),
                            },
                        )
                        for step in range(42):
                            if step % 3 == 0:
                                publish(settings)
                            connection.send(json.dumps(request))
                            meta, raw = unpack(
                                connection.recv(timeout=5), model, service.generation
                            )
                        pygame.image.save(
                            pygame.image.frombytes(raw, size, "BGRA"),
                            str(OUT / f"{model}_mode_{mode:02}.png"),
                        )
                        modes.append(mode)
            report[model] = {
                "frames": arguments.frames,
                "size": size,
                "unauthorized_rejected": forbidden,
                "delivery_fps_after_warmup": (len(times) - 1) / (times[-1] - times[0]),
                "delivery_period_ms_p95": float(np.percentile(np.diff(times) * 1000, 95)),
                "render_ms_p95": float(np.percentile(render_ms, 95)),
                "modes_exercised": modes,
            }
            print(json.dumps({model: report[model]}), flush=True)
            time.sleep(0.05)
    finally:
        process = service.process
        service.select("dpx770")
        report["worker_processes"] = processes
        report["worker_exit_code"] = process.returncode if process else None
        report["closed_without_remaining_child"] = service.process is None
        (OUT / "ipc_verification.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )


if __name__ == "__main__":
    main()
