import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:car_spectrum/controllers/embedded_frames.dart';
import 'package:car_spectrum/audio/spectrum_analyzer.dart';
import 'package:car_spectrum/controllers/music_controller.dart';
import 'package:car_spectrum/controllers/lab_controller.dart';
import 'package:car_spectrum/widgets/deck_panel.dart';
import 'package:car_spectrum/widgets/display_controls.dart';
import 'package:car_spectrum/widgets/spectrum_display.dart';
import 'package:car_spectrum/screens/vfd_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

Uint8List packet(
  Uint8List pixels,
  int width,
  int height, {
  Map<String, dynamic> extra = const {},
}) {
  final meta = utf8.encode(
    jsonEncode({
      'version': 1,
      'model': 'dpx9000',
      'epoch': 3,
      'width': width,
      'height': height,
      'row_bytes': width * 4,
      'format': 'BGRA8888',
      ...extra,
    }),
  );
  final bytes = Uint8List(4 + meta.length + pixels.length);
  ByteData.sublistView(bytes).setUint32(0, meta.length, Endian.little);
  bytes.setRange(4, 4 + meta.length, meta);
  bytes.setRange(4 + meta.length, bytes.length, pixels);
  return bytes;
}

/// Use a real loopback client for the transport regression, bypassing test mocks.
class LoopbackHttp extends HttpOverrides {}

class WaitingLab extends LabController {
  WaitingLab() : super(startBackend: true);

  @override
  Future<void> connect() async {}
}

/// Capture display-only settings without starting audio or a backend process.
class DisplaySettingsLab extends LabController {
  DisplaySettingsLab() : super(startBackend: false);
  Map<String, dynamic>? displayPatch;

  @override
  Future<void> command(
    String method, [
    Map<String, dynamic> params = const {},
  ]) async {
    if (method == 'display') displayPatch = params;
  }
}

void main() {
  testWidgets('Artist switch is available on all three deck images', (
    tester,
  ) async {
    for (final model in ['dpx770', 'dpx9000', 'dpx910']) {
      final lab = DisplaySettingsLab()
        ..ready = true
        ..state = {
          'display': {'model': model, 'show_artist': true},
        };
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: DisplayControls(lab: lab)),
        ),
      );
      await tester.ensureVisible(find.text('曲名 / アーティスト名'));
      await tester.pumpAndSettle();
      final setting = find.widgetWithText(SwitchListTile, '曲名 / アーティスト名');
      expect(tester.widget<SwitchListTile>(setting).value, isTrue);
      await tester.tap(setting);
      await tester.pump();
      expect(lab.displayPatch, {'show_artist': false}, reason: model);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
      lab.dispose();
    }
  });
  testWidgets('Saved image loading never flashes the default 770 artwork', (
    tester,
  ) async {
    final lab = WaitingLab();
    await tester.pumpWidget(MaterialApp(home: VfdScreen(controller: lab)));
    await tester.pump();
    expect(find.text('表示を準備しています…'), findsOneWidget);
    expect(find.byType(SpectrumDisplay), findsNothing);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    lab.dispose();
  });
  test(
    'Covered display defers opening frames and tolerates a long settings visit',
    () async {
      await HttpOverrides.runWithHttpOverrides(() async {
        final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
        final connected = Completer<void>();
        final first = Completer<void>(),
            second = Completer<void>(),
            decoded = Completer<void>();
        final frames = EmbeddedFrames();
        final sockets = <WebSocket>[];
        var requests = 0, failures = 0;
        frames.onFailure = () => failures++;
        frames.addListener(() {
          if (frames.received > 0 && !decoded.isCompleted) decoded.complete();
        });
        final subscription = server.listen((request) async {
          final socket = await WebSocketTransformer.upgrade(request);
          sockets.add(socket);
          connected.complete();
          socket.listen((_) {
            requests++;
            frames.setVisible(false);
            socket.add(packet(Uint8List.fromList(List.filled(16, 255)), 2, 2));
            if (requests == 1) first.complete();
            if (requests == 2) second.complete();
          });
        });
        try {
          frames.setVisible(false);
          frames.viewport(2, 2);
          frames.configure({
            'url': 'ws://127.0.0.1:${server.port}/frames',
            'model': 'dpx9000',
            'epoch': 3,
          });
          await connected.future.timeout(const Duration(seconds: 3));
          await Future<void>.delayed(const Duration(milliseconds: 8200));
          expect(requests, 0);
          expect(failures, 0);
          frames.setVisible(true);
          await first.future.timeout(const Duration(seconds: 3));
          await decoded.future.timeout(const Duration(seconds: 3));
          await Future<void>.delayed(const Duration(milliseconds: 100));
          expect(requests, 1);
          frames.setVisible(true);
          await second.future.timeout(const Duration(seconds: 3));
          expect(failures, 0);
        } finally {
          frames.dispose();
          for (final socket in sockets) {
            await socket.close();
          }
          await server.close(force: true);
          await subscription.cancel();
        }
      }, LoopbackHttp());
    },
  );
  test('Malformed image sizes and lengths fail before native allocation', () {
    expect(() => EmbeddedFrames.header(Uint8List(2)), throwsFormatException);
    for (final extra in [
      {'width': 4000},
      {'height': -1},
      {'row_bytes': 30},
      {'version': 2},
    ]) {
      expect(
        () => EmbeddedFrames.header(packet(Uint8List(16), 2, 2, extra: extra)),
        throwsFormatException,
      );
    }
    expect(
      () => EmbeddedFrames.header(packet(Uint8List(12), 2, 2)),
      throwsFormatException,
    );
  });

  test('Device artwork survives BGRA transport with identical active pixels', () async {
    final root = Platform.environment['CAR_DSP_ROOT'];
    final inputs = [
      File(
        root != null
            ? '$root/src/car_dsp_lab/assets/dpx910/selected_skin.png'
            : '${Directory.current.resolveSymbolicLinksSync()}/../../assets/dpx910/selected_skin.png',
      ),
    ];
    if (root != null) {
      for (final model in ['dpx9000', 'dpx910']) {
        final actual = File(
          '$root/reports/embedded_spectrum_20261115/${model}_aux.png',
        );
        if (actual.existsSync()) inputs.add(actual);
      }
    }
    final outcomes = <Map<String, dynamic>>[];
    for (final file in inputs) {
      final codec = await ui.instantiateImageCodec(await file.readAsBytes());
      final source = (await codec.getNextFrame()).image;
      final original = (await source.toByteData(
        format: ui.ImageByteFormat.rawRgba,
      ))!.buffer.asUint8List();
      final bgra = Uint8List.fromList(original);
      for (var p = 0; p < bgra.length; p += 4) {
        final red = bgra[p];
        bgra[p] = bgra[p + 2];
        bgra[p + 2] = red;
      }
      final decoded = await EmbeddedFrames.decodePixels(
        packet(bgra, source.width, source.height),
      );
      final restored = (await decoded.toByteData(
        format: ui.ImageByteFormat.rawRgba,
      ))!.buffer.asUint8List();
      var differing = 0, active = 0;
      for (var p = 0; p < original.length; p += 4) {
        if (original[p] > 32 || original[p + 1] > 32 || original[p + 2] > 32) {
          active++;
        }
        if (original[p] != restored[p] ||
            original[p + 1] != restored[p + 1] ||
            original[p + 2] != restored[p + 2]) {
          differing++;
        }
      }
      expect(differing, 0, reason: file.path);
      expect(active, greaterThan(1000));
      outcomes.add({
        'source': file.path.split('/').last,
        'active_pixels': active,
        'differing_pixels': differing,
        'pixel_agreement': 1.0,
      });
      decoded.dispose();
      source.dispose();
      codec.dispose();
    }
    final output = Platform.environment['CAR_DSP_REPORT_DIR'];
    if (output != null) {
      final report = File('$output/embedded_spectrum/pixel_transport.json');
      await report.parent.create(recursive: true);
      await report.writeAsString(jsonEncode(outcomes));
    }
  });

  testWidgets(
    'Every desktop button retains its rectangle with inset device artwork',
    (tester) async {
      final records = <Map<String, dynamic>>[];
      for (final dpi in [1.0, 1.25, 1.5]) {
        for (final logical in [
          const Size(1086, 653),
          const Size(1280, 720),
          const Size(1920, 1080),
        ]) {
          tester.view.devicePixelRatio = dpi;
          tester.view.physicalSize = logical * dpi;
          final expected = <String, Rect>{};
          for (final model in ['dpx770', 'dpx9000', 'dpx910']) {
            Widget key(String label) =>
                FilledButton(onPressed: () {}, child: Text(label));
            await tester.pumpWidget(
              MaterialApp(
                home: Scaffold(
                  body: Padding(
                    padding: const EdgeInsets.all(23),
                    child: DeckPanel(
                      insetDisplay: model != 'dpx770',
                      display: const ColoredBox(
                        color: Colors.black,
                        key: ValueKey('artwork'),
                      ),
                      radioUp: key('FM+'),
                      radioDown: key('FM-'),
                      volumeUp: key('+'),
                      volumeDown: key('-'),
                      transport: [
                        for (final label in [
                          'Open',
                          'Previous',
                          'Play',
                          'Next',
                        ])
                          key(label),
                      ],
                      controls: [
                        for (final label in [
                          'Settings',
                          'EQ',
                          'DSP',
                          'SPEANA',
                          'DISP',
                          'ATT',
                          'SRC',
                        ])
                          key(label),
                      ],
                    ),
                  ),
                ),
              ),
            );
            await tester.pump();
            expect(tester.takeException(), isNull);
            for (final label in [
              'FM+',
              'FM-',
              '+',
              '-',
              'Open',
              'Previous',
              'Play',
              'Next',
              'Settings',
              'EQ',
              'DSP',
              'SPEANA',
              'DISP',
              'ATT',
              'SRC',
            ]) {
              final rect = tester.getRect(
                find.widgetWithText(FilledButton, label),
              );
              if (model == 'dpx770') {
                expected[label] = rect;
              } else {
                expect(
                  rect,
                  expected[label],
                  reason: '$model $logical $dpi $label',
                );
              }
            }
            if (model != 'dpx770') {
              final art = tester.getRect(find.byKey(const ValueKey('artwork')));
              for (final button in expected.values) {
                expect(art.overlaps(button), isFalse);
              }
            }
            records.add({
              'model': model,
              'logical_size': [logical.width, logical.height],
              'dpi': dpi,
              'buttons_unchanged': true,
            });
          }
        }
      }
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
      final output = Platform.environment['CAR_DSP_REPORT_DIR'];
      if (output != null) {
        final report = File('$output/embedded_spectrum/button_rectangles.json');
        report.parent.createSync(recursive: true);
        report.writeAsStringSync(jsonEncode(records));
      }
    },
  );

  test('Web title never borrows a native player timeline', () async {
    final music = MusicController(
      execute: (_) async => {
        'available': true,
        'title': 'Web only',
        'playing': true,
      },
    );
    await music.poll();
    final value = music.media({
      'available': true,
      'title': 'Native',
      'position': 123,
      'duration': 456,
      'timeline_available': true,
      'playing': false,
    });
    expect(value['title'], 'Web only');
    expect(value['position'], isNull);
    expect(value['timeline_available'], false);
    expect(value['app_id'], 'web:apple');
    music.dispose();
  });

  testWidgets(
    '770 opening replays relative to switch time and can be skipped',
    (tester) async {
      final analyzer = SpectrumAnalyzer(vsync: tester);
      await tester.pump(const Duration(seconds: 20));
      await tester.pump(const Duration(milliseconds: 50));
      analyzer.configureOpening(play: true);
      expect(analyzer.opening.elapsed, 0);
      await tester.pump(const Duration(milliseconds: 50));
      expect(analyzer.opening.elapsed, closeTo(.05, .01));
      analyzer.configureOpening(play: false);
      expect(analyzer.opening.isFinished, true);
      analyzer.dispose();
    },
  );
}
