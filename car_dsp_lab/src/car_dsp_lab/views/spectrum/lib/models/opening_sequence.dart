import 'dart:math' as math;

import '../config/vfd_config.dart';

/// ============================================================================
/// OpeningSequence ― 起動アニメーションの進行状態
/// ============================================================================
///
/// 「今この瞬間、どの要素がどれだけ出ているか」だけを計算する純粋なモデル。
/// **描画も音声も知らない。**
/// ============================================================================
class OpeningSequence {
  OpeningSequence() {
    _buildScatterTable();
  }

  double elapsed = 0.0;

  bool get isActive =>
      VfdConfig.playOpening && elapsed < VfdConfig.openingDuration;

  bool get isFinished =>
      !VfdConfig.playOpening || elapsed >= VfdConfig.openingDuration;

  double _seg(double start, double end, {double ease = 2.0}) {
    if (elapsed <= start) return 0.0;
    if (elapsed >= end) return 1.0;
    final t = (elapsed - start) / (end - start);
    return 1.0 - math.pow(1.0 - t, ease).toDouble();
  }

  double get scatterAmount {
    if (elapsed < VfdConfig.tScatterStart) return 0.0;
    if (elapsed < VfdConfig.tScatterEnd) return 1.0;
    return 1.0 - _seg(VfdConfig.tResolveStart, VfdConfig.tResolveEnd);
  }

  bool get isBlackout =>
      isActive &&
      elapsed >= VfdConfig.tBlackoutStart &&
      elapsed < VfdConfig.tBlackoutEnd;

  double get topRow => isBlackout
      ? 0.0
      : _seg(VfdConfig.tScatterStart, VfdConfig.tScatterEnd + 0.1);
  double get seed =>
      isBlackout ? 0.0 : _seg(VfdConfig.tSeedStart, VfdConfig.tSeedEnd);
  double get emblem =>
      isBlackout ? 0.0 : _seg(VfdConfig.tEmblemStart, VfdConfig.tEmblemEnd);
  double get wedges =>
      isBlackout ? 0.0 : _seg(VfdConfig.tWedgeStart, VfdConfig.tWedgeEnd);
  double get cornerLeft => isBlackout
      ? 0.0
      : _seg(VfdConfig.tCornerLeftStart, VfdConfig.tCornerLeftEnd);
  double get cornerRight => isBlackout
      ? 0.0
      : _seg(VfdConfig.tCornerRightStart, VfdConfig.tCornerRightEnd);
  double get railLeft =>
      isBlackout ? 0.0 : _seg(VfdConfig.tRailLeftStart, VfdConfig.tRailLeftEnd);
  double get railRight => isBlackout
      ? 0.0
      : _seg(VfdConfig.tRailRightStart, VfdConfig.tRailRightEnd);
  double get bottomLabels => isBlackout
      ? 0.0
      : _seg(VfdConfig.tBottomLabelStart, VfdConfig.tBottomLabelEnd);

  bool get isFullTest =>
      elapsed >= VfdConfig.tFullTestStart && elapsed < VfdConfig.tFullTestEnd;

  double get fullTest {
    if (isBlackout) return 0.0;
    if (elapsed < VfdConfig.tFullTestStart) return 0.0;
    if (elapsed < VfdConfig.tFullTestEnd) return 1.0;
    return 0.0;
  }

  bool get bothColorLayers => isFullTest;

  double get globalBrightness {
    if (!isActive) return 1.0;
    if (isBlackout) return 0.0;
    if (isFullTest) return VfdConfig.fullTestBloom;
    return 0.70 + 0.30 * _seg(0.0, VfdConfig.tFullTestStart);
  }

  /// スペアナ列: 中央 → 外側へ順次立ち上がる
  double columnLevel(int bandIndex) {
    if (isBlackout) return 0.0;
    if (isFullTest) return 1.0;

    final half = VfdConfig.bandsPerSide;
    final int dist;
    if (bandIndex < half) {
      dist = half - 1 - bandIndex;
    } else {
      dist = bandIndex - half;
    }
    final ratio = half > 1 ? dist / (half - 1) : 0.0;

    final span = VfdConfig.tColumnEnd - VfdConfig.tColumnStart;
    final stagger = span - VfdConfig.columnFillSeconds;
    final start = VfdConfig.tColumnStart + stagger * ratio;
    return _seg(start, start + VfdConfig.columnFillSeconds, ease: 1.6);
  }

  // --- 散ドットテーブル(毎フレーム乱数を引くとチラつくため固定) ---
  late final List<int> _scatterCols;
  late final List<int> _scatterRows;
  late final List<double> _arrival;

  static const int _scatterDots = 220;

  void _buildScatterTable() {
    final rng = math.Random(20260925);
    _scatterCols = List<int>.generate(_scatterDots, (_) => rng.nextInt(96));
    _scatterRows = List<int>.generate(_scatterDots, (_) => rng.nextInt(7));
    _arrival = List<double>.generate(_scatterDots, (_) => rng.nextDouble());
  }

  int get scatterDotCount => _scatterDots;
  int scatterCol(int i) => _scatterCols[i];
  int scatterRow(int i) => _scatterRows[i];

  double _hash01(num n) {
    final x = math.sin(n * 127.1 + 311.7) * 43758.5453123;
    return x - x.floorToDouble();
  }

  double _noise1D(double x) {
    final i = x.floor();
    final f = x - i;
    final a = _hash01(i);
    final b = _hash01(i + 1);
    final u = f * f * (3.0 - 2.0 * f);
    return a + (b - a) * u;
  }

  double _burstEnvelope() {
    final e = (elapsed / 0.32).clamp(0.0, 1.0);
    return math.exp(-3.5 * e) * (0.65 + 0.35 * math.sin(elapsed * 42.0).abs());
  }

  double scatterJitter(int i) =>
      _noise1D(i * 0.173 + elapsed * 9.5).clamp(0.0, 1.0);

  bool scatterVisible(int i) {
    final s = scatterAmount;
    if (s >= 1.0) return true;
    final n = _noise1D(i * 0.173 + elapsed * 9.5) - 0.5;
    final threshold = (s + n * 0.28 + _burstEnvelope() * 0.22).clamp(0.0, 1.0);
    return _arrival[i] < threshold;
  }

  bool glyphVisible(int seedIndex) {
    final p = 1.0 - scatterAmount;
    final n = _noise1D(seedIndex * 0.11 + elapsed * 6.7) - 0.5;
    final gate = (p + n * 0.18).clamp(0.0, 1.0);
    return _hash01(seedIndex * 977) < gate;
  }

  void reset() => elapsed = 0.0;
}
