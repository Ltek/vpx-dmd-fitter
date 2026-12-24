// Runs the page's script with a stand-in browser: it must start without an error, fill in the settings from
// /api/state, and send /api/scan when Scan is pressed.  Run by tools/package.sh (node page-test.mjs page.js).
import fs from 'fs';
const js = fs.readFileSync(process.argv[2], 'utf8');
const els = {};
function el(id) {
  return els[id] ||= { id, style: {}, dataset: {}, value: '', checked: false, disabled: false, innerHTML: '', textContent: '', href: '', src: '',
    addEventListener() {}, querySelectorAll() { return []; }, querySelector() { return el(id + '>q'); }, setPointerCapture() {},
    getBoundingClientRect() { return { left: 0, top: 0, width: 640, height: 360 }; } };
}
globalThis.document = { getElementById: el, querySelectorAll() { return []; }, addEventListener() {}, activeElement: null, documentElement: { style: { setProperty() {} } } };
globalThis.location = { reload() {} };
globalThis.confirm = () => true;
const calls = [];
globalThis.fetch = async (path, opt) => {
  calls.push(path);
  const state = { version: '1', job: { running: false }, rows: [],
    settings: { tables: 'C:\\vPinball\\VPinballX\\Tables', tables_ok: true, dmddevice: 'D.ini', dmddevice_ok: true, origin: '4480,0', origin_ok: true,
      ffmpeg: 'ffmpeg.exe', ffmpeg_ok: true, screen: '1280x720', aspect: '', adjust: [0, 0, 0, 0], force: false } };
  const body = path === '/api/state' ? state : { ok: true, status: 'current', text: 'ok' };
  return { ok: true, json: async () => body };
};
globalThis.setInterval = () => 0; globalThis.clearInterval = () => {};
globalThis.setTimeout = (f) => { return 0; }; globalThis.clearTimeout = () => {};
let fail = '';
try { new Function(js)(); } catch (e) { fail = 'the script stops at start: ' + e.message; }
for (let i = 0; i < 20; i++) await new Promise(r => setImmediate(r));
if (!fail && el('s-tables').value !== 'C:\\vPinball\\VPinballX\\Tables') fail = 'the settings were not filled in from /api/state (' + JSON.stringify(el('banner').innerHTML) + ')';
if (!fail) {
  if (typeof el('scan').onclick !== 'function') fail = 'Scan has no click handler';
  else { el('scan').onclick(); for (let i = 0; i < 20; i++) await new Promise(r => setImmediate(r)); if (!calls.includes('/api/scan')) fail = 'pressing Scan sent no /api/scan (' + calls.join(' ') + ')'; }
}
if (fail) { console.error('page test FAILED: ' + fail); process.exit(1); }
console.log('page test passed');
