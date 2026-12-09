import assert from 'node:assert/strict';
import {chromium} from 'playwright';
import {createServer} from 'node:http';
import {readFile} from 'node:fs/promises';
import {execFileSync} from 'node:child_process';
const routes={'/infra/operations-assistant.js':['infra/operations-assistant.js','application/javascript'],'/infra/operations-incident.js':['infra/operations-incident.js','application/javascript'],'/infra/operations-playbooks.js':['infra/operations-playbooks.js','application/javascript'],'/infra/operations.html':['infra/operations.html','text/html'],'/infra/operations.css':['infra/operations.css','text/css'],'/infra/operations.js':['infra/operations.js','application/javascript'],'/infra/center.html':['infra/center.html','text/html'],'/infra/center.css':['infra/center.css','text/css'],'/infra/center.js':['infra/center.js','application/javascript'],'/infra/incident.js':['infra/incident.js','application/javascript'],'/assets/language.js':['assets/language.js','application/javascript']};
const server=createServer(async(req,res)=>{const r=routes[req.url];if(!r){res.writeHead(404);return res.end()}res.writeHead(200,{'Content-Type':r[1],'Content-Security-Policy':"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'none'; object-src 'none'; form-action 'none'"});res.end(await readFile(r[0]))});
await new Promise(ok=>server.listen(0,'127.0.0.1',ok));
const base='http://127.0.0.1:'+server.address().port;
const empty=JSON.parse(execFileSync('python3',['-I','-B','mcp_server/operations_report.py'],{encoding:'utf8'}));
const b=await chromium.launch();
try{
 for(const viewport of [{width:1280,height:800},{width:390,height:844}]){
  const p=await b.newPage({viewport,locale:'ko-KR'}),errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  await p.goto(base+'/infra/center.html');await p.locator('#opsLink').click();await p.waitForURL('**/infra/operations.html');
  assert.match(await p.locator('#status').textContent(),/미등록/);
  const upload=async x=>p.locator('#file').setInputFiles({name:'report.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(x))});
  const ts=new Date().toISOString().replace(/\.\d{3}Z$/,'Z');
  const svc=service=>({service,http:200,state:'running',health:'healthy',read_only:true,privileged:false,loopback_only:true,memory_limit_mib:128});
  const sample={...empty,captured_at:ts,mcp:{...empty.mcp,captured_at:ts},infrastructure:{captured_at:ts,health:'healthy',application:'1.2.4',cpu_count:2,load_1m:.1,ram_total_mib:4096,ram_available_mib:3300,disk_total_mib:30000,disk_free_mib:20000,services:[svc('legacy'),svc('preview')]},backup:{captured_at:ts,count:4,max_sets:5,total_bytes:400,max_bytes:503316480,failed:0,schedule_receipt:{status:'verified',attempt_at:ts},timer_active:null,offsite_verified:false,production_db_included:false}};
  await upload(sample);await p.locator('#status').filter({hasText:'출처 미인증'}).waitFor();
  assert.match(await p.locator('#metrics').textContent(),/4 \/ 5/);assert.match(await p.locator('#alerts').textContent(),/슬롯 1개/);
  await p.locator('#assistantQuestion').fill('백업 상태는?');await p.locator('#assistantAsk').click();
  assert.match(await p.locator('#assistantAnswer').textContent(),/남은 슬롯: 1/);
  await p.locator('#assistantQuestion').fill('restart server DO-NOT-ECHO');await p.locator('#assistantAsk').click();
  assert.match(await p.locator('#assistantAnswer').textContent(),/지원하지 않는 질문/);
  assert(!(await p.locator('#assistantAnswer').textContent()).includes('DO-NOT-ECHO'));
  await p.locator('[data-topic="priority"]').click();assert.match(await p.locator('#assistantAnswer').textContent(),/슬롯 1개/);
  await upload({...sample,backup:{...sample.backup,count:5,failed:1}});await p.locator('#alerts').filter({hasText:'한도 도달'}).waitFor();assert.equal(await p.locator('#alerts .bad').count(),2);
  await p.locator('#incidentFilter').selectOption('critical');assert.equal(await p.locator('#alerts details').count(),2);
  await p.locator('#alerts summary').first().click();assert.equal(await p.locator('#alerts details[open]').count(),1);
  await p.locator('#incidentFilter').selectOption('all');
  await p.locator('#lang').click();assert.equal(await p.locator('html').getAttribute('lang'),'en');assert.match(await p.locator('#alerts').textContent(),/capacity full/);
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2));
  await upload({...sample,secret:'DO-NOT-RENDER'});await p.locator('#status').filter({hasText:'Invalid operations report'}).waitFor();assert(!(await p.locator('body').textContent()).includes('DO-NOT-RENDER'));assert(!((await p.locator('#metrics').textContent()).includes('4 / 5')));
  const stale={...sample,infrastructure:{...sample.infrastructure,captured_at:'2020-01-01T00:00:00Z'}};
  await upload(stale);await p.locator('#alerts').filter({hasText:'Infrastructure data unavailable or expired'}).waitFor();assert.match(await p.locator('#metrics').textContent(),/4 \/ 5/);
  await upload({...sample,infrastructure:{...sample.infrastructure,health:'degraded'}});await p.locator('#status').filter({hasText:'Invalid operations report'}).waitFor();
  await p.locator('#clear').click();assert.match(await p.locator('#status').textContent(),/No operations report/);
  await upload(empty);await p.locator('#status').filter({hasText:'unverified provenance'}).waitFor();
  await p.reload();assert.match(await p.locator('#status').textContent(),/No operations report/);assert.deepEqual(errors,[]);await p.close();
  console.log('PASS: operations capacity warning, full, failure, stale, strict import, language, responsive and reload',viewport.width);
 }
}finally{await b.close();server.close()}
