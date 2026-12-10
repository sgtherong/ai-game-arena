/* Fixed intent matching; browser only, no generative model, no execution. */
(function(root){
'use strict';
const aliases={
 overview:['overview','status','현재 서버 상태는','전체 상태','현재 상태','current server status','overall status'],
 services:['services','service status','서비스 상태','서비스 상태는'],
 resources:['resources','memory','memory status','메모리 상태','메모리 상태는','리소스 상태'],
 backup:['backup','backup status','백업 상태','백업 상태는','백업'],
 priority:['priority','what should i check first','지금 가장 먼저 확인할 것은','우선 점검','장애 우선순위'],
 mcp:['mcp','mcp status','mcp 상태','mcp 상태는']
};
function intent(q){
 if(typeof q!=='string'||q.length>120)return null;
 const n=q.trim().toLowerCase().replace(/[?？.!]+$/u,'').trim();
 return Object.keys(aliases).find(k=>aliases[k].includes(n))||null;
}
function answer(topic,report,now=Date.now()){
 if(!Object.hasOwn(aliases,topic))return null;
 const engine=root.OperationsIncident;
 const a=engine.assess(report,now);
 const i=a.coverage.infrastructure==='recent'?report.infrastructure:null;
 const b=a.coverage.backup==='recent'?report.backup:null;
 const m=a.coverage.mcp==='recent'?report.mcp:null;
 const sources=topic==='backup'?['backup']:topic==='mcp'?['mcp']:['services','resources'].includes(topic)?['infrastructure']:['infrastructure','backup','mcp'];
 const findings=a.findings.filter(v=>{
  if(topic==='backup')return v.source==='backup';
  if(topic==='mcp')return v.source==='mcp';
  if(topic==='services')return ['legacy','preview'].includes(v.source)||['infrastructure_unavailable','release_unknown'].includes(v.id);
  if(topic==='resources')return ['ram_low','disk_low','disk_reserve','load_high','infrastructure_unavailable'].includes(v.id);
  return true;
 });
 const facts={};
 if(sources.includes('infrastructure')&&i)facts.infrastructure={captured_at:i.captured_at,application:i.application,health:i.health,ram_available_mib:i.ram_available_mib,disk_free_mib:i.disk_free_mib};
 if(sources.includes('backup')&&b)facts.backup={captured_at:b.captured_at,count:b.count,remaining:5-b.count,failed:b.failed};
 if(sources.includes('mcp')&&m)facts.mcp={captured_at:m.captured_at,passed:m.passed,registered:m.registered};
 return {topic,coverage:Object.fromEntries(sources.map(k=>[k,a.coverage[k]])),facts,findings:findings.slice(0,8),more:Math.max(0,findings.length-8),live:false,rootCauseConfirmed:false};
}
root.OperationsAssistant=Object.freeze({intent,answer});
})(globalThis);
