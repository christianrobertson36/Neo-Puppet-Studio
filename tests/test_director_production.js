const assert=require('node:assert/strict'),P=require('../templates/director-production.js');
assert.equal(P.format('portrait').w,1080);assert.equal(P.format('portrait').h,1920);assert.equal(P.format('portrait').sw/1080,1080/1920);
assert.deepEqual(P.clipWindow({t:2,duration:4},3,5),{delay:0,offset:1,duration:2});
assert.equal(P.clipWindow({t:2,duration:4},6,10),null);
assert.equal(P.mouth(0,0,4),-1);assert.equal(P.mouth(.1,1,4),0);
assert.equal(P.cleanKeys({q:'custom',a:'not-valid',x:'walk'}).q,'custom');assert.equal(P.cleanKeys({a:'not-valid'}).a,'point-left');
assert.deepEqual(P.addActions([],P.presets.greeting,1,5,()=>true).map(x=>x.t),[1,3.1]);
assert.throws(()=>P.addActions([],P.presets.greeting,1,2,()=>true),/fit/);
assert.throws(()=>P.addActions([],P.presets.greeting,1,5,()=>false),/Unsupported/);
const script='SCENE Hello | 6\nCAST Boss | License Boss | 650 | 64\nCAST Sid | Sid | 1250 | 64\nVIEW 0 | Boss | front\nACTION 0 | Boss | wave-right\nACTION 2 | Sid | idle\nSAY 1 | Boss | 3 | Good morning!';
let n=0;
const compiled=P.compileScript(script,name=>({name,rig:name}),()=>String(++n),(a,t)=>['idle','wave-right'],()=>['front']);
assert.equal(compiled[0].actors.length,2);assert.equal(compiled[0].dialogue[0].actorId,'1');
assert.throws(()=>P.compileScript(script,()=>null,()=>String(++n),()=>[],()=>[]),/unknown or ambiguous/);
assert.throws(()=>P.parseScript(script+'\nACTION 6 | Boss | idle'),/before scene end/);
assert.throws(()=>P.parseScript(script+'\nSAY 5 | Boss | 3 | Too long'),/must fit/);
assert.throws(()=>P.parseScript(script+'\nACTION 0 | Boss | idle'),/Duplicate/);
assert.equal(P.activeAt(compiled[0].dialogue,2).length,1);assert.equal(P.activeAt(compiled[0].dialogue,4).length,0);
console.log('Production: format geometry, action presets, trigger maps, audio scheduling and multi-actor script validation passed');
const withAudio=script+'\nAUDIO 1 | Boss | Audio/Clip_boss.bin | 85\nAUDIO 1 | - | Audio/Clip_fx.bin | 30';
const audioPlan=P.compileScript(withAudio,name=>({name,rig:name}),()=>String(++n),()=>['idle','wave-right'],()=>['front'])[0];
assert.equal(audioPlan.audio[0].actorId,audioPlan.actors[0].id);assert.equal(audioPlan.audio[0].volume,.85);assert.equal(audioPlan.audio[1].actorId,'');
assert.throws(()=>P.parseScript(script+'\nAUDIO 1 | - | ../bad.bin | 100'),/saved clip/);
const tracker=P.voiceTracker();
assert.equal(tracker.update({rms:0,ratio:0},3,0),-1);
assert.equal(tracker.update({rms:.2,ratio:1.2},3,.06),0);
assert.equal(tracker.update({rms:.2,ratio:.1},3,.10),0,'hold to avoid rapid flicker');
assert.equal(tracker.update({rms:.2,ratio:.1},3,.18),2);
tracker.update({rms:0,ratio:0},3,.20);assert.equal(tracker.update({rms:0,ratio:0},3,.26),-1);
assert.equal(tracker.update({rms:0,ratio:0},3,.01),-1,'seek clears old pose');
assert.equal(P.chooseMouth(0,{oh:{}}),'oh');assert.equal(P.chooseMouth(5,{ah:{}}),null);assert.equal(P.chooseMouth(3,{}),null);
for(const rate of [44100,48000]){
 const bins=new Uint8Array(1024);for(let i=0;i<bins.length;i++){const hz=i*rate/2048;bins[i]=hz>=1250&&hz<=3000?160:hz>=220&&hz<=950?80:0}
 const f=P.voiceFeatures(new Float32Array(2048).fill(.15),bins,rate,2048);assert.ok(Math.abs(f.rms-.15)<1e-6);assert.ok(f.ratio>1.9&&f.ratio<2.1);
}
console.log('Voice tracking: silence, hold time, seek reset, sample-rate independent features and safe slot fallback passed');
const blink=P.blinkAt;
function blinkStarts(id){
 let starts=[],prior=false;
 for(let n=0;n<12000;n++){let t=n/100,state=blink(t,id);if(state&&!prior)starts.push(t);prior=state}
 return starts;
}
const blinksA=blinkStarts('actor-a'),blinksB=blinkStarts('actor-b');
assert.equal(blinksA.length,30);assert.deepEqual(blinksA,blinkStarts('actor-a'));assert.notDeepEqual(blinksA,blinksB);
const gaps=blinksA.slice(1).map((v,i)=>v-blinksA[i]);assert.ok(gaps.every(n=>n>=1.69&&n<=6.31));assert.ok(new Set(gaps.map(n=>n.toFixed(1))).size>10);
assert.equal(blink(-1,'actor-a'),false);assert.equal(blink(NaN,'actor-a'),false);
console.log('Universal blink: repeatable varied timing, character independence and bounded intervals passed');
assert.equal(P.cleanKeys().v,'sing');assert.ok(P.actionNames.includes('sing'));
