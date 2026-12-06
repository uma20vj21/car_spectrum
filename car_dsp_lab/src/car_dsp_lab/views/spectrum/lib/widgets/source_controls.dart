import 'package:flutter/material.dart';

import '../controllers/source_controller.dart';
import '../models/music_service.dart';
import '../models/radio_station.dart';

class SourceControls extends StatelessWidget {
  const SourceControls({
    super.key,
    required this.sources,
    required this.open,
    this.musicSettings,
  });
  final SourceController sources;
  final VoidCallback open;
  final VoidCallback? musicSettings;
  @override
  Widget build(BuildContext context) => AnimatedBuilder(
    animation: sources,
    builder: (context, _) => ListView(
      padding: const EdgeInsets.all(20),
      children: [
        Text('音楽アプリ', style: Theme.of(context).textTheme.titleMedium),
        Text(
          sources.music.native
              ? 'MUSIC LIBRARYはアプリ内再生と共通DSPに対応します。Apple Music／Spotifyは公式アプリ連携です。'
              : 'SRCで使うアプリを選択。認証は各サービスの公式画面で行います。',
        ),
        const SizedBox(height: 12),
        for (final provider
            in sources.music.native
                ? MusicService.androidApps
                : MusicService.musicApps)
          ListTile(
            leading: Icon(
              sources.provider == provider
                  ? Icons.radio_button_checked
                  : Icons.radio_button_off,
            ),
            title: Text(provider.label),
            onTap: sources.busy ? null : () => sources.selectProvider(provider),
            trailing: OutlinedButton(
              onPressed: sources.busy
                  ? null
                  : () async {
                      await sources.selectProvider(provider);
                      if (context.mounted) open();
                    },
              child: Text(
                provider == MusicService.local
                    ? 'アプリ内で曲を選ぶ'
                    : sources.music.native
                    ? '公式アプリで曲を選ぶ'
                    : '開く / 認証',
              ),
            ),
          ),
        if (sources.music.native && musicSettings != null)
          Align(
            alignment: Alignment.centerLeft,
            child: OutlinedButton.icon(
              onPressed: musicSettings,
              icon: const Icon(Icons.link),
              label: const Text('曲情報・DSP・スペアナの連携設定'),
            ),
          ),
        const Divider(height: 32),
        Text('ラジオ', style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 12),
        DropdownButtonFormField<String>(
          initialValue: sources.reception,
          decoration: const InputDecoration(labelText: '受信方法'),
          items: const [
            DropdownMenuItem(value: 'network', child: Text('ネット回線')),
            DropdownMenuItem(value: 'antenna', child: Text('アンテナ / 受信機未接続')),
          ],
          onChanged: sources.busy ? null : (v) => sources.setReception(v!),
        ),
        const SizedBox(height: 18),
        if (sources.reception == 'antenna')
          const Text('カーアンテナに接続するPC制御対応の受信機が必要です。現在は未接続のため、受信・周波数操作はできません。')
        else ...[
          const Text('ラジオは常時ライブ受信です。＋／−で選局し、受信を終えるときはSRCで音楽アプリへ切り替えます。'),
          const SizedBox(height: 18),
          DropdownButtonFormField<String>(
            initialValue: sources.fmService,
            decoration: const InputDecoration(labelText: 'FMの配信サービス'),
            items: const [
              DropdownMenuItem(
                value: 'radiko',
                child: Text('radiko / 民放FM・NHK'),
              ),
              DropdownMenuItem(
                value: 'jcba',
                child: Text('JCBA / 全国のコミュニティFM'),
              ),
              DropdownMenuItem(value: 'direct', child: Text('追加した配信URL（任意）')),
            ],
            onChanged: sources.busy ? null : (v) => sources.setFmService(v!),
          ),
          const SizedBox(height: 14),
          Text(
            sources.direct
                ? 'DIRECT FMはbackups/direct_fm_stations.jsonに設定した局のみ再生できます。AMはradikoを使用します。'
                : 'JCBAは国内で無料。radikoとは放送局が異なります。AMはradikoを使用します。',
          ),
          const SizedBox(height: 18),
          DropdownButtonFormField<int>(
            initialValue: sources.region,
            decoration: const InputDecoration(labelText: '聴きたい地域 / 全国47都道府県'),
            items: [
              for (var i = 0; i < prefectures.length; i++)
                DropdownMenuItem(value: i + 1, child: Text(prefectures[i])),
            ],
            onChanged: sources.busy ? null : (v) => sources.setRegion(v!),
          ),
          const SizedBox(height: 14),
          const Text(
            '地域選択は放送局一覧の切替です。実際の聴取エリアはradikoが判定します。このプレーヤーは無料のエリア内ライブに対応します。全国のコミュニティFMはJCBAを選択してください。',
          ),
          const SizedBox(height: 10),
          const Text(
            'ラジオ＋/−で局を切替。＋を1秒長押しすると一覧を更新して次の局へ移動します。ネット受信では周波数の代わりに局名を表示します。',
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 12,
            children: [
              OutlinedButton(
                onPressed: sources.busy
                    ? null
                    : () => sources.refresh(force: true),
                child: const Text('局一覧を更新'),
              ),
              OutlinedButton(
                onPressed: sources.isRadio
                    ? (sources.canReconnect ? open : null)
                    : sources.busy
                    ? null
                    : () async {
                        await sources.cycle();
                      },
                child: Text(sources.isRadio ? '再接続' : 'ラジオに切替'),
              ),
            ],
          ),
          if (sources.isRadio && sources.bandStations.isNotEmpty)
            DropdownButtonFormField<String>(
              key: ValueKey(
                '${sources.region}-${sources.source}-${sources.station?.id}',
              ),
              initialValue: sources.station?.id,
              decoration: InputDecoration(labelText: '${sources.source}の放送局'),
              items: [
                for (final station in sources.bandStations)
                  DropdownMenuItem(
                    value: station.id,
                    child: Text(station.name),
                  ),
              ],
              onChanged: sources.canTune
                  ? (v) => sources.selectStation(v!)
                  : null,
            ),
          if (sources.busy) const LinearProgressIndicator(),
          if (sources.error != null || sources.playbackError != null)
            Text(
              sources.error ?? sources.playbackError!,
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
        ],
      ],
    ),
  );
}
