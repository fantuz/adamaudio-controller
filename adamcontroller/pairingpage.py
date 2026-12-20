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
async function post(path,token,data={}){
  const controller=new AbortController(), timer=setTimeout(()=>controller.abort(),6500);
  try{
    const r=await fetch(path,{method:'POST',cache:'no-store',signal:controller.signal,
      credentials:'omit',mode:'same-origin',redirect:'error',referrerPolicy:'same-origin',
      headers:{'Content-Type':'application/json','Authorization':'Bearer '+token},body:JSON.stringify(data)});
    if(!r.ok)throw Object.assign(Error('request'),{status:r.status});
    return await r.json();
  }finally{clearTimeout(timer);}
}
btn.onclick=async()=>{
  if(btn.disabled || document.hidden)return;
  if(location.protocol!=='https:' || !window.isSecureContext){
    out.textContent='Pairing requires trusted HTTPS. Check certificate trust first.';return;
  }
  let displayed=false;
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
    if(!/^[a-f0-9]{32}$/.test(reply.receipt) || !t || !t.stage || !t.mode || !t.zone || !t.side)
      throw Error('selection');
    out.textContent='Paired · '+[t.stage,t.mode,t.zone,t.side].join(' · ')+' · '+
        Math.round(performance.now()-start)+' ms for this request';
    displayed=true;
    if(document.hidden)throw Error('hidden');
    await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)));
    if(turn!==generation)return;
    if(document.hidden)throw Error('hidden');
    const ack=await post('/display',key,{receipt:reply.receipt});
    if(turn!==generation)return;
    if(ack?.display!==true)throw Error('receipt');
    out.textContent+=' · Display confirmed';
  }catch(error){
    if(turn!==generation)return;
    if(error.status===401 || error.status===410){
      key=invite=''; out.textContent='Invitation or session expired. Scan a new code.';return;
    }
    out.textContent=displayed?'Display unconfirmed. Keep this page visible, check Wi-Fi and tap Check again.':key?
      'Selection unavailable. Check Wi-Fi and try again or rescan a new invitation.':
      'Pairing failed. Check the desktop and start a new invitation.';
  }finally{if(turn===generation)btn.disabled=!key&&!invite;}
};
addEventListener('hashchange',init);init();
</script></html>""".encode("utf-8")
