'use strict';
const $=id=>document.getElementById(id);
let lang=0,data=null,error=false,selection=0;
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
function render(){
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
 $('footer').textContent=T('읽기 전용 오프라인 미리보기 · 배포, 롤백, 서버 설정 변경 기능 없음 · 공개 서비스 운영 승인 아님','Read-only offline preview · no deploy, rollback or host changes · not production approval');
}
$('severityFilter').onchange=renderAudit;
$('auditClear').onclick=()=>{auditSelection++;auditData=null;auditError=false;$('auditFile').value='';renderAudit()};
$('auditFile').onchange=async()=>{const id=++auditSelection;auditData=null;auditError=false;const f=$('auditFile').files[0];if(!f){renderAudit();return}try{if(f.size>32768)throw Error();const x=JSON.parse(await f.text());if(!validAudit(x))throw Error();if(id!==auditSelection)return;auditData=x}catch{if(id!==auditSelection)return;auditError=true}renderAudit()};
$('historyFilter').onchange=render;
$('lang').onclick=()=>{lang=1-lang;render()};
$('clear').onclick=()=>{selection++;data=null;error=false;$('file').value='';render()};
$('file').onchange=async()=>{const id=++selection;data=null;error=false;const file=$('file').files[0];if(!file){render();return}try{if(file.size>65536)throw Error();const x=JSON.parse(await file.text());if(!valid(x))throw Error();if(id!==selection)return;data=x}catch{if(id!==selection)return;error=true}render()};
render();setInterval(render,30000);
