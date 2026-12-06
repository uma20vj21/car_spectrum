# ネイティブDSP仕様

現行のWindows処理はv260。ソースはnative、DLLはsrc/car_dsp_lab/resourcesに置く。実機の非公開係数ではなく独自設計。

| ファイル | 用途 |
| --- | --- |
| live.c | VST挿入、分割FFT畳み込み、履歴保持・切替、後段BEEP |
| dynamics.c | ステレオ連動ピーク保護、動的処理 |
| upward.h | 静かな音を持ち上げるCOMP |
| media.cpp / volume.h | Windowsメディアセッション、端末音量・ATT |

## FIRと更新

Pythonが行列FIRを生成し、ProgramData/CAR DSP LAB/live_v260へ原子的に保存する。音声サービスが読み込める領域を使い、APOの監視設定ツリーと分離する。

ヘッダーはlittle-endianの8s6I: CDLFIR5、ABI 2500、sample rate、frame count、compression step、match flag、generation。DLL製品版v260とFIRヘッダーの互換バージョン2500は別の番号。float32の列はL→L、R→R、R→L、L→R。

フィルター準備・読込はバックグラウンド。音声側はFFT履歴を保って約120 msでクロスフェードする。音声コールバックでメモリー確保、ファイルI/O、ロックを行わない。不完全な更新は適用しない。

現行スナップショットでは全体RMS補正を無効にし、音場ONで直接音が一律に下がらないようにする。ピーク保護を維持する。BEEPはFIR・COMPの後段で加算する。

## ビルド・検証

scripts/windows/build_audio.ps1がMSVCでcar_dsp_live_v260.dllとcar_dsp_dynamics_v260.dllをビルドする。build_media.ps1がmedia_watch.exeを作る。通常はbuild_windows.ps1からまとめて実行する。

Python自動テストでFIR、遷移、COMP、音量補正を確認し、tools/verificationで必要に応じて基準音や既定出力を検証する。[共通テスト手順](TESTING.md)を参照。

Android移植ではWindowsヘッダー、VST/APO、ファイル監視、COMから共通PCM処理を分離する。[移植手順](ANDROID_NEXT.md)を参照。
