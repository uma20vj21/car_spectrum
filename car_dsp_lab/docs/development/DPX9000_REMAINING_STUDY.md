# 残りの演出とEQ選択を比較するツール

このツールは、動画に写る実機と現在のアプリを比べます。アプリを修正するツールではありません。画面外のPygameで描き、Windowsのウィンドウや音声出力・録音は使いません。結果は[残り演出](../../reports/reference_9000/remaining_effects/RESULTS.md)と[EQ選択](../../reports/reference_9000/eq_selection_study/RESULTS.md)へ保存しています。

## 再実行

プロジェクト直下のPowerShellで実行します。既存の仮想環境・ffmpeg・保持済み動画を使い、追加インストールは不要です。

```powershell
.venv/Scripts/python.exe -B tools/verification/study_dpx9000_remaining.py --part modes
.venv/Scripts/python.exe -B tools/verification/study_dpx9000_remaining.py --part controls
.venv/Scripts/python.exe -B tools/verification/study_dpx9000_eq.py --part contact
.venv/Scripts/python.exe -B tools/verification/study_dpx9000_eq.py --part measure
.venv/Scripts/python.exe -B tools/verification/study_dpx9000_eq.py --part compare
.venv/Scripts/python.exe -m ruff check tools/verification/study_dpx9000_remaining.py tools/verification/study_dpx9000_eq.py
```

`modes`は全体の比較JSONを作り直します。`controls`はそのJSONへ3成分の制御検査を追記するため、この順に実行してください。EQも元映像の測定が先で、現行との比較はその測定ファイルを読みます。再実行すると生成した比較画像と測定JSONを更新します。元動画・ユーザー提供画像・実行用素材は書き換えません。

入力動画は`reports/reference_9000/expanded_study/youtube.mp4`と`instagram.mp4`。元の曲をアプリへ入れる処理はなく、読み出すのは映像だけです。CARTUNEの25／26秒の既存原画もRED-7の制御確認に利用します。

## 残り演出ツールの役割

| 処理 | 初学者向けの説明 |
| --- | --- |
| `core_points` | 拡大する前の小さい発光中心を読み、赤白の交互の位置で色を分ける |
| `named_modes` | 各名称の3つの実機画像と現在の描画を比べる。音と位相が不明な場合は、現行の時計で到達可能な一番近い姿勢を探す |
| `direct_colours` | HDの元動画の同じ時刻で、17種類の保存素材の出力を確認する |
| `procedural_controls` | プログラムで作る枠・山形・バーへ既知の状態を与え、位置と寸法を確かめる |
| `motion_audit` | 素材の間で点数が落ち過ぎる・増える箇所を探す。起動・ソースの保持経路は、使われない補間で誤判定しない |
| `audit_contacts` | 先頭・末尾と、欠けが出た中間時刻を実際にPygameへ描く |

単に渡した点灯表を正しいと決めつけず、`ReferenceRenderer`が出した画像から点を読み戻します。図形の大きさを無理に変えて重ねることはしません。カメラ面と時間・探索条件はJSONへ残します。

## EQツールの役割

1. `contact`で上部と中央を並べ、操作区間を確認します。細かいコマ一覧も作ります。
2. `measure`で指定区間の映像を1コマずつ読みます。処理したコマを全部大画像で保存せず、帯域マークの行・白い縦帯の列・ラベルの重なりを記録するため、メモリーを抑えられます。
3. `compare`で実際のEQ操作コントローラーを通し、同じ操作からの経過時間で現行を描きます。白い縦走査の有無・静止マークの高さ・チーター・点滅・10秒の復帰を別々に確認します。

`band_labels`は実際の帯域調整ページを描き、元動画のHz／kHz表記と、周波数・dBの配置を並べます。数値は指定した表示用の例で、本体の音や保存値を変更しません。

`curve_rows`は9つの短い横マークを小さい窓で読み、位置と読取の密度を分けて持ちます。これは全ドットの形や音響フィルターを測る関数ではありません。`paired_traces`は左右へ別々に広がる縦帯を扱います。左右の平均・中央値を1本だけ追うと、止まった帯と誤解するためです。

## 結果を読む際の注意

- `closest reachable pose`は最も近い静止姿勢の診断。動き全体や音への反応の合格率ではありません。
- `camera-annotated heights`は写真の高さを与える形状検査。同じ音からその高さが出た証明ではありません。
- `direct`は固定した元画素のコアと実出力を同時刻で比較。背景の黒を加点しませんが、過露光や動画の1コマの不確かさが残ります。
- 中間時刻に線が消える検査は、アプリが作る形の確認。30fps動画から実機の60Hz全コマを復元できたという意味ではありません。
- 上部は合意済みの代替フォントを使用しているため、元画像との差をそのまま未承認のフォント修正へつなげません。

実行前後に`src/car_dsp_lab/`の内容の指紋（SHA-256）を比べ、実行用ファイルが変わっていないことを確認します。設定保存先を渡さずにコントローラーを作るので、表示の選択・本体EQ・機器設定へ書き戻しません。
