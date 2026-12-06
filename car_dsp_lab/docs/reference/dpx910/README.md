# 上部情報表示の参照画像

> 現行方式は、数値がユーザー指定のrestored aid正本、英字・記号がChaparral Proです。docs/DPX910_RESTORED_CHAPARRAL_README.md と reports/reference_910/canonical_chaparral/RESULTS.md を参照してください。以下にある旧近似方式・仮採用案・旧測定値は履歴です。


2026-11-06にユーザーが添付した実機の切り抜き。文字の高さ・基準線・配置の校正に使用する。

- `volume_reference.png`: Volume / −32dB。360×41px。撮影の傾きを補正して字形を採取。
- `cd_atime_reference.png`: CD −05 / A-TIME / 19:52。667×53px。

写真にない字形や、にじんだ小さい文字の内部は完全復元済みとは扱わない。見える文字・数字を採取し、A-TIMEの小さい枠と文字は読めるようドットを整理した。P-TIMEのP、未確認の数字・文字は近似。実機の電極アドレスやファームウェアのフォントデータではない。

A-TIMEは[メーカー取扱説明書 B64-1042-10、29ページ](https://manuals.jvckenwood.com/download/files/B64-1042-10.pdf#page=29)にある「トータル演奏時間」。P-TIMEは「トラック演奏時間」。[同メーカーのVD-C77説明書、26〜27ページ](https://manuals.jvckenwood.com/download/files/B64-2290-00.pdf#page=27)でも、音楽CDのA-TIMEをディスク経過時間（TOTAL ELAPSED）と表記している。

実行用の16行字形と配置は `src/car_dsp_lab/assets/dpx910/glyphs.json`。再生成は `tools/verification/build_dpx910_font.py`。元のチューナー文字はP1参照写真から再生成する。アプリ実行時はこの資料フォルダーやWindowsのフォントを要求しない。

## 2026-11-06 数字10枚とDSPロゴ

今回の原本はnumerals/digit_0.png～digit_9.pngとdsp_reference.png。manifest.jsonに原本・採用した補助画像のSHA-256を記録しました。digits_1_5_restored.png、digits_6_0_restored.png、dsp_restored.pngは組み込みimage_genによる拡大・ノイズ除去・撮影の傾き補正です。生成補完を含むため原本と併用し、実機データそのものとは扱いません。プロンプトと生成方法はreports/reference_910/digits_dsp/imagegen.jsonに記録しています。

鮮明な補助資料として、reports/reference_910/research/originals/ameba_close.jpg（3762×2362）およびrectified/ameba_close_display_front.png（2400×1116）を併用しました。DSPの意図的な斜体は残します。上部以外はドット文字へ変換せず写真由来の連続した表示を使います。fixed_regions.jsonは比較位置だけの資料で、アプリが固定文字を描くフォントではありません。

## 99%条件への追加調査

tuner_restored.pngは高解像度P1写真の情報表示を、組み込みimage_genで拡大・ノイズ除去・傾き補正した補助画像です。格子や点の生成補完が含まれるため、点灯表の確定や実行素材の置き換えには採用していません。プロンプトと採否理由はreports/reference_910/characters_99/tuner_restoration.jsonに保持しています。

character_review.jsonは現在版、candidate_character_review.jsonは未適用の数字校正候補を含む一覧です。最大幅・高さはアプリ描画用の点灯表から測った値で、source_dot_boundsがnullのものは実機の寸法未確定です。補助画像との高いF1値だけでdevice_confirmed_99をtrueにしません。未確定字形の採否はユーザーが対照表を見て判断します。

## 現行方式の保持資料

chaparral_source.jsonはユーザー提供のOTFの場所・内部名・ハッシュ、text_layout.jsonは維持する表示位置と静止時計です。OTFは実行素材に含めず、通常起動は生成済みのPNGとJSONを使います。数値の正本2枚とmanifest.jsonは維持し、数値の切り出し位置は実行素材glyphs.jsonのnumeric_atlasに記録しています。
