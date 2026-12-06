# 初学者向け：一枚の画像から動く表示を作る

現在の上部文字は[書体・サイズ共通化の説明](DPX910_UNIFIED_TEXT_SOURCE.md)に従い21行へ更新しています。本書は固定表示の合成方式の説明です。

2026-11-07。[使い方](../DPX910_SELECTED_SKIN_README.md)と[要求仕様](../specifications/DPX910_SELECTED_IMAGE_SKIN.md)に対応します。

## 役割の分担

| ファイル | 役割 |
| --- | --- |
| `docs/reference/dpx910/selected_skin/selected.png` | ユーザーが指定した画像の正本。1839×855画素。変更しない |
| `tools/verification/build_dpx910_selected.py` | 画像から中央468箇所と左右34箇所を測り、位置表と画像をアプリ素材へコピーする |
| `src/car_dsp_lab/assets/dpx910/selected_skin.json` | 画像の識別値、各部品の位置、比較領域を保存する |
| `src/car_dsp_lab/assets/dpx910/selected_skin.png` | 実行時に使う同一の画像。元ファイルがTempから消えても動く |
| `src/car_dsp_lab/views/dpx910_canvas.py` | 元画像の固定部分を保持し、変化する部分を重ねて描く |
| `src/car_dsp_lab/views/dpx910_skin.py` | 通常は選択画像、資料動画は既存の写真経路を使い分ける |
| `src/car_dsp_lab/controllers/dpx910_controller.py` | 音・ページ・本体DSP状態から、どこを点灯するか決める。今回の変更対象外 |

画面の形を作る処理はviews、音や操作から状態を決める処理はcontrollers、共有する値はmodelsに置いたままです。既存の18×26の論理セル番号は変えず、新しい画像での座標だけを別の表にしています。

## 画像をそのまま使っても動く理由

最初に画像の複製から、上部の文字を消した背景と、独立して消灯できる部品を用意します。上部の背景には画像の右端にある文字のないドット格子だけを使用します。元のFM2や78.0を一緒にコピーしません。

DSP・左右バーなどは、元画像の切り抜きをON用に使い、同じ場所の暗い表示をOFF用にします。固定文字を別のフォントで書き直したり、輪郭の判定で文字の穴を埋めたりしないため、ON時は元画像の画素が残ります。中央バーは元の消灯目盛りの形から発光用の部品を作り、既存の音声解析結果が指すセルだけ点灯します。

上部は既存の `Skin910.info()` が作った文字を使います。Chaparralと数字の正本、文字の登録幅・高さは変更しません。画像と違う字体になるのは合意した仕様です。

## 拡大縮小と状態の更新

ウィンドウサイズが変わったときだけ、元画像を最終サイズへ直接拡縮します。固定部品は同じ拡縮済みの画像から切り出すため、部品ごとの補間の違いや境界のずれを防ぎます。画面の縦横比は保ち、余る場所は黒くします。

フレームのキャッシュには文字ドットだけでなく数字の配置とDSP状態も含めます。分だけが進んだ時計、表示停止中のDSP切替でも描画し直します。重ね合わせによって元画像のDSP点灯が戻らないよう、その領域は現在の状態を最後に戻します。

`Skin910(profile, appearance="photo")` は旧写真の検証を続けるための内部指定です。通常起動は `Skin910(profile)` なので新しい画像になります。資料動画の記録そのものは変更しません。

## 再生成と検証

プロジェクトのルートで実行します。通常操作では必要ありません。

```powershell
.\.venv\Scripts\python.exe tools/verification/build_dpx910_selected.py
.\.venv\Scripts\python.exe tools/verification/verify_dpx910_selected.py
.\scripts\testing\run_tests.ps1 -Suite python
```

全素材を作る `build_dpx910_assets.py` からも今回の生成処理を最後に呼びます。旧写真用の検証は `verify_dpx910_photo.py --installed`、文字の正本検証は `verify_dpx910_canonical.py` です。今回の見た目の比較は `verify_dpx910_selected.py` を使います。

`tests/test_dpx910_canvas.py` は全468セルを個別に点灯し、他の目盛りが変わらないことを確認します。添付画像との固定画素の一致、左右バーの独立消灯、焼き付いた上部文字の除去、DSP停止・重ね合わせ、拡縮、数字だけの更新も検査します。

比較画像と結果は `reports/reference_910/selected_skin`、ログは `logs`。変更前のコードは `backups/dpx910_selected_skin_20261107` に保持しています。新規DB・外部APIはありません。本体DSPの既存通信は [内部通信仕様](../specifications/DPX910_PARENT_PROTOCOL.md) を継続します。

## 後続の改善候補

要求を満たした後の軽量化として、旧写真や実機動画の素材を比較モードへ切り替えた時だけ読み込む方法が考えられます。また、今回の位置表をGUIで編集し、同じ画面で重ね合わせを確認・保存するエディタへ拡張できます。どちらも今回の実装には含めません。
