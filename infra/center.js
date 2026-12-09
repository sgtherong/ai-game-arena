'use strict';
const $=id=>document.getElementById(id);
let lang=window.AGNLanguage.get()==='en'?1:0,data=null,error=false,selection=0;
const T=(ko,en)=>lang?en:ko;
const keys=(x,k)=>x&&typeof x==='object'&&!Array.isArray(x)&&Object.keys(x).sort().join(',')===k.split(' ').sort().join(',');
const n=(v,max=1e9)=>typeof v==='number'&&Number.isFinite(v)&&v>=0&&v<=max;
const eventTypes=['attempt','activated','failed','auto_rollback_verified','pre_health_failed','stopped'];
const commit=v=>typeof v==='string'&&/^[a-f0-9]{40}$/.test(v);
const utc=v=>typeof v==='string'&&/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(v)&&Number.isFinite(Date.parse(v));
function validDeployment(d){
 const item=r=>r===null||keys(r,'commit application integrity')&&commit(r.commit)&&(r.application===null||typeof r.application==='string'&&/^\d+\.\d+\.\d+$/.test(r.application))&&['manifest_match','failed'].includes(r.integrity)&&(r.integrity!=='manifest_match'||r.application!==null);
 return keys(d,'state current previous events history_partial skipped')&&['observed','unavailable'].includes(d.state)&&item(d.current)&&item(d.previous)&&typeof d.history_partial==='boolean'&&Number.isInteger(d.skipped)&&n(d.skipped,131072)&&Array.isArray(d.events)&&d.events.length<=50&&d.events.every(e=>keys(e,'event at commit')&&eventTypes.includes(e.event)&&utc(e.at)&&(e.commit===null||commit(e.commit)))&&(d.state==='observed'?d.current!==null:d.current===null&&d.previous===null&&d.events.length===0);
}
function valid(x){
 if(![1,2].includes(x?.schema)||!keys(x,'schema source captured_at host services release production_enabled'+(x.schema===2?' deployment':''))||(x.schema===2&&!validDeployment(x.deployment))||x.source!=='local_operator_snapshot'||x.production_enabled!==false||typeof x.captured_at!=='string'||!/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(x.captured_at)||!Number.isFinite(Date.parse(x.captured_at)))return false;
 const h=x.host;if(!keys(h,'cpu_count load_1m ram_total_mib ram_available_mib swap_used_mib disk_total_mib disk_free_mib')||!Number.isInteger(h.cpu_count)||h.cpu_count<1||h.cpu_count>1024||!n(h.load_1m)||!['ram_total_mib','ram_available_mib','swap_used_mib','disk_total_mib','disk_free_mib'].every(k=>Number.isInteger(h[k])&&n(h[k]))||h.ram_total_mib<=0||h.disk_total_mib<=0||h.ram_available_mib>h.ram_total_mib||h.disk_free_mib>h.disk_total_mib)return false;
 if(!Array.isArray(x.services)||x.services.length!==2||x.services.map(s=>s?.service).sort().join(',')!=='legacy,preview')return false;
 if(!x.services.every(s=>keys(s,'service http state health read_only privileged loopback_only memory_limit_mib')&&(s.http===null||Number.isInteger(s.http)&&s.http>=100&&s.http<=599)&&['running','exited','created','restarting','paused','dead','removing','unknown'].includes(s.state)&&['healthy','unhealthy','starting','none','unknown'].includes(s.health)&&['read_only','privileged','loopback_only'].every(k=>s[k]===null||typeof s[k]==='boolean')&&(s.memory_limit_mib===null||Number.isInteger(s.memory_limit_mib)&&n(s.memory_limit_mib))))return false;
 const r=x.release;return r===null||keys(r,'application_baseline infrastructure_version commit mode')&&r.mode==='offline-preview'&&['application_baseline','infrastructure_version'].every(k=>typeof r[k]==='string'&&/^\d+\.\d+\.\d+$/.test(r[k]))&&typeof r.commit==='string'&&/^[a-f0-9]{40}$/.test(r.commit);
}
function node(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e}
const gib=n=>(n/1024).toFixed(2)+' GiB';
let auditData=null,auditError=false,auditSelection=0;
const auditTypes={"quarantine":{"submitted":"info","scan_no_detection":"info","scan_detected":"critical","scan_error":"high","scan_structure_rejected":"high","review_recorded":"info","review_rejected":"high","payload_expired":"info"},"handoff":{"request_pending":"info","receipt_no_detection":"info","receipt_detected":"critical","receipt_scan_error":"high","receipt_structure_rejected":"high"},"database":{"scan_no_detection":"info","scan_detected":"critical","scan_error":"high","scan_structure_rejected":"high","review_accept":"info","review_reject":"high","version_approved":"info","version_rejected":"high","portal_observation":"info"},"runtime":{"message_limit":"high","frame_navigation":"high","ready_timeout":"warning","session_timeout":"info"},"deployment":{"activated":"info","failed":"high","auto_rollback_verified":"warning"}};
const levels=['info','warning','high','critical'];
const ref=v=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v);
const count=v=>Number.isInteger(v)&&n(v,10000);
function validAudit(x){
 if(!keys(x,'schema source captured_at verification checkpoint_seq event_count counts sources recent_alerts source_completeness publication_authority')||x.schema!==1||x.source!=='offline_audit_summary'||!utc(x.captured_at)||x.source_completeness!==false||x.publication_authority!==false||!count(x.event_count)||!['local_chain_only','external_checkpoint_prefix_match'].includes(x.verification))return false;
 if(x.verification==='local_chain_only'?x.checkpoint_seq!==null:!count(x.checkpoint_seq)||x.checkpoint_seq<1||x.checkpoint_seq>x.event_count)return false;
 if(!keys(x.counts,'info warning high critical')||!Object.values(x.counts).every(count)||Object.values(x.counts).reduce((a,b)=>a+b,0)!==x.event_count)return false;
 if(!x.sources||typeof x.sources!=='object'||Array.isArray(x.sources)||!Object.entries(x.sources).every(([k,v])=>Object.hasOwn(auditTypes,k)&&count(v)&&v>0)||Object.values(x.sources).reduce((a,b)=>a+b,0)!==x.event_count)return false;
 const a=x.recent_alerts;
 if(!Array.isArray(a)||a.length!==Math.min(20,x.counts.high+x.counts.critical)||!a.every(e=>keys(e,'source event severity at subject_ref package_ref')&&Object.hasOwn(auditTypes,e.source)&&Object.hasOwn(auditTypes[e.source],e.event)&&auditTypes[e.source][e.event]===e.severity&&['high','critical'].includes(e.severity)&&Number.isInteger(e.at)&&n(e.at,4102444800)&&ref(e.subject_ref)&&(e.package_ref===null||ref(e.package_ref))))return false;
 return ['high','critical'].every(l=>a.filter(e=>e.severity===l).length<=x.counts[l])&&Object.keys(auditTypes).every(k=>a.filter(e=>e.source===k).length<=(x.sources[k]||0));
}
function renderAudit(){
 const d=auditData;const age=d?(Date.now()-Date.parse(d.captured_at))/1000:null;
 $('securityTitle').textContent=T('보안 관리 센터','Security Center');
 $('securityNotice').textContent=T('독립 감사 요약 파일만 조회합니다. 브라우저는 HMAC이나 파일 출처를 재검증하지 않습니다.','Offline audit summary only. The browser does not reverify the HMAC or file provenance.');
 $('auditLabel').textContent=T('감사 요약 JSON','Audit summary JSON');$('auditClear').textContent=T('초기화','Clear');
 $('auditStatus').textContent=auditError?T('잘못된 감사 요약 — 표시하지 않음','Invalid audit summary — hidden'):!d?T('보안 이벤트 미수집 — 위험 상태를 알 수 없음','No audit data — risk unknown'):T('가져온 요약 (미인증): ','Imported summary (untrusted): ')+d.captured_at+(age>300?T(' · 오래된 정보',' · stale'):age< -60?T(' · 시간 확인 필요',' · clock mismatch'):'');
 $('auditStatus').className=auditError||!d||age>300||age< -60?'warn':'';
 $('auditMetrics').replaceChildren(...levels.map(l=>{const card=node('div',undefined,'metric');card.append(node('small',l.toUpperCase()),node('strong',d?String(d.counts[l]):'—',l==='critical'&&d?.counts[l]>0?'warn':''));return card}));
 const verification=d?(d.verification==='local_chain_only'?T('로컬 연쇄 검사만 보고됨','Local chain check reported'):T('외부 체크포인트 일치 보고됨','Checkpoint prefix match reported')):'—';
 $('auditSources').replaceChildren(...[[T('검증 보고 상태','Reported verification'),verification],[T('총 이벤트','Total events'),d?String(d.event_count):'—'],...Object.keys(auditTypes).map(k=>[k,d&&Object.hasOwn(d.sources,k)?String(d.sources[k]):T('미수집','Not collected')])].flatMap(([k,v])=>[node('dt',k),node('dd',v)]));
 $('alertsTitle').textContent=T('최근 위험 기록 (미해결 건수 아님)','Recent risk records (not open incidents)');
 $('severityLabel').textContent=T('위험 등급','Severity');$('severityFilter').options[0].textContent=T('전체','All');
 const tr=node('tr');for(const t of [T('시간 (UTC)','Time (UTC)'),'Source','Event','Severity','Package ref'])tr.append(node('th',t));$('alertsHead').replaceChildren(tr);
 const rows=(d?.recent_alerts||[]).slice().reverse().filter(e=>$('severityFilter').value==='all'||e.severity===$('severityFilter').value);
 $('alertsRows').replaceChildren(...rows.map(e=>{const row=node('tr');for(const v of [new Date(e.at*1000).toISOString(),e.source,e.event,e.severity,e.package_ref?.slice(0,12)??'—'])row.append(node('td',v));return row}));
 $('auditLimit').textContent=T('최대 20개 위험 기록 · 누락된 원천 및 실패한 RPC의 기록은 확인할 수 없음 · 출시 승인 아님','Up to 20 risk records · source coverage and rejected RPC logs not certified · not release approval');
}
let dbData=null,dbError=false,dbSelection=0;
const dbFields=['tables','rls_tables','views','functions','security_definer','ordinary_role_writable_tables'];
const dbCount=v=>Number.isInteger(v)&&n(v,100000);
function validDb(x){
 if(!keys(x,'schema source environment captured_at migration_count schemas auth_storage_verified backup_restore_verified publication_authority')||x.schema!==1||x.source!=='postgres_catalog_query'||!['unclassified','hosted_catalog','disposable_replay'].includes(x.environment)||!utc(x.captured_at)||(x.migration_count!==null&&!dbCount(x.migration_count))||x.auth_storage_verified!==false||x.backup_restore_verified!==false||x.publication_authority!==false)return false;
 return Array.isArray(x.schemas)&&x.schemas.length===2&&x.schemas.map(r=>r?.schema_name).sort().join(',')==='arena_internal,public'&&x.schemas.every(r=>keys(r,'schema_name '+dbFields.join(' '))&&dbFields.every(k=>dbCount(r[k]))&&r.rls_tables<=r.tables&&r.security_definer<=r.functions&&r.ordinary_role_writable_tables<=r.tables);
}
function renderDb(){
 const d=dbData,age=d?(Date.now()-Date.parse(d.captured_at))/1000:null;
 $('dbTitle').textContent=T('데이터베이스 관리 센터','Database Center');
 $('dbNotice').textContent=T('읽기 전용 카탈로그 요약 · 현재 연결 상태가 아닌 수집 시점의 정보입니다. 환경 분류 및 마이그레이션 수는 제공자가 지정하며 출처는 인증되지 않습니다.','Read-only catalog summary at capture time, not live connectivity. Environment and migration count are operator labels; provenance is unverified.');
 $('dbLabel').textContent=T('DB 카탈로그 JSON','DB catalog JSON');$('dbClear').textContent=T('초기화','Clear');
 $('dbStatus').textContent=dbError?T('잘못된 DB 요약 — 표시하지 않음','Invalid database summary — hidden'):!d?T('DB 정보 미수집 — 현재 상태 미확인','No database data — status unknown'):T('가져온 카탈로그 (미인증): ','Imported catalog (untrusted): ')+d.captured_at+(age>300?T(' · 오래된 정보',' · stale'):age< -60?T(' · 시간 확인 필요',' · clock mismatch'):'');
 $('dbStatus').className=dbError||!d||age>300||age< -60?'warn':'';
 const sum=k=>d?d.schemas.reduce((a,r)=>a+r[k],0):null;
 const table=sum('tables'),rls=sum('rls_tables');
 const metrics=[[T('테이블','Tables'),table],[T('RLS 적용','RLS enabled'),d?rls+' / '+table:null],[T('함수','Functions'),sum('functions')],[T('일반 역할 직접 쓰기 가능 테이블','Ordinary-role writable tables'),sum('ordinary_role_writable_tables')]];
 $('dbMetrics').replaceChildren(...metrics.map(([k,v])=>{const c=node('div',undefined,'metric');c.append(node('small',k),node('strong',v==null?'—':String(v)));return c}));
 const env=d?({unclassified:T('미분류','Unclassified'),hosted_catalog:T('운영 DB 카탈로그 (제공자 분류)','Hosted catalog (operator label)'),disposable_replay:T('독립 복원 DB (제공자 분류)','Disposable replay (operator label)')}[d.environment]):'—';
 $('dbDetails').replaceChildren(...[[T('환경','Environment'),env],[T('마이그레이션 수','Migration count'),d?.migration_count==null?T('미수집','Not collected'):String(d.migration_count)],[T('Auth / Storage 통합','Auth / Storage integration'),T('미검증','Not verified')],[T('실제 백업 복구','Backup restore'),T('미검증','Not verified')]].flatMap(([k,v])=>[node('dt',k),node('dd',v)]));
 const head=node('tr');for(const h of ['Schema',T('테이블','Tables'),'RLS','Views','Functions','SECURITY DEFINER',T('직접 쓰기','Direct writes')])head.append(node('th',h));$('dbHead').replaceChildren(head);
 $('dbRows').replaceChildren(...['public','arena_internal'].map(k=>{const r=d?.schemas.find(v=>v.schema_name===k),tr=node('tr');for(const v of [k,...dbFields.map(f=>r?.[f]??'—')])tr.append(node('td',String(v)));return tr}));
 $('dbLimit').textContent=T('RLS 활성화 및 테이블 권한 통계는 RPC, 열 단위 권한, 뷰, 세션, 정책 및 실제 사용자 접근 검증을 대체하지 않습니다. 출시 승인 아님.','RLS and table grants do not verify RPCs, column privileges, views, sessions, policies or real user access. Not release approval.');
}
const incidentLabels={
 missing:['미수집','Missing','승인된 방식으로 스냅샷 수집','Collect an authorized snapshot'],
 stale:['오래된 스냅샷','Stale snapshot','최신 정보 수집 후 재확인','Collect fresh evidence'],
 clock_mismatch:['수집 시간 불일치','Clock mismatch','서버 및 수집 시간 확인','Check clock and capture time'],
 ram_available_pct:['가용 RAM 부족','Low available RAM','프로세스별 사용량 확인','Inspect process memory'],
 disk_free_pct:['가용 디스크 부족','Low free disk','사용량 및 보관 정책 확인','Review usage and retention'],
 load_per_core:['코어당 평균 부하 증가','High load per core','CPU 및 I/O 상태 확인','Inspect CPU and I/O'],
 swap_used:['Swap 사용 관측','Swap use observed','메모리 압박 여부 확인','Review memory pressure'],
 http_unknown:['HTTP 응답 미확인','HTTP unknown','서버 내부 HTTP 재검증','Recheck loopback HTTP'],
 http_non200:['HTTP 응답 이상','Unexpected HTTP status','서비스 로그와 상태 확인','Inspect service status and logs'],
 container_unknown:['컨테이너 상태 미확인','Container unknown','읽기 전용 Docker 조회','Read-only Docker inspection'],
 container_not_running:['컨테이너 미실행','Container not running','종료 원인 확인','Investigate exit cause'],
 unhealthy:['Health 검사 실패','Unhealthy container','Health 로그 확인','Inspect health logs'],
 health_unverified:['Health 미확인','Health unverified','상태 재수집','Recollect state'],
 control_unknown:['보안 설정 미확인','Control unknown','설정 재확인','Recheck configuration'],
 control_mismatch:['보안 설정 기준 불일치','Control mismatch','승인된 설정과 비교','Compare approved configuration'],
 manifest_failed:['파일 무결성 검사 실패','Manifest check failed','배포 파일과 승인본 비교','Compare approved release'],
 rollback_unknown:['이전 릴리스 미확인','Rollback candidate unknown','이전 릴리스 검증','Verify previous release'],
 release_unknown:['HTTP 활성 버전 미확인','Active HTTP release unknown','release.json 재확인','Recheck release.json'],
 release_mismatch:['활성 버전 불일치','Active release mismatch','배포 상태 비교','Compare deployment state'],
 history_partial:['일부 배포 이력 미수집','Partial deployment history','전체 이력 별도 확인','Review full history separately'],
 historical_failed:['과거 배포 실패','Historical deployment failure','이력 및 당시 조치 확인','Review historical response'],
 historical_pre_health_failed:['과거 사전 Health 실패','Historical pre-health failure','이력 확인','Review history'],
 historical_auto_rollback_verified:['과거 자동 복구 검증','Historical rollback verification','현재 상태 별도 검증','Verify current state separately'],
 audit_partial:['감사 원천 완전성 미검증','Audit coverage unverified','누락 원천 및 인증 검토','Review source coverage and authentication'],
 historical_security_events:['과거 위험 보안 이벤트','Historical security events','개별 기록 및 조치 확인','Review records and response'],
 rls_gap:['RLS 미적용 테이블 관측','RLS coverage gap','정책과 환경 재검증','Verify policies and environment'],
 direct_writes:['일반 역할 직접 쓰기 권한 관측','Ordinary-role write grants','권한 및 환경 재검증','Verify grants and environment'],
 db_integration_unverified:['DB 통합 검증 미완료','DB integration unverified','Auth·Storage·복구 검증','Verify Auth, Storage and restore']
};
function renderIncidents(){
 const result=IncidentRules.assess({host:data,audit:auditData,db:dbData});
 $('incidentTitle').textContent=T('장애 및 위험 관리','Incident Center');
 $('incidentNotice').textContent=T('가져온 자료 기반의 관측 결과입니다. 실제 장애 확정 또는 실시간 모니터링이 아닙니다.','Findings from imported evidence, not confirmed incidents or live monitoring.');
 $('incidentMetrics').replaceChildren(...['critical','high','warning','unknown'].map(k=>{const c=node('div',undefined,'metric');c.append(node('small',k.toUpperCase()),node('strong',String(result.counts[k])));return c}));
 $('incidentCoverage').textContent=T('수집 상태: ','Coverage: ')+Object.entries(result.coverage).map(([k,v])=>k+'='+v).join(' · ');
 $('incidentLabel').textContent=T('분류','Classification');
 ['전체','위험 관측','미확인','과거 이력'].forEach((v,i)=>$('incidentFilter').options[i].textContent=T(v,['All','Risk findings','Unknown','History'][i]));
 const ht=node('tr');for(const x of [T('등급','Severity'),T('출처','Source'),T('관측 항목','Finding'),T('근거','Evidence'),T('권장 조치','Suggested check')])ht.append(node('th',x));$('incidentHead').replaceChildren(ht);
 const filter=$('incidentFilter').value;
 $('incidentRows').replaceChildren(...result.findings.filter(f=>filter==='all'||filter==='risk'&&['critical','high','warning'].includes(f.severity)||filter==='unknown'&&f.severity==='unknown'||filter==='info'&&f.severity==='info').map(f=>{
   const label=incidentLabels[f.kind],row=node('tr');row.dataset.kind=f.kind;
   for(const x of [f.severity.toUpperCase(),f.source,T(label[0],label[1]),[f.at,f.detail].filter(v=>v!=null).join(' · ')||'—',T(label[2],label[3])])row.append(node('td',x));
   return row;
 }));
 $('incidentLimit').textContent=T('관측 건수이며 실제 미해결 사고 수가 아닙니다. 5분 초과 자료의 위험 신호는 미확인으로 분류합니다. 자동 조치·알림·저장 없음.','Counts are findings, not open incidents. Evidence older than 5 minutes is classified as unknown. No automatic actions, alerts or persistence.');
}
let resourceData=null,resourceError=false,resourceSelection=0;
const resFields='hour samples load_per_core_avg ram_available_pct_min disk_free_pct_min swap_used_mib_max legacy_healthy legacy_known preview_healthy preview_known';
function validResource(x){
 if(!keys(x,'schema source captured_at start end interval_seconds retention_days samples buckets continuous_uptime_verified')||x.schema!==1||x.source!=='local_resource_history'||!utc(x.captured_at)||!utc(x.start)||!utc(x.end)||x.interval_seconds!==300||x.retention_days!==30||x.continuous_uptime_verified!==false||!Number.isInteger(x.samples)||!n(x.samples,8640)||!Array.isArray(x.buckets)||x.buckets.length>721)return false;
 const start=Date.parse(x.start)/1000,end=Date.parse(x.end)/1000,cap=Date.parse(x.captured_at)/1000;
 if(start<0||end%300!==0||end-start!==30*86400-300||cap<end||cap>=end+300)return false;
 let prior=-1,total=0;
 for(const b of x.buckets){
  if(!keys(b,resFields)||!utc(b.hour))return false;
  const t=Date.parse(b.hour)/1000;
  if(t%3600!==0||t<=prior||t<Math.floor(start/3600)*3600||t>Math.floor(end/3600)*3600||!Number.isInteger(b.samples)||b.samples<1||b.samples>12||!n(b.load_per_core_avg,100000)||!n(b.ram_available_pct_min,100)||!n(b.disk_free_pct_min,100)||!Number.isInteger(b.swap_used_mib_max)||!n(b.swap_used_mib_max))return false;
  const available=(Math.min(t+3300,end)-Math.max(t,start))/300+1;
  if(b.samples>available)return false;
  for(const s of ['legacy','preview'])if(!Number.isInteger(b[s+'_healthy'])||!Number.isInteger(b[s+'_known'])||b[s+'_healthy']<0||b[s+'_healthy']>b[s+'_known']||b[s+'_known']>b.samples)return false;
  prior=t;total+=b.samples;
 }
 return total===x.samples;
}
function resourceChart(label,rows,field,max,threshold,start,end){
 const box=node('div',undefined,'metric');box.append(node('small',label));
 if(!rows.length){box.append(node('p','—'));return box}
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
 svg.setAttribute('viewBox','0 0 320 112');svg.setAttribute('class','trend-chart');svg.setAttribute('role','img');svg.setAttribute('aria-label',label);
 function el(tag,attrs,text){const e=document.createElementNS(svg.namespaceURI,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,String(v));if(text!=null)e.textContent=text;svg.append(e);return e}
 el('line',{x1:30,y1:90,x2:310,y2:90,stroke:'#8295aa'});
 el('line',{x1:30,y1:10,x2:30,y2:90,stroke:'#8295aa'});
 el('text',{x:2,y:14,fill:'#9baec4','font-size':9},String(max));el('text',{x:12,y:90,fill:'#9baec4','font-size':9},'0');
 const y=v=>90-80*v/max;
 if(threshold!==null&&threshold<=max)el('line',{x1:30,y1:y(threshold),x2:310,y2:y(threshold),stroke:'#ffca83','stroke-dasharray':'4 4'});
 for(const b of rows)el('circle',{cx:30+280*(Date.parse(b.hour)-start)/Math.max(1,end-start),cy:y(b[field]),r:2,fill:'#b7ea91'});
 el('text',{x:30,y:105,fill:'#9baec4','font-size':9},new Date(start).toISOString().slice(5,10));
 el('text',{x:285,y:105,fill:'#9baec4','font-size':9},new Date(end).toISOString().slice(5,10));
 box.append(svg);return box;
}
function renderResource(){
 const d=resourceData;
 $('resourceTitle').textContent=T('서버 자원 이력','Resource History');
 $('resourceNotice').textContent=T('5분 단위 로컬 관측을 시간별로 집계합니다. 실시간 모니터링이 아니며 누락 시간은 보간하지 않습니다.','Hourly aggregation of five-minute local observations. Not live monitoring; gaps are not interpolated.');
 $('resourceLabel').textContent=T('자원 이력 JSON','Resource history JSON');$('resourceClear').textContent=T('초기화','Clear');
 const age=d?(Date.now()-Date.parse(d.captured_at))/1000:null;
 $('resourceStatus').textContent=resourceError?T('잘못된 이력 — 표시하지 않음','Invalid resource history — hidden'):!d?T('자원 이력 미수집','No resource history'):T('가져온 이력 (미인증): ','Imported history (untrusted): ')+d.captured_at+(age>300?T(' · 오래된 정보',' · stale'):age< -60?T(' · 시간 확인 필요',' · clock mismatch'):'');
 $('rangeLabel').textContent=T('조회 기간','Period');
 // Filter relative to capture time, never to an implied live clock.
 const end=d?Math.floor(Date.parse(d.end)/3600000)*3600000:0,hours=Number($('resourceRange').value),start=end-(hours-1)*3600000;
 const rows=(d?.buckets||[]).filter(b=>Date.parse(b.hour)>=start&&Date.parse(b.hour)<=end);
 const total=rows.reduce((a,b)=>a+b.samples,0);
 const ratio=s=>{const known=rows.reduce((a,b)=>a+b[s+'_known'],0),good=rows.reduce((a,b)=>a+b[s+'_healthy'],0);return known?good+'/'+known+' ('+(100*good/known).toFixed(1)+'%)':'—'};
 const m=[[T('수집 표본','Observed samples'),d?total:'—'],[T('Legacy 정상 관측 / 확인 가능','Legacy healthy / known'),ratio('legacy')],[T('Preview 정상 관측 / 확인 가능','Preview healthy / known'),ratio('preview')],[T('관측 시간 구간','Observed hourly buckets'),d?rows.length+' / '+hours:'—']];
 $('resourceMetrics').replaceChildren(...m.map(([k,v])=>{const b=node('div',undefined,'metric');b.append(node('small',k),node('strong',String(v)));return b}));
 const maxLoad=Math.max(2,...rows.map(r=>Math.ceil(r.load_per_core_avg)));
 $('resourceCharts').replaceChildren(resourceChart(T('코어당 평균 부하','Mean load per core'),rows,'load_per_core_avg',maxLoad,1,start,end),resourceChart(T('최저 가용 RAM %','Minimum available RAM %'),rows,'ram_available_pct_min',100,20,start,end),resourceChart(T('최저 가용 디스크 %','Minimum free disk %'),rows,'disk_free_pct_min',100,20,start,end),resourceChart(T('최대 Swap MiB','Maximum swap MiB'),rows,'swap_used_mib_max',Math.max(1,...rows.map(r=>r.swap_used_mib_max)),null,start,end));
 const tr=node('tr');for(const k of [T('시간 UTC','Hour UTC'),T('표본','Samples'),'Load/core','RAM min %','Disk min %','Swap max MiB','Legacy good/known','Preview good/known'])tr.append(node('th',k));$('resourceHead').replaceChildren(tr);
 $('resourceRows').replaceChildren(...rows.slice().reverse().slice(0,48).map(b=>{const tr=node('tr');for(const v of [b.hour,b.samples,b.load_per_core_avg,b.ram_available_pct_min,b.disk_free_pct_min,b.swap_used_mib_max,b.legacy_healthy+'/'+b.legacy_known,b.preview_healthy+'/'+b.preview_known])tr.append(node('td',String(v)));return tr}));
 $('resourceLimit').textContent=T('그래프는 관측된 시간만 표시 · 표는 최근 최대 48시간 구간 · 정상 관측 비율은 연속 가동률(SLA)이 아님 · 예약 수집 여부는 확인되지 않음','Charts show observed hours only; table shows up to 48 latest buckets. Healthy observation ratio is not continuous uptime/SLA. Scheduling status unverified.');
}

let backupData=null,backupError=false,backupSelection=0;
const backupId=v=>typeof v==='string'&&/^backup-\d{8}T\d{6}Z-[a-f0-9]{12}$/.test(v);
const backupBytes=v=>Number.isInteger(v)&&n(v,503316480);
function validBackup(x){
 if(!keys(x,'schema source captured_at storage_state max_sets max_bytes sets total_bytes schedule schedule_enabled_verified production_db_included offsite_verified')||x.schema!==1||x.source!=='local_backup_summary'||!utc(x.captured_at)||!['observed','unavailable'].includes(x.storage_state)||x.max_sets!==5||x.max_bytes!==503316480||x.schedule_enabled_verified!==false||x.production_db_included!==false||x.offsite_verified!==false||!Array.isArray(x.sets)||x.sets.length>5)return false;
 if(x.storage_state==='unavailable'&&(x.sets.length!==0||x.total_bytes!==null))return false;
 if(!x.sets.every(b=>keys(b,'id bytes integrity resource_samples')&&backupId(b.id)&&(b.bytes===null||backupBytes(b.bytes)&&b.bytes<=100663296)&&['failed','local_manifest_match','supplied_digest_match'].includes(b.integrity)&&(b.integrity==='failed'?b.resource_samples===null:b.bytes!==null&&Number.isInteger(b.resource_samples)&&n(b.resource_samples,8640))))return false;
 if(new Set(x.sets.map(b=>b.id)).size!==x.sets.length)return false;
 if(x.storage_state==='observed'&&x.total_bytes!==(x.sets.every(b=>b.bytes!==null)?x.sets.reduce((a,b)=>a+b.bytes,0):null))return false;
 const s=x.schedule;return s===null||keys(s,'attempt_at status last_success_id')&&utc(s.attempt_at)&&['running','verified','quota_blocked','failed'].includes(s.status)&&(s.last_success_id===null||backupId(s.last_success_id))&&(s.status!=='verified'||s.last_success_id!==null);
}
function renderBackup(){
 const d=backupData,observed=d?.storage_state==='observed',age=d?(Date.now()-Date.parse(d.captured_at))/1000:null;
 $('backupTitle').textContent=T('백업 및 복구 센터','Backup & Recovery Center');
 $('backupNotice').textContent=T('로컬 요약 파일의 관측 정보입니다. 복구 훈련 기록과 현재 파일 검사 결과를 구분하며 출처는 인증되지 않습니다.','Imported local summary, not live status. Historical recovery receipts differ from current integrity checks; provenance unverified.');
 $('backupLabel').textContent=T('백업 요약 JSON','Backup summary JSON');$('backupClear').textContent=T('초기화','Clear');
 $('backupStatus').textContent=backupError?T('잘못된 백업 요약 — 표시하지 않음','Invalid backup summary — hidden'):!d?T('백업 정보 미수집','No backup data'):T('가져온 요약 (미인증): ','Imported backup summary (untrusted): ')+d.captured_at+(age>300?T(' · 오래된 정보',' · stale'):age< -60?T(' · 시간 확인 필요',' · clock mismatch'):'');
 const mib=v=>(v/1048576).toFixed(2)+' MiB';
 const rows=d?.sets||[];
 const metrics=[[T('보관 세트','Stored sets'),observed?rows.length+' / 5':'—'],[T('논리 파일 용량','Logical bytes'),d?.total_bytes==null?'—':mib(d.total_bytes)+' / 480 MiB'],[T('검사 실패','Failed checks'),observed?rows.filter(x=>x.integrity==='failed').length:'—'],[T('제공된 해시 일치','Supplied digest matches'),observed?rows.filter(x=>x.integrity==='supplied_digest_match').length:'—']];
 $('backupMetrics').replaceChildren(...metrics.map(([k,v])=>{const c=node('div',undefined,'metric');c.append(node('small',k),node('strong',String(v)));return c}));
 const sc=d?.schedule;
 const labels={running:T('진행 또는 중단 기록','Running or interrupted receipt'),verified:T('복구 훈련 성공 기록','Successful drill receipt'),quota_blocked:T('보관 한도 차단','Quota blocked'),failed:T('실패 기록','Failed receipt')};
 const last=sc?.last_success_id,match=last?rows.find(r=>r.id===last):null;
 const details=[[T('저장소 수집','Inventory'),observed?T('수집됨','Observed'):T('미확인','Unknown')],[T('예약 실행 활성화','Timer enabled'),T('미확인','Unknown')],[T('최근 자동 실행 기록','Latest scheduled receipt'),sc?labels[sc.status]+' · '+sc.attempt_at:'—'],[T('최근 성공 백업 참조','Last successful backup reference'),last??'—'],[T('성공 참조의 현재 목록 존재','Successful reference in current inventory'),last&&observed?(match?T('있음','Present'):T('없음','Absent')):'—'],[T('운영 DB 백업','Production DB backup'),T('미포함','Not included')],[T('외부 저장소','Offsite recovery'),T('미검증','Not verified')]];
 $('backupDetails').replaceChildren(...details.flatMap(([k,v])=>[node('dt',k),node('dd',v)]));
 const h=node('tr');for(const v of ['Backup ID',T('용량','Size'),T('파일 검사','Integrity'),T('자원 표본','Resource samples')])h.append(node('th',v));$('backupHead').replaceChildren(h);
 const integrity={failed:T('검사 실패','Check failed'),local_manifest_match:T('로컬 매니페스트 일치','Local manifest match'),supplied_digest_match:T('제공된 해시 일치','Supplied digest match')};
 $('backupRows').replaceChildren(...rows.map(r=>{const tr=node('tr');for(const v of [r.id,r.bytes===null?'—':mib(r.bytes),integrity[r.integrity],r.resource_samples??'—'])tr.append(node('td',String(v)));return tr}));
 $('backupLimit').textContent=T('최대 5세트 · 자동 삭제 없음 · 같은 서버 내 복구 훈련은 재해 복구 또는 실제 RTO를 보장하지 않습니다. 예약 실행 및 운영 DB는 별도 검증 필요.','Maximum 5 sets; no automatic deletion. Same-host copy drills do not prove disaster recovery or actual RTO. Timer and production DB require separate verification.');
}

function render(){
 $('mcpLink').textContent=T('MCP 관리 센터','MCP Management Center');
 $('opsLink').textContent=T('AI 운영 센터','AI Operations Center');
 document.documentElement.lang=lang?'en':'ko';$('lang').textContent=lang?'한국어':'English';
 $('title').textContent=T('인프라 관리 센터','Infrastructure Center');$('intro').textContent=T('관리자가 수동으로 수집한 상태 스냅샷을 조회합니다. 실시간 연결이나 관리자 인증 기능은 없습니다.','Inspect a manually collected operator snapshot. No live connection or administrator authentication.');
 $('importTitle').textContent=T('서버 스냅샷 불러오기','Import server snapshot');$('importNote').textContent=T('로컬 JSON만 읽으며 업로드·저장하지 않습니다. 출처와 내용은 인증되지 않습니다.','Read local JSON only; no upload or persistence. Snapshot origin and contents are not authenticated.');
 $('clear').textContent=T('초기화','Clear');$('servicesTitle').textContent=T('서비스 상태','Service status');$('releaseTitle').textContent=T('활성 배포','Active release');$('gatesTitle').textContent=T('출시 승인 미완료 항목','Open release gates');
 const age=data?(Date.now()-Date.parse(data.captured_at))/1000:null;
 $('status').textContent=error?T('잘못된 스냅샷: 데이터를 표시하지 않습니다.','Invalid snapshot: no data shown.'):data?T('수동 스냅샷: ','Manual snapshot: ')+data.captured_at+(age>300?T(' · 오래된 정보',' · stale'):age< -60?T(' · 시간 확인 필요',' · clock mismatch'):T(' · 최근 수집',' · recent')):T('스냅샷 미등록 — 실제 서버 상태를 알 수 없습니다.','No snapshot — actual server status unknown.');
 $('status').className=error||age!==null&&(age>300||age< -60)?'warn':'';
 const h=data?.host;
 const metrics=[[T('CPU 코어 / 1분 부하','CPU cores / 1m load'),h?h.cpu_count+' / '+h.load_1m:'—'],[T('가용 RAM','Available RAM'),h?gib(h.ram_available_mib)+' / '+gib(h.ram_total_mib):'—'],[T('가용 디스크','Free disk'),h?gib(h.disk_free_mib)+' / '+gib(h.disk_total_mib):'—'],[T('Swap 사용','Swap used'),h?gib(h.swap_used_mib):'—']];
 $('metrics').replaceChildren(...metrics.map(([label,value])=>{const div=node('div',undefined,'metric');div.append(node('small',label),node('strong',value));return div}));
 const tr=node('tr');for(const title of [T('서비스','Service'),'HTTP',T('상태','State'),T('Health','Health'),'Read-only','Privileged','Loopback','RAM limit'])tr.append(node('th',title));$('head').replaceChildren(tr);
 $('services').replaceChildren(...['legacy','preview'].map(id=>{const s=data?.services.find(s=>s.service===id);const row=node('tr');const flag=v=>v===null||v===undefined?'—':v?'Yes':'No';for(const val of [id,s?.http??'—',s?.state??'—',s?.health??'—',flag(s?.read_only),flag(s?.privileged),flag(s?.loopback_only),s?.memory_limit_mib==null?'—':s.memory_limit_mib+' MiB'])row.append(node('td',String(val)));return row}));
 const release=data?.release;const fields=[['Application',release?.application_baseline],['Infrastructure',release?.infrastructure_version],['Commit',release?.commit],['Mode',release?.mode]];$('release').replaceChildren(...fields.flatMap(([k,v])=>[node('dt',k),node('dd',v??'—')]));
 $('gates').replaceChildren(...[T('실제 Supabase Staging 및 Auth/Storage 검증','Full Supabase staging and Auth/Storage verification'),T('실제 게임 보안 모듈 운영 연동','Live game security module integration'),T('승인된 브라우저 접속 및 HTTPS','Approved browser access and HTTPS'),T('SSH 및 방화벽 통제','SSH and firewall controls'),T('실제 사용자 및 외부 게임 안전성 검증','Real user and external game safety validation')].map(x=>node('li',x)));
 const d=data?.deployment;
 $('deployTitle').textContent=T('배포 관리','Deployment Center');
 $('deployNotice').textContent=T('매니페스트 일치 여부는 로컬 파일 검사 결과입니다. Git 원본 인증이나 실제 롤백 성공을 보장하지 않습니다.','Manifest consistency is a local file check, not proof of Git provenance or successful rollback.');
 const state=d?.state==='observed'?T('수집 완료','Observed'):T('미확인','Unknown');
 const show=r=>r?(r.application??'—')+' · '+r.commit.slice(0,12)+' · '+(r.integrity==='manifest_match'?T('매니페스트 일치','Manifest match'):T('검증 실패','Check failed')):'—';
 const match=d?.current&&data?.release?(d.current.commit===data.release.commit?T('일치','Matches'):T('불일치','Mismatch')):T('미확인','Unknown');
 $('deployState').replaceChildren(...[[T('수집 상태','Collection'),state],[T('현재 릴리스','Current release'),show(d?.current)],[T('이전 릴리스','Previous release'),show(d?.previous)],[T('HTTP 활성 커밋 비교','HTTP active commit'),match]].flatMap(([k,v])=>[node('dt',k),node('dd',v)]));
 $('historyTitle').textContent=T('최근 배포 이력','Recent deployment history');
 $('historyLabel').textContent=T('이벤트 필터','Event filter');
 $('historyFilter').options[0].textContent=T('전체','All');$('historyFilter').options[1].textContent=T('오류 및 복구','Failures and recovery');
 const ht=node('tr');for(const title of [T('시간 (UTC)','Time (UTC)'),T('이벤트','Event'),'Commit'])ht.append(node('th',title));$('historyHead').replaceChildren(ht);
 const events=(d?.events||[]).slice().reverse().filter(e=>$('historyFilter').value==='all'||['failed','auto_rollback_verified','pre_health_failed'].includes(e.event));
 $('historyRows').replaceChildren(...events.map(e=>{const row=node('tr');for(const v of [e.at,e.event,e.commit?.slice(0,12)??'—'])row.append(node('td',v));return row}));
 $('historyNote').textContent=d?.state!=='observed'?T('배포 정보 미수집','No deployment data'):T('최근 최대 50건 · 수동 롤백은 일반 활성화 이벤트로 기록될 수 있음','Up to 50 recent events · manual rollback may appear as ordinary activation')+(d.history_partial?T(' · 일부 이력만 표시 / 누락 가능',' · partial history / possible omissions'):'')+' · '+T('제외된 행','Skipped rows')+': '+d.skipped;
 renderAudit();
 renderDb();
 renderIncidents();
 renderResource();
 renderBackup();
 $('footer').textContent=T('읽기 전용 오프라인 미리보기 · 배포, 롤백, 서버 설정 변경 기능 없음 · 공개 서비스 운영 승인 아님','Read-only offline preview · no deploy, rollback or host changes · not production approval');
}
$('backupClear').onclick=()=>{backupSelection++;backupData=null;backupError=false;$('backupFile').value='';renderBackup()};
$('backupFile').onchange=async()=>{const id=++backupSelection;backupData=null;backupError=false;const f=$('backupFile').files[0];if(!f){renderBackup();return}try{if(f.size>16384)throw Error();const x=JSON.parse(await f.text());if(!validBackup(x))throw Error();if(id!==backupSelection)return;backupData=x}catch{if(id!==backupSelection)return;backupError=true}renderBackup()};
$('resourceRange').onchange=renderResource;
$('resourceClear').onclick=()=>{resourceSelection++;resourceData=null;resourceError=false;$('resourceFile').value='';renderResource()};
$('resourceFile').onchange=async()=>{const id=++resourceSelection;resourceData=null;resourceError=false;const f=$('resourceFile').files[0];if(!f){renderResource();return}try{if(f.size>524288)throw Error();const x=JSON.parse(await f.text());if(!validResource(x))throw Error();if(id!==resourceSelection)return;resourceData=x}catch{if(id!==resourceSelection)return;resourceError=true}renderResource()};
$('incidentFilter').onchange=renderIncidents;
$('dbClear').onclick=()=>{dbSelection++;dbData=null;dbError=false;$('dbFile').value='';renderDb();renderIncidents()};
$('dbFile').onchange=async()=>{const id=++dbSelection;dbData=null;dbError=false;const f=$('dbFile').files[0];if(!f){renderDb();renderIncidents();return}try{if(f.size>16384)throw Error();const x=JSON.parse(await f.text());if(!validDb(x))throw Error();if(id!==dbSelection)return;dbData=x}catch{if(id!==dbSelection)return;dbError=true}renderDb();renderIncidents()};
$('severityFilter').onchange=renderAudit;
$('auditClear').onclick=()=>{auditSelection++;auditData=null;auditError=false;$('auditFile').value='';renderAudit();renderIncidents()};
$('auditFile').onchange=async()=>{const id=++auditSelection;auditData=null;auditError=false;const f=$('auditFile').files[0];if(!f){renderAudit();renderIncidents();return}try{if(f.size>32768)throw Error();const x=JSON.parse(await f.text());if(!validAudit(x))throw Error();if(id!==auditSelection)return;auditData=x}catch{if(id!==auditSelection)return;auditError=true}renderAudit();renderIncidents()};
$('historyFilter').onchange=render;
$('lang').onclick=()=>{lang=1-lang;window.AGNLanguage.set(lang?'en':'ko');render()};
$('clear').onclick=()=>{selection++;data=null;error=false;$('file').value='';render()};
$('file').onchange=async()=>{const id=++selection;data=null;error=false;const file=$('file').files[0];if(!file){render();return}try{if(file.size>65536)throw Error();const x=JSON.parse(await file.text());if(!valid(x))throw Error();if(id!==selection)return;data=x}catch{if(id!==selection)return;error=true}render()};
render();setInterval(render,30000);
