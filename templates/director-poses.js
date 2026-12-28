/* Reviewed alternate artwork; never apply standing-rig meshes to replacement poses. */
(function(root){
'use strict';
const slots=['sit','point-left','point-right','wave-left','wave-right','guitar','sing','custom'];
const names={sit:'Sit','point-left':'Point / reach left','point-right':'Point / reach right','wave-left':'Wave left','wave-right':'Wave right',guitar:'Guitar pose',sing:'Sing / microphone pose',custom:'Custom pose'};
const defaults={sit:65,'point-left':100,'point-right':100,'wave-left':100,'wave-right':100,guitar:100,sing:100,custom:100};
// Explicit normalized landmarks for a reviewed guitar-holding pose. No automatic
// standing-rig retargeting, and old static poses remain compatible.
function cleanPerformance(value){
 if(!['guitar','sing'].includes(value?.kind))return null;
 const point=v=>Array.isArray(v)&&v.length===2&&v.every(n=>Number.isFinite(n)&&n>=0&&n<=1);
 const {hip,neck,elbow,hand}=value;
 if(value.kind==='sing'){
  if(!point(neck)||neck[1]<.12||neck[1]>.60)return null;
  const face=cleanFace(value.face,neck[1]);if(!face?.mouth)return null;
  return {kind:'sing',neck:[...neck],face};
 }
 if(![hip,neck,elbow,hand].every(point)||hip[1]-neck[1]<.16||hip[1]<.45||hip[1]>.8||neck[1]<.12||elbow[1]<neck[1]||hand[1]<neck[1]||elbow[1]>hip[1]+.02||hand[1]>hip[1]+.02||Math.hypot(elbow[0]-hand[0],elbow[1]-hand[1])<.07)return null;
 const face=cleanFace(value.face,neck[1]);
 return {kind:'guitar',hip:[...hip],neck:[...neck],elbow:[...elbow],hand:[...hand],...(face?{face}:{})};
}
// Facial artwork is opt-in for a calibrated pose, not inherited from the standing rig.
function cleanFace(value,neckY){
 const out={};
 for(const key of ['mouth','left blink','right blink']){
  const r=value?.[key];
  if(!Array.isArray(r)||r.length!==4||!r.every(Number.isFinite))continue;
  const [x,y,w,h]=r,eye=key!=='mouth';
  if(x<0||y<0||w<(eye?.015:.035)||w>(eye?.25:.6)||h<(eye?.01:.02)||h>(eye?.15:.25)||x+w>1||y+h>1||y+h>neckY+.025)continue;
  out[key]=[...r];
 }
 // No overlapping facial targets: preserve the existing mouth and reject unsafe eyes.
 const overlaps=(a,b)=>a&&b&&a[0]<b[0]+b[2]&&b[0]<a[0]+a[2]&&a[1]<b[1]+b[3]&&b[1]<a[1]+a[3];
 for(const key of ['left blink','right blink'])if(overlaps(out[key],out.mouth))delete out[key];
 if(overlaps(out['left blink'],out['right blink'])){delete out['left blink'];delete out['right blink']}
 return Object.keys(out).length?out:null;
}
// Render to a reusable full-pose scratch canvas, so mouth and body share the same mesh.
// Fade the rectangular patch edges into the pose. Silence returns the untouched image.
function paintPreparedFace(canvas,patchCanvas,im,atlas,patches,name,face,blink=false){
 const w=im.naturalWidth||im.width,h=im.naturalHeight||im.height;
 if(!atlas||!w||!h)return im;
 const aw=atlas.naturalWidth||atlas.width,ah=atlas.naturalHeight||atlas.height,targets=[];
 for(const [slot,key] of [[name,'mouth'],...(blink?[['left blink','left blink'],['right blink','right blink']]:[])]){
  const src=patches?.[slot]?.source,r=face?.[key];
  if(!slot||!Array.isArray(src)||src.length!==4||!Array.isArray(r)||r.length!==4)continue;
  const [sx,sy,sw,sh]=src;
  if(!src.every(Number.isFinite)||sx<0||sy<0||sw<=0||sh<=0||sx+sw>aw||sy+sh>ah)continue;
  targets.push({src,r});
 }
 if(!targets.length)return im;
 if(canvas.width!==w)canvas.width=w;if(canvas.height!==h)canvas.height=h;
 const g=canvas.getContext('2d');g.clearRect(0,0,w,h);g.drawImage(im,0,0,w,h);
 for(const {src:[sx,sy,sw,sh],r} of targets){
  if(patchCanvas.width!==sw)patchCanvas.width=sw;if(patchCanvas.height!==sh)patchCanvas.height=sh;
  const pg=patchCanvas.getContext('2d');
  pg.save();pg.clearRect(0,0,sw,sh);pg.drawImage(atlas,sx,sy,sw,sh,0,0,sw,sh);
  pg.globalCompositeOperation='destination-in';
  for(const [x,y] of [[sw,0],[0,sh]]){
   const gradient=pg.createLinearGradient(0,0,x,y);
   gradient.addColorStop(0,'transparent');gradient.addColorStop(.1,'black');
   gradient.addColorStop(.9,'black');gradient.addColorStop(1,'transparent');
   pg.fillStyle=gradient;pg.fillRect(0,0,sw,sh);
  }
  pg.restore();
  g.drawImage(patchCanvas,r[0]*w,r[1]*h,r[2]*w,r[3]*h);
 }
 return canvas;
}
function cleanPoses(input,available){
 const out={};
 for(const action of slots){
  const p=input?.[action];
  if(p&&typeof p.image==='string'&&/^Assets\/RigPose_[A-Za-z0-9_-]{1,64}\.png$/.test(p.image)&&available(p.image)&&Number.isFinite(p.height)&&p.height>=25&&p.height<=150){const performance=['guitar','sing'].includes(action)&&p.performance?.kind===action&&cleanPerformance(p.performance);out[action]={image:p.image,height:p.height,...(performance?{performance}:{})};}
 }
 return out;
}
function actions(motion,poses){return [...new Set(['idle',...(motion||[]),...slots.filter(k=>poses?.[k])])]}
function poseAt(poses,action,time){
 if(action.startsWith('wave-')&&time>=2.1)return null;
 return poses?.[action]||null;
}
// A singing-reference image may already show an open mouth. Use the
// existing closed-mouth slot in pauses, rather than leaving it open.
function preparedVoiceName(profile,name,patches){
 return name||((profile?.kind==='sing'&&patches?.m)?'m':null);
}
function geometry(standingHeight,ratio,w,h){
 const height=standingHeight*ratio/100;
 return {w:height*w/h,h:height,y:standingHeight/2-height};
}
const api={slots,names,defaults,cleanPerformance,cleanFace,paintPreparedFace,cleanPoses,actions,poseAt,geometry,preparedVoiceName};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.NeoPoses=api;
})(typeof window==='undefined'?globalThis:window);
