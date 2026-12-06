# Androidエミュレーターの起動・確認手順

2026-10-18更新: 通常起動はGPU描画・720×1600 / 280 dpi・4コア・Quick Boot対応。論理サイズは従来と同等。画面不良時の安全起動、元の画素数での確認、実機への導入は[軽量化と実機確認](ANDROID_PERFORMANCE.md)を参照。以下の確認APKとは別に、現在は本体のinstall_app.vbsを使用する。

2026-10-14: SVM/WHPX有効化後、Android 16の確認APKのインストール・起動、914×411 dpの横画面とタップ操作まで確認済み。

AVD: car_dsp_phone_api36 / Pixel 7 / API 36 Google Play x86_64 / RAM 4 GB。既存SDK・Android Studioを利用する。

## 普段の起動

音声のぶつぶつ対策として、現在はSDKの処理後PCMを400 msバッファでWindowsへ出す。DSP・スペアナの経路を変更せず、エミュレーターの通常のホスト出力を置き換える。start_emulator.vbsから補助プロセスも自動起動する。時計はAsia/Tokyoで起動する。実スマホ版にこの転送や追加バッファは入らない。

初回または別環境へのコピー後は、scripts/android/setup_audio_bridge.ps1を実行してpyproject.tomlのandroid用依存関係を導入する。SDKのgRPCは127.0.0.1:8554だけで認証トークンを要求し、トークンは表示・ログ保存しない。マイク・録音ファイル・追加のAndroid権限は使わない。

音声補助プロセスだけの再接続はstart_audio_bridge.ps1、停止はstop_audio_bridge.ps1。診断はreports/android/audio_bridge_status.jsonとlogs/android_audio_bridge_*.log。buffered起動中に補助プロセスを止めると音は出なくなる。従来の直接出力へ戻す場合は、エミュレーターを終了し、start_emulator.ps1 -Audio defaultで起動する。通常出力へ音が重複して流れる構成にはしない。バッファとWindows出力により約0.5秒の追加遅延があり、音質確認用のエミュレーターに限った対策。

本体アプリの導入には**install_app.vbs**を使用する。[Android本体手順](ANDROID_APP.md)を参照。下記のverify_emulator.vbsは環境確認用。

1. エクスプローラーでcar_dsp_lab/scripts/androidを開く。
2. **start_emulator.vbs**をダブルクリックし、Androidの起動を待つ。
3. **verify_emulator.vbs**をダブルクリック。確認APKをインストール・起動し、結果を表示する。
4. 暗色のCAR DSP LAB画面で横画面とタップ回数を確認する。

通常起動・APK導入に管理者権限は不要。enable_whpx.vbsはWindows機能を初めて有効化するときだけ使用する。

## PowerShellの場合

Win＋Rで `powershell.exe -NoProfile -ExecutionPolicy Bypass` を開く。以下はC:/Windows/system32からでも実行できる。

エミュレーターの起動:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\Users\34gtr\OneDrive\ドキュメント\Myproj\car_dsp_lab\scripts\android\start_emulator.ps1"
```

確認APKの導入・起動:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\Users\34gtr\OneDrive\ドキュメント\Myproj\car_dsp_lab\scripts\android\verify_emulator.ps1"
```

確認用ソースを変更した場合だけ再ビルド:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\Users\34gtr\OneDrive\ドキュメント\Myproj\car_dsp_lab\scripts\android\build_probe.ps1"
```

出力はreports/android/car_dsp_environment_probe.apk。x86_64の確認用debug版であり、一般のarm64スマホ用本体APKではない。

## 結果・エラー

logs/android_emulator_verify.logとreports/android/emulator_verification.jsonを確認する。booted、probe_installed、probe_launchedがすべてtrueなら成功。

| 症状 | 対応 |
| --- | --- |
| -Fileのパスが存在しない | 引用符付き絶対パスを使う。scripts/...は現在位置が基準 |
| SVM/WHPX利用不可 | BIOS、Windows機能、再起動を確認。logs/android_acceleration.logを参照 |
| 5556/5557使用中 | 既に起動中なら、確認スクリプトだけ実行 |
| waitingで終了 | Androidの起動完了、AVD名と端末IDを確認 |
| APKがない | build_probe.ps1を実行 |
| 日本語パスのGradleエラー | build_probe.ps1の専用ASCIIビルド領域を使う |

検証対象の端末IDはemulator-5556。Android Studioからも起動できるが、通常はstart_emulator.vbsを使う。終了はエミュレーター右側の終了ボタンを押す。

## この先

本体UI・JCBA受信・DSP/EQ/ATTの初期移植を実施済み。[Android本体手順](ANDROID_APP.md)に対応範囲と起動方法、[次の開発手順](ANDROID_NEXT.md)に残りの移植工程を記載。
