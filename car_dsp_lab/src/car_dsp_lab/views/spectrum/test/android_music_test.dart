import 'dart:io';

import 'package:car_spectrum/controllers/android_backend.dart';
import 'package:car_spectrum/controllers/lab_controller.dart';
import 'package:car_spectrum/controllers/music_controller.dart';
import 'package:car_spectrum/controllers/radio_catalog.dart';
import 'package:car_spectrum/controllers/source_controller.dart';
import 'package:car_spectrum/models/music_service.dart';
import 'package:car_spectrum/models/radio_station.dart';
import 'package:car_spectrum/widgets/native_music_panel.dart';
import 'package:car_spectrum/widgets/music_panel.dart';
import 'package:car_spectrum/widgets/source_controls.dart';
import 'package:car_spectrum/widgets/control_panel.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

class NativeMusicBackend extends AndroidBackend {
  final calls = <Map<String, dynamic>>[];
  @override
  Future<Map<String, dynamic>> command(
    String method,
    Map<String, dynamic> params,
  ) async {
    calls.add({'method': method, ...params});
    return {
      'state': {
        'media': {'available': true, 'playing': true, 'title': 'TEST TRACK'},
      },
    };
  }
}

class OwnedRadioCatalog extends RadioCatalog {
  static const stations = [RadioStation('owned', 'TEST RADIO', 'FM')];
  @override
  Future<List<RadioStation>> load(int region, {bool refresh = false}) async =>
      stations;
  @override
  Future<List<RadioStation>> loadCommunity(
    int region, {
    bool refresh = false,
  }) async => stations;
}

class MusicHost extends StatefulWidget {
  const MusicHost({super.key, required this.music, required this.lab});
  final MusicController music;
  final LabController lab;
  @override
  State<MusicHost> createState() => _MusicHostState();
}

class _MusicHostState extends State<MusicHost> {
  @override
  void initState() {
    super.initState();
    widget.music.addListener(changed);
  }

  void changed() => setState(() {});
  @override
  void dispose() {
    widget.music.removeListener(changed);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) =>
      MusicPanel(music: widget.music, lab: widget.lab);
}

void main() {
  testWidgets(
    'Common DSP failure cannot silently enable compatibility reverb',
    (tester) async {
      final backend = NativeMusicBackend();
      final music = MusicController(androidBackend: backend);
      final lab = LabController(startBackend: false, androidBackend: backend)
        ..ready = true;
      lab.state = {
        'platform': 'android',
        'system_dsp': {
          'enabled': true,
          'installed': false,
          'connected': false,
          'message': '共通DSP未導入',
        },
        'user_settings': {'external_dsp': true},
      };
      await tester.pumpWidget(
        MaterialApp(
          home: NativeMusicPanel(music: music, lab: lab),
        ),
      );
      final compatibility = tester.widget<SwitchListTile>(
        find.widgetWithText(SwitchListTile, '外部DSP（端末出力全体・互換方式）'),
      );
      expect(compatibility.onChanged, isNull);
      final common = tester.widget<SwitchListTile>(
        find.widgetWithText(SwitchListTile, '共通DSP（システム音声）'),
      );
      expect(common.value, isTrue);
      common.onChanged!(false);
      await tester.pump();
      expect(backend.calls.last, {
        'method': 'user_settings',
        'system_dsp': false,
      });
      await tester.pumpWidget(const SizedBox());
      music.dispose();
      lab.dispose();
    },
  );

  testWidgets(
    'Suspended common DSP shows route warning and processing counter',
    (tester) async {
      final backend = NativeMusicBackend();
      final music = MusicController(androidBackend: backend);
      final lab = LabController(startBackend: false, androidBackend: backend)
        ..ready = true;
      lab.state = {
        'platform': 'android',
        'system_dsp': {
          'enabled': true,
          'installed': true,
          'connected': true,
          'route_unconfirmed': true,
          'frames': 0,
          'config_crc': 'a1b2',
          'message': '再生中の出力経路で共通DSPを確認できません',
        },
      };
      await tester.pumpWidget(
        MaterialApp(
          home: NativeMusicPanel(music: music, lab: lab),
        ),
      );
      expect(find.text('再生中の出力経路で共通DSPを確認できません'), findsOneWidget);
      expect(find.text('処理フレーム: 0 / 設定: a1b2'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
      music.dispose();
      lab.dispose();
    },
  );

  testWidgets(
    'Output DSP disables duplicate EQ and spectrum enable requests permission through Android',
    (tester) async {
      final backend = NativeMusicBackend();
      final music = MusicController(androidBackend: backend);
      final lab = LabController(startBackend: false, androidBackend: backend)
        ..ready = true;
      lab.state = {
        'platform': 'android',
        'user_settings': {'external_dsp': true},
        'music': {
          'external_dsp': {'message': '端末出力へ接続済み'},
        },
      };
      await tester.pumpWidget(
        MaterialApp(
          home: NativeMusicPanel(music: music, lab: lab),
        ),
      );
      final dsp = tester.widget<SwitchListTile>(
        find.widgetWithText(SwitchListTile, '外部DSP（端末出力全体・互換方式）'),
      );
      await tester.scrollUntilVisible(find.text('外部EQ（対応セッションのみ）'), 160);
      final eq = tester.widget<SwitchListTile>(
        find.widgetWithText(SwitchListTile, '外部EQ（対応セッションのみ）'),
      );
      expect(eq.onChanged, isNull);
      await tester.scrollUntilVisible(find.text('外部音声のスペアナ'), 160);
      final spectrum = tester.widget<SwitchListTile>(
        find.widgetWithText(SwitchListTile, '外部音声のスペアナ'),
      );
      spectrum.onChanged!(true);
      await tester.pump();
      expect(backend.calls.single['method'], 'spectrum_enable');
      // Turning the output DSP off uses a settings command and does not stop music.
      dsp.onChanged!(false);
      await tester.pump();
      expect(backend.calls.last, {
        'method': 'user_settings',
        'external_dsp': false,
      });
      await tester.pumpWidget(const SizedBox());
      music.dispose();
      lab.dispose();
    },
  );

  testWidgets(
    'Device settings request one home shortcut and disable an existing pin',
    (tester) async {
      final backend = NativeMusicBackend();
      final lab = LabController(startBackend: false, androidBackend: backend)
        ..ready = true;
      lab.state = {
        'platform': 'android',
        'settings': {},
        'media': {},
        'user_settings': {'key_sounds': false},
        'home_shortcut': {'supported': true, 'pinned': false},
      };
      await tester.pumpWidget(
        MaterialApp(
          home: ControlPanel(lab: lab, section: 3, onText: (_) {}),
        ),
      );
      await tester.tap(find.text('機器 / 診断'));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('ホームにアイコンを追加'));
      await tester.tap(find.text('ホームにアイコンを追加'));
      await tester.pump();
      expect(backend.calls.single['method'], 'home_pin');
      lab.state['home_shortcut'] = {'supported': true, 'pinned': true};
      lab.state['platform'] = 'android';
      lab.state['user_settings'] = {'key_sounds': false};
      await tester.pumpWidget(
        MaterialApp(
          home: ControlPanel(
            key: UniqueKey(),
            lab: lab,
            section: 3,
            onText: (_) {},
          ),
        ),
      );
      await tester.tap(find.text('機器 / 診断'));
      await tester.pumpAndSettle();
      final button = tester.widget<OutlinedButton>(
        find.widgetWithText(OutlinedButton, 'ホームに追加済み'),
      );
      expect(button.onPressed, isNull);
      await tester.pumpWidget(const SizedBox());
      lab.dispose();
    },
  );

  testWidgets(
    'Native source selection opens the chosen app and exposes integration settings',
    (tester) async {
      final backend = NativeMusicBackend();
      final music = MusicController(androidBackend: backend);
      final sources = SourceController(music: music, persist: false);
      var opened = 0, settings = 0;
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SourceControls(
              sources: sources,
              open: () => opened++,
              musicSettings: () => settings++,
            ),
          ),
        ),
      );
      await tester.tap(find.text('公式アプリで曲を選ぶ').first);
      await tester.pumpAndSettle();
      expect(opened, 1);
      expect(backend.calls.single['provider'], 'apple');
      await tester.tap(find.text('曲情報・DSP・スペアナの連携設定'));
      expect(settings, 1);
      await tester.pumpWidget(const SizedBox());
      sources.dispose();
      music.dispose();
    },
  );

  testWidgets(
    'Absent official app offers the Google Play action instead of a music website',
    (tester) async {
      final backend = NativeMusicBackend();
      final music = MusicController(androidBackend: backend);
      final lab = LabController(startBackend: false)..ready = true;
      lab.state = {
        'platform': 'android',
        'music': {'installed': false},
        'media': {},
      };
      await tester.pumpWidget(
        MaterialApp(
          home: NativeMusicPanel(music: music, lab: lab),
        ),
      );
      await tester.tap(find.text('Google PlayでApple Musicを入手'));
      await tester.pumpAndSettle();
      expect(backend.calls.single['method'], 'music_launch');
      expect(backend.calls.single['section'], 'home');
      expect(music.browser, isNull);
      await tester.pumpWidget(const SizedBox());
      music.dispose();
      lab.dispose();
    },
  );
  test('Automatic provider changes update UI without pausing audio or interrupting radio', () {
    final backend = NativeMusicBackend();
    final music = MusicController(androidBackend: backend);
    final sources = SourceController(music: music, persist: false);
    sources.acceptNativeProvider('spotify');
    expect(sources.provider, MusicService.spotify);
    expect(music.service, MusicService.spotify);
    expect(backend.calls, isEmpty);
    sources.source = 'FM';
    sources.acceptNativeProvider('apple');
    expect(sources.provider, MusicService.spotify);
    sources.source = 'app';
    sources.acceptNativeProvider('unknown');
    expect(sources.provider, MusicService.spotify);
    sources.dispose();
    music.dispose();
  });
  testWidgets(
    'Opening the native music dialog does not notify its parent during build',
    (tester) async {
      final music = MusicController(androidBackend: NativeMusicBackend());
      final lab = LabController(startBackend: false)..ready = true;
      lab.state = {'music': {}, 'media': {}};
      await tester.pumpWidget(
        MaterialApp(
          home: MusicHost(music: music, lab: lab),
        ),
      );
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      expect(music.ready, true);
      await tester.pumpWidget(const SizedBox());
      music.dispose();
      lab.dispose();
    },
  );
  test('Native official-app control uses channels and disposal preserves background music', () async {
    final backend = NativeMusicBackend();
    final music = MusicController(androidBackend: backend);
    await music.initialize();
    expect(music.ready, true);
    expect(music.browser, isNull);
    await music.openPage(MusicService.spotify);
    await music.navigate('search');
    await music.control('next');
    await music.shutdown();
    expect(backend.calls.map((c) => c['method']), [
      'music_select',
      'music_select',
      'music_launch',
      'media',
    ]);
    expect(backend.calls[1]['provider'], 'spotify');
    expect(backend.calls[2]['section'], 'search');
    expect(backend.calls.last['action'], 'next');
    music.dispose();
  });

  test('Recreated Android view restores an existing radio without stopping or restarting it', () async {
    final backend = NativeMusicBackend();
    final music = MusicController(androidBackend: backend);
    final sources = SourceController(
      music: music,
      catalog: OwnedRadioCatalog(),
      settingsPath:
          '${Directory.systemTemp.path}/car_dsp_missing_${DateTime.now().microsecondsSinceEpoch}.json',
      nativeSnapshot: () => {
        'radio': {
          'status': 'playing',
          'playing': true,
          'id': 'owned',
          'band': 'FM',
        },
      },
    );
    await sources.load();
    expect(sources.source, 'FM');
    expect(sources.station?.id, 'owned');
    expect(backend.calls, isEmpty);
    sources.dispose();
    music.dispose();
  });

  testWidgets(
    'Official-app panel fits landscape phones and unavailable transport stays disabled',
    (tester) async {
      final music = MusicController(androidBackend: NativeMusicBackend());
      final lab = LabController(startBackend: false)..ready = true;
      lab.state = {
        'platform': 'android',
        'music': {'installed': false, 'access': false},
        'media': {'available': false},
      };
      for (final size in [const Size(640, 300), const Size(914, 411)]) {
        tester.view.physicalSize = size;
        tester.view.devicePixelRatio = 1;
        await tester.pumpWidget(
          MaterialApp(
            home: NativeMusicPanel(music: music, lab: lab),
          ),
        );
        await tester.pump();
        await tester.scrollUntilVisible(find.byTooltip('次の曲'), 120);
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull);
        final next = tester.widget<IconButton>(
          find.byWidgetPredicate(
            (widget) => widget is IconButton && widget.tooltip == '次の曲',
          ),
        );
        expect(next.onPressed, isNull);
      }
      await tester.pumpWidget(const SizedBox());
      music.dispose();
      lab.dispose();
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    },
  );
}
