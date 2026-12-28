const assert=require('node:assert/strict'),L=require('../templates/director-lyrics.js');
const opts={duration:20,intro:2,outro:2,linesPerScene:2};
const plain=L.plan('[Verse 1]\nFirst line\nA longer second line\n\n[Chorus]\nFinal line',opts);
assert.equal(plain.timing,'estimated');assert.equal(plain.lineCount,3);
assert.equal(plain.scenes[0].name,'Intro');assert.equal(plain.scenes.at(-1).name,'Outro');
assert.ok(plain.scenes[1].cues[1].duration>plain.scenes[1].cues[0].duration);
assert.equal(plain.scenes.reduce((n,s)=>n+Math.round(s.len*1000),0),20000);
const lrc=L.plan('[ar:Example]\n[offset:100]\n[00:02.00]First\n[00:05.50][00:09.00]Repeat\n[00:12.00]\n[00:14.00]End\n[00:16.00]',{duration:18,linesPerScene:2});
assert.equal(lrc.timing,'timestamped');assert.equal(lrc.lineCount,4);
assert.equal(lrc.scenes[0].len,2.1);
assert.equal(lrc.scenes[1].cues[0].duration,3.5);
assert.equal(lrc.scenes[2].cues[0].duration,3);
assert.equal(lrc.scenes.at(-1).len,1.9);
assert.equal(lrc.scenes.reduce((n,s)=>n+Math.round(s.len*1000),0),18000);
assert.equal(L.plan('[00:00]A\n[00:00]B',{duration:4}).scenes[0].cues[0].text,'A / B');
assert.throws(()=>L.plan('[00:01]A\nUntimed',{duration:10}),/mix/);
assert.throws(()=>L.plan('[00:60]A',{duration:100}),/Invalid timestamp/);
assert.throws(()=>L.plan('[00:10]A',{duration:5}),/beyond/);
assert.throws(()=>L.plan('A\nB',{duration:.1}),/Not enough/);
assert.throws(()=>L.plan('A',{duration:5,intro:4,outro:2}),/leave time/);
const tiny=L.plan('[00:00.050]A\n[00:01.000]B',{duration:2,linesPerScene:1});
assert.equal(tiny.scenes[0].start,0);assert.equal(tiny.scenes[0].cues[0].t,.05);
console.log('Lyrics: weighted timing, LRC offsets/repeated timestamps, sections, gaps, exact film duration and validation passed');
// Auto production: speak in alternating lines, keep both characters inside the
// portrait frame, use only supported native gestures, and reserve walk for solo outro.
const front={key:'front',id:'front-id',width:400,height:800,voice:true,actions:['idle','wave-right','wave-left']};
const walk={key:'three-quarter',id:'walk-id',width:360,height:800,voice:false,actions:['idle','walk'],speed:110};
const cast=[{name:'Alpha',width:400,height:800,baseView:'front',views:[front,walk]},{name:'Beta',width:400,height:800,baseView:'front',views:[front]}];
const story=L.plan('[00:00]One\n[00:03]Two\n[00:06]Three\n[00:09]Four\n[00:12]',{duration:16,linesPerScene:2});
const duo=L.arrange(story,cast,{size:80,format:'portrait',gestures:true,camera:true,angles:true,walk:true});
assert.deepEqual(duo.scenes.flatMap(s=>s.cues.map(c=>c.speaker)),[0,1,0,1]);
for(const s of duo.scenes)for(const [i,a] of s.actors.entries()){
 assert.ok(a.x-a.size*2.5>=656.25);assert.ok(a.x+a.size*2.5<=1263.75);
 assert.equal(a.voice,s.cues.some(c=>c.speaker===i));assert.equal(a.travel.length,0);assert.equal(a.actions.length,0);
}
assert.ok(duo.warnings.some(w=>w.includes('reduced')));
const wide=L.arrange(story,cast,{size:80,format:'landscape',gestures:true,camera:true});
assert.deepEqual(wide.scenes[0].actors.map(a=>a.actions[0].action),['wave-right','wave-left']);
const solo=L.arrange(story,cast.slice(0,1),{size:80,format:'landscape',gestures:true,camera:true,angles:true,walk:true});
assert.equal(solo.scenes[0].actors[0].view,'front');
assert.equal(solo.scenes[1].camera.z,125);
assert.equal(solo.scenes.at(-1).actors[0].view,'three-quarter');
assert.equal(solo.scenes.at(-1).actors[0].travel[0].rig,'walk-id');
assert.ok(solo.scenes.at(-1).actors[0].travel[0].dx>0);
assert.equal(solo.scenes.at(-1).actors[0].voice,false);
assert.equal(solo.scenes.reduce((n,s)=>n+Math.round(s.len*1000),0),16000);
const noWalk=L.arrange(story,cast.slice(1),{size:80,walk:true});
assert.ok(noWalk.scenes.every(s=>s.actors[0].travel.length===0));
assert.ok(noWalk.warnings.some(w=>w.includes('No automatic walking path')));
assert.throws(()=>L.arrange(story,[],{}),/performers/);
console.log('Auto music video: alternating performers, safe portrait framing, native gestures, camera cuts and stride-matched solo walk passed');
let id=0;
const built=L.buildScenes(duo,cast.map((c,i)=>({name:c.name,actor:{rig:'rig'+i,im:'image'+i,rigViews:{front:'rig'+i}}})),{bg:'Slate',sid:'Stand 0°',keys:[{t:0}],audioClips:[{}]},{id:()=>String(++id),captions:false});
for(const s of built){
 assert.equal(s.sid,'Hidden');assert.equal(s.keys.length,0);assert.equal(s.audioClips.length,0);
 assert.equal(s.items.length,2);assert.equal(s.layers.length,2);
 for(const c of s.dialogue){assert.ok(s.items.some(a=>a.id===c.actorId));assert.equal(c.caption,false)}
}
assert.equal(new Set(built.flatMap(s=>s.items.map(a=>a.id))).size,built.length*2);
console.log('Materialized editable scenes: speaker IDs, transforms, captions and isolated layer identities passed');
