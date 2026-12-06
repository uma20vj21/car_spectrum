# Windows・BluetoothのDSP

## 使い方

Windowsの既定出力で再生し、アプリの **DSP** を押して音場を選ぶか **DSP 開始** を押します。EQは **EQ** ボタンで独立して切り替えます。DSP 停止は音場だけを解除してEQを保持し、アプリ終了時にこのアプリの音声処理を解除します。画面の使い方は [WINDOWS_APP.md](WINDOWS_APP.md) を参照してください。

v2.5では音場・EQ・原音比較の変更時に音声処理を再起動せず、履歴を保持して120msで切り替えます。更新データはAPO設定ツリーの外の`%PROGRAMDATA%/CAR DSP LAB/live_v260/`に配置します。グラフィックEQと調整根拠は [TUNING_V25.md](TUNING_V25.md) を参照してください。

初回のみEqualizer APOの導入が必要です。新しいWindows既定出力を検出すると、アプリがDSP登録を自動開始します。Windowsの管理者確認と短時間の音声サービス再起動が必要です。キャンセル時は同じ起動中に確認を繰り返しません。再試行する場合はアプリを起動し直します。機器の設定と権限を `backups/audio_device_<識別子>.json` へ保存し、既存の機器やEqualizer APOのユーザー設定は保持します。

手動登録・対象機器だけの復元は、管理者のPowerShellで実行します。

```powershell
.\scripts\windows\register_audio_device.ps1 -EndpointGuid '{対象機器のGUID}'
.\scripts\windows\register_audio_device.ps1 -EndpointGuid '{対象機器のGUID}' -Rollback
```

初回導入は `scripts/windows/install_equalizer_apo.ps1`、公式ファイルは `vendor/equalizer_apo/` にあります。既存導入へ機器を追加する場合は、上の機器別登録を使います。

## Bluetoothへの対応

- モノラル入力を仮想ステレオへ展開して音場を処理し、モノラル出力では最後に左右を合成します。
- DSPの実際の音声形式に合わせ、8／16／24／32／44.1／48 kHzと既定機器の設定周波数のFIRを用意します。同じ機器のまま形式が切り替わっても、VSTに通知されるサンプルレートに対応した更新データを読み込みます。
- 接続切れでは古いフィルターとメーターを解除し、再接続を待ちます。既定出力と形式の変更は約0.5秒ごとに確認します。
- SoundCardのWindows単一チャンネル取得の問題を避け、メーターはステレオの再生ループバックとして取得します。取得失敗はDSPとは独立して扱い、楽曲やマイクを録音ファイルへ保存しません。

Classic Bluetoothの通話ではWindowsがHFPへ切り替え、モノラル・低い周波数になる場合があります。機器やWindowsの通信仕様による音質変化は残ります。アプリ自身はBluetoothのマイクを開きません。排他・RAWなど音声拡張を通らない再生にはDSPが適用されない場合があります。

参考: [Microsoft Bluetooth Classic Audio](https://learn.microsoft.com/en-us/windows-hardware/drivers/bluetooth/bluetooth-classic-audio)、[SoundCard公式の既知の問題](https://github.com/bastibe/SoundCard)、[Equalizer APO設定リファレンス](https://sourceforge.net/p/equalizerapo/wiki/Configuration%20reference/)。

## ログ・検証

ログは `logs/app.log`、起動準備は `logs/startup.log`、停止監視は `logs/guardian.log`、機器登録は `logs/audio_device_setup.log` です。機器登録結果は `reports/audio_device_registration_<識別子>.json` に保存します。

自動テストは接続切れ、同一機器の形式変更、モノラル出力、メーター失敗、COMの初期化・解放、音場・EQ・ピーク保護・切替を検証します。v2.5の公式APO照合は8〜192kHzの11ケースで、`reports/windows_insert_engine_v25.json`に記録しています。既定出力での連続切替検証は`reports/live_changes_v25.json`、以前のBluetooth GUI確認は`reports/bluetooth_ui_smoke.json`です。

以前の音場修正は `docs/SOUNDFIELD_FIX.md`、別端点を使う旧方式の記録は `reports/` に残しています。

## v2.5の確認結果

77件の自動テスト、11ケースの公式APOエンジン照合、EQメモリーと自動反映GUIが合格しました。現在のMSIモニター出力では、音場・原音比較・EQの連続変更中にAPO設定ツリーの書換えと無音相当区間がないことを確認しています。今回のBluetooth試聴と物理出力の聴感は未確認です。詳しくは [TUNING_V25.md](TUNING_V25.md) を参照してください。

## v2.4の確認結果（以前の記録）

- 最終構成の自動テスト68件: 合格 (`reports/test_results.txt`)。
- 公式APOエンジンのモノラル・ステレオ10ケース: 合格。
- soundcore Select 4 Goの48 kHzステレオ出力: 登録、PC音声の起動・停止3回、プリセット変更が合格。コンソールなし。
- Bluetooth出力PCM: 原音比較・DSPオンとも計算結果と一致。DSPオンの相関は両チャンネル0.999999999999以上、相対誤差は0.000001未満 (`reports/bluetooth_output_probe.json`)。楽曲データは保存していません。
- 実機での通話モード切り替えは未実施。HFPに相当する8／16 kHzモノラルは公式エンジン、接続切れと形式変更は自動テストで確認しています。
