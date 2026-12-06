# Android環境構築の記録

2026-10-14。SDK・AVD・確認APKの構築に続き、ユーザーによるSVM/WHPX有効化と再起動後、確認アプリの導入・起動・横画面・タップ操作まで成功した。

現在の操作手順は [エミュレーター手順書](development/ANDROID_EMULATOR.md)、次の本体開発は [Android開発手順](development/ANDROID_NEXT.md)。

## 導入・確認したもの

| 対象 | 内容 |
| --- | --- |
| Android Studio | 既存のC:/Program Files/Android/Android Studio |
| SDK | 既存のC:/Users/34gtr/AppData/Local/Android/Sdk |
| 追加 | Google公式Command-line Tools 23、API 36 Google Play x86_64イメージ |
| Flutter | C:/src/flutter、3.47.5 |
| Java・Gradle | Android Studio付属Java 25.0.3、確認アプリのGradle 9.3.1 |
| AVD | car_dsp_phone_api36、Pixel 7、横画面、RAM 4 GB |
| APK | reports/android/car_dsp_environment_probe.apk、x86_64 debug |

FlutterのSDK/JDKとユーザー環境変数を設定。変更前のANDROID_HOME、JAVA_HOME、Pathはbackups/android_environment_before_20261014.jsonに保存した。SDK本体やFlutter設定全体のバックアップではない。

初回はSVMが未有効で、ソフトウェア起動を241.5秒試行して起動完了せず停止。その後ユーザーがSVMとWHPXを有効化した。現在のアクセラレーター診断はWHPX利用可能、起動検証はbooted/probe_installed/probe_launchedすべてtrue。

日本語のプロジェクトパスはAndroid Gradle Pluginが拒否するため、build_probe.ps1は専用の物理的ASCIIパスへソースをコピーする。パス検査は無効化していない。

確認APKは環境テスト用で、本体のラジオ・DSP・Apple Musicの移植は別工程。SDK、システムイメージ、AVD、実行ファイルは保持する。一時ファイルの削除は自動承認審査に拒否されたため保管している。

検証ログはlogs/android_emulator_verify.log、結果はreports/android/emulator_verification.jsonとsetup_result_20261014.json。
