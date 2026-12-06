import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';

import 'lab_controller.dart';
import 'runtime_log.dart';
import '../widgets/spectrum_display.dart';
import '../painters/dot_text.dart';

/// Explicit --verify-ui development check; uses the real Windows renderer/IPC.
class UiProbe {
  static Future<void> run(GlobalKey key, LabController lab) async {
    final root = LabController.findRoot();
    final folder = Directory('$root/reports/dpx770_polish')
      ..createSync(recursive: true);
    final report = <String, dynamic>{};
    Map<String, dynamic>? savedDisplay;
    double? restoreVolume;
    const channel = MethodChannel('car_dsp/window');
    SpectrumDisplay display() {
      SpectrumDisplay? result;
      void visit(Element element) {
        if (element.widget is SpectrumDisplay) {
          result = element.widget as SpectrumDisplay;
        }
        element.visitChildElements(visit);
      }

      key.currentContext!.visitChildElements(visit);
      return result!;
    }

    Future<void> until(bool Function() condition) async {
      final deadline = DateTime.now().add(const Duration(seconds: 6));
      while (!condition()) {
        if (DateTime.now().isAfter(deadline)) {
          throw StateError('Header did not update.');
        }
        await Future<void>.delayed(const Duration(milliseconds: 50));
      }
    }

    Future<List<double>> capture(String name) async {
      final boundary =
          key.currentContext!.findRenderObject() as RenderRepaintBoundary;
      final image = await boundary.toImage();
      final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
      await File('${folder.path}/native_$name.png')
          .writeAsBytes(bytes!.buffer.asUint8List());
      image.dispose();
      return [boundary.size.width, boundary.size.height];
    }

    try {
      await Future<void>.delayed(const Duration(milliseconds: 1200));
      await capture('opening');
      await Future<void>.delayed(const Duration(seconds: 3));
      report['normal_size'] = await capture('ui');
      report['backend_ready'] = lab.ready;
      report['media'] = lab.state['media'];
      for (final sample in {
        'japanese': '丸の内サディスティック',
        'mixed': '宇多田ヒカル First Love',
      }.entries) {
        final dots = await DotText.prepare(sample.value);
        final recorder = ui.PictureRecorder();
        final canvas = ui.Canvas(recorder)
          ..drawRect(
            const ui.Rect.fromLTWH(0, 0, 512, 80),
            ui.Paint()..color = const ui.Color(0xFF080B15),
          );
        dots.paint(
          canvas,
          const ui.Rect.fromLTWH(12, 8, 488, 64),
          const ui.Color(0xFFD5FAFF),
        );
        final picture = recorder.endRecording();
        final image = await picture.toImage(512, 80);
        final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
        await File('${folder.path}/native_title_${sample.key}.png')
            .writeAsBytes(bytes!.buffer.asUint8List());
        report['${sample.key}_title'] = {
          'columns': dots.columns,
          'rows': dots.rows,
          'lit_dots': dots.cells.where((v) => v != 0).length,
        };
        image.dispose();
        picture.dispose();
      }
      savedDisplay = Map<String, dynamic>.from(lab.state['display'] as Map);
      await lab.command('display', {'top_mode': 'dolphin'});
      await Future<void>.delayed(const Duration(milliseconds: 100));
      for (final phase in {
        'dolphin': 1.7,
        'splash': 3.55,
        'water': 4.4,
      }.entries) {
        display().analyzer.frame.animTime = phase.value;
        display().analyzer.refreshDisplay();
        await Future<void>.delayed(const Duration(milliseconds: 30));
        await capture(phase.key);
      }
      final media = lab.state['media'] as Map;
      if (media['volume_available'] == true && media['muted'] != true) {
        restoreVolume = (media['volume'] as num).toDouble();
        final downFirst = restoreVolume >= 0.05;
        final serial = media['volume_feedback']['serial'];
        await lab.command('media', {
          'action': downFirst ? 'volume_down' : 'volume_up',
        });
        await until(
          () =>
              lab.state['media']['volume_feedback']['serial'] != serial &&
              display().noticeText != null,
        );
        report['volume_notice'] = display().noticeText;
        await capture('volume');
        final changedSerial = lab.state['media']['volume_feedback']['serial'];
        await lab.command('media', {
          'action': downFirst ? 'volume_up' : 'volume_down',
        });
        await until(
          () =>
              lab.state['media']['volume_feedback']['serial'] != changedSerial,
        );
        report['volume_restored'] =
            ((lab.state['media']['volume_feedback']['volume'] as num) -
                    restoreVolume)
                .abs() <
            0.002;
        await until(() => display().noticeText == null);
        report['header_restored'] = display().analyzer.frame.showDolphin;
        await capture('header_restored');
      } else {
        report['volume_check'] = 'Skipped: unavailable or muted output.';
      }
      await lab.command('display', {'top_mode': 'track'});
      await Future<void>.delayed(const Duration(milliseconds: 400));
      await capture('track');
      await lab.command('display', savedDisplay);
      await channel.invokeMethod<void>('fullscreen');
      await Future<void>.delayed(const Duration(milliseconds: 500));
      report['fullscreen_size'] = await capture('fullscreen');
      await channel.invokeMethod<void>('fullscreen');
      await Future<void>.delayed(const Duration(milliseconds: 500));
      report['restored_size'] = await capture('restored');
      report['passed'] =
          lab.ready &&
          report['volume_restored'] != false &&
          report['header_restored'] != false &&
          jsonEncode(report['normal_size']) ==
              jsonEncode(report['restored_size']) &&
          jsonEncode(report['normal_size']) !=
              jsonEncode(report['fullscreen_size']);
    } catch (error, stack) {
      report['passed'] = false;
      report['error'] = '$error';
      RuntimeLog.write('UI verification: $error\n$stack');
    } finally {
      if (restoreVolume != null) {
        final result = await Process.run('$root/bin/windows/media_watch.exe', [
          '--command',
          'volume_set',
          '$restoreVolume',
        ]);
        if (result.exitCode != 0) {
          report['passed'] = false;
          report['volume_restore_error'] = '${result.stdout}';
        }
      }
      if (savedDisplay != null && lab.ready) {
        await lab.command('display', savedDisplay);
      }
      await File('${folder.path}/native_ui.json')
          .writeAsString(const JsonEncoder.withIndent('  ').convert(report));
      await channel.invokeMethod<void>('close');
    }
  }
}
