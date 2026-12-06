import 'package:flutter/material.dart';

import '../models/opening_sequence.dart';
import '../models/dolphin.dart';
import '../config/vfd_config.dart';
import '../models/spectrum_frame.dart';
import 'crosslight.dart';
import 'dot_text.dart';
import 'vfd_indicators.dart';

/// DPX-770MD cross-light plane with separate character and phosphor layers.
class VfdPainter extends CustomPainter {
  VfdPainter({
    required this.frame,
    required this.opening,
    required this.topText,
    this.previousTopText = '',
    this.topTextPhase = 1,
    this.timeText = '',
    this.dimmed = false,
    this.noticeText,
    this.topDots,
    this.scrollStart = 0,
    this.scrollAlways = false,
    super.repaint,
  });
  final SpectrumFrame frame;
  final OpeningSequence opening;
  final String topText, previousTopText, timeText;
  final double topTextPhase;
  final bool dimmed;
  final String? noticeText;
  final DotText? topDots;
  final double scrollStart;
  final bool scrollAlways;
  static const blue = Color(0xFF39CFFF), white = Color(0xFFD5FAFF);
  double get light =>
      (0.22 + frame.brightness / 13 * 0.78) * (dimmed ? 0.35 : 1);
  Color phosphor(Color color, [double strength = 1]) =>
      color.withValues(alpha: (light * strength).clamp(0, 1));

  Offset point(Size size, double x, double y) {
    // Lower eight rungs are densely packed, as on the real perspective plane.
    final depth = y <= 1 / 3 ? y * .66 : .22 + (y - 1 / 3) * 1.17;
    final width = size.width * (0.86 - 0.24 * depth);
    return Offset(
      size.width / 2 + (x - 0.5) * width,
      size.height * (0.92 - 0.53 * depth),
    );
  }

  Path cell(Size size, int x, int y) {
    final n = frame.bandCount;
    const rows = VfdConfig.segmentsPerBand;
    final left = x.isEven ? 0.16 : 0.04;
    final right = x.isEven ? 0.96 : 0.84;
    return Path()
      ..moveTo(
        point(size, (x + left) / n, (y + 0.10) / rows).dx,
        point(size, (x + left) / n, (y + 0.10) / rows).dy,
      )
      ..lineTo(
        point(size, (x + right) / n, (y + 0.10) / rows).dx,
        point(size, (x + right) / n, (y + 0.10) / rows).dy,
      )
      ..lineTo(
        point(size, (x + right) / n, (y + 0.69) / rows).dx,
        point(size, (x + right) / n, (y + 0.69) / rows).dy,
      )
      ..lineTo(
        point(size, (x + left) / n, (y + 0.69) / rows).dx,
        point(size, (x + left) / n, (y + 0.69) / rows).dy,
      )
      ..close();
  }

  void glow(Canvas canvas, Path path, Color color) {
    canvas.drawPath(
      path,
      Paint()
        ..color = phosphor(color, 0.22)
        ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 3),
    );
    canvas.drawPath(path, Paint()..color = phosphor(color));
  }

  void text(
    Canvas c,
    String value,
    Rect area,
    Color color, {
    bool dots = false,
    double? fontSize,
    DotText? bitmap,
  }) {
    if (value.isEmpty) return;
    if (dots) {
      (bitmap ?? DotText.cached(value))?.paint(c, area, phosphor(color));
    } else {
      final p = TextPainter(
        text: TextSpan(
          text: value,
          style: TextStyle(
            fontFamily: 'Meiryo',
            fontSize: fontSize ?? area.height * 0.7,
            color: phosphor(color),
          ),
        ),
        textDirection: TextDirection.ltr,
        maxLines: 1,
        ellipsis: '…',
      )..layout(maxWidth: area.width);
      p.paint(
        c,
        Offset(area.center.dx - p.width / 2, area.center.dy - p.height / 2),
      );
      p.dispose();
    }
  }

  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width, h = size.height;
    final glass = RRect.fromRectAndRadius(
      Offset.zero & size,
      const Radius.circular(16),
    );
    canvas.drawRRect(glass, Paint()..color = const Color(0xFF0C0918));
    canvas.drawRRect(
      glass,
      Paint()
        ..shader = const RadialGradient(
          colors: [Color(0xFF302147), Color(0xFF080B15)],
          radius: 0.9,
        ).createShader(Offset.zero & size),
    );
    if (opening.isBlackout) return;
    final boot = opening.isActive;
    final masks = Crosslight(frame);
    for (var x = 0; x < frame.bandCount; x++) {
      for (var y = 0; y < VfdConfig.segmentsPerBand; y++) {
        final shape = cell(size, x, y);
        canvas.drawPath(shape, Paint()..color = const Color(0xFF252538));
        final isBlue = boot
            ? y / VfdConfig.segmentsPerBand < opening.columnLevel(x)
            : masks.lit(frame.pattern(false), x, y, false);
        final isWhite = boot
            ? opening.isFullTest
            : masks.lit(frame.pattern(true), x, y, true);
        if (isBlue) glow(canvas, shape, blue);
        if (isWhite) glow(canvas, shape, white);
      }
    }
    VfdIndicators(frame, light).paint(canvas, size);
    text(
      canvas,
      frame.sourceLabel,
      Rect.fromLTWH(w * 0.25, h * 0.025, w * 0.50, h * 0.04),
      white,
      dots: true,
    );
    // Workbook's red character window: title/dolphin left, clock right.
    // Everything remains inside it at every supported window size.
    final strip = Rect.fromLTWH(w * .20, h * .085, w * .61, h * .15);
    final showTime = !boot && noticeText == null && timeText.isNotEmpty;
    final titleWidth = strip.width - (showTime ? w * .21 : 0);
    final titleArea = Rect.fromCenter(
      center: Offset(strip.left + titleWidth / 2, strip.center.dy),
      width: titleWidth,
      height: h * .085,
    );
    canvas.save();
    canvas.clipRect(strip);
    if (!boot && noticeText == null && frame.showDolphin) {
      final area = Rect.fromLTWH(
        strip.left,
        strip.top,
        titleWidth,
        strip.height,
      );
      final dx = area.width / Dolphin.columns, dy = area.height / Dolphin.rows;
      for (var x = 0; x < Dolphin.columns; x++) {
        for (var y = 0; y < Dolphin.rows; y++) {
          final water = frame.dolphin.water(x, y);
          if (water || frame.dolphin.lit(x, y) || frame.dolphin.splash(x, y)) {
            canvas.drawRect(
              Rect.fromLTWH(
                area.left + x * dx,
                area.top + y * dy,
                dx * 0.75,
                dy * 0.78,
              ),
              Paint()..color = phosphor(water ? blue : white),
            );
          }
        }
      }
    } else {
      (boot ? DotText.cached(VfdConfig.bootText) : topDots)?.marquee(
        canvas,
        titleArea,
        phosphor(white),
        seconds: frame.animTime - scrollStart,
        always: !boot && noticeText == null && scrollAlways,
      );
    }
    if (showTime) {
      text(
        canvas,
        timeText,
        Rect.fromCenter(
          center: Offset(strip.right - w * .095, strip.center.dy),
          width: w * .19,
          height: h * .045,
        ),
        blue,
        dots: true,
      );
    }
    canvas.restore();
    final accent = frame.redEnabled ? const Color(0xFFFF7966) : blue;
    text(
      canvas,
      '${frame.fileSource ? 'FILE' : frame.inputLabel}   ${frame.dspEnabled ? 'DSP' : 'DIRECT'}   ${frame.eqMode.isFlat ? 'FLAT' : 'EQ'}',
      Rect.fromLTWH(w * 0.19, h * 0.33, w * 0.62, h * 0.026),
      accent,
      dots: true,
    );
    const frequencies = [
      '60',
      '120',
      '250',
      '500',
      '1k',
      '2k',
      '4k',
      '8k',
      '16k',
    ];
    final rule = Paint()
      ..color = phosphor(blue)
      ..strokeWidth = 1.4;
    for (var i = 0; i < frequencies.length; i++) {
      final center = point(size, (i * 2 + 1) / frame.bandCount, 0).dx;
      final left = point(size, i * 2 / frame.bandCount, 0).dx;
      final right = point(size, (i * 2 + 2) / frame.bandCount, 0).dx;
      final halfLabel = w * (frequencies[i].length > 2 ? .019 : .014);
      final y = h * .956;
      canvas.drawLine(
        Offset(left + w * .002, y),
        Offset(center - halfLabel - w * .003, y),
        rule,
      );
      canvas.drawLine(
        Offset(center + halfLabel + w * .003, y),
        Offset(right - w * .002, y),
        rule,
      );
      text(
        canvas,
        frequencies[i],
        Rect.fromCenter(
          center: Offset(center, y),
          width: halfLabel * 2,
          height: h * .027,
        ),
        blue,
        dots: true,
      );
    }
    canvas.drawRRect(
      glass,
      Paint()
        ..color = const Color(0xFF2F414F)
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1,
    );
  }

  @override
  bool shouldRepaint(covariant VfdPainter old) => true;
}
