"use strict";
(()=>{
const data=window.AGN_HELP_CATALOG,$=id=>document.getElementById(id),params=new URLSearchParams(location.search);
const labels={player:["Players","이용자"],creator:["Creators","개발자"],operator:["Administrators","관리자"],business:["Revenue","수익·정산"],technical:["Technical overview","기술 개요"]};
let lang=window.AGNLanguage.get()==="ko"?1:0,selected=data.find(d=>"#"+d.id===location.hash)?.id||data[0].id;
const t=(en,ko)=>lang?ko:en,l=x=>x[lang],el=(tag,value)=>{const e=document.createElement(tag);if(value!==undefined)e.textContent=value;return e;},add=(host,tag,value,cls)=>{const e=el(tag,value);if(cls)e.className=cls;host.append(e);return e;};
function link(host,text,url){const a=add(host,"a",text);a.href=url;return a;}
function match(x,q){return !q||JSON.stringify(x).toLocaleLowerCase().includes(q);}
function filters(){
 const q=$("search").value.trim().toLocaleLowerCase(),cat=$("category").value,type=$("type").value;
 const base=data.filter(d=>cat==="all"||d.category===cat);
 const guides=type==="faq"?[]:base.filter(d=>match([d.title,d.summary,d.sections,labels[d.category],d.id],q));
 const faqs=type==="guide"?[]:base.flatMap(d=>d.faqs.filter(f=>match([f.question,f.answer,d.title],q)).map(f=>({d,f})));
 return {guides,faqs};
}
function renderResults(){
 const {guides,faqs}=filters();const nav=$("guides"),article=$("article"),faq=$("faq");nav.replaceChildren();article.replaceChildren();faq.replaceChildren();
 $("count").textContent=t(guides.length+" guides · "+faqs.length+" FAQs",guides.length+"개 가이드 · "+faqs.length+"개 FAQ");
 if(!guides.some(d=>d.id===selected))selected=guides[0]?.id||null;
 for(const d of guides){const b=add(nav,"button",l(d.title));b.type="button";b.dataset.guide=d.id;b.setAttribute("aria-current",String(d.id===selected));b.onclick=()=>{selected=d.id;history.replaceState(null,"","#"+d.id);renderResults();article.focus();};}
 const d=guides.find(d=>d.id===selected);
 if(d){const h=add(article,"h2",l(d.title));h.id="guide-title";add(article,"p",l(d.summary));add(article,"p",l(labels[d.category])+" · "+t("Revision ","개정 ")+d.revision+" · "+d.updated,"meta");
 for(const section of d.sections){add(article,"h3",l(section.title));add(article,"p",l(section.body));}
 const links=add(article,"div",undefined,"related");link(links,t("Related policy (draft)","관련 정책(초안)"),"../policies/center.html?lang="+(lang?"ko":"en")+"#"+d.policy);link(links,t("Back to platform","플랫폼으로 돌아가기"),"../");
 }else{const h=add(article,"h2",t("No matching guides","일치하는 가이드 없음"));h.id="guide-title";add(article,"p",t("Try another keyword, category or content type.","다른 키워드·분류·콘텐츠 유형을 선택하세요."));}
 for(const {d,f} of faqs){const details=add(faq,"details");add(details,"summary",l(f.question));add(details,"p",l(f.answer));const a=link(details,t("Read guide: ","가이드 보기: ")+l(d.title),"?lang="+(lang?"ko":"en")+"#"+d.id);a.onclick=e=>{e.preventDefault();selected=d.id;$("search").value="";$("category").value="all";$("type").value="all";history.replaceState(null,"","#"+d.id);renderResults();$("article").focus();};}
 if(!faqs.length)add(faq,"p",t("No matching FAQs.","일치하는 FAQ가 없습니다."),"muted");
}
function options(id,entries){const select=$(id),old=select.value||"all";select.replaceChildren();for(const [key,name] of entries){const o=el("option",name);o.value=key;select.append(o);}select.value=old;}
function render(){
 document.documentElement.lang=lang?"ko":"en";$("language").textContent=lang?"English":"한국어";$("language").lang=lang?"en":"ko";$("back").textContent=t("← Back to platform","← 플랫폼으로 돌아가기");$("policy-link").textContent=t("Policy Center","정책 센터");$("policy-link").href="../policies/center.html?lang="+(lang?"ko":"en");
 $("title").textContent=t("Help Center","도움말 센터");$("intro").textContent=t("Find step-by-step guides and answers for your role.","역할별 단계 안내와 자주 묻는 질문을 찾아보세요.");$("search-label").textContent=t("Search guides and FAQs","가이드 및 FAQ 검색");$("search").placeholder=t("Try: game submission, CQS, rollback...","예: 게임 등록, CQS, 롤백...");
 $("notice").textContent=t("Technical preview: connected account and admin features require authorized access. The offline environment has no production DB; MCP and real payouts are not available.","기술 검증: 계정·관리자 기능은 승인된 연동 환경에서만 이용합니다. 오프라인 환경은 운영 DB와 미연결이며 MCP와 실제 송금은 제공하지 않습니다.");
 $("category-label").textContent=t("Role / topic","역할 / 주제");$("type-label").textContent=t("Content type","콘텐츠 유형");$("clear").textContent=t("Clear filters","필터 초기화");
 options("category",[["all",t("All topics","전체 주제")],...Object.entries(labels).map(([k,v])=>[k,l(v)])]);options("type",[["all",t("Guides + FAQs","가이드 + FAQ")],["guide",t("Guides only","가이드만")],["faq",t("FAQs only","FAQ만")]]);
 $("browse-title").textContent=t("Browse guides","가이드 찾아보기");$("faq-title").textContent=t("Frequently asked questions","자주 묻는 질문");$("footer").textContent=t("AI GAMENOVENT · LATIS GAME HUB · Help v1.2.0 · Updated 2026-12-08","AI GAMENOVENT · LATIS GAME HUB · 도움말 v1.2.0 · 개정 2026-12-08");renderResults();
}
$("language").onclick=()=>{lang=1-lang;window.AGNLanguage.set(lang?"ko":"en");const u=new URL(location.href);u.searchParams.delete("lang");history.replaceState(null,"",u);render();};$("search").oninput=renderResults;$("category").onchange=renderResults;$("type").onchange=renderResults;
$("clear").onclick=()=>{$("search").value="";$("category").value="all";$("type").value="all";renderResults();};
window.addEventListener("hashchange",()=>{const d=data.find(d=>"#"+d.id===location.hash);if(d){selected=d.id;$("search").value="";$("category").value="all";$("type").value="all";renderResults();}});
render();
})();
