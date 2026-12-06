# コードの構成

標準的なPythonの **src構成** と、画面を分離する **MVC** を採用しています。機能単位でファイルを分け、名称は役割に合わせています。

## 処理の流れ

「感度」の追従速度は表示設定の `spectrum_response` に1〜5で保存します。`models/spectrum_response.py` が、音声を渡す周期、最新の音をどれだけ重く見るか、バーが目標の高さへ近づく時間を決めます。9000と910は `ReferenceSpectrum`、770はFlutterの `SpectrumAnalyzer` で高さを更新します。音で動き始めた演出の進行は、各描画器が実際の経過秒を使って管理します。[操作と検証条件](specifications/SPECTRUM_RESPONSE_20261201.md)

`run_windows.vbs` → `scripts/windows/start_app.ps1` → `bin/windows/car_dsp_lab.exe`がWindows画面を開きます。Flutterは`python -m car_dsp_lab --backend`を子プロセスとして起動し、JSON行形式で操作・状態・スペアナを交換します。

`controllers/backend.py`が通信、`controllers/lab_controller.py`が操作と状態、`processing/spectrum.py`が実音から表示レベルを計算します。DSP停止中は`windows/spectrum_monitor.py`が既定出力を監視し、DSP中は既存セッションの取得音を利用します。通常終了とパイプ切断は同じ終了処理を通ります。

画面は`views/spectrum/lib/`。その中も`models/`、`controllers/`、`screens/`、`widgets/`、`painters/`に分離しています。旧`controllers/application.py`とTk画面は`--legacy`の保守確認用です。

DPX-9000MJの独立した試作画面は、Windowsの表示設定から`reference_9000`操作を送って開きます。`windows/reference_launcher.py`が子プロセスを管理し、`controllers/reference_app.py`がPygameのイベント、`reference_controller.py`が状態を扱います。設定は`models/reference_config.py`、解析は`processing/reference_spectrum.py`と`reference_motion.py`、試験音・WAVは`audio/reference_audio.py`、描画は`views/reference_view.py`と`reference_dots.py`に分離しています。赤枠の形状は`models/reference_frame.py`。内部音声は`audio/reference_input.py`が上限付きのPCM履歴を持ち、既存の`windows/spectrum_monitor.py`と`output_monitor.py`から48 kHzの連続ブロックを受けます。取得音を再出力しない表示専用経路です。本体とのパイプが閉じたら試作も通常終了します。[操作・素材・制約](development/DPX9000_REFERENCE.md)を参照してください。

- **Model (`models/`)**: 設定、プリセット、機器情報、アプリの状態。
- **View (`views/`)**: ウィンドウとパネル。処理を直接実行せず、操作をControllerへ渡します。
- **Controller (`controllers/`)**: 操作を受け取り、音声処理を呼び、画面を更新します。
- **Audio / Processing**: 音声入出力と音場計算を分離しています。
- **Windows (`windows/`)**: 既定出力、機器登録、DSP設定、接続監視、COMの寿命を扱います。

PC音声は `playback_session.py` が状態と操作、`session_worker.py` が実行、`output_connection.py` が接続変化、`output_monitor.py` がスペアナ用の取得を担当します。

`models/audio_selection.py`がEQを維持したまま音場を有効・無効にする実効設定と巡回順を決定します。`models/equalizer.py`はDPX-770MDの唯一のEQモデル、巡回順、旧設定の移行を定義します。`models/user_settings.py`は操作音ON/OFFとユーザーEQを`backups/user_settings.json`へ保存します。`audio/button_sound.py`は専用WAVをWindowsへ非同期再生し、既存Playerの開始・停止を呼びません。Flutterの`settings_controls.dart`は設定項目のタブをまとめ、音声処理と保存はバックエンドへ渡します。

DSP・EQ・スペアナの操作名はPython側で連番付きの`display_notice`として通知し、Flutterの`header_controller.dart`が3秒だけ表示します。同じ状態の再送では時間を延長しません。`music_controller.dart`はWebView2の公式Apple Music画面と永続ログインプロファイルを管理し、`music_panel.dart`が検索・ライブラリ操作を表示します。

`windows/device_setup.py`の`AutoRegistration`は検出した出力のDSP登録を確認し、未登録の機器を専用ワーカーで登録します。キャンセルされた機器は同じ起動中に再要求しません。登録・失敗をControllerのイベントキューへ返すため画面と音声監視を待たせません。管理者権限が必要な登録処理と復元用レジストリの保存は既存PowerShellスクリプトが担当します。

## 編集する場所

| 変更したいこと | 編集先 |
|---|---|
| 画面の配置・見た目 | `views/spectrum/lib/screens/`、`widgets/`、`painters/` |
| ボタンの動作 | Flutter `controllers/lab_controller.dart`、Python `controllers/backend.py`、`lab_controller.py` |
| プリセット・設定項目 | `models/sound_presets.py`、`models/equalizer.py` |
| EQ・残響・定位 | `processing/equalizer.py`、`room_impulse.py`、`positioning.py` |
| Windows/Bluetoothの接続 | `windows/output_connection.py`、`default_device.py` |
| FIR・DSP設定の更新 | `processing/windows_filter_graph.py`、`live_filters.py`、`windows/configuration_store.py` |
| 音を止めないDSP切替 | `native/live.c`、`native/dynamics.c` |
| グラフィックEQ画面・操作 | `views/spectrum/lib/widgets/lab_controls.dart`、`controllers/lab_controller.py` |
| DPX表示設定と実音入力 | `models/display_settings.py`、`processing/spectrum.py`、Flutter `audio/spectrum_analyzer.dart` |
| Apple Music曲情報・再生操作 | 内蔵WebプレーヤーはFlutter `controllers/music_controller.dart`・`music_script.dart`。Windowsアプリは`native/media.cpp`・`windows/media.py`。表示は`models/media_text.dart` |
| Windows既定出力の音量 | `native/volume.h`、`windows/media.py` |
| クロスライトの動き | Flutter `painters/crosslight.dart`、`audio/spectrum_analyzer.dart` |
| 上部イルカ・曲情報の切替 | Flutter `models/dolphin.dart`、`models/spectrum_frame.dart`、`painters/vfd_painter.dart` |
| 日本語曲名のドット生成とキャッシュ | Flutter `painters/dot_text.dart`、`widgets/spectrum_display.dart` |
| 操作名・音量変更後の3秒表示 | Python `controllers/lab_controller.py`・`windows/media.py`、Flutter `controllers/header_controller.dart` |
| Apple Musicの検索・ライブラリ画面 | Flutter `controllers/music_controller.dart`、`widgets/music_panel.dart` |
| 自動機器登録・復元 | `windows/device_setup.py`、`scripts/windows/register_audio_device.ps1` |
| 起動・ログ | `__main__.py`、`common/runtime_logging.py`、`scripts/windows/start_app.ps1` |
| ライブラリの追加 | `pyproject.toml` |

新しい処理は関連機能のファイルへ置き、独立した役割が増えたら分割します。画面と音声処理を同じファイルへ戻さず、変更後は対応するテストを実行します。`legacy/` は旧入力転送方式の比較検証だけで、通常のGUIは使用しません。

第三者のソースや生成結果は本体コードと分離します。移行前のソースは `backups/source_before_mvc.zip` に保存しています。

参考: [Python Packaging User Guide: src構成](https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/)。
