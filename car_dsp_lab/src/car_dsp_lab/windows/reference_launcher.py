"""Launch one independent prototype, without changing the main DSP/audio session."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

from car_dsp_lab.common.paths import LOG_DIRECTORY, PROJECT_ROOT
from car_dsp_lab.models.reference_config import load_reference

_child = None
_child_910 = None
_last_dsp_910 = None
_last_9000 = None


def open_reference():
    global _child, _last_9000
    if _child is not None and _child.poll() is None:
        return "DPX-9000MJ試作画面は既に開いています。"
    load_reference()
    _child = _launch("9000", "reference_startup.log")
    _last_9000 = None
    return "DPX-9000MJ試作画面を開きました。PC音声に反応します。試験音やWAVへも切り替えられます。"


def sync_reference_9000(settings, eq_enabled, dsp_enabled, *, playback=None, response=None):
    """Publish actual EQ/display state only when it changes; never wait for a reply."""
    global _last_9000
    child = _child
    if child is None or child.poll() is not None or child.stdin is None:
        return
    message = {
        "event": "display_9000",
        "version": 1,
        "dsp_enabled": bool(dsp_enabled),
        "eq": {
            "name": settings.eq_mode,
            "gains": list(settings.eq_gains),
            "enabled": bool(eq_enabled),
        },
        "playback": playback or {"known": False, "playing": False, "position_s": 0},
    }
    if hasattr(settings, "preset_key"):
        message["sound_field"] = settings.preset_key
    if response is not None:
        message["spectrum_response"] = response
    encoded = (json.dumps(message, allow_nan=False) + "\n").encode("utf-8")
    if encoded == _last_9000:
        return
    try:
        child.stdin.write(encoded)
        child.stdin.flush()
    except (OSError, ValueError):
        _last_9000 = None
        return
    _last_9000 = encoded


def open_reference_910(dsp_enabled=False):
    """Open the display and immediately publish the parent's real DSP setting."""
    global _child_910, _last_dsp_910
    if _child_910 is not None and _child_910.poll() is None:
        sync_reference_910(dsp_enabled)
        return "DPX-910MD試作画面は既に開いています。"
    from car_dsp_lab.models.dpx910 import Profile910

    Profile910()
    _child_910 = _launch("910", "reference_910_startup.log")
    _last_dsp_910 = None
    sync_reference_910(dsp_enabled)
    return "DPX-910MD試作画面を開きました。PC音声に反応する近似動作です。"


def sync_reference_910(enabled, *, response=None):
    """Send changed state only; a closed child must never interrupt main audio."""
    global _last_dsp_910
    if type(enabled) is not bool:
        raise TypeError("DSP状態は真偽値で指定してください。")
    child = _child_910
    if child is None or child.poll() is not None or child.stdin is None:
        return
    if _last_dsp_910 == (enabled, response):
        return
    message = {"event": "dsp_state", "version": 1, "enabled": enabled}
    if response is not None:
        message["spectrum_response"] = response
    try:
        child.stdin.write((json.dumps(message) + "\n").encode("utf-8"))
        child.stdin.flush()
    except (OSError, ValueError):
        _last_dsp_910 = None
        return
    _last_dsp_910 = (enabled, response)


def _launch(model, log_name):
    if importlib.util.find_spec("pygame") is None:
        raise RuntimeError(
            "試作画面用の依存ライブラリがありません。pyproject.tomlから開発環境を更新してください。"
        )
    executable = Path(sys.executable).with_name("python.exe")
    if not executable.is_file():
        executable = Path(sys.executable)
    LOG_DIRECTORY.mkdir(parents=True, exist_ok=True)
    environment = {
        **os.environ,
        "PYTHONUTF8": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYGAME_HIDE_SUPPORT_PROMPT": "1",
    }
    with (LOG_DIRECTORY / log_name).open("ab") as log:
        return subprocess.Popen(
            [str(executable), "-m", "car_dsp_lab", f"--reference-{model}", "--parent-pipe"],
            cwd=PROJECT_ROOT,
            env=environment,
            stdin=subprocess.PIPE,
            stdout=log,
            stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )


def close_reference():
    global _child, _child_910, _last_dsp_910, _last_9000
    for child in (_child, _child_910):
        if child is not None and child.stdin is not None:
            try:
                child.stdin.close()  # EOF requests a normal faded audio shutdown.
            except OSError:
                pass
    _child = None
    _child_910 = None
    _last_dsp_910 = None
    _last_9000 = None
