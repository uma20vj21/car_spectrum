import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:webview_flutter_windows/webview_flutter_windows.dart';

import 'lab_controller.dart';
import 'android_backend.dart';
import 'runtime_log.dart';
import 'music_script.dart';
import 'web_player_script.dart';
import 'radio_script.dart';
import 'direct_radio_script.dart';
import '../models/music_service.dart';

/// Keep the official player and its login alive when its panel is closed.
class MusicController extends ChangeNotifier {
  MusicController({
    this.execute,
    this.profilePath,
    AndroidBackend? androidBackend,
  }) : _android =
           androidBackend ??
           (Platform.isAndroid ? const AndroidBackend() : null);
  final AndroidBackend? _android;
  bool get native => _android != null;
  bool _nativeReady = false;
  final Future<dynamic> Function(String)? execute;
  final String? profilePath;
  WebviewController? browser;
  final List<StreamSubscription<dynamic>> _subscriptions = [];
  Future<void>? _initializing;
  Future<void>? _shutdown;
  bool _disposed = false;
  bool loading = false;
  String? error;
  String? controlError;
  Map<String, dynamic> playback = {};
  Timer? _pollTimer;
  bool _polling = false, busy = false;
  bool suspended = false;
  MusicService service = MusicService.apple;
  String pageUrl = MusicService.apple.home;
  int _navigation = 0;
  DateTime? _sampledAt;
  bool get ready =>
      native ? _nativeReady : browser?.value.isInitialized == true;

  // Volume remains the Windows device volume, regardless of playback owner.
  Map<String, dynamic> media(Map native) {
    if (this.native) {
      return {...native.cast<String, dynamic>(), 'web': false, 'busy': busy};
    }
    final web =
        playback['available'] == true ||
        (playback['timeline_available'] == true && playback['position'] is num);
    return web
        ? {
            ...native.cast<String, dynamic>(),
            // Missing web fields must never inherit another player's timeline.
            'title': '',
            'artist': '',
            'album': '',
            'position': null,
            'duration': null,
            'timeline_available': false,
            ...playback,
            'app_id': 'web:${service.name}',
            'sample_age_ms': _sampledAt == null
                ? 4000
                : DateTime.now().difference(_sampledAt!).inMilliseconds,
            'busy': busy,
            'web': true,
          }
        : {...native.cast<String, dynamic>(), 'web': false};
  }

  Future<dynamic> _script(String? action) =>
      (execute ?? browser!.executeScript)(
        service == MusicService.apple
            ? MusicScript.read(action)
            : service == MusicService.community
            ? RadioScript.read(action)
            : service == MusicService.direct
            ? DirectRadioScript.read(action)
            : WebPlayerScript.read(service, action),
      );

  Future<void> poll() async {
    if (native) {
      if (!_disposed && !busy) await _nativeCommand('music_status');
      return;
    }
    if (_disposed || _polling || busy || (!ready && execute == null)) return;
    _polling = true;
    final navigation = _navigation;
    try {
      final result = await _script(null);
      if (!_disposed && navigation == _navigation && result is Map) {
        playback = result.cast<String, dynamic>();
        _sampledAt = DateTime.now();
        notifyListeners();
      }
    } catch (_) {
      // Navigations briefly invalidate the document. Do not retain stale controls.
      if (!_disposed && navigation == _navigation && playback.isNotEmpty) {
        playback = {};
        notifyListeners();
      }
    } finally {
      _polling = false;
    }
  }

  Future<void> control(String action) async {
    if (native) {
      await _nativeCommand('media', {'action': action});
      return;
    }
    if (_disposed ||
        busy ||
        playback['available'] != true ||
        playback['can_$action'] != true) {
      return;
    }
    busy = true;
    controlError = null;
    notifyListeners();
    try {
      final result = await _script(action);
      if (result is! Map || result['command_ok'] != true) {
        throw StateError('Player control unavailable');
      }
    } catch (exception) {
      controlError = '${service.label}の操作ができません。Openから再生状態を確認してください。';
      RuntimeLog.write('${service.label} control $action failed: $exception');
    } finally {
      busy = false;
      if (!_disposed) {
        await poll();
        notifyListeners();
      }
    }
  }

  Future<void> initialize() => _initializing ??= _initialize();

  Future<void> _initialize() async {
    if (native) {
      await _nativeCommand('music_select', {'provider': service.name});
      return;
    }
    loading = true;
    error = null;
    notifyListeners();
    try {
      final root = LabController.findRoot();
      final profile = Directory(
        profilePath ?? '$root/backups/apple_music_profile',
      );
      await profile.create(recursive: true);
      await WebviewController.initializeEnvironment(userDataPath: profile.path);
      if (_disposed) return;
      final controller = browser = WebviewController();
      _subscriptions.add(
        controller.loadingState.listen((state) {
          loading = state == LoadingState.loading;
          if (loading) playback = {};
          if (state == LoadingState.navigationCompleted) {
            error = null;
            unawaited(poll());
          }
          if (!_disposed) notifyListeners();
        }),
      );
      _subscriptions.add(
        controller.onLoadError.listen((status) {
          if (status == WebErrorStatus.operationCanceled) return;
          error = '${service.label}に接続できません。再読み込みしてください。';
          loading = false;
          RuntimeLog.write('${service.label} navigation failed: $status');
          if (!_disposed) notifyListeners();
        }),
      );
      await controller.initialize();
      if (_disposed) return;
      await controller.setBackgroundColor(const Color(0xFF17171E));
      // Apple's sign-in flow can require a separate authentication window.
      await controller.setPopupWindowPolicy(WebviewPopupWindowPolicy.allow);
      await controller.loadUrl(pageUrl);
      _pollTimer = Timer.periodic(
        const Duration(milliseconds: 500),
        (_) => unawaited(poll()),
      );
    } catch (exception) {
      error = '${service.label}画面を開けません。ブラウザーで開くか、再試行してください。';
      RuntimeLog.write('Apple Music initialization failed: $exception');
      final failed = browser;
      browser = null;
      if (failed != null) await failed.dispose();
      _initializing = null;
    } finally {
      loading = false;
      if (!_disposed) notifyListeners();
    }
  }

  Future<void> navigate(String section) async {
    if (native) {
      await launchOfficial(section);
      return;
    }
    await initialize();
    if (!ready || _disposed) return;
    error = null;
    try {
      if (service == MusicService.line) {
        // LINE exposes search and the signed-in library as official controls.
        await browser!.executeScript(WebPlayerScript.navigateLine(section));
      } else {
        pageUrl = section == 'library' ? service.library : service.home;
        await browser!.loadUrl(pageUrl);
      }
    } catch (exception) {
      error = '${service.label}に接続できません。再試行してください。';
      RuntimeLog.write('Apple Music page failed: $exception');
      if (!_disposed) notifyListeners();
    }
  }

  Future<void> openPage(MusicService target, {String? url}) async {
    final destination = url ?? target.home;
    final uri = Uri.parse(destination);
    if (uri.scheme != 'https' || uri.host != target.host) {
      throw ArgumentError('公式プレーヤー以外は開けません');
    }
    service = target;
    pageUrl = destination;
    suspended = false;
    _navigation++;
    playback = {};
    error = null;
    controlError = null;
    if (!_disposed) notifyListeners();
    if (native) {
      await _nativeCommand('music_select', {'provider': service.name});
      return;
    }
    if (ready) {
      try {
        await browser!.loadUrl(destination);
      } catch (exception) {
        error = '${service.label}に接続できません。再読み込みしてください。';
        RuntimeLog.write('Player navigation failed: $exception');
        if (!_disposed) notifyListeners();
      }
    }
  }

  /// Reflect the OS-selected session without selecting/pausing a player again.
  void observeNativeProvider(MusicService target) {
    if (!native || _disposed || service == target) return;
    service = target;
    pageUrl = target.home;
    error = null;
    controlError = null;
  }

  Future<void> openDirectRadio({
    required String streamUrl,
    String? title,
  }) async {
    final stream = Uri.parse(streamUrl);
    if (!['http', 'https'].contains(stream.scheme) || stream.host.isEmpty) {
      throw ArgumentError('ダイレクト再生URLが不正です');
    }
    final html = DirectRadioScript.page(stream.toString(), title: title);
    final document = Uri.dataFromString(
      html,
      mimeType: 'text/html',
      encoding: utf8,
    ).toString();
    service = MusicService.direct;
    pageUrl = document;
    suspended = false;
    _navigation++;
    playback = {};
    error = null;
    controlError = null;
    if (!_disposed) notifyListeners();
    if (ready) {
      try {
        await browser!.loadUrl(document);
      } catch (exception) {
        error = 'DIRECT FMに接続できません。再読み込みしてください。';
        RuntimeLog.write('Direct radio navigation failed: $exception');
        if (!_disposed) notifyListeners();
      }
    }
  }

  Future<void> suspend() async {
    suspended = true;
    _navigation++;
    playback = {};
    if (native) {
      await _nativeCommand('music_suspend');
    } else if (ready) {
      await browser!.loadUrl('about:blank');
    }
    if (!_disposed) notifyListeners();
  }

  Future<void> reload() async {
    if (native) {
      await poll();
      return;
    }
    if (!ready) {
      await initialize();
      return;
    }
    error = null;
    try {
      await browser!.reload();
    } catch (exception) {
      error = '${service.label}を再読み込みできません。';
      RuntimeLog.write('Apple Music reload failed: $exception');
    }
    if (!_disposed) notifyListeners();
  }

  Future<void> shutdown() => _shutdown ??= _shutdownBrowser();

  Future<void> launchOfficial([String section = 'home']) =>
      _nativeCommand('music_launch', {'section': section});
  Future<void> requestMediaAccess() => _nativeCommand('music_permission');
  Future<void> _nativeCommand(
    String method, [
    Map<String, dynamic> params = const {},
  ]) async {
    if (_disposed || _android == null) return;
    busy = true;
    error = null;
    notifyListeners();
    try {
      final reply = await _android.command(method, params);
      if (_disposed) return;
      final state = reply['state'] as Map? ?? {};
      playback = Map<String, dynamic>.from(state['media'] as Map? ?? {});
      _nativeReady = true;
    } catch (exception) {
      error = exception is PlatformException && exception.message != null
          ? exception.message
          : '${service.label}を開けません。公式アプリとGoogle Playを確認してください。';
    } finally {
      busy = false;
      if (!_disposed) notifyListeners();
    }
  }

  Future<void> _shutdownBrowser() async {
    _disposed = true;
    _pollTimer?.cancel();
    for (final subscription in _subscriptions) {
      await subscription.cancel();
    }
    final controller = browser;
    browser = null;
    if (controller != null) await controller.dispose();
  }

  @override
  void dispose() {
    unawaited(shutdown());
    super.dispose();
  }
}
