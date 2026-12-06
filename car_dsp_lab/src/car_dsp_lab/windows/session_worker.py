"""Own COM, configuration and capture resources on one audio worker."""

import ctypes
import logging
import subprocess
import sys
import time
from pathlib import Path

from car_dsp_lab.models.windows_output import SetupRequired
from car_dsp_lab.windows.configuration_store import ConfigStore
from car_dsp_lab.windows.default_device import check_endpoint, default_endpoint, installation_path
from car_dsp_lab.windows.output_connection import refresh_output
from car_dsp_lab.windows.output_monitor import OutputMonitor

LOGGER = logging.getLogger(__name__)


def run_session(session):
    monitor = None
    com_initialized = False
    try:
        # Import first: SoundCard rejects S_FALSE during its one-time COM init.
        # Each subsequent worker must also own a COM reference until cleanup.
        import soundcard as sc

        ole32 = ctypes.WinDLL("ole32")
        ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        ole32.CoInitializeEx.restype = ctypes.c_long
        result = ole32.CoInitializeEx(None, 0)
        if result not in (0, 1):
            raise RuntimeError(f"Windows音声の初期化に失敗しました: 0x{result & 0xFFFFFFFF:08x}")
        com_initialized = True
        # Initial validation must fail before claiming configuration ownership.
        try:
            session.endpoint = default_endpoint()
        except SetupRequired:
            raise
        except (OSError, RuntimeError):
            session.endpoint = None
        if session.endpoint:
            session.setup_endpoint = session.endpoint
            check_endpoint(session.endpoint)
        config_root = installation_path()
        session.store = ConfigStore(config_root)
        session.store.attach()
        python = Path(sys.executable)
        guardian_python = (
            str(python.with_name("python.exe"))
            if python.name.casefold() == "pythonw.exe"
            else str(python)
        )
        session.guardian = subprocess.Popen(
            [
                guardian_python,
                "-m",
                "car_dsp_lab.windows.guardian",
                str(config_root),
                session.store.token,
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        monitor = OutputMonitor(sc, session)
        session.started_at = time.time()
        last_check = 0.0
        while not session.stop_requested.is_set():
            if session.guardian.poll() is not None:
                raise RuntimeError("DSP停止監視が終了したため、PC音声を停止しました。")
            if time.monotonic() - last_check >= 0.5:
                last_check = time.monotonic()
                refresh_output(session, monitor, default_endpoint, check_endpoint)
            if session.connection_state == "connected":
                with session.lock:
                    generation, settings, enabled = (
                        session.generation,
                        session.settings,
                        session.enabled,
                    )
                if session.applied_generation != generation:
                    session.store.publish(session.endpoint, settings, enabled)
                    session.applied_generation = generation
                    LOGGER.info(
                        "Applied preset=%s, effect=%s, output=%s",
                        settings.preset_key,
                        enabled,
                        session.endpoint.name,
                    )
                    session.report(
                        "updated",
                        f"Windows既定出力: {session.endpoint.name} · {'DSP音' if enabled else '原音と比較'}",
                    )
            if session.connection_state == "connected":
                monitor.read()
            else:
                session.stop_requested.wait(0.1)
    except Exception as error:
        session.failure = str(error)
        LOGGER.exception("PC audio session failed")
        session.report(
            "setup_required" if isinstance(error, SetupRequired) else "error", str(error)
        )
    finally:
        try:
            if monitor is not None:
                monitor.close()
            if session.store is not None:
                session.store.release()
            if (
                session.guardian is not None
                and session.guardian.stdin is not None
                and not session.guardian.stdin.closed
            ):
                session.guardian.stdin.close()
        finally:
            if com_initialized:
                ole32.CoUninitialize()
            LOGGER.info("PC audio stopped")
            session.report(
                "stopped", "PC音声DSPを停止しました。Windowsの再生音はそのまま出力されます。"
            )
