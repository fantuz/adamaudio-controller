"""Self-contained browser remote for one desktop-approved Demo target."""

PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#101318">
<meta name="referrer" content="same-origin">
<title>Demo remote · ADAM Controller</title>
<style>
:root{color-scheme:dark;--mint:#6be6bc;--gold:#ffcb74;--sub:#b7c4d5;--line:#343e4d;
  background:#101318;color:#edf2f9;font:100%/1.4 system-ui,sans-serif;font-variant-numeric:tabular-nums}
*{box-sizing:border-box;min-width:0}
[hidden]{display:none!important}
body{margin:0 auto;max-width:58rem;padding:max(.8rem,env(safe-area-inset-top))
  max(.9rem,env(safe-area-inset-right)) max(1rem,env(safe-area-inset-bottom))
  max(.9rem,env(safe-area-inset-left));overflow-wrap:anywhere}
main{display:grid;gap:.85rem}
h1,h2,p,dl,dd{margin:0}
h1{display:flex;align-items:center;gap:.5rem;font-size:1rem;letter-spacing:-.02em}
h2{font-size:1.55rem;line-height:1.22;letter-spacing:-.03em}
.row{display:flex;align-items:center;justify-content:space-between;gap:.6rem;flex-wrap:wrap}
header{min-height:3.25rem;margin-bottom:.7rem;border-bottom:1px solid var(--line);padding-bottom:.55rem}
.logo{width:1.9rem;flex-shrink:0}
.label,dt{font-size:.74rem;letter-spacing:.105em;font-weight:700;text-transform:uppercase;color:var(--sub)}
.badge{border-radius:.35rem;padding:.28rem .65rem;color:var(--gold);background:#343029}
.panel{background:#1b2029;border:1px solid #303946;border-radius:1rem;padding:1rem}
.muted,footer{font-size:.86rem;color:var(--sub)}
#intro{max-width:30rem;width:100%;margin:clamp(.5rem,8vh,5rem) auto .8rem;display:grid;gap:1rem;padding:1.4rem}
#intro .label{color:var(--mint)}
button{border:1px solid #465264;border-radius:.75rem;background:#29323f;color:inherit;
  min-height:3.25rem;padding:.6rem;font:inherit;font-weight:650;cursor:pointer;touch-action:manipulation}
button:active:not([aria-disabled=true]){background:#121922}
button.primary{background:var(--mint);color:#0f2821;border-color:transparent}
button.primary:active{background:#99f4d6}
:focus-visible{outline:3px solid #a5d9ff;outline-offset:3px}
#session{font-size:.88rem;color:var(--sub);justify-content:flex-start}
#access{color:var(--mint);font-weight:650}
#leave{font-size:.85rem;border-radius:.55rem;margin-inline-start:auto;min-height:2.8rem;padding:.6rem 1rem}
#board{display:grid;gap:.85rem}
#readings{display:grid;gap:1rem;align-content:center}
#model{color:var(--mint);font-weight:700}
.pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.55rem}
.side{display:flex;align-items:center;gap:.65rem;padding:.75rem;border-radius:.65rem;background:#12171e}
.side strong{display:block;font-size:clamp(1rem,4.6vw,1.4rem);letter-spacing:-.035em}
.speaker{display:none;width:2.3rem;aspect-ratio:2/3;border-radius:.4rem;flex-shrink:0;
  border:1px solid #36424f;box-shadow:inset 0 2px 2px #ffffff12;
  background:linear-gradient(var(--mint),var(--mint)) center 19%/31% 5% no-repeat,
  radial-gradient(circle at 50% 65%,#19202b 10%,#374252 12%,#161b24 23%,#435062 25%,#0b1118 29%,transparent 31%),#212a35}
#difference{color:var(--sub);text-align:center;font-size:.9rem}
#controls{display:grid;gap:.85rem;align-content:center;text-align:center}
.stepper{display:grid;align-items:center;grid-template-columns:22% minmax(0,1fr) 22%;gap:.35rem}
.stepper button{min-height:4.1rem;color:var(--mint);font-size:1.9rem;line-height:1}
#trim{display:block;font-weight:650;font-size:clamp(1.6rem,10vw,3rem);letter-spacing:-.04em;line-height:1.1}
.scale{display:grid;gap:.3rem}
progress{appearance:none;width:100%;height:.45rem;border-radius:1rem;background:#39424f;border:0;
  overflow:hidden;accent-color:var(--mint)}
progress::-webkit-progress-bar{background:#39424f}
progress::-webkit-progress-value{background:var(--mint)}
progress::-moz-progress-bar{background:var(--mint)}
.scale .row{font-size:.8rem;color:var(--sub)}
.toggle{display:flex;align-items:center;justify-content:center;flex-wrap:wrap;gap:.4rem}
.toggle span{font-size:.8rem;text-transform:uppercase}
.toggle[aria-pressed=true]{color:#2e2111;background:var(--gold);border-color:transparent}
#mute[aria-pressed=true]{color:#33111b;background:#ff9ca6}
button[aria-disabled=true],button:disabled{cursor:default;color:#a2afc1;background:#202731;border-color:var(--line)}
.toggle[aria-pressed=true][aria-disabled=true]{border:1px dashed currentColor}
#notice{padding:.75rem .9rem;border-left:3px solid var(--mint);background:#192621;border-radius:0 .55rem .55rem 0;
  font-size:.93rem;min-height:4.25rem;display:flex;align-items:center}
#notice.warn{border-color:var(--gold);background:#2a251f;color:#ffdda7}
summary{padding:.7rem 0;min-height:2.9rem;cursor:pointer;color:var(--sub);font-size:.9rem}
dl{display:grid;gap:.8rem;grid-template-columns:repeat(auto-fit,minmax(min(7rem,100%),1fr));padding:.8rem 0}
dd{font-weight:600}
footer{margin-top:.7rem}
@media(min-width:25rem){.speaker{display:block}}
@media(min-width:42rem),(min-width:35rem) and (max-height:30rem){
  #board{grid-template-columns:1fr 1.12fr}
  #notice{min-height:3rem}
  .side{flex-direction:column;justify-content:center;align-items:center;text-align:center}
  .speaker{width:2.8rem}
}
@media(min-width:35rem) and (max-height:30rem){
  body{padding-top:max(.4rem,env(safe-area-inset-top))}
  header{margin-bottom:.2rem;padding-bottom:.2rem;min-height:2.25rem}
  main,#readings,#controls{gap:.5rem}
  .panel{padding:.7rem}
  .speaker{display:none}
  h2{font-size:1.15rem}
}
@media(max-width:22rem){.panel{padding:.7rem}.side{padding:.55rem}.stepper button{padding:.2rem}}
@media(forced-colors:active){.toggle[aria-pressed=true]{outline:2px solid Highlight}button[aria-disabled=true]{color:GrayText}}
</style>
</head>
<body>
<header class="row">
  <h1><svg class="logo" viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="8" fill="#6be6bc"/>
    <path d="M6 14v4m4-8v12m4-16v20m4-15v10m4-12v14m4-9v4" stroke="#10251f" stroke-width="2.2" stroke-linecap="round"/>
  </svg>ADAM Controller</h1>
  <span class="label badge">Demo</span>
</header>
<main>
  <section id="intro" class="panel">
    <div class="label">Browser remote</div>
    <h2 id="welcome">Connect to your desktop</h2>
    <p id="guide">Scan a new QR code from the desktop remote window or open its invitation in this browser.</p>
    <button id="pair" class="primary" hidden>Pair with desktop</button>
    <p class="muted">This remote works with simulated monitors only. It uses no microphone or audio output.</p>
    <noscript>Enable JavaScript for this page to pair.</noscript>
  </section>
  <div class="row" id="session" hidden>
    <span id="client"></span><span id="access"></span><button id="leave">Leave</button>
  </div>
  <div id="board" hidden>
    <section id="readings" class="panel" aria-label="Simulated Ext trims">
      <div class="row"><h2 id="target"></h2><span id="model"></span></div>
      <div class="pair">
        <div class="side"><i class="speaker" aria-hidden="true"></i>
          <div><span class="label">Left</span><strong id="left">—</strong></div></div>
        <div class="side"><i class="speaker" aria-hidden="true"></i>
          <div><span class="label">Right</span><strong id="right">—</strong></div></div>
      </div>
      <p id="difference"></p>
    </section>
    <section id="controls" class="panel" aria-label="Linked controls">
      <div class="label">Linked trim</div>
      <div class="stepper">
        <button id="down" aria-label="Decrease by 0.5 dB" aria-disabled="true">−</button>
        <div><span id="trim">—</span><span class="muted">dB</span></div>
        <button id="up" aria-label="Increase by 0.5 dB" aria-disabled="true">+</button>
      </div>
      <div class="scale">
        <progress aria-hidden="true" id="gauge" value="0" max="52"></progress>
        <div class="row"><span>0.5 dB steps</span><span id="limit">Limit —</span></div>
      </div>
      <div class="pair">
        <button id="mute" class="toggle" aria-disabled="true">Mute <span id="muteState">—</span></button>
        <button id="dim" class="toggle" aria-disabled="true">Dim <span id="dimState">—</span></button>
      </div>
    </section>
  </div>
  <p id="notice" role="status" aria-live="polite" aria-atomic="true" hidden></p>
  <details id="stats" hidden>
    <summary>Connection details</summary>
    <dl>
      <div><dt>Round trip</dt><dd id="latency">—</dd></div>
      <div><dt>Jitter</dt><dd id="jitter">—</dd></div>
      <div><dt>Sample age</dt><dd id="age">—</dd></div>
      <div><dt>Missed polls</dt><dd id="missed">0</dd></div>
    </dl>
    <p class="muted">Jitter tracks changes in round-trip time. Refreshing this page requires a new invitation.</p>
  </details>
</main>
<footer id="hint" hidden>Trim is a digital setting. Sound pressure requires a measurement. Change the target on the desktop.</footer>
<script>
'use strict';
(() => {
const el = id => document.getElementById(id);
function text(id, value) {
  const node = el(id);
  if (node.textContent !== value) node.textContent = value;
}
function show(id, visible) {
  if (el(id).hidden === visible) el(id).hidden = !visible;
}
function attr(id, name, value) {
  const node = el(id);
  if (node.getAttribute(name) !== String(value)) node.setAttribute(name, String(value));
}
function notice(message, warn=false) {
  text('notice', message);
  el('notice').classList.toggle('warn', warn);
}
const credential = s => typeof s === 'string' && /^[a-f0-9]{48}$/.test(s);
let invite = location.hash.slice(1);
if (location.hash) history.replaceState(null, '', location.pathname);
if (!credential(invite)) return;
text('guide', 'Pair with the desktop that displayed this invitation. Approve the matching browser number there.');
show('pair', true);

// No storage or network access before pairing. A new generation invalidates every older response.
let token = '', generation = 0, active, nextPoll, expiry;
let state = null, expiresAt = 0, expiresTick = 0, sequence = 0, waiting = null, result = '';
let previous = null, jitter = null, misses = 0;
const readable = n => Number.isFinite(n) && n >= -20 && n <= 6;
const db = n => n.toFixed(1).replace('-', '−');
const trim = n => readable(n) ? db(n) + ' dB' : '—';
const ms = n => Number.isFinite(n) ? Math.round(n) + ' ms' : '—';
const unavailable = 'Waiting for a fresh reading. Controls are paused.';

function interrupt() {
  generation++;
  clearTimeout(nextPoll);
  active?.abort();
}
async function post(path, body, key=token) {
  const request = new AbortController();
  active = request;
  const timeout = setTimeout(() => request.abort(), 2000);
  const headers = {'Content-Type':'application/json'};
  if (key) headers.Authorization = 'Bearer ' + key;
  try {
    const response = await fetch(path, {
      method:'POST', headers, body:JSON.stringify(body), signal:request.signal,
      credentials:'omit', cache:'no-store', redirect:'error', mode:'same-origin'
    });
    if (!response.ok) throw Object.assign(new Error(), {status:response.status});
    const data = await response.json();
    if (request.signal.aborted || response.status !== (path === '/command' ? 202 : 200))
      throw new Error();
    return data;
  } finally {
    clearTimeout(timeout);
    if (active === request) active = null;
  }
}

const actions = ['down', 'up', 'mute', 'dim'];
function allowed(id) {
  return !!(token && !document.hidden && !waiting && state && state.permission === 'control' &&
    state.ready === true && state.busy === false && state['can_' + id] === true &&
    Date.now() < expiresAt && performance.now() < expiresTick);
}
function buttons() {
  // Keep keyboard focus through pending/readback transitions.
  for (const id of actions) attr(id, 'aria-disabled', !allowed(id));
}
function render(data) {
  state = data;
  const left = data?.left_db, right = data?.right_db;
  const both = readable(left) && readable(right);
  const linked = both ? Math.max(left, right) : null;
  const many = data?.pair_count > 1;
  text('target', data ? data.target : 'Demo monitors');
  text('model', data ? data.model + (many ? ' · ' + data.pair_count + ' pairs' : '') : '—');
  text('left', trim(left));
  text('right', trim(right));
  text('difference', !both ? (many ? 'Mixed or missing trims' : 'Difference unavailable') :
    left === right ? 'Equal trims' : (left > right ? 'Left' : 'Right') + ' is ' +
      db(Math.abs(left - right)) + ' dB higher');
  text('limit', 'Limit ' + trim(data?.limit_db));
  text('trim', both ? db(linked) : '—');
  const progress = both ? 2 * (linked + 20) : 0;
  if (el('gauge').value !== progress) el('gauge').value = progress;
  for (const id of ['mute', 'dim']) {
    const on = data?.[id === 'mute' ? 'muted' : 'dimmed'];
    text(id + 'State', typeof on !== 'boolean' ? '—' : on ? 'On' : many ? 'Not all' : 'Off');
    if (typeof on === 'boolean') attr(id, 'aria-pressed', on);
    else el(id).removeAttribute('aria-pressed');
  }
  buttons();
}
function pause(message, access='Paused') {
  clearTimeout(expiry);
  expiresAt = 0;
  result = '';
  render(null);
  text('access', access);
  text('age', '—');
  notice(message, true);
}
function end(message) {
  interrupt();
  token = '';
  waiting = null;
  pause(message);
  for (const name of ['session', 'board', 'notice', 'stats', 'hint']) show(name, false);
  text('welcome', 'Session ended');
  text('guide', message);
  show('intro', true);
}
function update(data, elapsed) {
  if (!['pending','view','control'].includes(data.permission) ||
      !Number.isSafeInteger(data.revision) || data.revision < 0 ||
      !Number.isSafeInteger(data.seq) || data.seq < 0) throw new Error();
  const age = data.age_ms;
  if (data.permission === 'pending') {
    pause('Approve this browser number on the desktop to continue.', 'Waiting for approval');
    return;
  }
  show('board', true);
  show('hint', true);
  if (data.mode !== 'demo' || data.connected !== true || !Number.isFinite(age) ||
      age < 0 || age + elapsed >= 7000 || elapsed >= 2000) {
    pause(unavailable);
    return;
  }
  sequence = Math.max(sequence, data.seq);
  // A later desktop or second-browser change can supersede our last confirmation.
  if (state && ['muted','dimmed','left_db','right_db','permission'].some(k => state[k] !== data[k]))
    result = '';
  if (waiting && data.seq === waiting.seq && ['confirmed','failed'].includes(data.result)) {
    result = data.result === 'confirmed' ? 'Confirmed · ' + waiting.label :
      'Action unconfirmed. Check the current settings before continuing.';
    waiting = null;
  }
  clearTimeout(expiry);
  const remaining = 7000 - age - elapsed;
  expiresAt = Date.now() + remaining;
  expiresTick = performance.now() + remaining;
  expiry = setTimeout(() => pause(unavailable), remaining);
  text('age', ms(age));
  text('access', data.permission === 'control' ? 'Control' : 'View only');
  render(data);
  if (waiting) notice('Checking the last action with the desktop…');
  else if (data.permission === 'view') notice('View only. Request control on the desktop.');
  else if (data.busy || !data.ready) notice('Desktop busy. Controls are paused.');
  else notice(result || 'In sync with the desktop.', result.startsWith('Action unconfirmed'));
}

async function poll() {
  if (!token || document.hidden) return;
  const current = generation, start = performance.now(), wall = Date.now();
  try {
    // Fence a command with an uncertain outcome before accepting further input.
    const data = await post('/status', waiting?.uncertain ? {cancel_through:waiting.seq} : {});
    if (current !== generation) return;
    const elapsed = performance.now() - start;
    update(data, Math.max(elapsed, Date.now() - wall));
    if (previous !== null) {
      const change = Math.abs(previous - elapsed);
      jitter = jitter === null ? change : .8 * jitter + .2 * change;
    }
    previous = elapsed;
    text('latency', ms(elapsed));
    text('jitter', ms(jitter));
  } catch (e) {
    if (current !== generation) return;
    if (e.status === 401) return end('Access expired or was revoked. Scan a new code to pair.');
    text('missed', String(++misses));
    text('latency', '—');
    text('jitter', '—');
    jitter = previous = null;
    pause('Connection interrupted. Checking again without repeating any action.');
  }
  if (current === generation) nextPoll = setTimeout(poll, 500);
}

async function send(id) {
  if (!allowed(id)) return;
  const [action, value, label] = {
    down:['step', -1, 'Step down'], up:['step', 1, 'Step up'],
    mute:['mute', !state.muted, state.muted ? 'Mute off' : 'Mute on'],
    dim:['dim', !state.dimmed, state.dimmed ? 'Dim off' : 'Dim on']
  }[id];
  interrupt();
  const current = generation, seq = ++sequence;
  waiting = {seq, label, uncertain:true};
  buttons();
  notice('Waiting for the desktop to confirm…');
  try {
    const receipt = await post('/command', {seq, action, value, revision:state.revision});
    if (current !== generation) return;
    if (receipt.seq !== seq) throw new Error();
    waiting.uncertain = false;
  } catch (e) {
    if (current !== generation) return;
    if (e.status === 401) return end('Access expired or was revoked. Scan a new code to pair.');
    pause('Checking the last action. It will not be repeated.');
  }
  // A queued request is not a verified outcome. Only a new reading can unlock the buttons.
  return poll();
}

for (const id of actions) {
  el(id).onclick = () => send(id);
  el(id).onkeydown = event => {
    if (event.repeat && (event.key === 'Enter' || event.key === ' ')) event.preventDefault();
  };
}
el('pair').onclick = async () => {
  if (!invite || document.hidden) return;
  const code = invite;
  invite = '';
  el('pair').disabled = true;
  text('guide', 'Contacting the desktop…');
  try {
    const reply = await post('/pair', {invite:code});
    if (!credential(reply.token) || !Number.isSafeInteger(reply.id)) throw new Error();
    token = reply.token;
    text('client', 'Browser ' + reply.id);
    show('intro', false);
    for (const id of ['session', 'notice', 'stats']) show(id, true);
    pause('Checking desktop approval…');
    el('leave').focus();
    return poll();
  } catch (e) {
    show('pair', false);
    text('guide', e.status === 429 ? 'Session full or busy. Ask the desktop for a new invitation.' :
      'Pairing failed. Check the desktop and scan a new code.');
  }
};
el('leave').onclick = async () => {
  if (!token) return;
  const key = token;
  end('Disconnected on this browser. Scan a new code to pair again.');
  try { await post('/leave', {}, key); }
  catch { text('guide', 'Disconnected here. Revoke this browser on the desktop too.'); }
};
function suspend() {
  if (!token) return;
  interrupt();
  pause('Paused until the browser reconnects.');
}
function resume() {
  if (!token || document.hidden) return;
  interrupt();
  pause(unavailable);
  return poll();
}
document.addEventListener('visibilitychange', () => document.hidden ? suspend() : resume());
window.addEventListener('offline', suspend);
window.addEventListener('online', resume);
window.addEventListener('pagehide', suspend);
window.addEventListener('pageshow', e => { if (e.persisted) return resume(); });
})();
</script>
</body>
</html>"""
