# Android 13〜17の対応調査

調査日: 2026-10-26。最新の安定メジャー版はAndroid 17（API 37）。Android 17 QPRのベータ版と安定版の互換性は区別する。[公式リリース発表](https://android-developers.googleblog.com/2026/06/Android-17.html)、[Android 17 SDK](https://developer.android.com/about/versions/17/setup-sdk)。

## 判断

アプリ本体（画面、FM/AM、ローカル再生、公式アプリ操作、独自PCM処理）はAndroid 13〜17を対応対象にできる。外部公式アプリの音まで同一の独自DSPに通すシステム部分は、OS番号だけでは対応を決められない。Root取得だけで全機種に同じバイナリを導入できるわけではない。

| OS | API | アプリ側で確認・考慮すること | 外部ソースの完全共通DSP |
|---|---:|---|---|
| Android 13 | 33 | 通知権限、通知アクセス、MediaSession、バックグラウンド再生 | 従来Effects HALへの登録と端末別検証が必要 |
| Android 14 | 34 | FGSタイプと専用権限、起動制限 | 従来HAL/AIDL Effects HALを実機で判定 |
| Android 15 | 35 | 音声フォーカス取得時に前面ActivityまたはFGS、16KiBページ | HAL、オフロード、出力経路ごとの対応が必要 |
| Android 16 | 36 | 大画面・リサイズ、edge-to-edge、同上 | 専用userdebug AVDの通常ミキサーで現行モジュールを検証 |
| Android 17 | 37 | バックグラウンドの再生・音声フォーカス・音量操作に可視Activityまたは適切なFGSが必要 | AIDL対応を含め専用システム側の移植・実機検証が必要 |

Android 17はtargetSdkに関係なく適用される背景音声の変更を含む。現在のアプリはtarget/compile 36のAPKで13と17の動作確認を実施する。17で動くこととtargetSdk 37への移行完了は別。起動時の自動再生やBOOT_COMPLETEDからの音声操作は追加していない。共通DSPはユーザーが開いたActivityからspecialUse FGS、FM/AM・ローカルはmediaPlayback FGSを開始する。

一次資料: [Android 13の通知権限](https://developer.android.com/develop/ui/views/notifications/notification-permission)、[FGSタイプ](https://developer.android.com/develop/background-work/services/fgs/service-types)、[音声フォーカス](https://developer.android.com/media/optimize/audio-focus)、[Android 17の背景音声制限](https://developer.android.com/about/versions/17/changes/bg-audio)。

## システムDSPの移植範囲

Android 14以降はAudio HALがAIDLへ移行している。アップグレード端末等で従来HALが残る場合もあるため、単に「14以降だから現行ライブラリが使えない／使える」とは判断しない。

現行の `system_effect.cpp` は従来の `audio_effect_library_t` / AELI ABI。AIDL専用のEffects HALへそのまま登録できるとの検証はない。AIDL環境ではIEffect・Factory・Descriptor・vendorパラメーターのアダプターをOSビルドに合わせて実装し、共通の `dsp_core.hpp` を内部で使用する。アプリのプリセットやDSPカーネル自体を別の残響へ置き換える必要はない。[AIDL Audio HALの公式仕様](https://source.android.com/docs/core/audio/aidl-implement)。

加えて、遅延バッファのメモリ予算、AudioFlingerによるsession 0休止、FAST/DIRECT/オフロード、USB/Bluetooth等を検証する。通話・キャスト・全アプリの全経路までを現時点で保証しない。Pixel、Nothing、OPPOも機種・OSビルド・HAL・ブートローダー条件で導入可否が異なる。今回、実機のブートローダーやOSは変更していない。

## 今回の検証範囲と資料

合成音のみを使い、別UIDの音源、実際のExoPlayer経路、設定の維持、二重処理、バックグラウンド、外部セッションEQとの共存を分けて検証する。3.3.2の動画再調査は [追補](../../reports/android/system_dsp/VIDEO_FOLLOWUP_20261026.md) を参照。

- 共通DSP: `logs/system_dsp_tests.log` の7件、`reports/android/system_dsp/`。既知の専用AVDでOS休止除外を適用し、外部EQの作成順2通りと低遅延要求時の通常ミキサー経路を検証。
- OS別のアプリ動作と独自カーネル: `reports/android/compatibility_20261026/results.json` と `logs/android_compat_*_core_20261026.log`。13/17は前回3.3.1、14は今回3.3.2で14件合格。15は16KB環境を使用する。
- 任意の標準残響を含めた全テストの初回診断: `logs/android_compat_33_tests_20261026.log` / `android_compat_37_tests_20261026.log`。ストアもブラウザーもないAVDのテスト前提と、互換残響の測定を分けた。標準互換残響のwet tailはこの環境で確認できず、独自DSPと同等の機能として認定しない。
- 16KiB: APK内の8個の64bit ELFと非圧縮ZIP配置を静的検査済み（`reports/android/apk_pages_20261026.json`）。さらに公式API35 `google_apis_ps16k/x86_64` で `getconf PAGESIZE=16384` を確認し、3.3.2の14テストが合格した。ARM64実機・システムDSPモジュールの16KB実行試験とは区別する。初回はBEEPの固定120ms待ちで1件失敗し、再生ヘッドの進行を最大2秒待つ検証へ修正して全件を再実行した。

ARM64実機、16KiB実機、AIDL専用HAL、実際の契約音楽アカウントの再生、OEMの省電力動作は残る。エミュレーターでアプリが動くことと、各メーカー端末へ共通DSPモジュールを導入できることは別である。

AIDL専用HALの移植をこのWindows環境で完了したとは扱わない。現状のディスク空き約16GBに対し、公式AOSP開発要件はLinux・空き400GB以上。対象OSビルドと実機のHALを確定し、そのビルド環境を別途用意する必要がある。[公式開発要件](https://source.android.com/docs/setup/start/requirements)。

16KiBの一次資料: [Androidのページサイズ対応](https://developer.android.com/guide/practices/page-sizes)。
