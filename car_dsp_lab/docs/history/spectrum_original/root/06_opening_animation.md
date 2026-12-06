# 起動アニメーション 分析 → 実装 対応

## 0. 前提

根拠は提供いただいた**コマ送り静止画12枚（F1〜F12）**のみです。
動画そのものは再生できていないため、**各ステージの尺（秒）は画像の並びからの推定値**です。
すべて `lib/config/vfd_config.dart` の `t***Start` / `t***End` に切り出してあるので、
実機の尺に合わせてそこだけ調整してください。

---

## 1. コマ送りから読み取ったシーケンス

| コマ | 状態 | 新たに出現した要素 |
|---|---|---|
| F1 | 暗黒＋上段のみ | 上段に**散らばったドット**、中央に小さな赤青の芽 |
| F2 | 中央展開 | 中央が**砂時計状**に開く（赤い弧＋青いブレード）、左右ウェッジ |
| F3 | ラベル点灯 | `LOUD` `ATT` / `CHANGER` `ST`、ドットが文字へ収束 |
| F4 | 列出現 | スペアナ列が**中央寄りから外側へ**出現、`FWD` `AUTO` 追加 |
| F5 | 列伸長 | 列が伸びる、ディスクアイコン、右レール点灯 |
| F6 | 情報追加 | `·1·2` 追加、中央下ソース表示 |
| F7 | ほぼ完成 | `IN`（赤）、`M.RDM` `D.SCN` `D.REP`、`B.S/MTL/ITC/B.NR/CD/TAP/MD/TUN` |
| F8〜F12 | **全点灯テスト** | 青の上に**橙が半段ずれて重なる**、輝度がピークへ |

**最大の発見はF8〜F12**です。これは通常表示ではなく、**VFD特有の全セグメント点灯テスト**でした。
青レイヤーと橙レイヤーが同時に出るためあの密度になります。その後、通常表示（前回のS1＝TUNER待機）へ収束します。

---

## 2. 実装対応表

| 画像の特徴 | 実装箇所 | 定数 |
|---|---|---|
| F1 散ドット | `_paintDotRow()` scatter分岐 | `tScatterStart/End` |
| F1 中央の芽 | `_paintSeed()` | `tSeedStart/End` |
| F2 砂時計→F9アステリスク | `_paintEmblem()` 角度補間 | `tEmblemStart/End`, `emblemBlades` |
| F3 文字への収束 | `glyphVisible()` 疑似ハッシュ順 | `tResolveStart/End` |
| F4 中央→外側の列出現 | `columnLevel()` スタガー | `tColumnStart/End`, `columnFillSeconds` |
| F10 青＋橙の二重 | `bothColorLayers` | `tFullTestStart/End` |
| F11 輝度ピーク | `globalBrightness` | `fullTestBloom` |
| F12 列が平行四辺形に傾く | `_paintColumn()` の `dx` シアー | `columnSkewRatio` |
| F7 ディスクアイコン×3 | `_paintDiscIcons()` | `discIconCount` |
| F7 `IN` が赤 | `labelRed` | — |
| F8 右上 EQ の色付きバー | `_paintEqBars()` | — |

---

## 3. 追加した全ラベル

すべて `VfdConfig` の定数配列です。文字列変更はそこだけで済みます。

```
左上    : FWD / LOUD / ATT        + 丸アイコン
上段中央: ドットマトリクス（起動時 KENWOOD → 通常時 TUNER 等）
右上    : AUTO ·1·2 / CHANGER / ST EQ▮▮
左レール: ウェッジ / ディスク◎×3 / IN(赤) / 下部バー
右レール: ウェッジ / M.RDM / D.SCN / D.REP / 下部バー
中央上  : DSP
中央    : アステリスク型エンブレム（6ブレード＋赤弧）
中央下  : B.S  MTL
          ITC  B.NR
          CD   TAP
          MD   TUN
```

---

## 4. タイムライン（既定値・合計 3.45秒）

```
0.00 ┬ 散ドット点灯                    F1
0.12 ├ 中央の芽                        F1
0.42 ├ エンブレム展開開始              F2
0.45 ├ ドット→文字 収束開始            F2-F3
0.58 ├ 左右ウェッジ                    F2
0.80 ├ 左右コーナーラベル              F3-F4
0.92 ├ 列出現（中央→外）               F4-F7
1.05 ├ レール（アイコン/インジケータ）  F5
1.25 ├ 中央下ソース表示                F6
2.05 ├ 全点灯テスト（青＋橙）          F8-F12
2.95 ├ 通常表示へ収束
3.45 ┴ 完了
```

---

## 5. 追い込み手順

画面右下の **`▶ 起動再生`** ボタンで何度でも再生できます。動画と並べて以下の順に調整してください。

1. `openingDuration` — 全体の尺をまず合わせる
2. `tFullTestStart` / `tFullTestEnd` — 全点灯テストの入り／抜け
3. `tColumnStart` / `columnFillSeconds` — 列の立ち上がり速度
4. `tScatterEnd` / `tResolveEnd` — ドットが文字になるタイミング
5. `columnSkewRatio` — 列の傾き（0で直立）
6. `emblemBlades` — 中央の羽根の本数
7. `fullTestBloom` — ピーク時の眩しさ

---

## 6. 変更ファイル

| ファイル | 種別 | 理由 |
|---|---|---|
| `lib/config/vfd_config.dart` | **上書き** | 起動タイムラインと全ラベル定義を追加 |
| `lib/painters/vfd_painter.dart` | **上書き** | 周辺UI全要素と起動分岐を追加 |
| `lib/audio/spectrum_analyzer.dart` | **上書き** | `OpeningSequence` の時間進行を Ticker で駆動 |
| `lib/widgets/spectrum_display.dart` | **上書き** | `opening` を Painter へ受け渡し |
| `lib/screens/vfd_screen.dart` | **上書き** | 起動再生ボタン追加、`sourceLabel` 引数を廃止 |
| `lib/models/opening_sequence.dart` | **新規** | 起動進行モデル |
| その他 | 変更なし | FFT / 音源 / フォント / main は前回のまま |
