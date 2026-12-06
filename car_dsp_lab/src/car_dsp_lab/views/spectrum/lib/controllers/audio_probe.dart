import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';

import 'lab_controller.dart';
import 'runtime_log.dart';
import '../widgets/deck_key.dart';

/// Explicit development check of this app's own widgets and real backend.
class AudioProbe {
  static Future<void> run(GlobalKey key, LabController lab) async {
    final root = LabController.findRoot();
    final folder = Directory('$root/reports/independent_audio')
      ..createSync(recursive: true);
    final files = <File, List<int>?>{};
    for (final name in ['app_settings', 'user_settings']) {
      final file = File('$root/backups/$name.json');
      files[file] = file.existsSync() ? file.readAsBytesSync() : null;
    }
    final report = <String, dynamic>{};
    Map<String, dynamic>? savedSettings;
    bool? savedSounds;
    Future<void> until(bool Function() condition) async {
      final deadline = DateTime.now().add(const Duration(seconds: 15));
      while (!condition()) {
        if (DateTime.now().isAfter(deadline)) {
          throw StateError('Audio UI check timed out: ${lab.status}');
        }
        await Future<void>.delayed(const Duration(milliseconds: 50));
      }
    }

    T widget<T extends Widget>(bool Function(T) match) {
      T? found;
      void visit(Element e) {
        if (e.widget is T && match(e.widget as T)) found = e.widget as T;
        e.visitChildElements(visit);
      }

      key.currentContext!.visitChildElements(visit);
      if (found == null) {
        throw StateError('App verification widget missing: $T');
      }
      return found!;
    }

    bool text(Widget? w, String label) {
      if (w is Text) return w.data == label;
      if (w is Column) return w.children.any((c) => text(c, label));
      return false;
    }

    Future<void> press(String label) async {
      widget<DeckKey>((b) => b.label == label).onPressed!();
      await Future<void>.delayed(const Duration(milliseconds: 300));
    }

    Future<void> capture(String name) async {
      await Future<void>.delayed(const Duration(milliseconds: 100));
      final boundary =
          key.currentContext!.findRenderObject() as RenderRepaintBoundary;
      final image = await boundary.toImage();
      final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
      await File('${folder.path}/native_$name.png')
          .writeAsBytes(bytes!.buffer.asUint8List());
      image.dispose();
    }

    Future<void> closePanel() async {
      widget<IconButton>((b) => b.tooltip == '閉じる').onPressed!();
      await Future<void>.delayed(const Duration(milliseconds: 300));
    }

    try {
      await until(() => lab.ready);
      await Future<void>.delayed(const Duration(seconds: 4));
      savedSettings = Map<String, dynamic>.from(lab.state['settings']);
      savedSounds = lab.keySounds;
      await capture('ui');
      await lab.command('settings', {'preset_key': 'k_bypass'});
      await lab.command('settings', {'eq_mode': 'User'});
      await press('EQ');
      await until(
        () =>
            lab.state['settings']['eq_mode'] == 'Rock' &&
            (lab.state['configuration_applied'] == true ||
                lab.state['setup_required'] == true),
      );
      report['eq_selected_without_dsp'] =
          !lab.dspEnabled && lab.settings['eq_mode'] == 'Rock';
      report['output_setup_required'] = lab.state['setup_required'] == true;
      report['live_audio_verified'] =
          lab.state['configuration_applied'] == true;
      report['output_name'] = lab.state['output_name'];
      await capture('eq');
      await press('DSP');
      await until(
        () =>
            lab.dspEnabled &&
            (lab.state['configuration_applied'] == true ||
                lab.state['setup_required'] == true),
      );
      report['cycled_mode'] = lab.settings['preset_key'];
      await capture('dsp');
      while (lab.dspEnabled) {
        await press('DSP');
      }
      await until(
        () =>
            !lab.dspEnabled &&
            (lab.state['configuration_applied'] == true ||
                lab.state['setup_required'] == true),
      );
      report['eq_remains_after_dsp_stop'] = lab.settings['eq_mode'] == 'Rock';
      await press('機器 / 設定');
      await capture('settings');
      widget<SwitchListTile>((s) => text(s.title, '操作音 / BEEP'))
          .onChanged!(false);
      await until(() => !lab.keySounds);
      report['beep_off'] = !lab.keySounds;
      await capture('beep_off');
      await closePanel();
      report['passed'] =
          report['eq_selected_without_dsp'] == true &&
          report['eq_remains_after_dsp_stop'] == true &&
          report['beep_off'] == true;
    } catch (error, stack) {
      report['passed'] = false;
      report['error'] = '$error';
      RuntimeLog.write('Audio UI probe failed: $error\n$stack');
    } finally {
      if (lab.ready) {
        if (savedSettings != null) await lab.command('settings', savedSettings);
        if (savedSounds != null) {
          await lab.command('user_settings', {'key_sounds': savedSounds});
        }
      }
      for (final entry in files.entries) {
        if (entry.value != null) {
          entry.key.writeAsBytesSync(entry.value!);
        } else if (entry.key.existsSync()) {
          entry.key.deleteSync();
        }
      }
      await File('${folder.path}/native_ui.json')
          .writeAsString(const JsonEncoder.withIndent('  ').convert(report));
      lab.dispose();
      await const MethodChannel('car_dsp/window').invokeMethod<void>('close');
    }
  }
}
