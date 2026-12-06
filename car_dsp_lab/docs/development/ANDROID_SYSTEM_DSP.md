# Android共通DSPの導入・検証

更新: 2026-10-26。アプリ3.3.2+9／システム統計プロトコルv3。Windowsの起動口は従来の `run_windows.vbs`。

## 現在の実装

FM/AMの `DspKernel.kt` / `LoudnessMeter.kt` をC++へ移し、OSの通常音楽ミキサーに `CAR DSP LAB Shared PCM` として挿入した。初期反射タップ、4本の残響フィードバック、6回の反復エコー、EQ、COMP、DBB、座席、音量正規化、ATT、リミッターを維持する。SDK標準残響へ合わせてFM/AMを弱める変更はしていない。

```text
FM/AM・ローカル → ExoPlayer → アプリ内DSPをバイパス ─┐
公式音楽アプリ → 通常の音声出力 ───────────────────┴→ OS共通DSP → スピーカー
```

アプリは共通処理器の設定とスペアナを制御し、別アプリが前面でもフォアグラウンドサービスで接続を維持する。音楽の復号・再取得は行わない。システムモジュール未導入でも、FM/AM・ローカルの独自DSPは従来どおり動作する。

「共通DSP」をONにして接続できないとき、外部音楽をAndroid標準の別方式へ自動変更しない。互換音場を使う場合は共通DSPを明示的にOFFにする。互換音場は独自DSPとの一致を保証しない。

## 検証環境

専用AVD `car_dsp_system_api36` / `emulator-5580` / Google APIs Android 16 x86_64 revision 7、SELinux Enforcing。既存のGoogle Play AVD `car_dsp_phone_api36` / 5556とは別。

登録UUID: `84e6e970-32e5-4e51-9c20-647078373730`。この環境は従来Effects HALのAELIライブラリを利用する。通常APKを入れるだけではOSへの登録はできない。

## 起動と更新

以下はプロジェクト直下のPowerShellで実行する。初回の専用AVDは作成済み。`scripts/android/start_emulator.vbs` と `start_system_emulator.vbs` は、いずれも共通DSP用5580を起動する。Google Play通常AVD5556を明示的に使う場合は `start_emulator.ps1`。通常AVDでは外部音楽に同じ独自DSPを適用できない。

画面付き起動では `ensure_system_runtime.ps1` が起動完了を待ち、専用AVDの識別・userdebugを確認してシステム3ファイルのハッシュを照合する。必要なときだけ専用モジュールを再導入し、アプリを更新・起動する。ログは `logs/system_runtime_start.log` / `system_runtime_error.log`。通常AVDの旧版3.2.0も3.3.2へ更新済み。画面下端に環境・処理状態・バージョンを表示する。

```powershell
# 専用AVDの画面とバッファ付き音声出力を起動
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/android/start_system_emulator.ps1

# 起動完了後にアプリを更新
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/android/install_app.ps1 -Serial emulator-5580
```

既に5580が起動中なら起動コマンドは拒否する。画面なしの検証用起動は `-Headless`。音声だけを追加する場合は `start_audio_bridge.ps1 -SystemDsp -WaitForBoot`。専用AVD用の音声ポートは8556、通常AVDは8554であり、音声転送先を混同しない。

ソースから作り直す場合:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/android/build_app.ps1 -NativeTests -StageName car_dsp_android_build_20261026
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/android/build_system_dsp.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/android/install_system_dsp.ps1
```

モジュールのインストール後は専用AVDが再起動する。`install_system_dsp.ps1` は5580・AVD名・userdebugを確認し、実機や通常AVDには導入しない。初回remountで再起動が必要と表示された場合は再起動後に再実行する。

## OS側の変更と復元

元の `audio_effects.xml` とポリシーライブラリを `backups/android_system_dsp_api36/` に保持する。独自DSPの遅延バッファは48kHzで約9MiB、192kHzで約36MiB必要なため、標準AOSPの512KiBのエフェクト予算では拒否される。ライブラリは最大使用量を40000KiBとして申告し、専用AVD側で予算を65535KiBへ拡張した。

予算変更ツールは既知のrevision 7のx86_64ライブラリ全体のSHA-256と命令列を確認し、予算の定数とインライン化された比較だけを変更する。異なるイメージは拒否する。実機や別OSへこのバイナリ変更を流用しない。製品用カスタムOSではAOSPの `EffectDescriptorCollection::MAX_EFFECTS_MEMORY` をソースで変更してビルドする。

```powershell
# 専用AVDを元の登録・メモリ予算へ戻して再起動
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/android/install_system_dsp.ps1 -Restore
```

## 「接続中」と「実際に処理中」の違い

Androidは外部プレイヤーのセッションEQ等を優先し、session 0の挿入エフェクトを休止させることがある。`enabled=true` のまま共通DSPのフレーム数が進まない例を合成音の別アプリで再現した。3.3.1と更新モジュールは、処理器が記録するCLOCK_BOOTTIMEの最終処理時刻で監視し、再生中にフレーム数が止まると「再生中の出力経路で共通DSPを確認できません」と表示する。

3.3.2では専用AVDのOS側にも休止除外を適用した。`tools/maintenance/system_audio_suspend.py` はバックアップのaudioserver全体SHA-256と2か所の命令列、未使用領域を照合し、共通DSPの独自タイプだけを休止対象から外す。従来の除外条件・他エフェクトの判定は維持する。既知のGoogle APIs API36 revision 7 x86_64以外は拒否する。実機へ流用しない。

ソースでの同等変更は `tools/android_system/patches/0001-car-dsp-output-policy.patch`。専用AVDではその判定と同等の既知バイナリ変更を適用・再起動して検証した。OS全体をソースから再ビルドしたわけではない。変更後のハッシュ・対象位置は `reports/android/system_dsp/framework/suspension_policy.json`。元のaudioserverも `backups/android_system_dsp_api36/audioserver` に保持し、`-Restore` で登録・予算とともに復元できる。

別UIDのセッションEQを先に開始する場合・共通DSPの後から開始する場合の両方で処理継続を確認した。公式アプリの音質設定や素材自体の差は別に残る。低遅延の要求も試験したが、実際のFAST/DIRECT経路が存在することの証明ではない。

音量補正は最初の収束後に減衰1.5 dB/s・増幅0.5 dB/s、0.5 dBの不感帯へ移行し、短い楽句へ追従しすぎる変動を抑える。ソース／取得済み曲名の変更時は補正履歴だけを初期化する。反射・エコーのバッファ、係数は維持する。補正値とピーク保護値は設定に表示する。アプリとシステムモジュールは同時に更新すること。

FAST、DIRECT、オフロード、Bluetooth、USB、空間オーディオ、通話、キャストを含む全経路は保証していない。再生フレーム増加は何らかの音声が共通処理器を通った証拠であり、複数音声の全トラックが通ったことまで証明しない。

## 検証と残項目

- `SystemCoreTest`: 11音場×3レベル、複数レート・座席、EQ/COMP/ATTを含む44条件でKotlinとC++を比較。
- `SystemOutputTest` / `verify_system_dsp.py`: 著作権・認証に依存しない合成音を別UIDから再生し、SDKのpost-mix出力の音量・残響を測定。ホスト側の出力波形はビット一致していないため、残響レベルの一致を波形全体の完全一致と扱わない。
- `SystemEngineTest`: 実際のExoPlayer再生とアプリ内DSPバイパス、外部ソース選択前後の設定CRC、バックグラウンドサービス、OFF時の解放を確認。
- `SystemSuspensionTest`: 他セッションのEQを先／後に開始したときの処理継続と、低遅延要求時の通常ミキサーへのフォールバックを確認。

測定は `reports/android/system_dsp/`、ログは `logs/`。Apple Music/Spotifyの実際の契約アカウントでの全設定・全出力経路は別途確認が必要。この専用AVDに公式アプリやGoogle Playがなければ、公式アプリの導入とユーザー本人によるログインを先に行う。

Android 13〜17の対応判断は [OS対応調査](ANDROID_COMPATIBILITY.md) を参照。

一次資料: [AOSP音声エフェクト](https://source.android.com/docs/core/audio/audio-effects)、[AudioFlingerの休止処理](https://android.googlesource.com/platform/frameworks/av/+/refs/heads/android16-release/services/audioflinger/Effects.cpp)、[AIDL Audio HAL](https://source.android.com/docs/core/audio/aidl-implement)。
