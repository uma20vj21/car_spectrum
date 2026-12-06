enum MusicService {
  local(
    'MUSIC LIBRARY',
    'https://library.cardsp.local/',
    'https://library.cardsp.local/',
  ),
  apple(
    'Apple Music',
    'https://music.apple.com/jp/search',
    'https://music.apple.com/jp/library/recently-added',
  ),
  spotify(
    'Spotify',
    'https://open.spotify.com/search',
    'https://open.spotify.com/collection/tracks',
  ),
  line(
    'LINE MUSIC',
    'https://music.line.me/webapp/',
    'https://music.line.me/webapp/',
  ),
  radio('radiko', 'https://radiko.jp/', 'https://radiko.jp/'),
  community('JCBA', 'https://www.jcbasimul.com/', 'https://www.jcbasimul.com/'),
  direct('DIRECT FM', 'https://direct.fm.local/', 'https://direct.fm.local/');

  const MusicService(this.label, this.home, this.library);
  final String label, home, library;
  String get host => Uri.parse(home).host;
  bool get isRadio => this == radio || this == community || this == direct;
  static const musicApps = [apple, spotify, line];
  static const androidApps = [local, apple, spotify];
}
