# FM/AMと外部音楽のDSPを共通化する実現案

調査: 2026-10-18。要求は「FM/AMの現在の反射・エコーを残し、外部ソースにも同じ効果を適用する」。Android標準残響へFM/AMを合わせて効果を減らす案は、この要求を満たさない。

2026-10-26追記: システム共通カーネルと専用userdebug AVDを実装した。適用範囲・休止条件・起動/復元は [共通DSP](ANDROID_SYSTEM_DSP.md)、OS対応は [Android 13〜17](ANDROID_COMPATIBILITY.md) を参照。全機種・全経路の共通化完了を意味しない。

追記: 3.2.0で非保護ファイルのアプリ内共通DSP再生を実装した。ユーザー提供MusicKit SDK 1.1.2の公開API確認と、MusicKit JS + Web Audioの追加候補は[アプリ内再生とMusicKit連携](ANDROID_IN_APP_AUDIO.md)を参照。サブスク両サービスの完全共通化は未達成。

## 結論

同一の独自PCMカーネルを両方に使う必要がある。前回の調査は、現在の標準エフェクト経路に限った制約だった。追加調査では、再生音を取得して独自DSPへ通す既存実装も確認できた。ただし取得可否は公式プレイヤー・端末・OSに依存する。

| 方法 | 反射・エコーを共通化 | Apple Music / Spotify公式版 | スマホ単体 | 主な条件 |
|---|---|---|---|---|
| 再生音取得→独自DSP→再出力 | 取得できる音声なら可能 | Apple Musicの動作報告あり。Spotify公式版は取得制限が課題 | 可能な構成あり | MediaProjection、原音の消音、音声セッション特定、遅延対策 |
| ADB経由でPCの共通DSPへ転送 | 可能な構成 | 通常のアプリ取得より対象が広い出力転送。ただし実際のサービス音声は要検証 | PCが必要 | Android 11以降、USBデバッグ等、原音の二重再生を避ける構成 |
| Root / カスタムOSのシステム音声エフェクト | 共通カーネルの挿入により可能 | 取得・再出力方式を使わず、音声出力の途中に挿入 | 可能 | 端末ごとのシステム実装、ルート権限、出力経路対応 |
| 外部のPC・専用DSP機器へ全音声を出す | 共通処理器で可能 | 通常再生の音声出力を入力にする | 外部機器が必要 | Bluetooth受信・適切なUSBオーディオ機器・アナログ入出力等 |
| 全音源をアプリ内再生へ統一 | PCMを所有できる音源なら可能 | 公式SDKへの切り替えだけで任意PCMが得られるとは確認できない | 可能 | ラジオ・ローカル音源向き。サブスク全体への解決策にはならない |

「可能」は実装方式として成立するという意味で、現在のCAR DSP LABに実装・実機検証済みという意味ではない。音源自体の音量・マスタリング・圧縮品質まで同一になることを指さない。

## 1. 再生音取得によるスマホ単体方式

構成:

```text
FM/AMのデコードPCM ─────────────────┐
                                    ├→ 同一DspKernel → AudioTrack
外部プレイヤー → 再生音取得PCM ──────┘
                    └→ 元の出力を対象セッションだけ消音
```

RootlessJamesDSPはこの方式の実装例で、独自DSPと畳み込みを使用している。READMEではApple Musicが動作確認リストにあり、Spotify公式版は取得制限の対象に挙がっている。原音の消音には、対象セッションへDynamicsProcessingを挿入する実装がある。したがって「非Rootでは独自DSPが一切不可能」という結論にはならない。

CAR DSP LABへ適用する場合は、JamesDSPの残響を流用するのではなく、現在の`DspKernel`をそのまま使う。MediaProjectionのユーザー許可、対象音源の取得可否、元の音が本当に消せるか、セッション切り替え、アプリ自身の音声を再取得しないことを、まず独立した検証版で確認する。セッション特定用のDUMP権限や非公開APIに頼る実装例もあるため、通常の公開APIだけのアプリとして全端末で成立するとは保証できない。

Spotify等のアプリ改変を前提にした派生方式も公開されているが、公式版をそのまま使う条件とは分ける。アプリ更新・署名・取得制限・DRMの違いがあり、汎用の解決策としては未確定。今回、公式アプリの改変や制限解除は行っていない。

一次資料:

- [RootlessJamesDSP・対応アプリと制限](https://github.com/timschneeb/RootlessJamesDSP)
- [原音の消音処理](https://github.com/timschneeb/RootlessJamesDSP/blob/master/app/src/main/java/me/timschneeberger/rootlessjamesdsp/utils/MutedAudioEffectFactory.kt)
- [Androidの再生音取得条件](https://developer.android.com/media/platform/av-capture)

## 2. ADBによるPCへのデジタル転送

scrcpyの音声転送は、通常のMediaProjectionによる`playback`取得とは別に、出力全体の`output`転送を持つ。後者はREMOTE_SUBMIXを利用し、端末自身の再生を止めてPCへ送る。Rootは不要だが、USBデバッグ等によるADB接続が必要。FLACやraw PCMによる転送を選べる。

これを音声専用で使えば、画面ミラーリングによる追加負荷を避け、PC上の共通DSPへ音声を渡せる。通常のUSB充電/MTP接続が、そのままUSBスピーカーになるという意味ではない。

完全共通化には、PC側にも現在のAndroid `DspKernel`と同一の処理器を用意し、FM/AM・外部音声をどちらもそこへ送る。既存Windows版のFIR処理とAndroidのストリーミング処理は実装が異なるため、現行Windows版を起動するだけで完全一致するとは扱わない。

これはエミュレーターの音声出力を別経路へ逃がす試験にも使えるが、エミュレーター内の全体DSP・スペアナがREMOTE_SUBMIX経路でも作用するか、別途確認が必要。

一次資料: [scrcpy公式音声仕様](https://github.com/Genymobile/scrcpy/blob/master/doc/audio.md)、[転送プロトコル](https://github.com/Genymobile/scrcpy/blob/master/doc/develop.md)。

## 3. システムへ独自DSPを挿入

`DspKernel`をC/C++の共通処理器にし、Androidの音声エフェクトライブラリとして登録する。FM/AMのアプリ内DSPを二重に掛けず、外部音楽を含む各音声出力に同じ処理器を通す。反射タップ・反復エコー・9個のピーキングEQ・COMP・正規化・ATTまで共通にできる構成。

一般アプリがAPKをインストールするだけで、任意のシステムエフェクトライブラリを登録することはできない。Rootや専用OS、メーカー協力が必要。Android 14以降のAIDL Effects HAL、従来HAL、ライブラリの配置・登録・SELinux、Bluetooth/USB/オフロード等の経路対応が端末ごとに異なる。

まず既存のGoogle Play用AVDを変更せず、別のuserdebug系AVDで合成音を使って挿入とカーネル一致を検証する方針が現実的。現在のAVDは`user`ビルド・`ro.debuggable=0`であり、そのままRoot利用できる開発用OSではない。userdebug環境でのApple Music等の実再生・認証対応は別項目として確認する。

Pixel / Nothing / OPPOすべてに同じ手順で導入できるとは限らない。実機のブートローダー解除・OS変更は今回の調査では実施していない。

一次資料: [システム音声エフェクトの登録要件](https://source.android.com/docs/core/audio/audio-effects)、[AIDL Audio HAL](https://source.android.com/docs/core/audio/aidl-implement)、[user / userdebugの違い](https://source.android.com/docs/setup/create/new-device)。

## 4. 外部の共通処理器

スマホの全音声をPC等へ渡し、共通のDSP処理後にスピーカーへ出す。スマホ側の独自DSPを二重に掛けない。この構成ならAndroidの標準残響の制限に依存しない。

WindowsにはBluetooth音声を受信するAudioPlaybackConnection APIがある。対応するPCのBluetooth機能・接続が必要。Bluetoothでは伝送コーデックの影響が残るため、非圧縮PCMとのビット単位の一致は保証しない。USBで扱うなら、音声受信機能を持つ適切な機器やブリッジが必要。一般的な市販DSPのプリセットが、このアプリの反射・エコーと同じになるわけでもない。

一次資料: [WindowsでBluetooth音声を受信](https://learn.microsoft.com/en-us/windows/apps/develop/media-playback/enable-remote-audio-playback)。

## 5. 公式SDK・その他の案の評価

Spotify Android SDKは公式プレイヤーの再生操作が中心。旧モバイルストリーミングSDKは終了している。Apple Musicの公開MusicKit AndroidプレイヤーAPIでも、任意PCMコールバックは今回の調査で確認できなかった。SDK導入だけで両サービスを同じ独自DSPへ通せる、とは提案しない。

Android標準の複数エフェクトを組み合わせる案は、外部音場を改善する余地はあるが、無視される初期反射・任意のエコー時刻を完全に置き換える根拠にならない。今回の厳密な要求に対する本命にはしない。

一次資料: [Spotify Android SDK](https://developer.spotify.com/documentation/android)、[旧SDK終了](https://developer.spotify.com/blog/2022-07-15-mobile-streaming-sdks-update)、[MusicKit AndroidプレイヤーAPI](https://developer.apple.com/musickit/android/com/apple/android/music/playback/controller/MediaPlayerController.html)。

## 推奨する検証順と合格条件

スマホ単体を優先するなら、最初に再生音取得方式でApple Musicの取得・原音消音を検証する。Spotify公式版まで含めた汎用性は、それだけでは達成した扱いにしない。両サービスを同じ独自DSPへ確実に通す方向は、PC等の共通処理器、またはシステムへの独自DSP挿入を検証対象にする。

共通処理の確認では、両経路を同じ標本化周波数・同じ設定に揃え、同一PCMを投入する。全音場・Low/Mid/Highで反射時刻、左右配置、反復エコー周期、減衰、原音/効果音比、EQ応答、COMP・リミッターを比較する。入力の取得失敗・原音の二重再生・DSP二重適用・音声ループは不合格。単にプリセット名が揃うだけでは合格にしない。
