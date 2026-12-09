import assert from 'node:assert/strict';
import {chromium} from 'playwright';
let input='';for await(const c of process.stdin)input+=c;
const {port,password}=JSON.parse(input),base='https://127.0.0.1:'+port;
const browser=await chromium.launch();
try{
 for(const viewport of [{width:1280,height:800},{width:390,height:844}]){
  const ctx=await browser.newContext({viewport,locale:'en-US',ignoreHTTPSErrors:false,httpCredentials:{username:'fixture',password,origin:base}});
  const p=await ctx.newPage(),errors=[];p.on('pageerror',e=>errors.push(e.message));
  let requests=0;p.on('request',r=>{if(r.url().endsWith('/private/operations-report.json'))requests++});
  await p.goto(base+'/infra/operations.html');
  assert.equal(await p.locator('#autoPanel').count(),0);assert.equal(requests,0);
  await p.goto(base+'/infra/operations-auto.html');
  await p.locator('#autoStatus').filter({hasText:'Sanitized report received'}).waitFor();
  assert.match(await p.locator('#metrics').textContent(),/1 \/ 5/);
  const sample=await (await ctx.request.get(base+'/private/operations-report.json')).json();
  assert.equal(sample.production_access,false);
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2));
  if(viewport.width===1280){
   const before=requests;
   await p.waitForResponse(r=>r.url().endsWith('/private/operations-report.json')&&r.status()===200,{timeout:40000});
   assert(requests>before);
  }
  let mode='invalid';
  const route=async r=>{
   if(mode==='invalid')return r.fulfill({status:200,contentType:'application/json',body:JSON.stringify({...sample,secret:'DO-NOT-RENDER'})});
   if(mode==='stale')return r.fulfill({status:200,contentType:'application/json',body:JSON.stringify({...sample,captured_at:'2020-01-01T00:00:00Z',infrastructure:null,backup:null,mcp:null})});
   if(mode==='large')return r.fulfill({status:200,contentType:'application/json',body:' '.repeat(16385)});
   return r.fulfill({status:503,contentType:'text/plain',body:'Unavailable'});
  };
  await p.route('**/private/operations-report.json',route);
  for(const next of ['invalid','stale','large','failure']){
   mode=next;
   await p.locator('#autoRefresh').click();
   await p.locator('#autoStatus').filter({hasText:next==='stale'?'Expired report':'Refresh failed'}).waitFor();
   assert(!(await p.locator('#metrics').textContent()).includes('1 / 5'));
   assert(!(await p.locator('body').textContent()).includes('DO-NOT-RENDER'));
  }
  await p.unroute('**/private/operations-report.json',route);
  await p.locator('#autoRefresh').click();
  await p.locator('#autoStatus').filter({hasText:'Sanitized report received'}).waitFor();
  assert.match(await p.locator('#metrics').textContent(),/1 \/ 5/);
  await p.locator('#autoToggle').click();
  assert.match(await p.locator('#autoStatus').textContent(),/paused/);
  assert(!(await p.locator('#metrics').textContent()).includes('1 / 5'));
  await p.locator('#autoToggle').click();
  await p.locator('#autoStatus').filter({hasText:'Sanitized report received'}).waitFor();
  assert.deepEqual(errors,[]);
  await ctx.close();
  console.log('PASS: authenticated report refresh, offline no-fetch, failure/expiry/size rejection, pause/resume',viewport.width);
 }
}finally{await browser.close()}
