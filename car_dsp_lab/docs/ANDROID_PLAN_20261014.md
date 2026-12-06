# Android横画面対応とPC上の仮想環境

調査日: 2026-10-14。以下は環境構築前の調査記録。その後、SDK・AVD構築とユーザーによるSVM/WHPX設定を経て、確認APKの横画面・タップ操作まで完了した。現在の操作は [エミュレーター手順](development/ANDROID_EMULATOR.md)、本体移植は [次の開発手順](development/ANDROID_NEXT.md) を参照。

## 結論

Android版は実現可能。Flutterの表示・ドット描画・イルカ・スペアナのモードと状態モデルは多くを共用できる。一方、現在はWindows専用の音声処理・Python起動・メディア操作を使うため、画面の回転設定だけで同じ仕様のAPKにはならない。

推奨する構成は「Flutter画面＋Android用の再生サービス＋C/C++のDSP」。自アプリ内で受信するラジオと音声ファイルから移植し、Apple Musicの再生・認証・DSPの扱いを別途検証する。

## 現在のコードで必要な変更

| 対象 | 現状と必要な対応 |
| --- | --- |
| Androidプロジェクト | フロントエンドにandroid/がない。FlutterのAndroidホスト、Gradle、Manifest、Kotlin接続層、APK署名・パッケージ名を用意する。 |
| 横画面UI | 横向きの両方向を許可し、SafeArea、切欠き、ナビゲーション領域、画面復帰を扱う。現在のDeckPanelは倍率の下限1.0、PCのボタン寸法を前提にするため、844×390・740×360 dp等で操作領域と文字を再配置する。単純な全体縮小より、48 dp程度のタッチ領域を保つ設計が必要。 |
| バックエンド | LabControllerはWindowsのvenv/PythonをProcessで起動する。Android用のインターフェースを切り出し、MethodChannel/FFI経由でKotlin・C/C++の状態と音声処理に接続する。PC版の実装も残してプラットフォームごとに切り替える。 |
| ラジオ | JCBAのHTTPS認証・WebSocket・Ogg/Opus、radikoの実エリア認証・HLSを移植する。現在のWindows用ffmpeg.exe起動をAndroidの復号器へ置換。Media3＋必要なデータソース／PCM経路で、自アプリの音声に音量補正・DSP・EQを適用する。地域制約や配信側の変更対応も継続する。 |
| DSP・EQ・ATT | WASAPI・Equalizer APO・Windows DLLをAndroidでは使えない。native/live.cのFFT/FIR処理、dynamics.c/upward.h等の移植可能な処理をWindows依存部分から分離し、Android NDKでarm64-v8aとエミュレーター用x86_64をビルドする。SFC、位置、コンプレッション、9バンドEQ、ATT、今回のラウドネス補正をPCM経路へ移す。 |
| 音量と出力機器 | Windowsの既定出力と自動登録を、Androidの音声ルーティング・端末音量・有線/USB/Bluetooth切替へ置換。アプリ内ゲインと端末音量を分け、ATTは約−20 dBを維持する。 |
| スペアナ | Windowsの出力ループバックを廃止し、自アプリの再生PCMからFFT・表示値を生成する。表示側の2本ずつ同じ動きをする仕様は共用できる。 |
| 日本語・設定 | MS Gothic/MeiryoはWindows依存。再配布可能な16×16日本語フォントを選定してドット化し、英数字の5×7は共用する。設定とログはAndroidのアプリ専用領域へ保存する。 |
| 常時受信 | 画面OFF・バックグラウンドでも再生するMediaSessionService、通知、音声フォーカス、通話による中断、ヘッドホン切断、ネット切替・再接続を実装する。再生サービスとUIの寿命を分離する。 |

Media3にはPCMを処理する [AudioProcessor](https://developer.android.com/reference/androidx/media3/common/audio/AudioProcessor) があるため、自アプリで復号したラジオやファイルをDSPへ通す構成を取れる。[バックグラウンド再生](https://developer.android.com/media/media3/session/background-playback) はサービスとメディアセッションで扱う。

横向きはFlutterの [SystemChrome.setPreferredOrientations](https://api.flutter.dev/flutter/services/SystemChrome/setPreferredOrientations.html) を使う。Android 16以降を対象に、幅600 dp以上の大画面では向き固定に制約があるため、タブレット・折り畳みではレイアウト自体の柔軟性も必要。

## Apple Musicと他アプリの音声

現行MusicControllerはWindows専用WebViewとWindowsメディアセッションを使う。[MusicKit for Android](https://developer.apple.com/musickit/) には認証とアプリ内再生のSDKがあり、曲検索・ライブラリ・曲操作の移植を検討できる。開発者トークンとユーザーの認証・契約を扱い、秘密鍵は端末に埋め込まない。

ただし、MusicKitで再生できることと、再生PCMを任意のDSPへ渡せることは別の確認項目。SDK・端末の音声セッションに対して、現在と同じ独自FIR/SFCを適用できるかを先に小さな実機検証で確認する。ここは現段階で保証しない。

Windows版の「PCで鳴る他アプリの音も加工する」機能をそのまま再現するには制約がある。Androidの [AudioPlaybackCapture](https://developer.android.com/media/platform/av-capture) はAndroid 10以降、ユーザーの許可と再生元アプリのキャプチャ許可等が必要。すべての他アプリ・保護された音楽の音声を取得できる前提では設計できない。まずアプリ自身が再生する音を対象とする。

## このPCでのAndroid仮想環境

Android Studioの公式Android Emulator（AVD）で横向きスマホを動かして検証できる。PCは以下の構成を確認した。

| 項目 | 確認結果 |
| --- | --- |
| CPU | AMD Ryzen 7 5700X、仮想化拡張・SLAT対応 |
| メモリー | 約32 GB |
| GPU | NVIDIA GeForce RTX 5060 Ti |
| OS | Windows 11 Home |
| Cドライブ空き | 調査時約100 GB |
| Android Studio / SDK | インストール済み。SDK 36と37系、Emulator 37.1.11あり |
| 不足項目 | SDK cmdline-tools。Flutter doctorのSDKライセンス状態は確認不能 |
| 仮想化 | VirtualizationFirmwareEnabled=false、HypervisorPresent=false。emulator -accel-checkは利用可能なアクセラレーターなし（コード6） |
| AVD | 登録なし。system-imagesも未配置 |

CPU・RAM・GPU・容量は [Android Studioのシステム要件](https://developer.android.com/studio/install) を照合し、スマホ1台の通常の開発・検証用として適した構成と判断できる。ただし現在は仮想化の準備が終わっておらず、すぐに高速起動できる状態ではない。実測記録は reports/android/readiness_20261014.json、Flutter doctorは logs/android_readiness_20261014.log。

準備する順序:

1. BIOS/UEFIでAMDのSVM（仮想化）を有効にする。ここは再起動してユーザー自身で操作する必要がある。
2. Windowsの「Windows Hypervisor Platform」を有効にし、必要に応じて再起動する。GoogleはWindows上でWHPXを推奨している。[公式の仮想化設定](https://developer.android.com/studio/run/emulator-acceleration)。
3. Android StudioのSDK ManagerでCommand-line ToolsとAPI 36等のGoogle Play x86_64 System Imageを追加し、SDKライセンス状態を確認する。
4. Device ManagerでPixel相当のスマホAVDを作成する。まず1台・メモリー約4 GBで開始し、画面回転で横向きにする。Androidホスト実装後にAPKをビルド・インストールする。
5. emulator -accel-check、flutter doctor -v、flutter devicesで動作環境を確認してから、flutter run -d <端末ID>で実行する。

旧AEHDドライバーは公式資料上2026-12-31にサポート終了予定のため、新規準備はWHPXを優先する。Windows Homeであることだけを理由に、Windows ProやフルHyper-Vへの変更は前提にしない。

## 検証範囲と進め方

AVDではUI、横画面・回転、局一覧、選局、ネットエラー、PCMのDSP処理、設定保存、画面OFF時の再生を確認する。最初にラジオを動かすAndroid版を作り、Windows版と同じ基準音・出力LUFS・周波数特性でDSPを照合し、その後MusicKitを足す順序が現実的。

最終的な音の遅延、Bluetooth/USB、有線イヤホン、バッテリー、通話中断、Apple Musicの認証・保護音声は実機でも確認する。エミュレーターだけでは端末固有の音声経路や実スピーカーの性能まで判定できない。
