import 'dart:math' as math;

import '../config/vfd_config.dart';
import '../models/spectrum_frame.dart';

/// B-1..6 / WH-1..5 reconstructed from manual pp.40-41 and video 1:02-1:20.
/// Shapes and timing are visual approximations; all light requires audio energy.
class Crosslight {
  Crosslight(this.frame);
  final SpectrumFrame frame;
  static const rows = VfdConfig.segmentsPerBand;
  late final double power = frame.levels.reduce(math.max);
  late final double recent = frame.history
      .take(8)
      .fold(power, (value, bank) => math.max(value, bank.reduce(math.max)));

  bool lit(int pattern, int x, int y, bool white) {
    if (pattern < 0 || pattern >= (white ? 5 : 6)) return false;
    if (x < 0 || x >= frame.bandCount || y < 0 || y >= rows) return false;
    final group = x ~/ 2, index = group * 2;
    final groups = frame.bandCount ~/ 2;
    final level = frame.levels[index], peak = frame.peaks[index];
    final row = (y + 0.5) / rows;
    final distance = (group - (groups - 1) / 2).abs();
    final bar = level > 0.008 && row <= level * 0.88;
    final foot = level > 0.008 && row <= level * 0.36;
    final capRow = (peak * (rows - 2)).floor().clamp(0, rows - 2);
    final cap = peak > 0.008 && y >= capRow && y <= capRow + 1;
    switch (pattern) {
      case 0: // Cross Wave: broad crossing blue ribbons, white bars/peak line.
        if (white) return bar || (peak > 0.008 && y == capRow);
        if (recent <= 0.008) return false;
        final phase = frame.animTime * 2.2;
        final first = 0.66 + 0.24 * math.sin(group * 0.85 - phase);
        final second = 0.59 + 0.24 * math.sin(group * 0.85 + phase + 2.1);
        final thickness = 0.075 + recent * 0.10;
        return (row - first).abs() < thickness ||
            (row - second).abs() < thickness * 0.65;
      case 1: // Blue Curtain: a wide travelling sheet and white falling blocks.
        if (white) {
          final star = frame.starLevels[index];
          return foot ||
              (star > 0.008 && row <= star && row >= star - 4 / rows);
        }
        if (recent <= 0.008) return false;
        final center =
            (groups - 1) * (0.5 + 0.70 * math.sin(frame.animTime * 1.4));
        final across = group - center;
        if (across.abs() > 2.8) return false;
        final raisedEdge = across.abs() > 1.8;
        final top = raisedEdge ? 1.0 : 0.79;
        final bottom = raisedEdge ? 0.49 : 0.17;
        return row >= bottom && row <= top;
      case 2: // Peak Hold: paired white columns, a two-row blue retained cap.
        return white ? bar : cap;
      case 3: // Boomerang: a tiered white mound and travelling blue clusters.
        if (white) {
          if (power <= 0.008) return false;
          if (row < math.min(0.25, power * 0.65)) return true;
          for (var tier = 0; tier < 3; tier++) {
            final height = (0.38 + tier * 0.17) * math.min(1.0, power * 1.8);
            if (distance <= 3 - tier && (row - height).abs() < 1.0 / rows) {
              return true;
            }
          }
          return false;
        }
        for (var source = 0; source < groups; source += 3) {
          final flight = frame.missiles[source * 2];
          if (flight <= 0 || flight > 1.2) continue;
          final progress = flight / 1.2;
          final travel = source + progress * (groups - 1);
          final folded = travel % ((groups - 1) * 2);
          final center = folded < groups - 1
              ? folded
              : (groups - 1) * 2 - folded;
          final height = 0.24 + 0.65 * math.sin(progress * math.pi);
          if ((group - center).abs() < 1.3 &&
              (row - height).abs() < 1.5 / rows) {
            return true;
          }
        }
        return false;
      case 4: // Plasma: squared blue rim and floating short white columns.
        if (white) {
          if (level <= 0.008) return false;
          final top = math.max(0.08, level * 0.8);
          return row <= top && row >= math.max(0.0, top - 0.24);
        }
        if (recent <= 0.008) return false;
        if (y >= rows - 2) return true;
        // The real display has a horizontal top, stepped sides and an uneven
        // lower contour. A smooth oval hides all three characteristic features.
        final edge = math.min(group, groups - 1 - group);
        if (edge == 0) return row >= 0.76;
        if (edge == 1) return row >= 0.49;
        final contour = 0.36 + frame.history[3][index] * 0.34;
        return (row - contour).abs() < 1.0 / rows;
      case 5: // B-6: full blue spectrum, available in the custom pair.
        return bar;
      default:
        return false;
    }
  }
}
