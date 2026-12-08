// Offline browser isolation pilot: reviewed fixture only, no user submissions.
const TYPES = new Set(['ready','input','complete']);
const KEYS = ['event','nonce','seq','v'];
const DENY = ['camera','microphone','geolocation','payment','usb','fullscreen','clipboard-read','clipboard-write','display-capture'];
const MAX_PER_SECOND=32,MAX_MESSAGES=200;
export function startRuntime(host,origin) {
  const url=new URL(origin);
  if (url.protocol!=='http:' || !['127.0.0.1','localhost'].includes(url.hostname) || !url.port || url.origin!==origin || url.origin===location.origin)
    throw new Error('Separate reviewed loopback runtime origin required');
  const frame=document.createElement('iframe');
  frame.title='Isolated first-party runtime fixture';
  frame.setAttribute('sandbox','allow-scripts');
  frame.setAttribute('allow',DENY.map(x=>x+" 'none'").join('; '));
  frame.referrerPolicy='no-referrer';
  frame.src=origin+'/fixture.html';
  const nonce=Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('');
  let state='loading',loads=0,seq=0,accepted=0,inputs=0,completed=false,rejected=0;
  let recent=[],count=0,reason='',readyTimer,sessionTimer;
  const snapshot=()=>({state,reason,accepted,rejected,inputs,completed,officialEligible:false,scope:'untrusted observation only'});
  function stop(why='closed'){
    if(state==='closed')return;
    state='closed';reason=why;
    clearTimeout(readyTimer);clearTimeout(sessionTimer);
    window.removeEventListener('message',receive);
    frame.removeEventListener('load',loaded);
    frame.remove();
  }
  function loaded(){
    if(++loads!==1){stop('frame-navigation');return}
    frame.contentWindow.postMessage({v:1,event:'init',nonce},'*'); // Opaque origin; no account/session secret.
  }
  function receive(e){
    if(state==='closed'||e.source!==frame.contentWindow||e.origin!=='null')return;
    const now=performance.now();recent=recent.filter(t=>now-t<1000);recent.push(now);
    if(++count>MAX_MESSAGES||recent.length>MAX_PER_SECOND){stop('message-limit');return}
    const d=e.data;
    if(!d||typeof d!=='object'||Array.isArray(d)||e.ports.length!==0||Object.keys(d).length!==4||KEYS.some(k=>!Object.hasOwn(d,k))||d.v!==1||d.nonce!==nonce||typeof d.event!=='string'||!TYPES.has(d.event)||!Number.isSafeInteger(d.seq)||d.seq!==seq+1){rejected++;return}
    if((state==='loading'&&d.event!=='ready')||(state==='ready'&&d.event==='ready')){rejected++;return}
    seq=d.seq;accepted++;
    if(d.event==='ready'){state='ready';clearTimeout(readyTimer)}
    else if(d.event==='input')inputs=Math.min(100000,inputs+1);
    else if(d.event==='complete')completed=true;
    // No platform authentication, RPC, score, rewards, or navigation authority.
  }
  window.addEventListener('message',receive);
  frame.addEventListener('load',loaded);
  readyTimer=setTimeout(()=>stop('ready-timeout'),10000);
  sessionTimer=setTimeout(()=>stop('session-timeout'),30*60*1000);
  host.replaceChildren(frame);
  return Object.freeze({snapshot,stop});
}
