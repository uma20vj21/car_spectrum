import 'dart:convert';

/// JCBA's official same-origin iframe contains the actual play/pause button.
/// Use that control; stream addresses, cookies and authentication are untouched.
class RadioScript {
  static String read(String? action) =>
      '''
(() => {
  if (location.origin !== 'https://www.jcbasimul.com') return {available:false};
  let root;
  try { root = document.querySelector('iframe.radioPlayer__iframe')?.contentDocument; }
  catch (_) { return {available:false}; }
  const toggle = root?.querySelector('button.MuiIconButton-root');
  const icon = toggle?.querySelector('svg path')?.getAttribute('d');
  const playIcon = 'M8 5v14l11-7z', pauseIcon = 'M6 19h4V5H6v14zm8-14v14h4V5h-4z';
  const available = !!toggle && !toggle.disabled && [playIcon, pauseIcon].includes(icon);
  let command_ok = false;
  if (${jsonEncode(action)} === 'toggle' && available) { toggle.click(); command_ok = true; }
  return {available, can_toggle:available, can_next:false, can_previous:false,
    playing:available && icon === pauseIcon,
    title:document.title.split(' - ')[0], artist:'', timeline_available:false,
    command_ok};
})()
''';
}
