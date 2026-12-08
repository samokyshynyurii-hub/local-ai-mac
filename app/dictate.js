// Диктування для Local AI: слухає мікрофон, розпізнає шматками по паузах (локальний Whisper),
// вписує текст у поле чату; слово «кінець» (або «надіслати» / «send») — надсилає повідомлення.
// Вмикається кнопкою «Диктування» на панелі або ⌘D.
(function () {
  if (location.port !== '8080' || window.laiDictate) return;

  const SEND_WORDS = /(^|[\s,.!?;:—-])(кінець|кінець повідомлення|надіслати|надсилай|відправ|send it|send)[\s,.!?;:]*$/i;
  const HALLUCINATIONS = /^(дякую за перегляд|субтитр|продовження слідує|thanks for watching|thank you\.?$|\.+$)/i;
  const TARGET_RATE = 16000;
  const SILENCE_MS = 1100;     // пауза, після якої шматок іде на розпізнавання
  const MIN_SPEECH_MS = 350;   // коротші звуки ігноруємо (клацання, подих)
  const MAX_SEGMENT_MS = 15000;

  let ctx, stream, src, proc, on = false, badge;
  let chunks = [], speaking = false, speechMs = 0, silenceMs = 0, segMs = 0;
  let noise = 0.004, queue = Promise.resolve();

  function lang() { return (localStorage.getItem('locale') || 'uk').startsWith('en') ? 'en' : 'uk'; }
  function T(uk, en) { return lang() === 'en' ? en : uk; }

  function showBadge(text, color) {
    if (!badge) {
      badge = document.createElement('div');
      badge.style.cssText = 'position:fixed;left:50%;bottom:110px;transform:translateX(-50%);z-index:99999;' +
        'padding:8px 16px;border-radius:999px;font:13px -apple-system,system-ui;color:#fff;' +
        'box-shadow:0 4px 16px rgba(0,0,0,.3);cursor:pointer;user-select:none;transition:background .2s';
      badge.onclick = () => toggle();
      document.body.appendChild(badge);
    }
    badge.textContent = text;
    badge.style.background = color;
    badge.style.display = 'block';
  }
  function idleBadge() {
    showBadge(T('🎙 Слухаю… скажіть «кінець», щоб надіслати · клік — вимкнути',
                '🎙 Listening… say «send» to send · click to stop'), '#c0392b');
  }

  function input() { return document.getElementById('chat-input'); }

  function insertText(text) {
    const el = input();
    if (!el || !text) return;
    el.focus();
    if (el.tagName === 'TEXTAREA') {
      const sep = el.value && !/\s$/.test(el.value) ? ' ' : '';
      el.value += sep + text;
      el.dispatchEvent(new Event('input', { bubbles: true }));
    } else {
      // contenteditable (ProseMirror): ставимо курсор у кінець і вставляємо як набір тексту
      const sel = window.getSelection();
      const r = document.createRange();
      r.selectNodeContents(el); r.collapse(false);
      sel.removeAllRanges(); sel.addRange(r);
      const cur = el.innerText || '';
      const sep = cur.trim() && !/\s$/.test(cur) ? ' ' : '';
      document.execCommand('insertText', false, sep + text);
    }
  }

  function send() {
    setTimeout(() => {
      const b = document.getElementById('send-message-button');
      if (b && !b.disabled) { b.click(); return; }
      const el = input();
      if (el) el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', keyCode: 13, bubbles: true }));
    }, 250);
  }

  function toWav(samples, rate) {
    // downsample -> 16 kHz mono PCM16
    const ratio = rate / TARGET_RATE, n = Math.floor(samples.length / ratio);
    const buf = new ArrayBuffer(44 + n * 2), v = new DataView(buf);
    const w = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
    w(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); w(8, 'WAVE'); w(12, 'fmt ');
    v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
    v.setUint32(24, TARGET_RATE, true); v.setUint32(28, TARGET_RATE * 2, true);
    v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, 'data'); v.setUint32(40, n * 2, true);
    for (let i = 0; i < n; i++) {
      const s = Math.max(-1, Math.min(1, samples[Math.floor(i * ratio)]));
      v.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
    }
    return new Blob([buf], { type: 'audio/wav' });
  }

  async function transcribe(blob) {
    const fd = new FormData();
    fd.append('file', blob, 'dictation.wav');
    const r = await fetch('/api/v1/audio/transcriptions', {
      method: 'POST', body: fd,
      headers: { Authorization: 'Bearer ' + (localStorage.getItem('token') || '') }
    });
    if (!r.ok) throw new Error('HTTP ' + r.status);
    return ((await r.json()).text || '').trim();
  }

  function flush() {
    if (!chunks.length) return;
    const total = chunks.reduce((a, c) => a + c.length, 0);
    const all = new Float32Array(total);
    let o = 0; for (const c of chunks) { all.set(c, o); o += c.length; }
    const enough = speechMs >= MIN_SPEECH_MS;
    chunks = []; speaking = false; speechMs = 0; silenceMs = 0; segMs = 0;
    if (!enough) return;
    const blob = toWav(all, ctx.sampleRate);
    queue = queue.then(async () => {
      if (!on) return;
      showBadge(T('✍️ Розпізнаю…', '✍️ Transcribing…'), '#8e44ad');
      try {
        let text = await transcribe(blob);
        if (!text || HALLUCINATIONS.test(text)) { if (on) idleBadge(); return; }
        const m = text.match(SEND_WORDS);
        if (m) {
          text = text.slice(0, m.index + m[1].length).trim();
          insertText(text);
          send();
          showBadge(T('📨 Надіслано', '📨 Sent'), '#27ae60');
          setTimeout(() => { if (on) idleBadge(); }, 1200);
        } else {
          insertText(text);
          if (on) idleBadge();
        }
      } catch (e) {
        showBadge(T('⚠️ Не вдалося розпізнати: ', '⚠️ Transcription failed: ') + e.message, '#7f8c8d');
        setTimeout(() => { if (on) idleBadge(); }, 2500);
      }
    });
  }

  async function start() {
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    } catch (e) {
      showBadge(T('⚠️ Немає доступу до мікрофона', '⚠️ No microphone access'), '#7f8c8d');
      setTimeout(() => { if (badge) badge.style.display = 'none'; }, 3000);
      return;
    }
    ctx = new (window.AudioContext || window.webkitAudioContext)();
    src = ctx.createMediaStreamSource(stream);
    proc = ctx.createScriptProcessor(4096, 1, 1);
    let calib = 0;
    proc.onaudioprocess = (ev) => {
      if (!on) return;
      const d = ev.inputBuffer.getChannelData(0);
      let sum = 0; for (let i = 0; i < d.length; i++) sum += d[i] * d[i];
      const rms = Math.sqrt(sum / d.length);
      const ms = d.length / ctx.sampleRate * 1000;
      if (calib < 600) { calib += ms; noise = Math.max(noise, rms); return; }  // рівень тиші в кімнаті
      const loud = rms > Math.max(0.012, noise * 2.5);
      if (!speaking && !loud) { noise = noise * 0.98 + rms * 0.02; chunks = [new Float32Array(d)]; return; } // тримаємо ~0.1 с перед мовою
      if (loud) { speaking = true; speechMs += ms; silenceMs = 0; } else { silenceMs += ms; }
      chunks.push(new Float32Array(d));
      segMs += ms;
      if ((speaking && silenceMs >= SILENCE_MS) || segMs >= MAX_SEGMENT_MS) flush();
    };
    src.connect(proc); proc.connect(ctx.destination);
    on = true;
    idleBadge();
  }

  function stop() {
    on = false;
    try { proc && proc.disconnect(); src && src.disconnect(); } catch (e) {}
    if (stream) stream.getTracks().forEach(t => t.stop());
    if (ctx) ctx.close();
    chunks = []; speaking = false;
    if (badge) badge.style.display = 'none';
  }

  function toggle() { on ? stop() : start(); return on; }

  document.addEventListener('keydown', (e) => {
    if (e.metaKey && !e.shiftKey && !e.altKey && (e.key === 'd' || e.key === 'в' || e.code === 'KeyD')) {
      e.preventDefault(); toggle();
    }
  }, true);

  window.laiDictate = { toggle, start, stop, isOn: () => on };
})();

// Рядок швидкості під відповіддю (як у LM Studio): «⚡ 14.2 ток/с · 134 токенів · 0.80 с до першого токена · Зупинка: …»
// Роутер пише його в статус повідомлення; тут він перетворюється на окремі «таблетки».
(function () {
  if (location.port !== '8080' || window.laiStatsChips) return;
  window.laiStatsChips = true;
  const RE = /⚡\s*[\d.]+\s*(ток\/с|tok\/s)/;
  const css = document.createElement('style');
  css.textContent = `.lai-chips{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:2px 0}
  .lai-chip{font:12px ui-monospace,SFMono-Regular,Menlo,monospace;padding:3px 9px;border-radius:7px;
    background:rgba(127,127,127,.13);color:inherit;opacity:.85;white-space:nowrap}
  .lai-chip.ttft{outline:1.5px solid #8b7cf6;opacity:1}
  .lai-chip.model{font-family:inherit;background:transparent;padding-left:0;opacity:.7}`;
  document.head.appendChild(css);
  function convert(el) {
    const parts = el.textContent.split(' · ').map(s => s.trim()).filter(Boolean);
    const box = document.createElement('span');
    box.className = 'lai-chips';
    box.dataset.src = el.textContent;
    for (const p of parts) {
      const c = document.createElement('span');
      c.className = 'lai-chip' + (/першого|first/.test(p) ? ' ttft' : '') + (p.includes('→') ? ' model' : '');
      c.textContent = p;
      box.appendChild(c);
    }
    el.textContent = '';
    el.appendChild(box);
    el.classList.remove('line-clamp-1', 'truncate');
    el.style.whiteSpace = 'normal';
  }
  function scan(root) {
    const w = document.createTreeWalker(root || document.body, NodeFilter.SHOW_TEXT);
    const hits = [];
    let n;
    while ((n = w.nextNode())) {
      if (RE.test(n.nodeValue) && n.parentElement && !n.parentElement.closest('.lai-chips, #chat-input, textarea, .markdown-prose, pre, code')) hits.push(n.parentElement);
    }
    hits.forEach(convert);
  }
  let t;
  new MutationObserver(() => { clearTimeout(t); t = setTimeout(scan, 150); })
    .observe(document.body, { childList: true, subtree: true, characterData: true });
  scan();
})();

// Озвучення: Open WebUI іноді не знаходить вибраний голос і читає англійським голосом за замовчуванням.
// Якщо голос не задано — беремо голос мови інтерфейсу (uk → Lesya, en → Samantha), найкращої якості.
(function () {
  if (location.port !== '8080' || !window.speechSynthesis || window.laiTtsFix) return;
  window.laiTtsFix = true;
  const orig = speechSynthesis.speak.bind(speechSynthesis);
  function pick() {
    const lang = (localStorage.getItem('locale') || 'uk').startsWith('en') ? 'en' : 'uk';
    const vs = speechSynthesis.getVoices().filter(v => (v.lang || '').toLowerCase().replace('_', '-').startsWith(lang));
    const rank = v => /premium/i.test(v.voiceURI) ? 0 : /enhanced/i.test(v.voiceURI) ? 1 : 2;
    const pref = lang === 'uk' ? /lesya/i : /samantha/i;
    vs.sort((a, b) => (pref.test(b.name) - pref.test(a.name)) || (rank(a) - rank(b)));
    return vs[0] || null;
  }
  speechSynthesis.speak = function (u) {
    try {
      const want = (localStorage.getItem('locale') || 'uk').startsWith('en') ? 'en' : 'uk';
      if (!u.voice || !(u.voice.lang || '').toLowerCase().startsWith(want)) {
        const v = pick();
        if (v) { u.voice = v; u.lang = v.lang; }
      }
    } catch (e) {}
    return orig(u);
  };
})();

// ✈️ Telegram: кнопка з лічильником нових повідомлень до бота; натискання відкриває панель розмов збоку
// (сторінку показує сам бот на http://127.0.0.1:8099 — лише з цього Mac). Іконка в Dock теж показує кількість.
(function () {
  if (location.port !== '8080' || window.laiTg) return;
  window.laiTg = true;
  const API = 'http://127.0.0.1:8099';
  const en = () => (localStorage.getItem('locale') || 'uk').startsWith('en');
  let btn, panel, frame, open = false, lastUnseen = 0;

  function mk() {
    btn = document.createElement('div');
    btn.title = en() ? 'Telegram bot: who is writing and what it answers' : 'Telegram-бот: хто пише і що він відповідає';
    btn.style.cssText = 'position:fixed;top:12px;right:64px;z-index:99998;display:none;align-items:center;gap:6px;' +
      'padding:5px 11px;border-radius:999px;font:600 13px -apple-system,system-ui;color:#fff;background:#2b2b2b;' +
      'border:1px solid #3a3a3a;box-shadow:0 2px 10px rgba(0,0,0,.25);cursor:pointer;user-select:none';
    btn.onclick = toggle;
    document.body.appendChild(btn);
    panel = document.createElement('div');
    panel.style.cssText = 'position:fixed;top:0;right:0;bottom:0;width:min(480px,92vw);z-index:99999;background:#171717;' +
      'border-left:1px solid #333;box-shadow:-8px 0 30px rgba(0,0,0,.4);transform:translateX(105%);transition:transform .2s;' +
      'display:flex;flex-direction:column';
    const bar = document.createElement('div');
    bar.style.cssText = 'display:flex;justify-content:flex-end;padding:6px 8px;background:#171717';
    const x = document.createElement('button');
    x.textContent = '✕';
    x.style.cssText = 'background:none;border:0;color:#aaa;font-size:18px;cursor:pointer;padding:2px 8px';
    x.onclick = toggle;
    bar.appendChild(x);
    panel.appendChild(bar);
    document.body.appendChild(panel);
  }

  function render(s) {
    if (!btn) mk();
    if (!s) {  // бот не запущений (немає токена) — кнопку не показуємо
      btn.style.display = 'none';
      return;
    }
    btn.style.display = 'flex';
    const n = open ? 0 : s.unseen;
    // при запуску: чи підключені боти, чи все гаразд із ними
    const setup = s.setup || [];
    const broken = setup.filter(b => b.token_ok === false || (!b.online && !b.running));
    if (!setup.length || broken.length) {
      btn.innerHTML = !setup.length ? '✈️ ' + (en() ? 'Connect Telegram' : 'Підключити Telegram')
        : '<span style="width:7px;height:7px;border-radius:50%;background:#e5534b"></span>✈️ Telegram · ⚠️ ' + (en() ? 'check bot' : 'перевірте бота');
      btn.style.background = !setup.length ? '#4a3f1f' : '#5a2626';
      btn.title = en() ? 'Open Telegram settings' : 'Відкрити налаштування Telegram';
      lastUnseen = s.unseen;
      return;
    }
    // що бот робить просто зараз — коротким текстом прямо на кнопці
    const cur = (s.status.current || '').replace(/\s+/g, ' ');
    const busy = cur ? ' · <span style="font-weight:500;color:#9fd0ff">' + cur.slice(0, 40).replace(/[&<>]/g, '') + '…</span>' : '';
    btn.style.background = cur ? '#1f3550' : '#2b2b2b';
    btn.innerHTML = '<span style="width:7px;height:7px;border-radius:50%;background:' + (s.online ? '#4caf7d' : '#e5534b') +
      '"></span>✈️ Telegram' + busy + (n ? ' <span style="background:#e5534b;border-radius:999px;padding:0 7px;font-size:12px">' + n + '</span>' : '');
    if (s.unseen > lastUnseen && !open) {  // нове повідомлення — коротко «блимнути» кнопкою
      btn.animate([{transform: 'scale(1)'}, {transform: 'scale(1.15)'}, {transform: 'scale(1)'}], {duration: 500, iterations: 3});
    }
    lastUnseen = s.unseen;
    try { window.webkit.messageHandlers.badge && window.webkit.messageHandlers.badge.postMessage(String(n || '')); } catch (e) {}
  }

  async function poll() {
    try {
      const r = await fetch(API + '/api/state', {cache: 'no-store'});
      render(await r.json());
    } catch (e) { render(null); }
  }

  function toggle() {
    open = !open;
    if (open && !frame) {
      frame = document.createElement('iframe');
      frame.style.cssText = 'flex:1;border:0;width:100%;background:#171717';
      panel.appendChild(frame);
    }
    if (open) frame.src = API + '/?lang=' + (en() ? 'en' : 'uk');  // свіжа сторінка, позначає все як переглянуте
    else fetch(API + '/api/seen', {method: 'POST'}).catch(() => {});
    panel.style.transform = open ? 'translateX(0)' : 'translateX(105%)';
    poll();
  }

  // клацання будь-де поза панеллю (і поза кнопкою) або Esc — згорнути панель.
  // Клацання всередині панелі сюди не доходять (вона в iframe), тож панель лишається відкритою.
  document.addEventListener('mousedown', (e) => {
    if (open && panel && !panel.contains(e.target) && !(btn && btn.contains(e.target))) toggle();
  }, true);
  document.addEventListener('keydown', (e) => { if (open && e.key === 'Escape') toggle(); }, true);

  window.laiTgToggle = () => { if (!btn) mk(); if (!open && window.laiSide) window.laiSide.close(); toggle(); };  // кнопка «Telegram» на панелі інструментів
  window.laiTgClose = () => { if (open) toggle(); };
  poll();
  setInterval(poll, 3000);
})();

// 🕘 Стартова сторінка нового чату: останні чати з часом і кількістю токенів (дані — app/control_server.py :8098)
(function () {
  if (location.port !== '8080' || window.laiRecent) return;
  window.laiRecent = true;
  const en = () => (localStorage.getItem('locale') || 'uk').startsWith('en');
  const T = (u, e) => en() ? e : u;
  let box = null, last = 0, data = null, sig = '';
  function ago(ts) {
    const m = Math.round((Date.now() / 1000 - ts) / 60);
    if (m < 1) return T('щойно', 'just now');
    if (m < 60) return T(`${m} хв тому`, `${m} min ago`);
    const h = Math.round(m / 60);
    if (h < 24) return T(`${h} год тому`, `${h} h ago`);
    const d = Math.round(h / 24);
    return T(`${d} дн. тому`, `${d} days ago`);
  }
  const fmt = n => n >= 1000 ? (n / 1000).toFixed(n >= 10000 ? 0 : 1) + 'K' : String(n);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  function render(anchor) {
    if (!data || !data.length) { if (box) box.remove(); box = null; return; }
    if (!box || !document.body.contains(box)) {
      box = document.createElement('div');
      box.id = 'lai-recent';
      box.style.cssText = 'width:100%;max-width:640px;margin:18px auto 0;font:14px -apple-system,system-ui';
      anchor.insertAdjacentElement('afterend', box);
      sig = '';
    }
    const ns = JSON.stringify(data) + Math.floor(Date.now() / 60000);
    if (ns === sig) return;   // перемальовуємо лише коли щось змінилось (або раз на хвилину — «хв тому»)
    sig = ns;
    box.innerHTML = `<div style="font-size:12px;opacity:.55;margin:0 4px 6px;text-transform:uppercase;letter-spacing:.04em">${T('Останні чати', 'Recent chats')}</div>` +
      data.map(c => `<a href="/c/${esc(c.id)}" data-id="${esc(c.id)}" style="display:flex;justify-content:space-between;gap:12px;padding:9px 12px;border-radius:10px;text-decoration:none;color:inherit" onmouseover="this.style.background='rgba(127,127,127,.12)'" onmouseout="this.style.background=''">
        <span style="min-width:0"><span style="display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-weight:500">${esc(c.title)}</span>
        <span style="font-size:12px;opacity:.55">${ago(c.updated)}</span></span>
        <span style="font-size:12px;opacity:.55;white-space:nowrap;align-self:center" title="${c.exact ? '' : T('приблизно', 'approximately')}">${c.exact ? '' : '~'}${fmt(c.tokens)} ${T('токенів', 'tokens')}</span></a>`).join('');
    box.querySelectorAll('a[data-id]').forEach(a => a.onclick = (e) => {
      const side = document.querySelector(`#sidebar a[href="/c/${a.dataset.id}"], nav a[href="/c/${a.dataset.id}"]`);
      if (side) { e.preventDefault(); side.click(); }   // без перезавантаження сторінки, якщо чат є в бічній панелі
    });
  }
  async function tick() {
    const anchor = document.getElementById('suggestions-container');
    const home = anchor && !document.getElementById('messages-container');
    if (!home) { if (box) { box.remove(); box = null; } return; }
    if (Date.now() - last > 15000 || !data) {
      last = Date.now();
      try { data = (await (await fetch('http://127.0.0.1:8098/api/recent', {cache: 'no-store'})).json()).chats || []; }
      catch (e) { data = []; }
    }
    render(anchor);
  }
  setInterval(tick, 1200);
})();


// 📑 Бокова панель для кнопок «Моделі», «Довідка», «Статистика», «Діагностика» (як у Telegram — праворуч, а не окреме вікно).
// Сторінки віддає app/control_server.py (127.0.0.1:8098). Та сама кнопка ще раз, клацання поза панеллю або Esc — закрити.
(function () {
  if (location.port !== '8080' || window.laiSide) return;
  const en = () => (localStorage.getItem('locale') || 'uk').startsWith('en');
  let panel, frame, title, cur = null;
  function mk() {
    panel = document.createElement('div');
    panel.style.cssText = 'position:fixed;top:0;right:0;bottom:0;z-index:99999;background:#171717;border-left:1px solid #333;' +
      'box-shadow:-8px 0 30px rgba(0,0,0,.4);transform:translateX(105%);transition:transform .2s;display:flex;flex-direction:column';
    const bar = document.createElement('div');
    bar.style.cssText = 'display:flex;align-items:center;justify-content:space-between;padding:6px 8px 6px 16px;background:#171717;' +
      'border-bottom:1px solid #2a2a2a;font:600 14px -apple-system,system-ui;color:#ddd';
    title = document.createElement('span');
    const x = document.createElement('button');
    x.textContent = '✕';
    x.title = en() ? 'Close (Esc)' : 'Закрити (Esc)';
    x.style.cssText = 'background:none;border:0;color:#aaa;font-size:18px;cursor:pointer;padding:2px 8px';
    x.onclick = close;
    bar.append(title, x);
    frame = document.createElement('iframe');
    frame.style.cssText = 'flex:1;border:0;width:100%;background:#171717';
    panel.append(bar, frame);
    document.body.appendChild(panel);
  }
  function openP(key, url, name, width) {
    if (!panel) mk();
    if (window.laiTgClose) window.laiTgClose();
    if (cur === key) return close();          // та сама кнопка — закрити
    cur = key;
    panel.style.width = width || 'min(880px,80vw)';
    title.textContent = name || '';
    frame.src = url;
    panel.style.transform = 'translateX(0)';
  }
  function close() {
    if (!panel) return;
    panel.style.transform = 'translateX(105%)';
    cur = null;
    setTimeout(() => { if (!cur) frame.src = 'about:blank'; }, 250);
  }
  document.addEventListener('mousedown', (e) => {
    if (cur && panel && !panel.contains(e.target)) close();
  }, true);
  document.addEventListener('keydown', (e) => { if (cur && e.key === 'Escape') close(); }, true);
  const B = 'http://127.0.0.1:8098';
  window.laiSide = {
    close,
    open(key) {
      const l = en() ? 'en' : 'uk';
      const pages = {
        models: [B + '/?lang=' + l, en() ? '🧠 Models' : '🧠 Моделі'],
        help: [B + '/page/help?lang=' + l, en() ? '❓ Help' : '❓ Довідка'],
        stats: [B + '/page/stats?lang=' + l, en() ? '📊 Statistics' : '📊 Статистика'],
        diag: [B + '/page/diag?lang=' + l, en() ? '🩺 Diagnostics' : '🩺 Діагностика'],
      };
      const p = pages[key];
      if (p) openP(key, p[0], p[1]);
      return !!p;
    },
  };
})();

// ---- Мова: пункт у меню користувача (знизу ліворуч), над «Вийти» ----
(function () {
  if (location.port !== '8080') return;
  const OUT = ['Sign Out', 'Вийти'];
  const en = () => (localStorage.getItem('locale') || 'uk').startsWith('en');
  const GLOBE = '<svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="1.5" stroke="currentColor" class="size-3.5"><path stroke-linecap="round" stroke-linejoin="round" d="M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm0 0c2.5-2.4 3.75-5.4 3.75-9S14.5 5.4 12 3m0 18c-2.5-2.4-3.75-5.4-3.75-9S9.5 5.4 12 3M3.5 9h17M3.5 15h17"/></svg>';
  function inject() {
    if (document.querySelector('[data-lai-lang]')) return;
    const els = document.querySelectorAll('button, a, div');
    for (const el of els) {
      if (el.childElementCount < 2 || !OUT.includes(el.textContent.trim())) continue;
      if (el.parentElement && OUT.includes(el.parentElement.textContent.trim())) continue;
      const item = el.cloneNode(true);
      item.setAttribute('data-lai-lang', '1');
      const [icon, label] = item.children;
      icon.innerHTML = GLOBE;
      label.textContent = en() ? 'Language' : 'Мова';
      const hint = document.createElement('span');
      hint.className = 'ms-auto shrink-0 whitespace-nowrap text-xs text-gray-500';
      hint.style.paddingLeft = '8px';
      hint.textContent = en() ? '→ Українська' : '→ English';
      item.appendChild(hint);
      item.title = en() ? 'Switch the whole app and model answers to Ukrainian' : 'Перемкнути всю програму й відповіді моделей на англійську';
      item.addEventListener('click', (e) => {
        e.preventDefault(); e.stopPropagation();
        document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
        const to = en() ? 'uk' : 'en';
        try { window.webkit.messageHandlers.lai.postMessage('lang:' + to); }
        catch (_) { localStorage.setItem('locale', to === 'en' ? 'en-US' : 'uk-UA'); location.reload(); }
      }, true);
      el.parentElement.insertBefore(item, el);
      return;
    }
  }
  let t = null;
  new MutationObserver(() => { clearTimeout(t); t = setTimeout(inject, 120); })
    .observe(document.documentElement, { childList: true, subtree: true });
})();
