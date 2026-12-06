"""Request Windows elevation for one device and inspect its setup result."""

import json
import logging
import re
import subprocess
import threading

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.windows_output import RegistrationRequired, SetupRequired
from car_dsp_lab.windows.default_device import check_endpoint, installation_path

LOGGER = logging.getLogger(__name__)


class AutoRegistration:
    """Register a newly selected output once, without blocking UI/audio workers."""

    def __init__(self, events):
        self.events = events
        self.attempted = set()
        self.checked = set()
        self.active = None

    def observe(self, endpoint, retry=False):
        if endpoint is None or self.active is not None:
            return
        if retry:
            self.attempted.discard(endpoint.id)
            self.checked.discard(endpoint)
        if endpoint in self.checked or endpoint.id in self.attempted:
            return
        try:
            check_endpoint(endpoint)
            self.checked.add(endpoint)
            return
        except RegistrationRequired:
            pass
        except SetupRequired as error:
            self.checked.add(endpoint)
            self.events.put(("registration_error", str(error)))
            return
        self.attempted.add(endpoint.id)
        self.active = endpoint
        self.events.put(("registration_started", endpoint.name))

        def work():
            try:
                installation_path()
                message = register_output(endpoint)
                # Verify rather than treating a completed elevation as success.
                check_endpoint(endpoint)
                self.events.put(("registered", message))
            except Exception as error:
                LOGGER.exception("Automatic output registration failed")
                self.events.put(("registration_error", str(error)))

        threading.Thread(target=work, name="device-registration", daemon=True).start()


def register_output(endpoint):
    guid = endpoint.id.rsplit(".", 1)[-1]
    if not re.fullmatch(r"\{[0-9a-fA-F-]{36}\}", guid):
        raise ValueError("出力機器の識別子が不正です。")
    script = PROJECT_ROOT / "scripts/windows/register_audio_device.ps1"
    report = PROJECT_ROOT / "reports" / f"audio_device_registration_{guid[1:-1]}.json"
    report.unlink(missing_ok=True)
    arguments = f'-NoProfile -ExecutionPolicy Bypass -File "{script}" -EndpointGuid "{guid}"'
    quoted = arguments.replace("'", "''")
    command = (
        "$ErrorActionPreference='Stop'; "
        f"$p=Start-Process powershell.exe -Verb RunAs -WindowStyle Hidden -ArgumentList '{quoted}' -Wait -PassThru; "
        "exit $p.ExitCode"
    )
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command", command],
        check=False,
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
        timeout=180,
    )
    if not report.exists():
        raise RuntimeError(
            "機器登録が完了しませんでした。Windowsの管理者確認を許可して再試行してください。"
        )
    setup = json.loads(report.read_text(encoding="utf-8-sig"))
    if result.returncode or not setup.get("success"):
        raise RuntimeError(
            f"機器登録に失敗しました: {setup.get('error', 'logs/audio_device_setup.log を確認してください。')}"
        )
    return f"「{endpoint.name}」を自動登録しました。"
