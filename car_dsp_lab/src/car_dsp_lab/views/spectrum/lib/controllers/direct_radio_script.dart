import 'dart:convert';

/// Direct audio playback page and controls without external browser or iframe.
class DirectRadioScript {
  static String page(String streamUrl, {String? title}) {
    final safeTitle = (title ?? 'DIRECT FM')
        .replaceAll('&', '&amp;')
        .replaceAll('<', '&lt;')
        .replaceAll('>', '&gt;');
    return '''
<!doctype html>
<html lang="ja">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>$safeTitle</title>
  <style>
    :root { color-scheme: dark; }
    body {
      margin: 0;
      min-height: 100vh;
      display: grid;
      place-items: center;
      background: #17171e;
      color: #d8e9ff;
      font-family: "Segoe UI", "Yu Gothic UI", sans-serif;
    }
    .card {
      width: min(600px, 90vw);
      border: 1px solid #2f414f;
      border-radius: 12px;
      padding: 20px;
      background: #101522;
    }
    h1 { margin: 0 0 8px; font-size: 22px; }
    p { margin: 0 0 16px; line-height: 1.5; color: #a9bdd3; }
    button {
      border: 1px solid #3f5970;
      border-radius: 8px;
      background: #1f2f42;
      color: #d8e9ff;
      font-size: 16px;
      padding: 10px 16px;
      cursor: pointer;
    }
    button:disabled { opacity: .45; cursor: default; }
    .row { display: flex; gap: 10px; align-items: center; }
  </style>
</head>
<body>
  <section class="card">
    <h1>$safeTitle</h1>
    <p>外部プレーヤーやiframeを使わず、アプリ内で直接再生します。</p>
    <div class="row">
      <button id="toggle" type="button">再生 / 一時停止</button>
      <span id="state">停止中</span>
    </div>
    <audio id="radio" preload="none" src="${htmlEscape.convert(streamUrl)}"></audio>
  </section>
  <script>
    const audio = document.getElementById('radio');
    const state = document.getElementById('state');
    const toggle = document.getElementById('toggle');
    const sync = () => { state.textContent = audio.paused ? '停止中' : '再生中'; };
    toggle.addEventListener('click', async () => {
      try {
        if (audio.paused) await audio.play(); else audio.pause();
      } catch (_) {}
      sync();
    });
    audio.addEventListener('play', sync);
    audio.addEventListener('pause', sync);
    audio.addEventListener('ended', sync);
    sync();
  </script>
</body>
</html>
''';
  }

  static String read(String? action) => '''
(() => {
  const audio = document.querySelector('audio#radio');
  const toggle = document.querySelector('button#toggle');
  if (!audio || !toggle) {
    return {available:false, command_ok:false, can_toggle:false, can_next:false, can_previous:false};
  }
  const action = ${jsonEncode(action)};
  let command_ok = false;
  if (action === 'toggle') {
    try {
      if (audio.paused) { audio.play(); } else { audio.pause(); }
      command_ok = true;
    } catch (_) {}
  }
  return {
    available: true,
    playing: !audio.paused,
    title: document.title || 'DIRECT FM',
    artist: '',
    command_ok,
    can_toggle: true,
    can_previous: false,
    can_next: false,
    timeline_available: false,
    position: 0,
    duration: 0
  };
})()
''';
}
