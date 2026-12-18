// Run with node tests/phone_browser.mjs. No sockets, external packages or real audio devices.
import assert from "node:assert/strict";
import { webcrypto } from "node:crypto";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const source = readFileSync(new URL("../adamcontroller/phonepage.py", import.meta.url), "utf8");
const page = source.match(/PAGE = r"""([\s\S]+?)"""\.encode\("utf-8"\)/)[1];
const script = page.match(/<script>([\s\S]+)<\/script>/)[1];

function companion({ paired = true, rate = 48000, fallback = false } = {}) {
  const fields = Object.fromEntries([...page.matchAll(/id="([^"]+)"/g)].map(([, name]) =>
    [name, { classList: { toggle() {} }, removeAttribute(key) { delete this[key]; } }]));
  const files = new Map();
  const events = {};
  const exchanges = [];
  const uploads = [];
  const invite = "a".repeat(48);
  const session = "b".repeat(48);
  const location = { hash: paired ? "#" + invite : "", pathname: "/" };
  const track = {
    getSettings: () => fallback ? {} :
      { autoGainControl: false, noiseSuppression: false, echoCancellation: false },
    stop() { track.stopped = true; },
  };
  const task = { mode:"Guided", stage:"Before", zone:"Seat", side:"Left" };
  let processor, requested = 0, t = 100, id = 0, action = "ok";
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
        this.audioWorklet = {
          async addModule(url) { vm.runInContext(await files.get(url).text(), worklet); },
        };
      }
      async resume() {}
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
      return { getAudioTracks: () => [track], getTracks: () => [track] };
    } } },
    window: { isSecureContext: true, addEventListener: (name, fn) => { events[name] = fn; } },
    document: {
      hidden: false, getElementById: name => fields[name],
      addEventListener: (name,fn) => { events[name] = fn; },
    },
    performance: {now: () => t += 8},
    Blob, AbortController, crypto: webcrypto,
    URL: {
      createObjectURL: content => {
        const url = "blob:local-" + (++id);
        files.set(url,content);
        return url;
      },
      revokeObjectURL: url => files.delete(url),
    },
    setTimeout(fn, wait) { if (wait <= 1000) fn(); },
    clearTimeout() {},
    async fetch(path, options) {
      exchanges.push(path);
      assert.equal(options.method, "POST");
      assert.equal(options.credentials, "omit");
      assert.equal(options.headers.Authorization, "Bearer " + (path === "/pair" ? invite : session));
      const success = value => ({ok:true, json: async()=>value});
      switch (path) {
        case "/pair": return success({session});
        case "/task": return success({task, ticket:"c".repeat(32)});
        case "/clock": {
          if (action==="timeout" || (action==="one-lost" && exchanges.filter(x=>x==="/clock").length===2))
            throw Object.assign(new Error("Probe timeout"),{name:"AbortError"});
          const start = JSON.parse(options.body).start;
          return success({id:String(start),receive:start+202,send:start+203});
        }
        case "/take": {
          const meta = JSON.parse(options.headers["X-Capture"]);
          const hash = await webcrypto.subtle.digest("SHA-256", options.body);
          assert.equal(meta.sha256, Buffer.from(hash).toString("hex"));
          uploads.push(meta);
          if (action === "lost-ack" && uploads.length === 1) throw new Error("Disconnected");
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
    setAction(next) { action = next; },
    hidden() { browser.document.hidden = true; events.visibilitychange(); },
    block(skip = 0) {
      worklet.currentFrame += skip;
      const keep = processor.process([[new Float32Array(128).fill(-0.125)]]);
      worklet.currentFrame += 128;
      return keep;
    },
    async record(seconds=10) {
      await fields.arm.onclick();
      assert.equal(fields.record.hidden,false, fields.message.textContent);
      if (action==="timeout" || action==="one-lost") {
        assert.match(fields.message.textContent,/Network timing (incomplete|unavailable)/);
        assert.doesNotMatch(fields.message.textContent,/permission/);
      }
      fields.record.onclick();
      for (let i=0;i<Math.ceil(seconds*rate/128);i++) this.block();
      assert.equal(track.stopped,true);
      assert.equal(fields.save.hidden,false);
      assert.equal(uploads.length,0);
      const audio=Buffer.from(await files.get(fields.save.href).arrayBuffer());
      assert.equal(audio.length,44+seconds*rate*2);
      assert.equal(audio.readUInt32LE(24),rate);
      assert.equal(audio.readUInt16LE(22),1);
      assert.equal(audio.readUInt16LE(34),16);
      assert.equal(audio.readUInt32LE(40),audio.length-44);
      assert.equal(audio.readInt16LE(44),-4096);
    },
  };
}

{
  const c=companion({paired:false,rate:44100});
  assert.equal(c.fields.pair.hidden,true);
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
  assert.equal(c.exchanges.at(-1),"/task");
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
console.log("Phone page passed with synthetic audio, pairing, partial and absent timing, retry, ACK retention, stale, WAV, tab and dropout checks.");
