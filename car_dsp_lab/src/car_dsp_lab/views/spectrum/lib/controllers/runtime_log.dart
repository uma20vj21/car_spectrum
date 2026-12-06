import 'dart:io';

import 'package:flutter/foundation.dart';

import 'lab_controller.dart';

class RuntimeLog {
  static File? _file;
  static void install() {
    if (Platform.isAndroid) return;
    try {
      final root = LabController.findRoot();
      installAt(root);
    } catch (_) {
      /* The view reports a missing backend folder itself. */
    }
  }

  static void installAt(String root) {
    try {
      Directory('$root/logs').createSync(recursive: true);
      _file = File('$root/logs/frontend.log');
      debugPrint = (String? text, {int? wrapWidth}) {
        if (text != null) write(text);
      };
      FlutterError.onError = (details) => write(details.toString());
      PlatformDispatcher.instance.onError = (error, stack) {
        write('$error\n$stack');
        return true;
      };
      write('Native frontend started');
    } catch (_) {
      /* Logging must not prevent startup. */
    }
  }

  static void write(String text) {
    final file = _file;
    if (file == null) return;
    try {
      if (file.existsSync() && file.lengthSync() > 2 * 1024 * 1024) {
        for (var i = 3; i >= 1; i--) {
          final old = File(i == 1 ? file.path : '${file.path}.${i - 1}');
          final next = File('${file.path}.$i');
          if (next.existsSync()) next.deleteSync();
          if (old.existsSync()) old.renameSync(next.path);
        }
      }
      file.writeAsStringSync(
        '${DateTime.now().toIso8601String()} $text\n',
        mode: FileMode.append,
      );
    } catch (_) {
      /* Logging failure must not stop playback. */
    }
  }
}
