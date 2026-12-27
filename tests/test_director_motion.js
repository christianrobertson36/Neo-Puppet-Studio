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
