import 'dart:typed_data';

import 'vfd_modes.dart';
import 'dolphin.dart';

/// Reusable cross-light levels, transient particles and recent spectrum history.
class SpectrumFrame {
  SpectrumFrame(this.bandCount)
    : levels = Float32List(bandCount),
      peaks = Float32List(bandCount),
      starLevels = Float32List(bandCount),
      missiles = Float32List(bandCount),
      history = List.generate(32, (_) => Float32List(bandCount));
  final int bandCount;
  final Float32List levels, peaks, starLevels, missiles;
  final List<Float32List> history;
  bool silent = true;
  int generation = 0;
  SpeAnaMode speAnaMode = SpeAnaMode.peakHold;
  SpeAnaMode effectiveSpeAnaMode = SpeAnaMode.peakHold;
  EqualizerMode eqMode = EqualizerMode.flat;
  bool redEnabled = true, dspEnabled = false, fileSource = false;
  String inputLabel = 'PC';
  bool attenuated = false;
  bool panelControls = false;
  String sourceLabel = 'PC AUDIO', position = 'All';
  int brightness = 13, bluePattern = 2, whitePattern = 2;
  String topMode = 'track';
  bool get showDolphin => topMode == 'dolphin';
  double animTime = 0;
  final dolphin = Dolphin();
  int pattern(bool white) {
    final value = speAnaMode == SpeAnaMode.custom
        ? (white ? whitePattern : bluePattern)
        : speAnaMode.index;
    final count = white ? 5 : 6;
    return value == count ? (animTime / 4).floor() % count : value;
  }
}
