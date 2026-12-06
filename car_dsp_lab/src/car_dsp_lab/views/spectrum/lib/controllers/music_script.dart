import 'dart:convert';

/// Use the official player's existing controls, including its open shadow DOM.
/// No account, cookie, token, library or network data is read by this bridge.
class MusicScript {
  static String read([String? action]) =>
      '''
(() => {
  if (location.protocol !== 'https:' || location.hostname !== 'music.apple.com')
    return {available:false, command_ok:false};
  const player = document.querySelector('[data-testid="chrome-player"]');
  if (!player) return {available:false, command_ok:false};
  const deep = (root, selector) => {
    if (!root) return null;
    const direct = root.querySelector(selector);
    if (direct) return direct;
    for (const el of root.querySelectorAll('*')) {
      if (el.shadowRoot) {
        const found = deep(el.shadowRoot, selector);
        if (found) return found;
      }
    }
    return null;
  };
  const usable = button => !!button && !button.disabled &&
    button.getAttribute('aria-disabled') !== 'true' &&
    button.getAttribute('aria-hidden') !== 'true';
  const controls = player.querySelector('[data-testid="playback-controls-main"]');
  const skip = direction => {
    const el = controls?.querySelector('amp-playback-controls-item-skip[direction="'+direction+'"]');
    return deep(el?.shadowRoot || el, 'button');
  };
  const play = controls?.querySelector('button.playback-play__play');
  const pause = controls?.querySelector('button.playback-play__pause');
  const stop = controls?.querySelector('button.playback-play__stop');
  const playing = usable(pause) || usable(stop);
  const toggle = playing ? (usable(pause) ? pause : stop) : play;
  const previous = skip('previous'), next = skip('next');
  const action = ${jsonEncode(action)};
  let command_ok = false;
  if (action) {
    const button = {toggle, previous, next}[action];
    if (usable(button)) { button.click(); command_ok = true; }
  }
  const lcd = player.querySelector('[data-testid="lcd-metadata"]');
  const title = lcd?.querySelector('.lcd-meta__primary-container [data-testid="marquee-text-item"]')?.textContent?.trim() || '';
  const artist = lcd?.querySelector('.marquee--secondary [data-testid="marquee-text-item"]')?.textContent?.trim() || '';
  const progress = player.querySelector('[data-testid="player-progress"]');
  const range = deep(progress?.shadowRoot || progress, 'input[type="range"]');
  const position = Number(range?.getAttribute('aria-valuenow'));
  const duration = Number(range?.getAttribute('aria-valuemax'));
  const timeline = !!range && Number.isFinite(position) && Number.isFinite(duration) && duration > 0;
  return {available:!!title && (usable(toggle) || playing), playing,
    can_toggle:usable(toggle), can_previous:usable(previous), can_next:usable(next),
    title, artist, timeline_available:timeline,
    position:timeline ? position : 0, duration:timeline ? duration : 0, command_ok};
})()
''';
}
