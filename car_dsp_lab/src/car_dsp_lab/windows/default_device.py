"""Read the current playback format and validate per-device APO registration."""

import struct
import sys
from pathlib import Path

from car_dsp_lab.models.windows_output import DefaultEndpoint, RegistrationRequired, SetupRequired

POST_MIX = "{ec1cc9ce-faed-4822-828a-82a81a6f018f}"
FX = "{d04e05a6-594b-4fb6-a80d-01af5eed7d1d}"


def default_endpoint() -> DefaultEndpoint:
    if sys.platform != "win32":
        raise RuntimeError("PC音声モードはWindows専用です。")
    import winreg

    import soundcard as sc

    speaker = sc.default_speaker()  # IMMDeviceEnumerator; fresh on every call.
    if speaker is None:
        raise RuntimeError(
            "Windowsの既定出力がありません。Windowsのサウンド設定を確認してください。"
        )
    guid = speaker.id.rsplit(".", 1)[-1]
    key = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render\{guid}\Properties"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as handle:
        fmt = winreg.QueryValueEx(handle, "{f19f064d-082c-4e27-bc73-6882a1bb8e4c},0")[0]
    # The registry representation has an 8-byte property header before the
    # WAVEFORMATEX. Equalizer APO's DeviceAPOInfo uses this same offset.
    if len(fmt) < 26 or struct.unpack_from("<H", fmt, 8)[0] not in (1, 3, 0xFFFE):
        raise RuntimeError("Windowsの既定出力の音声形式を読み取れませんでした。")
    channels, rate = struct.unpack_from("<HI", fmt, 10)
    return DefaultEndpoint(speaker.id, speaker.name, rate, channels)


def installation_path() -> Path:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\EqualizerAPO") as key:
            path = Path(winreg.QueryValueEx(key, "ConfigPath")[0])
    except OSError as error:
        raise SetupRequired(
            "同じ出力機器へDSPを挿入するため、Equalizer APOの初期設定が必要です。"
        ) from error
    if not path.is_dir():
        raise SetupRequired(
            "Equalizer APOの設定フォルダーが見つかりません。初期設定を確認してください。"
        )
    return path


def check_endpoint(endpoint: DefaultEndpoint):
    import winreg

    if endpoint.channels not in (1, 2):
        raise SetupRequired("PC音声DSPはモノラル・ステレオ出力に対応しています。")
    if not 8000 <= endpoint.rate <= 192000:
        raise SetupRequired("PC音声DSPは8〜192 kHzの出力に対応しています。")
    guid = endpoint.id.rsplit(".", 1)[-1]
    key = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render\{guid}\FxProperties"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as handle:
            values = []
            for slot in (2, 6, 7, 14, 15):
                try:
                    value = winreg.QueryValueEx(handle, f"{FX},{slot}")[0]
                    values.extend(value if isinstance(value, list) else [value])
                except FileNotFoundError:
                    pass
            try:
                disabled = winreg.QueryValueEx(handle, "{1da5d803-d492-4edd-8c23-e0c0ffee7f0e},5")[
                    0
                ]
            except FileNotFoundError:
                disabled = 0
    except OSError as error:
        raise RegistrationRequired(
            f"Windows既定出力「{endpoint.name}」へEqualizer APOを導入してください。"
        ) from error
    if POST_MIX not in [str(v).casefold() for v in values] or disabled:
        raise RegistrationRequired(
            f"Windows既定出力「{endpoint.name}」のAPOが未設定、または音声拡張が無効です。"
        )
