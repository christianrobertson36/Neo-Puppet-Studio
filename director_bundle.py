"""Portable Director project packages. Only referenced immutable assets are included."""
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import struct
import tempfile
import time
import zipfile
from PIL import Image

FORMAT = "neo-director-project"
VERSION = 1
MAX_TOTAL = 300_000_000
MAX_ARCHIVE = 310_000_000
MAX_FILES = 512
LIMITS = {'.json': 5_000_000, '.png': 25_000_000, '.bin': 250_000_000, '.mp4': 250_000_000, '.webm': 250_000_000}
SAFE = re.compile(r'(Assets|Scenes|Projects|Audio)/[A-Za-z0-9_-]{1,80}\.(png|json|bin|mp4|webm)\Z')
PROJECT = re.compile(r'Projects/[A-Za-z0-9_-]{1,80}\.json\Z')
RIG = re.compile(r'Assets/Rig_([a-f0-9]{32})\.json\Z')
VIEW = re.compile(r'Assets/ViewSet_[A-Za-z0-9_-]{1,64}\.json\Z')
SID_DEFAULTS = tuple('Assets/'+p+'.png' for p in (
    'Front','Right45','Right','Right135','Rear','Left135','Left','Left45','Walk',
    'Limbs','Mouth','Hands','Guitar','Club','Logo'))+('Scenes/Christmas.png','Assets/ChristmasProps.png')

def safe_path(value, matching=SAFE):
    if not isinstance(value, str) or not matching.fullmatch(value):
        raise ValueError("Invalid package asset path")
    folder, name = value.split('/')
    if folder=='Projects' and not name.endswith('.json') or folder=='Audio' and not name.endswith('.bin') or folder in ('Assets','Scenes') and name.endswith('.bin') or folder!='Scenes' and name.endswith(('.mp4','.webm')):
        raise ValueError("Invalid package asset type")
    return value

def file_at(root, path):
    safe_path(path)
    p=Path(root)/path
    if p.parent.is_symlink() or p.is_symlink() or not p.is_file():
        raise ValueError("Missing package asset: "+path)
    size=p.stat().st_size
    if not 0<size<=LIMITS[p.suffix]:
        raise ValueError("Package asset exceeds limit: "+path)
    return p

def read_json(root,path):
    obj=json.loads(file_at(root,path).read_bytes())
    if not isinstance(obj,dict):raise ValueError("Expected JSON object: "+path)
    return obj

def dependencies(root, project):
    """Return exact closure of project and media paths, never a whole library."""
    project=safe_path(project,PROJECT)
    doc=read_json(root,project)
    shots=doc.get('shots')
    if not isinstance(shots,list) or not 1<=len(shots)<=60:
        raise ValueError("Invalid project scenes")
    found={project}
    def add(p,folder,suffix):
        p=safe_path(p)
        if not p.startswith(folder+'/') or not p.endswith(suffix):
            raise ValueError("Invalid project media reference")
        file_at(root,p);found.add(p)
        if len(found)>MAX_FILES:raise ValueError("Too many package assets")
    def image(p):
        if not isinstance(p,str) or not p.startswith(('Assets/','Scenes/')):
            raise ValueError("Invalid project image reference")
        add(p,p.split('/')[0],'.png')
    def rig(p):
        p=safe_path(p,RIG)
        if p in found:return
        add(p,'Assets','.json');d=read_json(root,p);ident=RIG.fullmatch(p)[1]
        if d.get('id')!=ident or d.get('version') not in (1,2) or d.get('image')!='Assets/Rig_'+ident+'.png' or d.get('atlas')!='Assets/RigFace_'+ident+'.png':
            raise ValueError("Invalid character manifest: "+p)
        image(d['image']);image(d['atlas'])
        if d.get('motion'):
            if not isinstance(d['motion'],dict) or d['motion'].get('atlas')!='Assets/RigMotion_'+ident+'.png':
                raise ValueError("Invalid motion manifest")
            image(d['motion']['atlas'])
    def viewset(p):
        p=safe_path(p,VIEW)
        if p in found:return
        add(p,'Assets','.json');d=read_json(root,p)
        if d.get('version')!=1 or not isinstance(d.get('views'),dict) or not 2<=len(d['views'])<=5:raise ValueError("Invalid view set")
        for ref in d['views'].values():rig(ref)
    if doc.get('soundPath'):add(doc['soundPath'],'Audio','.bin')
    for shot in shots:
        if not isinstance(shot,dict) or not isinstance(shot.get('items'),list) or len(shot['items'])>100:raise ValueError("Invalid scene layers")
        if shot.get('scene'):
            ref=shot['scene']
            if isinstance(ref,str) and ref.startswith('Scenes/') and ref.endswith(('.mp4','.webm')):add(ref,'Scenes',Path(ref).suffix)
            else:image(ref)
        if shot.get('sid') not in (None,'Hidden') or shot.get('bg')=='Club':
            for p in SID_DEFAULTS:image(p)
            if shot.get('sid') in ('Sit','Point','Wave','Tea'):image('Assets/Poses.png')
        for actor in shot['items']:
            if not isinstance(actor,dict):raise ValueError("Invalid actor")
            image(actor.get('im'))
            if actor.get('rig'):rig(actor['rig'])
            for ref in (actor.get('rigViews') or {}).values():rig(ref)
            for poses in (actor.get('rigPoses') or {}).values():
                for pose in poses.values():image(pose['image'])
        clips=shot.get('audioClips') or []
        if not isinstance(clips,list) or len(clips)>40:raise ValueError("Invalid scene audio")
        for clip in clips:add(clip['path'],'Audio','.bin')
    draft=doc.get('lyricsDraft') or {}
    if isinstance(draft,dict):
        # A stale editor draft must not prevent packaging an otherwise valid project.
        for singer in (draft.get('singer'),draft.get('partner')):
            if isinstance(singer,str) and VIEW.fullmatch(singer) and (Path(root)/singer).is_file():viewset(singer)
            elif isinstance(singer,str) and RIG.fullmatch(singer) and (Path(root)/singer).is_file():rig(singer)
    total=sum(file_at(root,p).stat().st_size for p in found)
    if total>MAX_TOTAL:raise ValueError("Project exceeds 300 MB package limit")
    return sorted(found)

def video_header(path, suffix=None):
    with Path(path).open('rb') as f:header=f.read(32)
    suffix=suffix or Path(path).suffix
    return len(header)>=12 and (header[4:8]==b'ftyp' if suffix=='.mp4' else header[:4]==b'\x1a\x45\xdf\xa3' if suffix=='.webm' else False)

def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def same_asset(root, stage, path):
    if digest(root/path)==digest(stage/path):return True
    if RIG.fullmatch(path) or VIEW.fullmatch(path):
        a,b=read_json(root,path),read_json(stage,path)
        a.pop('name',None);b.pop('name',None)
        return a==b
    return False

def export_bundle(root, project, output):
    paths=dependencies(root,project)
    entries=[{'path':p,'size':file_at(root,p).stat().st_size,'sha256':digest(file_at(root,p))} for p in paths]
    manifest={'format':FORMAT,'version':VERSION,'project':project,'files':entries}
    with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=3) as z:
        z.writestr('manifest.json',json.dumps(manifest,separators=(',',':')))
        for p in paths:
            z.write(file_at(root,p),p)
    return manifest

def import_bundle(root, archive):
    root=Path(root)
    if Path(archive).stat().st_size>MAX_ARCHIVE:raise ValueError("Package exceeds 310 MB upload limit")
    with tempfile.TemporaryDirectory(prefix='neo-package-',dir=root) as directory,zipfile.ZipFile(archive) as z:
        stage=Path(directory);infos=z.infolist()
        if not 2<=len(infos)<=MAX_FILES+1 or len({i.filename for i in infos})!=len(infos) or any(i.compress_type not in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED) for i in infos):
            raise ValueError("Invalid or duplicate package entries")
        info={i.filename:i for i in infos}
        m=info.get('manifest.json')
        if not m or m.file_size>1_000_000 or m.flag_bits&1:raise ValueError("Invalid package manifest")
        manifest=json.loads(z.read(m))
        if not isinstance(manifest,dict) or manifest.get('format')!=FORMAT or manifest.get('version')!=VERSION:raise ValueError("Unsupported project package")
        project=safe_path(manifest.get('project'),PROJECT)
        entries=manifest.get('files')
        if not isinstance(entries,list) or not 1<=len(entries)<=MAX_FILES:raise ValueError("Invalid package file list")
        names=set();total=0
        for entry in entries:
            if not isinstance(entry,dict):raise ValueError("Invalid package entry")
            p=safe_path(entry.get('path'));i=info.get(p);size=entry.get('size');sha=entry.get('sha256')
            if p in names or not i or i.is_dir() or i.flag_bits&1 or (i.external_attr>>16)&0o170000==0o120000:raise ValueError("Unsafe or duplicate package entry")
            if type(size) is not int or not 0<size<=LIMITS[Path(p).suffix] or size!=i.file_size or not isinstance(sha,str) or not re.fullmatch('[a-f0-9]{64}',sha):
                raise ValueError("Invalid package entry size or hash")
            names.add(p);total+=size
            if total>MAX_TOTAL:raise ValueError("Package exceeds 300 MB unpacked limit")
        if project not in names or names|{'manifest.json'}!=set(info):raise ValueError("Package contains missing or unexpected files")
        if shutil.disk_usage(root).free<total+1_073_741_824:raise ValueError("Not enough free space for package")
        for entry in entries:
            p=entry['path'];target=stage/p;target.parent.mkdir(exist_ok=True)
            h=hashlib.sha256();left=entry['size']
            with z.open(p) as src,target.open('xb') as out:
                while left:
                    data=src.read(min(1_048_576,left))
                    if not data:raise ValueError("Truncated package entry")
                    left-=len(data);h.update(data);out.write(data)
                if src.read(1):raise ValueError("Invalid expanded file size")
            if h.hexdigest()!=entry['sha256']:raise ValueError("Package checksum mismatch: "+p)
            if target.suffix=='.png':
                with target.open('rb') as f:
                    header=f.read(24)
                    if len(header)!=24 or header[:8]!=b'\x89PNG\r\n\x1a\n' or header[12:16]!=b'IHDR':raise ValueError("Invalid PNG in package")
                    w,h=struct.unpack('>II',header[16:24])
                    if not 0<w*h<=32_000_000:raise ValueError("PNG exceeds package image limit")
                with Image.open(target) as im:
                    if im.format!='PNG' or im.width*im.height>32_000_000:raise ValueError('PNG exceeds package image limit')
                    im.verify()
            elif target.suffix=='.json':read_json(stage,p)
            elif target.suffix in ('.mp4','.webm') and not video_header(target):raise ValueError('Invalid video in package')
        if set(dependencies(stage,project))!=names:raise ValueError("Package contains unrelated or incomplete assets")
        # Check all collisions before publishing anything. Exact duplicates are reused.
        new=[]
        for p in sorted(names-{project}):
            target=root/p
            if target.parent.is_symlink():raise ValueError("Invalid destination directory")
            if target.exists() or target.is_symlink():
                if target.is_symlink() or not target.is_file() or not same_asset(root,stage,p):
                    raise ValueError("Existing asset differs; no files imported: "+p)
            else:new.append(p)
        doc=read_json(stage,project);title=re.sub(r'[^a-zA-Z0-9_-]','_',str(doc.get('name','Imported'))).strip('_')[:36] or 'Imported'
        destination='Projects/'+str(time.time_ns())+'_'+title+'.json'
        if (root/'Projects').is_symlink():raise ValueError("Invalid project directory")
        added=[]
        try:
            for p in new:
                os.link(stage/p,root/p);added.append(root/p)
            os.link(stage/project,root/destination);added.append(root/destination)
        except OSError:
            for p in reversed(added):p.unlink(missing_ok=True)
            raise
        return {'project':destination,'assets':len(names)-1,'added':len(new),'reused':len(names)-1-len(new)}
