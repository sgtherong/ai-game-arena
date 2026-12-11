"use strict";
(() => {
const catalog=window.AGN_POLICY_CATALOG;
const $=id=>document.getElementById(id);
const labels={
 general:["General","일반"],developer:["Developer & review","개발자·심사"],trust:["Trust & safety","신뢰·안전"],business:["Business","사업·정산"],
 draft:["Draft","초안"],review:["In review","검토 중"],approved:["Approved (simulation)","승인(모의)"],published:["Published (simulation)","게시(모의)"],
 submit:["Send for review","검토 요청"],approve:["Approve review","검토 승인"],reject:["Return to draft","초안 반려"],publish:["Simulate publication","모의 게시"],ack:["Record test acknowledgment","테스트 확인 기록"],reset:["Reset simulation","모의 기록 초기화"]
};
const params=new URLSearchParams(location.search);
let lang=window.AGNLanguage.get()==="ko"?1:0, selected=catalog.find(d=>"#"+d.id===location.hash)?.id||catalog[0].id;
let sandbox=new Map(), events=[];
const t=(en,ko)=>lang?ko:en;
const l=pair=>pair[lang];
const element=(tag,value,cls)=>{const e=document.createElement(tag);if(value!==undefined)e.textContent=value;if(cls)e.className=cls;return e;};
const append=(parent,tag,value,cls)=>{const e=element(tag,value,cls);parent.append(e);return e;};
function state(id){return sandbox.get(id)||"draft";}
function action(id,expected,next,type){
 if(state(id)!==expected)return;
 sandbox.set(id,next);events.push({id,type,version:catalog.find(d=>d.id===id).version,at:new Date().toISOString()});renderLab();
}
function acknowledge(id){
 if(state(id)!=="published"||events.some(e=>e.id===id&&e.type==="ack"))return;
 events.push({id,type:"ack",version:catalog.find(d=>d.id===id).version,at:new Date().toISOString()});renderLab();
}
function button(parent,label,fn,cls){const b=append(parent,"button",label,cls);b.type="button";b.addEventListener("click",fn);return b;}
function article(){
 const host=$("article");host.replaceChildren();
 const d=catalog.find(x=>x.id===selected);
 if(!d){const h=append(host,"h2",t("No matching policies","일치하는 정책 없음"));h.id="policy-title";append(host,"p",t("Try another keyword or category.","다른 검색어 또는 분류를 선택하세요."));renderLab();return;}
 const h=append(host,"h2",l(d.title));h.id="policy-title";
 const meta=append(host,"div",undefined,"meta");
 append(meta,"span",l(labels[d.category]),"tag");append(meta,"span",d.version,"tag");
 append(meta,"span",t("Draft · not in force","초안 · 미시행"),"tag draft");
 append(host,"p",t("Effective date: not set","시행일: 미정")+" · "+t("Updated: ","개정일: ")+d.revised,"muted");
 const body=append(host,"div",undefined,"policy-body");for(const s of d.sections){append(body,"h3",l(s.heading));append(body,"p",l(s.body));}
 const review=append(host,"section",undefined,"review");append(review,"h3",t("Before approval","승인 전 확인 사항"));append(review,"p",l(d.review),"notice");
 append(review,"h3",t("Revision history","개정 이력"));append(review,"p",d.revised+" · "+d.version+" · "+t("Initial consolidated draft","최초 통합 초안"));
 if(d.legacy){const a=append(review,"a",t("Previous preview notice","기존 테스트 안내"));a.href=d.legacy;}
 renderLab();
}
function renderList(){
 const q=$("search").value.trim().toLocaleLowerCase(), cat=$("category").value;
 const visible=catalog.filter(d=>(cat==="all"||d.category===cat)&&(!q||JSON.stringify([d.id,d.title,d.sections,d.review,labels[d.category]]).toLocaleLowerCase().includes(q)));
 $("count").textContent=t(visible.length+" policies",visible.length+"개 정책");
 $("policies").replaceChildren();
 if(!visible.some(d=>d.id===selected))selected=visible[0]?.id||null;
 for(const d of visible){const b=button($("policies"),l(d.title),()=>{selected=d.id;history.replaceState(null,"","#"+d.id);renderList();$("article").focus();});b.dataset.policy=d.id;b.setAttribute("aria-current",String(d.id===selected));}
 article();
}
function renderLab(){
 const h=$("lab");h.replaceChildren();const d=catalog.find(x=>x.id===selected);if(!d){append(h,"p",t("Select a policy to test the workflow.","검증할 정책을 선택하세요."));return;}
 const s=state(d.id);append(h,"p",l(d.title)+" · "+l(labels[s]),"muted");
 const actions=append(h,"div",undefined,"actions");
 if(s==="draft")button(actions,l(labels.submit),()=>action(d.id,"draft","review","submit"),"primary");
 if(s==="review"){button(actions,l(labels.approve),()=>action(d.id,"review","approved","approve"),"primary");button(actions,l(labels.reject),()=>action(d.id,"review","draft","reject"));}
 if(s==="approved")button(actions,l(labels.publish),()=>action(d.id,"approved","published","publish"),"primary");
 if(s==="published"){const b=button(actions,l(labels.ack),()=>acknowledge(d.id),"primary");b.disabled=events.some(e=>e.id===d.id&&e.type==="ack");}
 button(actions,l(labels.reset),()=>{sandbox.clear();events=[];renderLab();});
 const list=append(h,"ol");list.id="test-history";for(const e of events.filter(x=>x.id===d.id))append(list,"li",e.at+" · "+l(labels[e.type])+" · "+e.version);
 if(!list.children.length)append(h,"p",t("No simulation records yet.","모의 기록이 없습니다."),"muted");
}
function render(){
 document.documentElement.lang=lang?"ko":"en";$("language").textContent=lang?"English":"한국어";$("language").lang=lang?"en":"ko";$("back").textContent=t("← Back to platform","← 플랫폼으로 돌아가기");
 $("title").textContent=t("Policy Center","정책 센터");$("intro").textContent=t("Find policies for players, creators and platform operations in one place.","이용자·개발자·플랫폼 운영 정책을 한곳에서 확인하세요.");
 $("warning").textContent=t("Technical preview · All new documents are unpublished review drafts. No effective date, legal acceptance or commercial approval is established.","기술 검증 · 모든 신규 문서는 미시행 검토용 초안입니다. 시행일·법적 동의·상용 승인이 확정되지 않았습니다.");
 $("browse-title").textContent=t("Browse policies","정책 찾아보기");$("search-label").textContent=t("Search policies","정책 검색");$("search").placeholder=t("Title or keyword","제목 또는 키워드");$("category-label").textContent=t("Category","분류");$("policies").setAttribute("aria-label",t("Policies","정책"));
 const old=$("category").value||"all";$("category").replaceChildren();for(const k of ["all","general","developer","trust","business"]){const opt=element("option",k==="all"?t("All categories","전체 분류"):l(labels[k]));opt.value=k;$("category").append(opt);}$("category").value=old;
 $("lab-title").textContent=t("Workflow sandbox (test only)","정책 처리 모의 검증 (테스트 전용)");
 $("lab-note").textContent=t("This is an unauthenticated, memory-only demonstration of review, publication and acknowledgment. It does not publish a policy, record legal consent, use your account, or transmit any data. Reload clears the test history.","검토·게시·확인 절차를 체험하는 비인증 메모리 전용 모의 기능입니다. 실제 정책 게시, 법적 동의 기록, 계정 사용 및 데이터 전송은 하지 않습니다. 새로고침하면 테스트 기록이 삭제됩니다.");
 $("footer").textContent=t("AI GAMENOVENT · LATIS GAME HUB · Draft policy catalog v1.1.9","AI GAMENOVENT · LATIS GAME HUB · 정책 초안 목록 v1.1.9");renderList();
}
$("language").addEventListener("click",()=>{lang=1-lang;window.AGNLanguage.set(lang?"ko":"en");const u=new URL(location.href);u.searchParams.delete("lang");history.replaceState(null,"",u);render();});
$("search").addEventListener("input",renderList);$("category").addEventListener("change",renderList);
window.addEventListener("hashchange",()=>{const d=catalog.find(x=>"#"+x.id===location.hash);if(d){selected=d.id;$("search").value="";$("category").value="all";renderList();}});
render();
})();
