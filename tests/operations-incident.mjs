import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
const require=createRequire(import.meta.url);
const {assess}=require('../infra/operations-incident.js');
const now=Date.parse('2026-12-09T04:00:00Z'), at=new Date(now).toISOString();
const service=service=>({service,http:200,state:'running',health:'healthy',read_only:true,privileged:false,loopback_only:true});
const sample=()=>({captured_at:at,infrastructure:{captured_at:at,application:'1.2.4',cpu_count:2,load_1m:0,ram_total_mib:100,ram_available_mib:80,disk_total_mib:30000,disk_free_mib:24000,services:[service('legacy'),service('preview')]},backup:{captured_at:at,count:3,failed:0,total_bytes:100,max_bytes:503316480,schedule_receipt:{attempt_at:at,status:'verified'}},mcp:{captured_at:at,passed:6,registered:6}});
const has=(x,id,sev)=>x.findings.some(v=>v.id===id&&v.severity===sev);
assert.equal(assess(sample(),now).findings.length,0);
let x=sample();x.infrastructure.services[0].http=503;x.infrastructure.services[0].state='exited';x.infrastructure.services[1].privileged=true;x.infrastructure.ram_available_mib=10;x.infrastructure.disk_free_mib=9000;x.infrastructure.load_1m=4;x.backup.count=5;x.backup.failed=1;x.mcp.passed=5;
let y=assess(x,now);
for(const id of ['http_failure','container_stopped','backup_full','backup_integrity'])assert(has(y,id,'critical'),id);
for(const id of ['isolation_failure','ram_low','load_high'])assert(has(y,id,'high'),id);
assert(has(y,'disk_low','warning'));assert(has(y,'mcp_failure','warning'));
assert.deepEqual(y.findings.map(v=>v.severity),[...y.findings.map(v=>v.severity)].sort((a,b)=>['critical','high','warning','unknown'].indexOf(a)-['critical','high','warning','unknown'].indexOf(b)));
x=sample();x.infrastructure.captured_at=new Date(now-301000).toISOString();x.infrastructure.services[0].http=503;x.backup.count=4;y=assess(x,now);
assert(has(y,'infrastructure_unavailable','unknown'));assert(!has(y,'http_failure','critical'));assert(has(y,'backup_near_full','warning'));
x=sample();x.backup.schedule_receipt.attempt_at=new Date(now-24*3600000).toISOString();assert(has(assess(x,now),'schedule_missed','high'));
x=sample();x.backup.schedule_receipt=null;assert(has(assess(x,now),'schedule_missed','high'));
for(const status of ['failed','quota_blocked','running']){
 x=sample();x.backup.schedule_receipt={status,attempt_at:'2026-12-08T18:30:00Z'};
 assert(has(assess(x,now),status==='running'?'schedule_stalled':'schedule_failure','high'));
}
for(const [minutes,severity] of [[14,false],[15,true]]){
 const observed=Date.parse('2026-12-08T18:30:00Z')+minutes*60000;
 x=sample();x.captured_at=x.backup.captured_at=new Date(observed).toISOString();
 x.backup.schedule_receipt.attempt_at='2026-12-07T18:32:00Z';
 assert.equal(has(assess(x,observed),'schedule_missed','high'),severity);
}
x=sample();x.infrastructure.disk_free_mib=4500;assert(has(assess(x,now),'disk_low','high'));
x=sample();x.infrastructure.disk_free_mib=2047;assert(has(assess(x,now),'disk_reserve','high'));
x.infrastructure.disk_free_mib=2048;assert(!has(assess(x,now),'disk_reserve','high'));
x=sample();x.rotation={captured_at:at,next_backup_ready:false,daily:4,weekly:2,monthly:1};
assert(has(assess(x,now),'rotation_not_ready','high'));assert(has(assess(x,now),'rotation_coverage','warning'));
x.rotation.captured_at=new Date(now-901000).toISOString();assert(!has(assess(x,now),'rotation_coverage','warning'));
x=sample();x.infrastructure.services[0].http=null;x.infrastructure.services[0].read_only=null;assert(has(assess(x,now),'http_unknown','unknown'));assert(has(assess(x,now),'isolation_unknown','unknown'));
assert.equal(assess(null,now).counts.unknown,3);assert.equal(assess(sample(),now+301000).counts.unknown,3);
assert.equal(assess(sample(),now).rootCauseConfirmed,false);
console.log('PASS: incident priority, evidence, freshness, coverage, boundaries and historical receipt');
if(process.argv[2]){
 const r=JSON.parse(readFileSync(process.argv[2],'utf8')),a=assess(r);
 assert.equal(a.live,false);assert.equal(a.rootCauseConfirmed,false);
 console.log('Actual report coverage:',JSON.stringify(a.coverage));console.log('Actual report incident counts:',JSON.stringify(a.counts));
}
