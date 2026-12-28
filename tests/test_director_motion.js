const assert=require('node:assert/strict');
const {legPose,legVertex,cueAt,draw}=require('../templates/director-motion.js');
const distance=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-7,`${a} != ${b}`);
const right={name:'right leg',pivot:[324.4351851851852,843.5879629629629],joint:[245,1094],end:[225,1279]};
const left={name:'left leg',pivot:[474,842],joint:[475,1062],end:[477,1245]};
for(const p of [right,left]){
 let lifted=false;
 for(let t=.01;t<4;t+=.025){
  const state=legPose(p,t,p.name.split(' ')[0],10);
  near(distance(p.pivot,p.joint),distance(p.pivot,state.knee));
  near(distance(p.joint,p.end),distance(state.knee,state.ankle));
  assert.ok(legVertex([10,100],p,state).every(Number.isFinite));
  if(state.ankle[1]+10<p.end[1]-10)lifted=true;
 }
 assert.ok(lifted,'foot never lifts');
}
const cues=[{t:0,action:'walk'},{t:2,action:'wave-left'},{t:4,action:'idle'}],actions=['idle','walk','wave-left'];
assert.deepEqual(cueAt(cues,2.5,actions),{action:'wave-left',time:.5});
assert.deepEqual(cueAt(cues,4.3,actions),{action:'idle',time:4.3-4});
assert.deepEqual(cueAt([{t:0,action:'unknown'}],1,actions),{action:'idle',time:0});
assert.equal(draw({}, {motion:{actions}},'wave-left',3),false);
console.log('Director motion: exact two-bone lengths, alternate foot lift, finite mesh vertices, timeline cues, wave exit passed');
const {gaitFrame,strideSpeed}=require('../templates/director-motion.js');
let maxSlip=0,maxLift=0,contacts=0;
const legs=[right,left],speed=strideSpeed(legs,1);
for(let t=.4;t<4;t+=.01){
 const frame=gaitFrame(legs,1416,t,{duration:4.4,direction:1});
 const nextFrame=gaitFrame(legs,1416,t+.001,{duration:4.4,direction:1});
 for(const p of legs){
  const side=p.name.split(' ')[0],pose=legPose(p,t,side,frame.bob,frame),next=legPose(p,t+.001,side,nextFrame.bob,nextFrame);
  near(distance(p.pivot,p.joint),distance(p.pivot,pose.knee));
  near(distance(p.joint,p.end),distance(pose.knee,pose.ankle));
  if(!pose.swing&&!next.swing){
   contacts++;maxSlip=Math.max(maxSlip,Math.abs((next.ankle[0]-pose.ankle[0])/.001+speed));
   near(pose.ankle[1]+frame.bob,p.end[1]);
  }else maxLift=Math.max(maxLift,p.end[1]-pose.ankle[1]-frame.bob);
  const hipVertex=[p.pivot[0]+4,p.pivot[1]-10];
  const vertex=legVertex(hipVertex,p,pose);assert.ok(distance(hipVertex,vertex)<1);
 }
}
assert.ok(contacts>100);assert.ok(maxSlip<.1,'stance slip '+maxSlip);assert.ok(maxLift>30);
console.log('Shared-stride gait: stance ground line, matched horizontal travel, attached hips and swing lift passed');
const {meshClip}=require('../templates/director-motion.js');
const tri=[[0,0],[100,0],[0,100]],expanded=meshClip(tri,1);
assert.ok(expanded[0][0]<0&&expanded[0][1]<0&&expanded[1][0]>100&&expanded[2][1]>100);
assert.deepEqual(meshClip(tri,0),tri);
assert.ok(meshClip([[0,0],[.0001,10],[.01,0]],1).flat().every(Number.isFinite));
console.log('Mesh clip overlap: expanded shared edges and finite narrow triangles passed');
