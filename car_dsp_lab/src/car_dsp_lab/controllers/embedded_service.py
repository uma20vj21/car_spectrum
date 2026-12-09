"""Own the offscreen renderer process; bounded updates never block audio/UI IPC."""

import base64
import json
import logging
import os
import queue
import secrets
import subprocess
import sys
import threading
from pathlib import Path

from car_dsp_lab.common.paths import LOG_DIRECTORY, PROJECT_ROOT

LOGGER = logging.getLogger(__name__)


class EmbeddedService:
    """One child for the selected deck, with latest-only parent updates."""

    def __init__(self):
        """Delay process startup until a Pygame image is selected."""
        self.process = None
        self.pending = queue.Queue(maxsize=1)
        self.status = {}
        self.generation = 0
        self.model = "dpx770"
        self.token = ""
        self.writer = self.reader = None
        self.log = None
        self.first_selection = True
        self.play_opening = True

    def select(self, model, *, on_start=True, on_switch=True):
        """Change the display generation without touching the audio session."""
        initial, self.first_selection = self.first_selection, False
        if self.model == model:
            return
        self.generation += 1
        self.model = model
        self.play_opening = on_start if initial else on_switch
        if model == "dpx770":
            self.close()
        elif self.process is None:
            self._start()

    def _start(self):
        """Start a hidden process, preserving stdout exclusively for its status."""
        self.token = secrets.token_urlsafe(24)
        self.status = {}
        self.pending = queue.Queue(maxsize=1)
        LOG_DIRECTORY.mkdir(exist_ok=True)
        self.log = (LOG_DIRECTORY / "embedded_startup.log").open("ab")
        executable = Path(sys.executable).with_name("python.exe")
        self.process = subprocess.Popen(
            [str(executable), "-B", "-m", "car_dsp_lab", "--embedded-display"],
            cwd=PROJECT_ROOT,
            env={
                **os.environ,
                "PYTHONUTF8": "1",
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYGAME_HIDE_SUPPORT_PROMPT": "1",
                "SDL_VIDEODRIVER": "dummy",
            },
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self.log,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        process, pending = self.process, self.pending
        self.writer = threading.Thread(target=self._write, args=(process, pending), daemon=True)
        self.reader = threading.Thread(target=self._read, args=(process,), daemon=True)
        self.writer.start()
        self.reader.start()

    def publish(self, state, pcm=None, rate=None):
        """Enqueue one immutable snapshot; discard a superseded unsent update."""
        if self.process is None or self.process.poll() is not None:
            return
        value = {
            **state,
            "model": self.model,
            "epoch": self.generation,
            "token": self.token,
            "play_opening": self.play_opening,
        }
        if pcm is not None:
            value["pcm_rate"] = rate
        item = value, pcm
        try:
            self.pending.put_nowait(item)
        except queue.Full:
            try:
                self.pending.get_nowait()
            except queue.Empty:
                pass
            try:
                self.pending.put_nowait(item)
            except queue.Full:
                pass

    @staticmethod
    def _write(process, pending):
        """Serialize only here, where a slow child cannot stall the backend."""
        try:
            while True:
                item = pending.get()
                if item is None:
                    break
                state, pcm = item
                if pcm is not None:
                    state["pcm"] = base64.b64encode(
                        pcm.astype("<f4", copy=False).tobytes()
                    ).decode("ascii")
                process.stdin.write(
                    (json.dumps(state, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
                )
                process.stdin.flush()
        except (OSError, ValueError):
            LOGGER.info("Offscreen renderer input closed")
        finally:
            try:
                process.stdin.close()
            except OSError:
                pass

    def _read(self, process):
        """Retain only status for this exact process, never an older generation."""
        try:
            for line in process.stdout:
                message = json.loads(line)
                if self.process is process and isinstance(message, dict):
                    self.status = {**self.status, **message}
        except (ValueError, OSError):
            LOGGER.exception("Offscreen renderer status failed")

    def state(self):
        """Expose the local endpoint or a display-specific recoverable error."""
        state = {**self.status, "epoch": self.generation, "model": self.model}
        if self.process is not None and self.process.poll() is not None:
            state["error"] = "表示処理が終了しました。770へ戻して再選択してください。"
        if state.get("port"):
            state["url"] = f"ws://127.0.0.1:{state['port']}/frames?token={self.token}"
        return state

    def fail(self):
        """Release a failed renderer while retaining a recoverable UI message."""
        self.close()
        self.status = {
            "error": "表示に接続できないため770MDを表示しています。設定から機種を選び直してください。"
        }

    def close(self):
        """Request EOF and release this display process, never the audio insert."""
        process, self.process = self.process, None
        if process is not None:
            try:
                self.pending.get_nowait()
            except queue.Empty:
                pass
            self.pending.put_nowait(None)
            try:
                process.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=1)
            process.stdout.close()
        if self.log is not None:
            self.log.close()
            self.log = None
        self.status = {}
