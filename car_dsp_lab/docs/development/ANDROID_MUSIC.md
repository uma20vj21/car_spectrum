# Androidの音楽アプリ連携と操作改善

更新: 2026-10-18。Windowsの通常起動は変更しない。

3.1.0で外部DSP・外部スペアナ・ホームアイコン追加を実装した。設定と制約は[外部音声の処理](ANDROID_EXTERNAL_AUDIO.md)を参照。3.0.1の公式アプリ起動と軽量化は[起動と性能の記録](../../reports/android/LAUNCH_PERFORMANCE_20261018.md)を参照。

## 使い方

1. AndroidにApple MusicまたはSpotifyの公式アプリを導入し、ログインする。必要な契約は公式アプリ側で用意する。
2. 機器/設定 → ソースでApple MusicまたはSpotifyを選ぶ。「Open」または「公式アプリで曲を選ぶ」で公式アプリを直接開く。未導入なら該当アプリのGoogle Playへ移動する。Playアプリがない端末だけストアのWebページへ移動する。
3. 機器/設定 → ソース → 「曲情報・DSP・スペアナの連携設定」→「通知へのアクセス設定」からCAR DSP LABをユーザー自身で許可する。許可するまで曲操作は無効。通知本文は読まず、選択した音楽アプリのMediaSessionを利用する。
4. 公式アプリの検索・ライブラリで曲を選んで再生し、CAR DSP LABへ戻る。起動にはネイティブのMAIN/LAUNCHER Intentを使い、音楽サイトのURLを送らない。ブラウザーで再生するプレビューは連携対象にしない。
5. 曲名・時間・前曲・再生/一時停止・次曲を利用する。再生アプリが公開した操作だけ有効になる。音量は端末のメディア音量を操作する。
6. 任意で「再生中の音楽アプリへ自動追従」をONにする。現在の選択が再生していなければ、Apple Music/Spotifyの再生中セッションに追従する。手動切替後2秒は追従を抑止する。ラジオ受信中は追従しない。

公式アプリが音声とバックグラウンド再生を所有する。CAR DSP LABの画面・ダイアログを閉じても停止要求を送らない。SRCで別ソースへ変更するときには、操作できる選択中のセッションへ一時停止を要求する。

アプリ内の独自検索・ライブラリ一覧は未実装。MusicKit/Spotify SDK・Web APIを使う方式には開発者設定や認証が別途必要で、現在の連携はそれらの資格情報を要求しない。

## 外部音声へEQを適用する方法

| 方法 | 採用と制約 |
| --- | --- |
| Androidの音声セッションEQ | 任意機能として実装。公式再生アプリが音声セッションのOPEN/CLOSEを通知し、端末側で効果を接続できたときだけ適用する |
| アプリ内プレーヤーのPCM処理 | ネットラジオで実装済み。独自SFC・EQ・COMP・ATT・スペアナをすべて使える。ローカルファイル再生への拡張に適する |
| 他アプリ音声のPlayback Capture | 再生側のキャプチャ許可が必要。許可されても元音との二重再生や遅延への対処が必要で、汎用の挿入DSPとして採用していない |
| 全体ミックスへのsession 0接続 | 3.1.0で任意の互換方式として採用。Androidで非推奨の公開APIを使い、端末ごとに可否を判定する。独自PCM処理とは異なる |

機器/設定 → ソース → 曲情報・DSP・スペアナの連携設定で「外部EQ」をONにしてから公式アプリで再生し直す。通知へのアクセス・選択中のメディアセッション・対応する音声セッション通知が必要。未接続なら「接続待ち」と表示する。「外部DSP（端末出力全体）」のON中は二重処理を避けるため個別EQを無効にする。

接続後はメインEQでプリセットを巡回し、機器/設定 → ユーザーEQで調整できる。API28以降はDynamicsProcessingによるステレオ9帯域EQとリミッターを優先する。利用不可なら端末のEqualizerへ各帯域を対数周波数で補間する。後者は端末により帯域数が異なり、前者と同じリミッターは提供しない。他の音質アプリが優先権を持つと適用されない場合がある。

これはAndroid標準EQによる近似で、DPX-770MDやWindowsのフィルターと同じ周波数特性を保証しない。3.1.0の全体DSPは音場・COMP・ATTも標準エンジンで近似し、外部スペアナはVisualizerの実FFTを使う。Rootや音声保存は使用しない。実際のApple Music/Spotifyの対応はバージョン・端末ごとの実再生確認が必要。

## タッチ操作

- メイン画面の実機風表示を維持し、横画面の主操作は48dp以上の領域を確保する。
- Androidの設定・音楽パネルは画面を広く使う。設定タブは横スクロールできる。3.1.1の操作音ON/OFFと試聴は「機器/設定」を開いた直後、タブの上に表示する。
- 音量＋/−はタップで1段階、約0.5秒長押しで0.3秒ごとの連続変更。離す・無効化・部品破棄・バックグラウンド移行で連続処理を止める。操作音は長押し開始時の1回のみ。
- DSPの約1秒長押しOFF、ラジオ＋の約1秒長押しAutoは従来通り。

## 今後の改善候補

1. **端末内ファイルの本体プレーヤー**: 独自DSPを確実に適用できる音楽経路を増やす。Storage Access Frameworkで選択し、メディア通知・バックグラウンドサービスをラジオと共通化する。
2. **外部アプリ実機検証**: Pixel/Nothing/OPPOでセッション通知・Bluetooth/USB・通話割込・端末省電力による影響を確認する。実測前に自動追従や外部EQを既定ONにしない。
3. **操作の分かりやすさ**: 初回の通知許可案内、通信エラー時の回復表示、文字拡大時・TalkBack時の曲名の読み上げを改善する。
4. **長時間検証**: 画面OFFとDoze、回線切替・圏外復帰、発熱と電池、アプリ更新後の再接続を複数端末で確認する。

## 実装と検証

FlutterのSourceController/MusicControllerが選択と表示を担当し、AndroidのMusicRemoteが公式アプリのMediaSession、ExternalEqが音声セッションEQを担当する。音声処理を画面に混在させない。

Android実行テストはテスト所有のMediaSessionとAudioTrackを使う。実際のApple Music/Spotifyのアカウント認証や配信を代替して実証するものではない。検証結果は[今回の記録](../../reports/android/MUSIC_RESULTS_20261018.md)を参照。

一次資料: [MediaSessionManager](https://developer.android.com/reference/android/media/session/MediaSessionManager)、[AudioEffect](https://developer.android.com/reference/android/media/audiofx/AudioEffect)、[DynamicsProcessing](https://developer.android.com/reference/android/media/audiofx/DynamicsProcessing)、[Playback Capture](https://developer.android.com/media/platform/av-capture)、[Media3のバックグラウンド再生](https://developer.android.com/media/media3/session/background-playback)、[Spotify App Remote](https://developer.spotify.com/documentation/android)、[MusicKit](https://developer.apple.com/musickit/)。
