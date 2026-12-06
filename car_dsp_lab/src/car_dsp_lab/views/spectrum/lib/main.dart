import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'config/vfd_config.dart';
import 'controllers/lab_controller.dart';
import 'controllers/runtime_log.dart';
import 'controllers/ui_probe.dart';
import 'controllers/audio_probe.dart';
import 'controllers/controls_probe.dart';
import 'controllers/playback_probe.dart';
import 'controllers/music_controller.dart';
import 'screens/vfd_screen.dart';

void main(List<String> arguments) {
  WidgetsFlutterBinding.ensureInitialized();
  if (Platform.isAndroid) {
    unawaited(
      SystemChrome.setPreferredOrientations([
        DeviceOrientation.landscapeLeft,
        DeviceOrientation.landscapeRight,
      ]),
    );
  }
  RuntimeLog.install();
  if (arguments.contains('--verify-ui') ||
      arguments.contains('--verify-audio-ui') ||
      arguments.contains('--verify-controls') ||
      arguments.contains('--verify-playback')) {
    final lab = LabController(
      capture:
          !arguments.contains('--verify-controls') &&
          !arguments.contains('--verify-playback'),
    );
    final music = arguments.contains('--verify-playback')
        ? MusicController(
            profilePath:
                '${LabController.findRoot()}/reports/transport_dolphin/browser_profile',
          )
        : null;
    final key = GlobalKey();
    runApp(
      RepaintBoundary(
        key: key,
        child: CarSpectrumApp(controller: lab, musicController: music),
      ),
    );
    unawaited(
      arguments.contains('--verify-playback')
          ? PlaybackProbe.run(key, lab, music!)
          : arguments.contains('--verify-controls')
          ? ControlsProbe.run(key, lab)
          : arguments.contains('--verify-audio-ui')
          ? AudioProbe.run(key, lab)
          : UiProbe.run(key, lab),
    );
  } else {
    runApp(const CarSpectrumApp());
  }
}

class CarSpectrumApp extends StatelessWidget {
  const CarSpectrumApp({super.key, this.controller, this.musicController});
  final LabController? controller;
  final MusicController? musicController;
  @override
  Widget build(BuildContext context) => MaterialApp(
    debugShowCheckedModeBanner: false,
    title: 'CAR DSP LAB',
    theme: ThemeData(
      brightness: Brightness.dark,
      scaffoldBackgroundColor: VfdConfig.background,
      colorSchemeSeed: const Color(0xFF29C5FF),
      useMaterial3: true,
      sliderTheme: const SliderThemeData(
        trackHeight: 3,
        thumbShape: RoundSliderThumbShape(enabledThumbRadius: 10),
      ),
      inputDecorationTheme: const InputDecorationTheme(isDense: true),
    ),
    home: VfdScreen(controller: controller, musicController: musicController),
  );
}
