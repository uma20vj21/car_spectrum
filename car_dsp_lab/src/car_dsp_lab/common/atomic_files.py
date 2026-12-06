"""Replace APO configuration files safely during engine reloads."""

import os
import time
import uuid
from pathlib import Path


def atomic_write(path: Path, data: bytes):
    temp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        temp.write_bytes(data)
        # APO's parser briefly holds an exclusive file handle during reload.
        for attempt in range(12):
            try:
                os.replace(temp, path)
                return
            except PermissionError:
                if attempt == 11:
                    raise
                time.sleep(0.025)
    finally:
        temp.unlink(missing_ok=True)
