import 'dart:async';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:car_spectrum/controllers/music_controller.dart';
import 'package:car_spectrum/controllers/source_controller.dart';
import 'package:car_spectrum/controllers/radio_catalog.dart';
import 'package:car_spectrum/models/music_service.dart';
import 'package:car_spectrum/models/radio_station.dart';
import 'package:car_spectrum/painters/dot_text.dart';
import 'package:car_spectrum/screens/vfd_screen.dart';
import 'package:car_spectrum/widgets/spectrum_display.dart';
import 'package:car_spectrum/widgets/deck_key.dart';

import 'integration_test.dart' show TestLab, advance, reportDirectory;

const directory =
    '<stations><station><id>FMT</id><name>TOKYO FM</name></station>'
    '<station><id>FMJ</id><name>J-WAVE</name></station>'
    '<station><id>TBS</id><name>TBSラジオ</name></station>'
    '<station><id>JOAK-FM</id><name>NHK FM（東京）</name></station>'
    '<station><id>JOIK</id><name>NHK AM（札幌）</name></station></stations>';

class SilentMusic extends MusicController {
  final pages = <String>[];
  @override
  Future<void> initialize() async {}
  @override
  Future<void> suspend() async {
    suspended = true;
    pages.add('stop');
    playback = {};
  }

  @override
  Future<void> openPage(MusicService target, {String? url}) async {
    await super.openPage(target, url: url);
    pages.add(pageUrl);
  }
}

class DirectCatalog extends RadioCatalog {
  DirectCatalog(this.items);
  final List<RadioStation> items;
  @override
  Future<List<RadioStation>> load(int region, {bool refresh = false}) async =>
      const [];
  @override
  Future<List<RadioStation>> loadCommunity(
    int region, {
    bool refresh = false,
  }) async => const [];
  @override
  Future<List<RadioStation>> loadDirect({bool refresh = false}) async => items;
}

void main() {
  test(
    'SRC order, radio bands, Auto, region, no tuner and persistence',
    () async {
      final folder = await Directory('${reportDirectory!}/ui_revision')
          .createTemp('source-');
      try {
        final music = SilentMusic();
        final fetched = <int>[];
        final sources = SourceController(
          music: music,
          settingsPath: '${folder.path}/source.json',
          catalog: RadioCatalog(
            fetch: (region) async {
              fetched.add(region);
              return directory;
            },
          ),
        );
        await sources.selectProvider(MusicService.spotify);
        expect(sources.label, 'Spotify');
        await sources.cycle();
        expect(sources.label, 'FM');
        expect(sources.station!.id, 'FMT');
        expect(sources.bandStations.map((s) => s.id), [
          'FMT',
          'FMJ',
          'JOAK-FM',
        ]);
        await sources.tune(1, automatic: true);
        expect(sources.station!.id, 'FMJ');
        expect(fetched, [13, 13]);
        await sources.cycle();
        expect(sources.label, 'AM');
        expect(sources.station!.id, 'TBS');
        expect(sources.bandStations.map((s) => s.id), ['TBS', 'JOIK']);
        await sources.setRegion(1);
        expect(fetched.last, 1);
        await sources.setReception('antenna');
        expect(sources.canTune, false);
        expect(music.pages.last, 'stop');
        final previous = music.pages.length;
        await sources.tune(1);
        expect(music.pages.length, previous);
        await sources.cycle();
        expect(sources.label, 'Spotify');
        final restored = SourceController(
          music: SilentMusic(),
          settingsPath: '${folder.path}/source.json',
        );
        await restored.load();
        expect(restored.provider, MusicService.spotify);
        expect(restored.region, 1);
        expect(restored.reception, 'antenna');
        expect(restored.source, 'app');
        restored.music.dispose();
        restored.dispose();
        sources.dispose();
        music.dispose();
      } finally {
        await folder.delete(recursive: true);
      }
    },
  );

  test(
    'slow radio lookup cannot route a second SRC tap or stale region',
    () async {
      final ready = Completer<String>();
      final music = SilentMusic();
      final sources = SourceController(
        music: music,
        persist: false,
        catalog: RadioCatalog(fetch: (_) => ready.future),
      );
      final first = sources.cycle();
      await Future<void>.delayed(Duration.zero);
      expect(sources.busy, true);
      await sources.cycle();
      await sources.setRegion(47);
      expect(sources.source, 'FM');
      expect(sources.region, 13);
      ready.complete(directory);
      await first;
      expect(sources.busy, false);
      expect(sources.station?.id, 'FMT');
      expect(music.pages.where((p) => p.contains('radiko')), isEmpty);
      sources.dispose();
      music.dispose();
    },
  );

  test(
    'offline catalog recovers and rejects unsafe station identifiers',
    () async {
      var online = false;
      final music = SilentMusic();
      final sources = SourceController(
        music: music,
        persist: false,
        catalog: RadioCatalog(
          fetch: (_) async {
            if (!online) throw const SocketException('offline');
            return directory;
          },
        ),
      );
      await sources.cycle();
      expect(sources.error, isNotNull);
      expect(sources.busy, false);
      online = true;
      await sources.tune(1, automatic: true);
      expect(sources.error, isNull);
      expect(sources.station, isNotNull);
      expect(
        RadioStation.parse(
          '<stations><station><id>../../bad</id><name>bad</name></station></stations>',
        ),
        isEmpty,
      );
      sources.dispose();
      music.dispose();
    },
  );

  test('direct FM mode plays in-app without external browser', () async {
    final commands = <Map<String, dynamic>>[];
    final music = SilentMusic();
    final sources = SourceController(
      music: music,
      persist: false,
      radioCommand: (method, params) async =>
          commands.add({'method': method, ...params}),
      catalog: DirectCatalog([
        const RadioStation(
          'tokyo_direct',
          'TOKYO DIRECT FM',
          'FM',
          service: MusicService.direct,
          directStreamUrl: 'https://radio.example.com/live.aac',
        ),
      ]),
    );
    await sources.setFmService('direct');
    await sources.cycle();
    expect(sources.station?.id, 'tokyo_direct');
    expect(commands.last['method'], 'radio_play');
    expect(commands.last['url'], 'https://radio.example.com/live.aac');
    expect(commands.last['service'], 'direct');
    expect(music.pages, ['stop']);
    sources.dispose();
    music.dispose();
  });

  testWidgets(
    'new deck actions, SRC notice, and scroll settings remain responsive',
    (tester) async {
      final lab = TestLab();
      final music = SilentMusic();
      final sources = SourceController(
        music: music,
        persist: false,
        radioCommand: (method, params) => lab.command(method, params),
        catalog: RadioCatalog(fetch: (_) async => directory),
      );
      tester.view.physicalSize = const Size(1100, 660);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await tester.pumpWidget(
        MaterialApp(
          theme: ThemeData.dark(),
          home: VfdScreen(
            controller: lab,
            musicController: music,
            sourceController: sources,
          ),
        ),
      );
      await advance(tester, 55);
      SpectrumDisplay display() => tester.widget(find.byType(SpectrumDisplay));
      expect(display().topText, contains('/ 宇多田ヒカル'));
      expect(
        tester.getRect(find.text('Open')).bottom,
        lessThan(tester.getRect(find.text('前の曲')).top),
      );
      expect(
        tester.getRect(find.text('ラジオ＋')).bottom,
        lessThan(tester.getRect(find.text('音量＋')).top),
      );
      await tester.tap(find.text('SRC'));
      await advance(tester, 2);
      expect(display().noticeText, 'FM');
      await advance(tester, 65);
      expect(display().noticeText, isNull);
      expect(display().topText, 'TOKYO FM');
      final press = await tester.startGesture(
        tester.getCenter(find.text('ラジオ＋')),
      );
      await tester.pump(const Duration(milliseconds: 1050));
      await press.up();
      await advance(tester, 2);
      expect(sources.station!.id, 'FMJ');
      expect(lab.calls, contains('radio_play'));
      DeckKey key(String label) => tester.widget<DeckKey>(
        find.ancestor(of: find.text(label), matching: find.byType(DeckKey)),
      );
      expect(key('停止').onPressed, isNull);
      expect(key('再接続').onPressed, isNull);
      lab.state['radio'] = {'status': 'playing', 'playing': true};
      await lab.command('state');
      await advance(tester, 2);
      expect(key('再接続').onPressed, isNull);
      final stopCommands = lab.calls.where((c) => c == 'radio_stop').length;
      await tester.tap(find.text('停止'));
      await advance(tester, 2);
      expect(lab.calls.where((c) => c == 'radio_stop').length, stopCommands);
      lab.state['radio'] = {
        'status': 'error',
        'playing': false,
        'error': 'ネット接続できません',
      };
      await lab.command('state');
      await advance(tester, 2);
      expect(key('再接続').onPressed, isNotNull);
      final plays = lab.calls.where((c) => c == 'radio_play').length;
      await tester.tap(find.text('再接続'));
      await advance(tester, 2);
      expect(lab.calls.where((c) => c == 'radio_play').length, plays + 1);
      expect(find.byType(Dialog), findsNothing);
      await sources.setReception('antenna');
      await advance(tester, 2);
      expect(key('停止').onPressed, isNull);
      expect(key('再接続').onPressed, isNull);
      expect(display().topText, 'NO TUNER');

      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
      sources.dispose();
      music.dispose();
      lab.dispose();
    },
  );

  test(
    'reconnect only follows failure and refreshes an offline directory',
    () async {
      var online = false;
      final commands = <String>[];
      final music = SilentMusic();
      final sources = SourceController(
        music: music,
        persist: false,
        radioCommand: (method, _) async => commands.add(method),
        catalog: RadioCatalog(
          fetch: (_) async {
            if (!online) throw const SocketException('offline');
            return directory;
          },
        ),
      );
      await sources.cycle();
      expect(sources.canReconnect, true);
      online = true;
      await sources.openRadio();
      expect(sources.error, isNull);
      expect(commands.last, 'radio_play');
      expect(sources.canReconnect, false);
      for (final status in ['connecting', 'buffering', 'retrying', 'playing']) {
        sources.updatePlayback({'status': status});
        expect(sources.canReconnect, false);
        final count = commands.length;
        await sources.openRadio();
        expect(commands.length, count);
      }
      expect(sources.media({})['can_toggle'], false);
      sources.updatePlayback({'status': 'error', 'error': 'offline'});
      expect(sources.canReconnect, true);
      await sources.setReception('antenna');
      expect(sources.canReconnect, false);
      final count = commands.length;
      await sources.openRadio();
      expect(commands.length, count);
      sources.dispose();
      music.dispose();
    },
  );

  test(
    'marquee keeps a legible Japanese grid and clips long text at both ends',
    () async {
      final title = await DotText.prepare('夏の夜 / Artist とても長い曲名のテスト');
      expect(title.rows, 16);
      expect(title.columns, greaterThan(90));
      Future<List<int>> render(double seconds) async {
        final recorder = ui.PictureRecorder();
        title.marquee(
          Canvas(recorder),
          const Rect.fromLTWH(20, 10, 100, 32),
          Colors.white,
          seconds: seconds,
        );
        final picture = recorder.endRecording();
        final image = await picture.toImage(140, 52);
        final bytes = (await image.toByteData(
          format: ui.ImageByteFormat.rawRgba,
        ))!;
        final lit = <int>[];
        for (var y = 0; y < 52; y++) {
          for (var x = 0; x < 140; x++) {
            if (bytes.getUint8((y * 140 + x) * 4 + 3) > 0) {
              expect(x, inInclusiveRange(20, 119));
              expect(y, inInclusiveRange(10, 41));
              lit.add(y * 140 + x);
            }
          }
        }
        image.dispose();
        picture.dispose();
        return lit;
      }

      expect(await render(0), isNot(await render(5)));
      // ASCII glyphs keep the same cells when surrounded by Japanese text.
      final mixed = await DotText.prepare('日A');
      final ascii = DotText.cached('A')!;
      for (var y = 0; y < 7; y++) {
        for (var x = 0; x < 5; x++) {
          expect(
            mixed.cells[(y * 2 + 1) * mixed.columns + 18 + x * 2],
            ascii.cells[y * 5 + x] * 2,
          );
        }
      }
    },
  );
}
