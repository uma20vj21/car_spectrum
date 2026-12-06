import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';

import 'runtime_log.dart';
import 'android_backend.dart';

/// Own the backend pipes and expose state to views without audio work in widgets.
class LabController extends ChangeNotifier {
  LabController({
    this.startBackend = true,
    this.capture = true,
    AndroidBackend? androidBackend,
  }) : _android =
           androidBackend ??
           (Platform.isAndroid ? const AndroidBackend() : null);
  final bool startBackend;
  final bool capture;
  final AndroidBackend? _android;
  StreamSubscription<Map<String, dynamic>>? _androidEvents;
  static String? _androidRoot;
  Process? _process;
  Timer? _debounce;
  Timer? _watchdog;
  final Map<int, Completer<void>> _requests = {};
  final Map<String, dynamic> _pending = {};
  final Map<String, dynamic> _sent = {};
  int _nextId = 0;
  int _settingsSerial = 0;
  bool _disposed = false;
  bool ready = false;
  bool connecting = false;
  bool waiting = false;
  String? failure;
  String? projectRoot;
  Map<String, dynamic> catalog = {};
  Map<String, dynamic> state = {};
  void Function(List<double>)? onLevels;
  DateTime _lastSpectrum = DateTime.now();

  Map<String, dynamic> get settings => {
    ...Map<String, dynamic>.from(state['settings'] as Map? ?? {}),
    ..._sent,
    ..._pending,
  };
  bool get pcActive => state['pc_active'] == true;
  bool get dspEnabled => state['dsp_enabled'] == true;
  bool get keySounds => state['user_settings']?['key_sounds'] != false;
  String get keySoundLevel {
    final level = state['user_settings']?['key_sound_level'];
    return const ['Low', 'Mid', 'High'].contains(level)
        ? level as String
        : 'Mid';
  }

  List<num> get userGains {
    if (settings['eq_mode'] == 'User' || settings['eq_mode'] == 'Custom') {
      return List<num>.from(settings['eq_gains']);
    }
    final saved = state['user_settings']?['eq_curves']?[settings['eq_model']];
    return saved is List
        ? List<num>.from(saved)
        : List<num>.filled((settings['eq_gains'] as List).length, 0);
  }

  void feedback() {
    if (ready && keySounds) unawaited(command('key_sound'));
  }

  Future<void> setKeySounds(bool enabled) async {
    feedback();
    await command('user_settings', {'key_sounds': enabled});
  }

  Future<void> setKeySoundLevel(String level) async {
    if (!const ['Low', 'Mid', 'High'].contains(level)) return;
    await command('user_settings', {'key_sound_level': level});
    feedback(); // Preview the newly applied volume, after the preference is saved.
  }

  bool get busy => state['busy'] == true;
  bool get reference => state['reference'] == true;
  String get status =>
      failure ?? state['status']?.toString() ?? '音声処理を準備しています…';

  static String findRoot() {
    if (Platform.isAndroid) {
      if (_androidRoot != null) return _androidRoot!;
      throw StateError('Androidの音声処理を準備しています');
    }
    final configured = Platform.environment['CAR_DSP_ROOT'];
    if (configured != null && File('$configured/pyproject.toml').existsSync()) {
      return configured;
    }
    for (final initial in [
      File(Platform.resolvedExecutable).parent,
      Directory.current,
    ]) {
      var dir = initial;
      for (var i = 0; i < 10; i++) {
        if (File('${dir.path}/pyproject.toml').existsSync() &&
            Directory('${dir.path}/src/car_dsp_lab').existsSync()) {
          return dir.path;
        }
        if (dir.parent.path == dir.path) break;
        dir = dir.parent;
      }
    }
    throw StateError('アプリの音声処理フォルダーが見つかりません。run_windows.vbsから起動してください。');
  }

  Future<void> connect() async {
    if (!startBackend || connecting || _process != null || _disposed) return;
    connecting = true;
    failure = null;
    notifyListeners();
    try {
      if (_android != null) {
        await _androidEvents?.cancel();
        _androidEvents = _android.events.listen(
          _receiveMessage,
          onError: (Object error) => _fail('Android音声処理との接続が切れました。$error'),
        );
        final initial = await _android.connect();
        if (_disposed) return;
        projectRoot = initial['root'] as String;
        _androidRoot = projectRoot;
        if (Platform.isAndroid) RuntimeLog.installAt(projectRoot!);
        _receiveMessage({...initial, 'event': 'ready'});
        return;
      }
      projectRoot = findRoot();
      final process = await Process.start(
        '$projectRoot/.venv/Scripts/python.exe',
        ['-m', 'car_dsp_lab', '--backend', if (!capture) '--no-capture'],
        workingDirectory: projectRoot,
        environment: {
          'PYTHONUTF8': '1',
          'PYTHONDONTWRITEBYTECODE': '1',
          'PYTHONPATH': '$projectRoot/src',
        },
      );
      if (_disposed) {
        await process.stdin.close();
        return;
      }
      _process = process;
      process.stdout
          .transform(utf8.decoder)
          .transform(const LineSplitter())
          .listen(
            _receive,
            onError: (Object error) => _fail('音声処理との接続が切れました。$error'),
          );
      process.stderr.transform(utf8.decoder).listen((text) {
        RuntimeLog.write('Backend stderr: $text');
      });
      unawaited(
        process.exitCode.then((code) {
          if (!_disposed) {
            _process = null;
            _fail('音声処理が終了しました（$code）。再接続を実行してください。');
          }
        }),
      );
      _watchdog = Timer.periodic(const Duration(milliseconds: 250), (_) {
        if (DateTime.now().difference(_lastSpectrum).inMilliseconds > 600) {
          onLevels?.call(List.filled(18, 0));
        }
      });
    } catch (error) {
      _fail(error.toString());
    } finally {
      connecting = false;
      if (!_disposed) notifyListeners();
    }
  }

  void _fail(String message) {
    failure = message;
    ready = false;
    waiting = false;
    onLevels?.call(List.filled(18, 0));
    for (final pending in _requests.values) {
      if (!pending.isCompleted) pending.completeError(StateError(message));
    }
    _requests.clear();
    if (!_disposed) notifyListeners();
  }

  void _receive(String line) {
    if (_disposed) return;
    try {
      _receiveMessage(jsonDecode(line) as Map<String, dynamic>);
    } catch (error) {
      _fail('音声処理の応答を読み取れません。$error');
    }
  }

  void _receiveMessage(Map<String, dynamic> message) {
    if (_disposed) return;
    try {
      if (message['event'] == 'spectrum') {
        _lastSpectrum = DateTime.now();
        onLevels?.call(
          (message['levels'] as List)
              .map((v) => (v as num).toDouble())
              .toList(),
        );
        return;
      }
      if (message['catalog'] is Map) {
        catalog = Map<String, dynamic>.from(message['catalog']);
      }
      if (message['state'] is Map) {
        state = Map<String, dynamic>.from(message['state']);
      }
      if (message['event'] == 'ready') {
        ready = true;
        RuntimeLog.write(
          'Backend connected; source=${state['source']}; presets=${(catalog['presets'] as List).length}',
        );
      }
      final request = _requests.remove(message['id']);
      if (request != null) {
        if (message['error'] != null) {
          failure = message['error'].toString();
          request.completeError(StateError(failure!));
        } else {
          failure = null;
          request.complete();
        }
      }
      notifyListeners();
    } catch (error) {
      _fail('音声処理の応答を読み取れません。$error');
    }
  }

  Future<void> command(
    String method, [
    Map<String, dynamic> params = const {},
  ]) async {
    if (_android != null) {
      if (!ready) return;
      try {
        final reply = await _android.command(method, params);
        failure = null;
        _receiveMessage(reply);
      } catch (error) {
        if (!_disposed) {
          failure = 'Androidの操作に失敗しました。$error';
          notifyListeners();
        }
      }
      return;
    }
    if (!ready || _process == null) return;
    final id = ++_nextId;
    final completer = Completer<void>();
    _requests[id] = completer;
    try {
      _process!.stdin.writeln(
        jsonEncode({'id': id, 'method': method, 'params': params}),
      );
      await completer.future;
    } catch (error) {
      if (!_disposed) {
        failure = error.toString().replaceFirst('Bad state: ', '');
        notifyListeners();
      }
    }
  }

  Future<void> action(
    String method, [
    Map<String, dynamic> params = const {},
  ]) async {
    if (waiting) return;
    waiting = true;
    notifyListeners();
    await flushSettings();
    await command(method, params);
    waiting = false;
    if (!_disposed) notifyListeners();
  }

  void patch(Map<String, dynamic> values) {
    _pending.addAll(values);
    failure = null;
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 140), flushSettings);
    notifyListeners();
  }

  Future<void> flushSettings() async {
    _debounce?.cancel();
    if (_pending.isEmpty || !ready) return;
    final patch = Map<String, dynamic>.from(_pending);
    _pending.clear();
    _sent.addAll(patch);
    final serial = ++_settingsSerial;
    await command('settings', patch);
    if (serial == _settingsSerial) _sent.clear();
    if (!_disposed) notifyListeners();
  }

  void eqModel(String key) {
    feedback();
    final spec = catalog['eq_models'][key];
    patch({
      'eq_model': key,
      'eq_mode': 'Flat',
      'eq_gains': List.filled((spec['bands'] as List).length, 0.0),
    });
  }

  void eqBand(int index, double value) {
    final gains = userGains;
    gains[index] = value;
    patch({'eq_gains': gains, 'eq_mode': 'User'});
  }

  Future<void> eqMode(String mode) async {
    feedback();
    // Store an in-flight user edit before switching to another curve.
    await flushSettings();
    patch({'eq_mode': mode});
  }

  @override
  void dispose() {
    _disposed = true;
    _debounce?.cancel();
    _watchdog?.cancel();
    unawaited(_androidEvents?.cancel());
    onLevels = null;
    final process = _process;
    if (process != null) {
      // EOF is also handled when the frontend is killed or its window closes.
      try {
        process.stdin.writeln(jsonEncode({'method': 'close'}));
        unawaited(process.stdin.close().catchError((Object _) {}));
      } catch (_) {
        process.kill();
      }
    }
    super.dispose();
  }
}
