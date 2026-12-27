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
function legPose(p,t,side,bob){
 const hip=p.pivot,knee=p.joint,ankle=p.end;
 const a=dist(hip,knee),b=dist(knee,ankle);
 if(a<2||b<2||t<=.001)return null;
 // Alternating stance/swing. Solve both bone lengths without scaling.
 const u=(t/1.12+(side==='left'?.5:0))%1;
 const swing=u>=.56, q=swing?(u-.56)/.44:u/.56;
 const step=.087*(a+b),dx=step*(swing?2*smooth(q)-1:1-2*q);
 const lift=swing?.078*(a+b)*Math.sin(Math.PI*q):0;
 const strength=smooth(t/.3);
 const target=[ankle[0]+dx*strength,ankle[1]-lift*strength-bob];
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
function draw(g,rig,action,t){
 const motion=rig.motion;if(!motion||!motion.actions.includes(action)||action==='idle'||(action.startsWith('wave-')&&t>=2.1))return false;
 // Whole-body transform is shared with facial overlays; only limbs deform.
 const walk=action==='walk',strength=walk?smooth(t/.3):1;
 const bob=walk?rig.height*.012*strength*(.6+.4*Math.cos(4*Math.PI*t/1.12)):0;
 // Use actual artwork rather than a resized full-image crop for every limb.
 for(const p of motion.parts){
  const [u,v,w,h]=p.source,[x,y]=p.at;
  const side=p.name.split(' ')[0];
  if(walk&&p.name.endsWith('leg')&&p.joint&&p.end){
   const pose=legPose(p,t,side,bob);
   if(pose){g.save();g.translate(0,bob);drawLeg(g,motion.im,p,pose);g.restore();continue}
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
const api={cueAt,legPose,legVertex,draw};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.NeoMotion=api;
})(typeof window==='undefined'?globalThis:window);
