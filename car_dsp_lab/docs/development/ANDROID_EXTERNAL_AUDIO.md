# Android外部DSP・スペアナ・ホーム起動

更新: 2026-10-18 / 3.1.2+5。

## 使い方

1. Apple Music / Spotifyの公式アプリで再生し、CAR DSP LABに戻る。
2. 機器/設定 → ソース →「曲情報・DSP・スペアナの連携設定」を開く。
3. 通知へのアクセスをユーザー自身で許可する。曲情報・操作と再生状態の取得に使い、通知本文は保存しない。
4. 「外部DSP（端末出力全体・互換方式）」をON。接続成功後はメインのDSP・EQ・ATTとDSP設定のCOMP等を操作できる。DSPの長押しOFFは維持する。
5. 「外部音声のスペアナ」をONにし、Androidの録音権限を手動で許可する。OSではマイク権限と表示されるが、マイクは使わず端末再生音の低解像度FFTだけを取得する。音声保存・再生し直しは行わない。

全体DSPと外部スペアナの既定値はOFF。無効にしたときは効果・解析を解放する。接続できない端末には非対応を表示する。

## 音声処理の範囲

外部DSPはAndroid標準エンジンの近似で、ラジオ用の独自PCMカーネルとは異なる。音場ごとの残響時間・高域減衰・反射・拡散・SFC強度をEnvironmentalReverbへ写像する。9帯域EQ、COMP、左右連動リミッター、ATTはDynamicsProcessingを使う。Room・DBB・仮想ポジションも近似で、独自エコーのタップ配列や実機の4スピーカー配線を再現するものではない。

2026-10-18の追加調査で、AVDのNXP/LVM挿入型残響は初期反射レベル・初期反射遅延・後期残響遅延の指定を受理しても反映しないことを確認した。現在の拡散・密度も全10音場で同値。上記は設定の写像を説明するもので、全項目が聴感上有効という意味ではない。外部EQもFM/AMのピーキングフィルター合成応答と異なる。改善用の63区間EQは検証用の試作段階で、本体には未適用。詳細・測定結果は`reports/android/SOURCE_EFFECTS_20261018.md`にまとめた。

Low/Mid/Highの係数は0.45/0.70/1.0。参照実装NXP/LVMのlate level内部補正を考慮し、公開範囲の+20 dBを基準に強度を写像する。これにより設定が有効でも残響が極端に小さくなる状態を改善した。残響の後段にはリミッターを有効にする。端末実装が設定を拒否した場合は効果を解放する。

全体DSPは選択した公式アプリのMediaSessionが再生中で、通知アクセスがある間だけ接続する。ただし作用先は出力ミックス全体なので、同時に鳴る別アプリの音にも影響する。3.1.1のBEEPもONなら接続中に再生する。対応する低遅延経路では分離し、通常経路では音場の効果が加わる。個別の外部EQとは同時接続しない。

公式アプリがバックグラウンド再生を所有し、メディアセッション通知に応じて効果を更新する。画面を閉じても停止要求を送らない。実機のプロセス停止・省電力、Bluetooth/USB、ハードウェアオフロードでは動作が異なる場合がある。

## 公開APIと状態の判定

- JavaのEnvironmentalReverb(0, 0)は補助型を選ぶため、挿入用の全体DSPには使わない。
- AudioEffect.queryEffectsで挿入型の実装UUIDを取得し、公開NDKのOpenSL ES AndroidEffectインターフェースでOutputMixに接続する。非公開Java APIやRootは使わない。
- 全体挿入とOpenSL ESはAndroidでは非推奨。Android 9以降の互換経路として扱い、制御権・有効状態・パラメーター設定成功を確認する。全端末への動作保証はしない。
- 全体DSPに接続できない場合には、公式アプリが音声セッションを通知する端末向けの個別外部EQを利用できる。
- 同じプリセット名でも独自DSPと音響特性が同じだとは表示しない。

## 外部スペアナ

Visualizer(0)の符号付き8bit FFTを9帯域に集計し、各周波数の2本へ同一値を送る。表示中だけ20Hz以下で取得し、バックグラウンド・OFF・権限拒否時は解放する。無音や取得できない音声はゼロとなり、擬似的な動きは作らない。

AOSPのVisualizerはINSERT_FIRSTなので、出力スペアナが全体DSPの前を観測する場合がある。この配置のFFTだけで全体残響の強さを評価しない。テストでは所有AudioTrackのセッションに残響を置き、ミックス側で実際の残響を確認する。全体経路は別に接続・有効状態・AudioFlingerの配置を確認する。DRM音声を復号・保存・再配信する機能はない。

## 操作音 / BEEP（3.1.1）

機器/設定を開いた直後、タブの上にON/OFFと「試聴」を表示する。ON/OFFは既存のkey_soundsに保存し、アプリ更新や再起動で引き継ぐ。OFFではバックエンドも発音を抑止し、試聴は無効。長押し操作は開始時の1回だけ鳴らす。

3.1.2ではON時のみ、音量「小・中・大」と試聴を折りたたみ欄に表示する。音量はkey_sound_levelにLow/Mid/Highとして保存。中は従来と同じ、小は−6 dB、大は＋6 dB。選択変更後に新しい音量で確認音を鳴らす。OFF時は設定欄を閉じ、選んだ音量は保持する。音量を変えても音楽のDSP接続や音量は変えない。

時計表示は端末のタイムゾーンに依存せずJST（UTC+9）のMM/dd HH:mmで表示する。

Windows版button_sound.pyと同じ2kHz・60ms・4msの立上り/立下り・ピーク約0.063の自作音を、独立したAudioTrackで再生する。音楽への停止・一時停止・音声フォーカス要求やDSPの一時解除は行わない。端末の操作音系音量・消音設定に従う。

出力の標本化周波数に合わせてLOW_LATENCYを要求し、取得された実モードを毎回確認する。AOSPではソフトウェアの出力ミックス効果は通常トラックだけへ適用されるため、FASTトラックの操作音を分離できる。実LOW_LATENCYが使えない場合もONなら通常経路で鳴らす。この場合、外部DSPのSFC/EQ/COMP/ATT等は操作音にも作用し、設定画面に説明を表示する。操作音のために音楽のDSPを中断・解除することはない。非表示時はトラックを解放する。

端末の実装・出力経路に依存するため、実スマホのBluetooth/USBは別途確認する。仕組みの根拠は[AudioTrackの低遅延モード](https://developer.android.com/reference/android/media/AudioTrack#PERFORMANCE_MODE_LOW_LATENCY)と[AOSP AudioFlingerの効果互換判定](https://android.googlesource.com/platform/frameworks/av/+/refs/heads/main/services/audioflinger/Threads.cpp)。

## ホームアイコン

機器/設定 → 機器/診断 →「ホームにアイコンを追加」でAndroidの追加確認を開く。API26以上の対応ランチャーではピン留め状態を確認し、重複要求を防ぐ。非対応ならアプリ一覧のCAR DSP LABを長押しして配置する。アイコンはスペアナを模した専用品。

ホームへの配置は起動口を保持するもので、常時稼働サービスを追加するものではない。再起動後もホームからアプリを開ける。

## 実装と検証

MVCのモデルはLabState、音声処理はOutputDsp/NativeReverb、解析はExternalSpectrum/FftBands、起動口はHomeShortcut、Flutter画面はNativeMusicPanel等に分離する。

実行テストは別package jp.cardsp.lab.app.fixtureを使い、本体アプリの設定・通知許可を初期化しない。録音権限の自動付与はテスト所有packageの合成音に限定する。本体はユーザーの許可が必要。他の音楽が再生中なら合成音の全体出力テストはスキップする。

一次資料: [AudioEffect](https://developer.android.com/reference/android/media/audiofx/AudioEffect)、[Visualizer](https://developer.android.com/reference/android/media/audiofx/Visualizer)、[EnvironmentalReverb](https://developer.android.com/reference/android/media/audiofx/EnvironmentalReverb)、[OpenSL ES Android拡張](https://developer.android.com/ndk/guides/audio/opensl/android-extensions)、[ホームショートカット](https://developer.android.com/develop/ui/views/launch/shortcuts/creating-shortcuts)。
