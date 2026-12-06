"""Restore pass-through when the GUI terminates, including crashes / force kill."""

from pathlib import Path
import logging
import sys

from car_dsp_lab.windows.configuration_store import ConfigStore
from car_dsp_lab.common.runtime_logging import configure_logging


def main():
    runtime = configure_logging(filename="guardian.log")
    try:
        store = ConfigStore(Path(sys.argv[1]))
        store.token = sys.argv[2]
        # Only the GUI owns this pipe. GUI exit or handle close delivers EOF.
        sys.stdin.buffer.read()
        store.release()
        logging.info("Guardian restored pass-through")
    except Exception:
        logging.exception("Guardian failed")
        raise
    finally:
        runtime.close()


if __name__ == "__main__":
    main()
