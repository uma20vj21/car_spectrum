# ネイティブラジオ（2026-10-14更新）

## 操作

通常通り `run_windows.vbs` で起動。SRCでFM / AMを選ぶと、その地域の実在局一覧を取得してライブ受信を開始する。ラジオ＋／−で選局と再生を行う。ラジオ選択中の停止ボタンは常に無効。受信を終えるときはSRCで音楽アプリへ切り替える。再接続ボタンは局一覧の取得失敗、または受信エラー時だけ有効。接続中・バッファ中・自動再試行中・正常受信中は無効。アンテナ受信選択時は停止・再接続とも無効。＋を1秒長押しすると局一覧を更新して次の局へ移る。

機器／設定 → ソースで地域とFMサービスを選択する。

- radiko: 回線で判定された無料聴取エリアの民放FM・NHK。AMもradiko。
- JCBA: 選んだ都道府県のコミュニティFM。日本国内から全国の対応局を選択できる。
- 追加した配信URL: 任意の既存 `backups/direct_fm_stations.json` を使用。サンプル局は除外し、通常の局取得には使わない。

地域選択は局一覧を切り替える。radikoのエリア判定は実際の回線に基づく。この版のネイティブ再生は無料ライブ用で、Premium会員ログインは実装していない。エリア外の場合はその旨を表示する。アンテナ受信は受信機未接続のため利用不可。

ラジオはiframe・WebView・ブラウザーを開かない。Apple Music等の公式画面と認証プロファイルは継続する。

## 原因と変更

直接再生の旧実装は、生成したデモ1局のJSONだけを読んでいた。HTMLのaudio要素には自動再生がなく、play()の失敗を握りつぶし、HLSにも対応していなかった。data URLのWebView読込みエラーも発生していた。

現在は通常の配信セッションをPythonで取得し、FFmpegで音声を復号、Windowsの既定出力へ共有モードで再生する。DSP・EQ・ATTは既存のWindows音声経路で適用される。受信・デコードは画面と別スレッドで行う。新しい選局は古い受信を取り消し、単一の再生ワーカーで出力の重複を防ぐ。接続中・バッファ中・再接続・再生・停止・エラーを区別し、デコードと出力の開始後にLIVE表示する。ネット切断時は最大2回再試行し、それでも失敗すると再生ボタンや選局で再試行できる。

FFmpegは `vendor/ffmpeg/bin/ffmpeg.exe`、PATH、既存のWinGet配置から検出。追加Python依存は `pyproject.toml` のwebsockets。放送音声はメモリーとパイプだけを通り、録音ファイルは生成しない。セッションのトークンや署名付きURLはログ・設定ファイルに保存しない。

旧direct設定が生成サンプルしか含まない場合は、起動時にradikoへ移行。ユーザーが登録した実際の配信URLは保持する。

## 調査根拠

- [Streamlinkのradiko実装](https://github.com/streamlink/streamlink/blob/master/src/streamlink/plugins/radiko.py): HTML5認証チャレンジとライブHLSエンドポイント。API仕様を参考に独立実装。
- [yt-dlpのradiko実装](https://github.com/yt-dlp/yt-dlp/blob/master/yt_dlp/extractor/radiko.py): auth2での実エリア判定、公開HTML5クライアント方式を照合。
- [JCBA公式プレーヤー](https://www.jcbasimul.com/player/player-ui.min.js): select_streamのstation/channel/quality/burst、WebSocket subprotocolと一時トークン送信、Ogg音声の受信方式を確認。配布コードを本体へコピーしない。
- [JCBA公式局一覧](https://www.jcbasimul.com/) / [FAQ](https://www.jcbasimul.com/faq): 都道府県別の対応局とサービス条件。
- [FFmpegプロトコル資料](https://ffmpeg.org/ffmpeg-protocols.html) / [websockets同期クライアント](https://websockets.readthedocs.io/en/stable/reference/sync/client.html): 通信タイムアウトとキャンセル。

この配信接続は公開プレーヤーの方式を利用した非公式クライアント実装であり、配信側の変更時には追従が必要。

日本語は16×16の角ドット、英数字は従来の5×7字体を維持。詳細は [日本語表示](RADIO_TEXT_20261013.md#漢字)。復元用は `backups/before_native_radio_20261013.zip`。検証結果は `reports/native_radio/RESULTS.md`。

## ラジオ専用ノイズの修正（2026-10-14）

「ラジオのみ、DSP OFFでもノイズ」という報告に対し、SoundCardのWindows再生処理にフレーム数の不整合を確認。1024フレームのPCMを書き込んだ後、Windowsから要求された1056フレームを再生済みとして渡す状況を再現した。末尾32フレームが未書込みとなり、古いデータ等が再生され得る。再現テストはモックで行い、この不正な音声はスピーカーに出していない。

ラジオの出力をsounddevice/PortAudioのWASAPI共有モードへ変更。Windowsが要求した全フレームを必ず初期化する。受信データは最大8秒のリングバッファに格納し、1.5秒分が溜まってから再生。ネット受信と出力コールバックのタイミングを分離した。欠落時は短いフェードで無音へ移行し、再バッファ後に復帰する。選局・停止はバッファを破棄し、前局の音が残らない。

出力先はWindowsの既定機器を追従。音量・DSP・EQ・ATTの既存経路を使用する。機器／設定の「音声診断を保存」に受信状態、バッファ残量、ネット音声不足回数（underruns）、Windows出力不足回数（device_underruns）を追加した。

基準音のデジタルループバックと実配信3局で確認済み。これは物理スピーカーを耳で評価した結果ではない。検証条件と数値は [検証結果](../reports/native_radio/RESULTS.md)。修正前バックアップは `backups/before_radio_noise_fix_20261014.zip`。

- [SoundCard資料](https://soundcard.readthedocs.io/en/latest/): Windows/WASAPIのバッファに関する制約。今回のフレーム不整合はインストール済みライブラリのソースと再現テストで確認。
- [sounddeviceのストリーム仕様](https://python-sounddevice.readthedocs.io/en/0.5.5/api/streams.html): コールバックによる全出力バッファの充填、可変フレーム数、共有出力の実装に使用。

## JCBAの局ごとの音量・音質差

FMやまととFMおだわらの高音質配信を同時接続して比較。アプリのDSP・音量処理前の音声をメモリー上で測定し、音声ファイルは保存しない。両局とも公式プレーヤーと同じ `quality=high` 指定で、Opus・48 kHz・2チャンネル、伝送量約65.5 kbps（コンテナー込み）だった。

別時刻の約40秒ずつ2回で、FMおだわらの積算ラウドネスはFMやまとより5.36 LU、4.25 LU小さかった。元の受信音声のレベル差は確認できる。番組・音楽・マイク等の内容が異なるため、局の恒常的な差や音質の優劣を断定する測定ではない。両局ともフルスケール超過サンプルは0。アプリで特定局だけを低ビットレートへ切り替える処理はない。

「小さい／こもる」の回答後に3回目を追加し、両局とも全パケットがフルバンドであることを確認。3区間目は音量差13.22 LU、FMおだわらの高域エネルギー比も低かった。アプリの受信経路に局別帯域制限はない。番組内容によって値が大きく変わるため、固定ゲインやEQ値を測定結果から決定することはできない。

測定ツール: `tools/verification/compare_jcba_audio.py`。結果: [比較レポート](../reports/native_radio/JCBA_COMPARISON_20261014.md)。配信側で失われた情報を、音量やEQの変更で復元することはできない。

## 全局の音量自動補正（2026-10-14追加）

radiko・JCBA・追加URLのラジオを共通の−18 LUFSを基準に自動調整する。BS.1770のK重み付けを使って約3秒の平均音量を追従し、左右共通のゲインで調整する。最初の約0.8秒で初期レベルを取得し、局切替時は前局の測定を引き継がない。

ノイズ・無音を増幅し続けないよう、−50 LUFS未満ではゲインの追従を停止。補正の上限は±24 dB。レベル上昇は毎秒3 dB、下降は毎秒12 dBまで滑らかに変える。4倍補間と5 msの先読みを使ったステレオ連動ピーク保護を加え、出力に約−1.4 dBの余裕を保つ。音量補正の処理は受信ワーカーで行い、Windows音声コールバックでは行わない。

測定はDSP・端末音量・ATTを通す前のPCMに対して行う。そのためATTで下げた音量を補正で戻すことはない。音量ボタンとEQ・SFCは従来の操作を継続する。

同じ瞬間の波形や実スピーカーの音圧dB SPLを完全一致させる機能ではなく、放送局間の平均的な聴感音量差を小さくする機能。急な番組の音量変化、無音、補正上限、ピーク保護時は共通目標からずれることがある。配信の高域・音質そのものは音量補正で復元しない。

設定の音声診断にtarget_lufs、input_lufs、normalization_gain_db、peak_reduction_dbを追加。FMやまと／FMおだわらの約40秒比較では、補正前8.01 LU差から補正後0.53 LU差へ改善した。詳しくは [音量・角度の検証結果](../reports/native_radio/LEVEL_ANGLE_20261014.md)。
