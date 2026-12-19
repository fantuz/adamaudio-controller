"""A dedicated pairing test. This page has no recording or playback path."""

CHECK_PAGE = r"""<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Phone check · ADAM Controller</title>
<style>
body{margin:0;background:#101318;color:#f0f3f8;font:17px/1.5 system-ui}
main{max-width:28rem;margin:8vh auto;padding:1.4rem}
small{color:#6be6bc;letter-spacing:.09em;font-weight:700}h1{font-size:1.8rem}
p{overflow-wrap:anywhere}#status{padding:1rem;border:1px solid #435067;border-radius:12px}
button{width:100%;padding:1rem;color:#0f2822;background:#6be6bc;border:none;
border-radius:10px;font:inherit;font-weight:700}button:disabled{opacity:.6}
</style>
<main><small>ADAM CONTROLLER</small><h1>Check this connection</h1>
<p>Match the selection on the desktop. Microphone, playback and uploads are disabled.</p>
<p role="status" id="status">Checking invitation…</p>
<button id="pair" disabled>Pair with desktop</button></main>
<script>
const btn=document.getElementById('pair'), out=document.getElementById('status');
let invite='',key='',generation=0;
function init(){
  generation++; key=''; invite=location.hash.slice(1);
  history.replaceState(null,'',location.pathname);
  btn.disabled=!/^[a-f0-9]{48}$/.test(invite);
  btn.textContent='Pair with desktop';
  out.textContent=btn.disabled?'Scan a new code from the desktop.':'Ready to pair.';
}
async function post(path,token){
  const controller=new AbortController(), timer=setTimeout(()=>controller.abort(),6500);
  try{
    const r=await fetch(path,{method:'POST',cache:'no-store',signal:controller.signal,
      headers:{'Content-Type':'application/json','Authorization':'Bearer '+token},body:'{}'});
    if(!r.ok)throw Error('request');
    return await r.json();
  }finally{clearTimeout(timer);}
}
btn.onclick=async()=>{
  const turn=generation; btn.disabled=true; out.textContent='Connecting…';
  try{
    if(!key){
      const reply=await post('/pair',invite);
      if(turn!==generation)return;
      if(!/^[a-f0-9]{48}$/.test(reply.session))throw Error('session');
      key=reply.session; invite=''; btn.textContent='Check again';
    }
    const start=performance.now();
    const reply=await post('/task',key);
    if(turn!==generation)return;
    const t=reply.task;
    out.textContent='Paired · '+[t.stage,t.mode,t.zone,t.side].join(' · ')+' · '+
        Math.round(performance.now()-start)+' ms for this request';
  }catch{
    if(turn===generation)out.textContent=key?
      'Selection unavailable. Check Wi-Fi and try again or rescan a new invitation.':
      'Pairing failed. Check the desktop and start a new invitation.';
  }finally{if(turn===generation)btn.disabled=false;}
};
addEventListener('hashchange',init);init();
</script></html>""".encode("utf-8")
