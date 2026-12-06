import 'package:flutter/material.dart';

import '../controllers/lab_controller.dart';
import 'system_dsp_controls.dart';

/// Receiver DSP adjustments, with the same unavailable states as the manual.
class DspControls extends StatelessWidget {
  const DspControls({super.key, required this.lab});
  final LabController lab;

  @override
  Widget build(BuildContext context) {
    final s = lab.settings;
    final ready =
        lab.ready &&
        !lab.waiting &&
        lab.state['exporting'] != true &&
        lab.state['effects_available'] != false;
    final enabled = ready && lab.dspEnabled;
    final effect = enabled && s['preset_key'] != 'k_bypass';
    final presets = (lab.catalog['presets'] as List? ?? []).cast<Map>();
    void patch(String key, Object value) {
      lab.feedback();
      lab.patch({key: value});
    }

    Widget group(String title, String help, Widget child) => Padding(
      padding: const EdgeInsets.only(bottom: 22),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(title, style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 6),
          child,
          const SizedBox(height: 5),
          Text(help, style: Theme.of(context).textTheme.bodySmall),
        ],
      ),
    );
    Widget choices(
      String key,
      List<Object> values,
      List<String> labels,
      bool active, {
      Object? fallback,
    }) => Wrap(
      spacing: 8,
      runSpacing: 6,
      children: [
        for (var i = 0; i < values.length; i++)
          ChoiceChip(
            key: ValueKey('$key-${values[i]}'),
            label: Text(labels[i]),
            selected: (s[key] ?? fallback) == values[i],
            onSelected: active ? (_) => patch(key, values[i]) : null,
          ),
      ],
    );
    const positions = ['All', 'Front Right', 'Front Left', 'Front', 'Rear'];
    final current = presets
        .where((p) => p['key'] == s['preset_key'])
        .firstOrNull;
    return SingleChildScrollView(
      padding: const EdgeInsets.all(18),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SystemDspControls(lab: lab),
          Wrap(
            spacing: 12,
            runSpacing: 12,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text(lab.dspEnabled ? 'DSP ON' : 'DSP OFF'),
              if (lab.state['effects_available'] == false)
                const Text('公式アプリの再生中に、ソースの連携設定で外部DSPを有効にしてください。'),
              if (lab.state['music']?['external_dsp']?['connected'] == true)
                const Text('端末出力全体へAndroid音場近似を適用中。残響・定位・エコーはラジオ用DSPと異なります。'),
              if (!lab.dspEnabled)
                FilledButton(
                  onPressed: ready
                      ? () {
                          lab.feedback();
                          lab.action('dsp_cycle');
                        }
                      : null,
                  child: const Text('DSPを開始'),
                ),
              const Text('OFFにするには、メイン画面のDSPを1秒長押し'),
            ],
          ),
          const SizedBox(height: 16),
          group(
            'サウンドフィールド',
            current?['description']?.toString() ?? '',
            DropdownButtonFormField<String>(
              key: ValueKey('dsp-preset-${s['preset_key']}'),
              initialValue: s['preset_key'] as String?,
              isExpanded: true,
              decoration: const InputDecoration(labelText: 'SFC / 音場'),
              items: [
                for (final p in presets)
                  DropdownMenuItem(
                    value: p['key'] as String,
                    child: Text('${p['name']}'),
                  ),
              ],
              onChanged: ready
                  ? (v) async {
                      await lab.flushSettings();
                      if (v != null) patch('preset_key', v);
                    }
                  : null,
            ),
          ),
          group(
            'SFCレベル',
            s['preset_key'] == 'k_bypass'
                ? 'Bypassでは調整できません。'
                : '効果音の大きさを調整します。Highは残響を強め、音割れを抑える余裕を確保します。',
            choices(
              'nuance',
              ['Low', 'Mid', 'High'],
              ['Low', 'Mid', 'High'],
              effect,
            ),
          ),
          group(
            'DSPバスブースト / DBB',
            '効果音に元の低音を補います。STEPが上がるほど補う帯域が広がります。Bypassでは無効です。',
            choices(
              'dbb_step',
              [1, 2, 3],
              ['STEP1 · 狭い', 'STEP2', 'STEP3 · 広い'],
              effect,
              fallback: 2,
            ),
          ),
          group(
            'ポジション / POSI',
            '音量バランスではなく、音場のタイミングを調整します。2ch出力での仮想表現です。',
            Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                choices('position', positions, [
                  'ALL',
                  'Front-Right',
                  'Front-Left',
                  'Front',
                  'Rear',
                ], enabled),
                TextButton.icon(
                  onPressed: enabled
                      ? () => patch(
                          'position',
                          positions[(positions.indexOf(
                                    s['position'] as String? ?? 'All',
                                  ) +
                                  1) %
                              positions.length],
                        )
                      : null,
                  icon: const Icon(Icons.event_seat),
                  label: const Text('ポジションを切替'),
                ),
              ],
            ),
          ),
          group(
            'コンプレッション / COMP',
            '小さい音だけを持ち上げます。Step1 → Step3の順で強くなります。',
            choices(
              'compression',
              [0, 1, 2, 3],
              ['OFF', 'Step1', 'Step2', 'Step3'],
              enabled,
              fallback: 0,
            ),
          ),
          group(
            'ルームサイズ',
            'スピーカーの間隔に合わせます。ALLでは調整できません。',
            choices(
              'room',
              ['Small', 'Medium', 'Large'],
              ['Small', 'Medium', 'Large'],
              enabled && s['position'] != 'All',
            ),
          ),
          ExpansionTile(
            title: const Text('音場の詳細調整'),
            children: [
              for (final entry in const {
                'early_pct': '初期反射',
                'late_pct': '後期残響',
                'echo_pct': '反響の繰り返し',
                'rear_pct': 'リア効果',
                'bass_db': '低域 EQ',
                'treble_db': '高域 EQ',
              }.entries)
                if (lab.catalog['ranges']?[entry.key] is List)
                  Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        '${entry.value}  ${s[entry.key] ?? 0}${entry.key.endsWith('_db') ? ' dB' : '%'}',
                      ),
                      Slider(
                        value: (s[entry.key] as num? ?? 0).toDouble(),
                        min: (lab.catalog['ranges'][entry.key][0] as num)
                            .toDouble(),
                        max: (lab.catalog['ranges'][entry.key][1] as num)
                            .toDouble(),
                        divisions: entry.key.endsWith('_db') ? 12 : 40,
                        onChanged: (entry.key.endsWith('_db') ? ready : effect)
                            ? (v) => lab.patch({entry.key: v.round()})
                            : null,
                        onChangeEnd:
                            (entry.key.endsWith('_db') ? ready : effect)
                            ? (_) => lab.feedback()
                            : null,
                      ),
                    ],
                  ),
            ],
          ),
        ],
      ),
    );
  }
}
