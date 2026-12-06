import 'dart:math' as math;

enum DolphinMotion { skim, hop, jump }

/// Continuous character clock: a fresh underwater wait/trajectory per pass.
/// Water entries/short breaches follow the DPX-770 demo. Its unpublished
/// animation sequence is approximated, with no fixed repeating timeline.
class Dolphin {
  Dolphin({math.Random? random}) : _random = random ?? math.Random() {
    _choose();
  }
  static const columns = 96, rows = 16, waterline = 13;
  static const sprite = [
    '..........##..............',
    '.........###..............',
    '......###########.........',
    '.....###############......',
    '....############.######...',
    '...#####################..',
    '...#################......',
    '..#####..########.........',
    '.#####.....####...........',
    '###.........###...........',
    '.##..........##...........',
  ];
  final math.Random _random;
  final List<({double at, double x, double strength})> _bursts = [];
  double time = 0, age = 0, duration = 0, wait = 0;
  double startX = 0, endX = 0, height = 0;
  DolphinMotion motion = DolphinMotion.hop;
  int direction = 1, sequence = 0;
  bool _entered = false;
  double _cx = 0, _cy = 20, _cos = 1, _sin = 0;
  bool get visible => age < duration;
  double _range(double low, double high) =>
      low + _random.nextDouble() * (high - low);

  void _choose() {
    final choices = DolphinMotion.values
        .where((m) => sequence == 0 || m != motion)
        .toList();
    motion = choices[_random.nextInt(choices.length)];
    direction = _random.nextBool() ? 1 : -1;
    duration = switch (motion) {
      DolphinMotion.skim => _range(1.8, 3.0),
      DolphinMotion.hop => _range(1.0, 1.7),
      DolphinMotion.jump => _range(1.5, 2.5),
    };
    height = switch (motion) {
      DolphinMotion.skim => _range(3.8, 5.5),
      DolphinMotion.hop => _range(7, 10),
      DolphinMotion.jump => _range(12, 14),
    };
    final distance = motion == DolphinMotion.skim
        ? _range(42, 68)
        : _range(20, 52);
    final left = _range(12, 84 - distance);
    startX = direction == 1 ? left : left + distance;
    endX = startX + direction * distance;
    wait = _range(1.3, 3.8);
    age = 0;
    _entered = false;
    sequence++;
    _bursts.add((at: time, x: startX, strength: 0.45));
    _pose();
  }

  void advance(double dt) {
    if (!dt.isFinite || dt <= 0) return;
    while (dt > 0) {
      final step = math.min(dt, duration + wait - age);
      time += step;
      age += step;
      dt -= step;
      if (!_entered && age >= duration * 0.88) {
        _entered = true;
        _bursts.add((
          at: time - (age - duration * 0.88),
          x: startX + (endX - startX) * 0.88,
          strength: height / 14,
        ));
      }
      if (age >= duration + wait - 1e-9) _choose();
    }
    _bursts.removeWhere((b) => time - b.at > 1.2);
    _pose();
  }

  void _pose() {
    final phase = (age / duration).clamp(0.0, 1.0);
    _cx = startX + (endX - startX) * phase;
    _cy = 18 - math.sin(phase * math.pi) * height;
    final angle = motion == DolphinMotion.skim ? 0.0 : (phase - 0.5) * 1.4;
    _cos = math.cos(angle);
    _sin = math.sin(angle);
  }

  bool water(int x, int y) {
    for (final b in _bursts) {
      final elapsed = time - b.at;
      if (elapsed >= 0 &&
          elapsed < 1.2 &&
          y == waterline + (elapsed > 0.5 ? 1 : 0) &&
          ((x - b.x).abs() - elapsed * 15).abs() <= 1) {
        return true;
      }
    }
    return y == waterline && (x + (time * 3).floor()) % 8 < 5;
  }

  bool splash(int x, int y) {
    if (y >= waterline) return false;
    for (final b in _bursts) {
      final elapsed = time - b.at;
      if (elapsed < 0 || elapsed > 1.2) continue;
      for (final velocity in [-14, -8, -3, 3, 8, 14]) {
        final px = (b.x + velocity * elapsed).round();
        final speed = (27 - velocity.abs() * 0.5) * b.strength;
        final py = (waterline - speed * elapsed + 22 * elapsed * elapsed)
            .round();
        if (x == px && (y - py).abs() <= 1) return true;
      }
    }
    return false;
  }

  bool lit(int x, int y) {
    if (!visible || y >= waterline) return false;
    final dx = (x - _cx) * direction, dy = y - _cy;
    final sx = (dx * _cos + dy * _sin + 13).round();
    final stroke = sx < 7 ? math.sin(age * 13) * 0.8 : 0.0;
    final sy = (-dx * _sin + dy * _cos + 5 + stroke).round();
    return sy >= 0 &&
        sy < sprite.length &&
        sx >= 0 &&
        sx < sprite[sy].length &&
        sprite[sy][sx] == '#';
  }
}
