// Run with node tests/remote_browser.mjs. Exercise the shipped script without opening any sockets.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const source = readFileSync(new URL("../adamcontroller/remotepage.py", import.meta.url), "utf8");
const page = source.match(/PAGE = r"""([\s\S]+?)"""/)[1];
const script = page.match(/<script>([\s\S]+?)<\/script>/)[1];
const invite = "a".repeat(48), token = "b".repeat(48);
const actions = ["down", "up", "mute", "dim"];
const ready = {
  mode:"demo", connected:true, permission:"control", ready:true, seq:0, revision:5, result:"idle",
  age_ms:25, busy:false, target:"Desktop pair", model:"A7V", pair_count:1,
  left_db:-9, right_db:-8.5, limit_db:0, muted:false, dimmed:false,
  can_up:true, can_down:true, can_mute:true, can_dim:true,
};

function remote(hash = "#" + invite) {
  const timers = new Map(), events = {}, requests = [], replies = [];
  let now = 1000, id = 0, mutations = 0;
  const location = { hash, pathname:"/" };
  const fields = Object.fromEntries([...page.matchAll(/<[^>]+ id="([^"]+)"[^>]*>/g)].map(([tag, name]) => {
    const attrs = new Map();
    let text = "";
    return [name, {
      hidden:tag.includes(" hidden"), classList:{ toggle() {} },
      get textContent() { return text; },
      set textContent(value) { text = value; mutations++; },
      getAttribute:key => attrs.get(key),
      setAttribute(key, value) { attrs.set(key, value); mutations++; },
      removeAttribute(key) { attrs.delete(key); },
      focus() { document.activeElement = this; },
    }];
  }));
  const addEventListener = (name, fn) => { events[name] = fn; };
  const document = { addEventListener, hidden:false, getElementById:name => fields[name] };
  vm.runInNewContext(script, {
    document, window:{ addEventListener }, location, AbortController,
    history:{ replaceState(_, title, path) { assert.equal(path, "/"); location.hash = ""; } },
    Date:{ now:() => now }, performance:{ now:() => now },
    setTimeout(fn, delay) { timers.set(++id, {fn, delay}); return id; },
    clearTimeout:key => timers.delete(key),
    async fetch(path, opts) {
      requests.push({ path, opts, body:JSON.parse(opts.body) });
      const next = replies.shift();
      if (!next) throw new Error("Unexpected request " + path);
      return next();
    },
  });
  const response = (data, status) => ({ ok:status < 400, status, json:async () => data });
  function reply(data, status=200, duration=10) {
    replies.push(() => { now += duration; return response(data, status); });
  }
  function defer() {
    let resolve;
    const pending = new Promise(done => { resolve = done; });
    replies.push(() => pending);
    return (data, status=200) => resolve(response(data, status));
  }
  function runTimer(delay=500) {
    const timer = [...timers.entries()].find(([, entry]) => entry.delay === delay);
    assert.ok(timer, "Expected timer " + delay);
    timers.delete(timer[0]);
    now += delay;
    return timer[1].fn();
  }
  function pair(data=ready) {
    reply({ token, id:7 });
    reply(data);
    return fields.pair.onclick();
  }
  function poll(data=ready, duration=10) {
    reply(data, 200, duration);
    return runTimer();
  }
  function enabled(...names) {
    for (const name of actions) {
      assert.equal(fields[name].getAttribute("aria-disabled"), String(!names.includes(name)), name);
    }
  }
  return {
    fields, events, location, document, timers, requests, reply, defer, pair, poll, runTimer, enabled,
    advance:ms => { now += ms; }, mutations:() => mutations,
    reject:() => replies.push(() => { throw new Error("offline"); }),
  };
}

// Pairing requires a complete fragment and a deliberate click. A rejected invite is single-use.
for (const hash of ["", "#bad", "#" + invite + "0", "#" + invite + "?foo"]) {
  const r = remote(hash);
  assert.equal(r.location.hash, "");
  assert.equal(r.fields.pair.hidden, true);
  assert.equal(r.fields.pair.onclick, undefined);
  assert.equal(r.requests.length, 0);
}
{
  const r = remote();
  r.reply({}, 429);
  await r.fields.pair.onclick();
  await r.fields.pair.onclick();
  assert.equal(r.requests.length, 1);
  assert.equal(r.fields.pair.hidden, true);
  assert.match(r.fields.guide.textContent, /new invitation/);
}
{
  const r = remote(), f = r.fields;
  assert.equal(r.location.hash, "");
  assert.equal(f.pair.hidden, false);
  assert.equal(r.requests.length, 0);
  await r.pair({ permission:"pending", connected:false, seq:0, revision:1, age_ms:null });
  assert.equal(f.client.textContent, "Browser 7");
  assert.equal(r.document.activeElement, f.leave);
  assert.equal(f.board.hidden, true);
  r.enabled();
  await r.poll({...ready, permission:"view"});
  r.enabled();
  await f.up.onclick();
  assert.equal(r.requests.length, 3);
  assert.equal(f.board.hidden, false);
  assert.equal(f.left.textContent, "−9.0 dB");
  assert.equal(f.trim.textContent, "−8.5");
  assert.equal(f.gauge.value, 23);
  assert.match(f.difference.textContent, /Right is 0.5/);
  await r.poll({...ready, can_up:false, can_dim:false}, 50);
  r.enabled("down", "mute");
  assert.equal(f.latency.textContent, "50 ms");
  assert.equal(f.jitter.textContent, "8 ms");
  await r.poll({...ready, pair_count:3, target:"Studio room", left_db:null});
  assert.equal(f.trim.textContent, "—");
  assert.match(f.model.textContent, /3 pairs/);
  assert.equal(f.muteState.textContent, "Not all");
  await r.poll({...ready, busy:true});
  r.enabled();
  await r.poll(ready);
  r.enabled(...actions);
  r.reply({});
  await f.leave.onclick();
  assert.equal(f.board.hidden, true);
  assert.equal(f.left.textContent, "—");
  assert.equal(r.timers.size, 0);
  assert.equal(r.requests.at(-1).path, "/leave");
  assert.deepEqual(r.requests[0].body, { invite });
  for (const {path, opts} of r.requests) {
    assert.ok(["/pair", "/status", "/leave"].includes(path));
    assert.equal(opts.method, "POST");
    assert.equal(opts.mode, "same-origin");
    assert.equal(opts.credentials, "omit");
    assert.equal(opts.redirect, "error");
    assert.equal(opts.cache, "no-store");
    assert.equal(opts.headers.Authorization, path === "/pair" ? undefined : "Bearer " + token);
    assert.ok(!opts.body.includes(token));
  }
}

// Consecutive identical polls should leave the DOM alone, including keyboard focus.
{
  const r = remote(), f = r.fields;
  await r.pair();
  f.down.focus();
  await r.poll();
  const before = r.mutations();
  for (let i = 0; i < 120; ++i) await r.poll();
  assert.equal(r.mutations(), before);
  assert.equal(r.document.activeElement, f.down);
  let prevented = false;
  f.down.onkeydown({ key:"Enter", repeat:true, preventDefault() { prevented = true; } });
  assert.ok(prevented);
}

// No optimistic trim or second submission while a command is queued or awaiting readback.
{
  const r = remote(), f = r.fields;
  await r.pair();
  let seq = 0;
  for (const [id, action, value] of [
    ["down","step",-1], ["up","step",1], ["mute","mute",true], ["mute","mute",false],
    ["dim","dim",true], ["dim","dim",false],
  ]) {
    seq++;
    f[id].focus();
    r.reply({seq}, 202);
    r.reply({...ready, seq, result:"pending", busy:true});
    const sending = f[id].onclick();
    r.enabled();
    await f[id].onclick();
    await sending;
    r.enabled();
    await f.up.onclick();
    assert.deepEqual(r.requests.at(-2).body, {seq, action, value, revision:4 + seq});
    assert.equal(r.requests.at(-2).path, "/command");
    assert.equal(r.requests.at(-1).path, "/status");
    assert.equal(f.trim.textContent, "−8.5");
    assert.doesNotMatch(f.notice.textContent, /Confirmed/);
    await r.poll({...ready, seq, revision:5 + seq, result:"confirmed", muted:seq === 3, dimmed:seq === 5});
    r.enabled(...actions);
    assert.equal(r.document.activeElement, f[id]);
    assert.match(f.notice.textContent, /Confirmed/);
  }
  assert.equal(r.requests.filter(x => x.path === "/command").length, 6);
  await r.poll({...ready, seq, revision:12, result:"confirmed", dimmed:true});
  assert.doesNotMatch(f.notice.textContent, /Confirmed/);
}

// A missing or inconsistent command response triggers a fence, never an automatic replay.
for (const status of [0, 202, 403, 409, 429, 503]) {
  const r = remote();
  await r.pair();
  if (status) r.reply({seq:999}, status);
  else r.reject();
  r.reject();
  await r.fields.mute.onclick();
  r.enabled();
  assert.equal(r.fields.missed.textContent, "1");
  assert.deepEqual(r.requests.at(-1).body, {cancel_through:1});
  await r.poll({...ready, seq:1, result:"failed"});
  assert.deepEqual(r.requests.at(-1).body, {cancel_through:1});
  assert.equal(r.requests.filter(x => x.path === "/command").length, 1);
  r.enabled(...actions);
  assert.match(r.fields.notice.textContent, /unconfirmed/);
}

// An older poll cannot overwrite a newer command. Backgrounding interrupts a pending request.
{
  const r = remote();
  await r.pair();
  const stale = r.defer();
  const prior = r.runTimer();
  r.reply({seq:1}, 202);
  r.reply({...ready, seq:1, result:"confirmed", muted:true});
  await r.fields.mute.onclick();
  stale(ready);
  await prior;
  assert.equal(r.fields.muteState.textContent, "On");
  const finish = r.defer();
  const command = r.fields.down.onclick();
  r.document.hidden = true;
  r.events.visibilitychange();
  finish({seq:2}, 202);
  await command;
  r.enabled();
  assert.equal(r.timers.size, 0);
  r.document.hidden = false;
  r.reply({...ready, seq:2, result:"confirmed"});
  await r.events.visibilitychange();
  assert.deepEqual(r.requests.at(-1).body, {cancel_through:2});
  r.enabled(...actions);
  r.reply({}, 401);
  await r.runTimer();
  assert.equal(r.timers.size, 0);
  assert.equal(r.fields.board.hidden, true);
  assert.match(r.fields.guide.textContent, /expired/);
}

// Stop on stale, missing or non-Demo data, including a delayed timer or a slow reply.
{
  const r = remote();
  await r.pair();
  for (const partial of [{mode:"live"}, {connected:false}, {age_ms:6990}, {age_ms:null}, {age_ms:-1},
                         {revision:null}, {revision:-1}]) {
    await r.poll({...ready, ...partial});
    r.enabled();
    assert.equal(r.fields.left.textContent, "—");
  }
  await r.poll(ready, 2000);
  r.enabled();
  await r.poll({...ready, age_ms:6890});
  r.enabled(...actions);
  r.runTimer(100);
  r.enabled();
  await r.poll();
  r.advance(7000);
  const before = r.requests.length;
  await r.fields.up.onclick();
  assert.equal(r.requests.length, before);
  const late = r.defer(), pending = r.runTimer();
  r.runTimer(2000);
  late(ready);
  await pending;
  r.enabled();
  await r.poll();
  r.enabled(...actions);
}
console.log("PASS · browser remote pairing, access, stable updates, commands, timeouts and recovery");
