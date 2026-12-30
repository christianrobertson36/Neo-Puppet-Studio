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
const M=require('../templates/director-motion.js');
const motion={actions:['idle','wave-left','wave-right'],parts:[...arms,
 {name:'right leg',pivot:[324,844],joint:[245,1094],end:[225,1279]},
 {name:'left leg',pivot:[474,842],joint:[475,1062],end:[477,1245]},
 {name:'static'}]};
const guitar=M.guitarLayout(motion);assert.ok(guitar);assert.ok(M.gestureActions(motion).includes('guitar'));
const frames=[0,.13,.26,.5,1,2].map(t=>M.performanceFrame(guitar,t,.5));
for(const f of frames){
 for(const [p,pose] of [[guitar.right,f.right],[guitar.left,f.left]]){
  near(d(p.pivot,p.joint),d(p.pivot,pose.joint));
  near(d(p.joint,p.end),d(pose.joint,pose.end));
  near(d(M.armVertex(p.end,p,pose),pose.end),0);
 }
 assert.ok(Math.abs(f.upper.angle)<.05);
 assert.deepEqual(f.upper.pivot,guitar.pivot);
}
assert.ok(frames.some(f=>d(f.right.end,frames[0].right.end)>5));
assert.ok(frames.every(f=>d(f.left.end,frames[0].left.end)<1e-6));
assert.deepEqual(M.performanceFrame(guitar,.5,.5),M.performanceFrame(guitar,.5,.5));
assert.equal(M.guitarLayout({parts:arms}),null);
assert.equal(M.guitarLayout({...motion,parts:motion.parts.filter(p=>p.name!=='left leg')}),null);
console.log('Guitar performance: eligibility, exact joint lengths, steady fret wrist, strum motion and deterministic body pivot passed');
const P=require('../templates/director-poses.js');
const profile=P.cleanPerformance({kind:'guitar',hip:[.48,.628],neck:[.48,.298],elbow:[.16,.432],hand:[.327,.503]});
assert.ok(profile);
const prepared=P.cleanPoses({guitar:{image:'Assets/RigPose_front.png',height:100,performance:profile}},()=>true);
assert.deepEqual(prepared.guitar.performance,profile);
assert.equal(P.cleanPerformance({...profile,hip:[.5,.2]}),null);
assert.equal(P.cleanPerformance({...profile,hand:[NaN,.5]}),null);
assert.equal(P.cleanPoses({guitar:{image:'Assets/RigPose_front.png',height:100}},()=>true).guitar.performance,undefined);
const w=1077,h=1461,point=a=>[a[0]*w,a[1]*h],foot=[w*.4,h*.95];
for(const t of [0,.125,.375,1,2,3]){
 assert.deepEqual(M.posePerformanceVertex(foot,profile,t,w,h,.5),foot);
 assert.deepEqual(M.posePerformanceVertex([w*.9,h*.8],profile,t,w,h,.5),[w*.9,h*.8]);
 for(const a of [profile.neck,profile.hip,profile.hand,profile.elbow])assert.ok(M.posePerformanceVertex(point(a),profile,t,w,h,.5).every(Number.isFinite));
}
const hand=point(profile.hand),hand1=M.posePerformanceVertex(hand,profile,.125,w,h,.5),hand2=M.posePerformanceVertex(hand,profile,.375,w,h,.5);
assert.ok(d(hand1,hand2)>18);
assert.deepEqual(M.posePerformanceVertex(hand,profile,.125,w,h,.5),hand1);
// The real Boss pose has a baked guitar with its bottom below the hip.
const handCore=[hand,[hand[0]-90,hand[1]-65],[hand[0]+75,hand[1]+65]];
const fixed=[[w*.29,h*.66],[w*.56,h*.57],[w*.86,h*.37],[w*.48,h*.62],foot];
for(const t of [0,.125,.25,.375,.5,1,10]){
 const mapped=handCore.map(v=>M.posePerformanceVertex(v,profile,t,w,h,1));
 for(let i=0;i<mapped.length;i++)for(let j=0;j<i;j++)near(d(mapped[i],mapped[j]),d(handCore[i],handCore[j]));
 near(d(mapped[0],point(profile.elbow)),d(hand,point(profile.elbow)));
 for(const v of fixed)assert.deepEqual(M.posePerformanceVertex(v,profile,t,w,h,1),v);
}
console.log('Prepared guitar pose: rigid hand, constant elbow-hand distance, fixed guitar base and deterministic strum passed');
const face={mouth:[.38,.214,.204,.075]};
const voiced=P.cleanPerformance({...profile,face});
assert.deepEqual(voiced.face,face);
assert.deepEqual(P.cleanPoses({guitar:{image:img,height:100,performance:voiced}},()=>true).guitar.performance.face,face);
for(const mouth of [[.9,.2,.2,.07],[.3,.4,.2,.1],[.3,.2,-.1,.1],[.3,.2,.2,NaN]])assert.equal(P.cleanPerformance({...profile,face:{mouth}}).face,undefined);
const untouched={width:100,height:100};
assert.equal(P.paintPreparedFace(null,null,untouched,null,{},null,face),untouched);
assert.equal(P.paintPreparedFace(null,null,untouched,{width:100,height:100},{ah:{source:[90,0,20,10]}},'ah',face),untouched);
console.log('Prepared guitar voice: reviewed mouth bounds, silent fallback, invalid atlas fallback and bundle-safe profile passed');
const calls=[];
function mockCanvas(label){
 const ctx={save(){},restore(){},clearRect(){},drawImage(...args){calls.push([label,...args])},
  createLinearGradient(){return {addColorStop(){}}},fillRect(){}};
 return {width:1,height:1,getContext:()=>ctx};
}
const composite=mockCanvas('pose'),patch=mockCanvas('patch'),atlas={width:300,height:200};
assert.equal(P.paintPreparedFace(composite,patch,untouched,atlas,{ah:{source:[30,40,100,50]}},'ah',face),composite);
assert.deepEqual([composite.width,composite.height],[100,100]);
assert.deepEqual([patch.width,patch.height],[100,50]);
assert.deepEqual(calls[1],['patch',atlas,30,40,100,50,0,0,100,50]);
assert.deepEqual(calls[0],['pose',untouched,0,0,100,100]);
assert.equal(calls[2][1],patch);
calls[2].slice(2).forEach((v,i)=>near(v,face.mouth[i]*100));
console.log('Prepared face compositor: atlas region, canvas dimensions, destination calibration verified');
const eyes={...face,'left blink':[.50,.12,.07,.05],'right blink':[.40,.12,.07,.05]};
assert.deepEqual(P.cleanPerformance({...profile,face:eyes}).face,eyes);
assert.equal(P.cleanPerformance({...profile,face:{...eyes,'left blink':face.mouth}}).face['left blink'],undefined);
const patches={ah:{source:[30,40,100,50]},'left blink':{source:[0,0,20,20]},'right blink':{source:[20,0,20,20]}};
calls.length=0;
assert.equal(P.paintPreparedFace(composite,patch,untouched,atlas,patches,'ah',eyes,true),composite);
assert.equal(calls.filter(c=>c[0]==='pose').length,4);
calls.length=0;
assert.equal(P.paintPreparedFace(composite,patch,untouched,atlas,patches,null,eyes,false),untouched);
assert.equal(calls.length,0);
assert.equal(P.paintPreparedFace(composite,patch,untouched,atlas,patches,null,eyes,true),composite);
assert.equal(calls.filter(c=>c[0]==='pose').length,3);
console.log('Prepared pose eye and mouth compositing, overlap rejection and opt-in fallback passed');
const singer=P.cleanPerformance({kind:'sing',neck:[.5,.26],face:{mouth:[.40,.184,.18,.045]}});
assert.equal(singer.kind,'sing');
assert.deepEqual(P.cleanPoses({sing:{image:img,height:100,performance:singer}},()=>true).sing.performance,singer);
assert.equal(P.cleanPerformance({kind:'sing',neck:[.5,.26]}),null);
assert.equal(P.cleanPoses({guitar:{image:img,height:100,performance:singer}},()=>true).guitar.performance,undefined);
assert.equal(P.preparedVoiceName(singer,null,{m:{}}),'m');
assert.equal(P.preparedVoiceName(singer,'ah',{m:{}}),'ah');
assert.equal(P.preparedVoiceName(profile,null,{m:{}}),null);
assert.ok(P.actions([],P.cleanPoses({sing:{image:img,height:100,performance:singer}},()=>true)).includes('sing'));
console.log('Prepared microphone pose: voice calibration, closed mouth in pauses and safe action separation passed');
