# 音声DSPとCarPlayの実装状況（2026-10-06）

このFlutterアプリは現在、マイク入力のスペアナ表示です。EQ/DSP切替は表示用状態の変更で、PCMへ効果をかけて再生する機能ではありません。CarPlayの音声取り込みも未実装です。

今回、不足していたAndroidの `RECORD_AUDIO` 権限を追加し、日本語のプロジェクトパスでGradleが停止する問題に対応しました。基本画面のFlutterテスト1件とdebug APKのビルドが成功し、パッケージ用Manifestに録音権限が入っていることを確認しました。APKは `build/app/outputs/flutter-apk/app-debug.apk` です。

想定している車内構成は **iPhone → CarPlay受信アプリ → Android搭載ATOTO → スピーカー** です。受信アプリの音声がAndroidの取得可能な音声セッションへ届くか、メーカー独自の経路を通るかは、接続した実機で確認する必要があります。現時点でADB端末は接続されていません。次の確認にはATOTOの型番、Androidバージョン、CarPlay受信アプリ名が必要です。

標準AudioPlaybackCaptureはAndroid 10以上かつ再生側の許可条件を満たした音声だけを取得できます。コピー取得なので、DSP音を追加再生しても原音は自動的には置き換わりません。まず取得のみを確認し、取得可能なら自分の再生音の除外、原音のルーティング、連続切替を順に検証します。[Android公式仕様](https://developer.android.com/media/platform/av-capture)

session 0へEQ等を追加する方式は非推奨で、機種によらずCarPlayへ効くという前提にはできません。取得できない経路ではメーカーの処理ポイントやSDK等の確認が必要になる可能性があります。[AudioEffect公式仕様](https://developer.android.com/reference/android/media/audiofx/AudioEffect)

Windowsの別サンプル `car_dsp_lab` では、Apple Music実曲・指定YouTube動画のDSPオン／オフと出力PCMの一致を実機で検証済みです。実装・測定の詳細は隣の `car_dsp_lab/DEBUG_REPORT_20261006.md` を参照してください。Windowsの成功をそのままATOTOへ転用できるわけではありません。
