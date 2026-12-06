# プログラム仕様書

版: 2026-10-14。実装を正とし、主要責務・データ経路・保守先を示す。

## 起動とMVC

```text
Myproj/run_windows.vbs
 → car_dsp_lab/run_windows.vbs
 → scripts/windows/start_app.ps1
 → bin/windows/car_dsp_lab.exe（Flutter）
 → .venv/Scripts/python.exe -m car_dsp_lab --backend
```

CAR_DSP_ROOTは本体の絶対パス。Python依存はpyproject.toml、Flutter依存はUIのpubspec.yamlに定義する。

| 領域 | 責務 |
| --- | --- |
| src/car_dsp_lab/models | DSP・EQ・表示・出力・保存設定、検証 |
| controllers | UI要求、設定反映、ラジオ、再生、非同期イベント |
| audio | 音声入出力、復号、バッファ、音量補正 |
| processing | EQ・FIR生成、残響、定位、スペアナ、ネイティブ接続 |
| windows | 既定出力、COM、APO登録、接続監視、メディア・音量 |
| views/spectrum | Flutter UI。lib内もmodels/controllers/screens/widgets/paintersで分離 |
| common | パス、原子的保存、プロセス、ログ |
| resources | 現行DSP DLL |
| legacy | 旧方式の保守・比較。通常画面では使用しない |
| native | live.c、dynamics.c、upward.h、media.cpp、volume.h |

画面部品へ音声処理を直接書かない。状態・操作・画面・音声処理を役割ごとに分離する。

## 通信

標準入出力のUTF-8 JSON Lines。要求はid/method/params、返答は同じidとresultまたはerror、stateを持つ。readyでcatalog/stateを通知し、state/spectrumイベントを継続送信する。

主な操作: settings、display、user_settings、dsp_cycle、dsp_off、eq_cycle、spectrum_cycle、media、source、radio_play、diagnostics。型・範囲を検証し、設定変更はまとめて反映する。closeまたはパイプ切断でワーカー・音声資源を終了する。

## 音声経路

PC音声: Windows既定出力 → Equalizer APO/VST → ネイティブFIR・COMP・ピーク保護 → 同じ出力機器。

FIR生成・読込は音声コールバックと分離する。ネイティブ処理はFFT履歴を保ち、約120 msで旧・新フィルターをクロスフェードする。DSP OFFでもEQを維持する。

現行DLL: car_dsp_live_v260.dll、car_dsp_dynamics_v260.dll。音声サービス用配置はProgramData/CAR DSP LAB/live_v260。FIRを原子的に更新し、不完全なスナップショットは適用しない。BEEPはDSP/EQ/COMPの後段で生成・加算する。

ラジオ:

```text
局一覧・配信セッション取得
 → radiko HLS / JCBA WebSocket・Ogg
 → FFmpegで48 kHz・2ch float32 PCMへ復号
 → RadioLeveler（音量補正・ピーク保護）
 → RadioBuffer
 → sounddevice/PortAudioのWASAPI共有出力
 → WindowsのDSP/EQ/ATT経路
```

受信・復号・補正はワーカーで行う。出力コールバックは要求された全フレームを初期化する。最大8秒のリングバッファ、約1.5秒の初期バッファ。欠落時はフェード・再バッファへ移り、選局で前局のデータを破棄する。世代番号で旧選局の結果を除外する。

配信音声・認証トークンはメモリーとパイプで扱い、放送音声は保存しない。再試行は有限回とし、その後エラー・再接続操作へ移る。

## 処理値と状態

| 処理 | 現行値 |
| --- | --- |
| SFC | 直接音を維持。Low/Mid/Highの効果音倍率1.0/2.5/4.0 |
| DBB | 共通係数0.20。低域範囲の目安70/140/280 Hz |
| ポジション | 左右席0.65 ms、Front 0.2 ms、Rear 0.8 ms。Roomで倍率変更 |
| COMP | −18 dBFS以下の静かな音に最大3/6/9 dB補助。左右連動・無音抑制 |
| RadioLeveler | K重み付け、約3秒測定、−18 LUFS目標。−50 LUFS未満で追従停止 |
| 補正ゲイン | ±24 dB、上昇3 dB/s・下降12 dB/s |
| ラジオピーク保護 | 4倍補間、5 ms先読み、左右連動 |
| ATT | 約−20 dB。ラジオ音量測定より後段 |

音場・定位・COMP係数は独自設計であり、実機の非公開係数ではない。

保存先: backupsは設定・EQ・認証・復元、logsは実行出力、reportsは診断・測定・UI画像。vendorには外部ソフトとビルド中間物を置く。旧EQ・旧サンプルFM設定はロード時に移行する。

## 編集先

| 変更 | 主な場所 |
| --- | --- |
| 配置・見た目 | views/spectrum/lib/widgets、screens、painters |
| 操作・設定 | Flutter controllersとPython controllers/backend.py、lab_controller.py |
| EQ曲線 | models/equalizer.py |
| 音場・定位 | models/sound_presets.py、processing/effect_impulse.py、positioning.py |
| ラジオ・補正 | controllers/radio_controller.py、audio/radio_*.py |
| Windows挿入 | windows/playback_session.py、processing/live_filters.py、native/live.c |
| Android確認 | tools/android_probe、scripts/android |
| Android本体 | views/spectrum/android、controllers/android_backend.dart |

AndroidではPythonプロセスを起動せず、MethodChannel/EventChannelでネイティブのモデル・Media3・PCM処理と通信する。LabStateは設定、RadioEngine/RadioResolver/RadioServiceは制御と受信、PcmProcessor/DspKernel/LoudnessMeterは音声処理。UIと操作コントローラーはWindowsと共用する。詳細・未移植部分は[Android本体手順](../development/ANDROID_APP.md)。

AndroidのMusicRemoteは通知アクセス許可に基づき選択したApple Music/SpotifyのMediaSessionだけを観測・操作する。MusicListenerは通知本文を保存しない。公式アプリが音声を所有し、画面破棄では一時停止しない。ExternalEqは許可・選択・セッション通知の条件がそろった非ゼロの音声セッションにだけOSのEQを接続する。外部アプリ音声は独自PCM処理を通らない。user_settingsのmusic_follow/external_eqは既定OFF。詳細は[音楽アプリ連携](../development/ANDROID_MUSIC.md)。

3.1.0ではOutputDsp/NativeReverbが公開NDKのOutputMix挿入型残響とSDK DynamicsProcessingを管理する。ExternalSpectrum/FftBandsがVisualizerの実FFTを9帯域・18本へ変換し、画面非表示時に解放する。HomeShortcutは永続する起動ショートカットを管理する。external_dsp/external_spectrumは既定OFFで、全体DSPと個別EQは排他的。CMakeのABIをFlutterの対象ABIと一致させ、ブリッジだけの不完全な32bitパッケージを作らない。実行テストは別packageのfixtureに分離する。詳細は[外部音声の処理](../development/ANDROID_EXTERNAL_AUDIO.md)。

3.1.1の操作音はKeyToneがWindowsと同じ基準波形を生成し、KeySoundが独立したAudioTrackで再生する。音声フォーカス要求や音楽プレーヤー操作を行わず、DSPも解除しない。LOW_LATENCY非対応の出力では通常経路で鳴らし、効果が加わる状態を返す。key_sound命令は保存やDSP再設定をせず短絡処理する。画面非表示・操作音OFFでトラックを解放する。設定UIはKeySoundControlsへ分離し、既存のkey_soundsを引き継ぐ。

検証は[テスト手順](../development/TESTING.md)、ビルドは[Windows手順](../development/WINDOWS.md)、Android移植は[次の開発手順](../development/ANDROID_NEXT.md)を参照。


## Androidシステム共通カーネル（3.3.1）

DspParametersがアプリとOS処理器の設定を統一する。dsp_core.hppが従来Kotlinカーネルと同じ反射・エコー・EQ・COMP等を実装する。system_effect.cppは従来Effects HALのAELI、NativeSystemDspは公開OpenSL ESによる制御、SystemDspServiceが背景接続を維持する。SystemDspはOS処理器のCLOCK_BOOTTIME時刻で実処理を確認し、DspRouteは共通方式要求中の互換音場への自動移行を防止する。PcmProcessorは共通方式中にPCMをそのまま渡し、Media3のEMPTY_BUFFERを処理しない。AIDL専用HALへのアダプターは未実装。詳細は[共通DSP](../development/ANDROID_SYSTEM_DSP.md)。
