import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:car_spectrum/controllers/source_controller.dart';
import 'package:car_spectrum/controllers/radio_catalog.dart';
import 'package:car_spectrum/models/radio_station.dart';
import 'package:car_spectrum/models/music_service.dart';
import 'package:car_spectrum/painters/dot_text.dart';

import 'source_test.dart' show SilentMusic, directory;
import 'integration_test.dart' show reportDirectory;

String communityFixture() =>
    '<script id="__NEXT_DATA__" type="application/json">${jsonEncode({
      'props': {
        'pageProps': {
          'stations': [
            {
              'list': [
                {'id': 'fmedogawa', 'name': 'ＦＭえどがわ', 'prefecture': '東京都', 'browserPlayer': true},
                {'id': 'shibuyanoradio', 'name': '渋谷のラジオ', 'prefecture': '東京都', 'browserPlayer': true},
                {'id': 'iruka', 'name': 'FMいるか', 'prefecture': '北海道', 'browserPlayer': true},
                {'id': '../bad', 'name': 'invalid', 'prefecture': '東京都', 'browserPlayer': true},
                {'id': 'unavailable', 'name': 'unavailable', 'prefecture': '東京都', 'browserPlayer': false},
              ],
            },
          ],
        },
      },
    })}</script>';

class LiveHttp extends HttpOverrides {}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  test(
    'native tuning starts real FM and AM without WebView or external browser',
    () async {
      final music = SilentMusic();
      final played = <Map<String, dynamic>>[];
      final sources = SourceController(
        music: music,
        persist: false,
        radioCommand: (method, params) async {
          played.add({'method': method, ...params});
        },
        catalog: RadioCatalog(
          fetch: (_) async => directory,
          fetchCommunity: () async => communityFixture(),
        ),
      );
      await sources.cycle();
      expect(played.single, {
        'method': 'radio_play',
        'id': 'FMT',
        'name': 'TOKYO FM',
        'service': 'radiko',
      });
      final stale = sources.media({
        'app_id': 'AppleMusic.exe',
        'available': true,
        'playing': true,
        'can_toggle': true,
        'volume_available': true,
      });
      expect(stale['can_toggle'], false);
      expect(stale['playing'], false);
      expect(stale['radio'], true);
      expect(stale['volume_available'], true);
      expect(music.pages.where((p) => p.contains('radiko')), isEmpty);
      await sources.setFmService('jcba');
      expect(sources.bandStations.length, 2);
      expect(played.last['id'], 'fmedogawa');
      expect(played.last['service'], 'jcba');
      await sources.tune(1);
      expect(played.last['id'], 'shibuyanoradio');
      expect(played[played.length - 2]['method'], 'radio_stop');
      await sources.cycle();
      expect(sources.source, 'AM');
      expect(played.last['id'], 'TBS');
      expect(played.last['service'], 'radiko');
      await sources.cycle();
      expect(sources.isRadio, false);
      expect(music.service, MusicService.apple);
      await sources.cycle();
      expect(played.last['id'], 'fmedogawa');
      await sources.tune(1);
      expect(played.last['id'], 'shibuyanoradio');
      sources.updatePlayback({'status': 'playing', 'playing': true});
      final count = played.length;
      await sources.openRadio();
      expect(played.length, count);
      sources.updatePlayback({'status': 'error', 'error': 'offline'});
      await sources.openRadio();
      expect(played.last['id'], 'shibuyanoradio');
      expect(played.last['method'], 'radio_play');
      expect(
        music.pages.where(
          (p) => p.contains('jcbasimul') || p.contains('radiko'),
        ),
        isEmpty,
      );
      await sources.setRegion(5);
      expect(sources.station, isNull);
      expect(sources.error, contains('配信局はありません'));
      expect(sources.canReconnect, false);
      sources.dispose();
      music.dispose();
    },
  );

  test(
    'directory format changes fail explicitly instead of fake empty stations',
    () {
      expect(
        () => RadioStation.parseCommunity('<html>offline</html>', 13),
        throwsFormatException,
      );
      expect(
        RadioStation.parseCommunity(communityFixture(), 1).single.id,
        'iruka',
      );
    },
  );

  test(
    'real Japanese font retains separate strokes and retro Latin glyphs',
    () async {
      final font = File('C:/Windows/Fonts/msgothic.ttc');
      if (!font.existsSync()) return;
      final loader = FontLoader('MS Gothic')
        ..addFont(font.readAsBytes().then((b) => ByteData.sublistView(b)));
      await loader.load();
      final recorder = ui.PictureRecorder();
      final canvas = Canvas(recorder);
      canvas.drawColor(const Color(0xFF080B15), BlendMode.src);
      const samples = [
        '音楽 東京都 放送局',
        '宇多田ヒカル / First Love',
        '丸の内サディスティック',
        'PC AUDIO / WELCOME',
      ];
      for (var i = 0; i < samples.length; i++) {
        final text = await DotText.prepare(samples[i]);
        text.marquee(
          canvas,
          Rect.fromLTWH(24, 12 + i * 65, 912, 44),
          const Color(0xFFD5F8FF),
          seconds: 0,
        );
        if (i < 3) expect(text.rows, 16);
      }
      final east = await DotText.prepare('東');
      final music = await DotText.prepare('音');
      expect(east.cells, isNot(orderedEquals(music.cells)));
      // 16-row glyphs retain more distinct stroke columns than the former 7x7 map.
      expect(
        [
          for (var x = 0; x < 16; x++)
            if ([for (var y = 0; y < 16; y++) east.cells[y * 16 + x]]
                .any((v) => v != 0))
              x,
        ].length,
        greaterThan(7),
      );
      final picture = recorder.endRecording();
      final image = await picture.toImage(960, 272);
      final png = await image.toByteData(format: ui.ImageByteFormat.png);
      final folder = Directory('${reportDirectory!}/radio_text')
        ..createSync(recursive: true);
      await File('${folder.path}/japanese_dots.png')
          .writeAsBytes(png!.buffer.asUint8List());
      image.dispose();
      picture.dispose();
    },
  );

  test('live official station directories', () async {
    if (Platform.environment['CAR_DSP_NETWORK_TEST'] != '1') return;
    final catalog = RadioCatalog();
    final radiko = await HttpOverrides.runWithHttpOverrides(
      () => catalog.load(13),
      LiveHttp(),
    );
    final jcba = await HttpOverrides.runWithHttpOverrides(
      () => catalog.loadCommunity(13),
      LiveHttp(),
    );
    expect(radiko.any((s) => s.band == 'AM'), true);
    expect(radiko.any((s) => s.band == 'FM'), true);
    expect(jcba.any((s) => s.id == 'fmedogawa'), true);
    final folder = Directory('${reportDirectory!}/radio_text')
      ..createSync(recursive: true);
    await File('${folder.path}/catalog_check.json').writeAsString(
      jsonEncode({
        'checked_at': DateTime.now().toIso8601String(),
        'radiko_tokyo': [
          for (final s in radiko) {'id': s.id, 'band': s.band, 'name': s.name},
        ],
        'jcba_tokyo': [
          for (final s in jcba) {'id': s.id, 'name': s.name, 'url': s.url},
        ],
      }),
    );
  });
}
