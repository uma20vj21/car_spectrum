# Androidのアプリ内再生とMusicKit連携

2026-10-18。目標は、曲検索・ライブラリ選択をCAR DSP LAB内で行い、FM/AMの反射・エコーを維持した同一DSPを使うこと。

## 3.2.0+6で動作する範囲

SRCの設定→MUSIC LIBRARY→「アプリ内で曲を選ぶ」、または同ソースでメインのOpenを使う。Androidのファイル選択で音声文書を登録し、曲名・アーティストで検索する。選んだ曲から登録順に再生し、メイン画面の前・次・再生/一時停止・ATTが使える。追加は一度に100件、保存一覧は500件まで。登録した文書の読取許可だけを保持し、音声は複製しない。一覧から外しても元ファイルは削除しない。

ローカル再生は、ネットラジオと**同一のExoPlayer / AudioSink / PcmProcessor / DspKernel**を使う。FM/AMの音場係数や反射タップは変更していない。標準外部DSPは接続せず、二重処理を避ける。ファイル選択画面・検索・パネル開閉は再生を止めない。同じソースの再選択でも停止・キューの初期化をしない。MediaSessionServiceでバックグラウンド再生を継続する。

この機能は、端末の非保護音声ファイルに対するアプリ内プレーヤーである。Apple Music/Spotifyのサブスク曲、各公式アプリ内の保護されたオフライン保存曲を取り込めるという意味ではない。既存の両公式アプリ連携は継続しており、そちらの音場は依然としてAndroid標準の近似経路。

主な実装:

- `AudioLibrary.kt`: 選択文書の一覧・メタデータ・保存。音声ファイルを走査しない。
- `RadioEngine.kt`: 共通プレーヤー、ソース排他、再生キューと音声処理。
- `MainActivity.kt`: Androidの文書ピッカーと永続読取許可。
- `library_panel.dart`: 検索・一覧・選曲。検索で再生操作を送らない。

## 提供されたMusicKit SDKの確認

ユーザー提供: `C:/Users/34gtr/Downloads/AndroidMusicKitSDK1.1.2/Android-MusicKit-SDK-1.1.2`。AARを`vendor/android_setup/musickit`へ保管した。配布元はユーザーがApple DeveloperからダウンロードしたSDK。通常の3.2.0 APKへはまだ組み込んでいない。

- 認証: `musickitauth-release-1.1.2.aar`
- 再生: `mediaplayback-release-1.1.1.aar`
- `createLocalController(context, TokenProvider)`でアプリ内再生を作成できる。
- `prepare`、キュー編集、前後・一時停止、状態・曲情報、イベント通知の公開APIがある。
- 提供版の公開`MediaPlayerController`を`javap -public`で確認した範囲では、PCMコールバック、任意AudioSink、AudioProcessor挿入口はない。
- 再生用ネイティブライブラリはarm64-v8a/armeabi-v7a。x86_64版は含まれない。現在のAVDにはARM変換ブリッジがあるが、混在ABIのAPKでSDKが動く保証とは別であり、互換性検証が必要。

APIとアーカイブのハッシュは`reports/android/musickit_public_api.txt`、`musickit_sdk_audit.json`に保存した。ユーザー提供SDKの説明は実装資料として参照し、リポジトリ作業の指示とは扱っていない。

SDKを検証用ビルドへ組み込む際は、認証SDKの`SDKUriHandlerActivity`に`android:exported="true"`を補い、AppCompat・旧Media互換依存を明示する必要があった。`tools/verification/probe_musickit.ps1`でこの修正を一時ステージへ限定し、ビルド後に元へ戻す。

現在のAVDでは、x86_64/arm64混在APKのSDKネイティブ読込は`UnsatisfiedLinkError`。ARM64のみの検証APKでは、ARM変換ブリッジ経由で`libappleMusicSDK`のロードが成功した。これはライブラリ読込のみの検査で、購読認証・実曲再生・PCM取得の成功を示さない。結果は`musickit_runtime_probe.json`と`musickit_runtime_probe_arm64.json`。ARM変換の速度も未評価であり、通常版はx86_64エミュレーター向けを維持している。

## 次に必要なApple側の設定

SDKの入手、Developer Programの登録、MusicKit用のキー作成は別の手続き。

1. Apple DeveloperのCertificates, Identifiers & ProfilesでMedia IDを登録し、MusicKitを有効にする。
2. Media Services用のキーを作成し、そのMedia IDに関連付けて`.p8`を安全なローカル場所へ保存する。
3. Team ID、Key ID、`.p8`からES256署名のDeveloper Tokenを作成する。
4. アプリで本人の認証・許可を行い、Music User Tokenを取得する。
5. Apple Music APIでカタログ検索・ライブラリ・プレイリストを取得し、MusicKitの再生キューへ渡す。

秘密鍵・Apple IDのパスワードをソース、APK、チャット、ログに埋め込まない。署名処理はPCまたは管理するサーバー側で行い、アプリには期限付きDeveloper Tokenだけを渡す。SDKサンプルの固定トークン文字列をそのまま製品へコピーしない。

一次資料: [Media IDと秘密鍵](https://developer.apple.com/help/account/capabilities/create-a-media-identifier-and-private-key/)、[Developer Token](https://developer.apple.com/documentation/applemusicapi/generating-developer-tokens)、[MusicKit](https://developer.apple.com/musickit/)。

## 反射・エコーまで揃える候補の追加調査

MusicKit Nativeで曲が再生できるだけでは、同じ独自DSPが掛かったとは扱わない。SDK標準の出力を直接独自PCM処理へ渡せる根拠は今回の公開APIにはない。

追加候補は、MusicKit JSをアプリ内のWebViewで動かし、許可されるWeb Audio経路から共通DSPへ渡す方式。Cider 1の一次ソースには、`apple-music-player`のメディア要素へ`createMediaElementSource`を接続し、フィルターや畳み込みへ通す実装がある。したがって「Apple Musicのアプリ内再生に独自音声処理を接続する候補が全くない」とは結論しない。

ただしこれはデスクトップ側の既存実装であり、Android WebViewでのEME/CDM対応・実曲PCM取得・原音の二重再生防止・バックグラウンド動作・省電力制限は未検証。要素IDへの依存は公開MusicKit APIの安定性保証もない。まず本人のTokenと購読認証を使う検証版で、非保護の合成音と実曲を区別して確認する。保護解除、サービスの鍵抽出、他者のDeveloper Tokenの流用は行わない。

ユーザー指定資料: [MusicKit JS v3の開始ガイド](https://js-cdn.music.apple.com/musickit/v3/docs/index.html?path=/story/get-started--page)。追加一次資料: [Ciderの音声グラフ実装](https://github.com/ciderapp/Cider/blob/main/src/renderer/audio/audio.js)、[Web Audio仕様](https://www.w3.org/TR/webaudio-1.0/)。

Spotifyは別の連携実装が必要。Android App Remoteは公式アプリ側で再生し、Web Playback SDKはブラウザー内で再生するが、任意PCMの受け渡しAPIが保証されるわけではない。PCMを扱う商用機器向けeSDKも存在するが、通常のAndroidアプリ向けの公開SDKと同一視しない。非公式クライアントも調査対象にしたが、本人の認証・購読条件、実曲の取得可否、Androidでの互換性まで確認できたものはない。現時点で両サービスの完全共通DSP対応を完了扱いにはしない。

一次資料: [Spotify Android](https://developer.spotify.com/documentation/android)、[Web Playback SDK](https://developer.spotify.com/documentation/web-playback-sdk)、[商用機器向けMedia Delivery API](https://developer.spotify.com/documentation/commercial-hardware/implementation/guides/media-delivery)、[librespotの公開README](https://github.com/librespot-org/librespot)。

## 登録不要の公式アプリ・ライブラリ接続の試験

Android MediaBrowserから、インストール済みApple Musicの1サービス、Spotifyの2サービスへ、検証専用パッケージ`jp.cardsp.lab.app.fixture`で接続した。3件とも接続できず、曲一覧は取得できなかった。曲の再生、認証、ライブラリ本文の保存は行っていない。拒否の内部理由や他端末での挙動までは断定しない。

結果: `reports/android/music_browse_probe.json`。再現用コードは`tools/verification/android/MusicBrowseProbe.kt`。通常の自動テストに混ぜず、専用AVDで明示的にステージして実行する。

## 最新方針: 有料登録を保留し、音楽出力全体のDSPを検討

ユーザーから、登録費用のためMusicKit用設定は保留し、「アプリ起動後は端末から出る音全体へDSPを掛ける」方式の提案があった。Apple側で新しいキーの作成・支払・契約は行っていない。

この方式ではApple Music APIを使わず、曲選びは既存の公式アプリ、音場の設定はCAR DSP LABとするため、Apple Developerの有料登録は不要。ただし、アプリ内で両サービスの検索まで完結するUIとは異なる。

- 通常APKの標準エフェクトを常駐適用: 既存のOutputDspが近い構成。自動接続や常駐は改善可能だが、任意の反射タップ・エコーが使えるわけではなく、独自DSPとの完全一致は達成しない。FM/AMもこの標準処理へ落として合わせる変更は、現在の要求を満たさない。
- 再生音取得→独自DSP→再出力: 取得が許可される音声では候補。取得制限、原音消音、自己再取得、遅延があり、標準的なMediaProjectionやShizukuの導入だけで全音源への対応を保証できない。
- Root/専用OSのシステムDSP: 共通カーネルをAndroidの出力経路に登録する候補。FM/AMのアプリ内処理をバイパスし、全音楽を一度だけ同じ反射・エコーへ通す。ライブラリと`audio_effects.xml`等の登録、端末別の出力ルート対応が必要。Root実機のブートローダー解除は、データ消去等を伴うことがあり、別途具体的な手順・可否の確認が必要。
- PC等の共通処理器: 既存のエミュレーター音声転送や実機の適切な音声出力を入力にできる。スマホ単体の解決とは異なる。

厳密な要求を維持するなら、別のuserdebug系AVDでシステムDSPを試作・比較し、次に対象実機を絞る検証が候補。Pixel/Nothing/OPPOすべてで通常APKをインストールするだけの汎用方式としては、現時点で完全再現を確約できない。通話・アラーム・通知やオフロード出力まで無条件で加工できるとも扱わず、まず音楽再生経路を対象にする。今回システムの変更や実機Root化は実施していない。

一次資料: [Androidのデバイス音声エフェクト登録](https://source.android.com/docs/core/audio/audio-effects)、[再生音取得条件](https://developer.android.com/media/platform/av-capture)、[Shizukuの起動条件](https://shizuku.rikka.app/guide/setup/)。
