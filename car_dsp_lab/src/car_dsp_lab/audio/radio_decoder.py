"""A bounded, cancellable FFmpeg pipe. Audio is never saved to disk."""

import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import numpy as np

from car_dsp_lab.audio.radio_stream import RadioError
from car_dsp_lab.common.paths import PROJECT_ROOT


def ffmpeg_path():
    bundled = PROJECT_ROOT / "vendor/ffmpeg/bin/ffmpeg.exe"
    path = str(bundled) if bundled.is_file() else shutil.which("ffmpeg")
    if not path and os.name == "nt":
        packages = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WinGet/Packages"
        path = next((str(p) for p in packages.glob("Gyan.FFmpeg_*/ffmpeg-*/bin/ffmpeg.exe")), None)
    if not path:
        raise RadioError("ラジオ再生に必要なFFmpegが見つかりません。")
    return path


class RadioDecoder:
    def __init__(self, stream, cancel):
        self.stream, self.cancel = stream, cancel
        self.process = None
        self.closed = threading.Event()
        self.last_data = time.monotonic()
        self.feeder_error = None

    def __enter__(self):
        args = [ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-nostdin"]
        if self.stream.websocket:
            args += ["-probesize", "32768", "-analyzeduration", "1000000", "-i", "pipe:0"]
        else:
            args += ["-rw_timeout", "15000000", "-protocol_whitelist", "http,https,tcp,tls,crypto"]
            if self.stream.headers:
                args += ["-headers", "".join(f"{k}: {v}\r\n" for k, v in self.stream.headers.items())]
            args += ["-i", self.stream.url]
        args += ["-vn", "-f", "f32le", "-ac", "2", "-ar", "48000", "pipe:1"]
        self.process = subprocess.Popen(
            args, stdin=subprocess.PIPE if self.stream.websocket else subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        self.watcher = threading.Thread(target=self._watch, name="radio-watch", daemon=True)
        self.watcher.start()
        self.feeder = None
        if self.stream.websocket:
            self.feeder = threading.Thread(target=self._feed, name="radio-network", daemon=True)
            self.feeder.start()
        return self

    def _watch(self):
        while not self.closed.wait(0.05):
            if self.cancel.is_set() or time.monotonic() - self.last_data > 25:
                try:
                    self.process.kill()
                except OSError:
                    pass  # The decoder can exit between the watchdog ticks.
                return

    def _feed(self):
        from websockets.sync.client import connect

        try:
            with connect(self.stream.url, origin="https://www.jcbasimul.com",
                         subprotocols=["listener.fmplapla.com"], open_timeout=10,
                         close_timeout=0.5, max_size=2_000_000, max_queue=8) as ws:
                ws.send(self.stream.token)
                last_message = time.monotonic()
                while not self.closed.is_set() and not self.cancel.is_set():
                    try:
                        message = ws.recv(timeout=0.25)
                    except TimeoutError:
                        if time.monotonic() - last_message > 15:
                            raise RadioError("配信が途切れました。") from None
                        continue
                    last_message = time.monotonic()
                    if not isinstance(message, bytes):
                        raise RadioError("配信音声を受信できませんでした。")
                    self.process.stdin.write(message)
                    self.process.stdin.flush()
        except Exception:  # noqa: BLE001 -- network worker; never expose signed URLs
            # Exceptions can include signed URLs; expose only a fixed message.
            self.feeder_error = "コミュニティFMとの接続が途切れました。"
        finally:
            try:
                self.process.stdin.close()
            except OSError:
                pass

    def blocks(self):
        while not self.cancel.is_set():
            raw = self.process.stdout.read(1024 * 8)
            if not raw:
                if not self.cancel.is_set():
                    raise RadioError(self.feeder_error or "配信音声を受信できませんでした。")
                return
            if len(raw) % 8:
                raise RadioError("配信音声の形式が不正です。")
            self.last_data = time.monotonic()
            block = np.frombuffer(raw, dtype="<f4").reshape(-1, 2)
            if not np.isfinite(block).all():
                raise RadioError("配信音声に不正なデータがあります。")
            yield np.clip(block, -1, 1)

    def __exit__(self, *_):
        self.closed.set()
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(timeout=3)
        self.process.stdout.close()
        self.watcher.join(timeout=1)
        if self.feeder:
            self.feeder.join(timeout=1)
