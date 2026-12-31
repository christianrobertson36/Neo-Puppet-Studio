const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const P=require('../templates/director-production.js');
const html=fs.readFileSync(path.join(__dirname,'../templates/director.html'),'utf8');

// Scene-animation payload validation mirrors scene_animation.py.
assert.deepEqual(
 P.sceneJobPayload({asset:' Assets/scene_5.png ',prompt:' Sid strums, feet planted ',quality:'final',name:'scene_5_final',rife:true,upscale:false,seed:'7'}),
 {asset:'Assets/scene_5.png',prompt:'Sid strums, feet planted',quality:'final',name:'scene_5_final',rife:true,upscale:false,seed:7}
);
assert.equal(P.sceneJobPayload({asset:'Scenes/still.png',prompt:'Move',quality:'draft'}).seed,42);
assert.throws(()=>P.sceneJobPayload({asset:'../scene.png',prompt:'Move',quality:'draft'}),/saved PNG still/);
assert.throws(()=>P.sceneJobPayload({asset:'Assets/scene.jpg',prompt:'Move',quality:'draft'}),/saved PNG still/);
assert.throws(()=>P.sceneJobPayload({asset:'Assets/scene.png',prompt:' ',quality:'draft'}),/animation prompt/);
assert.throws(()=>P.sceneJobPayload({asset:'Assets/scene.png',prompt:'Move',quality:'ultra'}),/draft or final/);
assert.throws(()=>P.sceneJobPayload({asset:'Assets/scene.png',prompt:'Move',quality:'draft',name:'bad name'}),/Output name/);
assert.throws(()=>P.sceneJobPayload({asset:'Assets/scene.png',prompt:'Move',quality:'draft',seed:-1}),/Seed/);

// Both job families share queued/running/rendering -> done, error/failed.
for(const status of ['queued','running','rendering'])assert(P.serverJobState({status}).running,status);
assert(P.serverJobState({status:'done'}).done);
for(const status of ['error','failed'])assert(P.serverJobState({status}).failed,status);

// Server render includes only animated scene clips, preserving order/lengths.
const shots=[
 {name:'Clip',len:3.375,scene:'Scenes/scene_5.mp4'},
 {name:'Puppet',len:8,scene:'Assets/Custom_1.png'},
 {name:'Clip 2',len:2,scene:'Scenes/scene_6.webm'},
 {name:'Empty',len:4,scene:null},
];
const plan=P.serverRenderShots(shots,shot=>shot.scene);
assert.deepEqual(plan.included,[
 {name:'Clip',len:3.375,scene:'Scenes/scene_5.mp4'},
 {name:'Clip 2',len:2,scene:'Scenes/scene_6.webm'},
]);
assert.equal(plan.skipped.length,2);

// Director UI contract: controls, tab, endpoints, auth header and polling.
for(const id of ['serverJobs','sceneAsset','sceneAssetList','scenePrompt','sceneJobName','sceneAnimateDraft','sceneAnimateFinal','sceneJobStatus','sceneUse','serverRender','serverRenderStatus','serverRenderDownload']){
 assert(html.includes('id='+id),'missing #'+id);
}
assert(html.includes("tab('Animate & render','serverJobs')"));
assert(html.includes("if(!by('serverJobs').contains(a))lib.append(a)"));
assert(html.includes("serverJSON('/scene-animate'"));
assert(html.includes("serverJSON('/render-queue'"));
assert(html.includes("'/'+kind+'-status?id='"));
assert(html.includes("'X-Neo':'studio'"));
assert(html.includes('body:JSON.stringify({project,format})'));
assert(html.includes('const saved=await saveFilm()'));
assert(html.includes('setSceneJobDisabled(true,quality)'));
assert(html.includes("button.disabled=true;button.textContent='Rendering on server…'"));
assert(html.includes('refreshServerLibrary(done.file)'));
assert(html.includes("refreshServerLibrary(done.file?'Exports/'+done.file:null)"));
console.log('Director server UI: scene payload validation, job states, render shot selection and endpoint wiring passed');
