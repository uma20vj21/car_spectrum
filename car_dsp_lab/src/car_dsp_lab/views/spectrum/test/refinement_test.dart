import 'package:car_spectrum/audio/spectrum_analyzer.dart';
import 'package:car_spectrum/config/vfd_config.dart';
import 'package:car_spectrum/models/media_text.dart';
import 'package:car_spectrum/models/vfd_modes.dart';
import 'package:car_spectrum/painters/crosslight.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  testWidgets(
    'All receiver speeds respond to a short hit and retain peak hold',
    (tester) async {
      final peaks = <double>[];
      final tails = <double>[];
      for (var step = 1; step <= 5; step++) {
        final meter = SpectrumAnalyzer(vsync: tester)..response = step;
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 16));
        meter.updateLevels(List.filled(9, .8));
        await tester.pump(const Duration(milliseconds: 16));
        peaks.add(meter.frame.levels.first);
        for (var i = 0; i < 26; i++) {
          await tester.pump(const Duration(milliseconds: 16));
        }
        final held = meter.frame.peaks.first;
        meter.updateLevels(List.filled(9, 0));
        await tester.pump(const Duration(milliseconds: 16));
        tails.add(meter.frame.levels.first);
        expect(meter.frame.peaks.first, held);
        meter.dispose();
      }
      for (var i = 1; i < peaks.length; i++) {
        expect(peaks[i], greaterThan(peaks[i - 1]));
        expect(tails[i], lessThan(tails[i - 1]));
      }
    },
  );
  test('display clock always uses JST and rolls over the calendar', () {
    final instant = DateTime.utc(2026, 12, 31, 16, 7);
    expect(MediaText.displayClock(instant), '01/01 01:07');
    expect(MediaText.displayClock(instant.toLocal()), '01/01 01:07');
    expect(
      MediaText.displayClock(DateTime.utc(2028, 2, 28, 15)),
      '02/29 00:00',
    );
  });
  test('source labels and MM/dd HH:mm follow the selected source', () {
    expect(
      MediaText.displayClock(DateTime.utc(2026, 2, 2, 19, 5)),
      '02/03 04:05',
    );
    expect(
      MediaText.source({
        'source': 'pc',
        'media': {'available': true},
      }),
      'Apple Music',
    );
    expect(
      MediaText.source({
        'source': 'pc',
        'media': {'available': false},
      }),
      'PC AUDIO',
    );
    expect(
      MediaText.source({
        'source': 'file',
        'media': {'available': true},
      }),
      'AUDIO FILE',
    );
  });
  testWidgets(
    'paired bars, peaks, particles and history remain equal in every mode',
    (tester) async {
      final analyzer = SpectrumAnalyzer(vsync: tester);
      analyzer.updateLevels(List.generate(18, (i) => i / 18));
      for (var step = 0; step < 80; step++) {
        await tester.pump(const Duration(milliseconds: 20));
        if (step == 20) {
          analyzer.updateLevels(List.generate(9, (i) => (8 - i) / 9));
        }
        if (step == 40) {
          analyzer.updateLevels(List.filled(9, 0));
        }
        final frame = analyzer.frame;
        for (final bank in [
          frame.levels,
          frame.peaks,
          frame.starLevels,
          frame.missiles,
          ...frame.history,
        ]) {
          for (var i = 0; i < 18; i += 2) {
            expect(bank[i], bank[i + 1]);
          }
        }
        final mask = Crosslight(frame);
        for (var mode = 0; mode < 6; mode++) {
          for (var x = 0; x < 18; x += 2) {
            for (var y = 0; y < VfdConfig.segmentsPerBand; y++) {
              for (final white in [false, true]) {
                expect(
                  mask.lit(mode, x, y, white),
                  mask.lit(mode, x + 1, y, white),
                );
              }
            }
          }
        }
      }
      analyzer.frame.speAnaMode = SpeAnaMode.custom;
      analyzer.frame.bluePattern = 6;
      analyzer.frame.whitePattern = 5;
      analyzer.frame.animTime = 20;
      expect(analyzer.frame.pattern(false), 5);
      expect(analyzer.frame.pattern(true), 0);
      analyzer.dispose();
    },
  );
}
