import assert from 'node:assert/strict';
import { chromium } from 'playwright';
let input='';
for await(const chunk of process.stdin)input+=chunk;
const {port,password}=JSON.parse(input);
const base='https://127.0.0.1:'+port;
const browser=await chromium.launch();
try{
 for(const viewport of [{width:1280,height:800},{width:390,height:844}]){
  const denied=await browser.newContext({viewport,ignoreHTTPSErrors:false});
  const dp=await denied.newPage();
  // HTTP auth without credentials may return a 401 or a browser auth cancellation.
  // Require real 401 via the request context independently.
  const unauth=await denied.request.get(base+'/infra/operations.html');
  assert.equal(unauth.status(),401);
  const unauthJs=await denied.request.get(base+'/infra/operations-assistant.js');
  assert.equal(unauthJs.status(),401);
  await denied.close();
  const ctx=await browser.newContext({viewport,locale:'ko-KR',ignoreHTTPSErrors:false,httpCredentials:{username:'fixture',password,origin:base}});
  const p=await ctx.newPage(),errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  await ctx.route('**/*',route=>route.request().url().startsWith(base+'/')?route.continue():route.abort());
  const response=await p.goto(base+'/infra/operations.html');
  assert.equal(response.status(),200);
  const tls=await response.securityDetails();
  assert(tls&&['TLS 1.2','TLS 1.3'].includes(tls.protocol),JSON.stringify(tls));
  assert.match(await p.locator('#title').textContent(),/AI 운영 센터/);
  assert.match(await p.locator('#status').textContent(),/미등록/);
  await p.locator('#lang').click();
  assert.match(await p.locator('#title').textContent(),/AI Operations Center/);
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2));
  assert.deepEqual(errors,[]);
  await ctx.close();
  console.log('PASS: Chromium verified HTTPS, administrator access, language and responsive view',viewport.width);
 }
}finally{await browser.close()}
