import comfy_client
import native_walk
import rig_validation
import face_slots
import director_puppets
import director_bundle
import server_render
import scene_animation
import mouth_rig
import universal_import
import universal_triggers
import standard_rig
import series_manager
import script_editor
import voice_system
import integrations
import walk_upgrade
import character_delete
from character_views import CharacterViews
import puppet_export
import fit_layers
import zipfile
import hashlib
from urllib.parse import urlsplit, parse_qs
import http.server as h
from pathlib import Path
from html import escape
base=Path(__file__).resolve().parent/'templates'
page=(base/'studio.html').read_bytes()
christmas=(base/'christmas.html').read_bytes()
director=(base/'director.html').read_bytes()
dashboard=(base/'dashboard.html').read_bytes()
from pathlib import Path
import os,json,re,tempfile,shutil,threading
work=Path(os.environ.get('NEO_DATA_DIR','/tmp/NeoStudio'))
for folder in ('Assets','Scenes','Projects','Audio','Exports'):
 (work/folder).mkdir(exist_ok=True,parents=True)
lock=threading.Lock()
pattern=r'/(Assets|Scenes|Projects|Audio|Exports)/([A-Za-z0-9_-]{1,80})\.(png|json|bin|mp4|webm)'
import secrets,urllib.request,struct,time
pending={}
cast=work/'Characters'
cast.mkdir(exist_ok=True)
character_views=CharacterViews(work/'CharacterViews')
render_queue=server_render.RenderQueue(work)
scene_animator=scene_animation.SceneAnimator(work)
mouth_rig_queue=mouth_rig.MouthRigQueue(work)
universal_importer=universal_import.UniversalImporter(work)
series_mgr=series_manager.SeriesManager(work)
script_studio=script_editor.ScriptStudio(work)
voice_studio=voice_system.VoiceStudio(work)
integrations_mgr=integrations.Integrations(work)
def ready():
 return sorted((x for x in cast.iterdir() if x.is_dir() and re.fullmatch(r'[a-zA-Z0-9_-]+_[0-9]{13}_[a-f0-9]{8}',x.name) and (x/'Ready.json').exists()),reverse=True,key=lambda x:x.name[-22:])
def labels(folder):
 return folder.name[:-23]
def catalogue():
 return ('<!doctype html><meta charset=utf-8><title>Neo • Prepared files</title><style>body{background:#151923;color:white;font:16px system-ui;max-width:1080px;margin:5% auto}a{color:#c1fa89;margin:9px}article{display:flex;align-items:center;gap:12px;border-top:1px solid #445;padding:10px}img{object-fit:contain;width:94px;height:125px;background:#262c38}small{color:#bbb}</style><a href="/">Puppet Studio</a><a href="/director">Director</a><a href="'+escape(os.environ.get('PHOTOCRAFT_URL','/'),quote=True)+'" target="_blank" rel="noopener">Open PhotoCraft</a><h1>Prepared characters</h1><p>Download the PSD for Adobe Character Animator or open it in PhotoCraft to adjust the layers. Check joints, facial alignment and triggers before recording.</p>'+(''.join(f'<article><img src="/Characters/{x.name}/Cutout.png"><div><h2>{labels(x)}</h2><small>{time.strftime("%Y-%m-%d %H:%M UTC",time.gmtime(int(x.name[-22:-9])/1000))}</small><a href="/Characters/{x.name}/Puppet.psd" download="{labels(x)}.psd">Download PSD</a><a href="/Characters/{x.name}/Cutout.png" download="{labels(x)}.png">Cutout PNG</a><a href="/Characters/{x.name}/Original.png" download="{labels(x)}-original.png">Original</a></div></article>' for x in ready()) or 'Choose Prepare Character in Puppet Studio.')).encode()
def complete(job):
 with lock:
  item=pending.pop(job,None)
 if not item:return False
 folder=item
 doc=(folder/'Puppet.psd').read_bytes()
 if not doc.startswith(b'8BPS\x00\x01') or not all(k in doc for k in [b'+Head',b'Body',b'Mouth',b'Right Eye',b'Left Eye',b'Neutral',b'W-Oo',b'+Right Arm',b'+Left Leg']):return False
 png=(folder/'Cutout.png').read_bytes()
 if struct.unpack('>II',png[16:24])!=struct.unpack('>II',doc[14:22])[::-1]:return False
 name=folder.name[:-23]
 target=work/'Assets'/('Cast_'+folder.name+'.png')
 os.link(folder/'Cutout.png',target)
 (folder/'Ready.json').write_text(json.dumps(dict(character=name,asset=target.name)))
 return True

exports=work/'Exports'
catalog=work/'.recording-titles.json'
def titles():
 return json.loads(catalog.read_bytes()) if catalog.exists() else {}
def validvideo(name):
 return isinstance(name,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,80}\.(mp4|webm)',name) and (exports/name).is_file() and not (exports/name).is_symlink()
def videos():
 data=titles();out=[]
 for f in exports.iterdir():
  if not validvideo(f.name):continue
  meta=data.get(f.name,{})
  name=re.sub(r'^\d{13}_[a-z0-9]{1,8}_','',f.stem).replace('_',' ')
  out.append(dict(file=f.name,name=meta.get('name',name),date=f.stat().st_mtime,size=f.stat().st_size,trash=meta.get('trash',False),ext=f.suffix[1:]))
 return json.dumps(sorted(out,key=lambda v:-v['date'])).encode()
def manage(self):
 try:
  n=int(self.headers.get('Content-Length','0'))
  if not 0<n<2048:raise ValueError()
  o=json.loads(self.rfile.read(n));f=o['file'];action=o['action']
  if not validvideo(f):raise ValueError()
  with lock:
   data=titles();item=data.setdefault(f,{})
   if action=='rename':
    name=o['name'].strip()
    if not name or len(name)>64 or re.search(r'[\\/\x00-\x1f]',name):raise ValueError()
    item['name']=name
   elif action in ('trash','restore'):item['trash']=action=='trash'
   else:raise ValueError()
   temp=catalog.with_suffix('.tmp');temp.write_text(json.dumps(data));os.replace(temp,catalog)
  self.send(b'{}')
 except (KeyError,ValueError,TypeError,AttributeError):self.send_error(400)
def stream(self,name,scene=False):
 if scene:
  if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}\.(mp4|webm)',name):return self.send_error(404)
  f=work/'Scenes'/name
  if f.is_symlink() or not f.is_file():return self.send_error(404)
 else:
  if not validvideo(name):return self.send_error(404)
  f=exports/name
 size=f.stat().st_size;start=0;end=size-1;part=self.headers.get('Range')
 if part:
  m=re.fullmatch(r'bytes=(\d{0,16})-(\d{0,16})',part)
  if not m or not any(m.groups()):return self.send_error(416)
  a,b=m.groups()
  if not a:start=max(0,size-int(b))
  else:start=int(a);end=min(end,int(b)) if b else end
  if start>end:
   self.send_response(416);self.send_header('Content-Range',f'bytes */{size}');self.end_headers();return
 self.send_response(206 if part else 200)
 if part:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
 self.send_header('Accept-Ranges','bytes');self.send_header('Content-Type','video/'+f.suffix[1:]);self.send_header('Cross-Origin-Resource-Policy','same-origin')
 left=end-start+1;self.send_header('Content-Length',str(left));self.end_headers()
 if self.command=='HEAD':return
 try:
  with f.open('rb') as src:
   src.seek(start)
   while left:
    chunk=src.read(min(left,262144))
    if not chunk:break
    self.wfile.write(chunk);left-=len(chunk)
 except (BrokenPipeError,ConnectionResetError):pass

gallery=b'<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Recordings | Neo Director</title>\n<style>*{box-sizing:border-box}body{margin:0;background:#101419;color:#fafbff;font:15px system-ui}header,nav,.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}header{border-bottom:1px solid #343b45;background:#191e26;padding:18px 5%}b{color:#bbf489}strong{font-size:19px;margin-right:auto}button,a,input{color:#ebf1fa;background:#252d38;border:1px solid #35404d;border-radius:8px;font:600 14px system-ui;padding:10px 14px;text-decoration:none;cursor:pointer}a:hover,button:hover,input:focus{border-color:#bbf489}.on,.go{background:#bbf489;color:#12231b}main{margin:32px auto;width:90%;max-width:1460px}h1{font-size:32px;margin:0 0 18px}input{cursor:text;min-width:0;flex:1}#grid{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(320px,1fr);gap:24px;margin-top:22px}video{width:100%;background:#080a0c;aspect-ratio:16/9;border-radius:14px;display:block}h2{overflow-wrap:anywhere;margin:16px 0 6px}small,p{color:#b2bdcc}small{display:block;margin-top:6px;font-weight:400}#list{max-height:66vh;overflow:auto}#list button{display:block;text-align:left;width:100%;margin-bottom:8px;padding:16px;overflow-wrap:anywhere}#list .active{background:#233628;border-color:#a5db7b}.danger{color:#ffaea8;margin-left:auto}#feedback{color:#ffcb94}dialog{background:#1c222c;color:white;border:1px solid #414b57;border-radius:12px;padding:24px}dialog::backdrop{background:#0009}dialog input{width:100%;margin:15px 0}[hidden]{display:none!important}@media(max-width:820px){#grid{grid-template-columns:1fr}#list{max-height:none}main{margin:14px auto}}</style>\n<header><strong><b>NEO</b> / Recordings</strong><a href="/director">Director</a><a href="/">Puppet Studio</a></header>\n<main><h1>Recordings</h1><nav><button id=all class=on>Videos</button><button id=bin>Trash</button><input type=search id=query placeholder="Search recordings" aria-label="Search recordings"><button id=refresh>Refresh</button></nav><p id=feedback role=status></p>\n<div id=grid><section id=detail hidden><video controls playsinline preload=metadata id=player></video><h2 id=titleText></h2><p id=meta></p><div class=row><a class=go id=download>Download</a><button id=rename>Rename</button><button id=trash class=danger>Move to trash</button></div></section><div id=list></div></div>\n<dialog id=modal><form id=form><strong id=question></strong><input id=newname aria-label="Video name" maxlength=64 required><p id=hint></p><nav><button type=button id=cancel>Cancel</button><button class=go id=ok>Save</button></nav></form></dialog></main>\n<script>\nconst el=id=>document.getElementById(id),vid=el(\'player\'),error=t=>el(\'feedback\').textContent=t\nlet rows=[],trash=false,active=null,action\nconst description=a=>new Date(a.date*1000).toLocaleString(\'en-GB\')+\' \xc2\xb7 \'+(a.size/1e6).toFixed(1)+\' MB \xc2\xb7 \'+a.ext.toUpperCase()\nfunction render(){let visible=rows.filter(a=>a.trash===trash&&a.name.toLowerCase().includes(el(\'query\').value.toLowerCase()))\nif(!visible.includes(active))active=visible[0]\nel(\'detail\').hidden=!active;el(\'all\').classList.toggle(\'on\',!trash);el(\'bin\').classList.toggle(\'on\',trash)\nel(\'list\').replaceChildren()\nif(!active){vid.pause();vid.removeAttribute(\'src\');vid.load();el(\'list\').textContent=el(\'query\').value?\'No matching recordings.\':trash?\'Trash is empty.\':\'No saved videos yet. Use Export video in Director.\';return}\nfor(const a of visible){let b=document.createElement(\'button\'),s=document.createElement(\'small\');b.textContent=a.name;s.textContent=description(a);b.append(s);if(a===active)b.className=\'active\';b.onclick=()=>{active=a;render()};el(\'list\').append(b)}\nlet src=\'/video/\'+active.file\nif(vid.getAttribute(\'src\')!==src)vid.src=src\nel(\'titleText\').textContent=active.name;el(\'meta\').textContent=description(active);el(\'download\').href=src;el(\'download\').download=active.name+\'.\'+active.ext;el(\'rename\').hidden=trash;el(\'trash\').textContent=trash?\'Restore\':\'Move to trash\'}\nasync function load(){try{let r=await fetch(\'/recordings-list\');if(!r.ok)throw Error();rows=await r.json();active=rows.find(a=>a.file===active?.file);error(\'\');render()}catch{error(\'Could not read TrueNAS recordings. Try Refresh.\')}}\nfunction ask(kind){action=kind;let editing=kind===\'rename\';el(\'newname\').disabled=el(\'newname\').hidden=!editing;el(\'newname\').value=active.name;el(\'question\').textContent=editing?\'Rename recording\':(trash?\'Restore \':\'Move to trash \xe2\x80\xa2 \')+active.name+\'?\';el(\'hint\').textContent=editing?\'The original file stays on TrueNAS.\':trash?\'Returns this video to Recordings.\':\'You can restore this recording from Trash.\';el(\'ok\').textContent=editing?\'Save\':trash?\'Restore\':\'Move to trash\';el(\'modal\').showModal()}\nel(\'form\').onsubmit=async e=>{e.preventDefault();let name=el(\'newname\').value.trim();if(!name)return;el(\'ok\').disabled=true;try{let r=await fetch(\'/manage-video\',{method:\'POST\',headers:{\'X-Neo\':\'studio\'},body:JSON.stringify({file:active.file,action,name})});if(!r.ok)throw Error();el(\'modal\').close();await load()}catch{el(\'hint\').textContent=\'Change failed. Check the name and try again.\'}finally{el(\'ok\').disabled=false}}\nel(\'cancel\').onclick=()=>el(\'modal\').close();el(\'rename\').onclick=()=>ask(\'rename\');el(\'trash\').onclick=()=>ask(trash?\'restore\':\'trash\');el(\'refresh\').onclick=load;el(\'query\').oninput=render\nfor(let id of [\'all\',\'bin\'])el(id).onclick=()=>{trash=id===\'bin\';el(\'query\').value=\'\';render()}\nvid.onerror=()=>{if(vid.getAttribute(\'src\'))error(\'Playback unavailable. Download the video to play it locally.\')};load()\n</script>\n'

_v2_gpu_cache={'at':0,'data':None}
def v2_gpu():
 import urllib.request as u
 if time.time()-_v2_gpu_cache['at']<15 and _v2_gpu_cache['data'] is not None:return _v2_gpu_cache['data']
 data=None
 url=os.environ.get('COMFYUI_URL','')
 if url:
  try:
   with u.urlopen(url+'/system_stats',timeout=4) as r:stats=json.loads(r.read())
   with u.urlopen(url+'/queue',timeout=4) as r:q=json.loads(r.read())
   dev=(stats.get('devices') or [{}])[0]
   data={'name':dev.get('name','GPU'),'vram_total_mb':round(dev.get('vram_total',0)/1048576),'vram_used_mb':round((dev.get('vram_total',0)-dev.get('vram_free',0))/1048576),'queue_running':len(q.get('queue_running',[])),'queue_pending':len(q.get('queue_pending',[]))}
  except Exception:data=None
 _v2_gpu_cache.update(at=time.time(),data=data)
 return data

def v2_jobs():
 out=[]
 for kind,queue in (('render',render_queue),('scene',scene_animator),('mouth-rig',mouth_rig_queue),('rig-import',universal_importer)):
  try:
   for j in queue.list():out.append({'type':kind,'id':j.get('id'),'name':j.get('name') or j.get('project') or j.get('asset'),'status':j.get('status'),'outputs':j.get('outputs'),'error':j.get('error'),'created':j.get('created',0)})
  except Exception:pass
 return sorted(out,key=lambda j:-j.get('created',0))

def v2_overview():
 def count(folder,exts):
  f=work/folder
  return sum(1 for x in f.iterdir() if x.is_file() and x.suffix.lower() in exts) if f.is_dir() else 0
 jobs=v2_jobs()
 return {'service':'neo-studio-v2','counts':{'projects':count('Projects',{'.json'}),'characters':len(v2_characters()),'scenes':count('Scenes',{'.mp4','.webm'}),'exports':count('Exports',{'.puppet','.mp4','.psd'}),'audio':count('Audio',{'.bin','.wav','.mp3'})},'jobs':{'done':sum(1 for j in jobs if j['status']=='done'),'running':sum(1 for j in jobs if j['status'] in ('running','queued')),'failed':sum(1 for j in jobs if j['status']=='error')},'gpu':v2_gpu(),'standard':standard_rig.STANDARD}

_v2_val_cache={}
def v2_psd4(psd_bytes):
 """Ch composite check: header channels must be 4 and the flattened
 composite must hold channels*width*height bytes (the colour-bars bug)."""
 import struct as st
 if len(psd_bytes)<26 or psd_bytes[:4]!=b'8BPS':return False,'not a PSD'
 channels,h,w=st.unpack('>HII',psd_bytes[12:22])
 pos=26
 for _ in range(3):
  if pos+4>len(psd_bytes):return False,'truncated PSD'
  pos+=4+st.unpack('>I',psd_bytes[pos:pos+4])[0]
 comp=len(psd_bytes)-pos
 if channels!=4:return False,'PSD has %d channels, needs 4'%channels
 if comp-2!=channels*w*h:return False,'composite %d bytes, needs %d (colour-bars bug)'%(comp-2,channels*w*h)
 return True,'psd 4-channel composite ok'

def v2_validate_puppet(puppet_path):
 key=(str(puppet_path),puppet_path.stat().st_size,puppet_path.stat().st_mtime)
 if key in _v2_val_cache:return _v2_val_cache[key]
 checks=[];errors=[]
 try:
  data=puppet_path.read_bytes()
  import io as _io
  with zipfile.ZipFile(_io.BytesIO(data)) as z:
   names=z.namelist()
   psds=[n for n in names if n.endswith('.psd')]
   if not psds:errors.append('no gathered PSD in puppet')
   for n in psds:
    ok,msg=v2_psd4(z.read(n))
    (checks if ok else errors).append(msg)
  try:
   universal_triggers.validate_skin_bindings(data)
   checks.append('skin tree + bindings ok')
  except Exception as e:errors.append('skin: '+str(e)[:160])
  if b'sindey' in data or b'Sid Victorious Parts' in data:errors.append('Sid template identity left inside')
  else:checks.append('own identity ok')
 except Exception as e:errors.append(str(e)[:160])
 out={'ok':not errors,'checks':checks,'errors':errors}
 _v2_val_cache[key]=out
 return out

def v2_characters():
 chars={}
 for folder in ready():chars.setdefault(labels(folder),{'name':labels(folder),'standard_rig':False,'puppet':None,'validation':None})
 assets=work/'Assets'
 if assets.is_dir():
  for f in sorted(assets.glob('cast_*.png')):
   nm=f.stem[5:].replace('_',' ').title().replace(' ','')
   chars.setdefault(nm,{'name':nm,'standard_rig':False,'puppet':None,'validation':None})
 exports=work/'Exports'
 if exports.is_dir():
  for f in sorted(exports.glob('*_report.json')):
   try:rep=json.loads(f.read_text())
   except Exception:continue
   name=rep.get('name')
   if not name:continue
   c=chars.setdefault(name,{'name':name,'standard_rig':False,'puppet':None,'validation':None})
   if rep.get('standard_rig'):c['standard_rig']=True
  for f in sorted(exports.glob('*.puppet')):
   stem=f.name[:-len('.puppet')]
   name=stem.replace('_combined','').replace('_universal','').replace('_universal_front','')
   c=chars.setdefault(name,{'name':name,'standard_rig':False,'puppet':None,'validation':None})
   if c['puppet'] is None or 'combined' in stem:c['puppet']=f.name
 for c in chars.values():
  if c['puppet']:c['validation']=v2_validate_puppet(work/'Exports'/c['puppet'])
 return sorted(chars.values(),key=lambda c:c['name'].lower())

class Page(h.BaseHTTPRequestHandler):
 def log_message(self,fmt,*args):
  if self.path.startswith(('/rig-','/psd-preview','/prepare/')):print('[studio] '+(fmt%args),flush=True)
 def send(self,data,mime='application/json',status=200,filename=None):
  size=data.stat().st_size if isinstance(data,Path) else len(data)
  self.send_response(status)
  self.send_header('Cache-Control','no-store')
  self.send_header('X-Content-Type-Options','nosniff')
  self.send_header('Cross-Origin-Resource-Policy','same-origin')
  self.send_header('Content-Type',mime)
  if filename:self.send_header('Content-Disposition','attachment; filename="'+filename+'"')
  self.send_header('Content-Length',str(size))
  if getattr(self,'conversion_log',None):
   lines=self.conversion_log
   encoded=json.dumps(lines,ensure_ascii=True)
   if len(encoded)>12000:encoded=json.dumps(lines[:10]+['[log truncated]']+lines[-10:],ensure_ascii=True)
   self.send_header('X-Neo-Conversion-Log',encoded)
  if getattr(self,'validation',None):
   encoded=json.dumps(rig_validation.summary(self.validation),ensure_ascii=True,separators=(',',':'))
   self.send_header('X-Neo-Validation',encoded)
  self.end_headers()
  if isinstance(data,Path):
   with data.open('rb') as f:shutil.copyfileobj(f,self.wfile)
  else:self.wfile.write(data)
 def do_HEAD(self):
  if self.path.startswith('/video/'):return stream(self,self.path[7:])
  if re.fullmatch(r'/Scenes/[A-Za-z0-9_-]{1,80}\.(mp4|webm)',self.path):return stream(self,self.path[8:],scene=True)
  self.send_error(404)
 def do_GET(self):
  path=self.path.split('?')[0].rstrip('/')
  if path=='/health':return self.send(json.dumps({'status':'ok','service':'neo-puppet-studio'}).encode())
  if path=='/walk':
   self.send_response(302);self.send_header('Location','/rig-export#nativeWalk');self.end_headers();return
  if path=='/rig-walk-status':
   f=work/'MasterRig.puppet'
   if not f.is_file():return self.send(json.dumps({'error':'No master installed'}).encode())
   try:
    data=f.read_bytes();info=native_walk.inspect(data);info['validation']=rig_validation.safe_puppet(data,info)
    return self.send(json.dumps(info).encode())
   except (OSError,ValueError,zipfile.BadZipFile) as e:return self.send(json.dumps({'error':str(e)}).encode(),status=400)
  if path=='/rig-master-status':
   f=work/'MasterRig.puppet'
   return self.send(json.dumps({'ready':f.is_file(),'sha256':hashlib.sha256(f.read_bytes()).hexdigest() if f.is_file() else None}).encode())
  if path=='/director-lyrics.js':return self.send(base/'director-lyrics.js','text/javascript; charset=utf-8')
  if path=='/director-production.js':return self.send(base/'director-production.js','text/javascript; charset=utf-8')
  if path=='/director-recording.js':return self.send(base/'director-recording.js','text/javascript; charset=utf-8')
  if path=='/director-timeline.js':return self.send(base/'director-timeline.js','text/javascript; charset=utf-8')
  if path=='/director-poses.js':return self.send(base/'director-poses.js','text/javascript; charset=utf-8')
  if path=='/director-views.js':return self.send(base/'director-views.js','text/javascript; charset=utf-8')
  if path=='/director-motion.js':return self.send(base/'director-motion.js','text/javascript; charset=utf-8')
  if path=='/rig-export':return self.send(base/'rig-export.html','text/html; charset=utf-8')
  if path=='/character-views':
   return self.send(json.dumps(character_views.list()).encode())
  if path.startswith('/character-views/'):
   parts=path.split('/')
   try:
    if len(parts)==3:return self.send(json.dumps(character_views.get(parts[2])).encode())
    if len(parts)==4:
     f=character_views.file(parts[2],parts[3])
     if f.is_file():return self.send(f,'image/png')
   except (OSError,ValueError):pass
   return self.send_error(404)
  if path=='/builder':return self.send(Path(__file__).parent/'templates'/'builder.html','text/html; charset=utf-8')
  if path.startswith('/builder/history/'):
   job=path.rsplit('/',1)[-1]
   if not re.fullmatch(r'[a-fA-F0-9-]{36}',job):return self.send_error(400)
   try:return self.send(json.dumps(comfy_client.history(job)).encode())
   except Exception:return self.send_error(502,'ComfyUI history unavailable')
  if path=='/builder/image':
   q=parse_qs(urlsplit(self.path).query)
   name=q.get('filename',[''])[0];sub=q.get('subfolder',[''])[0]
   if not re.fullmatch(r'pose_[0-9]+_\.png',name) or sub!='NeoPuppet':return self.send_error(400)
   try:return self.send(comfy_client.image(name,sub),'image/png')
   except Exception:return self.send_error(502,'Image unavailable')
  if path=='/project-bundle':
   try:
    project=parse_qs(urlsplit(self.path).query).get('project',[''])[0]
    director_bundle.safe_path(project,director_bundle.PROJECT)
    with tempfile.TemporaryDirectory(prefix='neo-bundle-',dir=work) as folder:
     target=Path(folder)/'project.zip'
     with lock:
      if shutil.disk_usage(work).free<director_bundle.MAX_TOTAL+1_073_741_824:raise ValueError('Insufficient free disk space')
      director_bundle.export_bundle(work,project,target)
     return self.send(target,'application/zip',filename=Path(project).stem+'.neo-project.zip')
   except (ValueError,OSError,KeyError,TypeError,AttributeError,zipfile.BadZipFile) as e:return self.send(json.dumps({'error':str(e)}).encode(),status=400)
  if path=='/render-jobs':return self.send(json.dumps(render_queue.list()).encode())
  if path=='/scene-jobs':return self.send(json.dumps(scene_animator.list()).encode())
  if path=='/mouth-rig':return self.send(base/'mouth-rig.html','text/html; charset=utf-8')
  if path=='/mouth-rig/jobs':return self.send(json.dumps(mouth_rig_queue.list()).encode())
  if path=='/mouth-rig/status':
   job=mouth_rig_queue.status(parse_qs(urlsplit(self.path).query).get('id',[''])[0])
   return self.send(json.dumps(job or {'error':'unknown job'}).encode(),status=200 if job else 404)
  if path=='/universal-jobs':return self.send(json.dumps(universal_importer.list()).encode())
  if path=='/universal-status':
   job=universal_importer.status(parse_qs(urlsplit(self.path).query).get('id',[''])[0])
   return self.send(json.dumps(job or {'error':'unknown job'}).encode(),status=200 if job else 404)
  if path=='/scene-status':
   job=scene_animator.status(parse_qs(urlsplit(self.path).query).get('id',[''])[0])
   return self.send(json.dumps(job or {'error':'unknown job'}).encode(),status=200 if job else 404)
  if path=='/render-status':
   job=render_queue.status(parse_qs(urlsplit(self.path).query).get('id',[''])[0])
   return self.send(json.dumps(job or {'error':'unknown job'}).encode(),status=200 if job else 404)
  if re.fullmatch(r'/Exports/[A-Za-z0-9_-]{1,100}\.(puppet|psd|json|png)',path):
   f=work/path[1:]
   if f.is_symlink() or not f.is_file():return self.send_error(404)
   return self.send(f,'image/png' if f.suffix=='.png' else 'application/json' if f.suffix=='.json' else 'application/octet-stream',filename=f.name)
  if path=='/script':return self.send(base/'script.html','text/html; charset=utf-8')
  if path=='/voice':return self.send(base/'voice.html','text/html; charset=utf-8')
  if path=='/integrations':return self.send(base/'integrations.html','text/html; charset=utf-8')
  if path=='/manual':return self.send(base/'manual.html','text/html; charset=utf-8')
  if path=='/manual.md':
   f=Path(__file__).parent/'docs'/'manual.md'
   return self.send(f,'text/markdown; charset=utf-8') if f.is_file() else self.send_error(404)
  if path=='/api/voice':return self.send(json.dumps({'voices':voice_studio.list_voices(),'backends':voice_studio.backend_status(),'profiles':voice_studio.voicebox_profiles()}).encode())
  if path=='/api/integrations/config':return self.send(json.dumps(integrations_mgr.get_config()).encode())
  if path=='/api/integrations/status':return self.send(json.dumps(integrations_mgr.status()).encode())
  if path=='/recordings':return self.send(gallery,'text/html; charset=utf-8')
  if path=='/series':return self.send(base/'series.html','text/html; charset=utf-8')
  if path=='/api/series':return self.send(json.dumps(series_mgr.list_series()).encode())
  m=re.fullmatch(r'/api/series/([a-z0-9][a-z0-9-]{0,63})',path)
  if m:
   data=series_mgr.get_series(m.group(1))
   return self.send(json.dumps(data or {'error':'unknown series'}).encode(),status=200 if data else 404)
  if path=='/api/v2/standard':return self.send(json.dumps(standard_rig.STANDARD).encode())
  if path=='/api/v2/overview':return self.send(json.dumps(v2_overview()).encode())
  if path=='/api/v2/characters':return self.send(json.dumps({'characters':v2_characters()}).encode())
  if path=='/api/v2/jobs':return self.send(json.dumps({'jobs':v2_jobs()}).encode())
  if path.startswith('/api/'):return self.send_error(404)
  if path=='/studio':return self.send(page,'text/html; charset=utf-8')
  if path=='/recordings-list':return self.send(videos())
  if path.startswith('/video/'):return stream(self,path[7:])
  if path=='/characters':return self.send(catalogue(),'text/html; charset=utf-8')
  if path=='/available-cast':
   seen={}
   for folder in ready():seen.setdefault(labels(folder),'/Characters/'+folder.name+'/Cutout.png')
   return self.send(json.dumps(list(seen.items())).encode())
  if re.fullmatch(r'/Characters/[A-Za-z0-9_-]+/(Cutout.png|Puppet.psd|Original.png|Ready.json)',path):
   f=work/path[1:]
   if not f.is_file() or not (f.parent/'Ready.json').exists():return self.send_error(404)
   return self.send(f,'image/png' if f.suffix=='.png' else 'application/octet-stream')
  if path=='/library':
   return self.send(json.dumps([str(f.relative_to(work)) for f in work.glob('*/*') if re.fullmatch(pattern,'/'+str(f.relative_to(work)))]).encode())
  if re.fullmatch(r'/Scenes/[A-Za-z0-9_-]{1,80}\.(mp4|webm)',path):return stream(self,path[8:],scene=True)
  if re.fullmatch(pattern,path):
   f=work/path[1:]
   if not f.is_file():return self.send_error(404)
   return self.send(f,{'.png':'image/png','.json':'application/json'}.get(f.suffix,'application/octet-stream'))
  self.send(director if path=='/director' else christmas if path=='/christmas' else dashboard if path=='' else page,'text/html; charset=utf-8')
 def do_POST(self):
  _p=urlsplit(self.path).path
  if _p.startswith('/api/script/') or _p.startswith('/api/voice/') or _p.startswith('/api/integrations/'):
   if self.headers.get('X-Neo')!='studio' or self.headers.get('Origin')!='http://'+self.headers.get('Host',''):return self.send_error(403)
   try:
    n=int(self.headers.get('Content-Length','0'))
    if not 0<n<262144:raise ValueError('bad size')
    o=json.loads(self.rfile.read(n) or b'{}')
    if _p=='/api/script/parse':return self.send(json.dumps(script_studio.parse(o.get('text',''),o.get('title'))).encode())
    if _p=='/api/script/build':
     built=script_studio.build_project(o.get('text',''),o.get('title'))
     if o.get('synthesize'):built['voice']=voice_studio.synthesize(built['slug'])
     return self.send(json.dumps(built).encode())
    if _p=='/api/voice/ensure':return self.send(json.dumps(voice_studio.ensure_profiles(create=True)).encode())
    if _p=='/api/voice/set':return self.send(json.dumps(voice_studio.set_voice(o.get('character'),o.get('voice'))).encode())
    if _p=='/api/voice/synthesize':return self.send(json.dumps(voice_studio.synthesize(o.get('script_id'),o.get('lines'))).encode())
    if _p=='/api/voice/lip-sync':return self.send(json.dumps(voice_studio.lip_sync_job(o.get('video_path'),o.get('audio_path'),o.get('character'),o.get('text'))).encode())
    if _p=='/api/integrations/config':return self.send(json.dumps(integrations_mgr.set_config(o)).encode())
    if _p=='/api/integrations/n8n/test':return self.send(json.dumps(integrations_mgr.test_n8n()).encode())
    if _p=='/api/integrations/n8n/trigger':return self.send(json.dumps(integrations_mgr.trigger_n8n(o.get('job'))).encode())
    if _p=='/api/integrations/drive-manifest':return self.send(json.dumps(integrations_mgr.drive_manifest_import(o)).encode())
    return self.send_error(404)
   except (ValueError,OSError,KeyError,TypeError,AttributeError) as e:return self.send(json.dumps({'error':str(e)}).encode(),status=400)
  m=re.fullmatch(r'/api/series/([a-z0-9][a-z0-9-]{0,63})/(characters|locations)(?:/([a-z0-9][a-z0-9-]{0,63})/delete)?',urlsplit(self.path).path)
  if m:
   if self.headers.get('X-Neo')!='studio' or self.headers.get('Origin')!='http://'+self.headers.get('Host',''):return self.send_error(403)
   try:
    n=int(self.headers.get('Content-Length','0'))
    if not 0<n<8192:raise ValueError()
    o=json.loads(self.rfile.read(n))
    if m.group(3):
     if not series_mgr.delete_item(m.group(1),m.group(2),m.group(3)):return self.send_error(404)
     return self.send(b'{}')
    return self.send(json.dumps(series_mgr.upsert_item(m.group(1),m.group(2),o)).encode())
   except (ValueError,OSError,KeyError,TypeError,AttributeError) as e:return self.send(json.dumps({'error':str(e)}).encode(),status=400)
  if urlsplit(self.path).path=='/render-queue':
   if self.headers.get('X-Neo')!='studio' or self.headers.get('Origin')!='http://'+self.headers.get('Host',''):return self.send_error(403)
   try:
    n=int(self.headers.get('Content-Length','0'))
    if not 0<n<4096:raise ValueError()
    o=json.loads(self.rfile.read(n))
    return self.send(json.dumps(render_queue.submit(o.get('project'),o.get('format'))).encode(),status=202)
   except (ValueError,OSError,KeyError,TypeError,AttributeError) as e:return self.send(json.dumps({'error':str(e)}).encode(),status=400)
  if urlsplit(self.path).path=='/scene-animate':
   if self.headers.get('X-Neo')!='studio' or self.headers.get('Origin')!='http://'+self.headers.get('Host',''):return self.send_error(403)
   try:
    n=int(self.headers.get('Content-Length','0'))
    if not 0<n<8192:raise ValueError()
    o=json.loads(self.rfile.read(n))
    return self.send(json.dumps(scene_animator.submit(o.get('asset'),o.get('prompt'),o.get('quality','draft'),o.get('name'),bool(o.get('rife')),bool(o.get('upscale')),int(o.get('seed',42)))).encode(),status=202)
   except (ValueError,OSError,KeyError,TypeError,AttributeError) as e:return self.send(json.dumps({'error':str(e)}).encode(),status=400)
  if urlsplit(self.path).path in ('/mouth-rig','/mouth-rig/detect'):
   if self.headers.get('X-Neo')!='studio' or self.headers.get('Origin')!='http://'+self.headers.get('Host',''):return self.send_error(403)
   try:
    n=int(self.headers.get('Content-Length','0'))
    if not 0<n<262144:raise ValueError('bad size')
    o=json.loads(self.rfile.read(n))
    if urlsplit(self.path).path=='/mouth-rig/detect':
     from PIL import Image as PILImage
     asset=mouth_rig._safe(work,o.get('asset'),mouth_rig.ASSET_RE)
     with PILImage.open(asset) as im:
      return self.send(json.dumps(mouth_rig.detect_anchor(im)).encode())
    return self.send(json.dumps(mouth_rig_queue.submit(o)).encode(),status=202)
   except (ValueError,OSError,KeyError,TypeError,AttributeError) as e:return self.send(json.dumps({'error':str(e)}).encode(),status=400)
  if urlsplit(self.path).path in ('/universal-import','/standard-import'):
   if self.headers.get('X-Neo')!='studio' or self.headers.get('Origin')!='http://'+self.headers.get('Host',''):return self.send_error(403)
   try:
    n=int(self.headers.get('Content-Length','0'))
    if not 0<n<8192:raise ValueError()
    o=json.loads(self.rfile.read(n))
    return self.send(json.dumps(universal_importer.submit(o.get('asset'),o.get('name'),o.get('view','front'),o.get('standard',True))).encode(),status=202)
   except (ValueError,OSError,KeyError,TypeError,AttributeError) as e:return self.send(json.dumps({'error':str(e)}).encode(),status=400)
  if urlsplit(self.path).path=='/rig-director-import':
   if self.headers.get('X-Neo')!='studio' or self.headers.get('Origin')!='http://'+self.headers.get('Host',''):return self.send_error(403)
   try:
    n=int(self.headers.get('Content-Length','0'))
    if not 0<n<=100000000 or shutil.disk_usage(work).free<n+1073741824:return self.send_error(413)
    data=self.rfile.read(n)
    if len(data)!=n:raise ValueError('Incomplete puppet upload')
    name=parse_qs(urlsplit(self.path).query).get('name',['Imported puppet'])[0]
    with lock:info=director_puppets.import_puppet(data,name,work/'Assets')
    return self.send(json.dumps(info).encode())
   except (ValueError,OSError,zipfile.BadZipFile,struct.error) as e:return self.send(json.dumps({'error':str(e)}).encode(),status=400)
  if urlsplit(self.path).path=='/rig-face-draft':
   if self.headers.get('X-Neo')!='studio' or self.headers.get('Origin')!='http://'+self.headers.get('Host',''):return self.send_error(403)
   try:
    n=int(self.headers.get('Content-Length','0'))
    if not 0<n<=face_slots.MAX_IMAGE:return self.send_error(413)
    data=self.rfile.read(n)
    if len(data)!=n:raise ValueError('Incomplete face crop')
    slot=parse_qs(urlsplit(self.path).query).get('slot',[''])[0]
    return self.send(json.dumps(face_slots.queue_draft(data,slot)).encode())
   except ValueError as e:return self.send(json.dumps({'error':str(e)}).encode(),status=400)
   except (RuntimeError,OSError,KeyError) as e:return self.send(json.dumps({'error':'Local ComfyUI unavailable or rejected the draft. Check configuration.'}).encode(),status=502)
  if self.path in ('/rig-walk-check','/rig-add-eye-triggers','/rig-gentle-walk','/rig-face-slots','/rig-face-fill'):
   if self.headers.get('X-Neo')!='studio' or self.headers.get('Origin')!='http://'+self.headers.get('Host',''):return self.send_error(403)
   try:
    n=int(self.headers.get('Content-Length','0'))
    if not 0<n<=100000000:return self.send_error(413)
    data=self.rfile.read(n)
    if len(data)!=n:return self.send_error(400)
    if self.path=='/rig-face-slots':
     return self.send(json.dumps(face_slots.inspect(data)).encode())
    if self.path=='/rig-face-fill':
     puppet,uploads=face_slots.decode_request(data)
     return self.send(face_slots.fill(puppet,uploads),'application/octet-stream')
    if self.path=='/rig-gentle-walk':
     return self.send(walk_upgrade.apply_gentle_walk(data),'application/octet-stream')
    if self.path=='/rig-add-eye-triggers':
     return self.send(walk_upgrade.add_eye_triggers(data),'application/octet-stream')
    info=native_walk.inspect(data);info['validation']=rig_validation.safe_puppet(data,info)
    return self.send(json.dumps(info).encode())
   except (OSError,ValueError,zipfile.BadZipFile,struct.error) as e:return self.send(json.dumps({'error':str(e)}).encode(),status=400)
  if urlsplit(self.path).path in ('/rig-master-install','/rig-export-stored','/rig-preview','/psd-preview','/rig-source-check','/rig-preflight'):
   if self.headers.get('X-Neo')!='studio' or self.headers.get('Origin')!='http://'+self.headers.get('Host',''):return self.send_error(403)
   try:
    n=int(self.headers.get('Content-Length','0'))
    if not 0<n<=100000000:return self.send_error(413)
    data=self.rfile.read(n)
    if len(data)!=n:return self.send_error(400)
    self.conversion_log=[]
    def report(*args):
     line=' '.join(map(str,args));self.conversion_log.append(line);print(line,flush=True)
    def layers(label,doc):
     header,_,_,records,_,_=fit_layers.parse(doc)
     report('[canvas]',label,struct.unpack('>II',header[14:22])[::-1])
     for rec in fit_layers.pixel_layers(records).values():
      if fit_layers.layer_key(rec['name']) not in ('torso','face background','left arm','right arm','left leg','right leg','left eyeball','right eyeball','left blink','right blink','neutral'):continue
      alpha=fit_layers.rgba(rec).getchannel('A').getbbox()
      hidden=bool(rec['record'][18+6*len(rec['channels'])+10]&2)
      report('[layer]',label,rec['name'],'bounds=',rec['bounds'],'alpha=',alpha,'hidden=',hidden)
    report('[input]',self.path,'bytes=',len(data),'sha256=',hashlib.sha256(data).hexdigest())
    if self.path=='/rig-source-check':
     return self.send(json.dumps(rig_validation.inspect_psd(data)).encode())
    if self.path=='/psd-preview':
     layers('source',data)
     report('[preview] resting pose; alternative mouth/blink layers excluded')
     return self.send(fit_layers.preview(data),'image/png')
    f=work/'MasterRig.puppet'
    if self.path=='/rig-master-install':
     puppet_export.export_puppet(data,puppet_export.master_artwork(data))
     with lock:
      if f.exists():return self.send_error(409,'Master already installed')
      with tempfile.NamedTemporaryFile(dir=work,delete=False) as t:t.write(data);name=t.name
      os.replace(name,f)
     return self.send(json.dumps({'ready':True,'sha256':hashlib.sha256(data).hexdigest()}).encode())
    if not f.exists():return self.send_error(409,'Install master first')
    master=f.read_bytes()
    original=puppet_export.master_artwork(master)
    profile=self.headers.get('X-Neo-Fit','standard')
    if profile not in ('standard','proportional','anchored','shared','preserve','preserve-seams'):raise ValueError('Unknown fitting profile')
    exact=puppet_export.layout(original)==puppet_export.layout(data)
    report('[conversion]',self.path,'profile=',profile,'master_sha256=',hashlib.sha256(master).hexdigest(),'exact_layout=',exact)
    layers('source',data);layers('master',original)
    fitted=data if exact and profile!='preserve-seams' else fit_layers.fit(original,data,profile=profile,report=report)
    layers('output',fitted)
    preserve=profile in ('preserve','preserve-seams')
    references={name:rec['bounds'] for name,rec in fit_layers.pixel_layers(fit_layers.parse(data)[3]).items() if name in ('left arm','right arm','left leg','right leg')} if profile=='preserve-seams' else None
    if not puppet_export.compatible_layout(original,fitted,allow_geometry=preserve):raise ValueError('Fitted layout differs from master')
    report('[layout] native master layer identities and hierarchy retained; '+('source bounds retained' if preserve else 'master bounds retained'))
    if self.path=='/rig-preview':
     if preserve and not puppet_export.compatible_layout(original,fitted):
      puppet_export.export_puppet(master,fitted,allow_geometry=True,retarget_geometry=True,report=report,handle_reference=references)
     report('[preview] fitted resting pose, not an Adobe animation test')
     return self.send(fit_layers.preview(fitted),'image/png')
    result=puppet_export.export_puppet(master,fitted,allow_geometry=preserve,retarget_geometry=preserve,report=report,handle_reference=references)
    walk_mode=self.headers.get('X-Neo-Walk','off')
    walk_enabled=walk_mode in ('front-experimental','jet-experimental')
    if walk_enabled:
     result=walk_upgrade.upgrade(result,report,jet_style=walk_mode=='jet-experimental')
    validation=rig_validation.safe_puppet(result)
    report('[preflight]',validation['status'],validation['counts'],'Director actions=',validation.get('director_actions',[]))
    for finding in rig_validation.summary(validation,8)['issues']:
     report('[preflight]',finding['severity'],finding['message'])
    if self.path=='/rig-preflight':
     return self.send(json.dumps(validation).encode())
    self.validation=validation
    if validation['blocking']:raise ValueError('Rig validation blocked export; review the preflight report')
    report('[success] puppet bytes=',len(result),'experimental native Walk added' if walk_enabled else 'native geometry remapped' if preserve and not puppet_export.compatible_layout(original,fitted) else 'native rig archive entries preserved')
    return self.send(result,'application/octet-stream')
   except (ValueError,zipfile.BadZipFile,RuntimeError,OSError,struct.error) as e:
    line='[conversion error] '+str(e);print(line,flush=True)
    self.conversion_log=getattr(self,'conversion_log',[])+[line]
    return self.send(line.encode(),'text/plain; charset=utf-8',400)
  if urlsplit(self.path).path=='/rig-master-artwork':
   if self.headers.get('X-Neo')!='studio' or self.headers.get('Origin')!='http://'+self.headers.get('Host',''):return self.send_error(403)
   try:
    n=int(self.headers.get('Content-Length','0'))
    if not 0<n<=100000000:return self.send_error(413)
    data=self.rfile.read(n)
    if len(data)!=n:return self.send_error(400)
    return self.send(puppet_export.master_artwork(data),'application/octet-stream')
   except (ValueError,zipfile.BadZipFile,RuntimeError,OSError):return self.send_error(400,'Invalid master puppet')
  if urlsplit(self.path).path=='/rig-export':
   if self.headers.get('X-Neo')!='studio' or self.headers.get('Origin')!='http://'+self.headers.get('Host',''):return self.send_error(403)
   try:
    n=int(self.headers.get('Content-Length','0')); split=int(self.headers.get('X-Template-Length','0'))
    if not 0<split<n<=100000000:return self.send_error(413)
    data=self.rfile.read(n)
    if len(data)!=n:return self.send_error(400)
    return self.send(puppet_export.export_puppet(data[:split],data[split:]),'application/octet-stream')
   except (ValueError,zipfile.BadZipFile,RuntimeError,OSError) as e:
    self.send_response(400);self.send_header('Content-Type','text/plain; charset=utf-8');self.end_headers();self.wfile.write(str(e).encode());return
  if urlsplit(self.path).path=='/character-delete':
   if self.headers.get('X-Neo')!='studio' or self.headers.get('Origin')!='http://'+self.headers.get('Host',''):return self.send_error(403)
   try:
    n=int(self.headers.get('Content-Length','0'))
    if not 0<n<4096:raise ValueError('bad size')
    o=json.loads(self.rfile.read(n))
    if not isinstance(o,dict):raise ValueError('bad request')
    with lock:
     result=character_delete.delete_character(work,o.get('name'),o.get('path'),character_views)
    return self.send(json.dumps(result).encode())
   except (ValueError,OSError,KeyError,TypeError,AttributeError) as e:return self.send(json.dumps({'error':str(e)}).encode(),status=400)
  if urlsplit(self.path).path.startswith('/character-views'):
   if self.headers.get('X-Neo')!='studio' or self.headers.get('Origin')!='http://'+self.headers.get('Host',''):return self.send_error(403)
   parts=urlsplit(self.path).path.split('/')
   try:
    if parts==['','character-views']:
     n=int(self.headers.get('Content-Length','0'))
     if not 0<n<=20000000:return self.send_error(413)
     data=self.rfile.read(n)
     if len(data)!=n:return self.send_error(400)
     name=parse_qs(urlsplit(self.path).query).get('name',['Character'])[0]
     return self.send(json.dumps(character_views.create(data,name)).encode(),status=202)
    if len(parts)==5 and parts[3]=='retry':
     return self.send(json.dumps(character_views.retry(parts[2],parts[4])).encode())
   except (OSError,ValueError,StopIteration):return self.send_error(400,'Invalid reference or view')
   return self.send_error(404)
  if urlsplit(self.path).path in ('/builder/submit','/builder/views'):
   if self.headers.get('X-Neo')!='studio' or self.headers.get('Origin')!='http://'+self.headers.get('Host',''):return self.send_error(403)
   try:
    n=int(self.headers.get('Content-Length','0'))
    if not 0<n<=20000000:return self.send_error(413)
    data=self.rfile.read(n)
    if len(data)!=n:return self.send_error(400)
    if urlsplit(self.path).path=='/builder/views':
     return self.send(json.dumps(comfy_client.submit_views(data)).encode())
    q=parse_qs(urlsplit(self.path).query)
    pose=q.get('pose',['neutral'])[0];custom=q.get('custom',[''])[0]
    if (pose!='rig' and pose not in comfy_client.build_workflow.__globals__['PRESETS']) or len(custom)>2000:return self.send_error(400)
    return self.send(json.dumps(comfy_client.submit(data,pose,custom)).encode())
   except Exception:return self.send_error(502,'ComfyUI submission failed; check input and workflow')
  if self.path=='/finish-character':
   if not complete(self.headers.get('X-Character-Job','')):return self.send_error(400)
   return self.send(b'{"ready":true}')
  if self.path.startswith('/prepare/'):
   if self.headers.get('X-Neo')!='studio' or self.headers.get('Origin')!='http://'+self.headers.get('Host',''):return self.send_error(403)
   title=self.path[9:]
   if not re.fullmatch('[a-zA-Z0-9_-]{1,40}',title):return self.send_error(400)
   try:
    n=int(self.headers['Content-Length']);a=int(self.headers['X-Original']);b=int(self.headers['X-Cutout'])
    if min(a,b,n-a-b)<32 or n>100000000 or shutil.disk_usage(work).free<n+1073741824:return self.send_error(413)
    job=secrets.token_hex(24)
    folder=cast/(title+'_'+str(int(time.time()*1000))+'_'+job[:8])
    folder.mkdir()
    for size,name,magic in [(a,'Original.png',b'\x89PNG\r\n\x1a\n'),(b,'Cutout.png',b'\x89PNG\r\n\x1a\n'),(n-a-b,'Puppet.psd',b'8BPS')]:
     blob=self.rfile.read(size)
     if len(blob)!=size or not blob.startswith(magic):raise ValueError()
     (folder/name).write_bytes(blob)
    with lock:pending[job]=folder
    req=urllib.request.Request(os.environ['N8N_WEBHOOK_URL'],json.dumps(dict(job=job)).encode(),{'Content-Type':'application/json'})
    try:
     with urllib.request.urlopen(req,timeout=45) as r:r.read(4096)
    finally:
     with lock:pending.pop(job,None)
    if not (folder/'Ready.json').exists():raise ValueError()
    return self.send(b'{"ready":true}')
   except Exception:
    if 'folder' in locals() and (folder/'Ready.json').exists():return self.send(b'{"ready":true}')
    if 'folder' in locals() and folder.is_dir():shutil.rmtree(folder,ignore_errors=True)
    self.send_response(502);self.end_headers();self.wfile.write(b'Check n8n and input PNG / PSD');return

  if self.headers.get('X-Neo')!='studio' or self.headers.get('Origin')!='http://'+self.headers.get('Host',''):return self.send_error(403)
  if self.path=='/project-bundle':
   try:
    n=int(self.headers.get('Content-Length','0'))
    if not 0<n<=director_bundle.MAX_ARCHIVE or shutil.disk_usage(work).free<n+director_bundle.MAX_TOTAL+1_073_741_824:return self.send(json.dumps({'error':'Package too large or insufficient disk space'}).encode(),status=413)
    with tempfile.TemporaryDirectory(prefix='neo-upload-',dir=work) as folder:
     target=Path(folder)/'incoming.zip'
     with target.open('wb') as out:
      while n:
       chunk=self.rfile.read(min(n,1_048_576))
       if not chunk:raise ValueError('Incomplete project package')
       out.write(chunk);n-=len(chunk)
     with lock:result=director_bundle.import_bundle(work,target)
    return self.send(json.dumps(result).encode())
   except (ValueError,OSError,KeyError,TypeError,AttributeError,RuntimeError,zipfile.BadZipFile) as e:return self.send(json.dumps({'error':str(e)}).encode(),status=400)
  if self.path=='/manage-video':return manage(self)
  if not re.fullmatch(pattern,self.path):return self.send_error(400)
  f=work/self.path[1:]
  try:n=int(self.headers.get('Content-Length','0'))
  except ValueError:return self.send_error(400)
  limit={'.png':25000000,'.json':5000000,'.bin':250000000}.get(f.suffix,250000000 if f.parent.name=='Scenes' else 1200000000)
  if not 0<n<=limit or shutil.disk_usage(work).free<n+1073741824:return self.send_error(413)
  with lock:
   if f.exists():return self.send_error(409)
   with tempfile.NamedTemporaryFile(dir=work,delete=False) as out:
    tmp=Path(out.name)
    try:
     while n:
      d=self.rfile.read(min(1048576,n))
      if not d:raise ValueError()
      n-=len(d);out.write(d)
     out.flush()
     if f.suffix=='.json':json.loads(tmp.read_bytes())
     if f.suffix=='.png' and tmp.open('rb').read(8)!=b'\x89PNG\r\n\x1a\n':raise ValueError()
     if f.parent.name=='Scenes' and f.suffix in ('.mp4','.webm') and not director_bundle.video_header(tmp,f.suffix):raise ValueError()
     os.replace(tmp,f)
    except Exception:
     tmp.unlink(missing_ok=True);return self.send_error(400)
  self.send(b'{}')
if __name__ == '__main__':
 character_views.resume()
 h.ThreadingHTTPServer(('0.0.0.0',int(os.environ.get('PORT','8080'))),Page).serve_forever()
