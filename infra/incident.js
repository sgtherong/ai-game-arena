/* Deterministic, observation-only rules. Input must already pass Center schema validation. */
(function(root){
'use strict';
const order={critical:0,high:1,warning:2,unknown:3,info:4};
const POLICY=Object.freeze({freshSeconds:300,futureSeconds:60,ramWarning:20,ramHigh:10,diskWarning:20,diskHigh:10,loadWarning:1,loadHigh:2});
function assess({host=null,audit=null,db=null,now=Date.now()}={}){
 const findings=[],coverage={host:'missing',deployment:'missing',audit:'missing',database:'missing'};
 const add=(id,severity,source,kind,at,detail=null)=>findings.push({id,severity,source,kind,at,detail});
 const freshness=x=>{if(!x)return 'missing';const t=Date.parse(x.captured_at);return !Number.isFinite(t)||t>now+POLICY.futureSeconds*1000?'clock_mismatch':now-t>POLICY.freshSeconds*1000?'stale':'recent'};
 const qualify=(sev,fresh)=>fresh==='recent'?sev:'unknown';
 coverage.host=freshness(host);coverage.audit=freshness(audit);coverage.database=freshness(db);
 for(const [source,state] of Object.entries(coverage)){
  if(source==='deployment')continue;
  if(state!=='recent')add(source+'-coverage','unknown',source,state,null);
 }
 if(host){
  const at=host.captured_at,f=coverage.host,h=host.host;
  const resource=(name,val,high,warn,inverse=false)=>{
   const severity=inverse?(val>=high?'high':val>=warn?'warning':null):(val<=high?'high':val<=warn?'warning':null);
   if(severity)add(name,qualify(severity,f),'host',name,at,Math.round(val*100)/100);
  };
  resource('ram_available_pct',100*h.ram_available_mib/h.ram_total_mib,POLICY.ramHigh,POLICY.ramWarning);
  resource('disk_free_pct',100*h.disk_free_mib/h.disk_total_mib,POLICY.diskHigh,POLICY.diskWarning);
  resource('load_per_core',h.load_1m/h.cpu_count,POLICY.loadHigh,POLICY.loadWarning,true);
  if(h.swap_used_mib>0)add('swap_used',qualify('warning',f),'host','swap_used',at,h.swap_used_mib);
  for(const s of host.services){
   const prefix=s.service+'-';
   if(s.http===null)add(prefix+'http','unknown',s.service,'http_unknown',at);
   else if(s.http!==200)add(prefix+'http',qualify(s.http>=500?'critical':'high',f),s.service,'http_non200',at,s.http);
   if(s.state==='unknown')add(prefix+'state','unknown',s.service,'container_unknown',at);
   else if(s.state!=='running')add(prefix+'state',qualify('critical',f),s.service,'container_not_running',at,s.state);
   if(s.health==='unhealthy')add(prefix+'health',qualify('high',f),s.service,'unhealthy',at);
   else if(s.health!=='healthy')add(prefix+'health','unknown',s.service,'health_unverified',at,s.health);
   for(const [k,want] of [['read_only',true],['privileged',false],['loopback_only',true]]){
    if(s[k]===null)add(prefix+k,'unknown',s.service,'control_unknown',at,k);
    else if(s[k]!==want)add(prefix+k,qualify('high',f),s.service,'control_mismatch',at,k);
   }
  }
  const d=host.deployment;
  if(d?.state==='observed'){
   coverage.deployment=f;
   if(d.current.integrity==='failed')add('current-integrity',qualify('high',f),'deployment','manifest_failed',at,'current');
   if(d.previous?.integrity==='failed')add('previous-integrity',qualify('high',f),'deployment','manifest_failed',at,'previous');
   if(!d.previous)add('previous-missing','unknown','deployment','rollback_unknown',at);
   if(!host.release)add('release-missing','unknown','deployment','release_unknown',at);
   else if(d.current.commit!==host.release.commit)add('release-mismatch',qualify('high',f),'deployment','release_mismatch',at);
   if(d.history_partial)add('history-partial','unknown','deployment','history_partial',at);
   // Historical failures and recovery are not assertions of open incidents.
   d.events.forEach((e,i)=>{if(['failed','pre_health_failed','auto_rollback_verified'].includes(e.event))add('history-'+i,'info','deployment','historical_'+e.event,e.at)});
  }else add('deployment-coverage','unknown','deployment','missing',at);
 }else add('deployment-coverage','unknown','deployment','missing',null);
 if(audit){
  add('audit-coverage','unknown','audit','audit_partial',audit.captured_at);
  if(audit.counts.high+audit.counts.critical>0)add('audit-history','info','audit','historical_security_events',audit.captured_at,audit.counts.high+audit.counts.critical);
 }
 if(db){
  const at=db.captured_at,f=coverage.database;
  // A disposable or unclassified snapshot cannot establish hosted risk.
  const grade=db.environment==='hosted_catalog'?qualify('high',f):'unknown';
  if(db.schemas.some(s=>s.rls_tables<s.tables))add('db-rls',grade,'database','rls_gap',at,db.environment);
  if(db.schemas.some(s=>s.ordinary_role_writable_tables>0))add('db-writes',grade,'database','direct_writes',at,db.environment);
  add('db-coverage','unknown','database','db_integration_unverified',at);
 }
 findings.sort((a,b)=>order[a.severity]-order[b.severity]||a.id.localeCompare(b.id));
 return {findings,coverage,counts:Object.fromEntries(Object.keys(order).map(k=>[k,findings.filter(x=>x.severity===k).length])),liveMonitoring:false,publicationAuthority:false};
}
const api=Object.freeze({assess,POLICY});
if(typeof module==='object'&&module.exports)module.exports=api;else root.IncidentRules=api;
})(globalThis);
