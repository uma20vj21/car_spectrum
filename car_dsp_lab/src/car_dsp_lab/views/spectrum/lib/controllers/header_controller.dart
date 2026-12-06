import 'dart:async';

import 'package:flutter/foundation.dart';

/// Operation feedback covers the header briefly without changing its source.
class HeaderController extends ChangeNotifier {
  static const noticeDuration = Duration(seconds: 3);
  Timer? _expiry;
  int _serial = 0;
  int _selectionSerial = 0;
  String? volumeText;

  void show(String text) {
    volumeText = text;
    _expiry?.cancel();
    _expiry = Timer(noticeDuration, () {
      volumeText = null;
      notifyListeners();
    });
    notifyListeners();
  }

  void update(Map media, [Map selection = const {}]) {
    final selectionSerial = selection['serial'];
    if (selectionSerial is int &&
        selectionSerial > 0 &&
        selectionSerial != _selectionSerial &&
        selection['text'] is String) {
      _selectionSerial = selectionSerial;
      show(selection['text'] as String);
    }
    final feedback = media['volume_feedback'];
    if (feedback is! Map) {
      return;
    }
    final serial = feedback['serial'];
    if (serial == 0) {
      _serial = 0;
      return;
    }
    final volume = feedback['volume'];
    if (serial is! int ||
        serial == _serial ||
        serial <= 0 ||
        volume is! num ||
        !volume.isFinite ||
        volume < 0 ||
        volume > 1) {
      return;
    }
    _serial = serial;
    show(feedback['text'] as String? ?? 'Volume${(volume * 100).round()}');
  }

  @override
  void dispose() {
    _expiry?.cancel();
    super.dispose();
  }
}
