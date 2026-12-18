"""Self-contained HTTPS companion. No external assets, trackers or persistent storage."""

PAGE = r"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#101318">
<title>Room microphone · ADAM Controller</title>
<style>
:root{color-scheme:dark;font:16px/1.42 system-ui,sans-serif;background:#101318;color:#edf2f9;
 --mint:#6be6bc;--sub:#b3bfd0;--panel:#1b2029}
*{box-sizing:border-box}
body{margin:auto;max-width:34rem;padding:1rem 1rem max(1rem,env(safe-area-inset-bottom))}
header,.row{display:flex;gap:.7rem;align-items:center;justify-content:space-between;flex-wrap:wrap}
header{font-size:.83rem;font-weight:650;color:var(--sub);margin-bottom:1rem}
#badge{display:inline-flex;align-items:center;gap:.35rem;color:var(--mint)}
#badge:before{content:'';background:currentColor;width:.5rem;height:.5rem;border-radius:50%}
h1,h2,p{margin:.35rem 0}
h1{font-size:1.65rem;letter-spacing:-.05rem;line-height:1.12;overflow-wrap:anywhere}
h2{font-size:1.05rem}
section{padding:1.12rem;border-radius:1rem;background:var(--panel);margin:.85rem 0;border:1px solid #303946}
small,.hint,summary,footer{font-size:.86rem;color:var(--sub)}
.eyebrow{color:var(--mint);font-size:.78rem;letter-spacing:.12em;text-transform:uppercase;font-weight:700}
button,select,a{display:block;text-align:center;width:100%;font:inherit;font-weight:650;border:1px solid #485465;
 border-radius:.7rem;padding:.82rem;background:#28323f;color:#edf2f9;margin-top:.65rem;text-decoration:none}
button.primary{background:var(--mint);color:#0c3128;border-color:transparent}
button.stop{color:#ffb3ba;border-color:#945461}
button:disabled{opacity:.5}
:focus-visible{outline:3px solid #a5d9ff;outline-offset:2px}
[hidden]{display:none!important}
meter,progress{accent-color:var(--mint);width:100%;display:block;height:1rem;margin:.85rem 0}
#elapsed{font-variant-numeric:tabular-nums;color:var(--mint);font-weight:650}
#message{font-size:.94rem;margin-top:.9rem}
#message.warn{color:#ffc57a}
footer{padding:.5rem .2rem}
</style>
<header><span>ADAM Controller</span><span id="badge">On this phone</span></header>
<main>
<div class="eyebrow" id="stage">Room microphone</div>
<h1 id="name">Capture a measurement</h1>
<section id="link">
<p class="hint" id="prompt">Scan the QR code on your computer to pair, or save a recording locally.</p>
<button id="pair" class="primary" hidden>Pair with desktop</button>
<button id="refresh" hidden>Refresh measurement</button>
<label id="local">Local recording
<select id="mode"><option>Check</option><option>Guided</option><option>Roaming</option></select>
</label>
</section>
<section>
<div class="row"><h2 id="step">1 · Check the mic</h2><span id="elapsed"></span></div>
<p id="guide"></p>
<meter id="level" min="-72" max="0" low="-60" high="-6" optimum="-24" value="-72"
 aria-label="Digital input peak in dBFS"></meter>
<div class="row hint"><span id="peak">Mic off</span><span id="rate"></span></div>
<progress id="progress" max="1" value="0" aria-label="Recording time" hidden></progress>
<button class="primary" id="arm">Enable microphone</button>
<button class="primary" id="record" hidden>Start recording</button>
<button class="stop" id="stop" hidden>Stop and discard</button>
<button class="primary" id="upload" hidden>Send to desktop</button>
<a id="save" download="room-microphone.wav" hidden>Save WAV on this phone</a>
<button id="discard" hidden>Discard and start over</button>
<p role="status" aria-live="polite" id="message"></p>
</section>
<details><summary>Timing and input settings</summary>
<p class="hint" id="settings">The browser will be asked to disable speech processing.</p>
<p class="hint" id="timing">Acoustic markers align the recording. Network times measure transfer conditions only.</p>
</details>
<footer>Keep the screen awake and this page visible. Nothing plays on your phone.
Only Send transfers audio to the paired desktop. Saved WAV files can contain nearby speech.</footer>
</main>
<script>
'use strict';
const el = id => document.getElementById(id);
let invite = location.hash.slice(1);
if (location.hash) history.replaceState(null, '', location.pathname);
let key = '', task = null, ticket = '', state = 'idle', generation = 0;
let ctx, stream, node, source, timeout, capture, probes = [], processing = 'unknown';
const mode = () => task ? task.mode : el('mode').value;
const duration = () => mode()==='Roaming' ? 34 : 10;
const now = () => performance.now();
const sleep = ms => new Promise(resolve=>setTimeout(resolve,ms));

function message(text, warn=false) {
  el('message').textContent=text;
  el('message').classList.toggle('warn',warn);
}
function show(id, enabled) { el(id).hidden=!enabled; }
function render(next) {
  state=next;
  const idle=state==='idle', ready=state==='ready', recording=state==='recording', review=state==='review';
  show('link',idle);
  show('local',!key);
  show('pair',!!invite && !key);
  show('refresh',!!key);
  show('arm',idle && (!key || !!task));
  show('record',ready);
  show('progress',recording);
  show('stop',ready || recording || state==='starting');
  const delivered=state==='delivered';
  show('save',review || delivered);
  show('upload',review && !!key);
  show('discard',review || delivered);
  el('discard').textContent=delivered ? 'Clear WAV and continue' : 'Discard and start over';
  el('badge').textContent=key ? 'Paired' : 'On this phone';
  el('stage').textContent=task ? task.stage+' · '+task.mode : 'Room microphone';
  el('name').textContent=task ? task.zone+' · '+task.side : 'Capture a measurement';
  el('step').textContent=recording ? 'Recording' : ready ? '2 · Ready' :
    review ? '3 · Review' : delivered ? 'Delivered' : state==='sending' ? 'Sending…' :
    state==='starting' ? 'Preparing…' : '1 · Check the mic';
  el('guide').textContent=mode()==='Roaming'
    ? 'Stay still through the first five seconds of the signal. Move slowly in this zone during steady noise. Keep recording through the last marker.'
    : mode()==='Guided' ? 'Hold still at ear height. Keep the phone in the same orientation for both speakers.'
    : 'Hold still in a quiet room throughout the stepped level check.';
  el('elapsed').textContent=duration()+' s';
  if(key) el('prompt').textContent='Confirm the desktop measurement matches the heading. Refresh after changing the selection.';
  else if(invite) el('prompt').textContent='Pair with the desktop that displayed this code. You can also save a local WAV without pairing.';
}
async function request(path, payload={}, token=key, meta=null) {
  const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),meta ? 20000 : path==='/clock' ? 1200 : 4500);
  try {
    const headers={Authorization:'Bearer '+token,'Content-Type':meta?'application/octet-stream':'application/json'};
    if(meta) headers['X-Capture']=JSON.stringify(meta);
    const response=await fetch(path,{method:'POST',headers,body:meta?payload:JSON.stringify(payload),
      signal:controller.signal,credentials:'omit',cache:'no-store',redirect:'error'});
    if(!response.ok) throw Object.assign(new Error(),{status:response.status});
    return await response.json();
  } finally {clearTimeout(timer);}
}
async function refresh() {
  render('waiting');
  task=null;
  try {
    const data=await request('/task');
    task=data.task; ticket=data.ticket;
    message('Start recording here first. Then start the desktop signal within five seconds.');
  } catch(e) {
    message(e.status===409?'Wait for the desktop to accept the previous take, then refresh.':
      'Cannot refresh. Check the desktop session or scan a new code.',true);
  }
  render('idle');
}
el('mode').onchange=()=>render('idle');
el('refresh').onclick=refresh;
el('pair').onclick=async()=>{
  render('waiting');
  try {
    key=(await request('/pair',{},invite)).session;
    invite='';
    await refresh();
  } catch(e) {
    render('idle');
    message('Pairing failed. Request a fresh QR code or save a local WAV.',true);
  }
};

async function measureLink(epoch) {
  probes=[];
  if(!key) return;
  const delays=[];
  for(let i=0;i<5;i++) {
    const start=now();
    let ping;
    try {ping=await request('/clock',{start});}
    catch(e) {
      if(epoch!==generation) return;
      continue;
    }
    const end=now();
    if(epoch!==generation) return;
    if(!ping || typeof ping.id!=='string' || probes.some(([id])=>id===ping.id) ||
       !Number.isFinite(ping.send) || !Number.isFinite(ping.receive) || ping.send<ping.receive) continue;
    const delay=end-start-(ping.send-ping.receive);
    if(delay < -1 || delay > 10000) continue;
    probes.push([ping.id,end]);
    delays.push(Math.max(0,delay));
  }
  el('timing').textContent=(delays.length ? delays.length+' of 5 HTTPS probes · best round trip '+
    Math.min(...delays).toFixed(1)+' ms.' : 'Network timing unavailable.')+
    ' Only the acoustic markers align the audio.';
}

// Pass mono samples to the page in blocks. Never route microphone audio to output.
function defineRecorder() {
  class Recorder extends AudioWorkletProcessor {
    constructor() {
      super();
      this.buf=new Float32Array(4096);
      this.index=0;
      this.port.onmessage=e=>{
        this.remaining=e.data;
        this.index=0;
        this.nextFrame=undefined;
      };
    }
    process(inputs) {
      const x=inputs[0][0];
      if(this.remaining && (!x || (this.nextFrame!==undefined && this.nextFrame!==currentFrame))) {
        this.port.postMessage({gap:true});
        return false;
      }
      if(!x) return true;
      this.nextFrame=currentFrame+x.length;
      for(let i=0;i<x.length;i++) {
        this.buf[this.index++]=x[i];
        const done=this.remaining && --this.remaining===0;
        if(this.index===this.buf.length || done) {
          this.port.postMessage({x:this.buf.slice(0,this.index),active:this.remaining>0||done,done});
          this.index=0;
          if(done) return false;
        }
      }
      return true;
    }
  }
  registerProcessor('room-recorder',Recorder);
}
function closeMic() {
  clearTimeout(timeout);
  if(node) {node.port.onmessage=null; node.disconnect();}
  if(source) source.disconnect();
  if(stream) stream.getTracks().forEach(t=>{t.onended=null;t.stop();});
  if(ctx) {ctx.onstatechange=null;ctx.close().catch(()=>{});}
  node=source=stream=ctx=null;
  el('peak').textContent='Mic off';
  el('level').value=-72;
}
function cancel(reason='Recording discarded.') {
  generation++;
  closeMic();
  render('idle');
  message(reason,true);
}
el('stop').onclick=()=>cancel();
el('arm').onclick=async()=>{
  const epoch=++generation;
  render('starting');
  message('Allow the microphone. Keep this tab open.');
  try {
    if(!window.isSecureContext || !navigator.mediaDevices) throw new Error();
    ctx=new AudioContext();
    const rate=ctx.sampleRate;
    if(![44100,48000].includes(rate) || !ctx.audioWorklet) throw new Error();
    const resume=ctx.resume();
    const input=navigator.mediaDevices.getUserMedia({audio:{channelCount:1,autoGainControl:false,
        noiseSuppression:false,echoCancellation:false},video:false});
    const mic=await input;
    if(epoch!==generation) {mic.getTracks().forEach(t=>t.stop());return;}
    stream=mic;
    await resume;
    if(epoch!==generation) return;
    const track=mic.getAudioTracks()[0];
    track.onended=()=>cancel('Input stopped. Check your microphone and try again.');
    const props=track.getSettings ? track.getSettings() : {};
    const flags=[props.autoGainControl,props.noiseSuppression,props.echoCancellation];
    processing=flags.some(x=>x===true)?'on':flags.every(x=>x===false)?'off':'unknown';
    el('settings').textContent=['Gain control','Noise suppression','Echo cancellation']
      .map((name,i)=>name+' '+(typeof flags[i]==='boolean'?(flags[i]?'on':'off'):'unknown')).join(' · ');
    const url=URL.createObjectURL(new Blob(['('+defineRecorder.toString()+')()'],{type:'text/javascript'}));
    try {await ctx.audioWorklet.addModule(url);} finally {URL.revokeObjectURL(url);}
    if(epoch!==generation) return;
    message('Checking the link…');
    await measureLink(epoch);
    if(epoch!==generation) return;
    if(ctx.state!=='running') throw new Error();
    ctx.onstatechange=()=>{if(ctx && ctx.state!=='running') cancel('Audio interrupted. Please repeat.');};
    source=ctx.createMediaStreamSource(mic);
    node=new AudioWorkletNode(ctx,'room-recorder',{numberOfOutputs:0});
    const pcm=new ArrayBuffer(rate*duration()*2);
    const view=new DataView(pcm);
    let count=0, peak=0;
    node.port.onmessage=e=>{
      if(epoch!==generation) return;
      const {x,active,done,gap}=e.data;
      if(gap) {cancel('A block of audio was lost. Please repeat.');return;}
      let level=0;
      for(const s of x) {
        level=Math.max(level,Math.abs(s));
        if(active) view.setInt16(2*count++,Math.max(-32768,Math.min(32767,Math.round(s*32768))),true);
      }
      const db=Math.max(-72,20*Math.log10(level));
      el('level').value=db;
      el('peak').textContent=db.toFixed(1)+' dBFS';
      if(active) {
        peak=Math.max(peak,level);
        el('progress').value=count/(rate*duration());
        el('elapsed').textContent=Math.ceil(duration()-count/rate)+' s';
      }
      if(done) {
        closeMic();
        if(count!==rate*duration()) {cancel('Capture incomplete. Please repeat.');return;}
        capture={pcm,rate,processing,ticket,times:probes};
        el('save').href=URL.createObjectURL(wav(pcm,rate));
        render('review');
        message(peak>=0.999?'Input clipped. Lower the source level and repeat.':
          'Mic off. '+(key?'Send this take for analysis, or save a WAV.':'Save the WAV and import it on the desktop.'),peak>=0.999);
      }
    };
    source.connect(node);
    el('rate').textContent=(rate/1000)+' kHz · processing '+processing;
    render('ready');
    timeout=setTimeout(()=>cancel('Mic timed out. Enable it again.'),30000);
    const warning=key && probes.length<5 ? (probes.length?'Network timing incomplete. ':'Network timing unavailable. ') : '';
    message(warning+'Processing '+processing+'. Start recording, then start the desktop signal within five seconds.',
      !!warning || processing!=='off');
  } catch(e) {
    if(epoch===generation) cancel('Check microphone permission, trusted HTTPS, 44.1 or 48 kHz audio, and AudioWorklet support.');
  }
};
el('record').onclick=()=>{
  if(state!=='ready') return;
  clearTimeout(timeout);
  render('recording');
  el('progress').value=0;
  node.port.postMessage(ctx.sampleRate*duration());
  timeout=setTimeout(()=>cancel('Audio stalled. Please repeat.'),(duration()+4)*1000);
  message('Start the desktop signal now. Keep the phone awake.');
};
function wav(pcm,rate) {
  const header=new ArrayBuffer(44), view=new DataView(header);
  for(const [pos,text] of [[0,'RIFF'],[8,'WAVEfmt '],[36,'data']])
    for(let i=0;i<text.length;i++) view.setUint8(pos+i,text.charCodeAt(i));
  for(const [pos,n] of [[4,36+pcm.byteLength],[16,16],[24,rate],[28,rate*2],[40,pcm.byteLength]])
    view.setUint32(pos,n,true);
  for(const [pos,n] of [[20,1],[22,1],[32,2],[34,16]]) view.setUint16(pos,n,true);
  return new Blob([header,pcm],{type:'audio/wav'});
}
function discard() {
  URL.revokeObjectURL(el('save').href);
  el('save').removeAttribute('href');
  capture=null;
  render('idle');
}
el('discard').onclick=()=>{
  const delivered=state==='delivered';
  discard();
  if(delivered) return refresh();
  message('Take discarded.');
};
el('upload').onclick=async()=>{
  if(state!=='review' || !capture || !key) return;
  render('sending');
  try {
    const {pcm,rate,ticket,times,processing}=capture;
    const bytes=await crypto.subtle.digest('SHA-256',pcm);
    const sha256=Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,'0')).join('');
    for(let i=0;i<3;i++) {
      try {
        message('Sending take · attempt '+(i+1)+' of 3');
        const ack=await request('/take',pcm,key,{ticket,rate,times,processing,sha256});
        if(ack.accepted!==ticket) throw new Error();
        break;
      } catch(e) {
        if(i===2 || (e.status && e.status<500)) throw e;
        await sleep(500*(i+1));
      }
    }
    capture=null;
    render('delivered');
    message('Delivered. Check the desktop analysis. Save the WAV if needed before clearing it.');
  } catch(e) {
    render('review');
    message(e.status===409?'Measurement changed or timing expired. Save a WAV or repeat with the current task.':
      'Delivery unconfirmed. Retry this same take or save a WAV.',true);
  }
};
document.addEventListener('visibilitychange',()=>{
  if(document.hidden && ['ready','starting','recording'].includes(state))
    cancel('Recording stopped when the page was hidden. Please repeat.');
});
window.addEventListener('pagehide',()=>{generation++;closeMic();});
render('idle');
</script>
</html>""".encode("utf-8")
