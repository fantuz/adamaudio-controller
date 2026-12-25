// Run with node tests/phone_browser.mjs. No sockets, external packages or real audio devices.
import assert from "node:assert/strict";
import { webcrypto } from "node:crypto";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const source = readFileSync(new URL("../adamcontroller/phonepage.py", import.meta.url), "utf8");
const page = source.match(/PAGE = r"""([\s\S]+?)"""\.encode\("utf-8"\)/)[1];
const script = page.match(/<script>([\s\S]+)<\/script>/)[1];

function companion({ paired = true, rate = 48000, fallback = false, fragment,
                     secure = true, protocol = "https:" } = {}) {
  const fields = Object.fromEntries([...page.matchAll(/id="([^"]+)"/g)].map(([, name]) =>
    [name, { classList: { toggle() {} }, removeAttribute(key) { delete this[key]; } }]));
  const files = new Map();
  const events = {};
  const exchanges = [];
  const uploads = [];
  const invite = "a".repeat(48);
  const session = "b".repeat(48);
  const location = { hash:fragment ?? (paired ? "#" + invite : ""), pathname: "/", protocol };
  const track = {
    getSettings: () => fallback ? {} :
      { autoGainControl: false, noiseSuppression: false, echoCancellation: false },
    stop() { track.stopped = true; },
  };
  const task = { mode:"Guided", stage:"Before", zone:"Seat", side:"Left" };
  let processor, requested = 0, t = 100, id = 0, action = "ok", grant;
  const timers = new Map();
  const worklet = vm.createContext({
    currentFrame: 0,
    AudioWorkletProcessor: class { constructor() { this.port = {}; } },
    registerProcessor(name, type) { processor = new type(); },
  });
  const browser = vm.createContext({
    AudioContext: class {
      constructor() {
        this.sampleRate = rate;
        this.state = "running";
        this.audioWorklet = action==="no-worklet" ? undefined : {
          async addModule(url) {
            if (action==="worklet-error") throw new Error("worklet unavailable");
            vm.runInContext(await files.get(url).text(), worklet);
          },
        };
      }
      async resume() { if (action==="resume-error") throw new Error("interrupted"); }
      async close() {}
      createMediaStreamSource() { return { connect() {}, disconnect() {} }; }
    },
    AudioWorkletNode: class {
      constructor(context, name, options) {
        assert.equal(options.numberOfOutputs, 0);
        this.port = { postMessage: data => processor.port.onmessage({data}) };
        processor.port.postMessage = data => this.port.onmessage({data});
      }
      disconnect() {}
    },
    location, history: { replaceState() { location.hash = ""; } },
    navigator: { mediaDevices: { getUserMedia: async constraints => {
      requested++;
      assert.equal(constraints.video, false);
      assert.equal(constraints.audio.channelCount, 1);
      for (const key of ["autoGainControl", "noiseSuppression", "echoCancellation"])
        assert.equal(constraints.audio[key], false);
      if (action==="wait-mic") await new Promise(resolve => { grant=resolve; });
      if (action.micError) throw Object.assign(new Error("mic error"),{name:action.micError});
      return { getAudioTracks: () => [track], getTracks: () => [track] };
    } } },
    window: { isSecureContext: secure, addEventListener: (name, fn) => { events[name] = fn; } },
    document: {
      hidden: false, getElementById: name => fields[name],
      addEventListener: (name,fn) => { events[name] = fn; },
    },
    performance: {now: () => t += 8},
    requestAnimationFrame: callback => callback(),
    Blob, AbortController, crypto: webcrypto,
    URL: {
      createObjectURL: content => {
        const url = "blob:local-" + (++id);
        files.set(url,content);
        return url;
      },
      revokeObjectURL: url => files.delete(url),
    },
    setTimeout(fn, wait) {
      if (wait <= 1000) fn();
      else timers.set(++id,{fn,wait});
      return id;
    },
    clearTimeout(timer) { timers.delete(timer); },
    async fetch(path, options) {
      exchanges.push(path);
      assert.equal(options.method, "POST");
      assert.equal(options.credentials, "omit");
      assert.equal(options.mode,"same-origin");
      assert.equal(options.referrerPolicy,"same-origin");
      assert.equal(options.redirect,"error");
      assert.equal(options.headers.Authorization, "Bearer " + (path === "/pair" ? invite : session));
      const success = value => ({ok:true, json: async()=>value});
      if (action.path===path) {
        if (action.timeout) return new Promise((resolve,reject) => {
          options.signal.addEventListener("abort", () => reject(new TypeError("Load failed")));
        });
        if (action.network) throw new TypeError("No connection " + invite);
        if (action.status) return {ok:false,status:action.status};
        return success(action.reply);
      }
      switch (path) {
        case "/pair": return success({session});
        case "/task": return success({task, ticket:"c".repeat(32), receipt:"d".repeat(32)});
        case "/display":
          assert.equal(fields.name.textContent, task.zone+" · "+task.side);
          assert.equal(fields.arm.hidden,true);
          assert.deepEqual(JSON.parse(options.body), {receipt:"d".repeat(32)});
          return success({display:true});
        case "/clock": {
          if (action==="timeout" || (action==="one-lost" && exchanges.filter(x=>x==="/clock").length===2))
            throw Object.assign(new Error("Probe timeout"),{name:"AbortError"});
          const start = JSON.parse(options.body).start;
          const probe=exchanges.filter(x=>x==="/clock").length;
          if(action==="spike" && probe===2) t+=300;
          if(action==="jump" && probe>=3)
            return success({id:String(start),receive:start+1702,send:start+1703});
          return success({id:String(start),receive:start+202,send:start+203});
        }
        case "/take": {
          const meta = JSON.parse(options.headers["X-Capture"]);
          const hash = await webcrypto.subtle.digest("SHA-256", options.body);
          assert.equal(meta.sha256, Buffer.from(hash).toString("hex"));
          uploads.push(meta);
          if ((action==="lost-ack" && uploads.length===1) || action==="offline")
            throw new Error("Disconnected");
          if (action === "stale") return {ok:false,status:409};
          return success({accepted:meta.ticket});
        }
        default: assert.fail("Unrecognized request");
      }
    },
  });
  fields.mode.value = "Check";
  vm.runInContext(script, browser);
  assert.equal(location.hash, "");
  assert.equal(requested,0);
  assert.deepEqual(exchanges,[]);
  return {
    fields, exchanges, uploads, files, track, task,
    requested: () => requested,
    scan(hash = "#" + invite) {
      location.hash=hash;
      events.hashchange();
      assert.equal(location.hash,"");
    },
    timeout(wait) {
      const timer=[...timers.values()].find(entry => entry.wait===wait);
      assert.ok(timer);
      timer.fn();
    },
    grant() { grant(); },
    setAction(next) { action = next; },
    network(online) { events[online ? "online" : "offline"](); },
    hidden() { browser.document.hidden = true; events.visibilitychange(); },
    visible() { browser.document.hidden = false; events.visibilitychange(); },
    pageHide() { events.pagehide(); },
    block(skip = 0, value = -0.125) {
      worklet.currentFrame += skip;
      const keep = processor.process([[new Float32Array(128).fill(value)]]);
      worklet.currentFrame += 128;
      return keep;
    },
    async record(seconds=10,value=-0.125) {
      const previousUploads=uploads.length;
      await fields.arm.onclick();
      assert.equal(fields.record.hidden,false, fields.message.textContent);
      if (action==="timeout" || action==="one-lost") {
        assert.match(fields.message.textContent,/Network timing (incomplete|unavailable)/);
        assert.doesNotMatch(fields.message.textContent,/permission/);
      }
      fields.record.onclick();
      for (let i=0;i<Math.ceil(seconds*rate/128);i++) this.block(0,value);
      assert.equal(track.stopped,true);
      assert.equal(fields.save.hidden,false);
      assert.equal(uploads.length,previousUploads);
      const audio=Buffer.from(await files.get(fields.save.href).arrayBuffer());
      assert.equal(audio.length,44+seconds*rate*2);
      assert.equal(audio.readUInt32LE(24),rate);
      assert.equal(audio.readUInt16LE(22),1);
      assert.equal(audio.readUInt16LE(34),16);
      assert.equal(audio.readUInt32LE(40),audio.length-44);
      assert.equal(audio.readInt16LE(44),Math.max(-32768,Math.min(32767,Math.round(value*32768))));
    },
  };
}

// An invitation is a pairing choice, never implicit permission to capture locally.
{
  const c=companion(), f=c.fields;
  assert.equal(f.badge.textContent,"Not paired");
  assert.equal(f.pair.hidden,false);
  assert.equal(f.standalone.hidden,false);
  assert.equal(f.arm.hidden,true);
  assert.equal(f.local.hidden,true);
  assert.equal(f.recorder.hidden,true);
  await f.arm.onclick();
  assert.equal(c.requested(),0);
  assert.deepEqual(c.exchanges,[]);
  const pairing=f.pair.onclick();
  await f.pair.onclick();
  f.standalone.onclick();
  await f.arm.onclick();
  await pairing;
  assert.deepEqual(c.exchanges,["/pair","/task","/display"]);
  assert.equal(f.badge.textContent,"Paired");
  assert.match(f.route.textContent,/Position 1 of 5 · Before · Left/);
  assert.equal(f.arm.hidden,false);
  assert.equal(f.local.hidden,true);
  assert.equal(c.requested(),0);
  c.scan();
  await f.pair.onclick();
  assert.equal(f.badge.textContent,"Paired");
  assert.deepEqual(c.exchanges,["/pair","/task","/display"]);
}

// A deliberate local take stays offline. Return to the invitation after discarding it.
{
  const c=companion(), f=c.fields;
  f.standalone.onclick();
  assert.equal(f.back.hidden,false);
  assert.equal(f.local.hidden,false);
  assert.equal(f.pair.hidden,true);
  await f.pair.onclick();
  await c.record();
  assert.equal(f.upload.hidden,true);
  f.back.onclick();
  assert.equal(f.save.hidden,false);
  assert.deepEqual(c.exchanges,[]);
  f.discard.onclick();
  f.back.onclick();
  assert.equal(f.arm.hidden,true);
  await f.pair.onclick();
  assert.deepEqual(c.exchanges,["/pair","/task","/display"]);
  assert.equal(f.name.textContent,"Seat · Left");
}

for (const fragment of ["#short","#"+"a".repeat(49),"#"+"g".repeat(48),"#"+"a".repeat(48)+"?extra"]) {
  const c=companion({fragment}), f=c.fields;
  assert.equal(f.pair.hidden,true);
  assert.equal(f.arm.hidden,true);
  assert.match(f.message.textContent,/invalid invitation/);
  await f.pair.onclick();
  assert.deepEqual(c.exchanges,[]);
  c.scan();
  assert.equal(f.pair.hidden,false);
  await f.pair.onclick();
  assert.equal(f.badge.textContent,"Paired");
}

for (const opts of [{secure:false},{protocol:"http:"}]) {
  const c=companion(opts);
  await c.fields.pair.onclick();
  assert.match(c.fields.message.textContent,/trusted HTTPS/);
  assert.deepEqual(c.exchanges,[]);
  assert.equal(c.requested(),0);
}

for (const [fault,diagnosis] of [
  [{status:401},/HTTP 401.*Start pairing/],
  [{status:403},/HTTP 403.*QR link/],
  [{status:410},/HTTP 410.*Start pairing/],
  [{status:415},/HTTP 415.*browser/],
  [{status:503},/HTTP 503/],
  [{network:true},/HTTPS reply.*certificate/],
  [{timeout:true},/timed out.*Wi-Fi/],
  [{reply:{session:"invalid"}},/invalid reply/],
  [{reply:{session:"x".repeat(48)}},/invalid reply/],
]) {
  const c=companion(), f=c.fields;
  c.setAction({path:"/pair",...fault});
  const pending=f.pair.onclick();
  if (fault.timeout) c.timeout(4500);
  await pending;
  assert.deepEqual(c.exchanges,["/pair"]);
  assert.match(f.message.textContent,diagnosis);
  assert.ok(!f.message.textContent.includes("a".repeat(48)));
  assert.equal(f.arm.hidden,true);
  assert.equal(c.requested(),0);
  assert.equal(f.standalone.hidden,false);
  if ([401,410].includes(fault.status)) {
    assert.equal(f.pair.hidden,true);
    c.scan();
  }
  c.setAction("ok");
  await f.pair.onclick();
  assert.deepEqual(c.exchanges,["/pair","/pair","/task","/display"]);
  assert.equal(f.badge.textContent,"Paired");
}

for (const [fault,diagnosis] of [
  [{status:409},/HTTP 409.*refresh/],
  [{network:true},/Measurement refresh.*certificate/],
  [{reply:{task:{},ticket:"c".repeat(32)}},/Measurement refresh.*invalid reply/],
  [{reply:{}},/Measurement refresh.*invalid reply/],
]) {
  const c=companion(), f=c.fields;
  c.setAction({path:"/task",...fault});
  await f.pair.onclick();
  assert.deepEqual(c.exchanges,["/pair","/task"]);
  assert.equal(f.badge.textContent,"Paired");
  assert.equal(f.arm.hidden,true);
  assert.match(f.message.textContent,diagnosis);
  await f.arm.onclick();
  assert.equal(c.requested(),0);
  c.setAction("ok");
  await f.refresh.onclick();
  assert.equal(f.arm.hidden,false);
  assert.deepEqual(c.exchanges,["/pair","/task","/task","/display"]);
  c.setAction({path:"/task",status:401});
  await f.refresh.onclick();
  assert.equal(f.badge.textContent,"Not paired");
  assert.equal(f.arm.hidden,true);
  assert.equal(f.refresh.hidden,true);
  assert.match(f.message.textContent,/HTTP 401.*Start pairing/);
}

// A permission dialog can outlive its tab. A late grant must release the track immediately.
for (const interrupt of ["hidden","pageHide"]) {
  const c=companion(), f=c.fields;
  await f.pair.onclick();
  c.setAction("wait-mic");
  const pending=f.arm.onclick();
  assert.equal(c.requested(),1);
  c[interrupt]();
  c.grant();
  await pending;
  assert.equal(c.track.stopped,true);
  assert.equal(f.record.hidden,true);
  assert.equal(f.badge.textContent,"Paired");
  assert.match(f.message.textContent,/setup interrupted/);
  assert.deepEqual(c.exchanges,["/pair","/task","/display"]);
  c.visible();
  c.setAction("ok");
  await f.arm.onclick();
  assert.equal(f.record.hidden,false);
  f.stop.onclick();
}

for (const [action,diagnosis] of [
  [{micError:"NotAllowedError"},/access denied/],
  [{micError:"NotFoundError"},/No microphone/],
  [{micError:"NotReadableError"},/Microphone unavailable/],
  ["resume-error",/Audio did not start/],
  ["no-worklet",/AudioWorklet is unavailable/],
  ["worklet-error",/AudioWorklet support/],
]) {
  const c=companion(), f=c.fields;
  await f.pair.onclick();
  c.setAction(action);
  await f.arm.onclick();
  assert.equal(f.arm.hidden,false);
  assert.equal(f.badge.textContent,"Paired");
  assert.equal(f.record.hidden,true);
  assert.match(f.message.textContent,diagnosis);
  assert.deepEqual(c.exchanges,["/pair","/task","/display"]);
  assert.equal(c.files.size,0);
}

{
  const c=companion({rate:96000});
  await c.fields.pair.onclick();
  await c.fields.arm.onclick();
  assert.match(c.fields.message.textContent,/44.1 or 48 kHz/);
  assert.equal(c.requested(),0);
}

{
  const c=companion({paired:false,rate:44100});
  assert.equal(c.fields.pair.hidden,true);
  assert.match(c.fields.prompt.textContent,/No invitation/);
  await c.record();
  assert.deepEqual(c.exchanges,[]);
  assert.equal(c.fields.upload.hidden,true);
  c.fields.discard.onclick();
  assert.equal(c.files.size,0);
}

{
  const c=companion();
  await c.fields.pair.onclick();
  assert.equal(c.fields.name.textContent,"Seat · Left");
  c.setAction("lost-ack");
  await c.record();
  assert.equal(c.exchanges.filter(x=>x==="/clock").length,5);
  const wav=c.files.get(c.fields.save.href);
  await c.fields.upload.onclick();
  assert.equal(c.uploads.length,2);
  assert.deepEqual(c.uploads[0],c.uploads[1]);
  assert.equal(c.uploads[0].processing,"off");
  assert.equal(c.uploads[0].times.length,5);
  assert.match(c.fields.message.textContent,/Delivered/);
  assert.equal(c.fields.upload.hidden,true);
  assert.equal(c.fields.save.hidden,false);
  assert.equal(c.files.get(c.fields.save.href),wav);
  await c.fields.upload.onclick();
  assert.equal(c.uploads.length,2);
  assert.equal(c.fields.discard.hidden,false);
  await c.fields.discard.onclick();
  assert.equal(c.files.size,0);
  assert.equal(c.exchanges.at(-1),"/display");
  assert.equal(c.fields.arm.hidden,false);
}

for (const [action,valid] of [["one-lost",4],["timeout",0]]) {
  const c=companion();
  await c.fields.pair.onclick();
  c.setAction(action);
  await c.record();
  assert.match(c.fields.timing.textContent,valid ? /4 of 5 HTTPS probes/ : /timing unavailable/);
  await c.fields.upload.onclick();
  assert.equal(c.uploads.length,1);
  assert.equal(c.uploads[0].times.length,valid);
  assert.match(c.fields.message.textContent,/Delivered/);
  assert.equal(c.files.size,1);
}

{
  const c=companion({fallback:true});
  c.task.mode="Roaming";
  await c.fields.pair.onclick();
  c.setAction("stale");
  await c.record(34);
  await c.fields.upload.onclick();
  assert.equal(c.uploads.length,1);
  assert.equal(c.uploads[0].processing,"unknown");
  assert.equal(c.files.size,1);
  assert.match(c.fields.message.textContent,/expired/);
  assert.equal(c.fields.upload.hidden,true);
  await c.fields.upload.onclick();
  assert.equal(c.uploads.length,1);
  await c.fields.discard.onclick();
  assert.equal(c.exchanges.at(-1),"/display");
}

// Whole-file level comparison is local only. Clipping and different setups suppress it.
{
  const c=companion({paired:false,rate:44100}), f=c.fields;
  await c.record();
  assert.match(f.quality.textContent,/Peak -18.1 dBFS · RMS -18.1 dBFS · 0 near full scale/);
  assert.equal(f.pin.hidden,false);
  f.pin.onclick();
  f.discard.onclick();
  assert.equal(c.files.size,0);
  assert.match(f.comparison.textContent,/Local Check/);
  await c.record(10,-0.0625);
  assert.match(f.comparison.textContent,/This take -6.0 dB/);
  f.discard.onclick();
  f.mode.value="Guided";
  f.mode.onchange();
  await c.record();
  assert.match(f.comparison.textContent,/withheld/);
  f.forget.onclick();
  assert.equal(f.reference.hidden,true);
  assert.equal(f.comparison.textContent,"");
  f.discard.onclick();
  for (const [value,warning] of [[0,/Very low/],[-1,/Clipping risk/]]) {
    await c.record(10,value);
    assert.match(f.advice.textContent,warning);
    assert.equal(f.pin.hidden,true);
    f.discard.onclick();
  }
  assert.deepEqual(c.exchanges,[]);
}
{
  const c=companion({fallback:true}), f=c.fields;
  await f.pair.onclick();
  await c.record();
  assert.match(f.advice.textContent,/processing is unknown/);
  assert.equal(f.pin.hidden,true);
}
for (const [scenario,quality] of [
  ["spike",/Clock overlap 4\/5/],["jump",/Clock disagreement/],["timeout",/Timing unavailable/]
]) {
  const c=companion(), f=c.fields;
  await f.pair.onclick();
  c.setAction(scenario);
  await f.arm.onclick();
  assert.match(f.linkQuality.textContent,quality);
  assert.equal(f.linkQuality.hidden,false);
  f.stop.onclick();
  assert.equal(c.uploads.length,0);
}
{
  const c=companion(), f=c.fields;
  await f.pair.onclick();
  await c.record();
  c.setAction("offline");
  await f.upload.onclick();
  assert.equal(c.uploads.length,3);
  assert.equal(f.upload.textContent,"Retry this take");
  c.network(false);
  assert.match(f.message.textContent,/Offline/);
  c.setAction("ok");
  c.network(true);
  assert.match(f.message.textContent,/Nothing sent automatically/);
  assert.equal(c.uploads.length,3);
  await f.upload.onclick();
  assert.equal(c.requested(),1);
  assert.equal(c.uploads.length,4);
  for(const request of c.uploads) assert.deepEqual(request,c.uploads[0]);
  assert.match(f.message.textContent,/Delivered/);
}

for (const reason of ["hidden","gap"]) {
  const c=companion({paired:false});
  await c.fields.arm.onclick();
  c.fields.record.onclick();
  c.block();
  if(reason==="hidden") c.hidden();
  else c.block(128);
  assert.equal(c.track.stopped,true);
  assert.equal(c.fields.save.hidden,true);
  assert.equal(c.uploads.length,0);
  assert.equal(c.files.size,0);
}
// A successful task request without a display receipt leaves capture disabled.
{
  const c=companion(), f=c.fields;
  const pending=f.pair.onclick();
  c.hidden();
  await pending;
  assert.deepEqual(c.exchanges,["/pair","/task"]);
  assert.match(f.message.textContent,/Display unconfirmed/);
  assert.equal(f.arm.hidden,true);
  assert.equal(c.requested(),0);
  c.visible();
  await f.refresh.onclick();
  assert.equal(c.exchanges.at(-1),"/display");
  assert.equal(c.requested(),0);
}
for (const failure of [{status:409},{network:true},{reply:{display:false}}]) {
  const c=companion(), f=c.fields;
  c.setAction({path:"/display", ...failure});
  await f.pair.onclick();
  assert.match(f.message.textContent,/Display unconfirmed/);
  assert.equal(f.arm.hidden,true);
  await f.arm.onclick();
  assert.equal(c.requested(),0);
  c.setAction("ok");
  await f.refresh.onclick();
  assert.match(f.message.textContent,/Display confirmed/);
  assert.equal(c.requested(),0);
  assert.deepEqual(c.exchanges,["/pair","/task","/display","/task","/display"]);
}

// Dedicated no-audio page, including a lost receipt and Wi-Fi recovery.
{
  const check=readFileSync(new URL("../adamcontroller/pairingpage.py", import.meta.url),"utf8");
  const fields={pair:{},status:{}}, events={}, calls=[];
  const location={hash:"#"+'a'.repeat(48),pathname:"/",protocol:"https:"};
  const receipt='c'.repeat(32);
  let fail="/task";
  const frame=vm.createContext({
    location, history:{replaceState(){location.hash="";}},window:{isSecureContext:true},
    AbortController, setTimeout, clearTimeout, performance, requestAnimationFrame: fn=>fn(),
    document:{hidden:false,getElementById:id=>fields[id]},
    addEventListener:(name,fn)=>{events[name]=fn;},
    async fetch(path,opts) {
      calls.push(path);
      if(path===fail)throw Error("offline");
      if(fail==="expired")return {ok:false,status:410};
      if(path==="/display") {
        assert.deepEqual(JSON.parse(opts.body),{receipt});
        assert.match(fields.status.textContent,/Before · Check · Desk · Left/);
      }
      const data={
        "/pair":{session:"b".repeat(48)},
        "/task":{task:{stage:"Before",mode:"Check",zone:"Desk",side:"Left"},receipt},
        "/display":{display:true},
      };
      return {ok:true,json:async()=>data[path]};
    },
  });
  vm.runInContext(check.match(/<script>([\s\S]+)<\/script>/)[1],frame);
  await fields.pair.onclick();
  assert.match(fields.status.textContent,/Selection unavailable/);
  fail="/display";
  await fields.pair.onclick();
  assert.match(fields.status.textContent,/Display unconfirmed/);
  fail="";
  await fields.pair.onclick();
  assert.match(fields.status.textContent,/Display confirmed/);
  assert.deepEqual(calls,["/pair","/task","/task","/display","/task","/display"]);
  fail="expired";
  await fields.pair.onclick();
  assert.match(fields.status.textContent,/expired/);
  assert.equal(fields.pair.disabled,true);
  location.hash="#"+'d'.repeat(48);
  events.hashchange();
  fail="";
  await fields.pair.onclick();
  assert.match(fields.status.textContent,/Display confirmed/);
}
console.log("Phone pages passed pairing, display receipts, interruption and recovery, synthetic audio and transfer checks.");
