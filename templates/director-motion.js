/* Independent Neo 2D motion: uses authored anchors, not Adobe's runtime. */
(function(root){
'use strict';
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
const smooth=v=>{v=clamp(v,0,1);return v*v*(3-2*v)};
const dist=(a,b)=>Math.hypot(b[0]-a[0],b[1]-a[1]);
const angle=(a,b)=>Math.atan2(b[1]-a[1],b[0]-a[0]);
const rotate=(p,o,a)=>{const x=p[0]-o[0],y=p[1]-o[1],c=Math.cos(a),s=Math.sin(a);return [o[0]+c*x-s*y,o[1]+s*x+c*y]};
const add=(p,v)=>[p[0]+v[0],p[1]+v[1]];
const sub=(a,b)=>[a[0]-b[0],a[1]-b[1]];
const mix=(a,b,u)=>[a[0]+(b[0]-a[0])*u,a[1]+(b[1]-a[1])*u];
function cueAt(cues,t,actions){
 let last=null;
 for(const c of cues||[])if(c&&Number.isFinite(c.t)&&c.t>=0&&c.t<=t&&typeof c.action==='string'&&(!last||c.t>=last.t))last=c;
 return last&&actions.includes(last.action)?{action:last.action,time:Math.max(0,t-last.t)}:{action:'idle',time:0};
}
function legPose(p,t,side,bob,options={}){
 const hip=p.pivot,knee=p.joint,ankle=p.end;
 const a=dist(hip,knee),b=dist(knee,ankle);
 if(a<2||b<2||t<=.001)return null;
 // Alternating stance/swing. Solve both bone lengths without scaling.
 const u=(t/1.12+(side==='left'?.5:0))%1;
 const swing=u>=.56, q=swing?(u-.56)/.44:u/.56;
 const step=.087*(a+b),dx=step*(swing?2*smooth(q)-1:1-2*q);
 const lift=swing?.078*(a+b)*Math.sin(Math.PI*q):0;
 const strength=options.strength??smooth(t/.3);
 const target=[ankle[0]+dx*strength*(options.direction===-1?-1:1),ankle[1]-lift*strength-bob];
 let d=dist(hip,target),dir=angle(hip,target);
 d=clamp(d,Math.abs(a-b)+.01,a+b-.01);
 const end=[hip[0]+Math.cos(dir)*d,hip[1]+Math.sin(dir)*d];
 const restCross=(knee[0]-hip[0])*(ankle[1]-hip[1])-(knee[1]-hip[1])*(ankle[0]-hip[0]);
 // Prefer the authored bend direction; a straight leg bends forwards.
 const bend=restCross<-.01?1:-1;
 const ar=dir+bend*Math.acos(clamp((a*a+d*d-b*b)/(2*a*d),-1,1));
 const next=[hip[0]+a*Math.cos(ar),hip[1]+a*Math.sin(ar)];
 return {knee:next,ankle:end,upper:ar-angle(hip,knee),lower:angle(next,end)-angle(knee,ankle)};
}
function legVertex(v,p,pose){
 const upper=rotate(v,p.pivot,pose.upper);
 const lower=add(rotate(v,p.joint,pose.lower),sub(pose.knee,p.joint));
 const foot=add(v,sub(pose.ankle,p.end));
 const blend=Math.max(5,dist(p.pivot,p.joint)*.12);
 const footBlend=Math.max(5,dist(p.joint,p.end)*.08);
 return mix(mix(upper,lower,smooth((v[1]-p.joint[1]+blend)/(2*blend))),
 foot,smooth((v[1]-p.end[1]+footBlend)/(2*footBlend)));
}
function armPose(p,t,action){
 if(!p.pivot||!p.joint||!p.end||dist(p.pivot,p.joint)<2||dist(p.joint,p.end)<2)return null;
 const side=p.name.split(' ')[0],out=p.end[0]>=p.pivot[0]?1:-1;
 const wave=action.startsWith('wave-'),env=smooth(t/.32)*(wave?smooth((2.1-t)/.4):1);
 if(env<=.0001)return null;
 const a=angle(p.pivot,p.joint),b=angle(p.joint,p.end);
 const targetUpper=out===1?-.13:Math.PI+.13;
 const targetLower=wave?(out===1?-1.05:Math.PI+1.05)+out*.2*Math.sin(t*12):out===1?.04:Math.PI-.04;
 const delta=(x,y)=>Math.atan2(Math.sin(y-x),Math.cos(y-x));
 const upper=delta(a,targetUpper)*env,lower=delta(b,targetLower)*env;
 const joint=rotate(p.joint,p.pivot,upper);
 const end=add(rotate(p.end,p.joint,lower),sub(joint,p.joint));
 return {joint,end,upper,lower};
}
function armVertex(v,p,pose){
 const a=rotate(v,p.pivot,pose.upper);
 const b=add(rotate(v,p.joint,pose.lower),sub(pose.joint,p.joint));
 const axis=sub(p.end,p.pivot),len=Math.hypot(...axis)||1;
 const rel=sub(v,p.joint),along=(rel[0]*axis[0]+rel[1]*axis[1])/len;
 const blend=Math.max(6,dist(p.pivot,p.joint)*.15);
 return mix(a,b,smooth((along+blend)/(2*blend)));
}
function gestureActions(motion){
 const result=new Set(motion?.actions||[]);
 for(const p of motion?.parts||[])if(p.name.endsWith('arm')&&p.pivot&&p.joint&&p.end&&dist(p.pivot,p.joint)>2&&dist(p.joint,p.end)>2)result.add('point-'+p.name.split(' ')[0]);
 return [...result];
}
function triangle(g,im,source,dest){
 const [a,b,c]=source,[x,y,z]=dest;
 const den=(b[0]-a[0])*(c[1]-a[1])-(c[0]-a[0])*(b[1]-a[1]);if(Math.abs(den)<1e-6)return;
 const A=((y[0]-x[0])*(c[1]-a[1])-(z[0]-x[0])*(b[1]-a[1]))/den;
 const C=((b[0]-a[0])*(z[0]-x[0])-(c[0]-a[0])*(y[0]-x[0]))/den;
 const B=((y[1]-x[1])*(c[1]-a[1])-(z[1]-x[1])*(b[1]-a[1]))/den;
 const D=((b[0]-a[0])*(z[1]-x[1])-(c[0]-a[0])*(y[1]-x[1]))/den;
 g.save();g.beginPath();g.moveTo(...x);g.lineTo(...y);g.lineTo(...z);g.closePath();g.clip();
 g.transform(A,B,C,D,x[0]-A*a[0]-C*a[1],x[1]-B*a[0]-D*a[1]);g.drawImage(im,0,0);g.restore();
}
function drawLeg(g,im,p,pose){
 const [u,v,w,h]=p.source,[x,y]=p.at;
 // Restrict source to this sprite so adjacent atlas tiles cannot bleed.
 const sprite=p.sprite;if(!sprite)return;
 const rows=[0,h,...[p.joint[1]-y,p.end[1]-y].flatMap(k=>[k-24,k,k+24])].filter(n=>n>=0&&n<=h);
 for(let i=1;i<8;i++)rows.push(h*i/8);
 const ys=[...new Set(rows)].sort((a,b)=>a-b),xs=[0,w/2,w];
 for(let j=0;j<ys.length-1;j++)for(let i=0;i<2;i++){
  const a=[xs[i],ys[j]],b=[xs[i+1],ys[j]],c=[xs[i+1],ys[j+1]],d=[xs[i],ys[j+1]];
  for(const tri of [[a,b,c],[a,c,d]])triangle(g,sprite,tri,tri.map(v=>legVertex(add(v,[x,y]),p,pose)));
 }
}
function drawArm(g,p,pose){
 const [, ,w,h]=p.source,[x,y]=p.at;
 if(!p.sprite)return;
 const xs=[0,w/4,w/2,3*w/4,w],ys=Array.from({length:13},(_,i)=>h*i/12);
 for(let j=0;j<ys.length-1;j++)for(let i=0;i<xs.length-1;i++){
  const a=[xs[i],ys[j]],b=[xs[i+1],ys[j]],c=[xs[i+1],ys[j+1]],d=[xs[i],ys[j+1]];
  for(const tri of [[a,b,c],[a,c,d]])triangle(g,p.sprite,tri,tri.map(v=>armVertex(add(v,[x,y]),p,pose)));
 }
}
function draw(g,rig,action,t,options={}){
 const motion=rig.motion;if(!motion||!motion.actions.includes(action)||action==='idle'||(action.startsWith('wave-')&&t>=2.1))return false;
 // Whole-body transform is shared with facial overlays; only limbs deform.
 const walk=action==='walk',ramp=Number.isFinite(options.duration)?Math.min(.3,options.duration/2):.3;
 const strength=walk?Math.min(smooth(t/Math.max(.001,ramp)),Number.isFinite(options.duration)?smooth((options.duration-t)/Math.max(.001,ramp)):1):1;
 if(walk&&strength<=.0001)return false;
 const bob=walk?rig.height*.012*strength*(.6+.4*Math.cos(4*Math.PI*t/1.12)):0;
 // Use actual artwork rather than a resized full-image crop for every limb.
 for(const p of motion.parts){
  const [u,v,w,h]=p.source,[x,y]=p.at;
  const side=p.name.split(' ')[0];
  if(walk&&p.name.endsWith('leg')&&p.joint&&p.end){
   const pose=legPose(p,t,side,bob,{strength,direction:options.direction});
   if(pose){g.save();g.translate(0,bob);drawLeg(g,motion.im,p,pose);g.restore();continue}
  }
  if(p.name.endsWith('arm')&&p.sprite&&(action==='point-'+side||action==='wave-'+side)){
   const pose=armPose(p,t,action);if(pose){drawArm(g,p,pose);continue}
  }
  let turn=0;
  if(p.pivot&&p.name.endsWith('arm')){
   if(walk)turn=(side==='left'?1:-1)*.13*Math.sin(2*Math.PI*t/1.12)*strength;
   else if(action==='wave-'+side){
    const envelope=smooth(t/.32)*smooth((2.1-t)/.4);
    turn=(side==='left'?-1:1)*envelope*(.85+.22*Math.sin(t*12));
   }
  }
  g.save();
  if(walk)g.translate(0,bob);
  if(turn){g.translate(...p.pivot);g.rotate(turn);g.translate(-p.pivot[0],-p.pivot[1])}
  g.drawImage(motion.im,u,v,w,h,x,y,w,h);g.restore();
 }
 return {bob};
}
function strideSpeed(parts,pixelScale){
 const legs=['left leg','right leg'].map(name=>(parts||[]).find(p=>p.name===name));
 if(!Number.isFinite(pixelScale)||pixelScale<=0||legs.some(p=>!p?.pivot||!p.joint||!p.end))return 0;
 const lengths=legs.map(p=>dist(p.pivot,p.joint)+dist(p.joint,p.end));
 // Match the linear backwards ankle travel during stance to forward stage travel.
 return lengths.reduce((a,b)=>a+b,0)/2*.174/(1.12*.56)*pixelScale;
}
function travelDistanceTime(duration){
 return duration>0?duration-Math.min(.3,duration/2):0;
}
function travelDuration(distance,speed){
 if(!Number.isFinite(distance)||!Number.isFinite(speed)||distance<=0||speed<=0)return 0;
 const steady=distance/speed;return steady<.3?steady*2:steady+.3;
}
function travelIntegral(elapsed,duration){
 if(duration<=0)return 0;
 const r=Math.min(.3,duration/2),t=clamp(elapsed,0,duration),area=x=>r*((x/r)**3-.5*(x/r)**4);
 if(t<r)return area(t);
 if(t>duration-r)return travelDistanceTime(duration)-area(duration-t);
 return t-r/2;
}
function validTravel(c){return c&&Number.isFinite(c.t)&&c.t>=0&&Number.isFinite(c.duration)&&c.duration>0&&c.duration<=3600&&Number.isFinite(c.dx)&&Math.abs(c.dx)<=10000&&Math.abs(c.dx)>0&&[1,-1].includes(c.direction)&&typeof c.rig==='string'}
function travelAt(cues,time,actions=[],views=[]){
 const list=(Array.isArray(cues)?cues:[]).filter(validTravel).slice().sort((a,b)=>a.t-b.t);
 const interrupt=[...(Array.isArray(actions)?actions:[]),...(Array.isArray(views)?views:[])].map(c=>c?.t).filter(Number.isFinite);
 let offset=0,last=null;
 for(let i=0;i<list.length;i++){
  const c=list[i];if(c.t>time)break;
  const end=Math.min(c.t+c.duration,list[i+1]?.t??Infinity,...interrupt.filter(t=>t>c.t+1e-5));
  if(end<=c.t)continue;
  const elapsed=Math.max(0,Math.min(time,end)-c.t);
  offset+=c.dx*travelIntegral(elapsed,end-c.t)/travelDistanceTime(c.duration);
  last={...c,end,elapsed,active:time<end,mirror:Math.sign(c.dx)!==c.direction};
 }
 return {offset,last};
}
function travelAction(state,cues,time,allowed,rigId){
 const ordinary=cueAt(cues,time,allowed),last=state.last;
 if(!last)return ordinary;
 if(last.active)return allowed.includes('walk')&&last.rig===rigId?
  {action:'walk',time:last.elapsed,duration:last.end-last.t,direction:last.direction}:{action:'idle',time:0};
 if((cues||[]).some(c=>c&&Number.isFinite(c.t)&&c.t>=last.end-1e-5&&c.t<=time))return ordinary;
 return {action:'idle',time:0};
}
const api={cueAt,legPose,legVertex,armPose,armVertex,gestureActions,draw,strideSpeed,travelAt,travelAction,travelDuration,travelDistanceTime,travelIntegral};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.NeoMotion=api;
})(typeof window==='undefined'?globalThis:window);
