import assert from 'node:assert/strict';
import {chromium} from 'playwright';
import {createServer} from 'node:http';
import {readFile} from 'node:fs/promises';
import {execFileSync} from 'node:child_process';
const routes={'/infra/mcp.html':['infra/mcp.html','text/html'],'/infra/center.html':['infra/center.html','text/html'],'/infra/center.css':['infra/center.css','text/css'],'/infra/mcp.css':['infra/mcp.css','text/css'],'/infra/mcp.js':['infra/mcp.js','application/javascript'],'/infra/center.js':['infra/center.js','application/javascript'],'/infra/incident.js':['infra/incident.js','application/javascript'],'/assets/language.js':['assets/language.js','application/javascript']};
const server=createServer(async(req,res)=>{const r=routes[req.url];if(!r){res.writeHead(404);return res.end()}res.writeHead(200,{'Content-Type':r[1],'Content-Security-Policy':"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'none'; object-src 'none'; form-action 'none'"});res.end(await readFile(r[0]))});
await new Promise(ok=>server.listen(0,'127.0.0.1',ok));
const base='http://127.0.0.1:'+server.address().port;
const sample=JSON.parse(execFileSync('python3',['-I','-B','mcp_server/diagnostic.py'],{encoding:'utf8'}));
const b=await chromium.launch();
try{
 for(const viewport of [{width:1280,height:800},{width:390,height:844}]){
  const p=await b.newPage({viewport,locale:'ko-KR'}),errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  await p.goto(base+'/infra/center.html');
  await p.locator('#mcpLink').click();await p.waitForURL('**/infra/mcp.html');
  assert.match(await p.locator('#status').textContent(),/미등록/);
  assert.equal(await p.locator('#rows tr').count(),6);
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2));
  const upload=async x=>p.locator('#file').setInputFiles({name:'diagnostic.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(x))});
  await upload(sample);await p.locator('#status').filter({hasText:'출처 미인증'}).waitFor();
  assert.match(await p.locator('#metrics').textContent(),/6 \/ 6/);
  assert.equal(await p.locator('#auditRows tr').count(),6);
  await p.locator('#filter').selectOption('available');assert.equal(await p.locator('#rows tr').count(),3);
  await p.locator('#filter').selectOption('attention');assert.equal(await p.locator('#rows tr').count(),3);
  await p.locator('#lang').click();assert.equal(await p.locator('html').getAttribute('lang'),'en');
  assert.match(await p.locator('#status').textContent(),/unverified provenance/);
  await upload({...sample,secret:'DO-NOT-RENDER'});await p.locator('#status').filter({hasText:'Invalid diagnostic'}).waitFor();
  assert.equal(await p.locator('#auditRows tr').count(),0);assert(!(await p.locator('body').textContent()).includes('DO-NOT-RENDER'));
  const stale={...sample,captured_at:'2020-01-01T00:00:00Z'};
  await upload(stale);await p.locator('#status').filter({hasText:'Expired or clock mismatch'}).waitFor();
  assert.equal(await p.locator('#rows .mcp-state').filter({hasText:'Expired'}).count(),6);
  await p.locator('#clear').click();assert.match(await p.locator('#status').textContent(),/No diagnostic/);
  await upload(sample);await p.locator('#status').filter({hasText:'unverified provenance'}).waitFor();
  await p.reload();assert.match(await p.locator('#status').textContent(),/No diagnostic/);
  assert.deepEqual(errors,[]);await p.close();
  console.log('PASS: MCP management import, invalid/stale, filter, global language, memory-only and responsive layout',viewport.width);
 }
}finally{await b.close();server.close()}
