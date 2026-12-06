import 'package:car_spectrum/controllers/lab_controller.dart';
import 'package:car_spectrum/widgets/control_panel.dart';
import 'package:car_spectrum/widgets/deck_key.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

class BeepLab extends LabController {
  BeepLab() : super(startBackend: false) {
    ready = true;
    state = {
      'platform': 'android',
      'settings': {},
      'media': {},
      'user_settings': {'key_sounds': true},
    };
  }
  final calls = <String>[];
  @override
  Future<void> command(
    String method, [
    Map<String, dynamic> params = const {},
  ]) async {
    calls.add(method);
    if (method == 'user_settings') {
      state['user_settings'] = {...state['user_settings'] as Map, ...params};
      notifyListeners();
    }
  }
}

void main() {
  testWidgets(
    'BEEP opens volume controls only when ON and saves the level before preview',
    (tester) async {
      final lab = BeepLab();
      await tester.pumpWidget(
        MaterialApp(
          home: ControlPanel(lab: lab, section: 3, onText: (_) {}),
        ),
      );
      expect(find.text('操作音 / BEEP'), findsOneWidget);
      expect(find.text('操作音の音量'), findsOneWidget);
      expect(lab.keySoundLevel, 'Mid');
      await tester.tap(find.text('小'));
      await tester.pumpAndSettle();
      expect(lab.keySoundLevel, 'Low');
      expect(lab.calls.take(2), ['user_settings', 'key_sound']);
      lab.calls.clear();
      await tester.tap(find.text('試聴'));
      await tester.pump();
      expect(lab.calls.where((c) => c == 'key_sound').length, 1);
      tester
          .widget<SwitchListTile>(
            find.widgetWithText(SwitchListTile, '操作音 / BEEP'),
          )
          .onChanged!(false);
      await tester.pumpAndSettle();
      expect(lab.keySounds, false);
      expect(find.text('試聴'), findsNothing);
      expect(find.text('操作音の音量'), findsNothing);
      final count = lab.calls.length;
      lab.feedback();
      expect(lab.calls.length, count);
      await lab.setKeySounds(true);
      await tester.pumpAndSettle();
      expect(find.text('操作音の音量'), findsOneWidget);
      expect(lab.keySoundLevel, 'Low');
      await tester.tap(find.text('大'));
      await tester.pumpAndSettle();
      expect(lab.keySoundLevel, 'High');
      await tester.pumpWidget(const SizedBox());
      lab.dispose();
    },
  );

  testWidgets('Held volume stops on release, disable and app background', (
    tester,
  ) async {
    var first = 0, repeats = 0;
    Future<void> show({bool enabled = true}) => tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: DeckKey(
            label: '音量＋',
            icon: Icons.volume_up,
            onPressed: enabled ? () => first++ : null,
            onRepeat: enabled ? () => repeats++ : null,
          ),
        ),
      ),
    );
    await show();
    await tester.tap(find.text('音量＋'));
    expect(first, 1);
    expect(repeats, 0);
    var finger = await tester.startGesture(tester.getCenter(find.text('音量＋')));
    await tester.pump(const Duration(milliseconds: 600));
    await tester.pump(const Duration(milliseconds: 900));
    expect(first, 2); // One feedback sound for a held press.
    expect(repeats, 3);
    await finger.up();
    await tester.pump(const Duration(seconds: 1));
    expect(first, 2); // Releasing does not also produce a tap.
    expect(repeats, 3);

    finger = await tester.startGesture(tester.getCenter(find.text('音量＋')));
    await tester.pump(const Duration(milliseconds: 600));
    await show(enabled: false);
    final beforeDisable = repeats;
    await tester.pump(const Duration(seconds: 1));
    expect(repeats, beforeDisable);
    await finger.cancel();

    await show();
    finger = await tester.startGesture(tester.getCenter(find.text('音量＋')));
    await tester.pump(const Duration(milliseconds: 600));
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    final beforeBackground = repeats;
    await tester.pump(const Duration(seconds: 1));
    expect(repeats, beforeBackground);
    await finger.cancel();
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets(
    'Mobile settings keep all tabs accessible and BEEP above the tabs',
    (tester) async {
      final lab = LabController(startBackend: false)..ready = true;
      lab.state = {
        'platform': 'android',
        'settings': {},
        'media': {},
        'button_sound': {'message': 'この出力では外部DSPの効果が操作音にも加わります。'},
      };
      for (final size in [const Size(640, 300), const Size(914, 411)]) {
        tester.view.physicalSize = size;
        tester.view.devicePixelRatio = 1;
        await tester.pumpWidget(
          MaterialApp(
            home: ControlPanel(lab: lab, section: 3, onText: (_) {}),
          ),
        );
        await tester.pump();
        await tester.ensureVisible(find.text('機器 / 診断'));
        await tester.tap(find.text('機器 / 診断'));
        await tester.pumpAndSettle();
        expect(find.text('操作音 / BEEP'), findsOneWidget);
        expect(tester.takeException(), isNull, reason: '$size');
      }
      await tester.pumpWidget(const SizedBox());
      lab.dispose();
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    },
  );
}
