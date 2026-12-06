// Run after: dart tools/verification/verify_radio_controls.dart
// Public button shapes observed on the official JCBA player, 2026-10-13.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const scripts = JSON.parse(fs.readFileSync('reports/radio_text/player_scripts.json', 'utf8'));
let icon = 'M8 5v14l11-7z', clicks = 0, disabled = false;
const button = {
  get disabled() { return disabled; },
  querySelector: selector => selector === 'svg path' ? {getAttribute: () => icon} : null,
  click() {clicks++; icon = icon === 'M8 5v14l11-7z' ? 'M6 19h4V5H6v14zm8-14v14h4V5h-4z' : 'M8 5v14l11-7z';},
};
const frame = {contentDocument: {querySelector: selector => selector === 'button.MuiIconButton-root' ? button : null}};
const page = {title: 'ＦＭえどがわ - JCBA', querySelector: selector => selector === 'iframe.radioPlayer__iframe' ? frame : null};
const run = (name, origin = 'https://www.jcbasimul.com', document = page) => vm.runInNewContext(scripts[name], {location:{origin}, document});
assert.equal(run('read').available, true);
assert.equal(run('read').playing, false);
assert.equal(run('read').can_next, false);
assert.equal(run('toggle').command_ok, true);
assert.equal(run('read').playing, true);
run('toggle');
assert.equal(run('read').playing, false);
assert.equal(clicks, 2);
disabled = true;
assert.equal(run('toggle').command_ok, false);
assert.equal(clicks, 2);
disabled = false;
assert.equal(run('toggle', 'https://example.com').available, false);
assert.equal(clicks, 2);
assert.equal(run('read', undefined, {title:'JCBA', querySelector:()=>null}).available, false);
icon = 'markup-changed';
assert.equal(run('toggle').available, false);
assert.equal(clicks, 2);
fs.writeFileSync('reports/radio_text/player_check.json', JSON.stringify({
  passed:true, checks:['play', 'pause', 'no track skip', 'disabled', 'origin', 'missing frame', 'changed markup'],
  scope:'Offline contract with observed official DOM; not a live audio-output test',
}, null, 2));
console.log('7 official-player DOM contract checks passed');
