import 'package:flutter/material.dart';

import '../controllers/lab_controller.dart';
import 'dsp_controls.dart';

class LabControls extends StatefulWidget {
  const LabControls({
    super.key,
    required this.lab,
    required this.onText,
    required this.section,
  });
  final LabController lab;
  final ValueChanged<String> onText;
  final int section;
  @override
  State<LabControls> createState() => _LabControlsState();
}

class _LabControlsState extends State<LabControls> {
  final _start = TextEditingController(text: '0');
  final _length = TextEditingController(text: '12');
  LabController get lab => widget.lab;
  Map<String, dynamic> get settings => lab.settings;
  bool get available =>
      lab.ready && !lab.waiting && lab.state['exporting'] != true;
  Object? _lastSource;
  Object? _lastStart;
  Object? _lastLength;
  @override
  void didUpdateWidget(covariant LabControls oldWidget) {
    super.didUpdateWidget(oldWidget);
    final source = lab.state['source_path'] ?? lab.state['source'];
    final start = lab.state['preview_start'];
    final length = lab.state['preview_length'];
    if (source != _lastSource || start != _lastStart) {
      if (start != null) _start.text = '$start';
    }
    if (length != _lastLength && length != null) _length.text = '$length';
    _lastSource = source;
    _lastStart = start;
    _lastLength = length;
  }

  @override
  void dispose() {
    _start.dispose();
    _length.dispose();
    super.dispose();
  }

  Widget button(
    String text,
    String method, {
    bool enabled = true,
    Map<String, dynamic> params = const {},
  }) => OutlinedButton(
    onPressed: available && enabled
        ? () {
            lab.feedback();
            lab.action(method, params);
          }
        : null,
    child: Text(text),
  );

  Widget equalizer({bool edit = false}) {
    final editable =
        available &&
        (lab.state['eq_available'] ?? lab.state['effects_available']) != false;
    final models = lab.catalog['eq_models'] as Map? ?? {};
    final model = settings['eq_model'] as String?;
    final spec = models[model] as Map?;
    if (spec == null) return const Center(child: Text('EQを準備しています…'));
    final bands = List<num>.from(spec['bands']);
    final gains = edit ? lab.userGains : List<num>.from(settings['eq_gains']);
    final step = (spec['step_db'] as num).toDouble();
    final limit = (spec['limit'] as num).toDouble();
    return SingleChildScrollView(
      padding: const EdgeInsets.all(12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            spec['name'] as String,
            style: Theme.of(context).textTheme.titleMedium,
          ),
          const SizedBox(height: 14),
          if (!editable && lab.state['effects_available'] == false)
            const Text('Openから外部EQを有効にできます。接続には再生アプリの対応が必要です。'),
          if (!edit) button('EQ 切替', 'eq_cycle', enabled: editable),
          if (edit)
            const Text(
              '調整するとユーザーEQとして保存し、その場で反映します。',
              style: TextStyle(fontSize: 12),
            ),
          if (edit)
            SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: SizedBox(
                width: (bands.length * 68).toDouble(),
                height: MediaQuery.sizeOf(context).height < 600 ? 150 : 230,
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    for (var i = 0; i < bands.length; i++)
                      Expanded(
                        child: Column(
                          children: [
                            Text(
                              bands[i] >= 1000
                                  ? '${bands[i] / 1000}k'
                                  : '${bands[i]}',
                            ),
                            Expanded(
                              child: RotatedBox(
                                quarterTurns: 3,
                                child: Slider(
                                  value: i < gains.length
                                      ? gains[i].toDouble()
                                      : 0,
                                  min: -limit * step,
                                  max: limit * step,
                                  divisions: (limit * 2).round(),
                                  onChanged: editable
                                      ? (v) => lab.eqBand(
                                          i,
                                          (v / step).round() * step,
                                        )
                                      : null,
                                  onChangeEnd: editable
                                      ? (_) => lab.feedback()
                                      : null,
                                ),
                              ),
                            ),
                            Text('${i < gains.length ? gains[i] : 0} dB'),
                          ],
                        ),
                      ),
                  ],
                ),
              ),
            ),
          Text(
            'LEVEL −6〜+6（±9 dB）。プリセットは説明書の表示図に合わせています。',
            style: Theme.of(context).textTheme.bodySmall,
          ),
          if (edit)
            Wrap(
              spacing: 10,
              runSpacing: 8,
              children: [
                for (var slot = 1; slot <= 3; slot++) ...[
                  button(
                    'M$slot 呼出',
                    'eq_memory',
                    enabled: editable,
                    params: {'slot': slot},
                  ),
                  button(
                    'M$slot 保存',
                    'eq_memory',
                    enabled: editable,
                    params: {'slot': slot, 'save': true},
                  ),
                ],
              ],
            ),
        ],
      ),
    );
  }

  Widget files() => lab.state['platform'] == 'android'
      ? const Padding(
          padding: EdgeInsets.all(20),
          child: Text('Android版の音声ファイルLABは準備中です。ネットラジオはSRCから選択できます。'),
        )
      : SingleChildScrollView(
          padding: const EdgeInsets.all(12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Wrap(
                spacing: 12,
                runSpacing: 8,
                children: [
                  button('音声ファイルを開く', 'open_file', enabled: !lab.busy),
                  button('LAB内蔵音を選択', 'demo', enabled: !lab.busy),
                  button(
                    lab.state['playing'] == true ? '■ ファイル停止' : '▶ ファイル再生',
                    'play',
                    enabled:
                        lab.state['source'] != 'pc' &&
                        lab.state['file_loaded'] == true &&
                        !lab.busy,
                  ),
                  button(
                    'WAVに保存',
                    'export',
                    enabled:
                        lab.state['source'] != 'pc' &&
                        lab.state['file_loaded'] == true &&
                        !lab.busy,
                  ),
                ],
              ),
              const SizedBox(height: 12),
              Text(
                lab.state['source_path']?.toString() ??
                    (lab.state['source'] == 'demo'
                        ? 'LAB内蔵音 / 12秒'
                        : 'ファイルを選択してください'),
              ),
              const SizedBox(height: 14),
              Wrap(
                spacing: 12,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  SizedBox(
                    width: 180,
                    child: TextField(
                      controller: _start,
                      keyboardType: TextInputType.number,
                      decoration: const InputDecoration(labelText: '開始位置（秒）'),
                    ),
                  ),
                  SizedBox(
                    width: 180,
                    child: TextField(
                      controller: _length,
                      keyboardType: TextInputType.number,
                      decoration: const InputDecoration(labelText: '長さ（5〜30秒）'),
                    ),
                  ),
                  OutlinedButton(
                    onPressed: available && !lab.busy
                        ? () {
                            lab.feedback();
                            lab.action('preview', {
                              'start': _start.text,
                              'length': _length.text,
                            });
                          }
                        : null,
                    child: const Text('プレビュー区間を変更'),
                  ),
                ],
              ),
            ],
          ),
        );

  Widget setup() => SingleChildScrollView(
    padding: const EdgeInsets.all(12),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text('出力: ${lab.state['output_name'] ?? '接続待ち'}'),
        if (lab.state['app_version'] != null)
          Text('アプリ版: ${lab.state['app_version']}'),
        if (lab.state['platform'] == 'android') ...[
          const SizedBox(height: 8),
          button(
            lab.state['home_shortcut']?['pinned'] == true
                ? 'ホームに追加済み'
                : 'ホームにアイコンを追加',
            'home_pin',
            enabled:
                lab.state['home_shortcut']?['supported'] == true &&
                lab.state['home_shortcut']?['pinned'] != true,
          ),
        ],
        Text('サンプルレート: ${lab.state['sample_rate'] ?? '—'} Hz'),
        const SizedBox(height: 12),
        Wrap(
          spacing: 12,
          runSpacing: 8,
          children: [
            button('音声診断を保存', 'diagnostics'),
            if (lab.state['platform'] != 'android')
              button('Windows / Bluetoothの使い方', 'help'),
            OutlinedButton(
              onPressed: !lab.ready && !lab.connecting
                  ? () {
                      lab.feedback();
                      lab.connect();
                    }
                  : null,
              child: const Text('音声処理へ再接続'),
            ),
          ],
        ),
        const SizedBox(height: 12),
        Text(lab.status),
        if (lab.state['platform'] == 'android') ...[
          const Text('音量は端末のメディア出力、ATTはアプリ内の再生音を調整します。'),
          const Text('有線・Bluetooth・スピーカーの切替はAndroidの出力選択を使用します。'),
        ] else ...[
          if (lab.state['media']?['available'] != true)
            const Text('再生・曲送りを使うにはApple Musicで曲を一度再生してください。'),
          const Text('音量ボタンはWindows既定出力を操作します。'),
          Text(
            lab.state['registering'] == true
                ? '出力機器を自動登録しています…'
                : '新しい既定出力機器は自動登録します。',
          ),
          const Text('初回登録時はWindowsの管理者確認が表示され、再生音が一時停止します。'),
        ],
        if (lab.state['monitor_error'] != null)
          Text('出力監視: ${lab.state['monitor_error']}'),
        const SizedBox(height: 16),
        const Text(
          '表示はDPX-770MDの説明書・動画、音場処理は既存LABを基準にしています。\n'
          'EQはDPX-770MDの9帯域・13段階です。',
        ),
      ],
    ),
  );

  @override
  Widget build(BuildContext context) => switch (widget.section) {
    0 => DspControls(lab: lab),
    1 => equalizer(),
    2 => files(),
    5 => equalizer(edit: true),
    _ => setup(),
  };
}
