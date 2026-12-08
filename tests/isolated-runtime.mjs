import assert from 'node:assert/strict';
import {chromium} from 'playwright';
import {createServer} from 'node:http';
import {readFile} from 'node:fs/promises';
const script=await readFile('security/runtime-lab/isolation.mjs');
const fixture=await readFile('security/runtime-lab/fixture.html');
const permissions='camera=(), microphone=(), geolocation=(), payment=(), usb=(), fullscreen=(), clipboard-read=(), clipboard-write=(), display-capture=()';
const common={'Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff','Cache-Control':'no-store','Permissions-Policy':permissions};
let parentOrigin,runtimeOrigin,probe=0;
function respond(res,status,type,body,csp){res.writeHead(status,{...common,'Content-Type':type,'Content-Security-Policy':csp});res.end(body)}
const runtime=createServer((req,res)=>{
  const csp="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; media-src data: blob:; connect-src 'none'; worker-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; sandbox allow-scripts; frame-ancestors "+parentOrigin;
  if(req.method==='GET'&&req.url==='/fixture.html')return respond(res,200,'text/html; charset=utf-8',fixture,csp);
  if(req.method==='GET'&&req.url==='/next.html')return respond(res,200,'text/html; charset=utf-8','<p>Navigation fixture</p>',csp);
  probe++;respond(res,404,'text/plain','not found',csp);
});
const parentServer=createServer((req,res)=>{
  const csp="default-src 'none'; script-src 'self'; frame-src "+runtimeOrigin+"; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'";
  if(req.method==='GET'&&req.url==='/')return respond(res,200,'text/html; charset=utf-8','<!doctype html><html><title>Isolation host</title><div id="host"></div><script type="module" src="/host.mjs"></script></html>',csp);
  if(req.method==='GET'&&req.url==='/isolation.mjs')return respond(res,200,'application/javascript',script,csp);
  if(req.method==='GET'&&req.url==='/host.mjs')return respond(res,200,'application/javascript',"import {startRuntime} from '/isolation.mjs'; localStorage.setItem('synthetic-platform-token','fixture-only'); window.startLab=()=>{window.lab?.stop();window.lab=startRuntime(document.querySelector('#host'),"+JSON.stringify(runtimeOrigin)+")};window.startLab();",csp);
  if(req.url==='/favicon.ico')return respond(res,204,'text/plain','',csp);
  probe++;respond(res,404,'text/plain','not found',csp);
});
await new Promise(ok=>runtime.listen(0,'127.0.0.1',ok));
await new Promise(ok=>parentServer.listen(0,'127.0.0.1',ok));
parentOrigin='http://127.0.0.1:'+parentServer.address().port;
runtimeOrigin='http://127.0.0.1:'+runtime.address().port;
let browser;
try{
  browser=await chromium.launch({headless:true});
  for(const [name,viewport] of [['desktop',{width:1280,height:720}],['mobile',{width:390,height:844}]]){
    const ctx=await browser.newContext({viewport,serviceWorkers:'block',acceptDownloads:false});
    // Extra CI-only network interception. Do not confuse with deployed browser egress control.
    let unexpected=0;
    await ctx.route('**/*',route=>{const u=new URL(route.request().url());if([parentOrigin,runtimeOrigin].includes(u.origin))return route.continue();unexpected++;return route.abort()});
    const page=await ctx.newPage();
    await page.goto(parentOrigin+'/');
    const snap=()=>page.evaluate(()=>window.lab.snapshot());
    // Poll through direct browser protocol evaluation; never relax script-src for test helpers.
    const wait=async(predicate)=>{const until=Date.now()+12000;while(Date.now()<until){const value=await page.evaluate(()=>window.lab?.snapshot()||null);if(value&&predicate(value))return;await new Promise(r=>setTimeout(r,40));}throw Error('Runtime condition timeout: '+JSON.stringify(await snap()));};
    const ready=()=>wait(s=>s.state==='ready');
    const getFrame=()=>page.frames().find(f=>f.url()===runtimeOrigin+'/fixture.html');
    await ready();
    const frame=getFrame();assert(frame);
    assert.equal(await page.locator('iframe').getAttribute('sandbox'),'allow-scripts');
    assert.equal(await page.locator('iframe').getAttribute('referrerpolicy'),'no-referrer');
    assert.equal(await page.locator('iframe').getAttribute('src'),runtimeOrigin+'/fixture.html');
    const boundary=await frame.evaluate(()=>{
      const blocked=f=>{try{f();return false}catch{return true}};
      return {opaque:self.origin==='null',parent:blocked(()=>parent.document.body),storage:blocked(()=>localStorage.getItem('synthetic-platform-token')),cookies:blocked(()=>document.cookie),popup:window.open('about:blank')===null,referrer:document.referrer,geo:document.featurePolicy?.allowsFeature('geolocation'),camera:document.featurePolicy?.allowsFeature('camera'),mic:document.featurePolicy?.allowsFeature('microphone')};
    });
    assert.deepEqual(boundary,{opaque:true,parent:true,storage:true,cookies:true,popup:true,referrer:'',geo:false,camera:false,mic:false});
    console.log('PASS:',name,'opaque origin, parent/storage/cookie/popup and permissions isolation');
    const violations=await frame.evaluate(async(origin)=>{
      const seen=new Set();document.addEventListener('securitypolicyviolation',e=>seen.add(e.effectiveDirective));
      try{await fetch(origin+'/probe')}catch{}
      const img=document.createElement('img');img.src=origin+'/probe';document.body.append(img);
      const form=document.createElement('form');form.action=origin+'/probe';form.method='POST';document.body.append(form);form.submit();
      try{top.location=origin+'/probe'}catch{}
      try{new Worker(URL.createObjectURL(new Blob(['0'],{type:'application/javascript'})))}catch{}
      await new Promise(r=>setTimeout(r,250));
      return [...seen];
    },parentOrigin);
    assert(violations.includes('connect-src'),violations);assert(violations.includes('img-src'),violations);assert(violations.includes('worker-src'),violations);
    assert.equal(page.url(),parentOrigin+'/');assert.equal(probe,0);assert.equal(ctx.pages().length,1);
    console.log('PASS:',name,'CSP fetch/image/worker restrictions, form/top-navigation/popup and no sink requests');
    // Ignore arbitrary messages not sent by this iframe, reject wrong token/shape/sequence.
    await page.evaluate(()=>window.dispatchEvent(new MessageEvent('message',{origin:'null',data:{v:1,event:'input',nonce:'fake',seq:2}})));
    await frame.evaluate(()=>{fixtureRaw({nonce:'wrong'});fixtureRaw({extra:'not allowed'});fixtureRaw({seq:99});fixtureRaw({event:'publish'});});
    await wait(s=>s.rejected===4);
    assert.equal((await snap()).inputs,0);
    await frame.locator('#input').click();await frame.locator('#complete').click();
    await wait(s=>s.completed);
    const result=await snap();assert.equal(result.inputs,1);assert.equal(result.accepted,3);assert.equal(result.officialEligible,false);
    console.log('PASS:',name,'source, nonce, strict schema, sequence and observation-only');
    await frame.evaluate(()=>{for(let i=0;i<40;i++)fixtureSend('input')});
    await wait(s=>s.state==='closed');
    assert.equal((await snap()).reason,'message-limit');assert.equal(await page.locator('iframe').count(),0);
    console.log('PASS:',name,'message flood closes session');
    await page.evaluate(()=>startLab());await ready();
    await getFrame().evaluate(()=>location.href='/next.html');
    await wait(s=>s.state==='closed');
    assert.equal((await snap()).reason,'frame-navigation');
    assert.equal(await page.locator('iframe').count(),0);
    assert.equal(unexpected,0);
    console.log('PASS:',name,'frame self-navigation retires session after load; no re-handshake');
    await ctx.close();
  }
  console.log('PASS: isolated browser fixture only; no production launch authority');
}finally{if(browser)await browser.close();runtime.close();parentServer.close();}
