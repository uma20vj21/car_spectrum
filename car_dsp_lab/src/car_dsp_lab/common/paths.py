"""Project locations shared by the application and development tools."""

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
NATIVE_DLL = Path(__file__).resolve().parents[1] / "resources/car_dsp_dynamics_v260.dll"
LIVE_DLL = Path(__file__).resolve().parents[1] / "resources/car_dsp_live_v260.dll"
# Windows' audio service can read ProgramData; private profile directories can
# deny the service even when the controller and offline benchmarks can read them.
LIVE_DIRECTORY = Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "CAR DSP LAB/live_v260"
LOG_DIRECTORY = PROJECT_ROOT / "logs"


def report_path(name):
    directory = PROJECT_ROOT / "reports"
    directory.mkdir(exist_ok=True)
    return directory / name


def requested_report_path(path):
    path = Path(path)
    result = report_path(path.name) if path.parent == Path(".") else path
    result.parent.mkdir(parents=True, exist_ok=True)
    return result
