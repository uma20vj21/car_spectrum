import 'package:car_spectrum/main.dart';
import 'package:car_spectrum/widgets/spectrum_display.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'integration_test.dart' show TestLab, advance, save;

void main() {
  testWidgets(
    'settings open DSP controls and preserve unavailable adjustments',
    (tester) async {
      tester.view.physicalSize = const Size(1280, 900);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final lab = TestLab();
      final key = GlobalKey();
      await tester.pumpWidget(
        RepaintBoundary(
          key: key,
          child: CarSpectrumApp(controller: lab),
        ),
      );
      await advance(tester, 55);
      await tester.tap(find.text('機器 / 設定'));
      await advance(tester, 8);
      expect(find.text('DSP設定'), findsOneWidget);
      expect(
        tester
            .widget<ChoiceChip>(find.byKey(const ValueKey('nuance-High')))
            .onSelected,
        isNull,
      );
      await tester.tap(find.text('DSPを開始'));
      await advance(tester, 5);
      for (final id in [
        'nuance-High',
        'dbb_step-3',
        'position-Front Right',
        'compression-3',
      ]) {
        final chip = find.byKey(ValueKey(id));
        await tester.ensureVisible(chip);
        await tester.pump();
        await tester.tap(chip);
        await advance(tester, 4);
      }
      expect(lab.settings['nuance'], 'High');
      expect(lab.settings['dbb_step'], 3);
      expect(lab.settings['compression'], 3);
      expect(lab.settings['position'], 'Front Right');
      await tester.runAsync(() => save(key, 'dsp_settings'));
      await tester.tap(find.byTooltip('閉じる'));
      await advance(tester, 8);
      final frame = tester
          .widget<SpectrumDisplay>(find.byType(SpectrumDisplay))
          .analyzer
          .frame;
      expect(frame.position, 'Front Right');
      await tester.runAsync(() => save(key, 'position_front_right'));
      for (final position in ['All', 'Front Left', 'Front', 'Rear']) {
        lab.state['settings']['position'] = position;
        lab.selectionResult(position);
        await tester.pump();
        await tester.runAsync(
          () => save(key, 'position_${position.replaceAll(' ', '_')}'),
        );
      }
      lab.state['settings']['preset_key'] = 'k_bypass';
      lab.selectionResult('Bypass');
      await tester.tap(find.text('機器 / 設定'));
      await advance(tester, 8);
      for (final id in ['nuance-High', 'dbb_step-3']) {
        expect(
          tester.widget<ChoiceChip>(find.byKey(ValueKey(id))).onSelected,
          isNull,
        );
      }
      expect(lab.settings['nuance'], 'High');
      expect(lab.settings['dbb_step'], 3);
      expect(
        tester
            .widget<ChoiceChip>(find.byKey(const ValueKey('compression-3')))
            .onSelected,
        isNotNull,
      );
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
      lab.dispose();
    },
  );
}
