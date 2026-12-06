"""Local pull-based BGRA frames; at most one image is in flight per viewer."""

import json
import logging
import os
import struct
import sys
import threading
import time
from collections import deque
from http import HTTPStatus
from urllib.parse import parse_qs, urlsplit

from car_dsp_lab.common.runtime_logging import configure_logging


def main():
    """Serve the original Pygame display in a hidden process until parent EOF."""
    protocol = sys.stdout
    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    runtime = configure_logging(filename="embedded_display.log")
    logger = logging.getLogger(__name__)
    import pygame
    from websockets.exceptions import ConnectionClosed
    from websockets.sync.server import serve

    from car_dsp_lab.controllers.embedded_engine import EmbeddedEngine

    pygame.display.init()
    pygame.display.set_mode((1, 1), pygame.HIDDEN)
    pygame.font.init()
    closed = threading.Event()
    lock = threading.Lock()
    viewer = threading.Lock()
    latest = [0, None]
    saved_engine = [None]

    def read_parent():
        """Replace the pending controls/PCM snapshot; never accumulate a queue."""
        try:
            for line in sys.stdin:
                if len(line) > 450000:
                    raise ValueError("表示更新が大きすぎます。")
                value = json.loads(line)
                if isinstance(value, dict):
                    with lock:
                        latest[0] += 1
                        latest[1] = value
        except (ValueError, OSError):
            logger.exception("Display input failed")
        finally:
            closed.set()

    threading.Thread(target=read_parent, name="display-state", daemon=True).start()
    deadline = time.monotonic() + 5
    while latest[1] is None and not closed.is_set() and time.monotonic() < deadline:
        closed.wait(0.01)
    if latest[1] is None:
        runtime.close()
        return 1
    token = latest[1]["token"]

    def authenticate(connection, request):
        """Accept only this launch's loopback viewer, with no browser origin."""
        parsed = urlsplit(request.path)
        supplied = parse_qs(parsed.query).get("token", [""])[0]
        if parsed.path != "/frames" or supplied != token:
            return connection.respond(HTTPStatus.FORBIDDEN, "Forbidden\n")
        return None

    def display(connection):
        """Render on demand and require the prior frame's decode acknowledgement."""
        if not viewer.acquire(blocking=False):
            connection.close(1013, "Display already connected")
            return
        engine = saved_engine[0]
        revision = sequence = 0
        previous_frame = 0.0
        periods, costs = deque(maxlen=300), deque(maxlen=300)
        last_stats = time.monotonic()
        try:
            while not closed.is_set():
                try:
                    request = json.loads(connection.recv(timeout=0.4))
                except TimeoutError:
                    continue
                width, height = request.get("width"), request.get("height")
                if (
                    type(width) is not int
                    or type(height) is not int
                    or not 1 <= width <= 2048
                    or not 1 <= height <= 1536
                    or width * height > 2097152
                ):
                    raise ValueError("表示サイズが不正です。")
                with lock:
                    serial, packet = latest
                if (
                    request.get("epoch") != packet["epoch"]
                    or request.get("model") != packet["model"]
                ):
                    connection.send('{"wait":true}')
                    continue
                if engine is None or engine.epoch != packet["epoch"]:
                    engine = EmbeddedEngine(packet)
                    saved_engine[0] = engine
                    revision = serial
                elif revision != serial:
                    engine.apply(packet)
                    revision = serial
                # A single reader pulls at 60 Hz; no backlog can grow on either side.
                now = time.monotonic()
                if previous_frame == 0 or now - previous_frame > 0.1:
                    previous_frame = now
                    periods.clear()
                    costs.clear()
                    last_stats = now
                previous_frame += 1 / 60
                delay = previous_frame - now
                if delay > 0:
                    closed.wait(delay)
                elif delay < -1 / 60:
                    previous_frame = now
                started = time.perf_counter()
                surface = engine.render((width, height))
                rendered = time.monotonic()
                if costs:
                    periods.append(rendered - costs[-1][0])
                costs.append((rendered, (time.perf_counter() - started) * 1000))
                sequence += 1
                header = json.dumps(
                    {
                        "version": 1,
                        "model": engine.model,
                        "epoch": engine.epoch,
                        "sequence": sequence,
                        "width": width,
                        "height": height,
                        "row_bytes": width * 4,
                        "format": "BGRA8888",
                        "render_mono_s": time.monotonic(),
                        "render_ms": (time.perf_counter() - started) * 1000,
                    },
                    separators=(",", ":"),
                ).encode("ascii")
                connection.send(
                    struct.pack("<I", len(header)) + header + pygame.image.tobytes(surface, "BGRA")
                )
                if time.monotonic() - last_stats >= 5 and periods:
                    last_stats = time.monotonic()
                    samples = sorted(cost for _stamp, cost in costs)
                    stats = {
                        "client": request.get("client", "unknown"),
                        "frames": sequence,
                        "model": engine.model,
                        "size": [width, height],
                        "acknowledged_fps": len(periods) / sum(periods),
                        "render_ms_p95": samples[int((len(samples) - 1) * 0.95)],
                    }
                    logger.info("Display delivery %s", json.dumps(stats))
                    protocol.write(json.dumps({"stats": stats}) + "\n")
                    protocol.flush()
        except ConnectionClosed:
            pass
        except Exception:
            logger.exception("Embedded display frame failed")
            try:
                connection.send(
                    json.dumps(
                        {"error": "表示画像を作成できませんでした。770へ戻して再選択してください。"}
                    )
                )
            except ConnectionClosed:
                pass
        finally:
            viewer.release()

    try:
        with serve(
            display,
            "127.0.0.1",
            0,
            compression=None,
            origins=[None],
            process_request=authenticate,
            max_size=2048,
            max_queue=1,
            close_timeout=0.3,
        ) as server:
            protocol.write(
                json.dumps({"port": server.socket.getsockname()[1], "version": 1}) + "\n"
            )
            protocol.flush()
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            closed.wait()
            server.shutdown()
            if viewer.acquire(timeout=2):
                viewer.release()
    except Exception:
        logger.exception("Embedded display server failed")
        return 1
    finally:
        pygame.quit()
        runtime.close()
    return 0
