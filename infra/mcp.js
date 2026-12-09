'use strict';
const $=id=>document.getElementById(id);
let lang=window.AGNLanguage.get()==='en',report=null,error=false,selection=0;
const T=(ko,en)=>lang?en:ko;
const NAMES=['platform_info','game_catalog','game_detail','review_status','infrastructure_status','backup_status'];
const DATA=['local','demo','snapshot','synthetic','empty','unavailable'];
const REASONS=['operator_snapshot_not_connected','snapshot_not_connected','snapshot_from_future','snapshot_stale','snapshot_invalid_or_unreadable','backup_inventory_unavailable','schedule_receipt_from_future','live_review_data_not_connected','version_required','not_found_or_not_authorized','no_rows','probe_failed','review_source_not_authorized','none'];
const SIGNAL=['none','healthy','degraded','unknown','attention','empty','consistent'];
const keys=(x,k)=>x!==null&&typeof x==='object'&&!Array.isArray(x)&&Object.keys(x).sort().join(' ')===k.split(' ').sort().join(' ');
const utc=x=>typeof x==='string'&&/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString()===x.replace('Z','.000Z');
function valid(x){
 if(!keys(x,'schema source captured_at server_version protocol transport read_only remote_enabled production_access paid_api_used tools audit')||x.schema!==1||x.source!=='local_mcp_diagnostic'||!utc(x.captured_at)||!['1.2.4-game-gateway-pilot','1.2.4-client-pilot'].includes(x.server_version)||x.protocol!=='2025-11-25'||x.transport!=='stdio'||x.read_only!==true||x.remote_enabled!==false||x.production_access!==false||x.paid_api_used!==false||!Array.isArray(x.tools)||x.tools.length!==6||!Array.isArray(x.audit)||x.audit.length!==6)return false;
 return x.tools.every((v,i)=>keys(v,'name probe data reason captured_at signal')&&v.name===NAMES[i]&&['passed','failed'].includes(v.probe)&&DATA.includes(v.data)&&REASONS.includes(v.reason)&&SIGNAL.includes(v.signal)&&(['snapshot','synthetic','empty'].includes(v.data)?utc(v.captured_at)&&Date.parse(v.captured_at)<=Date.parse(x.captured_at)+30000:v.captured_at===null)&&((v.probe==='failed')===(v.reason==='probe_failed'))&&(v.probe!=='failed'||v.data==='unavailable')&&((v.data==='unavailable'||v.data==='empty')?v.reason!=='none':v.reason==='none')&&(i===0?['local','unavailable'].includes(v.data):i>=4?['snapshot','unavailable'].includes(v.data):i===3?['snapshot','synthetic','empty','unavailable'].includes(v.data):['demo','snapshot','synthetic','empty','unavailable'].includes(v.data))&&(i===4&&v.data==='snapshot'?['healthy','degraded','unknown'].includes(v.signal):i===5&&v.data==='snapshot'?['attention','empty','consistent'].includes(v.signal):v.signal==='none')&&keys(x.audit[i],'event outcome')&&x.audit[i].event===v.name&&x.audit[i].outcome===(v.probe==='passed'?'ok':'rejected'));
}
function node(tag,value,cls){const n=document.createElement(tag);if(value!==undefined)n.textContent=value;if(cls)n.className=cls;return n}
function cells(vals,tag='td'){const tr=node('tr');for(const v of vals)tr.append(typeof v==='string'?node(tag,v):v);return tr}
function dl(id,items){$(id).replaceChildren(...items.flatMap(([k,v])=>[node('dt',k),node('dd',v)]))}
function stamp(v){return v??'—'}
function age(v){return (Date.now()-Date.parse(v))/1000}
function fresh(v,max){const a=age(v);return a>=-30&&a<=max}
function state(v,reportFresh){
 if(!reportFresh)return 'expired';
 if(v.captured_at&&!fresh(v.captured_at,v.name==='backup_status'?900:300))return 'expired';
 if(v.probe==='failed')return 'failed';
 return v.data;
}
function available(s){return ['local','demo','snapshot','synthetic'].includes(s)}
function dataLabel(s){return ({local:T('로컬','Local'),demo:T('기본 데모','Built-in demo'),snapshot:T('스냅샷','Snapshot'),synthetic:T('가상 데이터','Synthetic'),empty:T('데이터 없음','Empty'),unavailable:T('미연결 / 조회 불가','Unavailable'),expired:T('만료 / 시간 오류','Expired / clock mismatch'),failed:T('테스트 실패','Probe failed'),unknown:T('미검증','Not verified')})[s]}
function signalLabel(s){return ({none:'—',healthy:T('정상 관측','Observed healthy'),degraded:T('이상 관측','Observed degraded'),unknown:T('미확인','Unknown'),attention:T('점검 필요','Attention'),empty:T('백업 없음','No backups'),consistent:T('로컬 검사 일치','Local consistency')})[s]}
function metric(k,v){const m=node('div',undefined,'metric');m.append(node('small',k),node('strong',String(v)));return m}
function statusCell(s){return node('td',dataLabel(s),'mcp-state '+(s==='failed'?'bad':['local','snapshot'].includes(s)?'good':['synthetic','expired','empty'].includes(s)?'warn':'neutral'))}
function render(){
 document.documentElement.lang=lang?'en':'ko';$('lang').textContent=lang?'한국어':'English';
 const copy={back:T('← 인프라 관리 센터','← Infrastructure Center'),title:T('MCP 관리 센터','MCP Management Center'),intro:T('AI 도구, 데이터 연결 및 로컬 검증 상태','AI tools, data connections and local verification'),importTitle:T('진단 파일 불러오기','Import diagnostic'),importNote:T('정제된 로컬 MCP 진단 JSON만 사용하세요. 서버에 업로드하지 않으며 실시간 상태가 아닙니다.','Import only a sanitized local MCP diagnostic JSON. Nothing is uploaded; this is not live status.'),fileLabel:T('진단 JSON','Diagnostic JSON'),clear:T('초기화','Clear'),registryTitle:T('도구 레지스트리','Tool registry'),registryNote:T('등록, 호출 테스트, 데이터 가용성은 별도 지표입니다.','Registration, probe result and data availability are separate.'),filterLabel:T('보기','View'),securityTitle:T('보안 및 접근','Security & access'),securityNote:T('로그인 기반 권한 검증 및 원격 인증은 아직 제공하지 않습니다.','Account-based authorization and remote authentication are not implemented.'),costTitle:T('비용 정책','Cost policy'),costNote:T('실제 청구 내역이 아닌 로컬 진단 구성 기준입니다.','Local diagnostic configuration only, not billing evidence.'),auditTitle:T('진단 호출 이력','Diagnostic audit'),auditNote:T('가져온 한 번의 진단 기록만 표시합니다. 전체 호출 로그가 아닙니다.','Only the imported diagnostic run is shown, not cumulative audit history.'),footer:T('AI GAMENOVENT · 로컬 진단 전용 · 출처 미인증 · 새로고침 시 초기화','AI GAMENOVENT · local diagnostics only · unverified provenance · cleared on reload')};
 for(const [k,v] of Object.entries(copy))$(k).textContent=v;
 const labels=[T('전체','All'),T('점검 필요','Attention'),T('조회 가능','Available')];[...$('filter').options].forEach((o,i)=>o.textContent=labels[i]);
 const f=report&&fresh(report.captured_at,300),rows=report?report.tools:NAMES.map(name=>({name,probe:null,data:'unknown',signal:'none',captured_at:null}));
 const display=rows.map(v=>({...v,shown:report?state(v,f):'unknown'}));
 $('status').textContent=error?T('잘못된 진단 파일 — 표시하지 않음','Invalid diagnostic — hidden'):!report?T('진단 미등록','No diagnostic imported'):f?T('가져온 진단 (출처 미인증): ','Imported diagnostic (unverified provenance): ')+report.captured_at:T('만료 또는 시간 오류 — 현재 상태 표시 안 함','Expired or clock mismatch — current status withheld');
 $('status').className=error||report&&!f?'warn':'';
 $('metrics').replaceChildren(metric(T('등록 도구','Registered tools'),report?6:'—'),metric(T('진단 호출 통과','Probe passed'),report?rows.filter(v=>v.probe==='passed').length+' / 6':'—'),metric(T('현재 조회 가능','Fresh available'),f?display.filter(v=>available(v.shown)).length+' / 6':'—'),metric(T('원격 연결','Remote access'),report?T('비활성','Disabled'):'—'));
 $('head').replaceChildren(cells([T('도구','Tool'),T('호출 테스트','Probe'),T('데이터','Data'),T('관측 상태','Signal'),T('수집 시각 (UTC)','Captured (UTC)')],'th'));
 const filter=$('filter').value;
 const shown=display.filter(v=>filter==='all'||(filter==='available'?available(v.shown):!available(v.shown)||['degraded','attention','unknown','empty'].includes(v.signal)));
 $('rows').replaceChildren(...shown.map(v=>cells([v.name,v.probe===null?'—':v.probe==='passed'?T('통과 (기록)','Pass (record)'):T('실패 (기록)','Fail (record)'),statusCell(v.shown),v.shown==='expired'?'—':signalLabel(v.signal),stamp(v.captured_at)])));
 if(!shown.length){const td=node('td',T('해당 도구 없음','No matching tools'));td.colSpan=5;$('rows').append(cells([td]))}
 dl('security',[[T('통신','Transport'),report?'stdio':'—'],[T('권한','Access'),report?T('읽기 전용','Read only'):'—'],[T('운영 DB 연결','Production DB'),report?T('비활성','Disabled'):'—'],[T('원격 인증','Remote authentication'),T('미구현','Not implemented')]]);
 dl('cost',[[T('유료 API 호출','Paid API used'),report?T('없음 (진단)','None (diagnostic)'):'—'],[T('추가 고정비 목표','Additional fixed cost target'),'₩0 / mo']]);
 $('auditHead').replaceChildren(cells([T('도구','Tool'),T('호출 결과','Call outcome'),T('진단 시각 (UTC)','Diagnostic (UTC)')],'th'));
 $('auditRows').replaceChildren(...(report?report.audit.map(v=>cells([v.event,v.outcome==='ok'?T('수락','Accepted'):T('거부','Rejected'),report.captured_at])):[]));
}
$('file').onchange=async()=>{const n=++selection;report=null;error=false;render();const f=$('file').files[0];if(!f)return;try{if(f.size>16384)throw Error();const x=JSON.parse(await f.text());if(!valid(x))throw Error();if(n!==selection)return;report=x}catch{if(n!==selection)return;error=true}render()};
$('clear').onclick=()=>{selection++;report=null;error=false;$('file').value='';$('filter').value='all';render()};
$('lang').onclick=()=>{lang=!lang;window.AGNLanguage.set(lang?'en':'ko');render()};
$('filter').onchange=render;
setInterval(()=>{if(report)render()},15000);
render();
