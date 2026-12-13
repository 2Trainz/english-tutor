// Shared bits for the English tutor pages: voice, mic, small helpers.
const POS_JA = {noun:'名詞', verb:'動詞', adj:'形容詞', adv:'副詞', expr:'表現', intj:'感動詞', other:'その他'};
const LEARNER = new URLSearchParams(location.search).get('learner') || '';
const DRY = new URLSearchParams(location.search).get('dry') === '1';
async function api(path, body) {
  const opt = body === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(Object.assign({}, body, LEARNER ? {learner: LEARNER} : {}, DRY ? {dry: true} : {}))};
  const r = await fetch(path + (body === undefined && LEARNER ? (path.includes('?') ? '&' : '?') + 'learner=' + LEARNER : ''), opt);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) j._status = r.status;
  return j;
}
function esc(s) { return String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }
let VOICE_USED = 'windows';
let _audio = null;
function speakBrowser(text, rate) {
  return new Promise(res => {
    const u = new SpeechSynthesisUtterance(text);
    u.lang = 'en-US'; u.rate = rate || 1;
    const v = speechSynthesis.getVoices().find(v => v.lang.startsWith('en'));
    if (v) u.voice = v;
    u.onend = res; u.onerror = res;
    speechSynthesis.cancel(); speechSynthesis.speak(u);
  });
}
// Play English: the server's Windows voice first; the browser's English voice if that can't run.
function speak(text, rate) {
  rate = rate || 1;
  return new Promise(res => {
    if (_audio) { _audio.pause(); }
    const a = new Audio('/api/audio?text=' + encodeURIComponent(text) + '&rate=' + rate);
    _audio = a;
    a.onended = () => { VOICE_USED = 'windows'; res(); };
    a.onerror = () => { VOICE_USED = 'browser'; speakBrowser(text, rate).then(res); };
    a.play().catch(() => { VOICE_USED = 'browser'; speakBrowser(text, rate).then(res); });
  });
}
// Mic: record, then make a 16 kHz mono 16-bit wav (base64), the listener's input.
const Mic = {
  rec: null, chunks: [], stream: null,
  async start() {
    this.stream = await navigator.mediaDevices.getUserMedia({audio: {echoCancellation: false, noiseSuppression: false, autoGainControl: false}});
    this.chunks = [];
    this.rec = new MediaRecorder(this.stream);
    this.rec.ondataavailable = e => this.chunks.push(e.data);
    this.rec.start();
  },
  async stop() {
    if (!this.rec) return null;
    const done = new Promise(r => this.rec.onstop = r);
    this.rec.stop(); await done;
    this.stream.getTracks().forEach(t => t.stop());
    this.rec = null;
    const buf = await new Blob(this.chunks).arrayBuffer();
    return await wav16k(buf);
  },
  get on() { return !!this.rec; }
};
async function wav16k(buf) {
  const ctx = new AudioContext();
  const src = await ctx.decodeAudioData(buf);
  ctx.close();
  const n = Math.ceil(src.duration * 16000);
  const off = new OfflineAudioContext(1, n, 16000);
  const b = off.createBufferSource(); b.buffer = src; b.connect(off.destination); b.start();
  const out = (await off.startRendering()).getChannelData(0);
  const dv = new DataView(new ArrayBuffer(44 + out.length * 2));
  const w = (o, s) => [...s].forEach((c, i) => dv.setUint8(o + i, c.charCodeAt(0)));
  w(0, 'RIFF'); dv.setUint32(4, 36 + out.length * 2, true); w(8, 'WAVE'); w(12, 'fmt ');
  dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, 1, true);
  dv.setUint32(24, 16000, true); dv.setUint32(28, 32000, true); dv.setUint16(32, 2, true); dv.setUint16(34, 16, true);
  w(36, 'data'); dv.setUint32(40, out.length * 2, true);
  for (let i = 0; i < out.length; i++) dv.setInt16(44 + i * 2, Math.max(-1, Math.min(1, out[i])) * 0x7fff, true);
  let s = ''; const u8 = new Uint8Array(dv.buffer);
  for (let i = 0; i < u8.length; i += 0x8000) s += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000));
  return btoa(s);
}
