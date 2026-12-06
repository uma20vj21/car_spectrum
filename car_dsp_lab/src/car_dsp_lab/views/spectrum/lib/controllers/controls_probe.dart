import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';

import 'lab_controller.dart';
import 'runtime_log.dart';
import '../widgets/music_panel.dart';
import '../widgets/spectrum_display.dart';
import '../widgets/deck_key.dart';

/// Real Windows renderer/IPC check, without modifying the audio device setup.
class ControlsProbe {
  static Future<void> run(GlobalKey key, LabController lab) async {
    final root = LabController.findRoot();
    final folder = Directory('$root/reports/controls')
      ..createSync(recursive: true);
    final originals = <File, List<int>?>{};
    for (final name in ['app_settings', 'user_settings', 'display_settings']) {
      final file = File('$root/backups/$name.json');
      originals[file] = file.existsSync() ? file.readAsBytesSync() : null;
    }
    final report = <String, dynamic>{
      'physical_audio_verified': false,
      'signed_in_library_verified': false,
    };
    T widget<T extends Widget>(bool Function(T) match) {
      T? result;
      void visit(Element e) {
        if (e.widget is T && match(e.widget as T)) result = e.widget as T;
        e.visitChildElements(visit);
      }

      key.currentContext!.visitChildElements(visit);
      if (result == null) throw StateError('Widget not found: $T');
      return result!;
    }

    Future<void> until(bool Function() condition, [int seconds = 15]) async {
      final deadline = DateTime.now().add(Duration(seconds: seconds));
      while (!condition()) {
        if (DateTime.now().isAfter(deadline)) {
          throw StateError('Verification timed out');
        }
        await Future<void>.delayed(const Duration(milliseconds: 80));
      }
    }

    Future<void> capture(String name) async {
      await Future<void>.delayed(const Duration(milliseconds: 250));
      final boundary =
          key.currentContext!.findRenderObject() as RenderRepaintBoundary;
      final image = await boundary.toImage();
      final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
      await File('${folder.path}/native_$name.png')
          .writeAsBytes(bytes!.buffer.asUint8List());
      image.dispose();
    }

    Future<void> press(String label) async {
      widget<DeckKey>((b) => b.label == label).onPressed!();
      await Future<void>.delayed(const Duration(milliseconds: 500));
    }

    SpectrumDisplay display() => widget<SpectrumDisplay>((_) => true);
    try {
      await Future<void>.delayed(const Duration(milliseconds: 900));
      await capture('opening');
      await until(() => lab.ready);
      await Future<void>.delayed(const Duration(seconds: 2));
      report['eq_models'] = (lab.catalog['eq_models'] as Map).keys.toList();
      await press('DSP');
      await until(() => display().noticeText != null);
      report['dsp_notice'] = display().noticeText;
      await capture('dsp_notice');
      await until(() => display().noticeText == null);
      report['notice_restored'] = display().noticeText == null;
      await capture('restored');
      await press('EQ');
      report['eq_mode'] = lab.settings['eq_mode'];
      report['eq_notice'] = display().noticeText;
      await capture('eq_notice');
      await press('SPEANA');
      report['spectrum_mode'] = lab.state['display']['mode'];
      report['spectrum_notice'] = display().noticeText;
      await press('機器 / 設定');
      final tabs = widget<TabBar>((_) => true);
      report['settings_tabs'] = tabs.tabs
          .whereType<Tab>()
          .map((t) => t.text)
          .toList();
      BuildContext? tabsContext;
      void findTabs(Element e) {
        if (e.widget is TabBar) tabsContext = e;
        e.visitChildElements(findTabs);
      }

      key.currentContext!.visitChildElements(findTabs);
      if (!tabsContext!.mounted) throw StateError('Settings panel closed');
      DefaultTabController.of(tabsContext!).animateTo(2);
      await capture('settings_spectrum');
      report['settings_visible'] = true;
    } catch (error, stack) {
      report['error'] = '$error';
      RuntimeLog.write('Controls verification: $error\n$stack');
    }
    try {
      // Close the settings dialog through its own close control.
      widget<IconButton>((b) => b.tooltip == '閉じる').onPressed!();
      await Future<void>.delayed(const Duration(milliseconds: 400));
      await press('Apple Music');
      final panel = widget<MusicPanel>((_) => true);
      await until(() => panel.music.ready || panel.music.error != null, 30);
      report['apple_music_ready'] = panel.music.ready;
      if (panel.music.ready) {
        await until(() => !panel.music.loading, 30);
        await Future<void>.delayed(const Duration(seconds: 3));
        final browser = panel.music.browser!;
        report['apple_music_page'] = await browser.executeScript(
          '({title:document.title, host:location.hostname, search:!!document.querySelector("input"), content:document.body.innerText.length > 100})',
        );
        await capture('apple_music');
        await browser.loadUrl(
          'https://music.apple.com/jp/search?term=${Uri.encodeQueryComponent('宇多田ヒカル')}',
        );
        await until(() => !panel.music.loading, 30);
        await Future<void>.delayed(const Duration(seconds: 3));
        report['search_results'] = await browser.executeScript(
          '({term:new URL(location.href).searchParams.get("term"), matching:document.body.innerText.includes("宇多田ヒカル")})',
        );
        await capture('apple_music_search');
        widget<IconButton>((b) => b.tooltip == '閉じる').onPressed!();
        await Future<void>.delayed(const Duration(milliseconds: 400));
        await press('Apple Music');
        report['browser_retained'] = identical(
          widget<MusicPanel>((_) => true).music.browser,
          browser,
        );
        await panel.music.navigate('library');
        await until(() => !panel.music.loading, 30);
        await Future<void>.delayed(const Duration(seconds: 2));
        report['library_page_loaded'] = await browser.executeScript(
          'location.pathname',
        );
        await capture('apple_music_library');
      } else {
        report['apple_music_error'] = panel.music.error;
      }
      report['passed'] =
          report['error'] == null &&
          report['notice_restored'] == true &&
          jsonEncode(report['eq_models']) == '["kenwood"]' &&
          report['eq_notice'] == report['eq_mode'] &&
          report['apple_music_ready'] == true &&
          report['apple_music_page'] is Map &&
          report['apple_music_page']['content'] == true &&
          report['apple_music_page']['search'] == true &&
          report['search_results']['matching'] == true &&
          report['browser_retained'] == true;
    } catch (error, stack) {
      report['passed'] = false;
      report['error'] = '$error';
      RuntimeLog.write('Music verification: $error\n$stack');
    } finally {
      for (final entry in originals.entries) {
        if (entry.value == null) {
          if (entry.key.existsSync()) entry.key.deleteSync();
        } else {
          entry.key.writeAsBytesSync(entry.value!);
        }
      }
      await File('${folder.path}/native_ui.json')
          .writeAsString(const JsonEncoder.withIndent('  ').convert(report));
      await const MethodChannel('car_dsp/window').invokeMethod<void>('close');
    }
  }
}
