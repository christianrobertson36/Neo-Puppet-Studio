/* Recording state and recoverable take metadata, shared by browser and tests. */
(function(root){
'use strict';
const LIMIT=1200000000;
function encoder(has,supported){
 if(typeof supported!=='function')return null;
 const choices=has?['video/mp4;codecs=avc1.420028,mp4a.40.2','video/mp4','video/webm;codecs=vp8,opus','video/webm']:['video/mp4;codecs=avc1.420028','video/mp4','video/webm;codecs=vp8','video/webm'];
 return choices.find(m=>supported(m))||null;
}
function session(){
 let state='idle',reason='';
 return {
  get state(){return state},get reason(){return reason},get busy(){return state!=='idle'},
  begin(){if(state!=='idle')return false;state='starting';reason='';return true},
  started(){if(state!=='starting')return false;state='recording';return true},
  stop(why=''){if(!['starting','recording'].includes(state))return false;state='stopping';reason=why;return true},
  fail(why){reason=why||reason||'Recording failed';state='stopping'},
  reset(){state='idle';reason=''}
 };
}
function takeInfo({size,type,name,id,partial}){
 if(!Number.isFinite(size)||size<=0)throw Error('No frames recorded');
 const ext=type?.includes('mp4')?'mp4':'webm';
 const stem=String(name||'Film').replace(/[^a-z0-9_-]/ig,'_').slice(0,36)||'Film';
 const file=stem+(partial?'_partial':'')+'.'+ext;
 return {file,path:'Exports/'+id+'_'+file,ext,size,partial:!!partial,canSave:size<=LIMIT};
}
const api={LIMIT,encoder,session,takeInfo};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.NeoRecording=api;
})(typeof globalThis!=='undefined'?globalThis:this);
