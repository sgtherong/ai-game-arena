'use strict';
const $=id=>document.getElementById(id);
let lang=window.AGNLanguage.get()==='en',report=null,error=false,selection=0;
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
 if(!keys(x,'schema source captured_at live production_access infrastructure backup mcp')||x.schema!==1||x.source!=='local_operations_report'||!utc(x.captured_at)||x.live!==false||x.production_access!==false)return false;
 const i=x.infrastructure,b=x.backup,m=x.mcp;
 if(i!==null&&(!keys(i,'captured_at health application cpu_count load_1m ram_total_mib ram_available_mib disk_total_mib disk_free_mib services')||!stamp(i.captured_at,x.captured_at)||!HEALTH.includes(i.health)||!(i.application===null||typeof i.application==='string'&&/^\d{1,6}\.\d{1,6}\.\d{1,6}$/.test(i.application))||!int(i.cpu_count,1,1024)||!between(i.load_1m,0,100000)||!int(i.ram_total_mib,1,1e9)||!int(i.ram_available_mib,0,i.ram_total_mib)||!int(i.disk_total_mib,1,1e9)||!int(i.disk_free_mib,0,i.disk_total_mib)||!Array.isArray(i.services)||i.services.length!==2||!i.services.every((v,n)=>keys(v,'service http state health read_only privileged loopback_only memory_limit_mib')&&v.service===['legacy','preview'][n]&&(v.http===null||int(v.http,100,599))&&STATES.includes(v.state)&&['healthy','unhealthy','starting','none','unknown'].includes(v.health)&&['read_only','privileged','loopback_only'].every(k=>bool(v[k]))&&(v.memory_limit_mib===null||int(v.memory_limit_mib,1,1e9)))))return false;
 if(i!==null){
  const bad=i.services.some(v=>(v.http!==null&&v.http!==200)||!['running','unknown'].includes(v.state)||v.health==='unhealthy'||v.privileged===true||v.read_only===false||v.loopback_only===false);
  const good=i.services.every(v=>v.http===200&&v.state==='running'&&v.health==='healthy'&&v.privileged===false&&v.read_only===true&&v.loopback_only===true);
  if(i.health!==(bad?'degraded':good?'healthy':'unknown'))return false;
 }
 if(b!==null&&(!keys(b,'captured_at count max_sets total_bytes max_bytes failed schedule_receipt timer_active offsite_verified production_db_included')||!stamp(b.captured_at,x.captured_at)||!int(b.count,0,5)||b.max_sets!==5||b.max_bytes!==503316480||!(b.total_bytes===null||int(b.total_bytes,0,b.count*100663296))||!int(b.failed,0,b.count)||b.timer_active!==null||b.offsite_verified!==false||b.production_db_included!==false||!(b.schedule_receipt===null||keys(b.schedule_receipt,'status attempt_at')&&['running','verified','quota_blocked','failed'].includes(b.schedule_receipt.status)&&stamp(b.schedule_receipt.attempt_at,x.captured_at))))return false;
 if(m!==null&&(!keys(m,'captured_at registered passed remote_enabled paid_api_used')||!stamp(m.captured_at,x.captured_at)||m.registered!==6||!int(m.passed,0,6)||m.remote_enabled!==false||m.paid_api_used!==false))return false;
 return true;
}
function node(tag,value,cls){const n=document.createElement(tag);if(value!==undefined)n.textContent=String(value);if(cls)n.className=cls;return n}
function metric(label,value){const n=node('div',undefined,'metric');n.append(node('small',label),node('strong',value));return n}
function bar(label,value,max,cls='',detail){const wrap=node('div',undefined,'ops-bar'),l=node('label');l.append(node('span',label),node('span',detail??(value+' / '+max)));const p=node('progress',undefined,cls);p.max=max;p.value=value;p.setAttribute('aria-label',label);wrap.append(l,p);return wrap}
function alert(level,text){const n=node('div',undefined,'ops-alert '+level);n.append(node('strong',level==='bad'?T('긴급','Critical'):level==='warn'?T('주의','Warning'):T('미확인','Unknown')),node('div',text));return n}
function dl(id,items){$(id).replaceChildren(...items.flatMap(([k,v])=>[node('dt',k),node('dd',v)]))}
function render(){
 document.documentElement.lang=lang?'en':'ko';$('lang').textContent=lang?'한국어':'English';
 const copy={infraLink:T('인프라 관리 센터','Infrastructure Center'),mcpLink:T('MCP 관리 센터','MCP Center'),title:T('AI 운영 센터','AI Operations Center'),intro:T('인프라 · 백업 · MCP 통합 관측 대시보드','Unified infrastructure, backup and MCP observations'),importTitle:T('운영 요약 불러오기','Import operations report'),importNote:T('정제된 JSON만 불러옵니다. 업로드하지 않으며 실시간 관제 또는 인증된 출처가 아닙니다.','Sanitized JSON only. No upload, live monitoring or authenticated provenance.'),fileLabel:T('운영 요약 JSON','Operations report JSON'),clear:T('초기화','Clear'),alertTitle:T('우선 점검 사항','Priority checks'),alertNote:T('관측 기반 규칙이며 AI 진단이나 장애 원인 확정이 아닙니다.','Observation rules only, not AI diagnosis or confirmed root cause.'),resourceTitle:T('서버 리소스','Host resources'),backupTitle:T('백업 보관 상태','Backup capacity'),backupNote:T('5세트 한도 · 자동 삭제 없음 · 예약 실행 활성 여부는 미검증','5-set limit · no automatic deletion · timer activation unverified'),serviceTitle:T('서비스 및 격리 관측','Service and isolation observations'),securityNote:T('전체 보안 감사 또는 RLS 검증 결과가 아닙니다.','Not a full security or RLS audit.'),mcpTitle:T('MCP 진단','MCP diagnostics'),mcpNote:T('해당 진단 실행의 호출 기록이며 실제 AI 연결이나 청구 내역을 증명하지 않습니다.','One diagnostic run; not evidence of actual AI integration or billing.'),footer:T('AI GAMENOVENT · 로컬 관측 전용 · 새로고침 시 초기화','AI GAMENOVENT · local observations only · cleared on reload')};
 for(const [k,v] of Object.entries(copy))$(k).textContent=v;
 const f=report&&fresh(report.captured_at,300);
 const i=f&&report.infrastructure&&fresh(report.infrastructure.captured_at,300)?report.infrastructure:null;
 const b=f&&report.backup&&fresh(report.backup.captured_at,900)?report.backup:null;
 const m=f&&report.mcp&&fresh(report.mcp.captured_at,300)?report.mcp:null;
 const health=i?({healthy:T('정상 관측','Observed healthy'),degraded:T('이상 관측','Observed degraded'),unknown:T('미확인','Unknown')})[i.health]:'—';
 $('status').textContent=error?T('잘못된 운영 요약 — 표시하지 않음','Invalid operations report — hidden'):!report?T('운영 요약 미등록','No operations report imported'):f?T('가져온 요약 (출처 미인증): ','Imported report (unverified provenance): ')+report.captured_at:T('만료 또는 시간 오류 — 현재 상태 표시 안 함','Expired or clock mismatch — current status withheld');
 $('status').className=error||report&&!f?'warn':'';
 $('metrics').replaceChildren(metric(T('활성 버전','Active release'),i?.application??'—'),metric(T('서비스 관측','Service health'),health),metric(T('백업 세트','Backup sets'),b?b.count+' / 5':'—'),metric(T('MCP 호출 통과','MCP probes passed'),m?m.passed+' / 6':'—'));
 const alerts=[];
 if(!i)alerts.push(alert('neutral',T('인프라 정보 미확인 또는 만료','Infrastructure data unavailable or expired')));
 else{
  if(i.health==='degraded')alerts.push(alert('bad',T('서비스 또는 격리 이상 관측 — 기존 인프라 관리 센터에서 확인','Service or isolation degradation — inspect Infrastructure Center')));
  if(i.health==='unknown')alerts.push(alert('neutral',T('서비스 상태 일부 미확인','Some service status is unknown')));
  if(i.ram_available_mib/i.ram_total_mib<=.2)alerts.push(alert('warn',T('가용 메모리 20% 이하','Available RAM at or below 20%')));
  if(i.disk_free_mib/i.disk_total_mib<=.2)alerts.push(alert('warn',T('가용 디스크 20% 이하','Available disk at or below 20%')));
 }
 if(!b)alerts.push(alert('neutral',T('백업 정보 미확인 또는 만료','Backup data unavailable or expired')));
 else{
  if(b.count===5)alerts.push(alert('bad',T('백업 한도 도달 — 신규 백업 차단, 수동 보관 계획 필요','Backup capacity full — new backups blocked; manual archival plan required')));
  else if(b.count>=4)alerts.push(alert('warn',T('백업 슬롯 1개 남음 — 보관 계획 확인','One backup slot remaining — review archival plan')));
  if(b.failed>0)alerts.push(alert('bad',T('백업 무결성 실패 관측','Backup integrity failure observed')));
  if(b.count===0)alerts.push(alert('warn',T('보관된 백업 없음','No retained backups')));
  if(['failed','quota_blocked'].includes(b.schedule_receipt?.status))alerts.push(alert('warn',T('최근 예약 실행 기록에 오류 또는 한도 차단','Latest scheduled receipt reports failure or quota block')));
  if(!b.schedule_receipt)alerts.push(alert('neutral',T('예약 실행 기록 미확인','Scheduled receipt unavailable')));
 }
 if(!m)alerts.push(alert('neutral',T('MCP 진단 미확인 또는 만료','MCP diagnostic unavailable or expired')));
 else if(m.passed!==6)alerts.push(alert('warn',T('MCP 호출 테스트 일부 실패','Some MCP probes failed')));
 $('alerts').replaceChildren(...(alerts.length?alerts:[node('p',T('설정된 경고 조건이 관측되지 않았습니다. 전체 안전을 보장하지 않습니다.','No configured alert conditions observed. This is not proof of overall safety.'))]));
 $('resources').replaceChildren(...(i?[bar(T('메모리 사용','RAM used'),i.ram_total_mib-i.ram_available_mib,i.ram_total_mib,i.ram_available_mib/i.ram_total_mib<=.2?'warn':'',Math.round(100*(1-i.ram_available_mib/i.ram_total_mib))+'%'),bar(T('디스크 사용','Disk used'),i.disk_total_mib-i.disk_free_mib,i.disk_total_mib,i.disk_free_mib/i.disk_total_mib<=.2?'warn':'',Math.round(100*(1-i.disk_free_mib/i.disk_total_mib))+'%'),node('p','CPU: '+i.cpu_count+' · Load (1m): '+i.load_1m),node('small',i.captured_at)]:[node('p','—')]));
 $('backup').replaceChildren(...(b?[bar(T('백업 슬롯','Backup slots'),b.count,5,b.count===5?'bad':b.count>=4?'warn':'',b.count+' / 5'),node('p',T('남은 슬롯: ','Remaining slots: ')+(5-b.count)),node('p',T('저장 용량: ','Stored: ')+(b.total_bytes===null?'—':(b.total_bytes/1048576).toFixed(2)+' MiB')),node('p',T('무결성 실패: ','Integrity failures: ')+b.failed),node('small',b.captured_at)]:[node('p','—')]));
 $('services').replaceChildren(...(i?i.services.map(v=>{const n=node('div',undefined,'ops-service');n.append(node('strong',v.service==='legacy'?'Legacy service':'Infrastructure preview'),node('span','HTTP '+(v.http??'—')+' · '+v.state+' · '+v.health),node('span',T('읽기 전용 / 비특권 / 루프백: ','Read-only / nonprivileged / loopback: ')+[v.read_only,v.privileged===null?null:!v.privileged,v.loopback_only].map(x=>x===null?'?':x?'✓':'✗').join(' / ')));return n}):[node('p','—')]));
 dl('mcp',[[T('등록 도구','Registered tools'),m?String(m.registered):'—'],[T('진단 호출 통과','Probe passed'),m?m.passed+' / 6':'—'],[T('원격 연결','Remote access'),m?T('비활성','Disabled'):'—'],[T('유료 API 사용 (진단)','Paid API used (diagnostic)'),m?T('없음','None'):'—'],[T('관측 시각 (UTC)','Captured (UTC)'),m?.captured_at??'—']]);
}
$('file').onchange=async()=>{const n=++selection;report=null;error=false;render();const f=$('file').files[0];if(!f)return;try{if(f.size>16384)throw Error();const x=JSON.parse(await f.text());if(!valid(x))throw Error();if(n!==selection)return;report=x}catch{if(n!==selection)return;error=true}render()};
$('clear').onclick=()=>{selection++;report=null;error=false;$('file').value='';render()};
$('lang').onclick=()=>{lang=!lang;window.AGNLanguage.set(lang?'en':'ko');render()};
setInterval(()=>{if(report)render()},15000);
render();
