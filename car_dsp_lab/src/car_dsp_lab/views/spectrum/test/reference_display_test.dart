import 'dart:async';

import 'package:car_spectrum/screens/vfd_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:car_spectrum/widgets/display_controls.dart';

import 'integration_test.dart' show TestLab;

class _DelayedGainLab extends TestLab {
  final firstReply = Completer<void>();
  final sentGains = <int>[];

  @override
  Future<void> command(
    String method, [
    Map<String, dynamic> params = const {},
  ]) async {
    if (method == 'display' && params['spectrum_gain_db'] is int) {
      sentGains.add(params['spectrum_gain_db'] as int);
      if (sentGains.length == 1) await firstReply.future;
    }
    await super.command(method, params);
  }
}

void main() {
  final gainButton = find.byKey(const ValueKey('spectrum-sensitivity-button'));
  final popup = find.byKey(const ValueKey('spectrum-sensitivity-popup'));
  final slider = find.byKey(const ValueKey('spectrum-sensitivity'));

  Future<void> menuAnimation(WidgetTester tester) async {
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 250));
  }

  testWidgets(
    'The bottom-left gain opens a vertical live control that closes outside',
    (tester) async {
      tester.view.physicalSize = const Size(800, 480);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final lab = TestLab();
      final originalAudio = Map<String, dynamic>.from(lab.state['settings']);
      await tester.pumpWidget(MaterialApp(home: VfdScreen(controller: lab)));
      final buttonRect = tester.getRect(gainButton);
      expect(
        buttonRect.left,
        lessThan(tester.getTopLeft(find.text('機器 / 設定')).dx),
      );
      expect(buttonRect.bottom, greaterThan(440));
      expect(slider, findsNothing);
      await tester.tap(gainButton);
      await menuAnimation(tester);
      expect(slider, findsOneWidget);
      final panel = tester.getRect(popup);
      expect(panel.left, closeTo(buttonRect.left, 2));
      expect(panel.bottom, lessThanOrEqualTo(buttonRect.top));
      expect(panel.top, greaterThan(0));
      final track = tester.getRect(slider);
      expect(track.height, greaterThan(track.width));
      expect(tester.widget<Slider>(slider).value, 12);
      final gesture = await tester.startGesture(track.center);
      await gesture.moveBy(const Offset(0, -45));
      await tester.pump();
      final high = lab.state['display']['spectrum_gain_db'] as int;
      expect(high, greaterThan(12));
      await gesture.moveBy(const Offset(0, 90));
      await tester.pump();
      final low = lab.state['display']['spectrum_gain_db'] as int;
      expect(low, lessThan(high));
      await gesture.up();
      await tester.tap(find.text('スペアナ感度'));
      await tester.pump();
      expect(slider, findsOneWidget);

      await tester.tap(find.text('SPEANA'));
      await menuAnimation(tester);
      expect(slider, findsNothing);
      expect(lab.calls, contains('spectrum_cycle'));
      await tester.tap(gainButton);
      await menuAnimation(tester);
      expect(tester.widget<Slider>(slider).value, low.toDouble());
      await tester.tap(find.text('標準に戻す'));
      await tester.pump();
      expect(lab.state['display']['spectrum_gain_db'], 12);
      expect(lab.state['settings'], originalAudio);
      await tester.pumpWidget(const SizedBox());
      lab.dispose();
    },
  );
  testWidgets('Dismissing the gain popup keeps the newest step queued', (
    tester,
  ) async {
    final lab = _DelayedGainLab();
    await tester.pumpWidget(MaterialApp(home: VfdScreen(controller: lab)));
    await tester.tap(gainButton);
    await menuAnimation(tester);
    final drag = await tester.startGesture(tester.getCenter(slider));
    await drag.moveBy(const Offset(0, -35));
    await tester.pump();
    expect(lab.sentGains, hasLength(1));
    final first = lab.sentGains.single;
    await drag.moveBy(const Offset(0, 75));
    await tester.pump();
    final latest = tester.widget<Slider>(slider).value.round();
    expect(latest, isNot(first));
    expect(lab.sentGains, [first]);
    await drag.up();
    await tester.tapAt(const Offset(450, 180));
    await menuAnimation(tester);
    expect(slider, findsNothing);
    lab.firstReply.complete();
    await tester.pump();
    expect(lab.sentGains, [first, latest]);
    expect(lab.state['display']['spectrum_gain_db'], latest);
    await tester.pumpWidget(const SizedBox());
    lab.dispose();
  });

  testWidgets(
    'Speed is live on Windows and available on the Android receiver',
    (tester) async {
      for (final platform in ['windows', 'android']) {
        final lab = TestLab();
        lab.state = {...lab.state, 'platform': platform};
        await tester.pumpWidget(MaterialApp(home: VfdScreen(controller: lab)));
        await tester.tap(gainButton);
        await menuAnimation(tester);
        final speed = find.byKey(const ValueKey('spectrum-response'));
        expect(tester.widget<Slider>(speed).value, 4);
        expect(slider, platform == 'windows' ? findsOneWidget : findsNothing);
        tester.widget<Slider>(speed).onChanged!(2);
        await tester.pump();
        expect(lab.state['display']['spectrum_response'], 2);
        await tester.tap(find.text('標準に戻す'));
        await tester.pump();
        expect(lab.state['display']['spectrum_response'], 4);
        await tester.pumpWidget(const SizedBox());
        lab.dispose();
      }
    },
  );

  testWidgets(
    'Windows image selection replaces the deck and is hidden on Android',
    (tester) async {
      final lab = TestLab();
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: DisplayControls(lab: lab)),
        ),
      );
      expect(find.text('試作画面を開く'), findsNothing);
      expect(slider, findsNothing);
      expect(gainButton, findsNothing);
      expect(find.text('スペアナイメージ変更'), findsOneWidget);
      await tester.tap(find.byType(DropdownButtonFormField<String>).first);
      await tester.pumpAndSettle();
      await tester.tap(find.text('DPX-910MD').last);
      await tester.pumpAndSettle();
      expect(lab.state['display']['model'], 'dpx910');
      expect(lab.calls, contains('display'));
      expect(lab.calls.where((call) => call.startsWith('reference_')), isEmpty);
      lab.state = {...lab.state, 'platform': 'android'};
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: DisplayControls(lab: lab)),
        ),
      );
      expect(find.text('スペアナイメージ変更'), findsNothing);
      await tester.pumpWidget(const SizedBox());
      lab.dispose();
    },
  );
  testWidgets('Image selection is disabled while waiting', (tester) async {
    final lab = TestLab()..waiting = true;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: DisplayControls(lab: lab)),
      ),
    );
    final selector = tester.widget<DropdownButtonFormField<String>>(
      find.byType(DropdownButtonFormField<String>).first,
    );
    expect(selector.onChanged, isNull);
    await tester.pumpWidget(const SizedBox());
    lab.dispose();
  });

  testWidgets('Beat sync is a live DPX-9000MJ Windows display preference', (
    tester,
  ) async {
    final lab = TestLab();
    lab.state['display']['model'] = 'dpx9000';
    const title = '拍に合わせる（試験機能）';
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: ListenableBuilder(
            listenable: lab,
            builder: (_, _) => DisplayControls(lab: lab),
          ),
        ),
      ),
    );
    final tile = find.widgetWithText(SwitchListTile, title);
    expect(tester.widget<SwitchListTile>(tile).value, isFalse);
    await tester.tap(tile);
    await tester.pump();
    expect(lab.state['display']['beat_sync_9000'], isTrue);
    expect(tester.widget<SwitchListTile>(tile).value, isTrue);
    await tester.tap(tile);
    await tester.pump();
    expect(lab.state['display']['beat_sync_9000'], isFalse);
    await lab.command('display', {'model': 'dpx910'});
    await tester.pump();
    expect(tile, findsNothing);
    await tester.pumpWidget(const SizedBox());
    lab.dispose();
  });
}
