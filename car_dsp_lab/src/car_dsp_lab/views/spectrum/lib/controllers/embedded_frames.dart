import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/foundation.dart';

/// Pull one bounded offscreen frame only after decoding its predecessor.
class EmbeddedFrames extends ChangeNotifier {
  WebSocket? _socket;
  Timer? _retry;
  Timer? _watchdog;
  VoidCallback? onFailure;
  DateTime? _lastFrame;
  bool _failed = false;
  ui.Image? image;
  String? error;
  String _url = '', _model = '';
  int _epoch = 0, _connection = 0;
  int _width = 0, _height = 0;
  bool _disposed = false, _waiting = false;
  bool _visible = true;
  int received = 0;
  double lastRenderMs = 0;

  /// A model generation prevents late frames from reappearing after a switch.
  void configure(Map state) {
    final url = state['url']?.toString() ?? '';
    final model = state['model']?.toString() ?? '';
    final epoch = state['epoch'] as int? ?? 0;
    if (url == _url && model == _model && epoch == _epoch) return;
    _url = url;
    _model = model;
    _epoch = epoch;
    _connection++;
    _retry?.cancel();
    _watchdog?.cancel();
    unawaited(_socket?.close());
    _socket = null;
    _waiting = false;
    image?.dispose();
    image = null;
    error = state['error']?.toString();
    _failed = false;
    _lastFrame = DateTime.now();
    if (url.isNotEmpty) {
      _watchdog = Timer.periodic(const Duration(seconds: 1), (_) {
        if (!_disposed &&
            _visible &&
            DateTime.now().difference(_lastFrame!).inSeconds >= 8) {
          _fatal();
        }
      });
      unawaited(_connect(_connection));
    }
  }

  /// Defer the first frame/opening until the covering settings route is closed.
  void setVisible(bool visible) {
    if (_visible == visible) return;
    _visible = visible;
    if (visible) {
      _lastFrame = DateTime.now();
      _pull();
    }
  }

  void _fatal() {
    if (_disposed || _failed) return;
    _failed = true;
    _watchdog?.cancel();
    onFailure?.call();
  }

  /// Request physical pixels, bounded by the source artwork and memory limit.
  void viewport(int width, int height) {
    if (_width == width && _height == height) return;
    _width = width;
    _height = height;
    _pull();
  }

  Future<void> _connect(int generation) async {
    try {
      final uri = Uri.parse(_url);
      if (uri.scheme != 'ws' || uri.host != '127.0.0.1' || uri.port <= 0) {
        throw const FormatException('Invalid local display endpoint');
      }
      final socket = await WebSocket.connect(_url)
          .timeout(const Duration(seconds: 5));
      if (_disposed || generation != _connection) {
        await socket.close();
        return;
      }
      _socket = socket;
      socket.listen(
        (data) => unawaited(_receive(data, generation)),
        onError: (Object _) => _lost(generation),
        onDone: () => _lost(generation),
      );
      _waiting = false;
      error = null;
      _pull();
    } catch (_) {
      _lost(generation);
    }
  }

  void _lost(int generation) {
    if (_disposed || generation != _connection) return;
    _socket = null;
    _waiting = false;
    error = '表示の接続を確認しています…';
    notifyListeners();
    _retry?.cancel();
    _retry = Timer(const Duration(milliseconds: 500), () {
      if (!_disposed && generation == _connection) {
        unawaited(_connect(generation));
      }
    });
  }

  void _pull() {
    if (_disposed ||
        !_visible ||
        _failed ||
        _waiting ||
        _socket == null ||
        _width == 0 ||
        _height == 0 ||
        _socket!.readyState != WebSocket.open) {
      return;
    }
    _waiting = true;
    _socket!.add(
      jsonEncode({
        'model': _model,
        'epoch': _epoch,
        'width': _width,
        'height': _height,
        'client': 'flutter',
      }),
    );
  }

  /// Validate the full message before any native image allocation.
  static Map<String, dynamic> header(Uint8List bytes) {
    if (bytes.length < 4) throw const FormatException('Short frame');
    final length = ByteData.sublistView(
      bytes,
      0,
      4,
    ).getUint32(0, Endian.little);
    if (length < 2 || length > 4096 || bytes.length < 4 + length) {
      throw const FormatException('Invalid header length');
    }
    final meta = jsonDecode(
      utf8.decode(Uint8List.sublistView(bytes, 4, 4 + length)),
    ) as Map<String, dynamic>;
    final width = meta['width'], height = meta['height'];
    if (meta['version'] != 1 ||
        meta['format'] != 'BGRA8888' ||
        width is! int ||
        height is! int ||
        width < 1 ||
        height < 1 ||
        width > 2048 ||
        height > 1536 ||
        width * height > 2097152 ||
        meta['row_bytes'] != width * 4 ||
        bytes.length != 4 + length + width * height * 4) {
      throw const FormatException('Invalid pixel buffer');
    }
    return {...meta, 'offset': 4 + length};
  }

  /// Decode the transport pixels with deterministic disposal of native buffers.
  static Future<ui.Image> decodePixels(
    Uint8List bytes, {
    Map<String, dynamic>? metadata,
  }) async {
    final meta = metadata ?? header(bytes);
    ui.ImmutableBuffer? buffer;
    ui.ImageDescriptor? descriptor;
    ui.Codec? codec;
    try {
      buffer = await ui.ImmutableBuffer.fromUint8List(
        Uint8List.sublistView(bytes, meta['offset'] as int),
      );
      descriptor = ui.ImageDescriptor.raw(
        buffer,
        width: meta['width'] as int,
        height: meta['height'] as int,
        rowBytes: meta['row_bytes'] as int,
        pixelFormat: ui.PixelFormat.bgra8888,
      );
      codec = await descriptor.instantiateCodec();
      return (await codec.getNextFrame()).image;
    } finally {
      codec?.dispose();
      descriptor?.dispose();
      buffer?.dispose();
    }
  }

  Future<void> _receive(dynamic data, int generation) async {
    if (_disposed || generation != _connection) return;
    try {
      if (data is String) {
        final value = jsonDecode(data) as Map;
        if (value['error'] != null) throw StateError(value['error'].toString());
        await Future<void>.delayed(const Duration(milliseconds: 20));
        return;
      }
      final bytes = data is Uint8List
          ? data
          : Uint8List.fromList(data as List<int>);
      final meta = header(bytes);
      if (meta['epoch'] != _epoch || meta['model'] != _model) return;
      final decoded = await decodePixels(bytes, metadata: meta);
      if (_disposed || generation != _connection) {
        decoded.dispose();
        return;
      }
      final old = image;
      image = decoded;
      old?.dispose();
      error = null;
      received++;
      _lastFrame = DateTime.now();
      lastRenderMs = (meta['render_ms'] as num?)?.toDouble() ?? 0;
      notifyListeners();
    } catch (_) {
      error = '表示を作成できませんでした。770へ戻して再選択してください。';
      if (!_disposed) notifyListeners();
      _fatal();
    } finally {
      if (!_disposed && generation == _connection) {
        _waiting = false;
        _pull();
      }
    }
  }

  @override
  void dispose() {
    _disposed = true;
    _connection++;
    _retry?.cancel();
    _watchdog?.cancel();
    unawaited(_socket?.close());
    image?.dispose();
    super.dispose();
  }
}
