# Android環境確認用アプリ

Flutter・Java・Gradle・Android SDKの組み合わせを確認する独立したアプリ。横画面、暗色表示、タップ回数を確認する。ラジオ・DSP・Apple Music機能は含まない。

プロジェクト直下から `scripts/android/build_probe.ps1` でビルドする。日本語を含むWindowsパスはAndroid Gradle Pluginで拒否されるため、このスクリプトは専用の物理的なASCIIパスへソースをコピーする。SDKやプロジェクト全体の移動は不要。

出力は `reports/android/car_dsp_environment_probe.apk`、ログは `logs/android_probe_*.log`。このAPKはエミュレーター用のx86_64 debug版。
