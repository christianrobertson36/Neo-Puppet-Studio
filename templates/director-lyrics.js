/* Convert user-supplied lyrics into an editable, duration-matched storyboard.
 * Plain text estimates timings; LRC preserves supplied timestamps. No recognition or generation.
 */
(function(root){
'use strict';
const finite=Number.isFinite,ms=n=>Math.round(n*1000),sec=n=>n/1000;
function plan(text,options={}){
 if(typeof text!=='string'||text.length>50000)throw Error('Lyrics must be under 50,000 characters');
 const duration=ms(Number(options.duration)),intro=ms(Number(options.intro??0)),outro=ms(Number(options.outro??0)),group=Number(options.linesPerScene??4);
 if(!finite(duration)||duration<100||duration>3600000)throw Error('Choose a film duration between 0.1 and 3600 seconds');
 if(!finite(intro)||!finite(outro)||intro<0||outro<0||intro+outro>=duration)throw Error('Intro/outro must leave time for lyrics');
 if(!Number.isInteger(group)||group<1||group>24)throw Error('Choose 1–24 lines per scene');
 const rows=[],stamped=[],source=text.replace(/^\uFEFF/,'').split(/\r?\n/);
 let section='Lyrics',block=0,offset=0;
 for(const line of source){
  const m=line.trim().match(/^\[offset\s*:\s*([+-]?\d+)\]$/i);
  if(m)offset=Number(m[1]);
 }
 if(!finite(offset)||Math.abs(offset)>600000)throw Error('LRC offset is outside ±10 minutes');
 const stamp=/^\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]/;
 for(const [i,raw] of source.entries()){
  let line=raw.trim();
  if(!line){block++;continue}
  if(/^\[(?:ar|ti|al|by|offset|re|ve|length|au|la):[^\]]*\]$/i.test(line))continue;
  const times=[];
  while(stamp.test(line)){
   const match=line.match(stamp),minutes=Number(match[1]),seconds=Number(match[2]),fraction=Number((match[3]||'').padEnd(3,'0'));
   if(seconds>=60)throw Error('Invalid timestamp on line '+(i+1));
   times.push(Math.max(0,(minutes*60+seconds)*1000+fraction+offset));line=line.slice(match[0].length).trim();
  }
  if(!times.length&&/^\[(?:verse|chorus|pre[- ]chorus|post[- ]chorus|bridge|intro|outro|instrumental|hook|refrain|breakdown|solo|interlude)(?:[^\]]*)\]$/i.test(line)){
   section=line.slice(1,-1).slice(0,60);block++;continue;
  }
  if(line.length>400)throw Error('Line '+(i+1)+' exceeds 400 characters');
  if(times.length){for(const t of times)stamped.push({t,text:line,section,block});continue}
  if(/^\[\d+:/.test(line))throw Error('Invalid timestamp on line '+(i+1));
  rows.push({text:line,section,block});
 }
 if(stamped.length&&rows.length)throw Error('Do not mix timed and untimed lyric lines');
 let timing=stamped.length?'timestamped':'estimated',lines=[];
 if(timing==='timestamped'){
  const sorted=stamped.sort((a,b)=>a.t-b.t),merged=[];
  for(const r of sorted){
   if(r.t>duration)throw Error('A timestamp is beyond the chosen film duration');
   const previous=merged.at(-1);
   if(previous?.t===r.t){
    if(r.text&&r.text!==previous.text)previous.text=[previous.text,r.text].filter(Boolean).join(' / ');
   }else merged.push({...r});
  }
  for(let i=0;i<merged.length;i++){
   const r=merged[i];if(!r.text)continue;
   const end=Math.min(merged[i+1]?.t??duration-outro,duration-outro);
   if(r.t>=duration-outro||end-r.t<100)throw Error('A timed lyric has less than 0.1s or overlaps the outro');
   if(r.text.length>400)throw Error('Combined timed lyric exceeds 400 characters');
   lines.push({...r,end});
  }
 }else{
  if(!rows.length)throw Error('Paste some lyrics first');
  const span=duration-intro-outro;
  if(span<rows.length*100)throw Error('Not enough duration for every lyric line');
  // Reserve 0.1s per line, then distribute remaining time by phrase length.
  const weights=rows.map(r=>Math.max(1,r.text.split(/\s+/).filter(Boolean).length)),total=weights.reduce((a,b)=>a+b,0);
  let cumulative=0,start=intro;
  lines=rows.map((r,i)=>{
   cumulative+=weights[i];const end=intro+(i+1)*100+Math.round((span-rows.length*100)*cumulative/total);
   const result={...r,t:start,end};start=end;return result;
  });
 }
 if(!lines.length)throw Error('No lyric lines found');
 if(lines.length>300)throw Error('Maximum 300 lyric lines per film');
 const groups=[];
 for(const line of lines){
  let current=groups.at(-1);
  if(!current||current.length>=group||current[0].block!==line.block||current[0].section!==line.section){current=[];groups.push(current)}
  current.push(line);
 }
 const scenes=[];
 const add=(name,start,end,rows)=>{
  if(end-start<100)throw Error('A scene is shorter than 0.1 seconds');
  scenes.push({name,start:sec(start),len:sec(end-start),cues:rows.map(r=>({t:sec(r.t-start),duration:sec(r.end-r.t),text:r.text}))});
 };
 if(lines[0].t>=100)add('Intro',0,lines[0].t,[]);
 const lastEnd=lines.at(-1).end;
 for(const [i,rows] of groups.entries()){
  const start=i===0&&lines[0].t<100?0:rows[0].t;
  const end=groups[i+1]?.[0].t??(duration-lastEnd>=100?lastEnd:duration);
  add(rows[0].section+(groups.filter(g=>g[0].section===rows[0].section).length>1?' '+(i+1):''),start,end,rows);
 }
 if(duration-lastEnd>=100)add('Outro',lastEnd,duration,[]);
 if(scenes.length>60)throw Error('More than 60 scenes; increase lines per scene or reduce section breaks');
 return {timing,duration:sec(duration),lineCount:lines.length,scenes,explicitOffset:offset};
}
const api={plan};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.NeoLyrics=api;
})(typeof globalThis!=='undefined'?globalThis:this);
