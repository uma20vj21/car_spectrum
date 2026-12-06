import 'dart:async';

import 'package:flutter/material.dart';
import 'package:webview_flutter_windows/webview_flutter_windows.dart';

import '../controllers/lab_controller.dart';
import '../controllers/music_controller.dart';
import '../models/music_service.dart';
import '../controllers/source_controller.dart';
import 'native_music_panel.dart';

class MusicPanel extends StatefulWidget {
  const MusicPanel({
    super.key,
    required this.music,
    required this.lab,
    this.sources,
  });
  final SourceController? sources;
  final MusicController music;
  final LabController lab;

  @override
  State<MusicPanel> createState() => _MusicPanelState();
}

class _MusicPanelState extends State<MusicPanel> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) unawaited(widget.music.initialize());
    });
  }

  @override
  Widget build(BuildContext context) => widget.music.native
      ? NativeMusicPanel(
          music: widget.music,
          lab: widget.lab,
          sources: widget.sources,
        )
      : Dialog(
          insetPadding: const EdgeInsets.all(12),
          child: SizedBox(
            width: 1280,
            height: MediaQuery.sizeOf(context).height * 0.94,
            child: AnimatedBuilder(
              animation: widget.music,
              builder: (context, _) {
                final music = widget.music;
                return Column(
                  children: [
                    Padding(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 4,
                      ),
                      child: Row(
                        children: [
                          Text(music.service.label),
                          const Spacer(),
                          if (!music.service.isRadio)
                            TextButton.icon(
                              onPressed: () => music.navigate('search'),
                              icon: const Icon(Icons.search),
                              label: const Text('検索'),
                            ),
                          if (!music.service.isRadio)
                            TextButton.icon(
                              onPressed: () => music.navigate('library'),
                              icon: const Icon(Icons.library_music),
                              label: const Text('ライブラリ'),
                            ),
                          IconButton(
                            tooltip: '外部ブラウザーで開く',
                            onPressed: () => widget.lab.command('music_open', {
                              'url': music.pageUrl,
                            }),
                            icon: const Icon(Icons.open_in_browser),
                          ),
                          IconButton(
                            tooltip: '再読み込み',
                            onPressed: music.reload,
                            icon: const Icon(Icons.refresh),
                          ),
                          IconButton(
                            tooltip: '閉じる',
                            onPressed: () => Navigator.pop(context),
                            icon: const Icon(Icons.close),
                          ),
                        ],
                      ),
                    ),
                    if (music.loading)
                      const LinearProgressIndicator(minHeight: 2),
                    const Divider(height: 1),
                    Expanded(
                      child: music.ready && music.error == null
                          ? Webview(music.browser!)
                          : Center(
                              child: Column(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  if (music.error == null)
                                    const CircularProgressIndicator(),
                                  if (music.error != null) ...[
                                    Padding(
                                      padding: const EdgeInsets.all(16),
                                      child: Text(music.error!),
                                    ),
                                    OutlinedButton(
                                      onPressed: music.reload,
                                      child: const Text('再試行'),
                                    ),
                                    TextButton(
                                      onPressed: () => widget.lab.command(
                                        'music_open',
                                        {'url': music.pageUrl},
                                      ),
                                      child: const Text('ブラウザーで開く'),
                                    ),
                                  ],
                                ],
                              ),
                            ),
                    ),
                    Padding(
                      padding: const EdgeInsets.all(8),
                      child: Text(
                        music.service == MusicService.community
                            ? 'JCBA公式プレーヤーです。放送が途切れる場合はプレーヤー内のバッファを30秒にしてください。'
                            : music.service == MusicService.direct
                            ? 'DIRECT FMは外部ブラウザー・iframeを使わない局のみ再生します。設定ファイルのURLが必要です。'
                            : music.service == MusicService.radio
                            ? '利用条件の確認・ログイン・再生は公式画面で行ってください。エリア外はエリアフリー契約が必要です。'
                            : '各サービスの公式画面です。認証・契約条件に従って再生します。再生できない場合は右上から外部ブラウザーで開いてください。',
                        style: const TextStyle(fontSize: 12),
                      ),
                    ),
                  ],
                );
              },
            ),
          ),
        );
}
