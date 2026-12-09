import { chromium } from 'playwright';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
const routes={'/':['infra/center.html','text/html'],'/center.css':['infra/center.css','text/css'],'/center.js':['infra/center.js','application/javascript']};
const srv=createServer(async(req,res)=>{const r=routes[req.url];if(!r){res.writeHead(404);return res.end()}res.writeHead(200,{'Content-Type':r[1],'Content-Security-Policy':"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'none'; object-src 'none'; form-action 'none'"});res.end(await readFile(r[0]))});
await new Promise(ok=>srv.listen(0,'127.0.0.1',ok));
const b=await chromium.launch({headless:true});
try{
 for(const viewport of [{width:1280,height:800},{width:390,height:844}]){
  const p=await b.newPage({viewport});await p.goto('http://127.0.0.1:'+srv.address().port+'/');
  assert.match(await p.locator('#status').textContent(),/미등록/);
  const row=id=>({service:id,http:200,state:'running',health:'healthy',read_only:true,privileged:false,loopback_only:true,memory_limit_mib:128});
  const sample={schema:1,source:'local_operator_snapshot',captured_at:'2026-01-01T00:00:00Z',host:{cpu_count:2,load_1m:0.1,ram_total_mib:4096,ram_available_mib:3000,swap_used_mib:0,disk_total_mib:30000,disk_free_mib:21000},services:[row('legacy'),row('preview')],release:{application_baseline:'1.2.1',infrastructure_version:'1.1.8',commit:'a'.repeat(40),mode:'offline-preview'},production_enabled:false};
  const load=async x=>p.locator('#file').setInputFiles({name:'snapshot.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(x))});
  await load(sample);await p.locator('#status').filter({hasText:'오래된 정보'}).waitFor();assert.match(await p.locator('#release').textContent(),/1.2.1/);
  assert.equal(await p.locator('#services tr').count(),2);assert.match(await p.locator('#services').textContent(),/healthy/);
  await p.locator('#lang').click();assert.match(await p.locator('#status').textContent(),/stale/);
  await load({...sample,secret:'should not render'});await p.locator('#status').filter({hasText:'Invalid snapshot'}).waitFor();assert(!((await p.locator('body').textContent()).includes('should not render')));
  const dep={state:'observed',current:{commit:'a'.repeat(40),application:'1.2.1',integrity:'manifest_match'},previous:{commit:'b'.repeat(40),application:'1.2.0',integrity:'manifest_match'},events:[{event:'activated',at:sample.captured_at,commit:'a'.repeat(40)},{event:'failed',at:sample.captured_at,commit:'b'.repeat(40)}],history_partial:true,skipped:1};
  await load({...sample,schema:2,deployment:dep});await p.locator('#deployState').filter({hasText:'Manifest match'}).waitFor();assert.match(await p.locator('#deployState').textContent(),/Matches/);assert.equal(await p.locator('#historyRows tr').count(),2);
  await p.locator('#historyFilter').selectOption('risk');assert.equal(await p.locator('#historyRows tr').count(),1);assert.match(await p.locator('#historyRows').textContent(),/failed/);
  await load({...sample,schema:2,deployment:{...dep,events:[{...dep.events[0],error:'private text'}]}});await p.locator('#status').filter({hasText:'Invalid snapshot'}).waitFor();assert.equal(await p.locator('#historyRows tr').count(),0);
  assert.match(await p.locator('#auditStatus').textContent(),/No audit data/);
  const audit={schema:1,source:'offline_audit_summary',captured_at:sample.captured_at,verification:'local_chain_only',checkpoint_seq:null,event_count:2,counts:{info:0,warning:0,high:1,critical:1},sources:{quarantine:1,database:1},recent_alerts:[{source:'quarantine',event:'scan_detected',severity:'critical',at:100,subject_ref:'a'.repeat(64),package_ref:'b'.repeat(64)},{source:'database',event:'review_reject',severity:'high',at:101,subject_ref:'c'.repeat(64),package_ref:'b'.repeat(64)}],source_completeness:false,publication_authority:false};
  const loadAudit=async x=>p.locator('#auditFile').setInputFiles({name:'audit.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(x))});
  await loadAudit(audit);await p.locator('#auditStatus').filter({hasText:'Imported summary'}).waitFor();assert.equal(await p.locator('#alertsRows tr').count(),2);
  await p.locator('#severityFilter').selectOption('critical');assert.equal(await p.locator('#alertsRows tr').count(),1);assert.match(await p.locator('#alertsRows').textContent(),/scan_detected/);
  await loadAudit({...audit,counts:{...audit.counts,critical:2}});await p.locator('#auditStatus').filter({hasText:'Invalid audit summary'}).waitFor();assert.equal(await p.locator('#alertsRows tr').count(),0);
  await loadAudit({...audit,recent_alerts:[{...audit.recent_alerts[0],detail:'PRIVATE'},audit.recent_alerts[1]]});await p.locator('#auditStatus').filter({hasText:'Invalid audit summary'}).waitFor();assert(!((await p.locator('body').textContent()).includes('PRIVATE')));
  await p.locator('#auditClear').click();assert.match(await p.locator('#auditStatus').textContent(),/No audit data/);
  assert.match(await p.locator('#dbStatus').textContent(),/No database data/);
  const dbrow=schema_name=>({schema_name,tables:2,rls_tables:1,views:1,functions:3,security_definer:1,ordinary_role_writable_tables:1});
  const db={schema:1,source:'postgres_catalog_query',environment:'disposable_replay',captured_at:sample.captured_at,migration_count:24,schemas:[dbrow('public'),dbrow('arena_internal')],auth_storage_verified:false,backup_restore_verified:false,publication_authority:false};
  const loadDb=async x=>p.locator('#dbFile').setInputFiles({name:'catalog.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(x))});
  await loadDb(db);await p.locator('#dbStatus').filter({hasText:'Imported catalog'}).waitFor();assert.match(await p.locator('#dbDetails').textContent(),/Disposable replay/);assert.match(await p.locator('#dbMetrics').textContent(),/2 \/ 4/);
  await loadDb({...db,environment:'hosted_catalog',migration_count:null});await p.locator('#dbDetails').filter({hasText:'Hosted catalog'}).waitFor();assert.match(await p.locator('#dbDetails').textContent(),/Not collected/);
  await loadDb({...db,schemas:[dbrow('public'),dbrow('public')]});await p.locator('#dbStatus').filter({hasText:'Invalid database summary'}).waitFor();
  await loadDb({...db,backup_restore_verified:true});await p.locator('#dbStatus').filter({hasText:'Invalid database summary'}).waitFor();
  await p.locator('#dbClear').click();assert.match(await p.locator('#dbStatus').textContent(),/No database data/);
  await p.locator('#clear').click();assert.match(await p.locator('#status').textContent(),/No snapshot/);
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  console.log('PASS: offline snapshot import, schema rejection, stale state, language, clear, responsive',viewport.width);
  await p.close();
 }
}finally{await b.close();srv.close()}
