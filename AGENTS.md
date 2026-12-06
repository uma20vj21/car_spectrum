# プロジェクト構成

- 正式な本体はcar_dsp_lab。UI・DSP・Windows/Android補助スクリプトをこのフォルダーにまとめる。
- 作業時はcar_dsp_lab/AGENTS.mdを読む。MVCとsrc構成を維持する。
- Windows通常起動はrun_windows.vbs。ルートのVBSはcar_dsp_lab内の同名VBSを呼ぶ。
- 開発資料はcar_dsp_lab/docs、検証結果はreports、実行ログはlogs、復元データはbackups。
- 検証ツールはtools/verification、自動テストはtestsとFlutterパッケージのtest。共通入口はscripts/testing/run_tests.ps1。
- backups/legacy_layout_20261014は旧構成の復元用。通常の編集先・起動先として使用しない。
