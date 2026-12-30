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
const CYCLE=1.12,STANCE=.56;
function gaitTarget(p,t,side,options={}){
 const length=dist(p.pivot,p.joint)+dist(p.joint,p.end),step=options.step??.087*length;
 const phase=options.phase??t,u=((phase/CYCLE+(side==='left'?.5:0))%1+1)%1;
 const swing=u>=STANCE,q=swing?(u-STANCE)/(1-STANCE):u/STANCE;
 const strength=options.strength??smooth(t/.3);
 return {dx:step*(swing?2*smooth(q)-1:1-2*q)*strength*(options.direction===-1?-1:1),
  lift:swing?.10*length*Math.sin(Math.PI*q)*strength:0,swing};
}
function legPose(p,t,side,bob,options={}){
 const hip=p.pivot,knee=p.joint,ankle=p.end;
 const a=dist(hip,knee),b=dist(knee,ankle);
 if(a<2||b<2||t<=.001)return null;
 const goal=gaitTarget(p,t,side,options),target=[ankle[0]+goal.dx,ankle[1]-goal.lift-bob];
 let d=dist(hip,target),dir=angle(hip,target);
 d=clamp(d,Math.abs(a-b)+.0001,a+b-.0001);
 const end=[hip[0]+Math.cos(dir)*d,hip[1]+Math.sin(dir)*d];
 const restCross=(knee[0]-hip[0])*(ankle[1]-hip[1])-(knee[1]-hip[1])*(ankle[0]-hip[0]);
 // Keep the authored knee bend; preserve both lengths and an unscaled shoe.
 const bend=restCross<-.01?1:-1;
 const ar=dir+bend*Math.acos(clamp((a*a+d*d-b*b)/(2*a*d),-1,1));
 const next=[hip[0]+a*Math.cos(ar),hip[1]+a*Math.sin(ar)];
 return {knee:next,ankle:end,upper:ar-angle(hip,knee),lower:angle(next,end)-angle(knee,ankle),swing:goal.swing};
}
function gaitFrame(parts,height,t,options={}){
 const legs=['left leg','right leg'].map(name=>(parts||[]).find(p=>p.name===name&&p.pivot&&p.joint&&p.end));
 const duration=options.duration,ramp=Number.isFinite(duration)?Math.min(.3,duration/2):.3;
 const strength=Math.min(smooth(t/Math.max(.001,ramp)),Number.isFinite(duration)?smooth((duration-t)/Math.max(.001,ramp)):1);
 const step=legs.every(Boolean)?legs.map(p=>dist(p.pivot,p.joint)+dist(p.joint,p.end)).reduce((a,b)=>a+b,0)/2*.087:undefined;
 const phase=Number.isFinite(duration)?travelIntegral(t,duration):t;
 const state={strength,phase,step,direction:options.direction};
 // One shared body displacement makes both ankle targets reachable without scaling limbs.
 // On a level stage the stance ankle stays at its original ground line.
 let bob=height*.009*strength*(.65+.35*Math.cos(4*Math.PI*phase/CYCLE));
 for(const p of legs.filter(Boolean)){
  const side=p.name.split(' ')[0],target=gaitTarget(p,t,side,state);
  const length=dist(p.pivot,p.joint)+dist(p.joint,p.end)-.001;
  const x=p.end[0]+target.dx-p.pivot[0];
  const limit=Math.sqrt(Math.max(0,length*length-x*x));
  const needed=p.end[1]-target.lift-p.pivot[1]-limit;
  bob=Math.max(bob,needed,0);
 }
 return {...state,bob};
}
function legVertex(v,p,pose){
 const rotated=rotate(v,p.pivot,pose.upper);
 // Preserve the upper attachment pixels under the jacket; transition into the rotating thigh.
 const axis=sub(p.joint,p.pivot),length=Math.max(.001,dist(p.pivot,p.joint));
 const along=((v[0]-p.pivot[0])*axis[0]+(v[1]-p.pivot[1])*axis[1])/length;
 const upper=mix(v,rotated,smooth(along/(length*.20)));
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
 const blend=Math.max(6,dist(p.pivot,p.joint)*(pose.performance?.38:.15));
 const point=mix(a,b,smooth((along+blend)/(2*blend)));
 if(!Number.isFinite(pose.wrist))return point;
 const fore=sub(p.end,p.joint),foreLen=Math.hypot(...fore)||1,relW=sub(v,p.end),past=(fore[0]*relW[0]+fore[1]*relW[1])/foreLen;
 return rotate(point,pose.end,pose.wrist*smooth(past/Math.max(6,foreLen*.22)));
}
// Sid-style performance: grounded legs, subtle upper-body pivot and an instrument
// with two IK-driven arms. Only rigs with authored shoulders, elbows, wrists and hips
// are eligible; the instrument is original procedural artwork, not a baked pose.
function guitarLayout(motion){
 const parts=motion?.parts||[],arm=n=>parts.find(p=>p.name===n&&p.pivot&&p.joint&&p.end),right=arm('right arm'),left=arm('left arm'),hips=['right leg','left leg'].map(n=>parts.find(p=>p.name===n&&p.pivot));
 if(!right||!left||hips.some(p=>!p)||parts.filter(p=>p.name==='static').length!==1)return null;
 if([right,left,...hips].some(p=>!Array.isArray(p.pivot)||p.pivot.length!==2||!p.pivot.every(Number.isFinite))||[right,left].some(p=>[p.joint,p.end].some(q=>!Array.isArray(q)||q.length!==2||!q.every(Number.isFinite))))return null;
 const span=left.pivot[0]-right.pivot[0],height=(hips[0].pivot[1]+hips[1].pivot[1])/2-(right.pivot[1]+left.pivot[1])/2;
 if(span<20||height<30||[right,left].some(p=>dist(p.pivot,p.joint)<10||dist(p.joint,p.end)<10))return null;
 const pivot=[(hips[0].pivot[0]+hips[1].pivot[0])/2,(hips[0].pivot[1]+hips[1].pivot[1])/2];
 const body=[right.pivot[0]+span*.67,pivot[1]-height*.17],scale=span*.68,turn=-.15;
 // A hand extends beyond the wrist. Reach targets are wrist positions, not hand tips.
 const fret=[body[0]+scale*1.42,body[1]-scale*.25];
 const strum=[body[0]-scale*.58,body[1]-scale*.30];
 const reachable=(p,q)=>dist(p.pivot,q)<dist(p.pivot,p.joint)+dist(p.joint,p.end)-4;
 if(!reachable(right,strum)||!reachable(left,fret))return null;
 return {right,left,pivot,body,scale,turn,strum,fret};
}
function reachArm(p,target){
 const a=dist(p.pivot,p.joint),b=dist(p.joint,p.end),dir=angle(p.pivot,target);
 const d=clamp(dist(p.pivot,target),Math.abs(a-b)+.001,a+b-.001);
 const restCross=(p.joint[0]-p.pivot[0])*(p.end[1]-p.pivot[1])-(p.joint[1]-p.pivot[1])*(p.end[0]-p.pivot[0]);
 const bend=restCross<-.01?1:-1;
 const ar=dir+bend*Math.acos(clamp((a*a+d*d-b*b)/(2*a*d),-1,1));
 const joint=[p.pivot[0]+a*Math.cos(ar),p.pivot[1]+a*Math.sin(ar)],end=[p.pivot[0]+d*Math.cos(dir),p.pivot[1]+d*Math.sin(dir)];
 return {joint,end,upper:ar-angle(p.pivot,p.joint),lower:angle(joint,end)-angle(p.joint,p.end)};
}
function performanceFrame(layout,t,energy=0){
 const e=clamp(Number.isFinite(energy)?energy:0,0,1),s=layout.scale;
 // Phase uses film time, so seeking and export are deterministic.
 const angle=.018*Math.sin(t*2.5)+.007*Math.sin(t*4.4)+.011*e*Math.sin(t*3.1);
 const lift=-s*.012*(1+Math.sin(t*3.4))*e;
 const target=[layout.strum[0]+s*.045*Math.sin(t*12),layout.strum[1]+s*.14*Math.sin(t*12+.8)];
 return {upper:{pivot:layout.pivot,angle,lift},right:{...reachArm(layout.right,target),performance:true},left:{...reachArm(layout.left,layout.fret),wrist:-.52,performance:true}};
}
function upperTransform(g,u){g.translate(u.pivot[0],u.pivot[1]+u.lift);g.rotate(u.angle);g.translate(-u.pivot[0],-u.pivot[1]);}
function instrument(g,layout){
 const {body,scale,turn}=layout;
 g.save();g.lineCap='round';g.strokeStyle='#272522';g.lineWidth=scale*.13;g.beginPath();g.moveTo(layout.left.pivot[0]-scale*.12,layout.left.pivot[1]-scale*.16);g.lineTo(body[0]-scale*.42,body[1]+scale*.17);g.stroke();g.restore();
 g.save();g.translate(...body);g.rotate(turn);g.scale(scale,scale);
 // Original electric-guitar prop, with dimensional shading and hardware.
 const bodyGrad=g.createLinearGradient(-1,-1,.8,1);bodyGrad.addColorStop(0,'#f9aa49');bodyGrad.addColorStop(.35,'#b23d24');bodyGrad.addColorStop(1,'#48211d');
 g.fillStyle='#472b20';g.strokeStyle='#220e0a';g.lineWidth=.045;
 g.beginPath();g.moveTo(.65,-.20);g.lineTo(2.28,-.13);g.lineTo(2.28,.13);g.lineTo(.65,.20);g.closePath();g.fill();g.stroke();
 g.fillStyle='#94714a';g.beginPath();g.moveTo(2.2,-.17);g.lineTo(2.67,-.21);g.lineTo(2.75,.12);g.lineTo(2.24,.17);g.closePath();g.fill();g.stroke();
 g.beginPath();g.moveTo(.72,-.22);g.bezierCurveTo(.36,-.26,.23,-.87,-.17,-.77);g.bezierCurveTo(-.58,-.68,-1.05,-.76,-1.12,-.13);g.bezierCurveTo(-1.18,.64,-.58,1.03,.00,.79);g.bezierCurveTo(.54,.61,.29,.37,.72,.22);g.closePath();g.fillStyle=bodyGrad;g.fill();g.stroke();
 g.beginPath();g.moveTo(.65,-.16);g.bezierCurveTo(.08,-.53,-.19,-.35,-.39,-.02);g.bezierCurveTo(-.42,.38,.03,.55,.38,.31);g.lineTo(.65,.15);g.closePath();g.fillStyle='#f2deba';g.fill();
 g.fillStyle='#2b2523';for(const x of [-.23,.18])g.fillRect(x,-.19,.12,.38);
 g.fillStyle='#d2cbc2';g.fillRect(-.49,-.23,.13,.46);
 g.lineWidth=.012;g.strokeStyle='#c4b8a1';for(let i=0;i<12;i++){const x=.73+i*.126;g.beginPath();g.moveTo(x,-.13);g.lineTo(x,.13);g.stroke();}
 for(let i=0;i<6;i++){const y=-.11+i*.044;g.beginPath();g.moveTo(-.43,y);g.lineTo(2.46,y*.65);g.stroke();}
 for(let i=0;i<3;i++){g.fillStyle='#d5d0ca';g.beginPath();g.arc(2.31+i*.14,-.21,.045,0,2*Math.PI);g.fill();g.beginPath();g.arc(2.31+i*.14,.19,.045,0,2*Math.PI);g.fill();}
 for(const [x,y] of [[-.38,.48],[-.18,.58],[.03,.53]]){g.fillStyle='#292321';g.beginPath();g.arc(x,y,.057,0,2*Math.PI);g.fill();g.strokeStyle='#e2be85';g.stroke();}
 g.restore();
}
function drawPerformance(g,rig,t,options){
 const motion=rig.motion,layout=guitarLayout(motion);if(!Number.isFinite(t)||!layout||!layout.right.sprite||!layout.left.sprite)return false;
 const frame=performanceFrame(layout,t,options.energy);
 const sprite=p=>{const [u,v,w,h]=p.source,[x,y]=p.at;g.drawImage(motion.im,u,v,w,h,x,y,w,h);};
 // Feet and trousers never enter the upper-body transform.
 for(const p of motion.parts)if(p.name.endsWith('leg'))sprite(p);
 g.save();upperTransform(g,frame.upper);
 for(const p of motion.parts)if(p.name==='static')sprite(p);
 instrument(g,layout);
 drawArm(g,layout.left,frame.left);drawArm(g,layout.right,frame.right);
 g.restore();return {bob:0,upper:frame.upper};
}
function gestureActions(motion){
 const result=new Set(motion?.actions||[]);
 for(const p of motion?.parts||[])if(p.name.endsWith('arm')&&p.pivot&&p.joint&&p.end&&dist(p.pivot,p.joint)>2&&dist(p.joint,p.end)>2)result.add('point-'+p.name.split(' ')[0]);
 if(guitarLayout(motion))result.add('guitar');
 return [...result];
}
// Adjacent anti-aliased triangle clips otherwise leave translucent hairline cracks.
// Expand only the clipping polygon by about one screen pixel; the original affine
// texture mapping and joint geometry are unchanged.
function meshClip(points,padding){
 const [a,b,c]=points,cross=(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
 if(Math.abs(cross)<1e-7||!Number.isFinite(padding)||padding<=0)return points;
 const sign=cross>0?1:-1;
 const normals=points.map((v,i)=>{const next=points[(i+1)%3],dx=next[0]-v[0],dy=next[1]-v[1],len=Math.hypot(dx,dy)||1;return [sign*dy/len,-sign*dx/len]});
 return points.map((v,i)=>{
  const p=normals[(i+2)%3],n=normals[i],d=Math.max(.05,1+p[0]*n[0]+p[1]*n[1]);
  let ox=(p[0]+n[0])*padding/d,oy=(p[1]+n[1])*padding/d;
  const len=Math.hypot(ox,oy),cap=padding*4;
  if(len>cap){ox*=cap/len;oy*=cap/len}
  return [v[0]+ox,v[1]+oy];
 });
}
function triangle(g,im,source,dest){
 const [a,b,c]=source,[x,y,z]=dest;
 const den=(b[0]-a[0])*(c[1]-a[1])-(c[0]-a[0])*(b[1]-a[1]);if(Math.abs(den)<1e-6)return;
 const A=((y[0]-x[0])*(c[1]-a[1])-(z[0]-x[0])*(b[1]-a[1]))/den;
 const C=((b[0]-a[0])*(z[0]-x[0])-(c[0]-a[0])*(y[0]-x[0]))/den;
 const B=((y[1]-x[1])*(c[1]-a[1])-(z[1]-x[1])*(b[1]-a[1]))/den;
 const D=((b[0]-a[0])*(z[1]-x[1])-(c[0]-a[0])*(y[1]-x[1]))/den;
 const m=g.getTransform?.(),scale=m?Math.max(.03,Math.min(Math.hypot(m.a,m.b),Math.hypot(m.c,m.d))):1;
 const [ca,cb,cc]=meshClip(dest,Math.min(12,1.15/scale));
 g.save();g.beginPath();g.moveTo(...ca);g.lineTo(...cb);g.lineTo(...cc);g.closePath();g.clip();
 g.transform(A,B,C,D,x[0]-A*a[0]-C*a[1],x[1]-B*a[0]-D*a[1]);g.drawImage(im,0,0);g.restore();
}
// Flat guitar poses do not contain an isolated arm or a clean guitar plate.
// Keep the instrument, feet and torso at rest. Rotate the hand/cuff as a
// rigid island about the authored elbow; only the short transition around
// that island may deform. Never stretch a full-body mesh across the guitar.
function strumRegion(profile,w,h){
 const hand=profile.hand.map((n,i)=>n*[w,h][i]),elbow=profile.elbow.map((n,i)=>n*[w,h][i]);
 const inner=[h*.071,h*.056],feather=h*.018;
 return {hand,elbow,inner,feather,
  left:Math.max(0,hand[0]-inner[0]-feather),right:Math.min(w,hand[0]+inner[0]+feather),
  top:Math.max(0,hand[1]-inner[1]-feather),bottom:Math.min(h,hand[1]+inner[1]+feather)};
}
function posePerformanceVertex(v,profile,t,w,h,energy=0){
 const r=strumRegion(profile,w,h),e=clamp(Number.isFinite(energy)?energy:0,0,1);
 if(v[0]<=r.left||v[0]>=r.right||v[1]<=r.top||v[1]>=r.bottom)return v.slice();
 // A rectangular rigid core contains the entire hand. The transition
 // decays to exactly zero at the patch boundary, even on cropped art.
 const weight=[0,1].reduce((a,i)=>{
  const delta=v[i]-r.hand[i],limit=i===0?(delta<0?r.left:r.right):(delta<0?r.top:r.bottom);
  const fade=Math.max(.001,Math.abs(limit-r.hand[i])-r.inner[i]);
  return a*(1-smooth((Math.abs(delta)-r.inner[i])/fade));
 },1);
 const stroke=.060*Math.sin(t*12.5)*(.8+.2*e);
 return rotate(v,r.elbow,stroke*weight);
}
function drawPosePerformance(g,im,profile,t,energy=0){
 const w=im.naturalWidth||im.width,h=im.naturalHeight||im.height;
 if(!profile||!w||!h||!Number.isFinite(t)||!profile.hand||!profile.elbow)return false;
 const r=strumRegion(profile,w,h),{left,right,top,bottom}=r;
 // Copy the four fixed regions at their exact original size. The lower
 // guitar and its outline are outside the animated patch.
 const copy=(x,y,sw,sh)=>{if(sw>0&&sh>0)g.drawImage(im,x,y,sw,sh,x,y,sw,sh)};
 copy(0,0,w,top);copy(0,bottom,w,h-bottom);
 copy(0,top,left,bottom-top);copy(right,top,w-right,bottom-top);
 // Extra vertices at the rigid-core boundary keep every triangle inside
 // the hand at the same scale, with seams confined to the feather region.
 const grid=(lo,hi,center,radius)=>{
  const points=[lo,hi,...Array.from({length:11},(_,i)=>lo+(hi-lo)*i/10),center-radius,center+radius];
  return [...new Set(points.map(v=>clamp(v,lo,hi)))].sort((a,b)=>a-b);
 };
 const xs=grid(left,right,r.hand[0],r.inner[0]),ys=grid(top,bottom,r.hand[1],r.inner[1]);
 g.save();g.beginPath();g.rect(left,top,right-left,bottom-top);g.clip();
 for(let j=0;j<ys.length-1;j++)for(let i=0;i<xs.length-1;i++){
  const a=[xs[i],ys[j]],b=[xs[i+1],ys[j]],c=[xs[i+1],ys[j+1]],d=[xs[i],ys[j+1]];
  for(const tri of [[a,b,c],[a,c,d]])triangle(g,im,tri,tri.map(v=>posePerformanceVertex(v,profile,t,w,h,energy)));
 }
 g.restore();
 return true;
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
 const cols=pose.performance?3:4,rows=pose.performance?10:12;
 const xs=Array.from({length:cols+1},(_,i)=>w*i/cols),ys=Array.from({length:rows+1},(_,i)=>h*i/rows);
 for(let j=0;j<ys.length-1;j++)for(let i=0;i<xs.length-1;i++){
  const a=[xs[i],ys[j]],b=[xs[i+1],ys[j]],c=[xs[i+1],ys[j+1]],d=[xs[i],ys[j+1]];
  for(const tri of [[a,b,c],[a,c,d]])triangle(g,p.sprite,tri,tri.map(v=>armVertex(add(v,[x,y]),p,pose)));
 }
}
// Subtle idle movement for ANY standing rig, including rigs without native
// motion sprites. Horizontal bands share their edges; the head is translated
// rigidly, the torso tapers to rest, and the lower body is not transformed.
function idleEligible(action,time,enabled=true,fx='Still'){
 return enabled&&fx==='Still'&&(action==='idle'||(typeof action==='string'&&action.startsWith('wave-')&&time>=2.1));
}
function idleFrame(rig,time,identity,strength=.45){
 const w=rig?.width,h=rig?.height;
 if(!Number.isFinite(w)||!Number.isFinite(h)||w<2||h<8||!Number.isFinite(time)||!Number.isFinite(strength)||strength<=0)return null;
 const gain=clamp(strength,0,1);
 let hash=2166136261;
 for(const c of String(identity??rig.id??'actor'))hash=Math.imul(hash^c.charCodeAt(0),16777619);
 const seed=(hash>>>0)/4294967296,phase=seed*2*Math.PI;
 const sway=h*.012*gain*(.72*Math.sin(time*(1.1+seed*.28)+phase)+.28*Math.sin(time*.55+phase*2));
 const lift=-h*.0075*gain*(.75*Math.sin(time*(1.65+seed*.32)+phase)+.25*Math.sin(time*2.9+phase));
 // The rigid head includes all known face artwork, even with larger faces.
 const faceBottom=Math.max(0,...Object.values(rig.patches||{}).map(p=>Array.isArray(p.at)&&p.at.length===4&&p.at.every(Number.isFinite)?(p.at[1]+p.at[3])/h:0));
 if(faceBottom>.63)return null; // unusual full-height/low face: don't distort it
 const head=Math.round(h*clamp(Math.max(.32,faceBottom+.035),.32,.66));
 const anchor=Math.min(h-1,Math.max(Math.round(h*.66),head+Math.round(h*.16)));
 const mid=Math.round((head+anchor)/2);
 const points=[{y:0,dx:sway,dy:lift},{y:head,dx:sway,dy:lift},{y:mid,dx:sway*.42,dy:lift*.38},{y:anchor,dx:0,dy:0},{y:h,dx:0,dy:0}];
 return points.slice(0,-1).flatMap((a,i)=>{
  const b=points[i+1],size=b.y-a.y;if(size<=0)return [];
  const shear=(b.dx-a.dx)/size,scale=1+(b.dy-a.dy)/size;
  return [{y:a.y,height:size,shear,scale,tx:a.dx-shear*a.y,ty:a.dy-(scale-1)*a.y}];
 });
}
function idleVertex(v,bands){
 const b=bands?.find(x=>v[1]>=x.y&&v[1]<=x.y+x.height);
 return b?[v[0]+b.shear*v[1]+b.tx,b.scale*v[1]+b.ty]:v.slice();
}
function drawIdle(g,rig,time,identity,strength,overlays=[]){
 const bands=idleFrame(rig,time,identity,strength);
 if(!bands||!rig.im)return false;
 for(const b of bands){
  g.save();g.transform(1,0,b.shear,b.scale,b.tx,b.ty);
  g.drawImage(rig.im,0,b.y,rig.width,b.height,0,b.y,rig.width,b.height);
  // Draw the exact portion of each face patch in the same coordinate strip.
  // Blink and mouth remain registered with the moving head.
  for(const name of overlays){
   const p=rig.patches?.[name];if(!p||!rig.face)continue;
   const [x,y,w,h]=p.at,[sx,sy,sw,sh]=p.source;
   const top=Math.max(y,b.y),bottom=Math.min(y+h,b.y+b.height);
   if(bottom>top&&h>0)g.drawImage(rig.face,sx,sy+(top-y)*sh/h,sw,(bottom-top)*sh/h,x,top,w,bottom-top);
  }
  g.restore();
 }
 return true;
}
function draw(g,rig,action,t,options={}){
 const motion=rig.motion;if(action==='guitar')return drawPerformance(g,rig,t,options);if(!motion||!motion.actions.includes(action)||action==='idle'||(action.startsWith('wave-')&&t>=2.1))return false;
 // Whole-body transform is shared with facial overlays; only limbs deform.
 const walk=action==='walk',gait=walk?gaitFrame(motion.parts,rig.height,t,options):null;
 const strength=gait?.strength??1;if(walk&&strength<=.0001)return false;
 const bob=gait?.bob??0;
 // Use actual artwork rather than a resized full-image crop for every limb.
 for(const p of motion.parts){
  const [u,v,w,h]=p.source,[x,y]=p.at;
  const side=p.name.split(' ')[0];
  if(walk&&p.name.endsWith('leg')&&p.joint&&p.end){
   const pose=legPose(p,t,side,bob,gait);
   if(pose){g.save();g.translate(0,bob);drawLeg(g,motion.im,p,pose);g.restore();continue}
  }
  if(p.name.endsWith('arm')&&p.sprite&&(action==='point-'+side||action==='wave-'+side)){
   const pose=armPose(p,t,action);if(pose){drawArm(g,p,pose);continue}
  }
  let turn=0;
  if(p.pivot&&p.name.endsWith('arm')){
   if(walk)turn=(side==='left'?1:-1)*.13*Math.sin(2*Math.PI*gait.phase/CYCLE)*strength;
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
 return lengths.reduce((a,b)=>a+b,0)/2*.174/(CYCLE*STANCE)*pixelScale;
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
const api={cueAt,meshClip,gaitTarget,gaitFrame,legPose,legVertex,armPose,armVertex,gestureActions,draw,strideSpeed,travelAt,travelAction,travelDuration,travelDistanceTime,travelIntegral,guitarLayout,reachArm,performanceFrame,upperTransform,posePerformanceVertex,drawPosePerformance,idleEligible,idleFrame,idleVertex,drawIdle};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.NeoMotion=api;
})(typeof window==='undefined'?globalThis:window);
