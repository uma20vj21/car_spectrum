import 'package:flutter/material.dart';

import '../controllers/lab_controller.dart';

/// Search and panel dismissal never send playback commands.
class LibraryPanel extends StatefulWidget {
  const LibraryPanel({super.key, required this.lab});
  final LabController lab;
  @override
  State<LibraryPanel> createState() => _LibraryPanelState();
}

class _LibraryPanelState extends State<LibraryPanel> {
  String query = '';
  @override
  Widget build(BuildContext context) => AnimatedBuilder(
    animation: widget.lab,
    builder: (context, _) {
      final library = widget.lab.state['library'] as Map? ?? {};
      final tracks = (library['tracks'] as List? ?? []).whereType<Map>();
      final search = query.trim().toLowerCase();
      final visible = tracks.where(
        (track) => '${track['title']} ${track['artist']}'
            .toLowerCase()
            .contains(search),
      );
      final current = library['current_id'];
      return ListView(
        children: [
          Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  '音声ファイルをこのアプリで再生します。FM/AMと同じ反射・エコー・EQを使用します。Apple Music／Spotifyのサブスク曲・保護されたダウンロードは取り込めません。',
                ),
                const SizedBox(height: 8),
                Wrap(
                  spacing: 8,
                  children: [
                    FilledButton.icon(
                      onPressed: widget.lab.ready
                          ? () => widget.lab.command('library_pick')
                          : null,
                      icon: const Icon(Icons.library_music),
                      label: const Text('音声ファイルを追加'),
                    ),
                    Text('${tracks.length}曲'),
                  ],
                ),
                const SizedBox(height: 8),
                TextField(
                  decoration: const InputDecoration(
                    labelText: '曲名・アーティストを検索',
                    prefixIcon: Icon(Icons.search),
                  ),
                  onChanged: (value) => setState(() => query = value),
                ),
                if (widget.lab.failure != null) Text(widget.lab.failure!),
              ],
            ),
          ),
          if (visible.isEmpty)
            Padding(
              padding: const EdgeInsets.all(16),
              child: Text(
                tracks.isEmpty ? '再生する音声ファイルを追加してください。' : '該当する曲がありません。',
              ),
            ),
          for (final track in visible)
            ListTile(
              selected: track['id'] == current,
              leading: Icon(
                track['id'] == current ? Icons.graphic_eq : Icons.music_note,
              ),
              title: Text('${track['title']}', maxLines: 2),
              subtitle: Text('${track['artist']}'),
              trailing: IconButton(
                tooltip: '一覧から外す（ファイルは保持）',
                icon: const Icon(Icons.playlist_remove),
                onPressed: widget.lab.ready
                    ? () => widget.lab.command('library_remove', {
                        'id': track['id'],
                      })
                    : null,
              ),
              onTap: widget.lab.ready
                  ? () =>
                        widget.lab.command('library_play', {'id': track['id']})
                  : null,
            ),
        ],
      );
    },
  );
}
