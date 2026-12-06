# 初学者向け: 英字の細線化と写真部品の表示

上部の最新方式は[第9版・共通サイズの文字](DPX910_UNIFIED_TEXT_SOURCE.md)です。本書の第8版・16行の説明は履歴として参照してください。

通常画面の固定表示は[選択画像の描画方式](DPX910_SELECTED_SKIN_SOURCE.md)へ更新しています。本書の写真方式は `appearance="photo"` の比較経路として保持し、文字生成の説明は継続します。

2026-11-07。[要求仕様](../specifications/DPX910_FONT_SKIN_QUALITY.md)と[使い方](../DPX910_DISPLAY_QUALITY_README.md)に対応します。

## 文字が表示されるまで

`tools/verification/build_dpx910_font.py`は開発時だけ実行します。指定されたOTFを128画素の高さで描き、`dpx910_strokes.py`で線の中心を取り出します。それを各表示の共通倍率で16行の点灯表へ置きます。縮小後に文字全体をもう一度細くすると横線が曲がるため、最後は重なった2×2の角だけを取り除きます。長い横線・縦線、文字のつながり、囲まれた穴を守ります。

生成済みの`glyphs.json`は第8版です。フォント名、元ファイルのハッシュ、生成条件、各登録項目の点灯範囲も記録します。実行中の`processing/dpx910_text.py`は内容と配置を決め、`views/dpx910_skin.py`が発光点を置きます。数値は従来通り独立した`numerals.png`を使います。アプリ実行時にOTFを読み直しません。

## 写真を部品にする

形の正本は`docs/reference/dpx910/skin/source_front.png`です。高画質化した画像では字形まで変わったため、補助画像の字形は使いません。`build_dpx910_photo.py`は元写真の明るさから連続した輪郭を保ち、近くの発光色と局所的な明暗から、ガラスの広い反射だけを除きます。高画質化画像は色の補助として10%だけ使います。

文字の明るい部分を発光色のしきい値で何度も掛け合わせる旧方式は、白い中心や抜き文字を欠けさせていました。新方式では輪郭の透明度と色を分けます。色が白くても、近くに発光があれば中心を残します。消灯中の文字は元写真の濃淡を低い明るさへ写し、ランダムな光の欠片として扱いません。

`photo_quality.json`は元資料のハッシュ、輪郭の校正値、部品の位置を持ちます。2400×1116の画像部品は`skin_off_hd.png`、`symbol_colors_hd.png`、`frequency_hd.png`です。中央18×26、左右17段の位置は既存の`profile.json`を維持しています。

## ウィンドウの大きさに合わせる

`Skin910.fitted()`は通常の画面で大きな写真部品を直接縮小します。`_prepare_photo_quality()`が現在のウィンドウ用の部品を一組だけ保持し、サイズ変更時に更新します。上部の文字と数字は従来の正本描画から一度だけサイズを合わせます。

本体DSPの状態、数字の配置、音声に反応するセルの状態は表示更新の判定に含めます。DSPがOFFへ変わった場合や、時計の数字だけ変わった場合にも描き直します。表示停止中もDSPの状態はコントローラーから届きます。DSPロゴは写真の文字と分離しているため、ON／OFFの両方で古い焼き付き表示が残りません。

`render()`は1600×744の校正・比較用です。実機資料の収録フレーム、校正線、写真の重ね合わせも従来の経路を使います。通常画面の高解像度経路とは別に、両方を検査します。

## 再生成と検査

```powershell
.\.venv\Scripts\python.exe tools/verification/build_dpx910_assets.py
.\.venv\Scripts\python.exe tools/verification/verify_dpx910_canonical.py
.\.venv\Scripts\python.exe tools/verification/verify_dpx910_photo.py --installed
.\scripts\testing\run_tests.ps1 -Suite python
```

写真だけの候補を確認する場合は`build_dpx910_photo.py`を実行します。アプリへ反映する場合は`--apply`を指定します。候補は`reports/reference_910/skin_quality/proposed_assets/`に作り、通常起動はそこを読みません。使わなくなった候補は最終確認後に整理できます。元資料は`docs/reference/dpx910/skin/`へ残します。

検査は実行用の輪郭画像を期待値として読み直すのではなく、元の実機写真を読み、ガラスと発光部の校正値で明るさを合わせます。同じ座標の描画と比較し、文字ごとの平行移動や拡大率調整で点数を上げません。黒い余白も加点しません。暗い文字は19段階の輝度になるため、丸め境界を区別しています。

`tests/test_dpx910_photo.py`は写真の文字形状、数字だけが変わる時計、表示停止中のDSP消灯、サイズ変更を確認します。FとHの歪みの再発は`test_dpx910_font.py`で確認します。検証結果は`reports/`、実行ログは`logs/`です。新しいDBや外部APIは追加していません。
