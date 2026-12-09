/* First-party UI language only. No account data, network or third-party game access. */
(function(root){
'use strict';
const KEY='agn.ui.language.v1';
const valid=v=>v==='ko'||v==='en';
let memory=null;
function saved(){
 for(const name of ['localStorage','sessionStorage']){
  try{const value=root[name].getItem(KEY);if(valid(value))return value}catch{}
 }
 return valid(memory)?memory:null;
}
function get(){
 const v=saved();if(v)return v;
 try{const p=new URL(root.location.href).searchParams.get('lang');if(valid(p))return p}catch{}
 return /^ko(?:-|$)/i.test(root.navigator?.language||'')?'ko':'en';
}
function set(value){
 if(!valid(value))return false;
 memory=value;
 for(const name of ['localStorage','sessionStorage'])try{root[name].setItem(KEY,value)}catch{}
 return true;
}
function restoreCached(){
 // A page restored from bfcache may predate a selection made on a different page.
 // Reload only on history restoration, not while actively playing or editing.
 if(valid(root.document.documentElement.lang)&&root.document.documentElement.lang!==get())root.location.reload();
}
root.addEventListener('pageshow',e=>{if(e.persisted)restoreCached()});
root.AGNLanguage=Object.freeze({get,set});
})(window);
