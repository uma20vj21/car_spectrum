# 参考UI 分析 → Flutter 実装 対応表

## 0. 前提と限界（先に明示します）

**参考動画そのものは再生・解析できていません。**
本実装の根拠は、提供いただいた**静止画4枚のみ**です。

| 画像 | 状態 | 読み取った内容 |
|---|---|---|
| 1枚目 | アイドル | 全バー消灯。薄い格子のみ。"TUNER" / AUTO / ST 表示 |
| 2枚目 | 音が強く入った瞬間 | ほぼ満振れ。青/赤がブロック状に分かれる |
| 3枚目 | ピーク下降中 | 中程度。"MD-- 02  0:32"。赤のシェブロンが明瞭 |
| 4枚目 | イルミON＋音量変更 | 背景が黒（紫かぶりなし）。"Volume 19"。頂点が塗り三角 |

したがって以下は**画像から確定できていません**。推定値を定数に置いてあるので、
動画を見ながら `lib/config/vfd_config.dart` の該当値を直接編集してください。

- 正確なバンド数（低解像度のため片側8と読んだ）
- Attack / Release の実測値
- ピークホールド時間の実測値
- 起動アニメーション、文字スクロール挙動

---

## 1. 分析結果と実装対応

| # | 要素 | 画像からの読み取り | 定数 | 実装 |
|---|---|---|---|---|
| 1 | 画面構造 | 上段=文字行 / 下段=スペアナ。左右端にウェッジ、中央にDSP列 | `textRowHeightRatio` | `VfdPainter.paint()` |
| 2 | バンド数 | 中央を挟んで左右対称。片側8と判断 | `bandsPerSide = 8` | `_paintSpectrumArea()` |
| 3 | バンド幅 | バーが太く隙間が細い | `barWidthRatio = 0.78` | `_paintBand()` |
| 4 | バンド間隔 | 上記の残り22% | 同上 | 同上 |
| 5 | 段数 | 満振れ時の段数から14 | `segmentsPerBand = 14` | `_paintBand()` |
| 6 | 色 | 青 `#3C7BFF` / 赤 `#FF3A2E`。ブロック状配列 | `bandColorPattern` | 配列で列ごとに指定 |
| 7 | グラデーション | 点灯部の外周が明るく滲む | `glowIntensity` | `MaskFilter.blur` |
| 8 | 発光 | VFD特有のブルーム | `glowBlurRadius = 5.0` | `_glow` Paint |
| 9 | ピーク表示 | 列の頂点が**塗りつぶし三角**（画像4で明瞭） | `filledCap = true` | `isCap` 分岐 |
| 10 | 減衰速度 | 画像3の中間状態から推定 | `releaseSeconds = 0.085` | `_onTick()` |
| 11 | アニメ速度 | 60fps相当 | `targetFps` | `Ticker` |
| 12 | 周波数軸 | 40Hz–16kHz を対数分割 | `logarithmicBands` | `_buildBandEdges()` |
| 13 | dBスケール | -72 〜 -12 dBFS | `minDb` / `maxDb` | `_analyze()` |
| 14 | 背景 | 黒地＋外周の紫アンビエント（画像1-3）。画像4は紫なし | `ambientGlow` | `_paintAmbient()` |
| 15 | その他 | DSP / IN / MD / AUTO / ST の小ラベル、L/Rレベルメーター | — | `_paintTinyLabel()` / `_paintWedge()` |

---

## 2. 特に重要な再現ポイント

### セグメントが矩形ではない

画像2〜4を拡大すると、点灯要素は**四角いバーではなく三角形（シェブロン）**です。
これが「一般的なFlutterスペアナ」との最大の差です。

```dart
// SegmentShape.chevronDown  →  ▽
_scratch.moveTo(r.left,  r.top);
_scratch.lineTo(r.right, r.top);
_scratch.lineTo(r.center.dx, r.bottom);
```

`VfdConfig.segmentShape` を `bar` に変えると比較できます。

### 頂点だけ塗りつぶし

画像4の左側の青い列で明瞭ですが、**各列の最上段だけが solid な三角**で、
その下は輪郭線のみです。この差が「立体的に伸びている」印象を作ります。

### 消灯セグメントが完全には消えない

画像1のアイドル状態でも、うっすら格子が見えます。
`segmentOff = 0x14FFFFFF` で再現しています。完全な黒にすると別物になります。

### アイドル時の完全静止

ノイズフロア判定を入れないと、無音でも微小ノイズでバーがちらつきます。
`noiseFloorDb` 以下で `frame.silent = true` とし、全バンドを0に落としています。

---

## 3. 性能設計

| 課題 | 対策 |
|---|---|
| 毎フレーム rebuild | `CustomPainter(repaint: analyzer)` で **build を経由せず paint だけ実行** |
| 上位Widgetの巻き込み | `RepaintBoundary` で描画レイヤを分離 |
| GC による fps 低下 | `Float32List` / `Paint` / `Path` を使い回し、毎フレームの `new` を排除 |
| 全面 blur が重い | 発光は点灯セグメントのみに限定 |
| 音声チャンクが不定期 | FFT 更新と 60fps エンベロープ更新を `Ticker` で分離 |

---

## 4. 音声処理の流れ

```
PCM (Float64List)
  → リングバッファ (fftSize 分を常時保持)
  → Hann 窓
  → 基数2 FFT
  → 振幅スペクトル
  → 対数バンド集約 (RMS)
  → 入力ゲイン
  → dB 変換
  → 低域傾斜補正
  → 0.0-1.0 正規化           ← ここまで _analyze()
  ─────────────────────────
  → Attack / Release         ← ここから _onTick() 60fps
  → ピークホールド
  → ピーク減衰
  → SpectrumFrame
  → VfdPainter
```

**ランダム値は一切使っていません。** 開発用の `MockAudioSource` も、
乱数でバーを動かすのではなく**時間領域の波形を合成して FFT に通します**。
したがって Mock と実マイクで描画経路は完全に同一です。

---

## 5. マイクを有効化する手順

`pubspec.yaml` に追加:

```yaml
dependencies:
  record: ^5.1.2
```

取得:

```powershell
flutter pub get
```

`lib/screens/vfd_screen.dart` の `_createMicSource()` を差し替え:

```dart
import '../audio/mic_audio_source.dart';

AudioSource _createMicSource() {
  return MicAudioSource(sampleRate: VfdConfig.sampleRate);
}
```

`android/app/src/main/AndroidManifest.xml`:

```xml
<uses-permission android:name="android.permission.RECORD_AUDIO" />
```

---

## 6. 追い込み手順（動画を見ながら）

効く順に並べています。

1. `bandsPerSide` — 列数が合わないと他を詰めても似ません
2. `segmentsPerBand` — 段数
3. `releaseSeconds` — 落ち方。ここが動きの印象の大半を決めます
4. `peakHoldSeconds` / `peakDecaySegmentsPerSecond` — ピークの残り方
5. `bandColorPattern` — 青赤の並び
6. `barWidthRatio` / `segmentHeightRatio` — 密度感
7. `glowBlurRadius` / `glowIntensity` — 滲み量
8. `attackSeconds` — 跳ね上がりの鋭さ
