import 'package:flutter/material.dart';

/// ============================================================================
/// VfdConfig ― 調整パラメータの唯一の置き場所
/// ============================================================================
///
/// 【F1】〜【F12】= 起動アニメーションのコマ送り画像
/// 【R1】= 実機エンブレム拡大         【R2】= 修正前の自作エンブレム
/// 【R3】= 修正前の自作全体UI         【R4】= 実機の全体UI
/// ============================================================================
class VfdConfig {
  const VfdConfig._();

  // ==========================================================================
  // 1. バンド構成
  // ==========================================================================

  static const int bandsPerSide = 9;
  static int get bandCount => bandsPerSide * 2;

  /// DPX-770MD perspective grid; row count is a visual approximation.
  static const int segmentsPerBand = 24;
  static const int cyanSegmentsPerBand = 8;
  static const int redSegmentsPerBand = 6;

  /// 列の傾き(シアー)。【実機】左右対称のハの字型（左+0.20, 右-0.20）
  static const double columnSkewRatio = 0.20;

  /// セグメントのスライスの傾斜比率（バー幅に対する高低差）
  static const double sliceSlantRatio = 0.38;

  /// セグメント間の垂直ギャップ [px]
  static const double segmentGap = 1.2;

  // ==========================================================================
  // 2. FFT / 周波数軸
  // ==========================================================================

  static const int fftSize = 2048;
  static const int sampleRate = 44100;
  static const double minFrequency = 40.0;
  static const double maxFrequency = 16000.0;
  static const bool logarithmicBands = true;

  // ==========================================================================
  // 3. レベル / dBスケール
  // ==========================================================================

  static const double inputGain = 1.8;
  static const double minDb = -72.0;
  static const double maxDb = -12.0;
  static const double noiseFloorDb = -68.0;
  static const double lowFrequencyTilt = 0.35;

  // ==========================================================================
  // 4. 時定数
  // ==========================================================================

  static const double attackSeconds = 0.012;
  static const double releaseSeconds = 0.085;
  static const double peakHoldSeconds = 0.55;
  static const double peakDecaySegmentsPerSecond = 11.0;
  static const int targetFps = 60;

  // ==========================================================================
  // 5. 起動アニメーション タイムライン [秒]
  // ==========================================================================

  static const double tScatterStart = 0.00;
  static const double tScatterEnd = 0.30;
  static const double tResolveStart = 0.30;
  static const double tResolveEnd = 0.60;
  static const double tSeedStart = 0.04;
  static const double tSeedEnd = 0.22;
  static const double tEmblemStart = 0.18;
  static const double tEmblemEnd = 0.65;
  static const double tWedgeStart = 0.25;
  static const double tWedgeEnd = 0.65;
  static const double tCornerLeftStart = 0.30;
  static const double tCornerLeftEnd = 0.70;
  static const double tCornerRightStart = 0.30;
  static const double tCornerRightEnd = 0.70;
  static const double tRailLeftStart = 0.40;
  static const double tRailLeftEnd = 0.80;
  static const double tRailRightStart = 0.40;
  static const double tRailRightEnd = 0.80;
  static const double tBottomLabelStart = 0.40;
  static const double tBottomLabelEnd = 0.80;
  static const double tColumnStart = 0.35;
  static const double tColumnEnd = 0.85;
  static const double columnFillSeconds = 0.32;
  static const double tFullTestStart = 0.85;
  static const double tFullTestEnd = 2.05;
  static const double tBlackoutStart = 2.05;
  static const double tBlackoutEnd = 2.32;
  static const double openingDuration = 2.35;

  static const String bootText = 'welcome';
  static const int dotMatrixColumns = 12;
  static const double dotMatrixSlant = 0.22;
  static const bool playOpening = true;

  // ==========================================================================
  // 6. 配色
  // ==========================================================================

  static const Color background = Color(0xFF04040A);
  static const Color ambientGlow = Color(0xFF2A3CA0);

  static const Color blueOn = Color(0xFF29C5FF);
  static const Color blueBright = Color(0xFFBDEBFF);
  static const Color redOn = Color(0xFFFF3A2E);
  static const Color redBright = Color(0xFFFFC2A0);

  static const Color segmentOff = Color(0x14FFFFFF);
  static const Color segmentOffCyan = Color(0x1229C5FF);
  static const Color segmentOffRed = Color(0x12FF3A2E);
  static const Color textColor = Color(0xFFBFE8FF);
  static const Color labelBlue = Color(0xFF5FD6FF);
  static const Color labelRed = Color(0xFFFF4A2A);

  // ==========================================================================
  // 7. ジオメトリ
  // ==========================================================================
  //
  // 【R3の不具合】上段テキストが右上コーナーに突っ込んで重なっていた。
  // → コーナー幅を確保し、中央テキストは残り幅に収まるよう自動縮小する。

  static const double topStripHeightRatio = 0.22;

  /// 左右コーナーブロックの幅割合。【R4】実機レイアウトに合わせてAUTO .1.2等の欠けを防止
  static const double cornerBlockWidthRatio = 0.140;

  /// コーナーと中央テキストの間に必ず空ける余白(全体幅比)
  static const double topStripGapRatio = 0.012;

  static const double sideRailWidthRatio = 0.082;

  /// 中央パネル幅。【R4】実機はかなり細い
  static const double centerPanelWidthRatio = 0.16;

  static const double barWidthRatio = 0.72;
  static const double segmentHeightRatio = 0.80;
  static const double segmentStrokeWidth = 1.2;

  static const EdgeInsets displayPadding = EdgeInsets.symmetric(
    horizontal: 8,
    vertical: 6,
  );

  static const double panelCornerRadius = 5.0;

  // ==========================================================================
  // 8. 発光
  // ==========================================================================

  static const double glowBlurRadius = 4.0;
  static const double glowIntensity = 0.92;
  static const bool filledCap = true;
  static const double dimmedBrightness = 0.62;
  static const double fullTestBloom = 1.38;

  /// 文字のドット行を縦方向にずらすときの傾き量(1行あたり dot 倍率)。
  /// 左系ラベルは +, 右系ラベルは - で中央へ向かって下がる。
  static const double labelInwardTilt = 0.075;

  // ==========================================================================
  // 9. セグメント形状
  // ==========================================================================
  //
  // 【R4】実機の三角は単純な▽ではなく、左右が内側へ折り込まれた形状。
  // 外形の▽の中にもう一段内側の稜線が入り、折り紙のように見える。

  static const SegmentShape segmentShape = SegmentShape.spiral;

  /// 折り込みの深さ(0=単純な▽、1=深く折る)
  static const double foldDepth = 0.52;

  /// 内側稜線を描くか
  static const bool drawFoldCrease = true;

  // ==========================================================================
  // 10. 中央エンブレム
  // ==========================================================================
  //
  // 【R2の不具合】直線スポークの放射状(蜘蛛の巣)になっていた。
  // 【R1の実機】各アームが外側へ弓なりに反り、風車/花のような形。
  //             ビーズは丸ではなく進行方向に伸びたカプセル。
  //             中心に大きな輝点は無く、線が交差しているだけ。

  /// アームの本数(片側)。実機は交差して X を作る本数。
  static const int emblemArms = 4;

  /// 1アームあたりのビーズ数
  static const int emblemBeads = 8;

  /// アームの反り量。0=直線、0.4程度で実機に近い弓なり
  static const double emblemBow = 0.38;

  /// ビーズの縦横比(1.0=円、2.2でカプセル)
  static const double emblemBeadAspect = 2.2;

  /// 中心の空きの割合(ここから内側にはビーズを置かない)
  static const double emblemInnerHole = 0.18;

  /// 中心に輝点を描くか。【R1】実機には無い
  static const bool emblemCenterDot = false;

  /// 回転速度 [回転/秒]
  static const double emblemSpinHz = 0.05;

  /// 上下の赤い弧の反り量
  static const double emblemArcBow = 0.55;

  // ==========================================================================
  // 11. 固定ラベル定義
  // ==========================================================================

  static const List<String> cornerLeftLabels = ['FNC', 'LOUD', 'ATT'];
  static const List<String> cornerRightLabels = ['AUTO', 'CHANGER', 'ST'];
  static const String discNumbers = '.1.2';
  static const List<String> railRightLabels = ['M.RDM', 'D.SCN', 'D.REP'];

  /// 中央下ソース表示。【実機】MC (ITCではない)
  static const List<String> sourceLeftLabels = ['B.S', 'MC', 'CD', 'MD'];
  static const List<String> sourceRightLabels = ['MTL', 'B.NR', 'TAP', 'TUN'];

  /// 左右ソース列の間隔(中央パネル幅に対する比)
  static const double sourceColumnGapRatio = 0.18;

  static const int discIconCount = 3;

  // ==========================================================================
  // 12. 動作モード
  // ==========================================================================
}

enum SegmentShape {
  chevronDown,
  chevronUp,
  bar,
  foldedChevron,
  kenwood,
  spiral,
}
