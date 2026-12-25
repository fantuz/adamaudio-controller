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
#message{font-size:.94rem;margin:.85rem 0;overflow-wrap:anywhere}
#message:empty{display:none}
#message.warn{color:#ffc57a}
#steps{display:grid;grid-template-columns:repeat(4,1fr);gap:.35rem;margin:.75rem 0 1rem}
#steps span{font-size:.79rem;color:var(--sub);border-top:3px solid #435062;padding-top:.4rem}
#steps .current{color:var(--mint);border-color:currentColor;font-weight:700}
#route{color:var(--mint);font-weight:650}
#review{padding:.8rem;background:#11161c;border:1px solid #364353;border-radius:.65rem}
#quality{font-variant-numeric:tabular-nums}
#advice.warn{color:#ffc57a}
footer{padding:.5rem .2rem}
</style>
<header><span>ADAM Controller</span><span id="badge">On this phone</span></header>
<main>
<div class="eyebrow" id="stage">Room microphone</div>
<h1 id="name">Capture a measurement</h1>
<section id="link">
<p class="hint" id="prompt">Scan the QR code on your computer to pair, or save a recording locally.</p>
<button id="pair" class="primary" hidden>Pair with desktop</button>
<button id="standalone" hidden>Record locally instead</button>
<button id="back" hidden>Return to pairing</button>
<button id="refresh" hidden>Refresh measurement</button>
<label id="local" hidden>Local recording
<select id="mode"><option>Check</option><option>Guided</option><option>Roaming</option></select>
</label>
<noscript>Enable JavaScript to use the recorder.</noscript>
</section>
<p role="status" aria-live="polite" id="message"></p>
<section id="recorder" hidden>
<div id="steps" aria-hidden="true">
<span id="prepareStep">Prepare</span><span id="recordStep">Record</span>
<span id="reviewStep">Review</span><span id="finishStep">Finish</span>
</div>
<div class="row"><h2 id="step">1 · Check the mic</h2><span id="elapsed"></span></div>
<p class="hint" id="route"></p>
<p id="guide"></p>
<p class="hint" id="linkQuality" hidden></p>
<div id="inputMeter">
<meter id="level" min="-72" max="0" low="-60" high="-6" optimum="-24" value="-72"
 aria-label="Digital input peak in dBFS"></meter>
<div class="row hint"><span id="peak">Mic off</span><span id="rate"></span></div>
</div>
<div id="review" hidden>
<h2>Take quality</h2>
<p id="quality"></p><p id="advice"></p>
<small>Whole recording, including quiet time. Check acoustic markers and repeatability on the desktop.</small>
<button id="pin" hidden>Keep RMS reference</button>
</div>
<div id="reference" hidden>
<p id="comparison" role="status"></p>
<small>Level only, kept in this tab. Match the microphone, gain and placement manually.</small>
<button id="forget">Clear reference</button>
</div>
<progress id="progress" max="1" value="0" aria-label="Recording time" hidden></progress>
<button class="primary" id="arm" hidden>Enable microphone</button>
<button class="primary" id="record" hidden>Start recording</button>
<button class="stop" id="stop" hidden>Stop and discard</button>
<button class="primary" id="upload" hidden>Send to desktop</button>
<a id="save" download="room-microphone.wav" hidden>Save WAV on this phone</a>
<button id="discard" hidden>Discard and start over</button>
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
const credential = value => typeof value==='string' && /^[a-f0-9]{48}$/.test(value);
let invite = '', localOnly = true;
let key = '', task = null, ticket = '', state = 'idle', generation = 0;
let ctx, stream, node, source, timeout, capture, probes = [], processing = 'unknown';
let reading=null, reference=null;
const mode = () => task ? task.mode : el('mode').value;
const duration = () => mode()==='Roaming' ? 34 : 10;
const now = () => performance.now();
const sleep = ms => new Promise(resolve=>setTimeout(resolve,ms));

function message(text, warn=false) {
  el('message').textContent=text;
  el('message').classList.toggle('warn',warn);
}
function show(id, enabled) { el(id).hidden=!enabled; }
function canArm() {
  return state==='idle' && !document.hidden && (localOnly || !!(key && task && ticket));
}
function positionGuide() {
  if(!task) return 'Local WAV · '+mode();
  const route={
    Check:['Seat'],
    Guided:['Seat','20 cm left','20 cm right','20 cm forward','20 cm back'],
    Roaming:['Listening area','Room','Front left','Front right','Rear left','Rear right']
  }[task.mode];
  const index=route.indexOf(task.zone);
  if(index<0 || task.mode==='Check') return 'Check the desktop selection before recording.';
  return (task.mode==='Guided'?'Position ':'Area ')+(index+1)+' of '+route.length+
    ' · '+task.stage+' · '+task.side;
}
function compareLevel() {
  show('pin',state==='review' && !!reading && !reference);
  show('reference',!!reference && ['idle','review','delivered'].includes(state));
  if(!reference) {el('comparison').textContent='';return;}
  let text='Reference · '+reference.label+' · '+reference.db.toFixed(1)+' dBFS RMS';
  if(reading && reading!==reference && reading.profile===reference.profile) {
    const delta=reading.db-reference.db;
    text+=' · This take '+(delta>=0?'+':'')+delta.toFixed(1)+' dB';
  } else if((state==='review' || state==='delivered') && reading!==reference) {
    text+=' · Comparison withheld. Match the target, sample rate and input settings.';
  }
  el('comparison').textContent=text;
}
el('pin').onclick=()=>{
  if(state!=='review' || !reading || reference) return;
  reference=reading;
  compareLevel();
};
el('forget').onclick=()=>{reference=null;compareLevel();};
function render(next) {
  state=next;
  const idle=state==='idle', ready=state==='ready', recording=state==='recording', review=state==='review';
  const pairing=state==='pairing', loading=state==='loading', invited=!key && !localOnly;
  show('link',idle || pairing || loading);
  show('local',idle && localOnly);
  show('pair',idle && invited && !!invite);
  show('standalone',idle && invited);
  show('back',idle && localOnly && !!invite);
  show('refresh',idle && !!key);
  show('recorder',localOnly || !!task);
  show('arm',idle && (localOnly || !!task));
  show('record',ready);
  show('progress',recording);
  show('stop',ready || recording || state==='starting');
  const delivered=state==='delivered';
  const finishing=delivered || state==='sending';
  const step=finishing ? 3 : review ? 2 : ready || recording ? 1 : 0;
  ['prepareStep','recordStep','reviewStep','finishStep'].forEach((id,i)=>
    el(id).classList.toggle('current',i===step));
  el('route').textContent=positionGuide();
  show('review',review || finishing);
  compareLevel();
  show('inputMeter',!review && !finishing);
  show('linkQuality',!!key && (ready || recording || review || finishing));
  show('save',review || delivered);
  show('upload',review && !!key && !!capture && !capture.rejected);
  el('upload').textContent=capture?.retry ? 'Retry this take' : 'Send to desktop';
  show('discard',review || delivered);
  el('discard').textContent=delivered ? 'Clear WAV and continue' : 'Discard and start over';
  el('badge').textContent=key ? 'Paired' : pairing ? 'Pairing…' : invited ? 'Not paired' : 'On this phone';
  el('stage').textContent=task ? task.stage+' · '+task.mode : 'Room microphone';
  el('name').textContent=task ? task.zone+' · '+task.side : key ? 'Desktop measurement' :
    invited ? 'Connect to your desktop' : 'Local WAV recording';
  el('step').textContent=recording ? 'Recording' : ready ? '2 · Ready' :
    review ? '3 · Review' : delivered ? 'Delivered' : state==='sending' ? 'Sending…' :
    state==='starting' ? 'Preparing…' : '1 · Check the mic';
  el('guide').textContent=review || finishing
    ? 'Mic off. Keep gain, position and phone orientation unchanged for a repeat.'
    : mode()==='Roaming'
    ? 'Stay still through the first five seconds of the signal. Move slowly in this zone during steady noise. Keep recording through the last marker.'
    : mode()==='Guided' ? 'Hold still at ear height. Keep Left connected for the timing chirps. Complete both sides before moving.'
    : 'Hold still in a quiet room throughout the stepped level check.';
  el('elapsed').textContent=duration()+' s';
  el('prompt').textContent=pairing ? 'Contacting the desktop…' :
    loading ? 'Paired. Loading the measurement…' :
    task ? 'Check the heading against the desktop. Refresh after changing the measurement.' :
    key ? 'Refresh the measurement before enabling the microphone.' :
    invited && invite ? 'Pair first. You can enable the microphone after the measurement loads.' :
    invited ? 'Scan the current QR code in your browser to pair with the desktop.' :
    invite ? 'This recording stays on your phone. Return to pairing to send a new take to the desktop.' :
    'No invitation in this link. Scan the desktop QR code to pair, or save a local WAV here.';
}
function readInvite() {
  const fragment=location.hash.slice(1);
  if(!fragment) return;
  // A repeat scan may navigate the existing tab. Never replace a session or a recording.
  let cleared=false;
  try {history.replaceState(null,'',location.pathname); cleared=true;} catch {}
  if(state!=='idle' || key || capture) return;
  localOnly=false;
  invite=cleared && credential(fragment) ? fragment : '';
  render('idle');
  message(invite ? '' : 'Incomplete or invalid invitation. Open the full QR link in your browser.',!invite);
}
el('standalone').onclick=()=>{
  if(state!=='idle' || key) return;
  localOnly=true;
  message('');
  render('idle');
};
el('back').onclick=()=>{
  if(state!=='idle' || !localOnly || !invite) return;
  localOnly=false;
  message('');
  render('idle');
};
async function request(path, payload={}, token=key, meta=null) {
  const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),meta ? 20000 : path==='/clock' ? 1200 : 4500);
  try {
    const headers={Authorization:'Bearer '+token,'Content-Type':meta?'application/octet-stream':'application/json'};
    if(meta) headers['X-Capture']=JSON.stringify(meta);
    const response=await fetch(path,{method:'POST',headers,body:meta?payload:JSON.stringify(payload),
      signal:controller.signal,credentials:'omit',cache:'no-store',redirect:'error',
      mode:'same-origin',referrerPolicy:'same-origin'});
    if(!response.ok) throw Object.assign(new Error(),{status:response.status});
    const data=await response.json();
    if(controller.signal.aborted) throw new Error();
    return data;
  } catch(e) {
    // The timeout signal is authoritative even if the browser reports a generic load failure.
    if(controller.signal.aborted) throw Object.assign(new Error(),{name:'AbortError'});
    throw e;
  } finally {clearTimeout(timer);}
}
function linkError(error,pairing) {
  const status=error.status, step=pairing ? 'Pairing' : 'Measurement refresh';
  const restart='Choose Stop, then Start pairing on the desktop and scan the new code.';
  if(status===401 || status===410) {
    invite=key='';
    return step+' failed (HTTP '+status+'). This code or session is no longer valid. '+restart;
  }
  if(!pairing && status===409)
    return 'Measurement pending (HTTP 409). Check the selection or previous take on the desktop, then refresh.';
  if(status===403) return step+' blocked (HTTP 403). Open the QR link directly in your browser.';
  if(status===415) return step+' failed (HTTP 415). Check the desktop version and browser compatibility.';
  if(status) return step+' failed (HTTP '+status+'). Check pairing on the desktop.';
  const cause=error.name==='AbortError' ? ' timed out. Check Wi-Fi and the desktop pairing timer.' :
    error.name==='SyntaxError' ? ' received an invalid reply.' :
    ' received no HTTPS reply. Check Wi-Fi and certificate trust. Never bypass a certificate warning.';
  return step+cause+(pairing ? ' If the desktop already says Paired, restart pairing there.' :
    ' Choose Refresh measurement to try again.');
}
async function refresh() {
  if(!key || !['idle','pairing'].includes(state)) return;
  task=null; ticket='';
  message('');
  render('loading');
  let receipt;
  try {
    const data=await request('/task');
    const t=data?.task;
    if(!t || !['Check','Guided','Roaming'].includes(t.mode) || !['Left','Right'].includes(t.side) ||
       !['Before','After'].includes(t.stage) || typeof t.zone!=='string' || !t.zone.trim() ||
       typeof data.ticket!=='string' || !/^[a-f0-9]{32}$/.test(data.ticket) ||
       typeof data.receipt!=='string' || !/^[a-f0-9]{32}$/.test(data.receipt)) throw new SyntaxError();
    task=data.task; ticket=data.ticket;
    receipt=data.receipt;
    render('loading');
    // Allow a visible paint before acknowledging this specific selection.
    if(document.hidden) throw new Error();
    await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)));
    if(document.hidden) throw new Error();
    const ack=await request('/display',{receipt});
    if(ack?.display!==true) throw new SyntaxError();
    message('Display confirmed. Compare both screens before enabling the microphone.');
  } catch(e) {
    task=null; ticket='';
    message(receipt && ![401,410].includes(e.status) ?
      'Display unconfirmed. Check Wi-Fi, keep this page visible and tap Refresh measurement.' :
      linkError(e,false),true);
  }
  render('idle');
}
el('mode').onchange=()=>{if(localOnly && state==='idle') render('idle');};
el('refresh').onclick=refresh;
el('pair').onclick=async()=>{
  if(state!=='idle' || localOnly || !invite || key || document.hidden) return;
  if(location.protocol!=='https:' || !window.isSecureContext) {
    message('Pairing requires trusted HTTPS. Check the certificate or use the file workflow.',true);
    return;
  }
  render('pairing');
  message('');
  try {
    const reply=await request('/pair',{},invite);
    if(!credential(reply?.session)) throw new SyntaxError();
    key=reply.session;
    invite='';
  } catch(e) {
    message(linkError(e,true),true);
    render('idle');
    return;
  }
  return refresh();
};

function median(values) {
  const sorted=values.slice().sort((a,b)=>a-b), n=sorted.length;
  return (sorted[Math.floor((n-1)/2)]+sorted[Math.floor(n/2)])/2;
}
// Match phone._timing. The path estimate never shifts any audio samples.
function linkQuality(values) {
  if(!values.length) return 'Timing unavailable · use acoustic markers only.';
  const delays=values.map(v=>v.delay), center=median(delays);
  const mad=median(delays.map(d=>Math.abs(d-center)));
  const usable=values.filter(v=>v.delay<=center+Math.max(2,3*mad));
  const low=Math.max(...usable.map(v=>v.offset-v.delay/2));
  const high=Math.min(...usable.map(v=>v.offset+v.delay/2));
  const label='RTT median '+center.toFixed(1)+' ms · jitter '+mad.toFixed(1)+' ms · ';
  if(low>high+1) return label+'Clock disagreement. Offset withheld.';
  if(usable.length<3) return label+'Limited timing. Fewer than three usable probes.';
  return label+'Clock overlap '+usable.length+'/'+values.length+
    ' · desktop minus phone '+((low+high)/2).toFixed(1)+' ms (±'+
    Math.max(0.5,(high-low)/2).toFixed(1)+' ms path estimate).';
}
async function measureLink(epoch) {
  probes=[];
  if(!key) return;
  const paths=[];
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
    paths.push({delay:Math.max(0,delay),offset:((ping.receive-start)+(ping.send-end))/2});
  }
  el('linkQuality').textContent=linkQuality(paths);
  el('timing').textContent=(paths.length ? paths.length+' of 5 HTTPS probes · best round trip '+
    Math.min(...paths.map(v=>v.delay)).toFixed(1)+' ms.' : 'Network timing unavailable.')+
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
  if(!canArm()) return;
  const epoch=++generation;
  render('starting');
  message('Allow the microphone. Keep this tab open.');
  let failure='This browser cannot open the microphone. Use a browser with microphone and Web Audio support.';
  try {
    if(!window.isSecureContext) {
      cancel('The microphone requires trusted HTTPS. Check certificate trust before recording.');
      return;
    }
    if(!navigator.mediaDevices?.getUserMedia || typeof AudioContext!=='function') throw new Error();
    ctx=new AudioContext();
    const rate=ctx.sampleRate;
    if(![44100,48000].includes(rate)) {
      cancel('Unsupported sample rate. Use an input at 44.1 or 48 kHz.');
      return;
    }
    if(!ctx.audioWorklet || typeof AudioWorkletNode!=='function') {
      cancel('AudioWorklet is unavailable. Open this page in a compatible browser on trusted HTTPS.');
      return;
    }
    // Start both from this gesture. Handle early resume rejection while permission is pending.
    const resume=ctx.resume().then(()=>true,()=>false);
    let mic;
    try {
      mic=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,autoGainControl:false,
          noiseSuppression:false,echoCancellation:false},video:false});
    } catch(e) {
      if(epoch!==generation) return;
      if(['NotAllowedError','SecurityError'].includes(e.name))
        cancel('Microphone access denied. Allow microphone access for this site and try again.');
      else if(e.name==='NotFoundError') cancel('No microphone found. Check the input and try again.');
      else cancel('Microphone unavailable. Check the input, close other recording apps and try again.');
      return;
    }
    if(epoch!==generation) {mic.getTracks().forEach(t=>t.stop());return;}
    stream=mic;
    failure='Audio did not start. Keep this tab visible and tap Enable microphone again.';
    if(!await resume) throw new Error();
    if(epoch!==generation) return;
    const track=mic.getAudioTracks()[0];
    track.onended=()=>cancel('Input stopped. Check your microphone and try again.');
    const props=track.getSettings ? track.getSettings() : {};
    const flags=[props.autoGainControl,props.noiseSuppression,props.echoCancellation];
    processing=flags.some(x=>x===true)?'on':flags.every(x=>x===false)?'off':'unknown';
    el('settings').textContent=['Gain control','Noise suppression','Echo cancellation']
      .map((name,i)=>name+' '+(typeof flags[i]==='boolean'?(flags[i]?'on':'off'):'unknown')).join(' · ');
    failure='Could not load the audio recorder. Check AudioWorklet support in this browser.';
    const url=URL.createObjectURL(new Blob(['('+defineRecorder.toString()+')()'],{type:'text/javascript'}));
    try {await ctx.audioWorklet.addModule(url);} finally {URL.revokeObjectURL(url);}
    if(epoch!==generation) return;
    message('Checking the link…');
    await measureLink(epoch);
    if(epoch!==generation) return;
    failure='Audio interrupted. Check the microphone and keep this tab visible.';
    if(ctx.state!=='running') throw new Error();
    ctx.onstatechange=()=>{if(ctx && ctx.state!=='running') cancel('Audio interrupted. Please repeat.');};
    source=ctx.createMediaStreamSource(mic);
    node=new AudioWorkletNode(ctx,'room-recorder',{numberOfOutputs:0});
    const pcm=new ArrayBuffer(rate*duration()*2);
    const view=new DataView(pcm);
    let count=0, peak=0, energy=0, clipped=0;
    node.port.onmessage=e=>{
      if(epoch!==generation) return;
      const {x,active,done,gap}=e.data;
      if(gap) {cancel('A block of audio was lost. Please repeat.');return;}
      let level=0;
      for(const s of x) {
        level=Math.max(level,Math.abs(s));
        if(active) {
          if(!Number.isFinite(s) || count>=pcm.byteLength/2) {
            cancel('Invalid input data. Please repeat.'); return;
          }
          const value=Math.max(-32768,Math.min(32767,Math.round(s*32768)));
          view.setInt16(2*count++,value,true);
          energy+=(value/32768)**2;
          if(Math.abs(s)>=0.999) clipped++;
        }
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
        const dbfs=x=>x>0 ? (20*Math.log10(x)).toFixed(1)+' dBFS' : 'silent';
        el('quality').textContent='Peak '+dbfs(Math.min(1,peak))+' · RMS '+dbfs(Math.sqrt(energy/count))+
          ' · '+clipped+' near full scale · '+(rate/1000)+' kHz · processing '+processing;
        el('advice').textContent=clipped ? 'Clipping risk. Reduce the source level and repeat.' :
          peak<0.001 ? 'Very low input. Check the microphone and routing before repeating.' :
          processing!=='off' ? 'Speech processing is '+processing+'. Treat comparisons cautiously.' :
          'No clipping detected. Compare repeated takes before adjusting EQ.';
        el('advice').classList.toggle('warn',!!clipped || peak<0.001 || processing!=='off');
        reading=clipped || peak<0.001 || processing!=='off' ? null : {
          profile:JSON.stringify([localOnly, mode(),task?.zone,task?.side,rate,processing]),
          label:task ? [task.stage,task.mode,task.zone,task.side].join(' · ') : 'Local '+mode(),
          db:10*Math.log10(energy/count)
        };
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
    if(epoch===generation) cancel(failure);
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
  capture=reading=null;
  el('quality').textContent=el('advice').textContent=el('linkQuality').textContent='';
  render('idle');
}
el('discard').onclick=()=>{
  if(!['review','delivered'].includes(state)) return;
  const needsRefresh=state==='delivered' || !!capture?.rejected;
  discard();
  if(needsRefresh) return refresh();
  message('Take discarded.');
};
el('upload').onclick=async()=>{
  if(state!=='review' || !capture || !key || capture.rejected || document.hidden) return;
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
    capture.rejected=[401,403,409,410,415,422].includes(e.status);
    capture.retry=!capture.rejected;
    render('review');
    message(e.status===409?'Measurement changed or timing expired. Save a WAV or discard and refresh.':
      capture.rejected?'Upload rejected. Save the WAV before discarding and checking pairing.':
      'Delivery unconfirmed. Retry this same take or save a WAV.',true);
  }
};
function linkChanged(online) {
  if(state==='review' && key && capture && !capture.rejected)
    message(online ? 'Connection available. Send this same take when ready. Nothing sent automatically.' :
      'Offline. Keep this tab open to retry, or save the WAV now.',!online);
}
window.addEventListener('online',()=>linkChanged(true));
window.addEventListener('offline',()=>linkChanged(false));
function interruptMic() {
  if(state==='starting')
    cancel('Microphone setup interrupted. Keep this tab visible and tap Enable microphone again.');
  else if(state==='ready' || state==='recording')
    cancel('Recording stopped when the page was hidden. Please repeat.');
}
document.addEventListener('visibilitychange',()=>{if(document.hidden) interruptMic();});
window.addEventListener('pagehide',interruptMic);
window.addEventListener('hashchange',readInvite);
render('idle');
readInvite();
</script>
</html>""".encode("utf-8")
