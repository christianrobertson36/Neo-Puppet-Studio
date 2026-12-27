/* Reviewed alternate artwork; never apply standing-rig meshes to replacement poses. */
(function(root){
'use strict';
const slots=['sit','point-left','point-right','wave-left','wave-right','guitar','custom'];
const names={sit:'Sit','point-left':'Point / reach left','point-right':'Point / reach right','wave-left':'Wave left','wave-right':'Wave right',guitar:'Guitar pose',custom:'Custom pose'};
const defaults={sit:65,'point-left':100,'point-right':100,'wave-left':100,'wave-right':100,guitar:100,custom:100};
function cleanPoses(input,available){
 const out={};
 for(const action of slots){
  const p=input?.[action];
  if(p&&typeof p.image==='string'&&/^Assets\/RigPose_[A-Za-z0-9_-]{1,64}\.png$/.test(p.image)&&available(p.image)&&Number.isFinite(p.height)&&p.height>=25&&p.height<=150)out[action]={image:p.image,height:p.height};
 }
 return out;
}
function actions(motion,poses){return [...new Set(['idle',...(motion||[]),...slots.filter(k=>poses?.[k])])]}
function poseAt(poses,action,time){
 if(action.startsWith('wave-')&&time>=2.1)return null;
 return poses?.[action]||null;
}
function geometry(standingHeight,ratio,w,h){
 const height=standingHeight*ratio/100;
 return {w:height*w/h,h:height,y:standingHeight/2-height};
}
const api={slots,names,defaults,cleanPoses,actions,poseAt,geometry};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.NeoPoses=api;
})(typeof window==='undefined'?globalThis:window);
