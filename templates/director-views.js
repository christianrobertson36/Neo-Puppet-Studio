/* View sets contain explicit, reviewed puppet imports; no synthetic angle conversion. */
(function(root){
'use strict';
const slots=['front','three-quarter','side','rear-quarter','back'];
const labels={'front':'Front · 0°','three-quarter':'Front ¾ · 45°','side':'Side · 90°','rear-quarter':'Rear ¾ · 135°','back':'Back · 180°'};
const isRig=p=>typeof p==='string'&&/^Assets\/Rig_[a-f0-9]{32}\.json$/.test(p);
function cleanViews(input,available){
 const out={},seen=new Set();
 if(!input||typeof input!=='object')return out;
 for(const s of slots){const p=input[s];if(isRig(p)&&available(p)&&!seen.has(p)){out[s]=p;seen.add(p)}}
 return out;
}
function chooseView(views,base,cues,time,preview){
 const valid=s=>slots.includes(s)&&Object.hasOwn(views,s)&&isRig(views[s]);
 if(valid(preview))return preview;
 let last=null;
 for(const c of Array.isArray(cues)?cues:[])if(c&&valid(c.view)&&Number.isFinite(c.t)&&c.t>=0&&c.t<=time&&(!last||c.t>=last.t))last=c;
 return last?.view||(valid(base)?base:slots.find(valid));
}
function dimensions(baseWidth,baseHeight,width,height,size){
 // Original scene scale and center are fixed; differing angle widths vary,
 // not the height or floor contact.
 const H=size*10*baseHeight/Math.max(baseWidth,baseHeight);
 return [H*width/height,H];
}
const api={slots,labels,isRig,cleanViews,chooseView,dimensions};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.NeoViews=api;
})(typeof window==='undefined'?globalThis:window);
