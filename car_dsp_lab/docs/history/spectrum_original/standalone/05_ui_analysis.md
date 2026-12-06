# 参考UI 実機動画（KENWOOD DPX-6100MD）分析 → Flutter 実装 対応表

## 0. 実機動画の解析環境・取得情報

- **解析対象動画**: [YouTube: DPX-6100MD 動作映像 (https://youtu.be/mY1x1Mq-pZ8)](https://youtu.be/mY1x1Mq-pZ8)
- **取得解像度**: 720p 60fps および 最大解像度サムネイル（1280x720）
- **解析手法**:
  - `ffmpeg` による 0.1 秒刻みのフレーム抽出（アニメーション遷移・減衰挙動・各モードの解析）
  - ユーザー提供の各バーセグメント拡大（青バーのみ、赤バーのみ、両方表示時）、上部ドットマトリクス文字（E.Q CTRL）、中央エンブレムの精密解析
  - 各種イコライザー／スペアナモード（Peak Hold, Rolling Bar, Level Meter, Radar, Falling Star, SPEANA Scan, Club Disco, E.Q CTRL 等）の点灯ロジック解明

---

## 1. ディスプレイの解剖学的構造と Flutter 実装

| # | 構成要素 | 実機動画・提供画像からの精密分析結果 | 該当定数・設定 | 実装箇所 |
|---|---|---|---|---|
| 1 | **画面構造** | 上段=5x7ドットマトリクス文字（12桁） / 下段=左右対称スペアナバー / 中央=エンブレム＆ソース表示 / 右上=インジケーター群 | `topStripHeightRatio = 0.22`<br>`centerPanelWidthRatio = 0.115` | `VfdPainter.paint()` |
| 2 | **スペアナバー列数** | 中央エンブレムを挟んで左右各8列（全16列） | `bandsPerSide = 8`<br>`bandCount = 16` | `VfdPainter._paintMainArea()` |
| 3 | **バーのデュアル蛍光体構造** | **各列にシアンリボンと赤ウェッジが対になって配置**<br>・画像2: 青バーのみ表示（シアンリボン点灯）<br>・画像3: 赤バーのみ表示（赤ウェッジ点灯）<br>・画像4: 青と赤の両方表示（シアンリボン＋赤ウェッジ同時点灯） | `SegmentShape.spiral`<br>`bandColorPattern` | `_paintColumn()`<br>`_paintSpiralSegment()` |
| 4 | **バー土台（最下段 s=0）** | **直角台形／三角形（底辺フラット水平）**<br>左バンク: 左側が高く右側が低い（右下がりスライス）<br>右バンク: 右側が高く左側が低い（左下がりスライス） | `SegmentShape.spiral` | `_paintSpiralSegment()` |
| 5 | **中間セグメント（s=1..12）** | **斜め平行四辺形リボン（螺旋形）＋相補赤ウェッジ**<br>上下辺が平行に斜めスライスされ、バー全体の傾きと合わさることでポールにテープを巻き付けたような立体的な螺旋を描く | `sliceSlantRatio = 0.38` | `_paintSpiralSegment()` |
| 6 | **バー天井（最上段 s=13）** | **直角台形／三角形（天辺フラット水平）**<br>赤のフラット天井ウェッジで満振れを強調 | `SegmentShape.spiral` | `_paintSpiralSegment()` |
| 7 | **左右対称ハの字配置** | 左バンク: バー全体が上部右傾斜（`/`）、スライス線は右下がり<br>右バンク: バー全体が上部左傾斜（`\`）、スライス線は左下がり | `columnSkewRatio = 0.13`<br>`sliceSlantRatio = 0.38` | `_paintMainArea()`, `_paintColumn()` |
| 8 | **消灯セグメント（蛍光体）** | 消灯時もVFD物理グリッドがガラス越しに視認可能（シアンリボンと赤ウェッジの両方の物理パターンをうっすら描画） | `segmentOffCyan = 0x2229C5FF`<br>`segmentOffRed = 0x28FF3A2E` | `_paintSpiralSegment()` |
| 9 | **上部文字の左右対称V字スラント** | 12桁のスロットのうち、**左側6桁は左スラント（`\`）**、**右側6桁は右スラント（`/`）** のV字型に傾斜（動画「E.Q CTRL」や「SPEANA Scan」に合致） | `dotMatrixSlant = 0.16`<br>`glyphWidth = 5`, `glyphHeight = 7` | `_paintDotRow()` |
| 10 | **中央エンブレム** | 4本のアームが外側へ弓なりに反り、先端にカプセル状ビーズ。上下に反った赤い弧 | `emblemArms = 4`<br>`emblemBow = 0.38`<br>`emblemArcBow = 0.55` | `_paintEmblem()` |
| 11 | **右コーナーレイアウト** | `cornerBlockWidthRatio = 0.140` で「AUTO .1.2」「CHANGER」「ST EQ」の文字欠け・画面外はみ出しを解消 | `cornerBlockWidthRatio` | `_paintCornerRight()` |
| 12 | **右側レールレイアウト** | `sideRailWidthRatio = 0.082` で「M.RDM」「D.SCN」「D.REP」の右端クランプ処理により画面端での見切れを防止 | `sideRailWidthRatio` | `_paintRailRight()` |

---

## 2. セグメント形状・配置の幾何学モデル

### (1) 螺旋セグメント（Spiral Ribbon）＋相補ウェッジ（Wedge）

バーの描画矩形を `(x0, y0) ~ (x1, y1)`、幅を `w`、スライス高低差を `sliceDy = w * sliceSlantRatio` とした時：

```
【左バンク：列垂直傾き /（右傾斜）】
・シアンリボン（青）: 左端が高く、右端が低い（右下がりスライス）
・赤ウェッジ（赤）: シアンリボンの上部空間を埋める相補三角ウェッジ

最上段 s=13 (天井):
(x0, yTop) ───────────────── (x1, yTop)       ← 水平（フラット天面）
    \                            /
     \                          /
(x0, yBot - sliceDy) ────── (x1, yBot)        ← 斜めスライス（赤天井ウェッジ）

中間段 s=1..12 (螺旋リボン + 赤ウェッジ):
(x0, yTop - sliceDy) ────── (x1, yTop)        ← 上面スライス
    \       [赤ウェッジ]         /
     \                          /
(x0, yBot - sliceDy) ────── (x1, yBot)        ← 下面スライス（青リボン）

最下段 s=0 (土台):
(x0, yTop - sliceDy) ────── (x1, yTop)        ← 斜めスライス
    \                            /
     \                          /
(x0, yBot) ───────────────── (x1, yBot)       ← 水平（フラット底面・青土台）
```
※ 右バンク（`!isLeft`）は左右が完全に対称反転（右端が高く、左端が低い）。

### (2) 上部文字フォントのV字型対称傾斜

実機動画の「E.Q  CTRL」および「SPEANA Scan」の文字表示：
- `col < 6`（左側6文字）: **左スラント `\`**（`dx = -dotMatrixSlant * (glyphHeight - 1 - row)`）
- `col >= 6`（右側6文字）: **右スラント `/`**（`dx = +dotMatrixSlant * (glyphHeight - 1 - row)`）

中央に向かってV字型に広がる遠近感のあるシンメトリーを形成。
