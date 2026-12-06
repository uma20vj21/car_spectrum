import 'package:flutter/material.dart';

import '../controllers/lab_controller.dart';

class SystemDspControls extends StatelessWidget {
  const SystemDspControls({super.key, required this.lab});
  final LabController lab;
  @override
  Widget build(BuildContext context) {
    if (lab.state['platform'] != 'android') return const SizedBox.shrink();
    final status = lab.state['system_dsp'] as Map? ?? {};
    final installed = status['installed'] == true;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          title: const Text('共通DSP（システム音声）'),
          subtitle: Text(
            installed
                ? '公式アプリ・FM/AM・MUSIC LIBRARYへ同じ独自DSPを適用します。別アプリで選曲している間も継続します。'
                : '対応するRoot／専用OS向けシステムモジュールが必要です。接続できない間、外部音楽を別方式の残響へ自動変更しません。',
          ),
          value: status['enabled'] != false,
          onChanged: lab.ready
              ? (value) => lab.command('user_settings', {'system_dsp': value})
              : null,
        ),
        Text('${status['message'] ?? 'システムモジュール未導入'}'),
        if (status['connected'] == true)
          Text(
            '処理フレーム: ${status['frames'] ?? 0} / 設定: ${status['config_crc'] ?? "—"}',
          ),
        if (status['normalization_gain_db'] is num)
          Text(
            '音量補正: ${(status['normalization_gain_db'] as num).toStringAsFixed(1)} dB / ピーク保護: ${((status['limiter_gain_db'] as num?) ?? 0).toStringAsFixed(1)} dB',
          ),
        if (status['route_unconfirmed'] == true)
          const Text('外部アプリのEQ・空間オーディオや出力先を確認してください。接続状態だけでは適用を保証できません。'),
        const Divider(height: 24),
      ],
    );
  }
}
