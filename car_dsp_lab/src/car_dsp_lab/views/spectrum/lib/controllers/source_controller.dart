import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';

import '../models/music_service.dart';
import '../models/radio_station.dart';
import 'lab_controller.dart';
import 'music_controller.dart';
import 'radio_catalog.dart';
import 'runtime_log.dart';

/// Selected source and radio catalogue; playback always uses the same Windows
/// output path so DSP remains consistent across app/audio sources.
class SourceController extends ChangeNotifier {
  SourceController({
    required this.music,
    RadioCatalog? catalog,
    this.settingsPath,
    this.persist = true,
    this.beforeSwitch,
    this.radioCommand,
    this.nativeSnapshot,
  }) : catalog = catalog ?? RadioCatalog();
  final MusicController music;
  final RadioCatalog catalog;
  final String? settingsPath;
  final bool persist;
  final Future<void> Function()? beforeSwitch;
  final Future<void> Function(String, Map<String, dynamic>)? radioCommand;
  final Map<String, dynamic> Function()? nativeSnapshot;
  MusicService provider = MusicService.apple;
  String source = 'app', reception = 'network';
  String fmService = Platform.isAndroid ? 'jcba' : 'radiko';
  bool get community => source == 'FM' && fmService == 'jcba';
  bool get direct => source == 'FM' && fmService == 'direct';
  MusicService get radioService => direct
      ? MusicService.direct
      : community
      ? MusicService.community
      : MusicService.radio;
  Map<String, dynamic> playback = {};
  bool get receiving =>
      reception == 'network' &&
      [
        'connecting',
        'buffering',
        'retrying',
        'playing',
      ].contains(playback['status']);
  String get playbackLabel => switch (playback['status']) {
    'connecting' => 'CONNECTING',
    'buffering' => 'BUFFERING',
    'retrying' => 'RECONNECTING',
    'playing' => 'LIVE',
    'error' => 'RETRY / + / -',
    _ => 'STOP',
  };
  String? get playbackError => isRadio ? playback['error'] as String? : null;
  bool get canReconnect =>
      isRadio &&
      reception == 'network' &&
      !busy &&
      (_radioFailure || (station != null && playback['status'] == 'error'));

  void updatePlayback(Map<String, dynamic> value) {
    final changed = [
      'status',
      'playing',
      'error',
      'id',
    ].any((key) => playback[key] != value[key]);
    playback = value;
    if (changed) _changed();
  }

  Map<String, dynamic> media(Map native) {
    if (!isRadio) return music.media(native);
    return {
      ...native.cast<String, dynamic>(),
      'available': station != null && reception == 'network',
      'playing': playback['playing'] == true && reception == 'network',
      'can_toggle': false,
      'can_next': false,
      'can_previous': false,
      'busy': false,
      'web': false,
      'radio': true,
      'receiving': receiving,
    };
  }

  int region = 13;
  bool _loading = false, _changing = false, _disposed = false;
  bool _radioFailure = false;
  bool get busy => _loading || _changing;
  String? error;
  List<RadioStation> stations = [];
  final _selected = <String, String>{};
  bool get isRadio => source != 'app';
  bool get canTune => isRadio && reception == 'network' && !busy;
  String get label => isRadio ? source : provider.label;

  void acceptNativeProvider(Object? name) {
    if (!music.native || isRadio || busy || _disposed) return;
    final target = MusicService.androidApps
        .where((service) => service.name == name)
        .firstOrNull;
    if (target == null || target == provider) return;
    provider = target;
    music.observeNativeProvider(target);
    unawaited(_save());
    _changed();
  }

  List<RadioStation> get bandStations =>
      stations.where((s) => s.band == source).toList();
  RadioStation? get station =>
      bandStations.where((s) => s.id == _selected[source]).firstOrNull;
  File get _file => File(
    settingsPath ?? '${LabController.findRoot()}/backups/source_settings.json',
  );
  void _changed() {
    if (!_disposed) notifyListeners();
  }

  Future<void> load() async {
    if (!persist) return;
    try {
      final saved = await _file.exists()
          ? jsonDecode(await _file.readAsString()) as Map
          : <String, dynamic>{};
      if (_disposed) return;
      provider =
          (music.native ? MusicService.androidApps : MusicService.musicApps)
              .where((p) => p.name == saved['provider'])
              .firstOrNull ??
          MusicService.apple;
      if (music.native && !MusicService.androidApps.contains(provider)) {
        provider = MusicService.apple;
      }
      final savedRegion = saved['region'];
      if (savedRegion is int && savedRegion >= 1 && savedRegion <= 47) {
        region = savedRegion;
      }
      reception = saved['reception'] == 'antenna' ? 'antenna' : 'network';
      fmService = ['radiko', 'jcba', 'direct'].contains(saved['fm_service'])
          ? saved['fm_service']
          : Platform.isAndroid
          ? 'jcba'
          : 'radiko';
      // Migrate the former generated demo configuration to real station discovery.
      if (fmService == 'direct' && saved['radio_engine'] != 'native') {
        try {
          if ((await catalog.loadDirect()).isEmpty) fmService = 'radiko';
        } catch (_) {
          fmService = 'radiko';
        }
      }
      final nativeRadio = nativeSnapshot?.call()['radio'] as Map? ?? {};
      if (music.native &&
          nativeRadio['id'] is String &&
          nativeRadio['status'] != 'stopped') {
        source = nativeRadio['band'] == 'AM' ? 'AM' : 'FM';
        await refresh();
        if (bandStations.any((s) => s.id == nativeRadio['id'])) {
          _selected[source] = nativeRadio['id'];
        }
        updatePlayback(Map<String, dynamic>.from(nativeRadio));
        _changed();
        return; // Keep an existing foreground player, without reconnecting it.
      }
      // Start silent on app source; selecting a session never starts music.
      await music.openPage(provider);
      _changed();
    } catch (exception) {
      RuntimeLog.write('Source preferences: $exception');
    }
  }

  Future<void> _save() async {
    if (!persist) return;
    try {
      // Writes are small and synchronous to preserve ordering under rapid taps.
      final file = _file;
      file.parent.createSync(recursive: true);
      final temporary = File('${file.path}.tmp');
      temporary.writeAsStringSync(
        jsonEncode({
          'provider': provider.name,
          'region': region,
          'reception': reception,
          'fm_service': fmService,
          'radio_engine': 'native',
        }),
        flush: true,
      );
      temporary.renameSync(file.path);
    } catch (exception) {
      error = 'ソース設定を保存できませんでした';
      RuntimeLog.write('Source save: $exception');
    }
  }

  Future<void> _change(Future<void> Function() operation) async {
    if (busy || _disposed) return;
    _changing = true;
    error = null;
    _radioFailure = false;
    _changed();
    try {
      if (isRadio) await radioCommand?.call('radio_stop', {});
      await beforeSwitch?.call();
      await operation();
    } catch (exception) {
      _radioFailure = isRadio && reception == 'network';
      error = 'ソースを切り替えられませんでした。再接続か選局で再試行してください。';
      RuntimeLog.write('Source change: $exception');
    } finally {
      _changing = false;
      _changed();
    }
  }

  Future<void> selectProvider(MusicService value) {
    if (!isRadio && provider == value && music.ready) return Future.value();
    return _change(() async {
      if (!(music.native ? MusicService.androidApps : MusicService.musicApps)
          .contains(value)) {
        return;
      }
      provider = value;
      source = 'app';
      await music.openPage(provider);
      await _save();
    });
  }

  Future<void> cycle() => _change(() async {
    source = switch (source) {
      'app' => 'FM',
      'FM' => 'AM',
      _ => 'app',
    };
    if (!isRadio) {
      await music.openPage(provider);
    } else {
      await music.suspend();
      if (reception == 'network') {
        await refresh(beginPlayback: true);
        await _openStation();
      }
    }
  });

  Future<void> setFmService(String value) => _change(() async {
    if (!['radiko', 'jcba', 'direct'].contains(value)) return;
    fmService = value;
    stations = [];
    _selected.clear();
    await _save();
    if (isRadio) {
      await music.suspend();
      await refresh(beginPlayback: true);
      await _openStation();
    }
  });

  /// Retry the station in the native audio engine, without creating a WebView.
  Future<void> openRadio() async {
    if (!canReconnect) return;
    final reload = error != null || station == null;
    await _change(() async {
      if (reload) await refresh(force: true, beginPlayback: true);
      await _openStation();
    });
  }

  Future<void> setRegion(int value) => _change(() async {
    if (value < 1 || value > 47) return;
    region = value;
    stations = [];
    _selected.clear();
    await _save();
    if (isRadio) await music.suspend();
    await refresh(beginPlayback: isRadio);
    if (isRadio) await _openStation();
  });

  Future<void> setReception(String value) => _change(() async {
    if (!['network', 'antenna'].contains(value)) return;
    reception = value;
    await _save();
    if (isRadio) {
      await music.suspend();
      if (value == 'network') {
        await refresh(beginPlayback: true);
        await _openStation();
      }
    }
  });

  Future<void> refresh({bool force = false, bool beginPlayback = false}) async {
    if (_loading || reception == 'antenna' || _disposed) return;
    _loading = true;
    error = null;
    _radioFailure = false;
    _changed();
    final prepared = music.native && beginPlayback && isRadio;
    try {
      if (prepared) await radioCommand?.call('radio_prepare', {});
      final loaded = community
          ? await catalog.loadCommunity(region, refresh: force)
          : direct
          ? await catalog.loadDirect(refresh: force)
          : await catalog.load(region, refresh: force);
      if (_disposed) return;
      stations = loaded;
      if (community && loaded.isEmpty) {
        error = 'この地域にJCBAの配信局はありません。別の地域かradikoを選択してください。';
      }
      if (direct && loaded.isEmpty) {
        error = 'ダイレクト再生の局がありません。設定ファイルを確認してください。';
      }
      for (final band in ['FM', 'AM']) {
        final choices = stations.where((s) => s.band == band);
        if (!choices.any((s) => s.id == _selected[band])) {
          _selected[band] = choices.firstOrNull?.id ?? '';
        }
      }
    } catch (exception) {
      _radioFailure = !direct;
      error = direct
          ? 'DIRECT FM設定を読み込めません。backups/direct_fm_stations.jsonを確認してください。'
          : '放送局一覧を取得できません。ネット接続を確認して再試行してください。';
      RuntimeLog.write('Radio directory: $exception');
    } finally {
      if (prepared && (error != null || bandStations.isEmpty)) {
        await radioCommand?.call('radio_stop', {});
      }
      _loading = false;
      _changed();
    }
  }

  Future<void> tune(int direction, {bool automatic = false}) => _change(
    () async {
      if (!isRadio || reception != 'network') return;
      // Network Auto refreshes the official directory and advances one station.
      if (automatic || stations.isEmpty) {
        await refresh(force: automatic, beginPlayback: true);
      }
      if (_disposed || error != null || bandStations.isEmpty) return;
      final choices = bandStations;
      final index = choices.indexWhere((s) => s.id == _selected[source]);
      _selected[source] = choices[(index + direction) % choices.length].id;
      await _openStation();
    },
  );

  Future<void> selectStation(String id) => _change(() async {
    if (!isRadio ||
        reception != 'network' ||
        !bandStations.any((s) => s.id == id)) {
      return;
    }
    _selected[source] = id;
    await _openStation();
  });

  Future<void> _openStation() async {
    if (_disposed ||
        reception != 'network' ||
        station == null ||
        error != null) {
      return;
    }
    final selected = station!;
    playback = {'status': 'connecting', 'playing': false, 'error': null};
    _changed();
    await radioCommand?.call('radio_play', {
      'id': selected.id,
      'name': selected.name,
      if (music.native) 'band': selected.band,
      'service': selected.service == MusicService.community
          ? 'jcba'
          : selected.service == MusicService.direct
          ? 'direct'
          : 'radiko',
      if (selected.directStreamUrl != null) 'url': selected.directStreamUrl!,
    });
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
