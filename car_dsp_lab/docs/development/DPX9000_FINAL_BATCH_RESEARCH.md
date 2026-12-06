# 追加動画の調査ツール

`tools/verification/prepare_dpx9000_batch.py`は、追加されたInstagram動画を確認するためのツールです。**アプリの素材を更新する機能はありません。** [調査結果](../../reports/reference_9000/final_batch_research/RESULTS.md)と[実装前の仕様](../specifications/DPX9000_FINAL_BATCH_IMPLEMENTATION.md)を先に確認してください。

## 入力と実行

既存の仮想環境、ffmpeg、NumPy、SciPy、Pygameを使います。入力は`reports/reference_9000/final_batch_research/instagram_new.mp4`。追加動画の原本なので削除しないでください。

```powershell
.venv/Scripts/python.exe -B tools/verification/prepare_dpx9000_batch.py --part calibrate
.venv/Scripts/python.exe -B tools/verification/prepare_dpx9000_batch.py --part atlas
.venv/Scripts/python.exe -m ruff check tools/verification/prepare_dpx9000_batch.py
```

校正値を変えず写真だけを再作成する場合は`--part contacts`を使います。結果はすべて`reports/reference_9000/final_batch_research/`へ保存します。

## 主な処理

| 処理 | 意味 |
| --- | --- |
| `frame` | 元映像の指定秒から1コマを読み出す。動画・音楽を再生する処理ではない |
| `calibrate` | アプリの形を使わず、発光点の周期へ一つのカメラ面を合わせる。別時刻で色の格子も点検する |
| `cores` | 元画素の発光中心付近を読み、赤白の交互格子で候補を分ける |
| `contacts` | 音場名と図柄、地図の複数時刻を並べる |
| `atlas_audio_study` | 音声の帯域包絡と、地域ごとの光学的な変化を比較する。音声はメモリーだけで扱う |

`atlas_observations.npz`には地域ごとの光学中心、白い面の割合、前コマとの差、4帯域の包絡を保存しています。録音された楽曲の複数の音は同時に鳴るため、相関が最大の帯域をそのまま実機の制御帯域と決めないでください。今回の相関は弱く、推測実装の説明と切り分けています。

画像補正の目的は形を読むことです。元にない微細な点をAIで作って正解にすることや、光のにじみを輪郭へ足すことはしません。素材の採用・本体連動の変更・OverRayの合否は、別の実装と検証の段階で扱います。
