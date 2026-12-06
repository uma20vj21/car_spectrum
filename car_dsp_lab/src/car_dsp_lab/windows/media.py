"""Music player transport and metadata, isolated from the audio/UI threads."""

import json
import logging
import queue
import subprocess
import threading
import time

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.attenuation import Attenuation

LOGGER = logging.getLogger(__name__)


class MediaMonitor:
    def __init__(self):
        self.process = None
        self.thread = None
        self.value = {"available": False}
        self.received = 0.0
        self.closed = threading.Event()
        self.pending = threading.Event()
        self.commands = queue.Queue()
        self.results = queue.Queue()
        self.control_thread = None
        self.control_process = None
        self.control_action = None
        self.volume_feedback = {"serial": 0}
        self.attenuation = Attenuation()
        self.volume_lock = threading.RLock()
        self.restore_attempts = set()
        self.preferred = ""

    def prefer(self, provider):
        """Restart only the read-only watcher when the selected service changes."""
        preferred = {"apple": "applemusic", "spotify": "spotify"}.get(provider, "")
        if preferred == self.preferred:
            return
        self.preferred = preferred
        self.received = 0.0
        process = self.process
        if process is not None and process.poll() is None:
            try:
                process.terminate()
            except OSError:
                pass

    def start(self):
        self.control_thread = threading.Thread(
            target=self._control, name="MediaControl", daemon=True
        )
        self.control_thread.start()
        self.thread = threading.Thread(target=self._watch, name="MusicPlayer", daemon=True)
        self.thread.start()

    def _watch(self):
        exe = PROJECT_ROOT / "bin/windows/media_watch.exe"
        if not exe.exists():
            LOGGER.warning("Media bridge missing: %s", exe)
            return
        while not self.closed.is_set():
            preference = self.preferred
            try:
                with subprocess.Popen(
                    [str(exe), "--watch", "--prefer", preference],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    encoding="utf-8",
                    creationflags=subprocess.CREATE_NO_WINDOW,
                ) as process:
                    self.process = process
                    if self.closed.is_set():
                        process.terminate()
                    for line in process.stdout:
                        if self.closed.is_set():
                            break
                        value = json.loads(line)
                        if not isinstance(value, dict):
                            continue
                        with self.volume_lock:
                            self.attenuation.observe(value)
                            self.value, self.received = value, time.monotonic()
                            abandoned = [key for key in self.attenuation.records
                                         if key != value.get("volume_id") and key not in self.restore_attempts]
                        if not self.pending.is_set():
                            for key in abandoned:
                                self.restore_attempts.add(key)
                                self._restore_attenuation(key)
                    if process.poll() is None:
                        process.terminate()
                    process.wait(timeout=3)
            except (OSError, ValueError, subprocess.SubprocessError):
                LOGGER.exception("Media session reader failed")
            finally:
                self.process = None
            self.closed.wait(0.05 if preference != self.preferred else 2)

    def state(self):
        if time.monotonic() - self.received > 3:
            return {"available": False, "volume_available": False, "busy": self.pending.is_set()}
        with self.volume_lock:
            return {**self.value, "busy": self.pending.is_set(),
                    "att": self.attenuation.active(self.value),
                    "volume_feedback": dict(self.volume_feedback)}

    def request(self, action):
        if action not in ("toggle", "pause", "next", "previous", "volume_up", "volume_down", "att"):
            raise ValueError("不明な再生操作です。")
        value = self.state()
        capability = {
            "toggle": "can_toggle", "pause": "can_toggle", "next": "can_next", "previous": "can_previous",
            "volume_up": "volume_available", "volume_down": "volume_available",
            "att": "volume_available",
        }[action]
        if self.closed.is_set() or self.control_thread is None:
            raise ValueError("再生操作の接続準備ができていません。")
        if not value.get(capability):
            raise ValueError(
                "Windowsの既定出力が見つかりません。" if action.startswith("volume") or action == "att"
                else "Openから曲を一度再生してください。この操作は現在利用できません。"
            )
        if self.pending.is_set():
            return
        self.pending.set()
        self.commands.put(action)

    def _control(self):
        while not self.closed.is_set():
            try:
                action = self.commands.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                self.control_action = action
                arguments = ["--command", action]
                if action in ("toggle", "pause", "next", "previous") and self.value.get("app_id"):
                    arguments.extend(["--target", self.value["app_id"]])
                before = None
                if action == "att":
                    before = self._volume_snapshot()
                    with self.volume_lock:
                        endpoint, target, att_enabled = self.attenuation.request(before)
                        self.restore_attempts.discard(endpoint)
                    arguments = ["--command", "volume_db_set", str(target), endpoint]
                with subprocess.Popen(
                    [str(PROJECT_ROOT / "bin/windows/media_watch.exe"), *arguments],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8",
                    creationflags=subprocess.CREATE_NO_WINDOW,
                ) as process:
                    self.control_process = process
                    try:
                        if self.closed.is_set() and action != "att":
                            process.terminate()
                        output, _ = process.communicate(timeout=6)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.communicate()
                        raise
                    result = json.loads(output)
                    if not result.get("ok"):
                        LOGGER.warning("Media command %s failed: %s", action, result)
                        raise ValueError("再生操作を適用できませんでした。プレーヤーの状態を確認してください。")
                    if (action.startswith("volume") or action == "att") and result.get("volume_available"):
                        with self.volume_lock:
                            if before is not None and before["volume_id"] == result.get("volume_id"):
                                self.attenuation.applied(before, result, att_enabled)
                            else:
                                if before is None:
                                    self.attenuation.clear(result.get("volume_id"))
                            self.value = {**self.value, **result}
                            self.received = time.monotonic()
                            self.volume_feedback = {
                                "serial": self.volume_feedback["serial"] + 1,
                                "action": action, "confirmed_at": self.received,
                                "volume": result["volume"], "muted": result.get("muted", False),
                                "text": ("ATT ON" if self.attenuation.active(result) else "ATT OFF")
                                if action == "att" else None,
                            }
                    self.results.put((action, None))
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                LOGGER.exception("Media command failed: %s", action)
                self.results.put((action, str(error)))
            finally:
                self.control_process = None
                self.control_action = None
                self.pending.clear()

    @staticmethod
    def _volume_snapshot():
        process = subprocess.run(
            [str(PROJECT_ROOT / "bin/windows/media_watch.exe"), "--volume"],
            capture_output=True, encoding="utf-8", timeout=3,
            creationflags=subprocess.CREATE_NO_WINDOW, check=True,
        )
        return json.loads(process.stdout)

    def close(self):
        self.closed.set()
        process = self.process
        if process is not None and process.poll() is None:
            process.terminate()
        process = self.control_process
        if process is not None and process.poll() is None and self.control_action != "att":
            process.terminate()
        if self.thread:
            self.thread.join(timeout=4)
        if self.control_thread:
            self.control_thread.join(timeout=7)
        for endpoint in list(self.attenuation.records):
            self._restore_attenuation(endpoint)

    def _restore_attenuation(self, endpoint):
        with self.volume_lock:
            record = self.attenuation.records.get(endpoint)
        if record is None:
            return
        try:
            subprocess.run(
                [str(PROJECT_ROOT / "bin/windows/media_watch.exe"), "--command",
                 "volume_restore", str(record.restore_db), endpoint, str(record.applied_db)],
                capture_output=True, timeout=3, check=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            with self.volume_lock:
                if self.attenuation.records.get(endpoint) is record:
                    self.attenuation.clear(endpoint)
        except (OSError, ValueError, subprocess.SubprocessError):
            LOGGER.exception("Could not restore temporary ATT volume")
