import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';

import 'lab_controller.dart';
import 'music_controller.dart';
import 'runtime_log.dart';
import '../widgets/spectrum_display.dart';
import '../widgets/deck_key.dart';

/// Exercise the actual WebView player and front-panel buttons on public previews.
/// A disposable profile keeps the user's sign-in, library and queue untouched.
class PlaybackProbe {
  static Future<void> run(
    GlobalKey key,
    LabController lab,
    MusicController music,
  ) async {
    final root = LabController.findRoot();
    final folder = Directory('$root/reports/transport_dolphin')
      ..createSync(recursive: true);
    final report = <String, dynamic>{
      'signed_in_full_playback_verified': false,
      'initial_preview_requires_ui_click': true,
    };
    Map<String, dynamic>? display;
    T widget<T extends Widget>(bool Function(T) match) {
      T? found;
      void visit(Element e) {
        if (e.widget is T && match(e.widget as T)) found = e.widget as T;
        e.visitChildElements(visit);
      }

      key.currentContext!.visitChildElements(visit);
      if (found == null) throw StateError('Widget unavailable: $T');
      return found!;
    }

    DeckKey button(String label) => widget<DeckKey>((b) => b.label == label);
    Future<void> until(bool Function() match, [int seconds = 25]) async {
      final end = DateTime.now().add(Duration(seconds: seconds));
      while (!match()) {
        if (DateTime.now().isAfter(end)) {
          throw StateError('Playback verification timed out');
        }
        await Future<void>.delayed(const Duration(milliseconds: 100));
      }
    }

    Future<void> capture(String name) async {
      await Future<void>.delayed(const Duration(milliseconds: 200));
      final boundary =
          key.currentContext!.findRenderObject() as RenderRepaintBoundary;
      final image = await boundary.toImage();
      final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
      await File('${folder.path}/$name.png')
          .writeAsBytes(bytes!.buffer.asUint8List());
      image.dispose();
    }

    Future<void> press(String label) async {
      final target = button(label);
      if (target.onPressed == null) throw StateError('Disabled button: $label');
      target.onPressed!();
      await Future<void>.delayed(const Duration(milliseconds: 100));
    }

    try {
      await until(() => lab.ready);
      display = Map<String, dynamic>.from(lab.state['display'] as Map);
      await press('Apple Music');
      await music.initialize();
      await until(() => music.ready);
      final browser = music.browser!;
      await browser.loadUrl(
        'https://music.apple.com/jp/album/first-love-remastered-2014/1440763349',
      );
      final deadline = DateTime.now().add(const Duration(seconds: 30));
      while (await browser.executeScript(
            '!!document.querySelector("[data-testid=play-button]")',
          ) !=
          true) {
        if (DateTime.now().isAfter(deadline)) {
          throw StateError('Public album unavailable');
        }
        await Future<void>.delayed(const Duration(milliseconds: 200));
      }
      await until(
        () =>
            music.playback['playing'] == true &&
            music.playback['available'] == true,
        60,
      );
      final first = music.playback['title'];
      report['preview_started'] = first;
      report['windows_session_available'] = lab.state['media']?['available'];
      widget<IconButton>((b) => b.tooltip == '閉じる').onPressed!();
      await Future<void>.delayed(const Duration(milliseconds: 300));
      await capture('playing');
      await press('一時停止');
      await until(() => music.playback['playing'] == false);
      report['paused'] = true;
      final position = music.playback['position'] as num;
      await Future<void>.delayed(const Duration(milliseconds: 1100));
      report['paused_clock_stable'] =
          ((music.playback['position'] as num) - position).abs() < 1;
      await capture('paused');
      await press('再生');
      await until(() => music.playback['playing'] == true);
      report['resumed'] = true;
      await until(() => music.playback['can_next'] == true);
      await press('次の曲');
      await until(
        () =>
            music.playback['title'] != first &&
            music.playback['available'] == true,
      );
      report['next_track'] = music.playback['title'];
      await capture('next');
      await press('前の曲');
      // Apple restarts the current track first after a few seconds of playback.
      await Future<void>.delayed(const Duration(milliseconds: 650));
      if (music.playback['title'] != first) await press('前の曲');
      await until(() => music.playback['title'] == first);
      report['previous_returned'] = true;
      await press('一時停止');
      await until(() => music.playback['playing'] == false);
      await lab.command('display', {'top_mode': 'dolphin'});
      final frame = widget<SpectrumDisplay>((_) => true).analyzer.frame;
      final sequences = <Map<String, dynamic>>[];
      var last = 0;
      final end = DateTime.now().add(const Duration(seconds: 18));
      while (DateTime.now().isBefore(end)) {
        final dolphin = frame.dolphin;
        if (last != dolphin.sequence) {
          last = dolphin.sequence;
          sequences.add({
            'motion': dolphin.motion.name,
            'direction': dolphin.direction,
            'duration': dolphin.duration,
            'wait': dolphin.wait,
            'start': dolphin.startX,
            'end': dolphin.endX,
          });
        }
        if (dolphin.visible &&
            dolphin.age > dolphin.duration * 0.4 &&
            dolphin.age < dolphin.duration * 0.6) {
          await capture('dolphin_${dolphin.motion.name}');
        }
        await Future<void>.delayed(const Duration(milliseconds: 100));
      }
      report['dolphin_sequences'] = sequences;
      report['passed'] =
          report['paused_clock_stable'] == true &&
          report['previous_returned'] == true &&
          sequences.length >= 3;
    } catch (error, stack) {
      report['passed'] = false;
      report['error'] = '$error';
      report['playback_state'] = music.playback;
      if (music.ready) {
        report['player_controls'] = await music.browser!.executeScript(
          '({controls:document.querySelector("[data-testid=playback-controls-main]")?.outerHTML, metadata:document.querySelector("[data-testid=lcd-metadata]")?.textContent, path:location.pathname})',
        );
        await capture('failed');
      }
      RuntimeLog.write('Playback verification: $error\n$stack');
    } finally {
      if (display != null) await lab.command('display', display);
      await File('${folder.path}/native_playback.json')
          .writeAsString(const JsonEncoder.withIndent('  ').convert(report));
      await const MethodChannel('car_dsp/window').invokeMethod<void>('close');
    }
  }
}
