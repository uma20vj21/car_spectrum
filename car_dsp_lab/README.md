# CAR DSP LAB

通常起動は **run_windows.vbs**。一つ上のMyprojの同名VBSからも同じアプリを起動できます。通常起動時にビルドやインストールは行いません。

UI、Pythonの制御・音声処理、ネイティブDSPをこのフォルダーに統合しています。[ドキュメント一覧](docs/README.md)を参照してください。

DPX-9000MJの実写スペアナ試作は、Windows版の **機器／設定 → スペアナ／表示 → 試作画面を開く** から起動できます。Windowsの再生音に白バーと赤枠が反応します。[操作と実装](docs/development/DPX9000_REFERENCE.md)、[赤枠の歪み修正・内部音声の検証結果](reports/reference_9000/live_revision/RESULTS.md)を参照してください。

```text
car_dsp_lab/
├─ run_windows.vbs          Windows版の起動入口
├─ pyproject.toml           Python依存ライブラリ
├─ src/car_dsp_lab/         MVC本体・音声処理・Flutter UI
├─ native/                 DSP・メディア操作のC/C++ソース
├─ bin/windows/            Windows版の実行ファイル
├─ scripts/                起動・ビルド・テスト
├─ tests/                  Python自動テスト
├─ tools/verification/     音質・ラジオ・Windows・Android検証
├─ tools/android_probe/    Android環境確認用アプリ
├─ tools/maintenance/      保守用ツール
├─ docs/                   仕様書・手順書・資料
├─ reports/                検証結果
├─ logs/                   実行ログ
├─ backups/                設定・認証状態・復元データ
├─ vendor/                 外部ソフト・ビルド領域
└─ .venv/                  Python実行環境
```

Flutterテストはパッケージ標準のsrc/car_dsp_lab/views/spectrum/testに置き、共通テスト入口から実行します。

Android本体は横画面UI・ネイティブラジオ・DSP・画面OFF再生、Apple Music/Spotify公式アプリ連携の実装まで進めています。[本体の導入](docs/development/ANDROID_APP.md)と[音楽アプリ連携・対応条件](docs/development/ANDROID_MUSIC.md)を参照してください。APKはreports/android/car_dsp_lab.apk。両音楽サービスの実アカウントでの再生と外部EQの対応は実機検証が必要です。
