'use strict';
(function(){
 function render(){
  const lang=window.AGNLanguage.get();
  document.documentElement.lang=lang;
  for(const el of document.querySelectorAll('[data-en][data-ko]'))el.textContent=el.dataset[lang];
  document.getElementById('landing-language').textContent=lang==='ko'?'English':'한국어';
 }
 document.getElementById('landing-language').onclick=()=>{window.AGNLanguage.set(window.AGNLanguage.get()==='ko'?'en':'ko');render()};
 render();
})();
