# Hall見出しの採取候補を作るツール

`tools/verification/prepare_dpx9000_hall.py`はHall記号・太字ロゴの採取候補を作ります。アプリの実行用素材へ書き込む機能はありません。[修正仕様](../specifications/DPX9000_HALL_HEADER_AND_MODE_BUTTONS.md)は2026-11-15に合意済みです。採用・実描画は別の手順に分けています。

元動画は`reports/reference_9000/expanded_study/youtube.mp4`です。90.0、90.3、98.0、99.0、101.2、104.8、109.3、113.8、117.1秒で、同じ上部表示の面を読みます。傾き補正は既存の上部校正を使い、文字ごとに別の変形をして形を合わせる処理は行いません。

```powershell
.venv/Scripts/python.exe -B tools/verification/prepare_dpx9000_hall.py
.venv/Scripts/python.exe -m ruff check tools/verification/prepare_dpx9000_hall.py
```

結果は`reports/reference_9000/hall_header_20261113/`へ保存します。`candidate.json`は採取候補、`proposed_header_unadopted.png`は配置案、`symbol_core_candidate.png`は点灯候補の拡大です。画像をアプリ更新済みのスクリーンショットとして案内しないでください。

記号は元画素の小さい発光中心を読み、複数時刻の中央値で撮影ノイズを抑えます。消灯部にも反射光があるため、明るいコアと分けます。面として点灯する部分を細線化すると、今回指摘された不定形の輪郭になってしまいます。Hall文字は太い光学輪郭を一体のロゴとして採取し、H・a・lの幅・高さを別に記録します。記録したビットマップ画素数は、実機の物理ドット数を確定した意味ではありません。

実装後の検証は、採取候補との一致だけでなく、提供写真と別コマの実機映像への重ね合わせ、文字別の輪郭、外枠と塗り面の確認を分けて行います。元からあるEQの正本は変更しません。

## 採用と検証

```powershell
.venv/Scripts/python.exe tools/verification/build_dpx9000_hall_header.py --apply
.venv/Scripts/python.exe tools/verification/qualify_dpx9000_hall_header.py
.venv/Scripts/python.exe -m unittest discover -s tests -p test_dpx9000_adjust.py -v
```

採用先は`src/car_dsp_lab/assets/dpx9000/hall_header.json`です。4文字の外接寸法を保持し、孤立したノイズを取り除き、右側のlを両方へ共用します。Hall文字は太い輪郭、記号は塗り面を含む点灯表として描きます。`sound_fields.json`を再生成しても上部記号は変わりません。

`qualify_dpx9000_hall_header.py`は実際のPygameの画素を読み、記号の外枠・菱形・交差線・塗り面を検査します。文字は全体に1つの等倍率変換を適用した参照画像と比較し、文字ごとに位置や倍率を調整しません。縮小してから再拡大する逆変換は、余分な補間と1画素のずれを加えるため採点に使いません。

採用正本への描画一致と、カメラに写った元字形への一致を分けて記録します。左のlは共通字形へ揃えたため、撮影輪郭とのF1は約97.26%です。実機字形の99%一致は確定していません。[検証結果](../../reports/reference_9000/hall_buttons_20261115/RESULTS.md)を参照してください。
