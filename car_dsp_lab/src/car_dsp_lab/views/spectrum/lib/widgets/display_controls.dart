import 'dart:async';

import 'package:flutter/material.dart';

import '../controllers/lab_controller.dart';
import '../models/vfd_modes.dart';
import '../models/deck_image.dart';

class DisplayControls extends StatelessWidget {
  const DisplayControls({super.key, required this.lab});
  final LabController lab;
  void change(Map<String, dynamic> patch, {bool sound = true}) {
    if (sound) lab.feedback();
    unawaited(lab.command('display', patch));
  }

  String patternName(bool white, int index) {
    final count = white ? 5 : 6;
    return index < count
        ? '${white ? 'WH' : 'B'}-${index + 1}'
        : index == count
        ? 'SCAN'
        : 'OFF';
  }

  @override
  Widget build(BuildContext context) {
    final display = lab.state['display'] as Map? ?? {};
    final enabled = lab.ready && !lab.waiting;
    final model = display['model'] as String? ?? 'dpx770';
    final is770 = model == 'dpx770' || model == DeckImage.pygame770;
    final topKey = DeckImage.topKey(model);
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        if (lab.state['platform'] != 'android') ...[
          DropdownButtonFormField<String>(
            key: ValueKey('image-$model'),
            initialValue: model,
            decoration: const InputDecoration(labelText: 'スペアナイメージ変更'),
            items: [
              for (final item in DeckImage.names.entries)
                DropdownMenuItem(value: item.key, child: Text(item.value)),
            ],
            onChanged: enabled ? (value) => change({'model': value}) : null,
          ),
          const Divider(),
        ],
        ListTile(
          contentPadding: EdgeInsets.zero,
          title: const Text('スペアナ / クロスライト'),
          subtitle: Text(
            DeckImage.modeName(
              display,
              SpeAnaMode.values
                      .where((m) => m.name == display['mode'])
                      .firstOrNull
                      ?.displayName ??
                  'Peak Hold',
            ),
          ),
          trailing: FilledButton.tonal(
            onPressed: enabled
                ? () {
                    lab.feedback();
                    lab.action('spectrum_cycle');
                  }
                : null,
            child: const Text('切替'),
          ),
        ),
        if (model == 'dpx9000' && lab.state['platform'] != 'android')
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('拍に合わせる（試験機能）'),
            subtitle: const Text('Illusion・Heart Flash・Drivingの動きを曲の拍に合わせます。'),
            value: display['beat_sync_9000'] == true,
            onChanged: enabled
                ? (value) => change({'beat_sync_9000': value})
                : null,
          ),
        const SizedBox(height: 20),
        DropdownButtonFormField<String>(
          key: ValueKey('$topKey-${display[topKey]}'),
          initialValue: display[topKey] as String? ?? 'track',
          decoration: const InputDecoration(labelText: '上部表示 / DISP'),
          items: [
            for (final mode in DeckImage.topModes(model))
              DropdownMenuItem(
                value: mode,
                child: Text(
                  const {
                    'track': '曲情報',
                    'dolphin': 'イルカ',
                    'character': 'キャラクター',
                    'clock': '時計',
                  }[mode]!,
                ),
              ),
          ],
          onChanged: enabled ? (v) => change({topKey: v}) : null,
        ),
        if (lab.state['platform'] != 'android') ...[
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('起動時の演出'),
            subtitle: const Text('770MD・9000MJの起動演出。910MDは初期画面を表示します。'),
            value: display['opening_on_start'] != false,
            onChanged: enabled
                ? (value) => change({'opening_on_start': value})
                : null,
          ),
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('イメージ切替時の演出'),
            value: display['opening_on_switch'] != false,
            onChanged: enabled
                ? (value) => change({'opening_on_switch': value})
                : null,
          ),
        ],
        if (is770) ...[
          const SizedBox(height: 20),
          DropdownButtonFormField<String>(
            key: ValueKey('scroll-${display['scroll_mode']}'),
            initialValue: display['scroll_mode'] as String? ?? 'long',
            decoration: const InputDecoration(labelText: '曲名スクロール'),
            items: const [
              DropdownMenuItem(value: 'long', child: Text('長い曲名のみ')),
              DropdownMenuItem(value: 'always', child: Text('常時スクロール')),
            ],
            onChanged: enabled ? (v) => change({'scroll_mode': v}) : null,
          ),
        ],
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          title: const Text('曲名 / アーティスト名'),
          value: display['show_artist'] != false,
          onChanged: enabled ? (v) => change({'show_artist': v}) : null,
        ),
        const SizedBox(height: 20),
        if (model == 'dpx9000')
          for (final white in [false, true])
            ListTile(
              contentPadding: EdgeInsets.zero,
              title: Text(white ? 'ホワイトスペアナ / WHT' : 'レッドスペアナ / RED'),
              subtitle: Text(() {
                final index =
                    display[white ? 'white_9000' : 'red_9000'] as int? ?? 0;
                return index < 10
                    ? '${index + 1}'
                    : index == 10
                    ? 'SCAN'
                    : 'OFF';
              }()),
              trailing: FilledButton.tonal(
                onPressed:
                    enabled && (display['analyzer_9000'] as int? ?? 0) < 10
                    ? () => change({
                        'custom_9000': true,
                        white ? 'white_9000' : 'red_9000':
                            ((display[white ? 'white_9000' : 'red_9000']
                                        as int? ??
                                    0) +
                                1) %
                            12,
                      })
                    : null,
                child: const Text('切替'),
              ),
            ),
        if (is770)
          for (final white in [false, true])
            Padding(
              padding: const EdgeInsets.only(bottom: 16),
              child: ListTile(
                contentPadding: EdgeInsets.zero,
                title: Text(white ? 'ホワイトスペアナ / WH' : 'ブルースペアナ / B'),
                subtitle: Text(
                  patternName(
                    white,
                    display[white ? 'white_pattern' : 'blue_pattern'] as int? ??
                        2,
                  ),
                ),
                trailing: FilledButton.tonal(
                  onPressed: enabled
                      ? () => change({
                          'mode': 'custom',
                          white ? 'white_pattern' : 'blue_pattern':
                              ((display[white
                                              ? 'white_pattern'
                                              : 'blue_pattern']
                                          as int? ??
                                      2) +
                                  1) %
                              (white ? 7 : 8),
                        })
                      : null,
                  child: const Text('切替'),
                ),
              ),
            ),
        SwitchListTile(
          title: const Text('減光'),
          value: display['dimmed'] == true,
          onChanged: enabled ? (v) => change({'dimmed': v}) : null,
        ),
        if (is770)
          SwitchListTile(
            title: const Text('赤のアクセント'),
            value: display['red_enabled'] != false,
            onChanged: enabled ? (v) => change({'red_enabled': v}) : null,
          ),
        Text('明るさ  ${display['brightness'] ?? 13} / 13'),
        Slider(
          value: (display['brightness'] as num? ?? 13).toDouble(),
          min: 1,
          max: 13,
          divisions: 12,
          onChanged: enabled
              ? (v) => change({'brightness': v.round()}, sound: false)
              : null,
          onChangeEnd: enabled ? (_) => lab.feedback() : null,
        ),
      ],
    );
  }
}
