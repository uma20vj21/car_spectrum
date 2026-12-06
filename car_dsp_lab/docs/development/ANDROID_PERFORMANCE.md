# エミュレーターの軽量化と実機確認

更新: 2026-10-18。対象AVD: car_dsp_phone_api36、emulator-5556。

## 普段の起動

scripts/android/start_emulator.vbsを使う。既存のAVDを再利用し、Google PlayやApple Musicのデータを保持する。起動中のAVDへ同時に設定を書き込まない。

| 項目 | 変更前 | 通常起動 |
| --- | --- | --- |
| GPU | SwiftShaderへ固定 | host（このPCでNVIDIA GPUを確認） |
| CPU | 2コア | 4コア |
| RAM | 4096 MB | 4096 MB |
| 物理画面 | 1080×2400 / 420 dpi | 720×1600 / 280 dpi |
| Android論理サイズ | 約411×914 dp | 約411×914 dpを維持 |
| 起動 | 毎回スナップショット無効 | 通常Quick Boot、必要時だけCold Boot |
| APK | debug/JIT | 通常release/AOT、開発署名 |
| 音声 | エミュレーターの直接出力 | SDKの処理後PCMをバッファ付きで出力。詳細はエミュレーター手順書 |

画素数は約56%減る。dpを維持し、同じ横画面の配置を試せる。使用しないカメラを無効化した。Androidのアニメーション倍率や音楽アプリの省電力設定は変更しない。

設定変更前はbackups/android_emulator_before_20261018.iniに保存する。プロファイル変更直後の初回はCold Bootになり得る。起動引数はreports/android/emulator_session.json、GPUと起動結果はlogs/android_emulator_stdout.log。

## 表示不良・起動停止の場合

エミュレーターを終了し、scripts/android/start_emulator_safe.vbsを使う。SwiftShaderとCold Bootで起動するが、WHPXによるCPU仮想化と小さい画面を維持する。同時には起動しない。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\Users\34gtr\OneDrive\ドキュメント\Myproj\car_dsp_lab\scripts\android\start_emulator.ps1" -ColdBoot -Graphics swiftshader
```

元の画素数で確認する場合は、終了後にstart_emulator.ps1 -FullResolutionを使う。GPUの自動選択は-Graphics auto。-SoftwareはWHPXを使えない場合の低速な最終手段で、GPUだけを戻す-Graphics swiftshaderとは異なる。

## ビルドと検証

build_app.ps1は通常release版を生成する。-Mode debugで従来のdebug版にできる。同じ開発署名で、ストア公開用の正式署名は別途必要。生成物はreports/android/car_dsp_lab.apk、モードとSHA256はapp_build.json。

Flutterのdebug版の速度を製品の速度とみなさない。エミュレーターは実機性能のベンチマークではなく、性能調査は実機のprofileモードが基本。今回の表示間隔は短時間の確認値で、タッチ応答、音声遅延、電池を保証しない。

release版はrun-asで私有ログを読めない。画面だけの確認はverify_android_app.py --capture --ui-only、PCMや画面OFFのフレーム数はdebug版で検証する。Android実行テストは専用AVDの別fixtureパッケージで行い、本体アプリの設定・通知許可を保持する。ユーザーの音楽アプリやログインを削除・再設定するテストは行わない。

## 実スマホでの確認

Pixel/Nothing/OPPOの音声経路、Bluetooth/USB、発熱・電池・省電力は実スマホで確認する。最初はUSB接続が簡単。開発者オプションでUSBデバッグを有効にし、PC認証は端末上でユーザー自身が許可する。

SDKのadb devicesで端末IDを確認し、Serialに実際のIDを指定する。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\Users\34gtr\OneDrive\ドキュメント\Myproj\car_dsp_lab\scripts\android\install_app.ps1" -Serial "端末ID"
```

Android 11以降は無線デバッグも使える。初回ペアリングと認証はユーザー自身で行う。エミュレーターでarm64アプリを実行する場合は変換処理が入ることがあり、音楽アプリの速度は一般のarm64スマホと同じとは限らない。

一次資料: [GPU・仮想化](https://developer.android.com/studio/run/emulator-acceleration)、[Quick Boot](https://developer.android.com/studio/run/emulator-snapshots)、[Flutterビルドモード](https://docs.flutter.dev/testing/build-modes)、[Flutter性能計測](https://docs.flutter.dev/perf/ui-performance)、[Android実機接続](https://developer.android.com/studio/run/device)。
