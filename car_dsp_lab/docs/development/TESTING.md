# テスト・検証手順

共通入口はscripts/testing/run_tests.ps1。現在位置に依存せず実行でき、ログはlogsへ保存する。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\Users\34gtr\OneDrive\ドキュメント\Myproj\car_dsp_lab\scripts\testing\run_tests.ps1"
```

末尾に `-Suite python` または `-Suite flutter` を付けると片方だけ実行する。Androidネイティブ検証は `-Suite android`（SDK/JDK必須、本体ビルドとJUnit）。既定のallはPythonとFlutterで、Android SDKを必須にしない。

`-Suite android -DeviceTests` は加えてCAR DSP LAB専用AVD（emulator-5556）でMediaSession/EQ/外部DSP/実FFT/ホーム起動のAndroid実行テストを行う。専用AVDを先に起動する。実スマホへ誤ってfixtureを導入しないようAVD名を検証する。3.1.0から別packageのjp.cardsp.lab.app.fixtureを使い、本体の設定・通知アクセスを初期化しない。合成音テストの録音権限はfixtureだけに付与し、他の音楽が再生中なら全体出力テストをスキップする。Apple Music/Spotifyの実アカウント再生検証は別途必要。

| 種類 | 配置・結果 |
| --- | --- |
| Python | tests/test_*.py。logs/tests_python.log |
| Flutter | src/car_dsp_lab/views/spectrum/test。logs/tests_flutter.log |
| 音質・実配信・機器 | tools/verification。必要な条件を確認して個別に実行 |
| Android | tools/verification/verify_android_env.py。scripts/android/verify_emulator.vbsから実行可能 |
| Android本体 | -Suite androidで静的解析・APK・PCMのJUnit。verify_android_app.pyで導入/受信診断 |

Flutterは標準のtestフォルダーを維持し、共通入口でまとめて実行する。UI画像・生成データは実行ごとにreports/tests/flutter_日時へ保存する。同じファイルを上書きせず、既存画像のファイルロックを避ける。

car_dsp_lab直下からの個別実行例:

```powershell
.venv/Scripts/python.exe -m unittest discover -s tests -v
.venv/Scripts/python.exe tools/verification/verify_native_backend.py
```

probe_live_audio、verify_radio_noise等は実際の出力・配信へ接続する。通常の自動テストには含めない。ログと測定結果はlogs/reportsへ置く。

`tools/verification/verify_android_background.py --seconds 30` は専用AVDでFMを再生してから実行する。Home→画面OFF後にAsleepになるのを待ち、前後の処理フレーム数・同一プロセス・前景サービスを確認して復帰する。ログはlogs、結果はreports/android/background_screen_off.json。長時間のDoze・実機の省電力制御を検証したことにはならない。

旧run_tests_windows.batを共通PowerShell入口へ置換した。依存はpyproject.tomlに集約し、通常テストでpip installを自動実行しない。
