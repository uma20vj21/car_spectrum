# DPX-9000MJ 試作画面

更新日: 2026-11-06

提供された[試作仕様書](../specifications/DPX-9000MJ_Pygame_prototype_spec_v1.md)に基づき、既存Windowsアプリから開くPygame画面を追加した。ユーザーが選択した組み込み方は「既存アプリから開くDPX-9000MJ試作画面として追加」。参考フォルダーには複数機種の素材があるが、今回の対象はDPX-9000MJの `reference_9000_01` 一つ。

11月4日の追加依頼により、背景と描画の基準をチャットに添付された正面の表示部写真へ変更した。本書の現在値はこの追加依頼を反映したもの。元のv1仕様書は初版の資料として保持している。

動画25秒／26秒の太さを基準に赤枠を構成する。11月5日には、撮影のにじみを直接トレースしたため生じた歪みを除き、直線と左右対称の4片に修正した。Windows内部音声への追従も追加した。[現在の比較と検証結果](../../reports/reference_9000/live_revision/RESULTS.md)を参照。

上部キャラクターも[画面設計書](../specifications/DPX9000_CHARACTER_DESIGN.md)に沿ってPygameで描画する。4姿勢の歩行と左移動、月・星・ピラミッドの変化、固定した地平線を実装した。[形状比較・実音声・負荷の検証結果](../../reports/reference_9000/character_build/RESULTS.md)を参照。

## 開き方

1. 通常どおり `run_windows.vbs` を起動する。
2. **機器／設定 → スペアナ／表示 → 試作画面**で **DPX-9000MJ** を選び、**試作画面を開く**。
3. PC音声モードで開く。Windowsの既定出力で音楽を再生すると、バーと赤枠が反応する。画面下で試験音・WAVへも切り替えられる。

同じ本体からの重複起動を抑止する。本体終了時はパイプ切断を受け、試作側も通常の終了処理を通る。試作だけを閉じて再度開くこともできる。

| 操作 | 動作 |
| --- | --- |
| `P` / PC音声 | Windowsの既定出力で再生中の音を表示。起動時のモード |
| `0` | 無音。バーは減衰して0段になる |
| `1` / `2` / `3` | 100 Hz / 1 kHz / 8 kHzの正弦波を再生 |
| WAV選択 | ファイルを検証して1回再生 |
| `W` | 選択済みWAVを先頭から再生。未指定なら画面に案内 |
| `R` | 中央ROI・格子・バー描画域、上部の格子・基準点を重ね表示 |
| `Space` | 中央・上部の表示を一時停止／再開。音声再生は進む。上部は止めた時点から再開 |
| `[` / `]` | 同期補正を10 msずつ調整。正の値で解析を遅らせる |
| `Esc` / ウィンドウの閉じる | フェード停止して終了 |

WAVは **48 kHz・16 bit PCM・モノラルまたはステレオ**。ファイル内容から検証し、不足・破損・非対応形式は理由を表示する。試験用WAVは `reports/reference_9000/motion_revision/test_1khz.wav`。生成した1.5秒の1 kHz信号。

PC音声モードは既存のWASAPI出力監視を使う。48 kHz・ステレオで連続したPCMをメモリー内へ取り込み、同じPCMから白バーと赤枠を解析する。録音ファイルを作らず、取り込んだ音を再出力しない。Windowsの既定出力変更を追従し、切断時は履歴を消して再接続する。取り込みが250ms以上止まった場合も、古いバーを固定せず減衰する。表示遅延は0〜5000ms、履歴は上限付き。表示停止中も取得は継続する。

YouTubeなど通常の共有モード再生が対象。アプリごとの出力先が既定と異なる場合、その機器の音は対象外。Apple Musicを含め、保護された音声や排他再生などWindowsがループバックへ渡さない音は取得できない場合がある。今回の実機検証は既定機器での生成音と指定動画の音声再生で行った。Apple Musicの実曲は今回未検証。

試験音とWAVは従来どおりPygame mixerから再生し、元PCMを解析する。DSP/EQは既存本体側で利用する。この試作画面のPC音声監視にはAPO設定の変更を必要としない。

## 素材・設定

- 実行素材: `src/car_dsp_lab/assets/dpx9000/display_photo.png`
- 設定: `src/car_dsp_lab/assets/dpx9000/reference_9000_01.json`
- 提供元: 2026-11-04のユーザー添付1枚目（`codex-clipboard-10b78cb1-07e2-4177-a59d-c75310c81ff6.png`）
- PNG: 1774×887、SHA-256 `88196dd4d48148eaac3b27397e15f8881184911a61889204545fa73d3e75ab0d`

添付写真の原本を同梱し、ハッシュと寸法を起動時に検証する。初版の `clip1.png` は過去の検証資料として保持する。比較用の高画質化画像はreports側に保存し、アプリの背景には使用しない。比較動画・TSはアプリ実行には不要。

中央ROI `[342,215,1132,559]` 内に、Pygameで消灯ドット、斜めの切れ目を持つ4片の赤枠、白／水色のバーを再描画する。写真の元の白バーは除去する。動画の赤枠を64×32格子へ登録し、25秒を太い端点、26秒を細い端点とした。`assets/dpx9000/frame_motion.json` の寸法を補間し、全9段階で直線部分・左右対称・斜めの切れ目を保つ。発光のにじみや白バーの遮蔽を不規則な形として採用しない。下端の固定ドットと周波数目盛りは写真を保持する。

白バーは60 Hz〜16 kHzの**11帯域、横4ドット幅、バー間は消灯1列**。11月6日の追加訂正に基づき、16本から11本へ変更した。64列の中央に表示幅54列分（4列×11本＋間隔10列）を配置し、左右端は各5列を空ける。バーの開始列は5・10・15・…・55。左右端にバーを描かない。Hann主ローブのピークを一つの帯域へ割り当て、周波数を補間して振幅を再評価する。解析結果も11帯域となり、100 Hz・1 kHz・8 kHzで同じバー幅を使う。[11本配置の比較と検証](../../reports/reference_9000/bar_layout_11/RESULTS.md)を参照。旧3列幅の[バー間隔修正](../../reports/reference_9000/bar_spacing/RESULTS.md)は履歴として保持する。

赤枠は同じPCMの30〜300 Hzのパワーから動く。録音レベルに適応するピーク基準を使い、上昇20ms・下降300msで追従する。これらの感度・時定数は動画観察から選んだ近似。実機内部のフィルターやAGCを確定したものではない。Spaceでは白バーと赤枠の表示がともに止まり、再開後は現在の再生位置へ追いつく。

赤・白・消灯の点から採ったテクスチャー、固定した微細な粒状感、発光のにじみを加える。描画は元寸法の72%で作って拡大し、写真と近い解像感にする。ROI端12ピクセルをフェザー処理して境界をなじませる。写真の外周28ピクセルは滑らかに黒へフェードする。中央表示・上部・左右・目盛りは外周フェードの範囲外なので保たれる。

画像とドットは一つのキャンバスから拡大縮小し、リサイズ時の対応を維持する。通常ウィンドウは1280×772（写真1280×640＋操作欄132）。操作欄と余白は黒背景。

上部は写真座標 `[12,10,1752,158]` に専用の小さいドットで描画する。上部の格子・点灯形・時間列・質感は `character_*.json`・`character_texture.png`。写真に写る2姿勢を転記し、残る姿勢は動画から復元した。確認済み・復元・不明を別に保存している。歩行約1.97秒と背景約6.93秒の時計は独立し、無音や音源切替でも進む。既存のバー・赤枠とは別に状態をキャッシュする。素材不備時はログへ記録し、上部を静止写真へ戻す。

バー11本・幅4列はユーザーの実機確認に合わせた値。26段、色、FFT・追従時間、正確な周波数境界は**試作仮値**。中央64×32と上部265×24の写真上の格子候補が、メーカー内部の画素対応と完全に同一だとは確定していない。`reference_9000_01` も正式なプリセット名ではない。左右表示は静止画。暫定値の扱いは設定・素材の `provenance` とログへ記載している。

## 実装と開発

イリュージョンの通常表示は、赤の16段階と白が点灯する7段階を共通の時刻で選ぶ。タイルで `#` は点灯、`.` は消灯を表す。`pose` は既存の点灯姿勢を指す。描画前に64列×32行のマスクへ展開する。[演出データ](../../src/car_dsp_lab/assets/dpx9000/illusion.json)・[展開処理](../../src/car_dsp_lab/processing/dpx9000_illusion.py)

試験機能の `beat_sync_9000` は本体の表示設定に保存される。描画側は既存の音声解析で得た5帯域の立ち上がりから拍を推定する。描画に渡す時間の進み方を調整し、イリュージョンの白い点灯とHeart Flashの右ハートを拍へ寄せる。Drivingには拍の直後に速度のアクセントをつける。音源や曲が切り替わると新しい入力から拍を推定する。[推定処理](../../src/car_dsp_lab/processing/dpx9000_beat.py)・[設定の受け渡し](../../src/car_dsp_lab/controllers/embedded_engine.py)・[仕様書](../specifications/DPX9000_ILLUSION_BEAT_SYNC.md)

| 役割 | ファイル（`src/car_dsp_lab/` 以下） |
| --- | --- |
| 設定・素材検証 | `models/reference_config.py` |
| 正弦波・WAV・出力とフェード | `audio/reference_audio.py` |
| 内部音声の連続履歴・状態 | `audio/reference_input.py` |
| Windows既定出力の監視 | `windows/spectrum_monitor.py`、`windows/output_monitor.py` |
| Hann FFT、左右パワー平均、時定数・段数 | `processing/reference_spectrum.py` |
| 赤枠の直線形状・寸法補間 | `models/reference_frame.py`、`assets/dpx9000/frame_motion.json` |
| 赤枠の低域検出・追従 | `processing/reference_motion.py` |
| 入力・再生時刻・表示停止・同期補正 | `controllers/reference_controller.py` |
| Pygame起動・イベント | `controllers/reference_app.py` |
| 写真・ROI・ドット・操作欄 | `views/reference_view.py` |
| 上部の点灯表・動作設定・状態 | `models/character_scene.py` |
| 上部の独立した時計・表示停止 | `controllers/character_clock.py` |
| 上部の質感・合成・キャッシュ | `views/character_panel.py` |
| 点の質感・赤枠・描画キャッシュ | `views/reference_dots.py` |
| 本体からの子プロセス起動 | `windows/reference_launcher.py` |

依存は `pyproject.toml` に追加した `pygame-ce>=2.5.8,<3`。通常起動時のインストールやビルドは不要。このPCの `.venv` と `bin/windows/` には反映済み。

ルートから直接検証する場合:

```powershell
.venv/Scripts/python.exe -m car_dsp_lab --reference-9000
.venv/Scripts/python.exe -m car_dsp_lab --reference-9000 --wav reports/reference_9000/motion_revision/test_1khz.wav
.venv/Scripts/python.exe -m car_dsp_lab --reference-9000 --no-audio
```

通常起動と `--wav` 指定時はPC音声モード。指定済みWAVは `W` で開始する。`--no-audio` は音声デバイスなしの検証専用で、無音から開始し、PC音声の取得も禁止する。`--config` で別の設定JSON、`--sync-offset-ms` で開始時の補正値を指定可能。PC音声では未来の音は取得できないため負の同期補正を0へ制限する。相対 `source_image` はそのJSONの所在から解決する。

```powershell
powershell -File scripts/testing/run_tests.ps1 -Suite python
powershell -File scripts/testing/run_tests.ps1 -Suite flutter
.venv/Scripts/python.exe tools/verification/verify_reference.py *> logs/reference_motion_verification.log
.venv/Scripts/python.exe tools/verification/verify_reference.py --lifecycle *> logs/reference_motion_lifecycle.log
.venv/Scripts/python.exe tools/verification/render_reference_motion.py *> logs/reference_motion_demo.log
.venv/Scripts/python.exe tools/verification/fit_reference_frame.py *> logs/reference_contours.log
.venv/Scripts/python.exe tools/verification/verify_reference_live.py *> logs/reference_live_probe_startup.log
```

`--audio` は短い試験音を出し、既定出力のループバックPCMをメモリー内で検査する。取得したPCMは保存しない。`--lifecycle` は別の非表示プロセスで起動・親の終了・異常入力を検査し、現在開いている試作画面には触れない。

UIのみ再ビルドする場合は `scripts/windows/build_windows.ps1 -FrontendOnly`。通常のビルドは引き続きネイティブ音声も含む。NuGet自動取得などのCMake通知が標準エラーに出た場合、PowerShell 5が通知だけで中断しないよう、ビルド終了コードで成否を判定する。

ログは `logs/reference_9000.log`、起動前の診断は `logs/reference_startup.log`。現在の結果は [上部キャラクター実装版](../../reports/reference_9000/character_build/RESULTS.md)。[赤枠の歪み修正・内部音声版](../../reports/reference_9000/live_revision/RESULTS.md)、[動画調査版](../../reports/reference_9000/motion_revision/RESULTS.md)、[写真版](../../reports/reference_9000/photo_revision/RESULTS.md)、[初版](../../reports/reference_9000/ACCEPTANCE.md) は履歴として保持する。上部実装前の復元用ZIPは `backups/dpx9000_regular_loopback_20261105/`。以前のバックアップも保持する。
