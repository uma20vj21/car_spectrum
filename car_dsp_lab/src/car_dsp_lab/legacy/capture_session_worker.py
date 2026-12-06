"""Legacy capture session run helper."""

import threading
import time
from importlib.metadata import version, PackageNotFoundError
from car_dsp_lab.common.audio_constants import TARGET_RATE
from car_dsp_lab.processing.streaming_processor import StreamingDSP


def run_capture_session(self):
    capture = None
    try:
        import sounddevice as sd

        for package in ("numpy", "scipy", "sounddevice", "SoundCard"):
            try:
                self.runtime_versions[package] = version(package)
            except PackageNotFoundError:
                self.runtime_versions[package] = "unknown"
        self.started_at = time.monotonic()
        processor = StreamingDSP(self.settings)
        shared = sd.WasapiSettings(exclusive=False, auto_convert=True)
        sd.check_output_settings(
            device=self.destination.id,
            channels=2,
            dtype="float32",
            samplerate=TARGET_RATE,
            extra_settings=shared,
        )
        with sd.OutputStream(
            device=self.destination.id,
            channels=2,
            dtype="float32",
            samplerate=TARGET_RATE,
            blocksize=0,
            latency=0.1,
            extra_settings=shared,
            callback=self._output_callback,
        ) as output:
            self.output_latency = float(output.latency)
            self.report("running", "PC音声を処理中 · 安定性優先バッファ")
            if self.source.kind == "loopback":
                capture = threading.Thread(
                    target=self._capture_loopback, name="car-dsp-capture", daemon=True
                )
                capture.start()
                self._process_loop(processor)
            else:
                sd.check_input_settings(
                    device=self.source.id,
                    channels=2,
                    dtype="float32",
                    samplerate=TARGET_RATE,
                    extra_settings=shared,
                )
                with sd.InputStream(
                    device=self.source.id,
                    channels=2,
                    dtype="float32",
                    samplerate=TARGET_RATE,
                    blocksize=0,
                    latency=0.1,
                    extra_settings=shared,
                    callback=self._input_callback,
                ):
                    self._process_loop(processor)
    except Exception as error:
        self._fail(error)
    finally:
        self.stop_requested.set()
        if capture is not None:
            capture.join(timeout=0.5)
        self.last_diagnostics = self.diagnostics()
        if self.failure:
            self.report("error", f"PC音声を開始／継続できません: {self.failure}")
        self.report("stopped", "PC音声を停止しました")
