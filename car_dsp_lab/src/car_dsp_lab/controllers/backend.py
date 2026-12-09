"""JSON-lines IPC: the native UI owns the backend through its standard pipes."""

import json
import logging
import queue
import sys
import threading
import time

from car_dsp_lab.common.runtime_logging import configure_logging
from car_dsp_lab.models.spectrum_response import packet_period

LOGGER = logging.getLogger(__name__)


def serve(capture=True):
    protocol = sys.stdout
    runtime = configure_logging(filename="backend.log")
    from car_dsp_lab.controllers.lab_controller import LabController
    from car_dsp_lab.windows.reference_launcher import sync_reference_910, sync_reference_9000

    controller = None
    requests = queue.Queue()

    def emit(message):
        protocol.write(json.dumps(message, ensure_ascii=False, allow_nan=False) + "\n")
        protocol.flush()

    def read_requests():
        try:
            for line in sys.stdin:
                try:
                    value = json.loads(line)
                    if not isinstance(value, dict):
                        raise TypeError("Request must be an object")
                    requests.put(value)
                except (ValueError, TypeError):
                    LOGGER.exception("Invalid frontend request")
        finally:
            requests.put({"method": "close"})

    try:
        controller = LabController(capture=capture)
        emit({"event": "ready", "catalog": controller.catalog(), "state": controller.state()})
        threading.Thread(target=read_requests, name="frontend-input", daemon=True).start()
        next_spectrum = state_time = 0.0
        last_revision = -1
        while True:
            controller.poll()
            sync_reference_910(controller.selection.dsp_enabled and not controller.reference,
                               response=controller.display.spectrum_response)
            sync_reference_9000(
                controller.settings,
                controller.selection.eq_active(controller.settings) and not controller.reference,
                controller.selection.dsp_enabled and not controller.reference,
                response=controller.display.spectrum_response,
                playback={
                    "known": controller.source == "file" and controller.file_loaded,
                    "playing": bool(controller.player.playing),
                    "position_s": int(controller.player.position / 48000),
                },
            )
            try:
                request = requests.get(timeout=max(0.0, min(0.015, next_spectrum - time.monotonic())))
            except queue.Empty:
                request = None
            if request is not None:
                method, params = request.get("method"), request.get("params", {})
                if method == "close":
                    break
                try:
                    result = dispatch(controller, method, params)
                    emit({"id": request.get("id"), "result": result, "state": controller.state()})
                except Exception as error:
                    LOGGER.exception("Frontend action failed: %s", method)
                    controller.error = str(error)
                    controller.changed(str(error))
                    emit(
                        {"id": request.get("id"), "error": str(error), "state": controller.state()}
                    )
            now = time.monotonic()
            if now >= next_spectrum:
                period = packet_period(controller.display.spectrum_response)
                next_spectrum = max(next_spectrum + period, now + period * 0.5)
                spectrum = controller.spectrum_frame()
                controller.sync_embedded(spectrum)
                emit({"event": "spectrum", **spectrum})
            if controller.version != last_revision or now - state_time > 0.5:
                last_revision, state_time = controller.version, now
                emit({"event": "state", "state": controller.state()})
        return 0
    except (BrokenPipeError, OSError):
        LOGGER.info("Frontend pipe closed")
        return 0
    except Exception:
        LOGGER.exception("Backend failed")
        return 1
    finally:
        from car_dsp_lab.windows.reference_launcher import close_reference

        close_reference()
        if controller is not None:
            controller.close()
        runtime.close()


def dispatch(controller, method, params):
    if not isinstance(params, dict):
        raise TypeError("操作パラメーターが不正です。")
    if method == "settings":
        controller.update_settings(params)
    elif method == "display":
        controller.update_display(params)
    elif method == "display_context":
        controller.update_display_context(params)
    elif method == "display_failed":
        if (
            params.get("epoch") == controller.embedded.generation
            and params.get("model") == controller.display.model
        ):
            controller.embedded.fail()
            controller.changed()
    elif method == "user_settings":
        controller.update_user_settings(params)
    elif method == "key_sound":
        controller.key_sound()
    elif method == "dsp_cycle":
        controller.cycle_dsp()
    elif method == "dsp_off":
        controller.dsp_off()
    elif method == "eq_cycle":
        controller.cycle_eq()
    elif method == "spectrum_cycle":
        controller.cycle_spectrum()
    elif method == "media":
        controller.media.request(params.get("action"))
    elif method == "radio_play":
        controller.radio.play(params)
    elif method == "radio_stop":
        controller.radio.stop()
    elif method == "radio_toggle":
        controller.radio.toggle()
    elif method == "apple_music_open":
        import os

        os.startfile("https://music.apple.com/jp/search")
    elif method == "music_open":
        import os
        from urllib.parse import urlsplit

        url = params.get("url", "")
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or parsed.hostname
            not in (
                "music.apple.com",
                "open.spotify.com",
                "music.line.me",
                "radiko.jp",
                "www.jcbasimul.com",
            )
            or parsed.username
            or parsed.password
            or parsed.port not in (None, 443)
            or any(ord(c) < 32 for c in url)
        ):
            raise ValueError("公式プレーヤーのURLが不正です。")
        os.startfile(url)
    elif method == "help":
        import os

        from car_dsp_lab.common.paths import PROJECT_ROOT

        os.startfile(PROJECT_ROOT / "docs/WINDOWS_DEFAULT_DSP.md")
    elif method == "reference_9000":
        from car_dsp_lab.windows.reference_launcher import open_reference

        controller.changed(open_reference())
    elif method == "reference_910":
        from car_dsp_lab.windows.reference_launcher import open_reference_910

        controller.changed(
            open_reference_910(
                dsp_enabled=controller.selection.dsp_enabled and not controller.reference
            )
        )
    elif method == "pc_toggle":
        controller.toggle_pc()
    elif method == "compare":
        controller.toggle_compare()
    elif method == "source":
        controller.select_source(params["source"])
    elif method == "play":
        controller.toggle_play()
    elif method in ("open_file", "export"):
        from car_dsp_lab.windows.file_dialog import choose_file

        path = params.get("path") or choose_file(save=method == "export")
        if path:
            controller.open_file(path) if method == "open_file" else controller.export(path)
    elif method == "demo":
        controller.use_demo()
    elif method == "preview":
        controller.set_preview(params["start"], params["length"])
    elif method == "eq_memory":
        controller.eq_memory(params["slot"], params.get("save", False))
    elif method == "diagnostics":
        return controller.diagnostics()
    elif method == "register_device":
        controller.register_device()
    elif method == "state":
        return controller.state()
    else:
        raise ValueError("不明な操作です。")
    return None
