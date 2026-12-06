"""Keep GUI diagnostics in bounded UTF-8 logs, including Python warnings."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from car_dsp_lab.common.paths import LOG_DIRECTORY
import sys
import threading
import warnings


class LogStream:
    encoding = "utf-8"
    errors = "replace"

    def __init__(self, name, level):
        self.logger = logging.getLogger(name)
        self.level = level
        self.pending = threading.local()

    def write(self, text):
        pending = getattr(self.pending, "text", "") + text
        lines = pending.split("\n")
        self.pending.text = lines.pop()
        for line in lines:
            if line.rstrip("\r"):
                self.logger.log(self.level, line.rstrip("\r"))
        return len(text)

    def flush(self):
        text = getattr(self.pending, "text", "")
        if text:
            self.logger.log(self.level, text)
            self.pending.text = ""

    def isatty(self):
        return False


class RuntimeLogging:
    def __init__(self, directory=None, max_bytes=2 * 1024 * 1024, filename="app.log"):
        directory = Path(directory) if directory else LOG_DIRECTORY
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / filename
        self.handler = RotatingFileHandler(
            self.path, maxBytes=max_bytes, backupCount=3, encoding="utf-8"
        )
        self.handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s [%(threadName)s] %(name)s: %(message)s")
        )
        self.root = logging.getLogger()
        self.previous_level = self.root.level
        self.root.setLevel(logging.INFO)
        self.root.addHandler(self.handler)
        self.stdout, self.stderr = sys.stdout, sys.stderr
        self.exception_hook, self.thread_hook = sys.excepthook, threading.excepthook
        self.showwarning = warnings.showwarning
        sys.stdout = LogStream("stdout", logging.INFO)
        sys.stderr = LogStream("stderr", logging.ERROR)
        logging.captureWarnings(True)
        sys.excepthook = self.exception
        threading.excepthook = self.thread_exception

    def exception(self, kind, value, traceback):
        logging.getLogger("app").error("Unhandled exception", exc_info=(kind, value, traceback))

    def thread_exception(self, args):
        self.exception(args.exc_type, args.exc_value, args.exc_traceback)

    def close(self):
        sys.stdout.flush()
        sys.stderr.flush()
        sys.stdout, sys.stderr = self.stdout, self.stderr
        sys.excepthook, threading.excepthook = self.exception_hook, self.thread_hook
        logging.captureWarnings(False)
        warnings.showwarning = self.showwarning
        self.root.removeHandler(self.handler)
        self.root.setLevel(self.previous_level)
        self.handler.close()


def configure_logging(directory=None, **kwargs):
    return RuntimeLogging(directory, **kwargs)
