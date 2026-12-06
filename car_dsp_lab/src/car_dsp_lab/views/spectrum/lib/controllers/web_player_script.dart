import 'dart:convert';

import '../models/music_service.dart';

/// Control only the visible official player. Never read credentials or call
/// private streaming APIs; site subscriptions and DRM remain in force.
class WebPlayerScript {
  static String read(MusicService service, [String? action]) =>
      '''
(() => {
  if (location.protocol !== 'https:' || location.hostname !== ${jsonEncode(service.host)})
    return {available:false, command_ok:false};
  const type = ${jsonEncode(service.name)}, action = ${jsonEncode(action)};
  const root = type === 'line' ? document.querySelector('#player') :
    type === 'spotify' ? document.querySelector('[data-testid="now-playing-bar"]') : document;
  if (!root) return {available:false, command_ok:false};
  const usable = e => !!e && !e.disabled && !e.classList.contains('disabled') &&
    e.getAttribute('aria-disabled') !== 'true' && e.getAttribute('aria-hidden') !== 'true';
  const find = selector => root.querySelector(selector);
  const media = [...document.querySelectorAll('audio, video')].find(e => !e.paused) || document.querySelector('audio, video');
  const metadata = navigator.mediaSession?.metadata;
  let toggle, previous, next, title = '', artist = '', playing = false, position = 0, duration = 0;
  if (type === 'line') {
    toggle = find('.btn_now'); previous = find('.btn_play_prev'); next = find('.btn_play_next');
    title = find('.song_area .song')?.textContent?.trim() || '';
    if (title === '今日は何を聴く？') title = '';
    artist = find('.song_info .artist')?.textContent?.trim() || metadata?.artist || '';
    playing = !toggle?.textContent?.includes('一時停止中') && !!title;
    const seconds = el => { const m = el?.textContent?.match(/(\\d+):(\\d+)/); return m ? Number(m[1])*60+Number(m[2]) : 0; };
    position = seconds(find('.playtime .now')); duration = seconds(find('.playtime .remain'));
  } else if (type === 'spotify') {
    toggle = find('[data-testid="control-button-playpause"]');
    previous = find('[data-testid="control-button-skip-back"]'); next = find('[data-testid="control-button-skip-forward"]');
    title = find('[data-testid="context-item-info-title"]')?.textContent?.trim() || metadata?.title || '';
    artist = find('[data-testid="context-item-info-artist"]')?.textContent?.trim() || metadata?.artist || '';
    playing = /pause|一時停止/i.test(toggle?.getAttribute('aria-label') || '');
  } else {
    // radiko varies its player markup; use its labelled playback controls only.
    toggle = [...root.querySelectorAll('button, [role="button"]')].find(e =>
      /^(再生|停止|一時停止|Play|Pause|Stop)(する)?\$/i.test((e.getAttribute('aria-label') || e.textContent || '').trim()));
    title = metadata?.title || '';
    artist = metadata?.artist || '';
    playing = !!media && !media.paused;
  }
  if (media) { position = media.currentTime || position; duration = Number.isFinite(media.duration) ? media.duration : duration; }
  let command_ok = false;
  if (action) {
    const button = {toggle, previous, next}[action];
    if (usable(button) && (title || type === 'radio')) { button.click(); command_ok = true; }
  }
  const available = (!!title || type === 'radio') && (usable(toggle) || playing);
  return {available, playing, title, artist, command_ok,
    can_toggle:available && usable(toggle), can_previous:available && usable(previous), can_next:available && usable(next),
    timeline_available:duration > 0, position, duration};
})()
''';

  static String navigateLine(String section) =>
      '''
(() => {
  if (location.origin !== 'https://music.line.me') return;
  const selector = ${jsonEncode(section == 'search' ? '.btn_search' : 'a')};
  const target = ${section == 'search' ? 'document.querySelector(selector)' : "[...document.querySelectorAll(selector)].find(e => /^(ライブラリ|ログイン)\u0024/.test(e.textContent.trim()))"};
  target?.click();
})()
''';
}
