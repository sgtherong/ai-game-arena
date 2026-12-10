'use strict';
const $=id=>document.getElementById(id);
let lang=window.AGNLanguage.get()==='en',report=null,error=false,selection=0,assistantTopic=null,assistantUnsupported=false;
const T=(ko,en)=>lang?en:ko;
const keys=(x,k)=>x!==null&&typeof x==='object'&&!Array.isArray(x)&&Object.keys(x).sort().join(' ')===k.split(' ').sort().join(' ');
const utc=x=>typeof x==='string'&&/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString()===x.replace('Z','.000Z');
const int=(v,a,b)=>Number.isInteger(v)&&v>=a&&v<=b;
const bool=v=>v===null||typeof v==='boolean';
const between=(x,a,b)=>typeof x==='number'&&Number.isFinite(x)&&x>=a&&x<=b;
const stamp=(v,at)=>utc(v)&&Date.parse(v)<=Date.parse(at)+30000;
const fresh=(v,ttl)=>{const age=(Date.now()-Date.parse(v))/1000;return age>=-30&&age<=ttl};
const HEALTH=['healthy','degraded','unknown'];
const STATES=['running','exited','created','restarting','paused','dead','removing','unknown'];
function valid(x){
 const optional=Object.hasOwn(x??{},'rotation');
 if(!keys(x,'schema source captured_at live production_access infrastructure backup mcp'+(optional?' rotation':''))||x.schema!==1||x.source!=='local_operations_report'||!utc(x.captured_at)||x.live!==false||x.production_access!==false)return false;
 const i=x.infrastructure,b=x.backup,m=x.mcp,r=x.rotation;
 if(i!==null&&(!keys(i,'captured_at health application cpu_count load_1m ram_total_mib ram_available_mib disk_total_mib disk_free_mib services')||!stamp(i.captured_at,x.captured_at)||!HEALTH.includes(i.health)||!(i.application===null||typeof i.application==='string'&&/^\d{1,6}\.\d{1,6}\.\d{1,6}$/.test(i.application))||!int(i.cpu_count,1,1024)||!between(i.load_1m,0,100000)||!int(i.ram_total_mib,1,1e9)||!int(i.ram_available_mib,0,i.ram_total_mib)||!int(i.disk_total_mib,1,1e9)||!int(i.disk_free_mib,0,i.disk_total_mib)||!Array.isArray(i.services)||i.services.length!==2||!i.services.every((v,n)=>keys(v,'service http state health read_only privileged loopback_only memory_limit_mib')&&v.service===['legacy','preview'][n]&&(v.http===null||int(v.http,100,599))&&STATES.includes(v.state)&&['healthy','unhealthy','starting','none','unknown'].includes(v.health)&&['read_only','privileged','loopback_only'].every(k=>bool(v[k]))&&(v.memory_limit_mib===null||int(v.memory_limit_mib,1,1e9)))))return false;
 if(i!==null){
  const bad=i.services.some(v=>(v.http!==null&&v.http!==200)||!['running','unknown'].includes(v.state)||v.health==='unhealthy'||v.privileged===true||v.read_only===false||v.loopback_only===false);
  const good=i.services.every(v=>v.http===200&&v.state==='running'&&v.health==='healthy'&&v.privileged===false&&v.read_only===true&&v.loopback_only===true);
  if(i.health!==(bad?'degraded':good?'healthy':'unknown'))return false;
 }
 if(b!==null&&(!keys(b,'captured_at count max_sets total_bytes max_bytes failed schedule_receipt timer_active offsite_verified production_db_included')||!stamp(b.captured_at,x.captured_at)||!int(b.count,0,5)||b.max_sets!==5||b.max_bytes!==503316480||!(b.total_bytes===null||int(b.total_bytes,0,b.count*100663296))||!int(b.failed,0,b.count)||b.timer_active!==null||b.offsite_verified!==false||b.production_db_included!==false||!(b.schedule_receipt===null||keys(b.schedule_receipt,'status attempt_at')&&['running','verified','quota_blocked','failed'].includes(b.schedule_receipt.status)&&stamp(b.schedule_receipt.attempt_at,x.captured_at))))return false;
 if(m!==null&&(!keys(m,'captured_at registered passed remote_enabled paid_api_used')||!stamp(m.captured_at,x.captured_at)||m.registered!==6||!int(m.passed,0,6)||m.remote_enabled!==false||m.paid_api_used!==false))return false;
 if(optional){
  const explicit=Object.hasOwn(r??{},'archive_max');
  const fields='captured_at archive_count archive_bytes daily weekly monthly next_backup_ready independent_verified_at physical_offsite_verified';
  if(!keys(r,fields+(explicit?' archive_max':''))||(explicit&&![5,10].includes(r.archive_max))||!stamp(r.captured_at,x.captured_at)||!int(r.archive_count,0,explicit?10:5)||!int(r.archive_bytes,0,r.archive_count*100663296)||!int(r.daily,0,7)||!int(r.weekly,0,4)||!int(r.monthly,0,3)||typeof r.next_backup_ready!=='boolean'||!((r.independent_verified_at===null)||(utc(r.independent_verified_at)&&r.independent_verified_at<=r.captured_at))||r.physical_offsite_verified!==false)return false;
 }
 return true;
}
function node(tag,value,cls){const n=document.createElement(tag);if(value!==undefined)n.textContent=String(value);if(cls)n.className=cls;return n}
function metric(label,value){const n=node('div',undefined,'metric');n.append(node('small',label),node('strong',value));return n}
function bar(label,value,max,cls='',detail){const wrap=node('div',undefined,'ops-bar'),l=node('label');l.append(node('span',label),node('span',detail??(value+' / '+max)));const p=node('progress',undefined,cls);p.max=max;p.value=value;p.setAttribute('aria-label',label);wrap.append(l,p);return wrap}
function alert(level,text){const n=node('div',undefined,'ops-alert '+level);n.append(node('strong',level==='bad'?T('긴급','Critical'):level==='warn'?T('주의','Warning'):T('미확인','Unknown')),node('div',text));return n}
function dl(id,items){$(id).replaceChildren(...items.flatMap(([k,v])=>[node('dt',k),node('dd',v)]))}
function renderAssistant(){
 const choices={overview:T('전체 상태','Overview'),services:T('서비스 상태','Services'),resources:T('메모리 상태','Resources'),backup:T('백업 상태','Backup'),priority:T('우선 점검','Priority'),mcp:T('MCP 상태','MCP')};
 $('assistantTitle').textContent=T('운영 지원 도우미','Operations Assistant');
 $('assistantNote').textContent=T('지원 질문만 처리하는 로컬 규칙 엔진입니다. 생성형 AI, 실시간 조회, 명령 실행 기능이 아닙니다.','Local rules for supported questions only. No generative AI, live queries or command execution.');
 $('assistantLabel').textContent=T('운영 질문','Operations question');
 $('assistantQuestion').placeholder=T('예: 백업 상태는?','e.g. Backup status?');
 $('assistantAsk').textContent=T('조회','Ask');
 if(!$('assistantTopics').children.length){
  for(const k of Object.keys(choices)){const button=node('button',choices[k]);button.type='button';button.dataset.topic=k;button.onclick=()=>{assistantTopic=k;assistantUnsupported=false;renderAssistant()};$('assistantTopics').append(button)}
 }else for(const button of $('assistantTopics').children)button.textContent=choices[button.dataset.topic];
 for(const button of $('assistantTopics').children)button.setAttribute('aria-pressed',String(button.dataset.topic===assistantTopic&&!assistantUnsupported));
 const out=$('assistantAnswer');
 if(assistantUnsupported){out.replaceChildren(node('p',T('지원하지 않는 질문입니다. 위 항목을 선택하세요.','Unsupported question. Select a supported topic.')));return}
 if(!assistantTopic){out.replaceChildren(node('p',T('질문 유형을 선택하거나 지원 질문을 입력하세요.','Select a topic or enter a supported question.')));return}
 const a=window.OperationsAssistant.answer(assistantTopic,report);
 const pieces=[node('strong',choices[assistantTopic]),node('p',T('가져온 시점의 정보 · 출처 미인증','Point-in-time import · unverified provenance'))];
 const i=a.facts.infrastructure,b=a.facts.backup,m=a.facts.mcp;
 const health={healthy:T('정상 관측','Observed healthy'),degraded:T('이상 관측','Observed degraded'),unknown:T('미확인','Unknown')};
 if(i)pieces.push(node('p',T('활성 버전 / 서비스: ','Release / service: ')+(i.application??'—')+' / '+health[i.health]),node('p',T('가용 메모리 / 디스크: ','Available RAM / disk: ')+i.ram_available_mib+' / '+i.disk_free_mib+' MiB · '+i.captured_at));
 if(b)pieces.push(node('p',T('백업: ','Backups: ')+b.count+' / 5 · '+T('남은 슬롯: ','Remaining: ')+b.remaining+' · '+T('무결성 실패: ','Integrity failures: ')+b.failed+' · '+b.captured_at));
 if(m)pieces.push(node('p',T('MCP 진단 호출: ','MCP probes: ')+m.passed+' / '+m.registered+' · '+m.captured_at));
 const levels={critical:'P1',high:'P2',warning:'P3',unknown:T('미확인','Unknown')};
 for(const f of a.findings){const p=window.OperationsPlaybooks.get(f.id,lang);pieces.push(node('p',levels[f.severity]+' · '+p.title+' — '+p.action))}
 if(a.more)pieces.push(node('p',T('추가 점검 사항: ','More findings: ')+a.more));
 if(!a.findings.length)pieces.push(node('p',T('선택한 범위의 규칙 경고 없음. 전체 안전을 보장하지 않습니다.','No rule alerts in this scope. Not proof of overall safety.')));
 pieces.push(node('small',T('자동 조치 없음 · 원인 미확정 · 예약 실행 및 외부 백업 별도 검증','No automatic action · root cause unconfirmed · timer and offsite backup require separate verification')));
 out.replaceChildren(...pieces);
}
$('assistantForm').onsubmit=e=>{e.preventDefault();assistantTopic=window.OperationsAssistant.intent($('assistantQuestion').value);assistantUnsupported=assistantTopic===null;$('assistantQuestion').value='';renderAssistant()};

// Only the separate private candidate HTML has this panel. Ordinary preview
// and public Pages never enable this request path.
const autoPanel=$('autoPanel');
let autoEnabled=!!autoPanel&&location.protocol==='https:',autoState='idle',autoController=null;
function renderAuto(){
 if(!autoPanel)return;
 $('autoTitle').textContent=T('운영 요약 자동 갱신','Automatic report refresh');
 $('autoNote').textContent=T('인증된 HTTPS 경로에서 30초마다 정제된 요약을 조회합니다. 수집 시각과 조회 시각은 다르며 실시간 장애 감지는 아닙니다.','Read sanitized reports every 30 seconds over the authenticated HTTPS route. Capture time differs from retrieval time; not live monitoring.');
 $('autoToggle').textContent=autoEnabled?T('자동 갱신 중지','Pause automatic refresh'):T('자동 갱신 시작','Resume automatic refresh');
 $('autoToggle').disabled=location.protocol!=='https:';
 $('autoRefresh').textContent=T('지금 갱신','Refresh now');
 $('autoRefresh').disabled=!autoEnabled||!!autoController;
 const labels={idle:T('대기','Idle'),loading:T('조회 중','Fetching'),ready:T('정제된 요약 수신','Sanitized report received'),failed:T('갱신 실패 — 이전 상태 표시 중단','Refresh failed — previous status withheld'),expired:T('만료된 요약 — 현재 상태 표시 안 함','Expired report — current status withheld'),paused:T('자동 갱신 중지','Automatic refresh paused')};
 const stale=autoState==='ready'&&report&&!fresh(report.captured_at,300);
 $('autoStatus').textContent=labels[stale?'expired':autoState];
}
function pauseAuto(){
 if(!autoPanel)return;
 autoEnabled=false;autoState='paused';
 if(autoController)autoController.abort();
 autoController=null;
}
async function boundedJson(response){
 const reader=response.body?.getReader();
 if(!reader)throw Error('No stream');
 const decoder=new TextDecoder('utf-8',{fatal:true});
 let n=0,s='';
 try{
  while(true){
   const {done,value}=await reader.read();
   if(done)break;
   n+=value.byteLength;if(n>16384)throw Error('Limit');
   s+=decoder.decode(value,{stream:true});
  }
  return JSON.parse(s+decoder.decode());
 }finally{await reader.cancel().catch(()=>{});reader.releaseLock()}
}
async function refreshAuto(){
 if(!autoEnabled||autoController)return;
 const token=++selection,controller=new AbortController();
 autoController=controller;autoState='loading';renderAuto();
 const timeout=setTimeout(()=>controller.abort(),5000);
 try{
  const response=await fetch('/private/operations-report.json',{method:'GET',credentials:'same-origin',cache:'no-store',redirect:'error',signal:controller.signal});
  if(!response.ok||!/^application\/json(?:;|$)/i.test(response.headers.get('content-type')||''))throw Error('Invalid response');
  const x=await boundedJson(response);
  if(!valid(x))throw Error('Invalid schema');
  if(token!==selection||!autoEnabled)return;
  report=x;error=false;autoState='ready';
 }catch{
  if(token!==selection||!autoEnabled)return;
  report=null;error=false;autoState='failed';
 }finally{
  clearTimeout(timeout);
  if(autoController===controller){autoController=null;render()}
 }
}

function render(){
 renderAuto();
 document.documentElement.lang=lang?'en':'ko';$('lang').textContent=lang?'한국어':'English';
 renderAssistant();
 const copy={infraLink:T('인프라 관리 센터','Infrastructure Center'),mcpLink:T('MCP 관리 센터','MCP Center'),title:T('AI 운영 센터','AI Operations Center'),intro:T('인프라 · 백업 · MCP 통합 관측 대시보드','Unified infrastructure, backup and MCP observations'),importTitle:T('운영 요약 불러오기','Import operations report'),importNote:T('정제된 JSON만 불러옵니다. 업로드하지 않으며 실시간 관제 또는 인증된 출처가 아닙니다.','Sanitized JSON only. No upload, live monitoring or authenticated provenance.'),fileLabel:T('운영 요약 JSON','Operations report JSON'),clear:T('초기화','Clear'),alertTitle:T('우선 점검 사항','Priority checks'),alertNote:T('관측 기반 규칙이며 AI 진단이나 장애 원인 확정이 아닙니다.','Observation rules only, not AI diagnosis or confirmed root cause.'),resourceTitle:T('서버 리소스','Host resources'),backupTitle:T('백업 보관 상태','Backup capacity'),backupNote:T('5세트 한도 · 자동 삭제 없음 · 수동 보관은 별도 관리자 승인 · 예약 실행 활성 여부는 미검증','5-set limit · no automatic deletion · manual archival requires operator approval · timer activation unverified'),serviceTitle:T('서비스 및 격리 관측','Service and isolation observations'),securityNote:T('전체 보안 감사 또는 RLS 검증 결과가 아닙니다.','Not a full security or RLS audit.'),mcpTitle:T('MCP 진단','MCP diagnostics'),mcpNote:T('해당 진단 실행의 호출 기록이며 실제 AI 연결이나 청구 내역을 증명하지 않습니다.','One diagnostic run; not evidence of actual AI integration or billing.'),footer:T('AI GAMENOVENT · 로컬 관측 전용 · 새로고침 시 초기화','AI GAMENOVENT · local observations only · cleared on reload')};
 for(const [k,v] of Object.entries(copy))$(k).textContent=v;
 const f=report&&fresh(report.captured_at,300);
 const i=f&&report.infrastructure&&fresh(report.infrastructure.captured_at,300)?report.infrastructure:null;
 const b=f&&report.backup&&fresh(report.backup.captured_at,900)?report.backup:null;
 const m=f&&report.mcp&&fresh(report.mcp.captured_at,300)?report.mcp:null;
 const r=f&&report.rotation&&fresh(report.rotation.captured_at,900)?report.rotation:null;
 const health=i?({healthy:T('정상 관측','Observed healthy'),degraded:T('이상 관측','Observed degraded'),unknown:T('미확인','Unknown')})[i.health]:'—';
 $('status').textContent=error?T('잘못된 운영 요약 — 표시하지 않음','Invalid operations report — hidden'):!report?T('운영 요약 미등록','No operations report imported'):f?T('가져온 요약 (출처 미인증): ','Imported report (unverified provenance): ')+report.captured_at:T('만료 또는 시간 오류 — 현재 상태 표시 안 함','Expired or clock mismatch — current status withheld');
 $('status').className=error||report&&!f?'warn':'';
 $('metrics').replaceChildren(metric(T('활성 버전','Active release'),i?.application??'—'),metric(T('서비스 관측','Service health'),health),metric(T('백업 세트','Backup sets'),b?b.count+' / 5':'—'),metric(T('MCP 호출 통과','MCP probes passed'),m?m.passed+' / 6':'—'));
 const assessment=window.OperationsIncident.assess(report);
 const labels={critical:'P1 '+T('긴급','Critical'),high:'P2 '+T('높음','High'),warning:'P3 '+T('주의','Warning'),unknown:T('미확인','Unknown')};
 $('incidentFilterLabel').textContent=T('심각도','Severity');
 [...$('incidentFilter').options].forEach(o=>o.textContent=o.value==='all'?T('전체','All'):labels[o.value]);
 $('incidentCounts').replaceChildren(...Object.entries(assessment.counts).map(([k,v])=>metric(labels[k],v)));
 const open=new Set([...$('alerts').querySelectorAll('details[open]')].map(n=>n.dataset.key));
 const selected=$('incidentFilter').value;
 const filtered=assessment.findings.filter(v=>selected==='all'||v.severity===selected);
 const items=filtered.map(v=>{
  const copy=window.OperationsPlaybooks.get(v.id,lang),cls=v.severity==='critical'?'bad':v.severity==='unknown'?'neutral':'warn';
  const n=node('details',undefined,'ops-alert '+cls);n.dataset.key=[v.id,v.source,v.value].join(':');n.open=open.has(n.dataset.key);
  const summary=node('summary');summary.append(node('strong',labels[v.severity]),node('span',copy.title));n.append(summary);
  const body=node('div',undefined,'ops-incident-detail');
  body.append(node('p',T('출처: ','Source: ')+v.source+' · '+(v.at??'—')),node('p',T('관측 근거: ','Evidence: ')+(v.value??'—')),node('p',T('권장 확인 절차: ','Recommended check: ')+copy.action));n.append(body);return n;
 });
 $('alerts').replaceChildren(...(items.length?items:[node('p',assessment.findings.length?T('선택한 등급의 점검 사항 없음','No findings in this severity'):T('설정된 경고 조건이 관측되지 않았습니다. 전체 안전을 보장하지 않습니다.','No configured alert conditions observed. This is not proof of overall safety.'))]));
 const diskUsed=i?100*(i.disk_total_mib-i.disk_free_mib)/i.disk_total_mib:0;
 $('resources').replaceChildren(...(i?[bar(T('메모리 사용','RAM used'),i.ram_total_mib-i.ram_available_mib,i.ram_total_mib,i.ram_available_mib/i.ram_total_mib<=.2?'warn':'',Math.round(100*(1-i.ram_available_mib/i.ram_total_mib))+'%'),bar(T('디스크 사용','Disk used'),i.disk_total_mib-i.disk_free_mib,i.disk_total_mib,diskUsed>=85?'bad':diskUsed>=70?'warn':'',diskUsed.toFixed(1)+'%'),node('p','CPU: '+i.cpu_count+' · Load (1m): '+i.load_1m),node('small',i.captured_at)]:[node('p','—')]));
 const backupItems=b?[bar(T('백업 슬롯','Backup slots'),b.count,5,b.count===5?'bad':b.count>=4?'warn':'',b.count+' / 5'),node('p',T('남은 슬롯: ','Remaining slots: ')+(5-b.count)),node('p',T('저장 용량: ','Stored: ')+(b.total_bytes===null?'—':(b.total_bytes/1048576).toFixed(2)+' MiB')),node('p',T('무결성 실패: ','Integrity failures: ')+b.failed),node('small',b.captured_at)]:[];
 if(b){
  const labels={running:T('진행 중','Running'),verified:T('검증됨','Verified'),quota_blocked:T('용량 한도 차단','Capacity blocked'),failed:T('실패','Failed')};
  const s=b.schedule_receipt;
  backupItems.push(node('p',T('03:30 KST 예약 백업','03:30 KST scheduled backup')+' · '+(s?labels[s.status]+' · '+s.attempt_at:T('영수증 없음','Receipt unavailable'))));
 }
 if(r){
  const archiveMax=r.archive_max??5;
  backupItems.push(bar(T('보관 슬롯','Archive slots'),r.archive_count,archiveMax,r.archive_count>=archiveMax?'bad':r.archive_count>=archiveMax-1?'warn':'',r.archive_count+' / '+archiveMax+' · '+(r.archive_bytes/1048576).toFixed(2)+' MiB'),
   node('p',T('일간·주간·월간 보존','Daily, weekly and monthly retention')+` · ${r.daily}/7 · ${r.weekly}/4 · ${r.monthly}/3`));
 }
 if(b||r)backupItems.push(node('p',T('독립 장치 복원','Independent device restore')+' · '+(r?.independent_verified_at??T('미확인','Unverified'))),
  node('p',T('물리적 원격지 보관 미검증','Physical offsite storage unverified')),
  node('small',T('인프라 백업 목표 · RPO 24시간 · RTO 2시간','Infrastructure backup targets · RPO 24 hours · RTO 2 hours')));
 $('backup').replaceChildren(...(backupItems.length?backupItems:[node('p','—')]));
 $('services').replaceChildren(...(i?i.services.map(v=>{const n=node('div',undefined,'ops-service');n.append(node('strong',v.service==='legacy'?'Legacy service':'Infrastructure preview'),node('span','HTTP '+(v.http??'—')+' · '+v.state+' · '+v.health),node('span',T('읽기 전용 / 비특권 / 루프백: ','Read-only / nonprivileged / loopback: ')+[v.read_only,v.privileged===null?null:!v.privileged,v.loopback_only].map(x=>x===null?'?':x?'✓':'✗').join(' / ')));return n}):[node('p','—')]));
 dl('mcp',[[T('등록 도구','Registered tools'),m?String(m.registered):'—'],[T('진단 호출 통과','Probe passed'),m?m.passed+' / 6':'—'],[T('원격 연결','Remote access'),m?T('비활성','Disabled'):'—'],[T('유료 API 사용 (진단)','Paid API used (diagnostic)'),m?T('없음','None'):'—'],[T('관측 시각 (UTC)','Captured (UTC)'),m?.captured_at??'—']]);
}
$('file').onchange=async()=>{pauseAuto();const n=++selection;report=null;error=false;render();const f=$('file').files[0];if(!f)return;try{if(f.size>16384)throw Error();const x=JSON.parse(await f.text());if(!valid(x))throw Error();if(n!==selection)return;report=x}catch{if(n!==selection)return;error=true}render()};
$('clear').onclick=()=>{pauseAuto();selection++;report=null;error=false;assistantTopic=null;assistantUnsupported=false;$('assistantQuestion').value='';$('file').value='';render()};
$('lang').onclick=()=>{lang=!lang;window.AGNLanguage.set(lang?'en':'ko');render()};
$('incidentFilter').onchange=render;
setInterval(()=>{if(report)render()},15000);
if(autoPanel){
 $('autoToggle').onclick=()=>{if(autoEnabled){pauseAuto();selection++;report=null;error=false;render()}else{autoEnabled=location.protocol==='https:';report=null;error=false;render();refreshAuto()}};
 $('autoRefresh').onclick=refreshAuto;
 setInterval(refreshAuto,30000);
}
render();
if(autoEnabled)refreshAuto();
