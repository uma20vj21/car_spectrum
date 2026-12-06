/// Playback text uses the player's reported clock, never a fabricated duration.
class MediaText {
  const MediaText(this.title, this.time, this.artist);
  final String title, time, artist;
  String line({bool showArtist = true}) =>
      showArtist && artist.isNotEmpty ? '$title / $artist' : title;
  static String displayClock(DateTime now) {
    final japan = now.toUtc().add(const Duration(hours: 9));
    String two(int value) => value.toString().padLeft(2, '0');
    return '${two(japan.month)}/${two(japan.day)} ${two(japan.hour)}:${two(japan.minute)}';
  }

  static String source(Map<String, dynamic> state) {
    if (state['source'] == 'demo') return 'LAB AUDIO';
    if (state['source'] == 'file') return 'AUDIO FILE';
    return state['media']?['available'] == true ? 'Apple Music' : 'PC AUDIO';
  }

  static String clock(num seconds) {
    final value = seconds.clamp(0, 359999).floor();
    return '${(value ~/ 60).toString().padLeft(2, '0')}:${(value % 60).toString().padLeft(2, '0')}';
  }

  factory MediaText.fromState(Map<String, dynamic> state) {
    if ((state['source'] ?? 'pc') != 'pc') {
      return MediaText(
        state['source_name']?.toString() ?? 'FILE',
        '${clock(state['position'] as num? ?? 0)} / ${clock(state['preview_length'] as num? ?? 0)}',
        '',
      );
    }
    final media = state['media'] as Map? ?? {};
    if (media['available'] != true) {
      return MediaText(
        state['platform'] == 'android' ? 'ANDROID AUDIO' : 'PC AUDIO',
        '--:-- / --:--',
        '',
      );
    }
    final time = media['timeline_available'] == true
        ? '${clock(media['position'] as num? ?? 0)} / ${clock(media['duration'] as num? ?? 0)}'
        : '--:-- / --:--';
    return MediaText(
      media['title']?.toString() ?? 'Apple Music',
      time,
      media['artist']?.toString() ?? '',
    );
  }
}
