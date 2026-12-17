// 今日: the day runner. Reads /api/today (the plan the cloud model wrote, or the fixed order), runs each step,
// and marks its start and end. Uses M, onKey, api, speak, Mic, esc from the page and common.js.
const DAY = {block: null, view: null};
const NET_SAY = {hit: 'それです！', in_list: 'その中にあります', near: '近い。でも、それではありません', miss: 'ちがいます', nothing: '何も聞こえませんでした'};

function dayBudget(v) {
  const k = 'et.budget.' + new Date(Date.now() - 4 * 3600e3).toISOString().slice(0, 10);
  if (v !== undefined) localStorage.setItem(k, String(v));
  return +(localStorage.getItem(k) || 30);
}

async function dayToday() {
  if (DAY.block) await dayEnd({stopped: true});
  const v = DAY.view = await api('/api/today', {budget: dayBudget()});
  const s = await api('/api/state');
  const n = v.next;
  const chips = v.done.map(b => `<span class="chip done">✓ ${esc(b.title)}</span>`)
    .concat(v.blocks.map((b, i) => `<span class="chip${i ? '' : ' now'}">${i ? '' : '▶ '}${esc(b.title)} ${Math.round(b.minutes)}分</span>`)).join(' ');
  const hc = s.hear_curve;
  M.innerHTML = `<div class="card"><h1>今日</h1>
    ${v.plan && v.plan.priority ? `<p>今日のねらい：<b>${esc(v.plan.priority)}</b></p>` : ''}
    ${n ? `<div class="card" style="margin:12px 0"><h2>${esc(n.title)} <span class="mute small">約${Math.round(n.minutes)}分</span></h2>
      ${n.why ? `<p class="mute">${esc(n.why)}</p>` : ''}${n.left ? `<p class="small warn">前回の続き</p>` : ''}
      <p><button class="main" id="go">はじめる ›</button> <span class="mute small"><kbd>Enter</kbd></span></p></div>`
      : `<p>今日の分はおわりました。おつかれさまでした。</p>`}
    <p>${chips}</p>
    <p class="small">今日の時間：<b>${v.budget}</b>分 <button id="dm">− 短く</button> <button id="dp">+ 長く</button>
      ${v.dropped.length ? `<span class="mute">（時間が足りないので省略：${v.dropped.map(esc).join('、')}）</span>` : ''}</p></div>
    ${s.pending.length ? `<div class="card"><p>マップ：<a href="/probe?brief=${esc(s.pending[0].id)}">${esc(s.pending[0].title)}</a></p></div>` : ''}
    <div class="card"><p class="small mute">聞く：${hc.n >= 8 ? `上位 ${hc.edge} 語あたりで半分（${hc.n}回の記録から）` : `まだ記録が少ないです（${hc.n}回）`}</p></div>`;
  document.getElementById('dm').onclick = () => { dayBudget(Math.max(5, v.budget - 5)); dayToday(); };
  document.getElementById('dp').onclick = () => { dayBudget(Math.min(180, v.budget + 5)); dayToday(); };
  if (n) document.getElementById('go').onclick = () => dayGo(0);
  onKey = e => { if (e.key === 'Enter' && n) { e.preventDefault(); dayGo(0); } };
}

async function dayGo(i) {
  if (DAY.block) await dayEnd({stopped: true});
  const v = DAY.view = await api('/api/today', {budget: dayBudget()});
  const b = v.blocks[i];
  if (!b) return dayToday();
  DAY.block = {id: b.id, title: b.title, t0: Date.now(), plan: b.plan, step: b.step, b};
  await api('/api/day/mark', {block: b.id, phase: 'start', plan: b.plan, step: b.step});
  const run = {warm: dayWarm, ear: dayQuick, net: dayNet, review: dayReview, map: dayMap, chat: dayChat}[b.id];
  run ? run(b) : blockDone('このステップはまだありません');
}

async function dayEnd(extra) {
  const k = DAY.block;
  if (!k) return;
  DAY.block = null;
  await api('/api/day/mark', Object.assign({block: k.id, phase: 'end', minutes: (Date.now() - k.t0) / 60000, plan: k.plan, step: k.step}, extra || {}));
}

function dayShell(title, body) {
  const k = DAY.block;
  M.innerHTML = `<div class="card"><div style="display:flex;justify-content:space-between;align-items:center"><h1>${esc(title)}</h1>
    <span><button id="jot" class="small">✎ メモ</button> <button id="stop" class="small">${esc(k ? k.title : '')}を終える</button></span></div>
    ${k && k.b.why ? `<p class="mute small">${esc(k.b.why)}</p>` : ''}<div id="dz">${body}</div></div>`;
  document.getElementById('stop').onclick = () => blockDone(title + '：途中で終えました', '', {stopped: true});
  document.getElementById('jot').onclick = async () => {
    const t = prompt('メモ（チューターへ。気づいたこと、困ったこと）');
    if (t && t.trim()) await api('/api/note', {where: 'day', block: k && k.id, plan: k && k.plan, step: k && k.step, text: t});
  };
  return document.getElementById('dz');
}

async function blockDone(msg, html, extra) {
  onKey = null;
  extra = Object.assign({}, extra || {});
  if (!extra.stopped) extra.finished = true;   // ran to its end, not cut short
  await dayEnd(extra);
  const v = DAY.view = await api('/api/today', {budget: dayBudget()});
  M.innerHTML = `<div class="card"><h1>${esc(msg)}</h1>${html || ''}
    ${v.next ? `<p>次：<b>${esc(v.next.title)}</b>（約${Math.round(v.next.minutes)}分） <button class="main" id="nx">次へ ›</button> <kbd>Enter</kbd></p>`
      : '<p>今日の分はおわりました。</p>'} <p><a href="#today" id="home">今日の画面へ</a></p></div>`;
  if (v.next) document.getElementById('nx').onclick = () => dayGo(0);
  onKey = e => { if (e.key === 'Enter' && v.next) { e.preventDefault(); dayGo(0); } };
}

// ---- 聞いて言う (warm): hear a sentence, say it back ----
function dayWarm(b) {
  const list = b.sentences || [];
  let i = -1, results = [], replays = 0;
  const z = dayShell('聞いて言う', '');
  async function next() {
    i++; replays = 0;
    if (i >= list.length) return blockDone('聞いて言う：おわり', `<p>${results.length}文</p>`, {used: list.map(s => s.id), results});
    z.innerHTML = `<p class="mute">${i + 1} / ${list.length} · 聞いて、そのまままねして言ってください。</p><p class="big">🔊</p>
      <p id="mic" class="mute"><kbd>Space</kbd> 録音開始／終了 · <kbd>H</kbd> もう一度 · <kbd>T</kbd> 入力 · <kbd>N</kbd> 次へ</p><div id="out"></div>`;
    for (let h = 0; h < (b.hearings || 1); h++) await speak(list[i].en, 0.95);
  }
  async function submit(extra) {
    const s = list[i];
    const r = await api('/api/say_back', Object.assign({id: s.id, replays}, extra));
    if (r.error) { document.getElementById('mic').innerHTML = '<span class="warn">聞き取りが答えませんでした。T で入力できます。</span>'; return; }
    results.push({id: s.id, en: s.en, heard: (r.heard || '').slice(0, 200), said: r.diff.filter(x => x.s === 'said').length, of: r.diff.filter(x => x.s !== 'extra').length});
    document.getElementById('out').innerHTML = `<p style="font-size:22px">${r.diff.map(x => `<span class="${x.s}">${esc(x.w)}</span>`).join(' ')}</p>
      <p>${esc(r.en)}<br><span class="mute">${esc(r.ja)}</span></p><p class="mute small">Enter／N で次へ</p>`;
  }
  onKey = async e => {
    const el = document.getElementById('mic');
    if (e.key === ' ') {
      e.preventDefault();
      if (!Mic.on) { try { await Mic.start(); el.innerHTML = '<span class="rec">● 録音中</span>'; } catch (_) { el.innerHTML = '<span class="bad">マイクが使えません。T で入力してください。</span>'; } return; }
      el.textContent = '聞き取り中…'; submit({wav: await Mic.stop()});
    } else if (e.key === 'h' || e.key === 'H') { replays++; speak(list[i].en, 0.85); }
    else if (e.key === 't' || e.key === 'T') { const t = prompt('聞こえたとおりに英語で入力'); if (t !== null) submit({typed: t.slice(0, 200)}); }
    else if (e.key === 'n' || e.key === 'N' || e.key === 'Enter') next();
  };
  next();
}

// ---- クイック質問 (ear): grammar by ear, made of words you know ----
async function dayQuick(b) {
  const n = Math.min(15, Math.max(6, Math.round(b.minutes * 3)));
  const z = dayShell('クイック質問', '<p class="mute">準備中…</p>');
  const plan = await api('/api/quick/plan', {n});
  const items = plan.items || [];
  if (!items.length) return blockDone('クイック質問：いまは出せる質問がありません', '<p class="mute">知っている単語だけでできた質問を使い切りました。</p>');
  let i = -1, row = null, t0 = 0, rows = [], saving = Promise.resolve();
  function ask() {
    i++;
    if (i >= items.length) return finish();
    const q = items[i]; t0 = Date.now();
    row = {q: q.id, level: q.level, point: q.point, ans: null, replays: 0, ms: 0, unknown: [], flipped: false, guessed: false};
    z.innerHTML = `<p class="mute">${i + 1} / ${items.length} · 聞いて答えてください（文は表示されません）</p><p class="big">🔊</p>
      <p class="keys"><kbd>→</kbd> はい · <kbd>←</kbd> いいえ · <kbd>↓</kbd> わからない · <kbd>Space</kbd> もう一度</p>`;
    speak(q.q, 0.9);
    onKey = e => {
      if (e.key === 'ArrowRight') answer('yes'); else if (e.key === 'ArrowLeft') answer('no'); else if (e.key === 'ArrowDown') answer('idk');
      else if (e.key === ' ') { e.preventDefault(); row.replays++; speak(q.q, row.replays > 1 ? 0.7 : 0.8); }
    };
  }
  function right() { return row.ans !== 'idk' && (row.ans === 'yes') === items[i].a; }
  function answer(a) {
    if (row.ans) return;
    row.ans = a; row.ms = Date.now() - t0;
    reveal();
    if (!right()) setTimeout(() => speak(items[i].q, 0.75), 700);
  }
  function reveal() {
    const q = items[i];
    const chips = q.words.map((w, j) => w.base ? `<span class="tok chip${row.unknown.includes(w.base) ? ' bad' : ''}" data-j="${j}" title="${esc(w.ipa)}">${esc(w.s)}<br><span class="small mute">${esc(w.ja)}</span></span>` : `<span class="mute">${esc(w.s)}</span>`).join(' ');
    z.innerHTML = `<p class="mute">${i + 1} / ${items.length}</p>
      <p style="font-size:20px"><a href="#" id="hq">${esc(q.statement)} <b>${esc(q.question)}</b></a></p><p class="mute">${esc(q.ja)}</p>
      <p style="font-size:22px">${right() ? '<span class="ok">○</span>' : row.ans === 'idk' ? '<span class="mute">–</span>' : '<span class="bad">×</span>'}
        答え：<b>${q.a ? 'Yes（はい）' : 'No（いいえ）'}</b> <span class="small mute">あなた：${({yes: 'はい', no: 'いいえ', idk: 'わからない'})[row.ans]}${row.guessed ? '（勘）' : ''}</span></p>
      <p>ポイント：${esc(q.point)}</p><p class="small">${esc(q.why)}</p>
      ${right() ? '' : '<p class="small mute">もう一度聞いて、ポイントの部分に耳をすませてください。</p>'}
      <p class="small">知らなかった単語があればクリック（復習に入ります）：</p><p>${chips}</p>
      <p class="keys"><kbd>Space</kbd> もう一度 · <kbd>C</kbd> 答えを変える · <kbd>G</kbd> 勘だった · <kbd>→</kbd>／<kbd>Enter</kbd> 次へ</p>`;
    document.getElementById('hq').onclick = e => { e.preventDefault(); speak(q.q, 0.85); };
    z.querySelectorAll('[data-j]').forEach(el => el.onclick = () => {
      const w = q.words[+el.dataset.j].base;
      row.unknown = row.unknown.includes(w) ? row.unknown.filter(x => x !== w) : row.unknown.concat([w]);
      reveal();
    });
    onKey = e => {
      if (e.key === ' ') { e.preventDefault(); speak(q.q, 0.8); }
      else if (e.key === 'c' || e.key === 'C') { row.ans = ({yes: 'no', no: 'idk', idk: 'yes'})[row.ans]; row.flipped = true; reveal(); }
      else if (e.key === 'g' || e.key === 'G') { row.guessed = !row.guessed; reveal(); }
      else if (e.key === 'ArrowRight' || e.key === 'Enter') { e.preventDefault(); onKey = null; flush(); ask(); }
    };
  }
  function flush() {
    const r = Object.assign({}, row); rows.push(r);
    saving = saving.then(() => api('/api/quick/save', {rows: [r]}));   // saved after each question, not at the end
  }
  async function finish() {
    await saving;
    const ok = rows.filter(r => r.ans !== 'idk' && (r.ans === 'yes') === items.find(q => q.id === r.q).a).length;
    const idk = rows.filter(r => r.ans === 'idk').length;
    const miss = items.filter(q => { const r = rows.find(x => x.q === q.id); return r && !(r.ans !== 'idk' && (r.ans === 'yes') === q.a); });
    blockDone('クイック質問：おわり', `<p>正解 ${ok} · わからない ${idk} · ちがう ${rows.length - ok - idk}</p>
      ${miss.map(q => `<p class="small"><a href="#" onclick="speak(${esc(JSON.stringify(q.q))});return false">🔊 ${esc(q.q)}</a> <span class="mute">${esc(q.point)}</span></p>`).join('')}`);
  }
  ask();
}

// ---- 思い出す (net): clues in English, then mixed, then Japanese; say the English word ----
async function dayNet(b) {
  const items = b.net || [];
  if (!items.length) return blockDone('思い出す：全部おわっています');
  const lev = await api('/api/lever');
  const z = dayShell('思い出す', '');
  const cap = Math.max(3, b.minutes) * 75 * 1000, tStart = Date.now();
  let i = -1, w = null, shown = 0, hints = 0, tries = [], trail = [], warmth = [], came = null, told = false, t0 = 0;
  function next() {
    i++;
    if (i >= items.length || (i > 0 && Date.now() - tStart > cap)) {
      return blockDone('思い出す：おわり', i < items.length ? `<p class="mute">時間になりました。残り ${items.length - i} 語は次回に続きます。</p>` : '');
    }
    w = items[i]; shown = 1; hints = 0; tries = []; trail = [w.cues[0].angle]; warmth = []; came = null; told = false; t0 = Date.now();
    draw();
  }
  function cueHtml() {
    return w.cues.slice(0, shown).map(c => `<p class="${c.lang === 'ja' ? '' : 'en'}" style="font-size:19px">${esc(c.text)}</p>`).join('')
      + w.hints.slice(0, hints).map(h => `<p class="warn">${esc(h.text)}</p>`).join('');
  }
  function draw(msg) {
    z.innerHTML = `<p class="mute">${i + 1} / ${items.length} · ヒントが指している英単語を言ってください（いくつ言ってもかまいません）</p>
      ${cueHtml()}<p id="fb">${msg || ''}</p>
      <p class="keys"><kbd>Space</kbd> 話す · <kbd>N</kbd> 出てこない（次のヒント） · <kbd>1</kbd> 近い気がする · <kbd>2</kbd> 遠い · <kbd>T</kbd> 入力 · <kbd>G</kbd> 教えて</p>`;
    onKey = keys;
  }
  function moreCue() {
    if (shown < w.cues.length) { shown++; trail.push(w.cues[shown - 1].angle); }
    else if (hints < w.hints.length) { hints++; trail.push('hint'); }
    else return tell();
    draw();
  }
  async function judge(extra) {
    const r = await api('/api/net/judge', Object.assign({w: w.w}, extra));
    if (r.error) return draw('<span class="warn">聞き取りが答えませんでした。T で入力できます。</span>');
    tries.push({said: r.heard, verdict: r.verdict, cue: shown});
    if (r.verdict === 'hit' || r.verdict === 'in_list') { came = shown - 1; return place(NET_SAY[r.verdict]); }
    draw(`<b>${NET_SAY[r.verdict]}</b> <span class="mute small">聞こえた：${esc(r.heard || '（無音）')}</span>
      ${r.japanese ? '<br><span class="small">日本語が聞こえました。英語で言ってみてください。</span>' : ''}
      <br><span class="small"><kbd>K</kbd> 合っていた（聞き間違い） · 続けて <kbd>Space</kbd> か <kbd>N</kbd></span>`);
    onKey = e => { if (e.key === 'k' || e.key === 'K') { tries[tries.length - 1].self = 'had'; came = shown - 1; place('合っていたことにしました'); } else keys(e); };
  }
  function tell() { told = true; trail.push('told'); place('答え'); }
  function place(msg) {
    speak(w.show);
    z.innerHTML = `<p>${esc(msg)}</p><p style="font-size:30px"><b>${esc(w.show)}</b> <span class="mute small">/${esc(w.ipa)}/</span> <button id="sp">🔊</button></p>
      <p style="font-size:20px">${esc(w.ja)}</p>${cueHtml()}
      <p><b>${esc(lev.question || 'この単語は？')}</b></p>
      <p>${lev.tokens.map(t => `<button data-k="${t.key}"><kbd>${t.key}</kbd> ${esc(t.label)}</button>`).join(' ')}</p>
      ${told ? '' : '<p class="small mute"><kbd>J</kbd> 本当は出てこなかった</p>'}`;
    document.getElementById('sp').onclick = () => speak(w.show);
    z.querySelectorAll('[data-k]').forEach(el => el.onclick = () => save(el.dataset.k));
    onKey = e => {
      if (lev.tokens.some(t => t.key === e.key)) save(e.key);
      else if ((e.key === 'j' || e.key === 'J') && !told) { came = null; told = true; place('出てこなかったことにしました'); }
      else if (e.key === ' ') { e.preventDefault(); speak(w.show); }
    };
  }
  async function save(k) {
    onKey = null;
    const r = await api('/api/net/save', {w: w.w, place: k, tries, trail, warmth, came, told, hints, ms: Date.now() - t0,
      plan: b.plan, step: b.step, words: (b.args || {}).words});
    if (r.error) { alert(r.error); onKey = null; return place(''); }
    next();
  }
  async function keys(e) {
    const el = document.getElementById('fb');
    if (e.key === ' ') {
      e.preventDefault();
      if (!Mic.on) { try { await Mic.start(); el.innerHTML = '<span class="rec">● 録音中（もう一度 Space で終了）</span>'; } catch (_) { el.innerHTML = '<span class="bad">マイクが使えません。T で入力してください。</span>'; } return; }
      el.textContent = '聞き取り中…'; onKey = null; judge({wav: await Mic.stop()});
    } else if (e.key === 'n' || e.key === 'N') moreCue();
    else if (e.key === '1') { warmth.push('warm'); el.innerHTML = '<span class="small">近い気がする、ですね。もう少し。</span>'; }
    else if (e.key === '2') { warmth.push('cold'); moreCue(); }
    else if (e.key === 't' || e.key === 'T') { const t = prompt('英語で入力'); if (t !== null) judge({typed: t.slice(0, 200)}); }
    else if (e.key === 'g' || e.key === 'G') tell();
  }
  next();
}

// ---- 復習 (review): hear the word, then check yourself ----
function dayReview(b) {
  const list = (b.due || []).slice(0, b.fits || 10);
  if (!list.length) return blockDone('復習：今日の分はありません');
  let i = -1, t0 = 0, replays = 0, knew = 0;
  const z = dayShell('復習', '');
  function next() {
    i++;
    if (i >= list.length) return blockDone('復習：おわり', `<p>わかった ${knew} / ${list.length}</p>`);
    t0 = Date.now(); replays = 0;
    z.innerHTML = `<p class="mute">${i + 1} / ${list.length} · 聞いて、意味がわかるか考えてください</p><p class="big">🔊</p>
      <p class="keys"><kbd>Space</kbd> 答えを見る · <kbd>H</kbd> もう一度</p>`;
    speak(list[i].en);
    onKey = e => { if (e.key === ' ') { e.preventDefault(); show(); } else if (e.key === 'h' || e.key === 'H') { replays++; speak(list[i].en, 0.85); } };
  }
  function show() {
    const w = list[i];
    z.innerHTML = `<p style="font-size:30px"><b>${esc(w.en)}</b> <span class="mute small">/${esc(w.ipa)}/</span></p><p style="font-size:20px">${esc(w.ja)}</p>
      <p class="keys"><kbd>1</kbd> わかった · <kbd>2</kbd> わからなかった · <kbd>H</kbd> もう一度</p>`;
    onKey = async e => {
      if (e.key === '1' || e.key === '2') {
        onKey = null; if (e.key === '1') knew++;
        await api('/api/review/save', {w: w.w, ans: e.key === '1' ? 'knew' : 'didnt', ms: Date.now() - t0, replays});
        next();
      } else if (e.key === 'h' || e.key === 'H') speak(w.en);
    };
  }
  next();
}

// ---- マップ (map) and チャット (chat): steps that happen elsewhere ----
function dayMap(b) {
  const id = (b.args || {}).brief;
  dayShell('マップ', `<p>マップは別の画面で進めます。終わったらこの画面に戻って「終えた」を押してください。</p>
    ${id ? `<p><a class="main" href="/probe?brief=${encodeURIComponent(id)}" target="_blank">マップを開く</a></p>` : ''}
    <p><button id="fin">終えた</button></p>`);
  document.getElementById('fin').onclick = () => blockDone('マップ');
}
function dayChat(b) {
  dayShell('チャットで', `<p>このステップはチューターとのチャットで行います。</p>${b.why ? `<p>${esc(b.why)}</p>` : ''}
    <p><button class="main" id="cd">チャットで完了</button> <kbd>Enter</kbd></p>`);
  const go = () => blockDone('チャットで：完了', '', {chat_done: true});
  document.getElementById('cd').onclick = go;
  onKey = e => { if (e.key === 'Enter') { e.preventDefault(); go(); } };
}
