import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/painting.dart';

import 'dot_matrix_font.dart';

/// ASCII uses the authored 5x7 font. Other scripts are sampled once into dots
/// from the installed Japanese font; no font rasterization happens per frame.
class DotText {
  DotText(this.columns, this.rows, this.cells);
  final int columns, rows;
  final Uint8List cells;
  static final _cache = <String, DotText>{};
  static final _pending = <String, Future<DotText>>{};

  static DotText? cached(String value) {
    final existing = _cache.remove(value);
    if (existing != null) {
      _cache[value] = existing;
      return existing;
    }
    final letters = value.runes.map(String.fromCharCode).toList();
    if (!letters.every(DotMatrixFont.contains)) {
      return null;
    }
    final width = math.max(0, letters.length * 6 - 1);
    final data = Uint8List(width * 7);
    for (var i = 0; i < letters.length; i++) {
      for (var y = 0; y < 7; y++) {
        for (var x = 0; x < 5; x++) {
          if (DotMatrixFont.isLit(letters[i], x, y)) {
            data[y * width + i * 6 + x] = 1;
          }
        }
      }
    }
    return _remember(value, DotText(width, 7, data));
  }

  static DotText _remember(String value, DotText dots) {
    _cache[value] = dots;
    while (_cache.length > 32) {
      _cache.remove(_cache.keys.first);
    }
    return dots;
  }

  static Future<DotText> prepare(String value) {
    final ready = cached(value);
    if (ready != null) {
      return Future.value(ready);
    }
    return _pending.putIfAbsent(
      value,
      () => _raster(value)
          .then((dots) => _remember(value, dots))
          .whenComplete(() {
            _pending.remove(value);
          }),
    );
  }

  static final _glyphs = <String, DotText>{};

  static Future<DotText> _raster(String value) async {
    final glyphs = <DotText>[];
    for (final rune in value.runes) {
      final char = String.fromCharCode(rune);
      final known = cached(char) ?? _glyphs[char];
      final glyph = known ?? await _rasterGlyph(char);
      if (known == null) {
        _glyphs[char] = glyph;
        if (_glyphs.length > 512) _glyphs.remove(_glyphs.keys.first);
      }
      glyphs.add(glyph);
    }
    // Japanese needs a full 16x16 cell. Keep the authored Latin glyphs as
    // double-size dots rather than turning the whole line into a smooth font.
    int advance(DotText glyph) =>
        (glyph.rows == 7 ? glyph.columns * 2 : glyph.columns) + 2;
    final width = math.max(
      0,
      glyphs.fold<int>(0, (sum, glyph) => sum + advance(glyph)) - 2,
    );
    final data = Uint8List(width * 16);
    var offset = 0;
    for (final glyph in glyphs) {
      final scale = glyph.rows == 7 ? 2 : 1;
      for (var y = 0; y < glyph.rows; y++) {
        for (var x = 0; x < glyph.columns; x++) {
          if (glyph.cells[y * glyph.columns + x] != 0) {
            data[(y * scale + (scale == 2 ? 1 : 0)) * width +
                    offset +
                    x * scale] =
                scale;
          }
        }
      }
      offset += advance(glyph);
    }
    return DotText(width, 16, data);
  }

  static Future<DotText> _rasterGlyph(String value) async {
    final painter = TextPainter(
      text: TextSpan(
        text: value,
        style: const TextStyle(
          fontFamily: 'MS Gothic',
          fontFamilyFallback: ['Meiryo'],
          fontSize: 16,
          height: 1,
          color: Color(0xFFFFFFFF),
        ),
      ),
      textDirection: TextDirection.ltr,
      maxLines: 1,
    )..layout();
    const width = 16, height = 16;
    final recorder = ui.PictureRecorder();
    // Sample at the font's native pixel size. Do not collapse multiple strokes
    // into a coarse cell or stretch punctuation to its ink bounding box.
    painter.paint(
      Canvas(recorder),
      Offset((width - painter.width) / 2, (height - painter.height) / 2),
    );
    final picture = recorder.endRecording();
    ui.Image? image;
    try {
      image = await picture.toImage(width, height);
      final bytes = (await image.toByteData(
        format: ui.ImageByteFormat.rawRgba,
      ))!;
      final cells = Uint8List(width * height);
      for (var y = 0; y < height; y++) {
        for (var x = 0; x < width; x++) {
          cells[y * width + x] = bytes.getUint8((y * width + x) * 4 + 3) >= 112
              ? 1
              : 0;
        }
      }
      return DotText(width, height, cells);
    } finally {
      image?.dispose();
      picture.dispose();
      painter.dispose();
    }
  }

  void paint(Canvas canvas, Rect area, Color color) {
    if (columns == 0 || rows == 0) {
      return;
    }
    final pitch = math.min(
      area.height / (rows + 1),
      area.width / (columns + 1),
    );
    final dot = pitch * 0.76;
    var minX = columns.toDouble(),
        minY = rows.toDouble(),
        maxX = 0.0,
        maxY = 0.0;
    for (var y = 0; y < rows; y++) {
      for (var x = 0; x < columns; x++) {
        final cell = cells[y * columns + x];
        if (cell == 0) continue;
        minX = math.min(minX, x.toDouble());
        minY = math.min(minY, y.toDouble());
        maxX = math.max(maxX, x + .76 * cell);
        maxY = math.max(maxY, y + .76 * cell);
      }
    }
    final left = area.center.dx - (minX + maxX) * pitch / 2;
    final top = area.center.dy - (minY + maxY) * pitch / 2;
    final paint = Paint()..color = color;
    for (var y = 0; y < rows; y++) {
      for (var x = 0; x < columns; x++) {
        if (cells[y * columns + x] != 0) {
          canvas.drawRect(
            Rect.fromLTWH(
              left + x * pitch,
              top + y * pitch,
              dot * cells[y * columns + x],
              dot * cells[y * columns + x],
            ),
            paint,
          );
        }
      }
    }
  }

  /// Fixed dot pitch, clipped strip, optional character-column scrolling.
  void marquee(
    Canvas canvas,
    Rect area,
    Color color, {
    required double seconds,
    bool always = false,
  }) {
    if (columns == 0) return;
    final pitch = area.height / (rows + 1);
    final width = columns * pitch;
    final scrolling = always || width > area.width;
    final gap = math.max(8.0 * pitch, area.width * .25);
    final distance = scrolling
        ? ((math.max(0, seconds - 1) * 9 * (rows == 7 ? 1 : 2)).floor() *
                  pitch) %
              (width + gap)
        : 0.0;
    final start = scrolling ? area.left - distance : area.center.dx - width / 2;
    final dot = pitch * .76;
    final top = area.center.dy - ((rows - 1) * pitch + dot) / 2;
    canvas.save();
    canvas.clipRect(area);
    final ink = Paint()..color = color;
    for (final shift in [0.0, if (scrolling) width + gap]) {
      for (var x = 0; x < columns; x++) {
        final dx = start + shift + x * pitch;
        if (dx + dot * 2 < area.left || dx > area.right) continue;
        for (var y = 0; y < rows; y++) {
          if (cells[y * columns + x] != 0) {
            final size = dot * cells[y * columns + x];
            canvas.drawRect(
              Rect.fromLTWH(dx, top + y * pitch, size, size),
              ink,
            );
          }
        }
      }
    }
    canvas.restore();
  }
}
