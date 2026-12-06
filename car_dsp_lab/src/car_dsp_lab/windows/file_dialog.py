"""Windows file dialogs owned by the Flutter application window."""

import ctypes
from ctypes import wintypes as w


class OpenFileName(ctypes.Structure):
    _fields_ = [
        ("lStructSize", w.DWORD),
        ("hwndOwner", w.HWND),
        ("hInstance", w.HINSTANCE),
        ("lpstrFilter", w.LPCWSTR),
        ("lpstrCustomFilter", w.LPWSTR),
        ("nMaxCustFilter", w.DWORD),
        ("nFilterIndex", w.DWORD),
        ("lpstrFile", w.LPWSTR),
        ("nMaxFile", w.DWORD),
        ("lpstrFileTitle", w.LPWSTR),
        ("nMaxFileTitle", w.DWORD),
        ("lpstrInitialDir", w.LPCWSTR),
        ("lpstrTitle", w.LPCWSTR),
        ("Flags", w.DWORD),
        ("nFileOffset", w.WORD),
        ("nFileExtension", w.WORD),
        ("lpstrDefExt", w.LPCWSTR),
        ("lCustData", w.LPARAM),
        ("lpfnHook", ctypes.c_void_p),
        ("lpTemplateName", w.LPCWSTR),
        ("pvReserved", ctypes.c_void_p),
        ("dwReserved", w.DWORD),
        ("FlagsEx", w.DWORD),
    ]


def choose_file(save=False, *, wav_only=False, owner_title="CAR DSP LAB · DPX-770MD"):
    dialog = ctypes.WinDLL("comdlg32", use_last_error=True)
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.FindWindowW.argtypes = [w.LPCWSTR, w.LPCWSTR]
    user.FindWindowW.restype = w.HWND
    buffer = ctypes.create_unicode_buffer("car_dsp_effect.wav" if save else "", 32768)
    options = OpenFileName()
    options.lStructSize = ctypes.sizeof(options)
    options.hwndOwner = user.FindWindowW(None, owner_title)
    options.lpstrFile = ctypes.cast(buffer, w.LPWSTR)
    options.nMaxFile = len(buffer)
    options.nFilterIndex = 1
    options.lpstrFilter = (
        "WAV\0*.wav\0\0"
        if save or wav_only
        else "音声ファイル\0*.wav;*.flac;*.ogg;*.mp3;*.aiff;*.aif\0すべて\0*.*\0\0"
    )
    options.lpstrTitle = "加工した曲をWAVに保存" if save else "48 kHz・16 bit PCM WAVを選択" if wav_only else "曲を選択"
    options.lpstrDefExt = "wav" if save else None
    options.Flags = 0x80000 | 0x800 | 0x8 | (0x2 if save else 0x1000)
    call = dialog.GetSaveFileNameW if save else dialog.GetOpenFileNameW
    call.argtypes = [ctypes.POINTER(OpenFileName)]
    call.restype = w.BOOL
    if call(ctypes.byref(options)):
        return buffer.value
    code = dialog.CommDlgExtendedError()
    if code:
        raise OSError(f"ファイル選択を開けませんでした: {code:#x}")
    return None
