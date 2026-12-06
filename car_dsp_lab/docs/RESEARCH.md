# 調査メモ：1990年代カーオーディオの音場DSP

調査日: 2026-09-29、追調査: 2026-10-06。一次資料で確認できた**機能・名称**と、このアプリで設計した**推定音響値**を分けています。名称が同じでもメーカー間でアルゴリズムが共通とは限りません。v2.5の調整は [TUNING_V25.md](TUNING_V25.md) を参照してください。

## 機種別の確認事項

| 機種・資料 | 取扱説明書で確認できる内容 | アプリとの関係 |
| --- | --- | --- |
| Pioneer DEH-P9000（1999年5月発売） | SFC: Studio / Jazz Club / Club。Studioは残響を付加せず壁面の初期反射を処理。Jazz Clubは反射音と残響音。Clubは残響が吸収されやすい空間。DSPはSFC、Octaver、EQ、リスニングポジションを別機能として説明。座席位置に応じスピーカーの遅延時間とレベルを調整。 | 3種の名前と反射／残響の関係を採用。OctaverとAuto EQの測定は未実装。 |
| KENWOOD DPX-770MD（取説に98/12・99/2の印字） | Stadium / Concert Hall / Live House / Theater / Disco / Club Disco / Jazz Club / Studio / Listening / Church、効果音なしのBypass。Nuance: Low/Mid/High。DBB: STEP1〜3。圧縮: OFF/Step1〜3。Position: All/Front Right/Front Left/Front/Rear。Room: Small/Medium/Large。DSP設定メモリー3つ。EQモードはRock/Pops/Dance/Vocal/FlatとUser、別にアナライザー。 | 名称と操作軸を採用。v2.5で9バンドEQとEQ用3メモリーを追加。音場設定一括メモリーは未実装。音色曲線と響きは独自の近似。 |
| Pioneer FH-P919MDR（後年の比較資料） | Studio/Jazz/Club/Hall/Dome/Stadiumの6種、グラフィックEQ、ポジション、Octaver等。 | 90年代の全機種が6種だったと誤認しないための比較。アプリのPioneerグループはDEH-P9000の3種に限定。 |

### 原資料

1. [Pioneer DEH-P9000 取扱説明書（公式PDF）](https://jpn.pioneer/ja/support/manual/manual_pdf.php?dl=1&m_id=422): 印刷56〜57ページのDSP概要・SFC（PDF p.55〜56）、印刷61ページのポジション、印刷63〜65ページのオートEQ。製品の[発売情報](https://jpn.pioneer/ja/support/s-manual.php?bmp_type=DEH-P9000&disp=s-year&main_cd=003&model=&product_no=00007442&sort=1)。
2. [KENWOOD DPX-770MD 取扱説明書（公式PDF）](https://www.kenwood.com/jp/cs/imdl/data/B64-1230-10.pdf): 印刷34〜37ページのDSP/SFC/Room/Position/Nuance/DBB/Comp、印刷38〜39ページのEQ。[現行の公式マニュアル案内](https://manuals.jvckenwood.com/download/DPX-770MD_JA_JAJP_9B33)。
3. [Pioneer FH-P919MDR 取扱説明書（公式PDF）](https://jpn.pioneer/ja/support/manual/manual_pdf.php?dl=1&m_id=645): 印刷94〜95ページの6種SFC。これは90年代機の根拠として混同しない。
4. [Pioneerの1990年代製品年表](https://jpn.pioneer/ja/corp/info/history/chronology/archive/1990/): 当時のDSPデッキKEX-M900Xなどの存在を確認。

動画も探しました。[DPX-770MDの実機映像](https://www.youtube.com/watch?v=a0zpVx1fShw)は機種の存在・外観を参照する補助資料です。録画のマイク、録音レベル、元音源、スピーカー条件が分からないため、動画の音から残響秒数やEQ値を推定していません。

## 事実と実装の境界

| 項目 | 資料から言えること | このアプリで行ったこと |
| --- | --- | --- |
| DSPとリバーブ | DSPはSFC、EQ、ポジション等を含む処理のまとまり。Studioには後期残響を付加しない例もある。 | 前方直音、初期反射、後期残響、周期的反響、EQを個別の処理として構築。 |
| Nuance | KENWOODのLow/Mid/Highで効果音の大きさが変わる。 | 効果バスを0.58/1.0/1.55倍。メーカーの数値ではない。 |
| Room | KENWOODは車室のスピーカー間隔に合わせてSmall/Medium/Largeを選ぶ。音楽ホールの容積そのものの設定とは書かれていない。 | 反射時間と残響の長さを控えめに変化させた学習用近似。 |
| Position | 各スピーカーからの遅延とレベルを調整する機種がある。 | ステレオ出力の左右に微小遅延とレベル差を与える。4chの実車定位は再現不可。 |
| SFCプリセット | 実在の名前と空間の説明を確認。 | タップ時刻、反射数、畳み込みIR、反響フィードバックを独自に設定。v2.5で音場の暗黙のEQを除去。**実機値ではない。** |
| DBB / Octaver / EQ / Compressor | 各機種に独立した低域補正、1オクターブ下の低音生成、EQ、音量差の圧縮がある。 | 9／13バンドEQ、追加の低／高域補正と簡易圧縮を実装。DBBの帯域幅切替、Octaverの低音生成、実機KBS曲線は未実装。 |

v2.4までは教材として反響を感じやすくする設計でした。v2.5では原音の明瞭さを重視し、直音を減衰させずに効果音の量を抑える設計へ変更しています。当時の製品と波形一致を主張しません。
