# Windowsアプリ統合の確定条件

2026-10-06時点。ユーザーが指定した条件を、添付フォルダ内の旧資料と分けて記録する。

## ユーザー指定

- `car_dsp_lab` と `car_spectrum` を1つのWindowsアプリへ統合する。
- 起動は1つのスクリプトから行い、スムーズに立ち上げる。
- Car_SpectrumがUIおよび実音のスペアナとして動作する。
- 既存LABの機能を操作できるボタン・操作画面をそろえる。
- Car_Spectrumの模擬音声などの動作デモを削除する。
- Windowsビルド環境も構築する。
- 起動演出を残し、アプリの最初の起動表示で必ず再生する。
- 作業前にスペアナ実機の再現可否を調査して共有する。

「最初の起動表示」は、アプリを立ち上げるたびに1回再生し、DSP切替や接続のやり直しでは再生しない、と解釈している。インストール後の最初の1回だけで永久に省略する動作にはしない。

## 統合案

`car_dsp_lab` を統合先とし、FlutterのCar_SpectrumをWindowsの前面UI、PythonのLABを音声処理・状態管理のバックエンドにする。起動演出中にバックエンドを準備する。通常起動で開発用ビルドや依存ライブラリのインストールは行わず、作成済みの実行ファイルを起動する。正常終了・異常終了時のDSP停止と設定復元も維持する。

通常起動の入口は `run_windows.vbs` とする。Python本体のMVC構成は `src/car_dsp_lab/` に維持する。資料・ログ・検証結果・バックアップ・起動スクリプトの場所はAGENTS.mdに従う。SpectrumのGit作業内容と未追跡ファイルをバックアップしてから統合する。

削除するデモはCar_Spectrum側の模擬音源・架空の再生情報・演出再生専用の操作を対象とする。起動演出は保持する。旧LABの機能はユーザーの条件に従い引き継ぐ。

## 現在の環境確認

- Flutter 3.47.5 / Dart 3.13.4 が `C:/src/flutter` に存在する。
- Flutterの描画を使った現在のUIの静止画出力は成功した。
- Windowsデスクトップターゲットは認識されている。
- 事前診断ではVisual Studioが未導入だった。Build Tools 2022とC++・CMake・Windows SDKを導入し、Windows環境検査とreleaseビルドが合格した。
- 診断ログ: `logs/windows_build_environment_preflight.log`。

参考: [Flutter公式 Windows環境構築](https://docs.flutter.dev/platform-integration/windows/setup)。AndroidのSDK不足も診断に出るが、今回のWindowsアプリ統合にはAndroidの整備を必須条件としない。

## 今回の実施範囲

統合と環境導入を完了し、起動・実音・DSP・ファイル処理を検証した後、DPX-6100MDの表示修正を実施した。ユーザー指定によりU6120を対象にしない。完了内容と検証範囲は[WINDOWS_APP.md](WINDOWS_APP.md)に記録した。
