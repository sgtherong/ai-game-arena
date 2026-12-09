import assert from 'node:assert/strict';
import {chromium} from 'playwright';
import {createServer} from 'node:http';
import {readFile,mkdtemp,rm} from 'node:fs/promises';
import {resolve,extname,join} from 'node:path';
import {tmpdir} from 'node:os';
const root=process.cwd(),prefix='/preview/';
const mime={'.html':'text/html; charset=utf-8','.js':'application/javascript','.css':'text/css','.svg':'image/svg+xml'};
const server=createServer(async(req,res)=>{
 try{
  const u=new URL(req.url,'http://localhost');if(!u.pathname.startsWith(prefix))throw Error();
  const f=resolve(root,u.pathname.slice(prefix.length)+(u.pathname.endsWith('/')?'index.html':''));
  if(!f.startsWith(root+'/'))throw Error();
  const data=f===resolve(root,'config.js')?Buffer.from('window.ARENA_CONFIG = {};'):await readFile(f);
  res.writeHead(200,{'Content-Type':mime[extname(f)]||'text/plain','Content-Security-Policy':"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'none'; frame-src 'self' blob:; object-src 'none'; base-uri 'none'; form-action 'none'"});
  res.end(data);
 }catch{res.writeHead(404);res.end()}
});
await new Promise(ok=>server.listen(0,'127.0.0.1',ok));
const base='http://127.0.0.1:'+server.address().port+prefix;
const pages=['','help/center.html','policies/center.html','infra/center.html','infra/mcp.html','infra/operations.html','practice/','games/skyline-courier/','games/neon/','games/orbit/','games/tiles/'];
const key='agn.ui.language.v1';
const browser=await chromium.launch();
const profile=await mkdtemp(join(tmpdir(),'agn-language-'));
let persistent;
async function check(p,lang){
 await p.waitForFunction(expected=>document.readyState==='complete'&&document.documentElement.lang===expected&&window.AGNLanguage?.get()===expected,lang);
 assert.equal(await p.locator('html').getAttribute('lang'),lang,p.url());
}
async function setup(ctx){await ctx.route('**/*',r=>r.request().url().startsWith(base)?r.continue():r.abort());const p=await ctx.newPage();p.on('pageerror',e=>{console.error(e.message)});return p}
try{
 for(const viewport of [{width:1280,height:800},{width:390,height:844}]){
  const ctx=await browser.newContext({viewport,locale:'ko-KR'}),p=await setup(ctx),errors=[];p.on('pageerror',e=>errors.push(e.message));
  await p.goto(base);await check(p,'ko');assert.match(await p.locator('#lang').textContent(),/English/);
  await p.locator('#lang').click();await check(p,'en');assert.equal(await p.evaluate(k=>localStorage.getItem(k),key),'en');
  await Promise.all([p.waitForURL(u=>u.pathname.endsWith('/help/center.html')),p.locator('#help-center-link120').click()]);await check(p,'en');
  await p.locator('#language').click();await check(p,'ko');
  await Promise.all([p.waitForURL(u=>u.pathname.endsWith('/policies/center.html')),p.locator('#policy-link').click()]);await check(p,'ko');
  for(const path of pages){await p.goto(base+path);await check(p,'ko')
   if(['','help/center.html','policies/center.html','infra/center.html','infra/mcp.html','infra/operations.html'].includes(path)){
    const visual=await p.evaluate(()=>({focus:getComputedStyle(document.documentElement).getPropertyValue('--agn-focus').trim(),overflow:document.documentElement.scrollWidth-innerWidth}));
    assert.equal(visual.focus,'#91d5ff',path+' visual tokens');
    assert(visual.overflow<=2,path+' horizontal overflow '+visual.overflow);
    const toggle=p.locator(path==='help/center.html'||path==='policies/center.html'?'#language':'#lang');
    await toggle.focus();await p.keyboard.press('Tab');await p.keyboard.press('Shift+Tab');
    assert.equal(await toggle.evaluate(el=>getComputedStyle(el).outlineStyle),'solid',path+' keyboard focus');
   }
  }
  await p.reload();await check(p,'ko');
  await p.locator('#landing-language').click();await check(p,'en');
  await p.goto(base+'help/center.html?lang=ko#deployment');await check(p,'en');
  await p.goto(base+'infra/center.html');await check(p,'en');
  await p.locator('#lang').click();await check(p,'ko');await p.goBack();await check(p,'ko');
  assert.deepEqual(errors,[]);await ctx.close();
  console.log('PASS: browser locale, global selection, real links, 11 pages, reload, legacy query and history',viewport.width);
 }
 const en=await browser.newContext({locale:'fr-FR'}),p=await setup(en);
 await p.goto(base+'help/center.html');await check(p,'en');
 await p.goto(base+'help/center.html?lang=ko');await check(p,'ko');
 await p.evaluate(k=>localStorage.setItem(k,'invalid'),key);await p.goto(base+'infra/center.html');await check(p,'en');await en.close();
 const blocked=await browser.newContext({locale:'ko-KR'});
 await blocked.addInitScript(()=>{for(const name of ['localStorage','sessionStorage'])Object.defineProperty(window,name,{get(){throw new Error('storage disabled')}})});
 const q=await setup(blocked);await q.goto(base+'help/center.html');await check(q,'ko');await q.locator('#language').click();await check(q,'en');await blocked.close();
 console.log('PASS: unsupported language, legacy deep link, corrupt preference and unavailable storage');
 persistent=await chromium.launchPersistentContext(profile,{locale:'en-US'});
 const pp=await setup(persistent);await pp.goto(base+'practice/');await pp.locator('#language').click();await check(pp,'ko');await persistent.close();persistent=null;
 persistent=await chromium.launchPersistentContext(profile,{locale:'en-US'});
 const again=await setup(persistent);await again.goto(base+'infra/center.html');await check(again,'ko');
 console.log('PASS: language survives browser restart');
}finally{if(persistent)await persistent.close();await browser.close();server.close();await rm(profile,{recursive:true,force:true})}
