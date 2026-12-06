import 'dart:async';

import 'package:car_spectrum/controllers/android_backend.dart';
import 'package:car_spectrum/controllers/lab_controller.dart';
import 'package:car_spectrum/widgets/deck_panel.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

class MobileBackend extends AndroidBackend {
  final packets = StreamController<Map<String, dynamic>>.broadcast();
  final calls = <String>[];
  final state = <String, dynamic>{
    'settings': <String, dynamic>{},
    'dsp_enabled': false,
  };
  @override
  Stream<Map<String, dynamic>> get events => packets.stream;
  @override
  Future<Map<String, dynamic>> connect() async => {
    'root': '/android/app/files',
    'catalog': {'presets': []},
    'state': state,
  };
  @override
  Future<Map<String, dynamic>> command(
    String method,
    Map<String, dynamic> params,
  ) async {
    calls.add(method);
    if (method == 'dsp_cycle') state['dsp_enabled'] = true;
    if (method == 'settings') state['settings'] = params;
    return {'state': state};
  }
}

void main() {
  test(
    'Android connects through native channels and preserves debounced settings',
    () async {
      final backend = MobileBackend();
      final lab = LabController(androidBackend: backend);
      await lab.connect();
      expect(lab.ready, true);
      expect(lab.projectRoot, '/android/app/files');
      await lab.command('dsp_cycle');
      expect(lab.dspEnabled, true);
      lab.patch({'eq_mode': 'Rock'});
      await lab.flushSettings();
      expect(lab.settings['eq_mode'], 'Rock');
      expect(backend.calls, ['dsp_cycle', 'settings']);
      lab.dispose();
      await backend.packets.close();
    },
  );

  testWidgets(
    'Compact phone controls fit small landscapes with 48dp touch areas',
    (tester) async {
      for (final size in [
        const Size(640, 300),
        const Size(740, 360),
        const Size(914, 411),
      ]) {
        tester.view.physicalSize = size;
        tester.view.devicePixelRatio = 1;
        Widget key(String label) =>
            FilledButton(onPressed: () {}, child: Text(label));
        await tester.pumpWidget(
          MaterialApp(
            home: Scaffold(
              body: DeckPanel(
                compact: true,
                display: const ColoredBox(color: Colors.black),
                volumeUp: key('+'),
                volumeDown: key('-'),
                radioUp: key('FM+'),
                radioDown: key('FM-'),
                transport: [
                  key('Open'),
                  key('Previous'),
                  key('Stop'),
                  key('Next'),
                ],
                controls: [
                  for (final name in [
                    'Settings',
                    'EQ',
                    'DSP',
                    'SPEANA',
                    'DISP',
                    'ATT',
                    'SRC',
                  ])
                    key(name),
                ],
              ),
            ),
          ),
        );
        await tester.pump();
        expect(tester.takeException(), isNull, reason: '$size');
        expect(
          tester.getSize(find.widgetWithText(FilledButton, 'FM+')).height,
          greaterThanOrEqualTo(48),
        );
        final open = tester.getRect(find.widgetWithText(FilledButton, 'Open'));
        final next = tester.getRect(find.widgetWithText(FilledButton, 'Next'));
        expect(open.width, greaterThanOrEqualTo(48));
        expect(next.height, greaterThanOrEqualTo(48));
        // Keep the lower right POSI seats clear, even on a short phone.
        expect(next.bottom - open.top, lessThanOrEqualTo(102));
      }
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    },
  );
}
