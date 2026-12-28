/* Pure project timeline and read-only export preflight helpers. */
(function(root){
'use strict';
const array=v=>Array.isArray(v)?v:[];
const finite=Number.isFinite;
const keyFields=['x','y','size','rot'],cameraFields=['x','y','size','z','px','py'];
const labels={rigCues:'Action',rigViewCues:'View',rigTravel:'Walk',keys:'Camera / position',dialogue:'Dialogue',audioClips:'Audio'};
function events(scene,actorId=''){
 const list=[];
 for(const kind of ['dialogue','audioClips'])for(const [i,c] of array(scene?.[kind]).entries())if(finite(c?.t)&&(!actorId||actorId===c.actorId))list.push({kind,index:i,t:c.t,actorId:c.actorId,actor:array(scene.items).find(a=>a.id===c.actorId)?.name,label:kind==='dialogue'?String(c.text).slice(0,80):String(c.name),duration:c.duration});
 for(const [i,k] of array(scene?.keys).entries())if(finite(k?.t)&&!actorId)list.push({kind:'keys',index:i,t:k.t,label:'Camera / position'});
 for(const a of array(scene?.items)){
  if(actorId&&a.id!==actorId)continue;
  for(const kind of ['rigCues','rigViewCues','rigTravel'])for(const [i,c] of array(a[kind]).entries())if(finite(c?.t)){
   const label=kind==='rigCues'?String(c.action):kind==='rigViewCues'?String(c.view):'Walk '+(c.dx<0?'left':'right')+' '+Math.round(Math.abs(c.dx))+'px';
   list.push({kind,index:i,t:c.t,actorId:a.id,actor:a.name||'Character',label,duration:kind==='rigTravel'?c.duration:undefined});
  }
 }
 return list.sort((a,b)=>a.t-b.t||a.kind.localeCompare(b.kind));
}
function changeCue(scene,event,newTime,changes={}){
 const old=['keys','dialogue','audioClips'].includes(event.kind)?array(scene[event.kind]):array(array(scene.items).find(a=>a.id===event.actorId)?.[event.kind]);
 if(!Object.hasOwn(labels,event.kind)||!old[event.index])throw Error('Cue no longer exists');
 if(newTime==null)return old.filter((_,i)=>i!==event.index);
 if(!finite(newTime)||newTime<0||newTime>=scene.len)throw Error('Choose a time within the scene');
 if(!['audioClips','dialogue'].includes(event.kind)&&old.some((c,i)=>i!==event.index&&Math.abs(c.t-newTime)<.005))throw Error('A cue of this type already exists at that time');
 const patch={t:newTime};
 if(['dialogue','audioClips'].includes(event.kind)&&changes.duration!==undefined){
  const duration=changes.duration;
  if(!finite(duration)||duration<=0||newTime+duration>scene.len+.001)throw Error('Cue duration must fit inside the scene');
  patch.duration=duration;
 }
 if(event.kind==='dialogue'&&changes.text!==undefined){
  if(typeof changes.text!=='string'||!changes.text.trim()||changes.text.length>400)throw Error('Enter dialogue under 400 characters');
  patch.text=changes.text.trim();
 }
 return old.map((c,i)=>i===event.index?{...c,...patch}:c).sort((a,b)=>a.t-b.t);
}
function preserveBase(previous,next,localTime,force=false){
 if(!previous||(!force&&!array(previous.keys).length)||localTime<=.005)return next;
 // A seek renders interpolated coordinates; they must not overwrite
 // the initial frame when saving or editing unrelated cue properties.
 const out={...next};
 for(const k of cameraFields)if(finite(previous[k]))out[k]=previous[k];
 const old=new Map(array(previous.layers).map(a=>[a.id,a]));
 out.layers=array(next.layers).map(a=>{const base=old.get(a.id);if(!base)return a;const copy={...a};for(const k of keyFields)if(finite(base[k]))copy[k]=base[k];return copy});
 const by=new Map(out.layers.map(a=>[a.id,a]));
 out.items=array(next.items).map(a=>{const base=by.get(a.id);if(!base)return a;const copy={...a};for(const k of keyFields)if(finite(base[k]))copy[k]=base[k];return copy});
 return out;
}
function playbackTime(clock,wall,audioTime,audioRunning){
 return audioRunning&&finite(audioTime)?Math.max(clock,audioTime):Math.max(clock,wall);
}
function audit(shots,ctx={}){
 const issues=[],add=(severity,code,message,scene=null,actor=null)=>issues.push({severity,code,message,scene,actor});
 const scenes=array(shots);let duration=0,actors=0,cues=0;
 if(!scenes.length)add('error','no-scenes','Add at least one scene.');
 if(ctx.encoder===false)add('error','no-encoder','This browser does not support an available video recording format.');
 let sceneIndex=-1;
 for(const s of scenes){
  sceneIndex++;
  if(!s||!finite(s.len)||s.len<.1||s.len>3600){add('error','scene-duration','Scene duration is invalid.',sceneIndex);continue}
  duration+=s.len;
  if(!cameraFields.every(k=>finite(s[k]))||s.size<=0||s.z<=0)add('error','camera-transform','Scene camera or Sid transform is invalid.',sceneIndex);
  const items=array(s.items),ids=new Set();
  if(s.bg==='Custom'&&!ctx.imageReady?.(s.scene))add('warning','background','Custom background is missing; a slate background will be used.',sceneIndex);
  if(s.bg==='Club'&&ctx.clubReady===false)add('warning','background','Club background is unavailable; a slate background will be used.',sceneIndex);
  if(s.sid&&s.sid!=='Hidden'&&ctx.sidReady&&!ctx.sidReady(s.sid))add('warning','sid-artwork','Selected Sid artwork is unavailable; review or hide Sid.',sceneIndex);
  if(!items.length&&(!s.sid||s.sid==='Hidden'))add('info','empty-stage','No character layers in this scene. This may be intentional.',sceneIndex);
  for(const a of items){
   actors++;const name=a?.name||'Character';
   if(!a||!a.id||ids.has(a.id)){add('error','actor-id','Missing or duplicate layer identity; camera keys cannot reliably target this layer.',sceneIndex,name);continue}
   ids.add(a.id);
   if(!ctx.imageReady?.(a.im))add('error','missing-image','Layer image is unavailable.',sceneIndex,name);
   if(!keyFields.every(k=>finite(a[k]))||a.size<=0)add('error','transform','Layer position, rotation or scale is invalid.',sceneIndex,name);
   const available=p=>ctx.rigFor?.(p);
   const base=available(a.rig);
   if(a.rig&&!base)add('warning','rig-missing','Rig metadata is missing; only resting artwork may be displayed.',sceneIndex,name);
   const rigAt=t=>{
    const views=Object.fromEntries(Object.entries(a.rigViews||{}).filter(([,p])=>available(p)));
    const key=ctx.chooseView?.(views,a.rigBaseView,a.rigViewCues,t);
    return available(views[key])||base;
   };
   const actionsAt=t=>ctx.actionsFor?.(a,rigAt(t))||[];
   const checkTime=(c,kind)=>{
    cues++;
    if(!c||!finite(c.t)||c.t<0||c.t>=s.len){add('warning','cue-outside',kind+' cue is outside the visible scene length.',sceneIndex,name);return false}
    return true;
   };
   for(const kind of ['rigCues','rigViewCues','rigTravel']){
    const ordered=array(a[kind]).filter(c=>finite(c?.t)).slice().sort((a,b)=>a.t-b.t);
    if(ordered.some((c,i)=>i>0&&Math.abs(c.t-ordered[i-1].t)<.005))add('warning','cue-collision','Multiple '+labels[kind].toLowerCase()+' cues share the same time.',sceneIndex,name);
   }
   for(const c of array(a.rigViewCues)){
    if(!checkTime(c,'View'))continue;
    if(!available(a.rigViews?.[c.view]))add('warning','view-missing','View '+String(c.view)+' is unavailable.',sceneIndex,name);
    const active=array(a.rigCues).filter(k=>finite(k?.t)&&k.t<=c.t).sort((x,y)=>x.t-y.t).pop();
    if(active&&active.action!=='idle'&&!actionsAt(c.t).includes(active.action))add('warning','view-action','View change falls back to idle for '+active.action+'.',sceneIndex,name);
   }
   for(const c of array(a.rigCues)){
    if(!checkTime(c,'Action'))continue;
    if(!actionsAt(c.t).includes(c.action))add('warning','action-unavailable','Action '+String(c.action)+' is unavailable in the active view.',sceneIndex,name);
   }
   for(const [i,p] of array(a.rigTravel).entries()){
    if(!checkTime(p,'Walking path'))continue;
    if(!finite(p.duration)||p.duration<=0||!finite(p.dx)||p.dx===0||![1,-1].includes(p.direction)){
     add('warning','travel-invalid','Walking path has invalid distance, direction or duration.',sceneIndex,name);continue
    }
    if(rigAt(p.t)?.id!==p.rig||!actionsAt(p.t).includes('walk'))add('warning','travel-view','Walking path does not match a walk-ready active view.',sceneIndex,name);
    if(p.t+p.duration>s.len+.005)add('warning','travel-length','Walking path extends beyond the scene end.',sceneIndex,name);
    const interrupt=[...array(a.rigCues),...array(a.rigViewCues),...array(a.rigTravel).filter((_,j)=>i!==j)].some(c=>finite(c?.t)&&c.t>p.t+.005&&c.t<p.t+p.duration-.005);
    if(interrupt)add('info','travel-interrupt','Walking path will stop at the next action, view or path cue.',sceneIndex,name);
   }
   for(const [rigId,poses] of Object.entries(a.rigPoses||{}))for(const [action,p] of Object.entries(poses||{})){
    if(!ctx.poseReady?.(p?.image))add('warning','pose-missing','Saved '+action+' pose image is unavailable.',sceneIndex,name);
   }
  }
  for(const k of array(s.keys)){
   cues++;
   if(!finite(k?.t)||k.t<0||k.t>=s.len)add('warning','key-outside','Camera/position key falls outside the scene.',sceneIndex);
   if(!k||!cameraFields.every(f=>finite(k[f]))||k.size<=0||k.z<=0||array(k.layers).some(a=>!keyFields.every(f=>finite(a?.[f]))||a.size<=0))add('error','key-transform','Camera/position key has invalid coordinates or scale.',sceneIndex);
   if(array(k?.layers).some(a=>!ids.has(a.id)))add('info','stale-key','A camera/position key references a removed actor.',sceneIndex);
  }
 }
 if(ctx.hasAudio){
  if(!finite(ctx.audioDuration)||ctx.audioDuration<=0)add('error','audio-unready','Soundtrack metadata is not ready; wait for it to load.');
  else if(ctx.audioDuration<duration-.15)add('warning','audio-short','Soundtrack ends '+(duration-ctx.audioDuration).toFixed(1)+'s before the film; the remaining video will be silent.');
  else if(ctx.audioDuration>duration+.15)add('warning','audio-long','The film ends '+(ctx.audioDuration-duration).toFixed(1)+'s before the soundtrack; the track will be cut at film end.');
 }
 if(duration>600)add('warning','long-recording','Long browser recordings can use substantial memory. Keep the tab visible and consider shorter scenes.');
 const counts={error:issues.filter(i=>i.severity==='error').length,warning:issues.filter(i=>i.severity==='warning').length,info:issues.filter(i=>i.severity==='info').length};
 return {duration,scenes:scenes.length,actors,cues,issues,counts,blocked:counts.error>0};
}
const api={events,changeCue,preserveBase,playbackTime,audit};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.NeoTimeline=api;
})(typeof window==='undefined'?globalThis:window);
