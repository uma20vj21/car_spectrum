import 'package:flutter/material.dart';

import '../controllers/lab_controller.dart';
import '../controllers/music_controller.dart';
import '../controllers/source_controller.dart';
import '../models/music_service.dart';
import 'library_panel.dart';
import 'system_dsp_controls.dart';

/// Shared-PCM library playback and official-app integration use separate tabs.
class NativeMusicPanel extends StatelessWidget {
  const NativeMusicPanel({
    super.key,
    required this.music,
    required this.lab,
    this.sources,
  });
  final MusicController music;
  final LabController lab;
  final SourceController? sources;

  @override
  Widget build(BuildContext context) => Dialog(
    insetPadding: EdgeInsets.zero,
    child: SizedBox(
      width: 1000,
      height: MediaQuery.sizeOf(context).height,
      child: AnimatedBuilder(
        animation: Listenable.merge([music, lab]),
        builder: (context, _) {
          final status = lab.state['music'] as Map? ?? {};
          final media = lab.state['media'] as Map? ?? {};
          final idle = !music.busy;
          final externalEq = status['external_eq'] as Map? ?? {};
          final spectrum = status['external_spectrum'] as Map? ?? {};
          final outputDsp = status['external_dsp'] as Map? ?? {};
          final preferences = lab.state['user_settings'] as Map? ?? {};
          final systemActive = lab.state['system_dsp']?['connected'] == true;
          final systemRequested = lab.state['system_dsp']?['enabled'] == true;
          return Column(
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 0, 4, 0),
                child: Row(
                  children: [
                    Expanded(
                      child: Wrap(
                        spacing: 8,
                        children: [
                          for (final provider in MusicService.androidApps)
                            ChoiceChip(
                              label: Text(provider.label),
                              selected: music.service == provider,
                              onSelected: idle
                                  ? (_) =>
                                        sources?.selectProvider(provider) ??
                                        music.openPage(provider)
                                  : null,
                            ),
                        ],
                      ),
                    ),
                    SizedBox(
                      width: 56,
                      height: 56,
                      child: IconButton(
                        tooltip: '閉じる',
                        onPressed: () => Navigator.pop(context),
                        icon: const Icon(Icons.close),
                      ),
                    ),
                  ],
                ),
              ),
              if (music.busy) const LinearProgressIndicator(minHeight: 2),
              const Divider(height: 1),
              if (music.service == MusicService.local)
                Expanded(child: LibraryPanel(lab: lab))
              else
                Expanded(
                  child: ListView(
                    padding: const EdgeInsets.all(16),
                    children: [
                      SystemDspControls(lab: lab),
                      const Text(
                        '曲の検索・選択・ログインは公式アプリで行います。未導入の場合はGoogle Playへ移動します。再生後はこのアプリへ戻ってください。',
                      ),
                      const SizedBox(height: 12),
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: [
                          FilledButton.icon(
                            onPressed: idle ? music.launchOfficial : null,
                            icon: const Icon(Icons.open_in_new),
                            label: Text(
                              status['installed'] == false
                                  ? 'Google Playで${music.service.label}を入手'
                                  : '${music.service.label}で曲を選ぶ',
                            ),
                          ),
                        ],
                      ),
                      if (status['installed'] == false)
                        const Padding(
                          padding: EdgeInsets.only(top: 8),
                          child: Text('この端末に公式アプリが見つかりません。上のボタンからインストールできます。'),
                        ),
                      const Divider(height: 28),
                      SwitchListTile(
                        contentPadding: EdgeInsets.zero,
                        title: const Text('外部DSP（端末出力全体・互換方式）'),
                        subtitle: const Text(
                          'Androidの音場近似・EQ・COMP・ATTを端末出力全体へ適用します。出力経路によって操作音にも効果が加わります。端末によっては利用できません。',
                        ),
                        value:
                            preferences['external_dsp'] == true &&
                            !systemActive,
                        onChanged:
                            lab.ready &&
                                idle &&
                                !systemActive &&
                                !systemRequested
                            ? (v) => lab.command('user_settings', {
                                'external_dsp': v,
                              })
                            : null,
                      ),
                      Text('${outputDsp['message'] ?? '外部DSP OFF'}'),
                      const SizedBox(height: 12),
                      SwitchListTile(
                        contentPadding: EdgeInsets.zero,
                        title: const Text('再生中の音楽アプリへ自動追従'),
                        subtitle: const Text(
                          'Apple Music / Spotify間の切替。ラジオ受信中は切り替えません。',
                        ),
                        value: preferences['music_follow'] == true,
                        onChanged: lab.ready && idle
                            ? (v) => lab.command('user_settings', {
                                'music_follow': v,
                              })
                            : null,
                      ),
                      Text(
                        status['access'] == true
                            ? '曲情報・再生操作へのアクセス：許可済み'
                            : '曲名表示と曲操作には、通知へのアクセス許可が必要です。',
                      ),
                      const Text(
                        'Apple Music・Spotifyの選択した再生セッションだけを使用します。通知本文は使用・保存しません。',
                      ),
                      Align(
                        alignment: Alignment.centerLeft,
                        child: OutlinedButton.icon(
                          onPressed: idle ? music.requestMediaAccess : null,
                          icon: const Icon(Icons.settings),
                          label: const Text('通知へのアクセス設定'),
                        ),
                      ),
                      const SizedBox(height: 8),
                      Text(
                        media['available'] == true
                            ? '${media['title'] ?? ''}\n${media['artist'] ?? ''}'
                            : '公式アプリで曲を再生すると曲情報が表示されます。',
                      ),
                      Wrap(
                        spacing: 8,
                        children: [
                          IconButton(
                            tooltip: '前の曲',
                            onPressed: media['can_previous'] == true
                                ? () => lab.command('media', {
                                    'action': 'previous',
                                  })
                                : null,
                            icon: const Icon(Icons.skip_previous),
                          ),
                          IconButton(
                            tooltip: '再生 / 一時停止',
                            onPressed: media['can_toggle'] == true
                                ? () =>
                                      lab.command('media', {'action': 'toggle'})
                                : null,
                            icon: Icon(
                              media['playing'] == true
                                  ? Icons.pause
                                  : Icons.play_arrow,
                            ),
                          ),
                          IconButton(
                            tooltip: '次の曲',
                            onPressed: media['can_next'] == true
                                ? () => lab.command('media', {'action': 'next'})
                                : null,
                            icon: const Icon(Icons.skip_next),
                          ),
                          TextButton(
                            onPressed: idle ? music.reload : null,
                            child: const Text('状態を更新'),
                          ),
                        ],
                      ),
                      const Divider(height: 28),
                      SwitchListTile(
                        contentPadding: EdgeInsets.zero,
                        title: const Text('外部EQ（対応セッションのみ）'),
                        subtitle: const Text(
                          '有効後に公式アプリで再生し直してください。接続後はメインのEQと設定のユーザーEQが使えます。',
                        ),
                        value: preferences['external_eq'] == true,
                        onChanged:
                            lab.ready &&
                                idle &&
                                !systemActive &&
                                preferences['external_dsp'] != true
                            ? (v) => lab.command('user_settings', {
                                'external_eq': v,
                              })
                            : null,
                      ),
                      Text('${externalEq['message'] ?? '外部EQ OFF'}'),
                      const Divider(height: 28),
                      SwitchListTile(
                        contentPadding: EdgeInsets.zero,
                        title: const Text('外部音声のスペアナ'),
                        subtitle: const Text(
                          '画面表示中だけ端末の再生音全体を解析します。録音権限が必要ですが、マイク・音声保存は使用しません。',
                        ),
                        value: preferences['external_spectrum'] == true,
                        onChanged:
                            lab.ready &&
                                idle &&
                                !systemActive &&
                                !systemRequested
                            ? (v) => v
                                  ? lab.command('spectrum_enable')
                                  : lab.command('user_settings', {
                                      'external_spectrum': false,
                                    })
                            : null,
                      ),
                      Text('${spectrum['message'] ?? '外部スペアナ OFF'}'),
                      const SizedBox(height: 8),
                      const Text(
                        '外部DSPは端末全体の互換処理で、ラジオ用の独自DSPとは音響特性が異なります。外部EQは個別セッションに対応する再生アプリ用です。外部スペアナは端末や音声の種類によって取得できない場合があります。',
                      ),
                      if (music.error != null)
                        Padding(
                          padding: const EdgeInsets.only(top: 10),
                          child: Text(music.error!),
                        ),
                    ],
                  ),
                ),
            ],
          );
        },
      ),
    ),
  );
}
