import 'dart:math' as math;

import 'package:flutter/foundation.dart';
import 'package:flutter/scheduler.dart';

import '../config/vfd_config.dart';
import '../models/opening_sequence.dart';
import '../models/spectrum_frame.dart';
import '../models/vfd_modes.dart';

/// Audio drives the spectrum; the character strip has its own animation clock.
class SpectrumAnalyzer extends ChangeNotifier {
  SpectrumAnalyzer({required TickerProvider vsync})
    : frame = SpectrumFrame(VfdConfig.bandCount),
      opening = OpeningSequence(),
      _targets = Float32List(VfdConfig.bandCount),
      _hold = Float32List(VfdConfig.bandCount) {
    _ticker = vsync.createTicker(_tick)..start();
  }
  final SpectrumFrame frame;
  final OpeningSequence opening;
  final Float32List _targets, _hold;
  late final Ticker _ticker;
  Duration _last = Duration.zero;
  double _historyTime = 0;
  double _openingBase = 0;
  int _response = 4;
  static const _standardAttack = 0.011, _standardRelease = 0.015;
  double _attack = _standardAttack, _release = _standardRelease;

  /// Share the five response positions with the embedded receivers.
  set response(int value) {
    final step = value.clamp(1, 5);
    if (step == _response) return;
    _response = step;
    final fraction = (step - 1) / 3;
    _attack = step == 5
        ? 0.004
        : 0.018 * math.pow(_standardAttack / 0.018, fraction);
    _release = step == 5
        ? 0.007
        : 0.12 * math.pow(_standardRelease / 0.12, fraction);
  }

  /// Replay the original 770 opening relative to the current ticker time.
  void configureOpening({required bool play}) {
    _openingBase = _last.inMicroseconds / 1e6;
    opening.elapsed = play ? 0 : 1e9;
  }

  void updateLevels(List<double> values) {
    final groups = frame.bandCount ~/ 2;
    if (values.length != groups && values.length != frame.bandCount) return;
    double clean(double value) => value.isFinite ? value.clamp(0.0, 1.0) : 0;
    // The two segments at each frequency are one meter, not separate FFT bins.
    // Also accept the former 18-bin packets while a backend is reconnecting.
    for (var group = 0; group < groups; group++) {
      final level = values.length == groups
          ? clean(values[group])
          : math.max(clean(values[group * 2]), clean(values[group * 2 + 1]));
      _targets[group * 2] = _targets[group * 2 + 1] = level;
    }
    frame.silent = _targets.every((v) => v == 0);
  }

  void setSpeAnaMode(SpeAnaMode mode) {
    frame.speAnaMode = frame.effectiveSpeAnaMode = mode;
    notifyListeners();
  }

  void refreshDisplay() => notifyListeners();
  void _tick(Duration elapsed) {
    final dt = ((elapsed - _last).inMicroseconds / 1e6).clamp(0.0, 0.05);
    _last = elapsed;
    if (opening.isActive) {
      opening.elapsed = elapsed.inMicroseconds / 1e6 - _openingBase;
    }
    if (dt <= 0) return;
    frame.animTime += dt;
    if (opening.isFinished &&
        frame.topMode == 'track' &&
        frame.silent &&
        frame.peaks.every((v) => v < 0.0001) &&
        frame.starLevels.every((v) => v == 0) &&
        frame.missiles.every((v) => v == 0) &&
        frame.history.every((bank) => bank.every((v) => v == 0))) {
      notifyListeners(); // The title marquee continues even while audio is silent.
      return;
    }
    if (frame.showDolphin) frame.dolphin.advance(dt);
    final attack = 1 - math.exp(-dt / _attack);
    final release = 1 - math.exp(-dt / _release);
    for (var i = 0; i < frame.bandCount; i += 2) {
      final previous = frame.levels[i];
      frame.levels[i] +=
          (_targets[i] - previous) *
          (_targets[i] > previous ? attack : release);
      if (frame.levels[i] < 0.0001) frame.levels[i] = 0;
      if (frame.levels[i] >= frame.peaks[i]) {
        frame.peaks[i] = frame.levels[i];
        _hold[i] = 0.35;
      } else if (_hold[i] > 0) {
        _hold[i] -= dt;
      } else {
        frame.peaks[i] = math.max(0, frame.peaks[i] - dt * 0.65);
      }
      // Trigger only on a fresh rise. Gravity continues after the sound stops.
      if (_targets[i] - previous > 0.10 && frame.starLevels[i] == 0) {
        frame.starLevels[i] = math.min(1.0, _targets[i] + 0.18);
      } else {
        frame.starLevels[i] = math.max(0, frame.starLevels[i] - dt * 0.8);
      }
      if (_targets[i] - previous > 0.10 && frame.missiles[i] == 0) {
        frame.missiles[i] = 0.01;
      } else if (frame.missiles[i] > 0) {
        frame.missiles[i] += dt * 1.5;
        if (frame.missiles[i] > 1.2) frame.missiles[i] = 0;
      }
      frame.levels[i + 1] = frame.levels[i];
      frame.peaks[i + 1] = frame.peaks[i];
      frame.starLevels[i + 1] = frame.starLevels[i];
      frame.missiles[i + 1] = frame.missiles[i];
      _hold[i + 1] = _hold[i];
    }
    _historyTime += dt;
    if (_historyTime >= 0.05) {
      _historyTime %= 0.05;
      for (var i = frame.history.length - 1; i > 0; i--) {
        frame.history[i].setAll(0, frame.history[i - 1]);
      }
      frame.history[0].setAll(0, frame.levels);
    }
    frame.generation++;
    notifyListeners();
  }

  @override
  void dispose() {
    _ticker.dispose();
    super.dispose();
  }
}
