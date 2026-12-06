# Android本体版の導入・開発

版: 2026-10-18。環境確認APKとは別の本体アプリ。packageはjp.cardsp.lab.app。

## 現在使えるもの

- スマホ横画面、SafeArea、可変配置。主要ボタンは48dp以上。Pixel・Nothing・OPPO等の一般的なarm64 Android端末を対象とする。
- DPX-770MD風のドット表示、日本語の16×16ドット、スペアナの同一ペア、イルカ、時計、POSI表示。
- JCBAの地域別局一覧、＋/−選局、iframeを使わないネイティブ受信・復号・再生。AM/radikoの接続経路も実装済みだが、実配信検証は別途必要。
- Media3の前景サービス、通知、メディアセッション、音声フォーカス、イヤホン切断時の停止。
- 9バンドEQ、ユーザーEQと3メモリー、SFC Low/Mid/High、DBB、仮想2chポジション、Room、COMP、詳細調整、ATT。DSP長押しOFFと設定画面のDSP操作。
- ラジオ音量補正: K特性・3秒窓・無音ゲート・−18 LUFS目標、±24 dB、上昇3/下降12 dB毎秒。測定はEQ・DSP・ATTより前。独立BEEP。
- 設定の端末内保存、端末のメディア音量操作。音声診断の端末内保存。
- Apple Music・Spotify公式アプリを直接開き、そのアプリの検索/ライブラリで選曲。MediaSessionによる曲名・時間・曲操作。任意の再生アプリ自動追従と対応音声セッションへの外部EQ。詳しくは[音楽アプリ連携](ANDROID_MUSIC.md)。
- Android設定画面の全面利用・スクロールタブ、音量ボタン長押しの連続変更。
- 3.1.0: 任意の端末出力DSP（Android音場近似・EQ・COMP・ATT）と外部音声の実スペアナ。[設定と制約](ANDROID_EXTERNAL_AUDIO.md)を参照。
- 3.1.1: 設定画面上部に操作音/BEEPのON/OFFと試聴。外部DSP中もONなら再生する。対応する低遅延経路では分離し、通常出力では効果が操作音にも加わることを表示する。
- 専用ランチャーアイコンと「機器/診断 → ホームにアイコンを追加」。Androidの配置確認後、ホームから起動できる。

Androidの音場はKotlinのストリーム処理として移植した初期実装。WindowsのFIR残響と波形一致するものではない。ポジションは2ch仮想表現で、実機の4スピーカー配線を再現するものではない。出力保護は5ms先読み・左右連動のサンプルピーク制御で、Windowsラジオの4倍補間によるピーク検出との差がある。静音開始時のゲイン追従もWindowsの0.8秒事前バッファとは異なる。

## 起動・操作

1. scripts/android/start_emulator.vbsをダブルクリックしてAndroidの起動を待つ。
2. scripts/android/install_app.vbsをダブルクリック。本体APKを更新導入して起動する。
3. **SRCを1回タップしてFMへ切替**。初期状態は音楽アプリの画面で、起動時に勝手に受信しない。
4. ＋/−で局を変更。初期地域は東京、FM配信はJCBA。機器/設定 → ソースから地域・配信サービスを選ぶ。
5. ラジオ受信を終える場合はSRCで音楽アプリへ切替。ラジオの停止ボタンは無効。再接続はエラー時のみ有効。
6. DSPはタップで開始・音場切替、1秒長押しでOFF。EQ・ATT・Disp・SPEANAは各ボタンから操作。

**verify_emulator.vbsは旧環境確認画面用**。本体導入後の通常利用にはinstall_app.vbsを使う。Windows通常起動は従来のrun_windows.vbs。

任意の場所からPowerShellで本体導入:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\Users\34gtr\OneDrive\ドキュメント\Myproj\car_dsp_lab\scripts\android\install_app.ps1"
```

既に導入されている場合、Androidのアプリ一覧にあるCAR DSP LABから起動できる。「機器/設定 → 機器/診断 → ホームにアイコンを追加」でホームへの配置確認を開ける。

## APK・実スマホ

生成物: reports/android/car_dsp_lab.apk。3.0.1から通常ビルドはarm64-v8aとx86_64を含むAOTのrelease APK。署名は従来の開発用キーで、ストア公開版ではない。Android API24以上を宣言するが、現在の実行検証はAPI36エミュレーター。デバッグ用APKはbuild_app.ps1 -Mode debugで作成する。

APKをスマホへ転送し、その端末で許可したインストール元から導入する。またはUSBデバッグが許可された端末をSDKのadb devicesで確認して次を実行する。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\Users\34gtr\OneDrive\ドキュメント\Myproj\car_dsp_lab\scripts\android\install_app.ps1" -Serial "adb devicesに表示される端末ID"
```

実機ではBluetooth/USB/有線出力、音声遅延、発熱、電池、通話、画面OFF、メーカーの省電力制御を確認する。端末出力の切替はAndroidのメディア出力選択を利用する。

## ビルド・ログ

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\Users\34gtr\OneDrive\ドキュメント\Myproj\car_dsp_lab\scripts\android\build_app.ps1" -NativeTests
```

日本語パスのGradle制約を避け、所有情報付きの専用ASCII一時フォルダーでビルドする。元ソースはsrc/car_dsp_lab/views/spectrum。Pythonモデルからcatalog.jsonをビルド時に生成し、Android側で別のプリセット一覧を手書きしない。

| 出力 | 用途 |
| --- | --- |
| reports/android/app_build.json | APKの対象ABI・SHA256 |
| reports/android/native_tests | EQ・ATT・K特性・ピーク・スペアナのJUnit結果 |
| logs/android_app_build.log / android_app_analysis.log | ビルド・静的解析 |
| logs/android_app_install.log | インストール・起動 |
| 端末files/logs/audio_diagnostics.json | 音声形式・処理フレーム数・ゲイン・ピーク |
| 端末files/logs/frontend.log | Flutterエラー・実行出力 |

画面確認はtools/verification/verify_android_app.py --capture --ui-only。PCMの私有ログを読む--capture（--ui-onlyなし）と画面OFF測定はdebug APKで行う。releaseの私有データへADBから迂回アクセスしない。診断に配信認証トークン・署名URLを記録しない。

## 今後の対応

音楽アプリの検索・ログイン・音声再生は公式アプリへ移動して行う。独自のアプリ内検索・ライブラリ一覧、他アプリ全体への独自DSP、音声ファイルLAB、実アンテナ受信は未対応。外部EQは対応する音声セッションだけへAndroid標準の効果を接続するもので、全アプリ・全端末への適用を保証しない。

残響のWindows版との定量比較、radikoの実受信、通信断・自動復帰、実スマホ各メーカーの確認、配布署名・更新手順が次の作業。今回の範囲と実測は[Android本体検証結果](../../reports/android/APP_RESULTS_20261014.md)を参照。

実装根拠: [Media3リリース](https://developer.android.com/jetpack/androidx/releases/media3)、[PCM AudioProcessor](https://developer.android.com/reference/androidx/media3/exoplayer/audio/DefaultAudioSink.Builder)、[バックグラウンド再生](https://developer.android.com/media/media3/session/background-playback)。
