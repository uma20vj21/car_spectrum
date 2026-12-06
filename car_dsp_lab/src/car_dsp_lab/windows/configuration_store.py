"""Manage our APO include while preserving existing filters."""

import json
import os
import threading
import uuid
from pathlib import Path

from car_dsp_lab.common.atomic_files import atomic_write
from car_dsp_lab.common.paths import LIVE_DIRECTORY, LIVE_DLL
from car_dsp_lab.common.processes import process_alive as _process_alive
from car_dsp_lab.models.sound_presets import Settings
from car_dsp_lab.models.windows_output import DefaultEndpoint
from car_dsp_lab.processing.live_filters import live_config, snapshot

INCLUDE = r"Include: car_dsp_lab\active.txt"


class ConfigStore:
    """Own a small included config. Existing user filters are preserved."""

    def __init__(self, root: Path, runtime: Path | None = None):
        self.root = root
        self.runtime = LIVE_DIRECTORY if runtime is None else runtime
        self.directory = root / "car_dsp_lab"
        self.active = self.directory / "active.txt"
        self.owner = self.directory / "owner.json"
        self.token = uuid.uuid4().hex
        self.lock = threading.RLock()
        self.generation = 0

    def attach(self):
        self.directory.mkdir(exist_ok=True)
        if self.owner.exists():
            info = json.loads(self.owner.read_text(encoding="utf-8"))
            if _process_alive(info["pid"]):
                raise RuntimeError(
                    "別のCAR DSP LABがPC音声を使用しています。先に停止してください。"
                )
            self.owner.unlink()
        try:
            with self.owner.open("xb") as handle:
                handle.write(json.dumps({"pid": os.getpid(), "token": self.token}).encode())
        except FileExistsError as error:
            raise RuntimeError("別のCAR DSP LABがPC音声を使用しています。") from error
        try:
            self.disable()
            # APO watches every file in configPath and its entire subtree,
            # including binary snapshots. Keep all live data outside that tree.
            if self.runtime.resolve().is_relative_to(self.root.resolve()):
                raise RuntimeError("DSP更新データはAPO設定フォルダーの外に置く必要があります。")
            self.runtime.mkdir(parents=True, exist_ok=True)
            plugin = LIVE_DLL
            if not plugin.is_file():
                raise RuntimeError(
                    "DSPモジュールがありません。アプリのresourcesフォルダーを確認してください。"
                )
            self.plugin = self.runtime / LIVE_DLL.name
            if not self.plugin.exists() or self.plugin.read_bytes() != plugin.read_bytes():
                atomic_write(self.plugin, plugin.read_bytes())
            main = self.root / "config.txt"
            original = main.read_bytes() if main.exists() else b""
            # Shlwapi's PathRemoveFileSpec (used by the APO convolver) expects
            # backslashes even though Windows can open a forward-slash Include.
            legacy = b"Include: car_dsp_lab/active.txt"
            if legacy in original:
                original = original.replace(legacy, INCLUDE.encode("utf-8"))
                atomic_write(main, original)
            text = original.decode("utf-8-sig")
            if INCLUDE.casefold() not in [line.strip().casefold() for line in text.splitlines()]:
                backup = self.directory / "config_before_car_dsp.txt"
                if not backup.exists():
                    backup.write_bytes(original)
                # Reset only the scope inherited by our include; no user filters
                # are removed. Original config is backed up before the first edit.
                addition = (
                    "\n# CAR DSP LAB managed insert\nDevice: all\nStage: post-mix\nChannel: all\n"
                    + INCLUDE
                    + "\n"
                )
                atomic_write(main, original + addition.encode("utf-8"))
        except Exception:
            self.release()
            raise

    def publish(self, endpoint: DefaultEndpoint, settings: Settings, enabled: bool):
        # Windows 11 may keep the same endpoint when Bluetooth changes between
        # media and calls. APO convolution must match the *actual* mix rate.
        rates = sorted({8000, 16000, 24000, 32000, 44100, 48000, endpoint.rate})
        self.generation += 1
        snapshots = []
        for rate in rates:
            snapshots.append(
                (
                    self.runtime / f"live_{rate}.bin",
                    snapshot(settings, rate, enabled, self.generation),
                )
            )
        config = live_config(endpoint.id, self.plugin).encode("utf-8")
        with self.lock:
            if self.owner.exists() and json.loads(self.owner.read_text())["token"] == self.token:
                for path, data in snapshots:
                    atomic_write(path, data)
                # Changing only snapshots leaves the APO graph, convolution
                # history and lookahead buffer running. Device changes reload.
                if not self.active.exists() or self.active.read_bytes() != config:
                    atomic_write(self.active, config)

    def disable(self):
        with self.lock:
            if self.owner.exists() and json.loads(self.owner.read_text())["token"] == self.token:
                atomic_write(self.active, b"# CAR DSP LAB stopped: Windows audio passes through.\n")

    def release(self):
        with self.lock:
            if self.owner.exists() and json.loads(self.owner.read_text())["token"] == self.token:
                self.disable()
                self.owner.unlink(missing_ok=True)
