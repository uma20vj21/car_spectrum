# 初学者向け: 数値画像とChaparralドット文字

上部の最新方式は[第9版・書体とサイズの共通化](DPX910_UNIFIED_TEXT_SOURCE.md)です。以下の第8版や表示別サイズの記述は履歴です。

2026-11-07追記: 文字は第8版になりました。[細線化・高解像度写真のソース説明](DPX910_DISPLAY_QUALITY_SOURCE.md)が現在の補足です。下記の72素材という記述は変更前の数です。

2026-11-06。[変更仕様](../specifications/DPX910_RESTORED_CHAPARRAL.md)に基づく現行方式です。数字を手描きの点灯表へ近似していた方式は廃止しました。

## 表示するまで

1. `processing/dpx910_text.py`が上部の内容と配置を決めます。英字は16×256の点灯表へ置き、数値は「用途・数字・列」の情報へ分離します。
2. `models/dpx910.py`の`Numeric910`は変更できない小さな配置データです。`Frame910.numbers`へまとめ、文字の点灯表と一緒にコントローラーから画面へ渡します。
3. `views/dpx910_skin.py`が英字の点と数値の画像を合成します。数値が変わった場合も描画の更新判定に含めるため、時計の分だけ変わった時にも古い数字が残りません。

数値の画像は起動時に読み込みます。表示中にOTFを読み直したり画像を再生成したりしません。表示一時停止は数値の配置も保持し、DSPの状態だけは引き続き更新します。MVCの分離と音声処理は維持しています。

## 数値の正本

正本は`docs/reference/dpx910/numerals/digits_1_5_restored.png`と`digits_6_0_restored.png`です。ユーザーがこれらへの完全一致を指定しました。

`tools/verification/build_dpx910_numerals.py`は各文字を切り出し、元のRGB画素を保って表示サイズへ等倍率で合わせます。しきい値は切り出し位置を見つけるためだけに使い、字形の画素を二値化・細線化・着色しません。元画像の周囲6画素の発光も含めます。

`assets/dpx910/numerals.png`は50種類の描画素材をまとめた画像です。`glyphs.json`の`numeric_atlas`に正本のハッシュ・切り出し座標・用途別の寸法・配置を記録します。文字の点灯表から数字を除去しているため、古い近似数字が重なりません。

| 用途 | 画像の高さ | 上端 |
| --- | --- | --- |
| 曲番号・演奏時間、Volume | 88画素 | 6画素 |
| 時計 | 69画素 | 19画素 |
| 周波数 | 100画素 | 0画素 |
| EQ・タイトル等 | 75画素 | 0画素 |

数値の点の配置は正本に由来します。実機の電極点灯表を復元したという意味ではありません。

## Chaparral

指定OTFの場所とSHA-256は`docs/reference/dpx910/chaparral_source.json`に記録しています。内部名はChaparral Proです。`build_dpx910_font.py`がこのファイルを直接読み、共通の倍率・基準線で縮小してから1ドット幅へ整えます。各登録字形の点灯範囲は`glyph_dimensions`へ記録しています。

AM／PMとA-TIME／P-TIMEも同じ書体です。狭い領域では縦横を同じ倍率で縮め、字間に空いた列を残します。周波数のMHzは文字本来の幅で並べ、Mだけを横に押しつぶしません。英字の発光点は正本の数値と同じ光り方に合わせ、`font_dot.png`へ保存しています。

`dpx910_strokes.py`は生成時の細線化です。アプリが毎フレーム細線化する処理ではありません。日本語は提供OTFにグリフがないため、従来の仮の点灯表を保持しています。時計の点灯表・1行の土台・消灯線と、表示の配置は`text_layout.json`に保持しています。

## 再生成と確認

```powershell
.\.venv\Scripts\python.exe tools/verification/build_dpx910_assets.py
.\.venv\Scripts\python.exe tools/verification/verify_dpx910_canonical.py
.\scripts\testing\run_tests.ps1 -Suite python
```

再生成時は指定OTFが必要です。通常の実行は生成済み72素材を使います。旧`verify_dpx910_clock.py`、`verify_dpx910_font.py`、`verify_dpx910_digits_dsp.py`、`verify_dpx910_strokes.py`も現行検証の入口として使えます。

数値の期待画像は、実行用の画像から取り出さず、保持した正本から独立して作ります。実際の描画との画素差を許容0で検査します。英字・記号等の135登録項目は、描画された点の中心を読み直し、元の点灯表・最大幅と高さ・1ドット線幅を検査します。日本語の仮文字もこの線幅検査に含めます。

テストでは数値だけ変わる時計、スクロール、ポップアップ、再生時刻、文字との分離、OTFを実行時に読まないこと、不正な配置、DSP連携も確認します。結果は`reports/reference_910/canonical_chaparral/`、ログは`logs/`、変更前の復元データは`backups/dpx910_canonical_chaparral_20261106/`です。

DSPの親子連携は[内部通信仕様](../specifications/DPX910_PARENT_PROTOCOL.md)を参照してください。新しいDBや外部通信は追加していません。
