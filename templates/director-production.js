/* Reusable timed actions, screenplay compiler and production helpers. */
(function(root){
'use strict';
const presets={
 greeting:[{t:0,action:'wave-right'},{t:2.1,action:'idle'}],
 point:[{t:0,action:'point-right'},{t:2,action:'idle'}],
 walk:[{t:0,action:'walk'},{t:3,action:'idle'}],
 sit:[{t:0,action:'sit'},{t:3,action:'idle'}],
 guitar:[{t:0,action:'guitar'},{t:4,action:'idle'}]
};
const keys={q:'wave-left',e:'wave-right',w:'walk',s:'idle',a:'point-left',d:'point-right',z:'sit',g:'guitar',v:'sing'};
const actionNames=[...new Set([...Object.values(keys),'custom'])];
const formats={landscape:{w:1920,h:1080,sx:0,sw:1920},portrait:{w:1080,h:1920,sx:656.25,sw:607.5}};
const finite=Number.isFinite;
function format(id){return formats[id]||formats.landscape}
function cleanKeys(value){
 const out={...keys};
 for(const [k,a] of Object.entries(value||{}))if(/^[a-z0-9]$/.test(k)&&actionNames.includes(a))out[k]=a;
 return out;
}
function addActions(existing,cues,start,len,supports){
 const additions=cues.map(c=>({t:+(start+c.t).toFixed(3),action:c.action}));
 for(const c of additions){
  if(!finite(c.t)||c.t<0||c.t>=len)throw Error('Action sequence does not fit this scene');
  if(!supports(c.action,c.t))throw Error('Unsupported action: '+c.action);
  if(additions.filter(a=>Math.abs(a.t-c.t)<.005).length!==1)throw Error('Duplicate action time');
 }
 return [...(existing||[]).filter(c=>!additions.some(a=>Math.abs(a.t-c.t)<.005)),...additions].sort((a,b)=>a.t-b.t);
}
function activeAt(list,t){return (list||[]).filter(c=>finite(c.t)&&finite(c.duration)&&t>=c.t&&t<c.t+c.duration)}
function mouth(rms,ratio,sensitivity){
 const energy=Math.min(1,rms*sensitivity);
 return energy<.09?-1:energy<.18?5:ratio>.94?0:ratio<.46?2:energy>.8?1:energy>.48?4:3;
}
// Approximate vocal shapes from signal energy and frequency bands. This is not ASR.
const visemes=['ah','oh','w-oo','ee','l','m'];
const fallbacks={ah:['ah','oh','ee','uh'],oh:['oh','w-oo','ah','uh'],'w-oo':['w-oo','oh','uh','ah'],ee:['ee','s','ah','l'],l:['l','d','ee','ah'],m:['m','f']};
function chooseMouth(index,patches){
 if(!Number.isInteger(index)||index<0||index>=visemes.length)return null;
 return fallbacks[visemes[index]].find(k=>Object.hasOwn(patches||{},k))||null;
}
// Seeded, random-looking blink timing. Different actor IDs get different
// sequences; playback, scrubbing and repeated exports agree at the same time.
function blinkAt(time,identity){
 if(!finite(time)||time<0)return false;
 const period=4,cycle=Math.floor(time/period),local=time-cycle*period;
 let seed=2166136261;
 for(const c of String(identity??'character'))seed=Math.imul(seed^c.charCodeAt(0),16777619);
 const random=salt=>{
  let x=seed^Math.imul(cycle+1,0x9e3779b1)^salt;
  x=Math.imul(x^(x>>>16),0x85ebca6b);x=Math.imul(x^(x>>>13),0xc2b2ae35);
  return ((x^(x>>>16))>>>0)/4294967296;
 };
 const start=.85+random(0x243f6a88)*2.3,duration=.14+random(0x13198a2e)*.05;
 return local>=start&&local<start+duration;
}
function voiceFeatures(samples,spectrum,sampleRate,fftSize){
 let sum=0;for(const v of samples||[])sum+=v*v;
 const rms=Math.sqrt(sum/Math.max(1,samples?.length||0));
 const band=(low,high)=>{
  if(!spectrum?.length||!finite(sampleRate)||!finite(fftSize)||sampleRate<=0||fftSize<=0)return 0;
  const start=Math.max(0,Math.ceil(low*fftSize/sampleRate)),end=Math.min(spectrum.length,Math.floor(high*fftSize/sampleRate)+1);
  let power=0;for(let i=start;i<end;i++)power+=spectrum[i];return power/Math.max(1,end-start);
 };
 const lower=band(220,950),upper=band(1250,3000);
 return {rms,ratio:upper/(1+lower)};
}
function voiceTracker(){
 let lastTime=null,energy=0,shape=-1,changedAt=0,belowSince=null;
 return {
  reset(){lastTime=null;energy=0;shape=-1;changedAt=0;belowSince=null},
  update(features,sensitivity,time){
   if(!finite(time)||!finite(features?.rms)||!finite(features?.ratio)||!finite(sensitivity))return -1;
   if(lastTime!==null&&time<lastTime){this.reset()}
   const dt=lastTime===null?.06:Math.max(0,Math.min(.25,time-lastTime));lastTime=time;
   const raw=Math.max(0,Math.min(1,features.rms*Math.max(0,sensitivity)));
   // Fast attack, slightly slower release. Explicit silence closes the mouth.
   const smoothing=1-Math.exp(-dt/(raw>energy?.035:.065));
   energy+=(raw-energy)*smoothing;
   if(raw<.055){if(belowSince===null)belowSince=time;if(time-belowSince>=.055){shape=-1;changedAt=time;return shape}}
   else belowSince=null;
   const candidate=mouth(energy,features.ratio,1);
   if(shape===-1&&candidate>=0&&raw>=.09||candidate===-1&&raw<.055||candidate!==shape&&time-changedAt>=.095){
    shape=candidate;changedAt=time;
   }
   return shape;
  }
 };
}
function clipWindow(clip,seek,total){
 const start=Math.max(clip.t,seek),end=Math.min(clip.t+clip.duration,total);
 if(end<=start)return null;
 return {delay:start-seek,offset:start-clip.t,duration:end-start};
}
function parseScript(text){
 if(typeof text!=='string'||text.length>50000)throw Error('Script exceeds 50,000 characters');
 const scenes=[];let current;
 const number=(v,min,max,label)=>{const n=Number(v);if(v===''||!finite(n)||n<min||n>max)throw Error('Invalid '+label);return n};
 for(const [index,line] of text.split(/\r?\n/).entries()){
  const src=line.trim();if(!src||src.startsWith('#'))continue;
  const m=src.match(/^(SCENE|CAST|ACTION|SAY|VIEW|AUDIO)\s+(.+)$/i);
  try{
   if(!m)throw Error('Expected SCENE, CAST, ACTION, SAY, VIEW or AUDIO');
   const kind=m[1].toUpperCase(),p=m[2].split('|').map(v=>v.trim()),[a,b,c,d,e]=p;
   if(kind==='SCENE'){
    if(p.length!==2||!a||a.length>80||scenes.length>=60)throw Error('SCENE name | seconds (maximum 60 scenes)');
    current={name:a,len:number(b,.1,3600,'scene duration'),cast:[],actions:[],views:[],dialogue:[],audio:[]};scenes.push(current);continue;
   }
   if(!current)throw Error('Start with SCENE');
   if(kind==='CAST'){
    if(p.length!==4||!/^[\w-]{1,32}$/.test(a)||!b||current.cast.some(v=>v.alias===a)||current.cast.length>=20)throw Error('CAST alias | library character | x | size; aliases must be unique');
    current.cast.push({alias:a,asset:b,x:number(c,0,1920,'x position'),size:number(d,5,190,'size')});continue;
   }
   if(!(kind==='AUDIO'&&b==='-')&&!current.cast.some(v=>v.alias===b))throw Error('Unknown cast alias '+b);
   const t=number(a,0,current.len,'cue time');if(t>=current.len)throw Error('Cue must be before scene end');
   if(kind==='AUDIO'){
    if(p.length!==4||!/^Audio\/Clip_[\w-]{1,75}\.bin$/.test(c))throw Error('AUDIO time | alias or - | saved clip path | volume %');
    current.audio.push({t,alias:b,path:c,volume:number(d,0,100,'volume')/100});
   }else if(kind==='SAY'){
    const duration=number(c,.1,3600,'dialogue duration'),caption=p.slice(3).join(' | ');
    if(p.length<4||!caption||caption.length>400||t+duration>current.len+.001)throw Error('SAY time | alias | duration | text (must fit scene)');
    current.dialogue.push({t,alias:b,duration,text:caption});
   }else{
    if(p.length!==3||!c)throw Error(kind+' time | alias | '+(kind==='VIEW'?'angle':'action'));
    const list=kind==='ACTION'?current.actions:current.views;
    if(list.some(v=>v.alias===b&&Math.abs(v.t-t)<.005))throw Error('Duplicate '+kind.toLowerCase()+' cue');
    list.push({t,alias:b,[kind==='ACTION'?'action':'view']:c});
   }
  }catch(err){throw Error('Line '+(index+1)+': '+err.message)}
 }
 if(!scenes.length)throw Error('Add at least one scene');
 return scenes;
}
function compileScript(text,resolve,makeId,actionsAt,viewKeys){
 const plan=parseScript(text);
 return plan.map(s=>{
  const aliases=new Map(),actors=s.cast.map(c=>{
   const source=resolve(c.asset);if(!source)throw Error(s.name+': unknown or ambiguous character '+c.asset);
   const actor={...source,id:makeId(),name:c.alias,x:c.x,size:c.size,rigCues:[],rigViewCues:[],rigTravel:[]};aliases.set(c.alias,actor);return actor;
  });
  for(const v of s.views){const actor=aliases.get(v.alias);if(!viewKeys(actor).includes(v.view))throw Error(s.name+': '+v.alias+' has no '+v.view+' view');actor.rigViewCues.push({t:v.t,view:v.view})}
  for(const a of actors)a.rigViewCues.sort((a,b)=>a.t-b.t);
  for(const v of s.actions){const actor=aliases.get(v.alias);actor.rigCues=addActions(actor.rigCues,[{t:0,action:v.action}],v.t,s.len,(action,t)=>actionsAt(actor,t).includes(action))}
  return {name:s.name,len:s.len,actors,dialogue:s.dialogue.map(({alias,...d})=>({...d,actorId:aliases.get(alias).id})),audio:s.audio.map(({alias,...c})=>({...c,actorId:alias==='-'?'':aliases.get(alias).id}))};
 });
}

function sceneJobPayload(input={}){
 const asset=String(input.asset||'').trim(),prompt=String(input.prompt||'').trim(),name=String(input.name||'').trim(),quality=input.quality;
 if(!/^(Assets|Scenes)\/[A-Za-z0-9_-]{1,80}\.png$/.test(asset))throw Error('Choose a saved PNG still path such as Assets/scene_5.png');
 if(!prompt||prompt.length>2000)throw Error('Enter an animation prompt (maximum 2,000 characters)');
 if(!['draft','final'].includes(quality))throw Error('Quality must be draft or final');
 if(name&&!/^[A-Za-z0-9_-]{1,60}$/.test(name))throw Error('Output name may use letters, numbers, underscores and hyphens (maximum 60 characters)');
 const seed=Number(input.seed??42);
 if(!Number.isInteger(seed)||seed<0||seed>4294967295)throw Error('Seed must be a whole number from 0 to 4294967295');
 return {asset,prompt,quality,...(name?{name}:{}),rife:!!input.rife,upscale:!!input.upscale,seed};
}
function serverJobState(job){
 const status=String(job?.status||'unknown');
 return {status,done:status==='done',failed:['error','failed'].includes(status),running:['queued','running','rendering'].includes(status)};
}
function serverRenderShots(shots,pathFor){
 const included=[],skipped=[];
 for(const shot of shots||[]){
  const scene=pathFor?pathFor(shot):shot?.scene;
  if(/^Scenes\/[A-Za-z0-9_-]{1,80}\.(mp4|webm)$/.test(scene||''))included.push({name:shot.name,len:shot.len,scene});
  else skipped.push(shot);
 }
 return {included,skipped};
}
const api={presets,keys,actionNames,formats,format,cleanKeys,addActions,activeAt,mouth,voiceFeatures,voiceTracker,chooseMouth,blinkAt,clipWindow,parseScript,compileScript,sceneJobPayload,serverJobState,serverRenderShots};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.NeoProduction=api;
})(typeof globalThis!=='undefined'?globalThis:this);
