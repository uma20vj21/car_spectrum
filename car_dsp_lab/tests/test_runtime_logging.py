import logging
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import types
import unittest
import warnings

from car_dsp_lab.common.runtime_logging import configure_logging


class RuntimeLoggingTests(unittest.TestCase):
    def test_console_warnings_and_exceptions_reach_utf8_log_and_hooks_restore(self):
        original = (
            sys.stdout,
            sys.stderr,
            sys.excepthook,
            threading.excepthook,
            warnings.showwarning,
        )
        with tempfile.TemporaryDirectory() as directory:
            runtime = configure_logging(directory)
            try:
                print("プリセット変更")
                sys.stderr.write("diagnostic detail\n")
                with warnings.catch_warnings():
                    warnings.simplefilter("always")
                    warnings.warn("data discontinuity in recording", RuntimeWarning)
                try:
                    raise ValueError("callback failure")
                except ValueError:
                    runtime.exception(*sys.exc_info())
                    runtime.thread_exception(
                        types.SimpleNamespace(
                            exc_type=sys.exc_info()[0],
                            exc_value=sys.exc_info()[1],
                            exc_traceback=sys.exc_info()[2],
                        )
                    )
            finally:
                runtime.close()
            log = (Path(directory) / "app.log").read_text(encoding="utf-8")
            for text in (
                "プリセット変更",
                "diagnostic detail",
                "data discontinuity in recording",
                "ValueError: callback failure",
            ):
                self.assertIn(text, log)
            self.assertEqual(
                (
                    sys.stdout,
                    sys.stderr,
                    sys.excepthook,
                    threading.excepthook,
                    warnings.showwarning,
                ),
                original,
            )

    def test_logs_rotate_and_do_not_accumulate_unbounded_files(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = configure_logging(directory, max_bytes=256)
            try:
                for i in range(30):
                    logging.info("message %s %s", i, "x" * 80)
            finally:
                runtime.close()
            files = list(Path(directory).glob("app.log*"))
            self.assertEqual(len(files), 4)
            self.assertIn("message 29", (Path(directory) / "app.log").read_text())

    @unittest.skipUnless(sys.platform == "win32", "Windows windowless Python")
    def test_pythonw_has_no_console_and_logs_tkinter_and_thread_exceptions(self):
        code = """
import ctypes, sys, threading, warnings
from car_dsp_lab.controllers import application as app
from car_dsp_lab import __main__ as launch_app
from car_dsp_lab.common.runtime_logging import configure_logging
launch_app.configure_logging = lambda: configure_logging(sys.argv[1])
class ProbeApp:
    def __init__(self, root):
        root.withdraw()
        print("console_window=" + str(ctypes.windll.kernel32.GetConsoleWindow()))
        print("非表示起動")
        warnings.warn("data discontinuity in recording", RuntimeWarning)
        def fail():
            raise RuntimeError("callback diagnostic")
        threading.Thread(target=fail).start()
        root.after(10, fail)
        root.after(100, root.destroy)
app.ApplicationController = ProbeApp
sys.argv.append("--legacy")
raise SystemExit(launch_app.main())
"""
        with tempfile.TemporaryDirectory() as directory:
            pythonw = Path(sys.executable).with_name("pythonw.exe")
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
            process = subprocess.Popen(
                [str(pythonw), "-c", code, directory],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            try:
                self.assertEqual(process.wait(timeout=15), 0)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=3)
            log = (Path(directory) / "app.log").read_text(encoding="utf-8")
            for text in (
                "console_window=0",
                "非表示起動",
                "data discontinuity in recording",
                "RuntimeError: callback diagnostic",
                "CAR DSP LAB exited",
            ):
                self.assertIn(text, log)
            self.assertGreaterEqual(log.count("RuntimeError: callback diagnostic"), 2)


if __name__ == "__main__":
    unittest.main()
