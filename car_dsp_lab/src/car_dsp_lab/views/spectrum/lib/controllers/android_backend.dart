import 'dart:async';

import 'package:flutter/services.dart';

/// Android transport; the shared view never starts a Windows Python process.
class AndroidBackend {
  const AndroidBackend();
  static const _calls = MethodChannel('car_dsp/android');
  static const _events = EventChannel('car_dsp/android/events');
  Stream<Map<String, dynamic>> get events => _events
      .receiveBroadcastStream()
      .map((value) => Map<String, dynamic>.from(value as Map));

  Future<Map<String, dynamic>> connect() async => Map<String, dynamic>.from(
    (await _calls.invokeMapMethod<String, dynamic>('connect'))!,
  );

  Future<Map<String, dynamic>> command(
    String method,
    Map<String, dynamic> params,
  ) async => Map<String, dynamic>.from(
    (await _calls.invokeMapMethod<String, dynamic>(method, params))!,
  );
}
