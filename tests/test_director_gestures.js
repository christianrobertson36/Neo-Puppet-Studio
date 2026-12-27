const assert=require('node:assert/strict');
const {armPose,armVertex,gestureActions,cueAt,travelAction,travelAt}=require('../templates/director-motion.js');
const {cleanPoses,actions,poseAt,geometry}=require('../templates/director-poses.js');
const arms=[
 {name:'right arm',pivot:[232,422],joint:[152,616],end:[108,775]},
 {name:'left arm',pivot:[504,484],joint:[582,654],end:[654,752]}
];
const d=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
for(const p of arms){
 for(const t of [.1,.5,1,1.9]){
  for(const a of ['wave','point']){
   const pose=armPose(p,t,a+'-'+p.name.split(' ')[0]);assert.ok(pose);
   near(d(p.pivot,p.joint),d(p.pivot,pose.joint));near(d(p.joint,p.end),d(pose.joint,pose.end));
   near(d(armVertex(p.pivot,p,pose),p.pivot),0);near(d(armVertex(p.joint,p,pose),pose.joint),0);
   near(d(armVertex(p.end,p,pose),pose.end),0);
  }
 }
 assert.equal(armPose(p,2.2,'wave-'+p.name.split(' ')[0]),null);
 const reach=armPose(p,1,'point-'+p.name.split(' ')[0]);
 assert.ok(Math.abs(reach.end[1]-p.pivot[1])<60,'reach should be close to horizontal');
}
assert.deepEqual(gestureActions({actions:['idle','wave-left'],parts:[arms[1]]}),['idle','wave-left','point-left']);
assert.deepEqual(gestureActions({actions:['idle','wave-left'],parts:[{name:'left arm',pivot:[0,0]}]}),['idle','wave-left']);
const img='Assets/RigPose_test.png';
const poses=cleanPoses({sit:{image:img,height:65},guitar:{image:img,height:100},custom:{image:'../x',height:100}},p=>p===img);
assert.deepEqual(Object.keys(poses),['sit','guitar']);
assert.deepEqual(actions(['idle','wave-left'],poses),['idle','wave-left','sit','guitar']);
assert.equal(poseAt(poses,'sit',30).image,img);
assert.equal(poseAt({'wave-left':poses.sit},'wave-left',2.2),null);
const rect=geometry(640,65,500,800);near(rect.h,416);near(rect.y+rect.h,320);near(rect.w/rect.h,500/800);
const cue=[{t:2,action:'sit'}];
assert.equal(cueAt(cue,4,actions([],poses)).action,'sit');
assert.equal(cueAt(cue,4,['idle']).action,'idle');
const travel=[{t:0,duration:5,dx:200,rig:'r',direction:1}];
assert.equal(travelAction(travelAt(travel,3,cue),cue,3,actions(['walk'],poses),'r').action,'sit');
console.log('Gesture checks: exact arm lengths, reachable point, wave return, pose validation, foot anchor and travel interruption passed');
