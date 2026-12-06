import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../models/spectrum_frame.dart';
import 'dot_text.dart';

/// Source, angle, four seats and ATT scales from the DPX-770MD display.
class VfdIndicators {
  VfdIndicators(this.frame, this.light);
  final SpectrumFrame frame;
  final double light;
  static const cyan = Color(0xFF39CFFF), white = Color(0xFFD5FAFF);
  static const green = Color(0xFF48E4B8);
  static const angleRowStep = .013, angleTaper = .0043;
  Color get red => frame.redEnabled ? const Color(0xFFFF6657) : cyan;
  Paint ink(Color color, [double width = 1.3]) => Paint()
    ..color = color.withValues(alpha: light.clamp(0, 1))
    ..style = PaintingStyle.stroke
    ..strokeWidth = width;
  void label(Canvas c, String value, Rect area, Color color) =>
      DotText.cached(value)
          ?.paint(c, area, color.withValues(alpha: light.clamp(0, 1)));

  void paint(Canvas canvas, Size size) {
    final w = size.width, h = size.height;
    Rect box(double x, double y, double dx, double dy) =>
        Rect.fromLTWH(w * x, h * y, w * dx, h * dy);
    void line(double x1, double y1, double x2, double y2, Color color) => canvas
        .drawLine(Offset(w * x1, h * y1), Offset(w * x2, h * y2), ink(color));
    if (!frame.panelControls) {
      label(canvas, 'SRC', box(.022, .335, .051, .026), green);
      line(.02, .370, .091, .370, red);
      canvas.save();
      canvas.translate(w * .046, h * .414);
      canvas.rotate(-.4);
      canvas.drawOval(
        Rect.fromCenter(center: Offset.zero, width: w * .033, height: h * .025),
        ink(white, 1.7),
      );
      canvas.drawOval(
        Rect.fromCenter(center: Offset.zero, width: w * .012, height: h * .009),
        ink(white),
      );
      canvas.restore();
      label(canvas, 'IN', box(.065, .405, .028, .025), red);
      label(canvas, 'SRC', box(.019, .575, .050, .025), green);
      canvas.save();
      canvas.translate(w * .038, h * .655);
      canvas.skew(-.28, 0);
      final c = Rect.fromCenter(
        center: Offset.zero,
        width: w * .036,
        height: h * .100,
      );
      canvas.drawArc(c, .48, math.pi * 1.69, false, ink(cyan, 3));
      canvas.drawArc(
        c.translate(-w * .002, -h * .003),
        .48,
        math.pi * 1.69,
        false,
        ink(green, 1.4),
      );
      canvas.restore();
      line(.017, .728, .067, .728, red);
    }
    label(canvas, 'ANG', box(.012, .700, .067, .037), red);
    for (var i = 0; i < 14; i++) {
      final y = .752 + i * angleRowStep;
      line(.016, y, .077 - i * angleTaper, y, i < 3 ? red : cyan);
    }
    // Source capsules in the upper right of the spectrum plane.
    for (var i = 0; !frame.panelControls && i < 2; i++) {
      canvas.drawRRect(
        RRect.fromRectAndRadius(
          box(.847 + i * .062, .346, .060, .025),
          const Radius.circular(5),
        ),
        ink(red),
      );
    }
    label(canvas, 'POSI', box(.917, .565, .060, .028), red);
    line(.942, .620, .942, .762, cyan);
    line(.886, .690, .978, .690, cyan);
    label(canvas, 'F', box(.883, .638, .021, .025), cyan);
    label(canvas, 'R', box(.883, .706, .021, .025), cyan);
    canvas.drawOval(box(.952, .605, .017, .009), ink(white));
    line(.960, .597, .960, .607, white);
    final active = switch (frame.position) {
      'Front' => [true, true, false, false],
      'Front Left' => [true, false, false, false],
      'Front Right' => [false, true, false, false],
      'Rear' => [false, false, true, true],
      _ => [true, true, true, true],
    };
    for (var i = 0; i < 4; i++) {
      final x = w * (i.isEven ? 0.921 : 0.962), y = h * (i < 2 ? 0.652 : 0.724);
      final sw = w * .019, sh = h * .046;
      if (!active[i]) {
        canvas.drawCircle(
          Offset(x, y + sh * .20),
          sh * .12,
          Paint()..color = red.withValues(alpha: light.clamp(0, 1)),
        );
        continue;
      }
      final stroke = ink(white, 1.1);
      canvas.drawRRect(
        RRect.fromRectAndRadius(
          Rect.fromCenter(
            center: Offset(x, y),
            width: sw * .60,
            height: sh * .65,
          ),
          const Radius.circular(2),
        ),
        stroke,
      );
      for (final side in [-1, 1]) {
        canvas.drawLine(
          Offset(x + side * sw * .46, y - sh * .23),
          Offset(x + side * sw * .46, y + sh * .20),
          stroke,
        );
        canvas.drawLine(
          Offset(x + side * sw * .22, y + sh * .34),
          Offset(x + side * sw * .22, y + sh * .52),
          stroke,
        );
      }
      canvas.drawCircle(
        Offset(x, y - sh * .12),
        sh * .12,
        Paint()..color = red.withValues(alpha: light.clamp(0, 1)),
      );
    }
    if (frame.attenuated) {
      label(canvas, 'ATT', box(.913, .780, .069, .037), red);
    }
    // The slanted edge mirrors ANG's taper at every display aspect ratio.
    const slope = angleTaper / angleRowStep;
    const top = .832, bottom = .946, edge = .982;
    final triangle = Path()
      ..moveTo(w * (edge - slope * (bottom - top)), h * top)
      ..lineTo(w * .982, h * .832)
      ..lineTo(w * edge, h * bottom)
      ..close();
    canvas.drawPath(triangle, ink(green, 1.7));
    for (var i = 0; i < 11; i++) {
      final y = .840 + i * .009;
      line(edge - slope * (bottom - y) + .0015, y, edge - .0015, y, red);
    }
  }
}
