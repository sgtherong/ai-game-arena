import assert from 'node:assert/strict';
import {chromium} from 'playwright';
import {createServer} from 'node:http';
import {readFile} from 'node:fs/promises';
import {resolve,extname} from 'node:path';
const root=process.cwd();
const mime={'.html':'text/html; charset=utf-8','.js':'application/javascript','.css':'text/css','.svg':'image/svg+xml'};
const server=createServer(async(req,res)=>{
 try{
  let u=new URL(req.url,'http://localhost'), f=resolve(root,'.'+u.pathname+(u.pathname.endsWith('/')?'index.html':''));
  if(!f.startsWith(root+'/'))throw Error('outside root');
  let data=await readFile(f);res.writeHead(200,{'content-type':mime[extname(f)]||'text/plain','Content-Security-Policy':"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'none'; frame-src 'self' blob:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"});res.end(data);
 }catch{res.writeHead(404);res.end();}
});
await new Promise(ok=>server.listen(0,'127.0.0.1',ok));
const base='http://127.0.0.1:'+server.address().port;
const browser=await chromium.launch();
try{
 const page=await browser.newPage({viewport:{width:1280,height:900}});
 const errors=[],outbound=[];
 page.on('pageerror',e=>errors.push(e.message));
 page.on('request',r=>{if(!r.url().startsWith(base+'/'))outbound.push(r.url());});
 await page.route('**/*',route=>route.request().url().startsWith(base+'/')?route.continue():route.abort());
 await page.goto(base+'/policies/center.html');
 await page.getByRole('heading',{name:'Policy Center',exact:true}).waitFor();
 assert.equal(await page.locator('#policies button').count(),8);
 const data=await page.evaluate(()=>window.AGN_POLICY_CATALOG);
 assert.equal(new Set(data.map(d=>d.id)).size,8);
 for(const d of data){
  assert.equal(d.status,'draft');assert.equal(d.effective,null);
  assert.equal(d.title.length,2);assert(d.title.every(x=>x.length>0));
  assert.equal(d.sections.length,3);
  for(const s of d.sections){assert.equal(s.body.length,2);assert(s.body.every(x=>x.length>50));}
 }
 await page.locator('#search').fill('OpenAI');
 assert.equal(await page.locator('#policies button').count(),1);
 assert.equal(await page.locator('#policy-title').textContent(),'Privacy notice');
 await page.locator('#search').fill('no-such-policy');
 assert.equal(await page.locator('#policies button').count(),0);
 assert.equal(await page.locator('#policy-title').textContent(),'No matching policies');
 await page.locator('#search').fill('');
 await page.locator('#category').selectOption('trust');
 assert.equal(await page.locator('#policies button').count(),2);
 await page.locator('#category').selectOption('all');
 await page.locator('[data-policy="privacy"]').click();
 await page.locator('#language').click();
 assert.equal(await page.locator('html').getAttribute('lang'),'ko');
 assert.equal(await page.locator('#policy-title').textContent(),'개인정보 처리방침');
 await page.locator('#search').fill('국외 이전');
 assert((await page.locator('#policies button').count())>=1);
 await page.locator('#search').fill('');
 await page.goto(base+'/policies/center.html?lang=ko#settlement');
 assert.equal(await page.locator('#policy-title').textContent(),'수익 배분 및 정산 정책');
 await page.getByRole('button',{name:'검토 요청',exact:true}).click();
 await page.getByRole('button',{name:'초안 반려',exact:true}).click();
 await page.getByRole('button',{name:'검토 요청',exact:true}).click();
 await page.getByRole('button',{name:'검토 승인',exact:true}).click();
 await page.getByRole('button',{name:'모의 게시',exact:true}).click();
 const ack=page.getByRole('button',{name:'테스트 확인 기록',exact:true});
 await ack.click();assert(await ack.isDisabled());
 assert.equal(await page.locator('#test-history li').count(),6);
 assert((await page.locator('#article').textContent()).includes('초안 · 미시행'));
 assert((await page.locator('#article').textContent()).includes('시행일: 미정'));
 await page.locator('[data-policy="terms"]').click();
 assert.equal(await page.locator('#test-history li').count(),0);
 await page.locator('[data-policy="settlement"]').click();
 assert.equal(await page.locator('#test-history li').count(),6);
 await page.reload();
 assert.equal(await page.locator('#test-history li').count(),0);
 assert.equal(await page.getByRole('button',{name:'검토 요청',exact:true}).count(),1);
 await page.setViewportSize({width:390,height:844});
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 assert.deepEqual(errors,[]);assert.deepEqual(outbound,[]);
 const index=await readFile('index.html','utf8');
 assert(index.includes('id="policy-center-link119" href="policies/center.html"'));
 console.log('PASS: 8 bilingual drafts, search, category, deep links, language, workflow transitions, simulated acknowledgment, no real consent, memory reset, mobile, no external requests');
}finally{await browser.close();await new Promise(ok=>server.close(ok));}
