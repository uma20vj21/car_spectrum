import 'dart:io';
import 'dart:math' as math;
import 'dart:ui' as ui;

import 'package:car_spectrum/controllers/lab_controller.dart';
import 'package:car_spectrum/controllers/music_controller.dart';
import 'package:car_spectrum/screens/vfd_screen.dart';
import 'package:car_spectrum/main.dart';
import 'package:car_spectrum/config/vfd_config.dart';
import 'package:car_spectrum/models/media_text.dart';
import 'package:car_spectrum/models/dolphin.dart';
import 'package:car_spectrum/models/opening_sequence.dart';
import 'package:car_spectrum/models/spectrum_frame.dart';
import 'package:car_spectrum/models/vfd_modes.dart';
import 'package:car_spectrum/painters/crosslight.dart';
import 'package:car_spectrum/painters/vfd_painter.dart';
import 'package:car_spectrum/painters/dot_text.dart';
import 'package:car_spectrum/widgets/spectrum_display.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

class TestLab extends LabController {
  TestLab() : super(startBackend: false) {
    ready = true;
    catalog = {
      'presets': [
        {'key': 'k_hall', 'name': 'Concert Hall', 'maker': 'KENWOOD'},
        {'key': 'k_studio', 'name': 'Studio', 'maker': 'KENWOOD'},
        {'key': 'k_bypass', 'name': 'Bypass', 'maker': 'KENWOOD'},
      ],
      'choices': {
        'nuance': ['Low', 'Mid', 'High'],
        'room': ['Small', 'Medium', 'Large'],
        'position': ['All', 'Front', 'Front Left', 'Front Right', 'Rear'],
      },
      'ranges': {
        'late_pct': [0, 200],
      },
      'eq_models': {
        'kenwood': {
          'name': 'KENWOOD DPX-770MD · 9 BAND',
          'bands': [60, 120, 250, 500, 1000, 2000, 4000, 8000, 16000],
          'step_db': 1.5,
          'limit': 6,
          'presets': ['Rock', 'Pops', 'Dance', 'Vocal', 'Flat', 'User'],
        },
      },
    };
    state = {
      'dsp_enabled': false,
      'user_settings': {'key_sounds': true, 'eq_curves': <String, dynamic>{}},
      'display_notice': {'serial': 0},
      'source': 'pc',
      'status': 'Windowsの再生音を表示します',
      'media': {
        'available': true,
        'title': 'Automatic (Remastered 2014)',
        'artist': '宇多田ヒカル',
        'timeline_available': true,
        'position': 155,
        'duration': 328,
        'playing': true,
        'can_toggle': true,
        'can_next': true,
        'can_previous': true,
        'volume_available': true,
        'volume': 0.4,
      },
      'display': {
        'mode': 'peakHold',
        'red_enabled': true,
        'brightness': 13,
        'dimmed': false,
        'blue_pattern': 0,
        'white_pattern': 0,
        'top_mode': 'track',
      },
      'settings': {
        'preset_key': 'k_hall',
        'eq_model': 'kenwood',
        'eq_mode': 'Flat',
        'eq_gains': List.filled(9, 0),
        'late_pct': 100,
        'nuance': 'Mid',
        'room': 'Medium',
        'position': 'All',
      },
    };
  }
  final calls = <String>[];
  bool deferVolume = false;
  int volumeSerial = 0;
  void volumeResult(double volume) {
    state['media']['volume'] = volume;
    state['media']['volume_feedback'] = {
      'serial': ++volumeSerial,
      'volume': volume,
    };
    notifyListeners();
  }

  void selectionResult(String text) {
    state['display_notice'] = {
      'serial': (state['display_notice']['serial'] as int) + 1,
      'text': text,
    };
    notifyListeners();
  }

  @override
  Future<void> command(
    String method, [
    Map<String, dynamic> params = const {},
  ]) async {
    calls.add(method == 'media' ? 'media:${params['action']}' : method);
    if (method == 'settings') {
      state['settings'] = {...state['settings'], ...params};
      if (params['eq_gains'] != null) {
        state['user_settings']['eq_curves'][settings['eq_model']] =
            params['eq_gains'];
      } else if (params['eq_mode'] == 'User') {
        state['settings']['eq_gains'] =
            state['user_settings']['eq_curves'][settings['eq_model']] ??
            List.filled(9, 0);
      }
    }
    if (method == 'display') {
      state['display'] = {...state['display'], ...params};
    }
    if (method == 'user_settings') {
      state['user_settings'] = {...state['user_settings'], ...params};
    }
    if (method == 'dsp_off') {
      state['dsp_enabled'] = false;
    }
    if (method == 'pc_toggle') {
      state['dsp_enabled'] = state['dsp_enabled'] != true;
    }
    if (method == 'dsp_cycle') {
      final keys = ['k_hall', 'k_studio', 'k_bypass'];
      final current = dspEnabled ? settings['preset_key'] : 'k_bypass';
      final next = keys[(keys.indexOf(current) + 1) % keys.length];
      state['settings']['preset_key'] = next;
      state['dsp_enabled'] = true;
    }
    if (method == 'eq_cycle') {
      final modes = ['Rock', 'Pops', 'Dance', 'Vocal', 'Flat', 'User'];
      final next =
          modes[(modes.indexOf(settings['eq_mode'] as String) + 1) %
              modes.length];
      state['settings']['eq_mode'] = next;
      if (next == 'User') {
        state['settings']['eq_gains'] =
            state['user_settings']['eq_curves']['kenwood'] ?? List.filled(9, 0);
      }
      selectionResult(next);
    }
    if (method == 'spectrum_cycle') {
      final modes = SpeAnaMode.values;
      final index = modes.indexWhere((m) => m.name == state['display']['mode']);
      final next = modes[(index + 1) % modes.length];
      state['display']['mode'] = next.name;
      selectionResult(next.displayName);
    }
    if (method == 'dsp_cycle') {
      final key = state['settings']['preset_key'];
      selectionResult(
        (catalog['presets'] as List).cast<Map>().firstWhere(
              (p) => p['key'] == key,
            )['name']
            as String,
      );
    }
    if (method == 'media' &&
        params['action'].toString().startsWith('volume') &&
        !deferVolume) {
      volumeResult(
        ((state['media']['volume'] as num) +
                (params['action'] == 'volume_up' ? 0.05 : -0.05))
            .clamp(0.0, 1.0)
            .toDouble(),
      );
    }
    if (method == 'media' && params['action'] == 'att') {
      final active = state['media']['att'] != true;
      state['media']['att'] = active;
      state['media']['volume_feedback'] = {
        'serial': ++volumeSerial,
        'text': active ? 'ATT ON' : 'ATT OFF',
      };
    }
    notifyListeners();
  }
}

Future<void> advance(WidgetTester tester, int frames) async {
  for (var i = 0; i < frames; i++) {
    await tester.pump(const Duration(milliseconds: 50));
  }
}

String? get reportDirectory {
  final output = Platform.environment['CAR_DSP_REPORT_DIR'];
  if (output != null) return output;
  final configured = Platform.environment['CAR_DSP_ROOT'];
  if (configured != null) return '$configured/reports';
  var directory = Directory.current.resolveSymbolicLinksSync();
  for (var i = 0; i < 8; i++) {
    if (File('$directory/pyproject.toml').existsSync()) return '$directory/reports';
    directory = Directory(directory).parent.path;
  }
  return null;
}

Future<void> save(GlobalKey key, String name) async {
  final root = reportDirectory;
  if (root == null) return;
  final boundary =
      key.currentContext!.findRenderObject() as RenderRepaintBoundary;
  final image = await boundary.toImage();
  final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
  await Directory('$root/controls').create(recursive: true);
  await File('$root/controls/$name.png')
      .writeAsBytes(bytes!.buffer.asUint8List());
  image.dispose();
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUpAll(() async {
    for (final family in ['Roboto', 'Meiryo', 'MS Gothic', 'MaterialIcons']) {
      final file = File(
        family == 'MaterialIcons'
            ? 'C:/src/flutter/bin/cache/artifacts/material_fonts/MaterialIcons-Regular.otf'
            : family == 'MS Gothic'
            ? 'C:/Windows/Fonts/msgothic.ttc'
            : 'C:/Windows/Fonts/meiryo.ttc',
      );
      if (file.existsSync()) {
        final loader = FontLoader(family)
          ..addFont(file.readAsBytes().then((v) => ByteData.sublistView(v)));
        await loader.load();
      }
    }
  });
  testWidgets(
    'opening runs once without backend and idle has no simulated bars',
    (tester) async {
      final lab = LabController(startBackend: false);
      await tester.pumpWidget(CarSpectrumApp(controller: lab));
      final analyzer = tester
          .widget<SpectrumDisplay>(find.byType(SpectrumDisplay))
          .analyzer;
      await tester.pump();
      await advance(tester, 70);
      expect(analyzer.opening.isFinished, isTrue);
      expect(analyzer.frame.levels.every((v) => v == 0), isTrue);
      analyzer.setSpeAnaMode(SpeAnaMode.crossWave);
      expect(analyzer.opening.isFinished, isTrue);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
      lab.dispose();
    },
  );
  testWidgets('800x480 controls fit inside the display frame', (tester) async {
    tester.view.physicalSize = const Size(800, 480);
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
    await tester.pump();
    await advance(tester, 55);
    expect(
      tester.getCenter(find.text('DSP')).dx,
      lessThan(tester.getCenter(find.byType(SpectrumDisplay)).dx),
    );
    expect(
      tester.getCenter(find.text('EQ')).dx,
      lessThan(tester.getCenter(find.byType(SpectrumDisplay)).dx),
    );
    expect(
      tester.getSize(find.widgetWithText(FilledButton, 'EQ')).height,
      greaterThanOrEqualTo(44),
    );
    final display = tester.getRect(find.byType(SpectrumDisplay));
    double previousX = 0;
    for (final label in [
      '機器 / 設定',
      'EQ',
      'DSP',
      'SPEANA',
      'DISP',
      'ATT',
      'Apple Music',
    ]) {
      final rect = tester.getRect(find.widgetWithText(FilledButton, label));
      expect(rect.top, greaterThan(display.bottom));
      expect(rect.left, greaterThan(previousX));
      expect(rect.right, lessThanOrEqualTo(800));
      expect(rect.bottom, lessThanOrEqualTo(480));
      previousX = rect.left;
    }
    expect(
      tester.getCenter(find.text('音量＋')).dx,
      lessThan(display.left + display.width * .11),
    );
    expect(
      tester.getCenter(find.text('音量＋')).dy,
      lessThan(tester.getCenter(find.text('音量−')).dy),
    );
    expect(
      tester.getCenter(find.text('前の曲')).dx,
      greaterThan(display.left + display.width * .85),
    );
    await tester.tap(find.text('EQ'));
    await advance(tester, 8);
    expect(find.byType(Slider), findsNothing);
    await tester.tap(find.text('EQ'));
    await advance(tester, 5);
    expect(lab.settings['eq_mode'], 'Rock');
    expect(lab.dspEnabled, isFalse);
    await tester.runAsync(() => save(key, 'eq_touch'));
    expect(find.byType(Dialog), findsNothing);
    expect(
      tester.widget<SpectrumDisplay>(find.byType(SpectrumDisplay)).noticeText,
      'Rock',
    );
    await tester.tap(find.text('DSP'));
    await advance(tester, 6);
    expect(lab.calls, contains('dsp_cycle'));
    expect(find.byType(Dialog), findsNothing);
    expect(lab.dspEnabled, isTrue);
    await tester.tap(find.text('DSP'));
    await tester.pump();
    await tester.tap(find.text('DSP'));
    await tester.pump();
    expect(lab.dspEnabled, isTrue);
    expect(find.text('Bypass'), findsOneWidget);
    final hold = await tester.startGesture(tester.getCenter(find.text('DSP')));
    await tester.pump(const Duration(milliseconds: 800));
    expect(lab.dspEnabled, isTrue);
    await tester.pump(const Duration(milliseconds: 250));
    await hold.up();
    await tester.pump();
    expect(lab.dspEnabled, isFalse);
    expect(lab.calls.where((c) => c == 'dsp_off').length, 1);
    expect(find.text('DSP OFF'), findsOneWidget);
    expect(lab.settings['eq_mode'], 'Rock');
    for (final label in ['前の曲', '一時停止', '次の曲', '音量＋', '音量−', 'ATT']) {
      await tester.tap(find.text(label));
      await tester.pump();
    }
    expect(
      lab.calls,
      containsAll([
        'media:previous',
        'media:toggle',
        'media:next',
        'media:volume_up',
        'media:volume_down',
        'media:att',
      ]),
    );
    expect(lab.state['media']['att'], isTrue);
    await tester.tap(find.text('ATT'));
    await tester.pump();
    expect(lab.state['media']['att'], isFalse);
    expect(tester.takeException(), isNull);
    expect(find.text('ファイル'), findsNothing);
    expect(find.text('PC音声'), findsNothing);
    expect(find.text('原音と比較'), findsNothing);
    expect(find.text('宇多田ヒカル'), findsNothing);
    expect(find.textContaining('DPX-7000MD  /'), findsNothing);
    await tester.tap(find.text('機器 / 設定'));
    await advance(tester, 6);
    expect(find.text('操作音 / BEEP'), findsOneWidget);
    expect(find.text('DSP設定'), findsOneWidget);
    await tester.tap(find.text('ユーザーEQ'));
    await advance(tester, 8);
    expect(find.byType(Slider), findsNWidgets(9));
    expect(tester.widget<Slider>(find.byType(Slider).first).max, 9);
    expect(
      tester.getCenter(find.byType(Slider).first).dy,
      lessThan(tester.getRect(find.byType(Dialog)).bottom),
    );
    await tester.runAsync(() => save(key, 'settings_touch'));
    await tester.tap(find.text('機器 / 診断'));
    await advance(tester, 8);
    expect(find.text('この出力機器をDSPに登録'), findsNothing);
    expect(find.text('新しい既定出力機器は自動登録します。'), findsOneWidget);
    expect(find.text('反映'), findsNothing);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    lab.dispose();
  });

  testWidgets(
    'startup fullscreen and repeated resize fill the window without resetting playback',
    (tester) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = const Size(1920, 1080);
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
      await advance(tester, 70);
      final analyzer = tester
          .widget<SpectrumDisplay>(find.byType(SpectrumDisplay))
          .analyzer;
      final opening = analyzer.opening;
      double? wideButtonHeight;
      for (final size in [
        const Size(1920, 1080),
        const Size(1100, 660),
        const Size(2560, 1080),
        const Size(800, 480),
        const Size(1920, 1080),
      ]) {
        tester.view.physicalSize = size;
        await tester.pump();
        final display = tester.getRect(find.byType(SpectrumDisplay));
        expect(display.left, closeTo(23, 1));
        expect(display.right, closeTo(size.width - 23, 1));
        final eq = tester.getRect(find.widgetWithText(FilledButton, 'EQ'));
        expect(eq.bottom, closeTo(size.height - 23, 1));
        expect(eq.top - display.bottom, inInclusiveRange(9, 26));
        expect(display.height, greaterThan(size.height * .70));
        if (size.width == 1920) {
          expect(display.width, greaterThan(1800));
          expect(display.height, greaterThan(900));
          expect(eq.height, greaterThan(100));
          wideButtonHeight = eq.height;
        }
        if (size.width == 800) {
          expect(eq.height, closeTo(64, .1));
          expect(wideButtonHeight, greaterThan(eq.height));
        }
        for (final label in ['音量＋', '音量−', '前の曲', '一時停止', '次の曲']) {
          final rect = tester.getRect(find.widgetWithText(FilledButton, label));
          expect(display.contains(rect.topLeft), isTrue);
          expect(display.contains(rect.bottomRight), isTrue);
        }
        expect(
          tester.widget<SpectrumDisplay>(find.byType(SpectrumDisplay)).analyzer,
          same(analyzer),
        );
        expect(analyzer.opening, same(opening));
        expect(opening.isFinished, isTrue);
        expect(lab.settings['eq_mode'], 'Flat');
        expect(lab.state['media']['playing'], isTrue);
        expect(tester.takeException(), isNull);
      }
      await tester.runAsync(() => save(key, 'window_fullscreen'));
      await tester.tap(find.text('ATT'));
      await tester.pump();
      expect(lab.calls, contains('media:att'));
      await tester.tap(find.text('ATT'));
      await tester.pump();
      expect(lab.state['media']['att'], isFalse);
      await tester.pumpWidget(const SizedBox());
      lab.dispose();
    },
  );
  testWidgets(
    'settings edit user EQ and key sound switch silences subsequent presses',
    (tester) async {
      tester.view.physicalSize = const Size(1280, 720);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final lab = TestLab();
      await tester.pumpWidget(CarSpectrumApp(controller: lab));
      await advance(tester, 55);
      await tester.tap(find.text('機器 / 設定'));
      await advance(tester, 8);
      await tester.tap(find.text('ユーザーEQ'));
      await advance(tester, 8);
      final slider = find.byType(Slider).first;
      await tester.ensureVisible(slider);
      await tester.pump();
      await tester.drag(slider, const Offset(0, -40));
      await advance(tester, 5);
      expect(lab.settings['eq_mode'], 'User');
      expect(lab.dspEnabled, isFalse);
      expect((lab.settings['eq_gains'] as List).first, greaterThan(0));
      final curve = List<num>.from(lab.settings['eq_gains']);
      await tester.tap(find.byType(Switch).first);
      await tester.pump();
      expect(lab.keySounds, isFalse);
      final sounds = lab.calls.where((c) => c == 'key_sound').length;
      await tester.tap(find.byTooltip('閉じる'));
      await advance(tester, 8);
      for (var i = 0; i < 3; i++) {
        await tester.tap(find.text('DSP'));
        await tester.pump();
        expect(find.byType(Dialog), findsNothing);
      }
      expect(lab.dspEnabled, isTrue);
      expect(lab.calls.where((c) => c == 'key_sound').length, sounds);
      expect(lab.settings['eq_gains'], curve);
      await tester.tap(find.text('EQ'));
      await advance(tester, 5);
      expect(lab.settings['eq_mode'], 'Rock');
      for (var i = 0; i < 5; i++) {
        await tester.tap(find.text('EQ'));
        await advance(tester, 5);
      }
      expect(lab.settings['eq_gains'], curve);
      expect(lab.calls.where((c) => c == 'key_sound').length, sounds);
      expect(find.byType(Dialog), findsNothing);
      await tester.tap(find.text('機器 / 設定'));
      await advance(tester, 8);
      await tester.tap(find.byType(Switch).first);
      await tester.pump();
      expect(lab.keySounds, isTrue);
      await tester.tap(find.byTooltip('閉じる'));
      await advance(tester, 8);
      expect(lab.calls.where((c) => c == 'key_sound').length, sounds + 1);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
      lab.dispose();
    },
  );
  testWidgets('changing EQ preset flushes an unfinished user edit first', (
    tester,
  ) async {
    final lab = TestLab();
    lab.eqBand(0, 6);
    await lab.eqMode('Rock');
    await tester.pump(const Duration(milliseconds: 200));
    expect(lab.settings['eq_mode'], 'Rock');
    await lab.eqMode('User');
    await tester.pump(const Duration(milliseconds: 200));
    expect((lab.settings['eq_gains'] as List).first, 6);
    lab.dispose();
  });
  testWidgets('render touch layout and independent layer controls', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(1280, 720);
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
    await tester.pump();
    await advance(tester, 24);
    await tester.runAsync(() => save(key, 'opening'));
    lab.onLevels?.call(List.generate(18, (i) => 0.22 + (i % 6) * 0.1));
    await advance(tester, 35);
    final display = tester.widget<SpectrumDisplay>(
      find.byType(SpectrumDisplay),
    );
    expect(display.timeText, '02:35 / 05:28');
    await tester.runAsync(() => save(key, 'ui'));
    await tester.tap(find.text('SPEANA'));
    await advance(tester, 8);
    expect(find.byType(Dialog), findsNothing);
    expect(lab.state['display']['mode'], 'boomerang');
    await tester.tap(find.text('機器 / 設定'));
    await advance(tester, 8);
    await tester.tap(find.text('スペアナ / 表示'));
    await advance(tester, 8);
    expect(find.text('スペアナ / クロスライト'), findsOneWidget);
    expect(find.text('Heart Attack'), findsNothing);
    await lab.command('display', {
      'mode': 'custom',
      'blue_pattern': 6,
      'white_pattern': 6,
    });
    await advance(tester, 5);
    expect(display.analyzer.frame.pattern(true), 6);
    expect(display.analyzer.frame.pattern(false), inInclusiveRange(0, 5));
    await tester.tap(find.byTooltip('閉じる'));
    await advance(tester, 6);
    lab.onLevels?.call(List.filled(18, 0));
    await advance(tester, 130);
    expect(display.analyzer.frame.peaks.every((v) => v == 0), isTrue);
    expect(
      display.analyzer.frame.history.every((h) => h.every((v) => v == 0)),
      isTrue,
    );
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    lab.dispose();
  });
  test('media text handles Japanese, pause, seeking and missing timeline', () {
    final lab = TestLab();
    final media = lab.state['media'] as Map;
    media['title'] = '丸の内サディスティック';
    media['playing'] = false;
    expect(MediaText.fromState(lab.state).title, '丸の内サディスティック');
    expect(MediaText.fromState(lab.state).time, '02:35 / 05:28');
    media['position'] = 20;
    expect(MediaText.fromState(lab.state).time, startsWith('00:20'));
    media['timeline_available'] = false;
    expect(MediaText.fromState(lab.state).time, startsWith('--:--'));
    media['available'] = false;
    expect(MediaText.fromState(lab.state).title, 'PC AUDIO');
    lab.dispose();
  });
  test(
    'every named pattern renders and OFF layers contain no animated cells',
    () async {
      final root = reportDirectory;
      final frame = SpectrumFrame(18)..silent = false;
      for (var i = 0; i < 18; i++) {
        frame.levels[i] = 0.25 + (i % 6) * 0.1;
        frame.peaks[i] = frame.levels[i] + 0.1;
        frame.starLevels[i] = frame.levels[i];
        frame.missiles[i] = frame.levels[i];
        for (var k = 0; k < 32; k++) {
          frame.history[k][i] = 0.25 + ((i + k) % 6) * 0.1;
        }
      }
      for (final mode in SpeAnaMode.values) {
        frame.speAnaMode = mode;
        final recorder = ui.PictureRecorder();
        VfdPainter(
          frame: frame,
          opening: OpeningSequence()..elapsed = 3,
          topText: mode.displayName,
          timeText: '02:35 / 05:28',
        ).paint(Canvas(recorder), const Size(1024, 500));
        final picture = recorder.endRecording();
        final image = await picture.toImage(1024, 500);
        if (root != null) {
          final data = await image.toByteData(format: ui.ImageByteFormat.png);
          await File('$root/dpx770_polish/${mode.name}.png')
              .writeAsBytes(data!.buffer.asUint8List());
        }
        image.dispose();
        picture.dispose();
      }
      frame.speAnaMode = SpeAnaMode.custom;
      frame.bluePattern = 7;
      frame.whitePattern = 6;
      final masks = Crosslight(frame);
      for (var x = 0; x < 18; x++) {
        for (var y = 0; y < VfdConfig.segmentsPerBand; y++) {
          expect(masks.lit(frame.pattern(false), x, y, false), false);
          expect(masks.lit(frame.pattern(true), x, y, true), false);
        }
      }
    },
  );
  testWidgets('dolphin clock runs in silence while spectrum stays dark', (
    tester,
  ) async {
    final lab = TestLab();
    lab.state['display']['top_mode'] = 'dolphin';
    await tester.pumpWidget(CarSpectrumApp(controller: lab));
    await tester.pump();
    await advance(tester, 80);
    final display = tester.widget<SpectrumDisplay>(
      find.byType(SpectrumDisplay),
    );
    final time = display.analyzer.frame.animTime;
    await advance(tester, 10);
    expect(display.analyzer.frame.animTime, greaterThan(time));
    expect(display.analyzer.frame.showDolphin, true);
    expect(display.analyzer.frame.levels.every((v) => v == 0), true);
    expect(display.analyzer.frame.dolphin.time, greaterThan(0));
    await tester.tap(find.text('DISP'));
    await tester.pump();
    expect(lab.state['display']['top_mode'], 'clock');
    expect(
      tester.widget<SpectrumDisplay>(find.byType(SpectrumDisplay)).topText,
      matches(r'^\d{2}/\d{2} \d{2}:\d{2}$'),
    );
    await tester.tap(find.text('DISP'));
    await tester.pump();
    expect(lab.state['display']['top_mode'], 'track');
    lab.onLevels?.call(List.filled(18, 0.2));
    await advance(tester, 260);
    expect(display.analyzer.frame.showDolphin, false);
    expect(lab.state['display']['top_mode'], 'track');
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    lab.dispose();
  });
  testWidgets(
    'missing Apple Music disables only transport, retains output volume',
    (tester) async {
      final lab = TestLab();
      lab.state['media'] = {
        'available': false,
        'volume_available': true,
        'volume': 0.4,
      };
      await tester.pumpWidget(CarSpectrumApp(controller: lab));
      await tester.pump();
      expect(
        tester
            .widget<FilledButton>(find.widgetWithText(FilledButton, '再生'))
            .onPressed,
        isNull,
      );
      expect(
        tester
            .widget<FilledButton>(find.widgetWithText(FilledButton, '前の曲'))
            .onPressed,
        isNull,
      );
      expect(
        tester
            .widget<FilledButton>(find.widgetWithText(FilledButton, '音量−'))
            .onPressed,
        isNotNull,
      );
      await tester.pumpWidget(const SizedBox());
      lab.dispose();
    },
  );

  testWidgets(
    'DSP EQ and spectrum notices expire and return to the selected header',
    (tester) async {
      final lab = TestLab();
      lab.state['display']['top_mode'] = 'dolphin';
      await tester.pumpWidget(CarSpectrumApp(controller: lab));
      await advance(tester, 55);
      SpectrumDisplay display() =>
          tester.widget<SpectrumDisplay>(find.byType(SpectrumDisplay));
      await tester.tap(find.text('DSP'));
      await advance(tester, 2);
      expect(display().noticeText, 'Concert Hall');
      await advance(tester, 40);
      lab.notifyListeners();
      await advance(tester, 22);
      expect(display().noticeText, isNull);
      expect(display().analyzer.frame.showDolphin, true);
      await tester.tap(find.text('EQ'));
      await advance(tester, 2);
      expect(display().noticeText, 'User');
      await tester.tap(find.text('SPEANA'));
      await advance(tester, 2);
      expect(display().noticeText, 'Boomerang');
      await advance(tester, 61);
      expect(display().noticeText, isNull);
      expect(lab.state['display']['top_mode'], 'dolphin');
      await tester.pumpWidget(const SizedBox());
      lab.dispose();
    },
  );

  test(
    'welcome uses the same authored dot cells as the normal title',
    () async {
      final opening = OpeningSequence()..elapsed = 1.2;
      final dots = DotText.cached('welcome')!;
      final recorder = ui.PictureRecorder();
      VfdPainter(
        frame: SpectrumFrame(18),
        opening: opening,
        topText: 'PC AUDIO',
      ).paint(Canvas(recorder), const Size(820, 400));
      final picture = recorder.endRecording();
      final image = await picture.toImage(820, 400);
      final bytes = (await image.toByteData(
        format: ui.ImageByteFormat.rawRgba,
      ))!;
      final pitch = 34 / (dots.rows + 1);
      final dot = pitch * 0.76;
      final left = 820 * .505 - dots.columns * pitch / 2;
      final top = 400 * .16 - ((dots.rows - 1) * pitch + dot) / 2;
      for (var y = 0; y < dots.rows; y++) {
        for (var x = 0; x < dots.columns; x++) {
          final px = (left + x * pitch + dot / 2).floor();
          final py = (top + y * pitch + dot / 2).floor();
          final offset = (py * 820 + px) * 4;
          final bright =
              bytes.getUint8(offset) +
                  bytes.getUint8(offset + 1) +
                  bytes.getUint8(offset + 2) >
              500;
          expect(
            bright,
            dots.cells[y * dots.columns + x] != 0,
            reason: 'welcome cell $x,$y',
          );
        }
      }
      image.dispose();
      picture.dispose();
    },
  );

  testWidgets(
    'volume notice waits for actual feedback, renews and returns to selected header',
    (tester) async {
      final lab = TestLab()..deferVolume = true;
      lab.state['display']['top_mode'] = 'dolphin';
      final key = GlobalKey();
      await tester.pumpWidget(
        RepaintBoundary(
          key: key,
          child: CarSpectrumApp(controller: lab),
        ),
      );
      await tester.pump();
      await advance(tester, 60);
      SpectrumDisplay display() =>
          tester.widget<SpectrumDisplay>(find.byType(SpectrumDisplay));
      expect(find.textContaining('40%'), findsNothing);
      await tester.tap(find.text('音量＋'));
      await tester.pump();
      expect(display().noticeText, isNull);
      lab.volumeResult(0.55);
      await tester.pump();
      expect(display().noticeText, 'Volume55');
      await tester.runAsync(() => save(key, 'volume'));
      await advance(tester, 40);
      lab.notifyListeners(); // Repeated metadata must not extend the notice.
      await tester.pump();
      await advance(tester, 22);
      expect(display().noticeText, isNull);
      expect(display().analyzer.frame.showDolphin, true);
      lab.volumeSerial = 0;
      lab.state['media']['volume_feedback'] = {'serial': 0};
      lab.notifyListeners();
      await tester.pump();
      lab.volumeResult(0.5);
      await tester.pump();
      await advance(tester, 40);
      lab.volumeResult(0.45);
      await tester.pump();
      await advance(tester, 40);
      expect(display().noticeText, 'Volume45');
      await lab.command('display', {'top_mode': 'track'});
      await tester.pump();
      await advance(tester, 22);
      expect(display().noticeText, isNull);
      expect(display().analyzer.frame.showDolphin, false);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
      lab.dispose();
    },
  );

  test('one dolphin dives with moving spray, then the spray clears', () {
    final dolphin = Dolphin(random: math.Random(7));
    dolphin.advance(dolphin.duration * 0.5);
    final xs = [
      for (var x = 0; x < 96; x++)
        for (var y = 0; y < 16; y++)
          if (dolphin.lit(x, y)) x,
    ];
    expect(xs, isNotEmpty);
    expect(xs.last - xs.first, lessThan(32));
    List<bool> spray() => [
      for (var x = 0; x < 96; x++)
        for (var y = 0; y < 16; y++) dolphin.splash(x, y),
    ];
    dolphin.advance(dolphin.duration * 0.5 + 0.1);
    expect(dolphin.visible, false);
    expect(spray().any((v) => v), true);
    final before = spray();
    dolphin.advance(0.15);
    expect(spray(), isNot(before));
    dolphin.advance(0.96);
    expect(spray().any((v) => v), false);
  });

  test(
    'dolphin varies direction, action and timing without render randomness',
    () {
      final a = Dolphin(random: math.Random(42));
      final b = Dolphin(random: math.Random(42));
      final actions = <DolphinMotion>{},
          directions = <int>{},
          waits = <double>{};
      for (var i = 0; i < 40; i++) {
        actions.add(a.motion);
        directions.add(a.direction);
        waits.add(a.wait);
        final elapsed = a.duration + a.wait + 0.001;
        a.advance(elapsed);
        for (var j = 0; j < 200; j++) {
          a.lit(j % 96, j % 16);
        }
        b.advance(elapsed);
        expect(a.startX, b.startX);
        expect(a.motion, b.motion);
        expect(a.time, b.time);
      }
      expect(actions.length, 3);
      expect(directions.length, 2);
      expect(waits.length, 40);
    },
  );

  testWidgets('web playback controls work without a Windows media session', (
    tester,
  ) async {
    final lab = TestLab();
    lab.state['media']['available'] = false;
    lab.state['media']['can_toggle'] = false;
    lab.state['media']['can_next'] = false;
    lab.state['media']['can_previous'] = false;
    var playing = true, next = true;
    final scripts = <String>[];
    final music = MusicController(
      execute: (script) async {
        scripts.add(script);
        if (script.contains('const action = "toggle"')) playing = !playing;
        return {
          'available': true,
          'playing': playing,
          'can_toggle': true,
          'can_previous': true,
          'can_next': next,
          'title': 'WEB SONG',
          'command_ok': true,
        };
      },
    );
    await music.poll();
    await tester.pumpWidget(
      MaterialApp(
        home: VfdScreen(controller: lab, musicController: music),
      ),
    );
    await tester.pump();
    lab.calls.clear();
    await tester.tap(find.text('一時停止'));
    await tester.pump();
    expect(playing, false);
    expect(find.text('再生'), findsOneWidget);
    await tester.tap(find.text('前の曲'));
    await tester.pump();
    await tester.tap(find.text('次の曲'));
    await tester.pump();
    expect(scripts.any((s) => s.contains('const action = "previous"')), true);
    expect(scripts.any((s) => s.contains('const action = "next"')), true);
    expect(lab.calls.where((c) => c.startsWith('media:')), isEmpty);
    await tester.tap(find.text('音量＋'));
    await tester.pump();
    expect(lab.calls, contains('media:volume_up'));
    next = false;
    await music.poll();
    await tester.pump();
    final button = tester.widget<FilledButton>(
      find.ancestor(of: find.text('次の曲'), matching: find.byType(FilledButton)),
    );
    expect(button.onPressed, isNull);
    expect(music.media({'available': true, 'playing': true})['web'], true);
    await tester.pumpWidget(const SizedBox());
    music.dispose();
    lab.dispose();
  });

  test('Japanese and mixed song titles have centered dot pixels', () async {
    final root = reportDirectory;
    for (final title in ['丸の内サディスティック', '宇多田ヒカル First Love', 'Automatic']) {
      final dots = await DotText.prepare(title);
      expect(dots.cells.any((v) => v != 0), true);
      expect(dots.rows, title == 'Automatic' ? 7 : 16);
      final recorder = ui.PictureRecorder();
      const area = Rect.fromLTWH(12, 8, 488, 80);
      dots.paint(Canvas(recorder), area, Colors.white);
      final picture = recorder.endRecording();
      final image = await picture.toImage(512, 96);
      final bytes = (await image.toByteData(
        format: ui.ImageByteFormat.rawRgba,
      ))!;
      var left = 512, right = -1;
      for (var x = 0; x < 512; x++) {
        for (var y = 0; y < 96; y++) {
          if (bytes.getUint8((y * 512 + x) * 4 + 3) > 128) {
            if (x < left) left = x;
            if (x > right) right = x;
          }
        }
      }
      expect(((left + right + 1) / 2 - area.center.dx).abs(), lessThan(1.6));
      if (root != null) {
        final png = await image.toByteData(format: ui.ImageByteFormat.png);
        await File(
          '$root/dpx770_polish/title_${title == 'Automatic'
              ? 'english'
              : title.contains('First')
              ? 'mixed'
              : 'japanese'}.png',
        ).writeAsBytes(png!.buffer.asUint8List());
      }
      image.dispose();
      picture.dispose();
    }
  });
}
