/* Deterministic incident triage for validated operations-report schema 1. No I/O. */
(function(root){
'use strict';
const POLICY=Object.freeze({reportTTL:300,infraTTL:300,backupTTL:900,mcpTTL:300,futureTolerance:30,resourceWarn:20,resourceHigh:10,loadWarn:1,loadHigh:2,
 diskWarn:70,diskHigh:85,diskReserveMiB:2048,scheduleHour:3.5,scheduleGraceMinutes:15});
const dayMs=86400000,kstOffsetMs=9*3600000;
const order=Object.freeze({critical:0,high:1,warning:2,unknown:3});
function freshness(x,ttl,now){
 if(!x)return 'missing';
 const t=Date.parse(x.captured_at);
 return !Number.isFinite(t)||t>now+POLICY.futureTolerance*1000?'clock_mismatch':now-t>ttl*1000?'stale':'recent';
}
function assess(report,now=Date.now()){
 const findings=[],coverage={},add=(id,severity,source,at=null,value=null)=>findings.push({id,severity,source,at,value});
 const rf=freshness(report,POLICY.reportTTL,now);
 coverage.report=rf;
 for(const [key,ttl] of [['infrastructure',POLICY.infraTTL],['backup',POLICY.backupTTL],['mcp',POLICY.mcpTTL]]){
  coverage[key]=rf==='recent'?freshness(report[key],ttl,now):rf;
  if(coverage[key]!=='recent')add(key+'_unavailable','unknown',key,null,coverage[key]);
 }
 const i=coverage.infrastructure==='recent'?report.infrastructure:null;
 const b=coverage.backup==='recent'?report.backup:null;
 const m=coverage.mcp==='recent'?report.mcp:null;
 if(i){
  const at=i.captured_at;
  for(const v of i.services){
   const src=v.service;
   if(v.http===null)add('http_unknown','unknown',src,at);
   else if(v.http!==200)add('http_failure',v.http>=500?'critical':'high',src,at,v.http);
   if(v.state==='unknown')add('container_unknown','unknown',src,at);
   else if(v.state!=='running')add('container_stopped','critical',src,at,v.state);
   if(v.health==='unhealthy')add('health_failure','high',src,at);
   else if(v.health!=='healthy')add('health_unknown','unknown',src,at,v.health);
   for(const [k,want] of [['read_only',true],['privileged',false],['loopback_only',true]]){
    if(v[k]===null)add('isolation_unknown','unknown',src,at,k);
    else if(v[k]!==want)add('isolation_failure','high',src,at,k);
   }
  }
  if(i.application===null)add('release_unknown','unknown','infrastructure',at);
  const ramFree=100*i.ram_available_mib/i.ram_total_mib;
  if(ramFree<=POLICY.resourceWarn)add('ram_low',ramFree<=POLICY.resourceHigh?'high':'warning','infrastructure',at,Math.round(ramFree*100)/100);
  const diskUsed=100*(i.disk_total_mib-i.disk_free_mib)/i.disk_total_mib;
  if(diskUsed>=POLICY.diskWarn)add('disk_low',diskUsed>=POLICY.diskHigh?'high':'warning','infrastructure',at,Math.round(diskUsed*100)/100);
  if(i.disk_free_mib<POLICY.diskReserveMiB)add('disk_reserve','high','infrastructure',at,i.disk_free_mib);
  const load=i.load_1m/i.cpu_count;
  if(load>=POLICY.loadWarn)add('load_high',load>=POLICY.loadHigh?'high':'warning','infrastructure',at,Math.round(load*100)/100);
 }
 if(b){
  const at=b.captured_at;
  if(b.count===5)add('backup_full','critical','backup',at,b.count);
  else if(b.count===4)add('backup_near_full','warning','backup',at,b.count);
  if(b.failed>0)add('backup_integrity','critical','backup',at,b.failed);
  if(b.count===0)add('backup_empty','warning','backup',at,0);
  if(b.total_bytes===null)add('backup_size_unknown','unknown','backup',at);
  else if(b.count<5&&b.total_bytes+b.max_bytes/5>b.max_bytes)add('backup_bytes_limit','warning','backup',at,b.total_bytes);
  const s=b.schedule_receipt;
  const observed=Date.parse(at),attempted=s?Date.parse(s.attempt_at):null;
  const dueDay=Math.floor((observed+kstOffsetMs-POLICY.scheduleHour*3600000-POLICY.scheduleGraceMinutes*60000)/dayMs);
  if(attempted===null||Math.floor((attempted+kstOffsetMs)/dayMs)<dueDay){
   add('schedule_missed','high','backup',at,new Date(dueDay*dayMs).toISOString().slice(0,10));
  }
  if(s){
   if(['failed','quota_blocked'].includes(s.status))add('schedule_failure','high','backup',s.attempt_at,s.status);
   else if(s.status==='running'){
    const delayed=observed-attempted>=POLICY.scheduleGraceMinutes*60000;
    add(delayed?'schedule_stalled':'schedule_running',delayed?'high':'unknown','backup',s.attempt_at);
   }
  }
 }
 const rotation=rf==='recent'&&freshness(report.rotation,POLICY.backupTTL,now)==='recent'?report.rotation:null;
 if(rotation){
  if(!rotation.next_backup_ready)add('rotation_not_ready','high','backup',rotation.captured_at);
  if(rotation.daily<7||rotation.weekly<4||rotation.monthly<3){
   add('rotation_coverage','warning','backup',rotation.captured_at,`${rotation.daily}/7 · ${rotation.weekly}/4 · ${rotation.monthly}/3`);
  }
 }
 if(m&&m.passed!==m.registered)add('mcp_failure','warning','mcp',m.captured_at,m.registered-m.passed);
 findings.sort((a,b)=>order[a.severity]-order[b.severity]||a.source.localeCompare(b.source)||a.id.localeCompare(b.id)||String(a.value).localeCompare(String(b.value)));
 return {findings,coverage,counts:Object.fromEntries(Object.keys(order).map(s=>[s,findings.filter(v=>v.severity===s).length])),live:false,rootCauseConfirmed:false};
}
const api=Object.freeze({assess,POLICY});
if(typeof module==='object'&&module.exports)module.exports=api;else root.OperationsIncident=api;
})(globalThis);
