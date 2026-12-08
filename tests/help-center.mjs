import assert from 'node:assert/strict';
import {chromium} from 'playwright';
import {createServer} from 'node:http';
import {readFile} from 'node:fs/promises';
import {resolve,extname} from 'node:path';
const root=process.cwd(),mime={'.html':'text/html; charset=utf-8','.js':'application/javascript','.css':'text/css','.svg':'image/svg+xml'};
const server=createServer(async(req,res)=>{
 try{const u=new URL(req.url,'http://localhost'),f=resolve(root,'.'+u.pathname+(u.pathname.endsWith('/')?'index.html':''));
 if(!f.startsWith(root+'/'))throw Error('outside root');
 const data=await readFile(f);res.writeHead(200,{'content-type':mime[extname(f)]||'text/plain','Content-Security-Policy':"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'none'; frame-src 'self' blob:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"});res.end(data);}
 catch{res.writeHead(404);res.end();}
});
await new Promise(ok=>server.listen(0,'127.0.0.1',ok));
const base='http://127.0.0.1:'+server.address().port,browser=await chromium.launch();
try{
 const page=await browser.newPage({viewport:{width:1280,height:900}});
 const errors=[],external=[];
 page.on('pageerror',e=>errors.push(e.message));page.on('request',r=>{if(!r.url().startsWith(base+'/'))external.push(r.url());});
 await page.route('**/*',r=>r.request().url().startsWith(base+'/')?r.continue():r.abort());
 await page.goto(base+'/help/center.html');
 await page.getByRole('heading',{name:'Help Center',exact:true}).waitFor();
 assert.equal(await page.locator('#guides button').count(),11);
 assert.equal(await page.locator('#faq details').count(),17);
 const data=await page.evaluate(()=>window.AGN_HELP_CATALOG);
 assert.equal(new Set(data.map(d=>d.id)).size,11);
 const bilingual=p=>Array.isArray(p)&&p.length===2&&p.every(x=>typeof x==='string'&&x.length>0);
 for(const d of data){assert(bilingual(d.title));assert(bilingual(d.summary));assert.equal(d.sections.length,3);for(const s of d.sections){assert(bilingual(s.title));assert(bilingual(s.body));}for(const f of d.faqs){assert(bilingual(f.question));assert(bilingual(f.answer));}}
 await page.locator('#category').selectOption('creator');
 assert.equal(await page.locator('#guides button').count(),3);
 await page.locator('#clear').click();
 await page.locator('#search').fill('CQS');
 assert(await page.locator('[data-guide="review"]').isVisible());
 await page.locator('#search').fill('no-such-guide-xyz');
 assert.equal(await page.locator('#guides button').count(),0);
 assert.equal(await page.locator('#faq details').count(),0);
 await page.locator('#clear').click();
 await page.locator('[data-guide="revenue"]').click();
 await page.locator('#language').click();
 assert.equal(await page.locator('html').getAttribute('lang'),'ko');
 assert.equal(await page.locator('#guide-title').textContent(),'수익 및 정산 가이드');
 await page.locator('#type').selectOption('faq');
 await page.locator('#search').fill('송금 완료');
 assert.equal(await page.locator('#guides button').count(),0);
 const question=page.locator('#faq details').filter({hasText:'정산 확정은 송금 완료인가요?'});
 await question.locator('summary').click();
 assert((await question.locator('p').textContent()).includes('아니요'));
 await question.locator('a').click();
 assert.equal(await page.locator('#guide-title').textContent(),'수익 및 정산 가이드');
 assert.equal(await page.locator('#type').inputValue(),'all');
 await page.goto(base+'/help/center.html?lang=ko#mcp');
 assert.equal(await page.locator('#guide-title').textContent(),'MCP 연동 가이드');
 assert((await page.locator('#article').textContent()).includes('실제 엔드포인트는 없습니다'));
 await page.locator('#article a').first().click();
 await page.getByRole('heading',{name:'정보보안 정책',exact:true}).waitFor();
 await page.goto(base+'/help/center.html?lang=ko#deployment');
 await page.setViewportSize({width:390,height:844});
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
 assert((await readFile('index.html','utf8')).includes('id="help-center-link120" href="help/center.html"'));
 console.log('PASS: 11 bilingual guides, 33 sections, 17 FAQs, role/topic and content filters, search, deep links, FAQ navigation, policy linkage, mobile, no external requests');
}finally{await browser.close();await new Promise(ok=>server.close(ok));}
