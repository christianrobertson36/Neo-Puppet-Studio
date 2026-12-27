"""Convert a Neo Adobe puppet's PSD into reusable Director artwork.

This is a separate browser animation representation, never Adobe motion.
"""
import hashlib
import io
import json
import re
import tempfile
from pathlib import Path

from PIL import Image
import fit_layers
import face_slots

def png(image):
    out=io.BytesIO();image.save(out,format='PNG');return out.getvalue()

def pack(template):
    artwork,records,slots=face_slots._records(template)
    # Omit closed eyes and all alternative visemes from the resting image.
    resting=fit_layers.neutral_canvas(artwork,[r for r in records if fit_layers.layer_key(r['name']) not in face_slots.SLOTS])
    bounds=resting.getchannel('A').getbbox()
    if not bounds:raise ValueError('No resting character artwork')
    l,t,r,b=bounds
    rest=resting.crop(bounds)
    patches={}
    images=[]
    for name,(record,im) in slots.items():
        if not im.getchannel('A').getbbox():continue
        y,x,y2,x2=record['bounds']
        # Require the patch to lie inside the resting character canvas.
        if x<l or y<t or x2>r or y2>b:continue
        images.append((name,im,x-l,y-t))
    # Pack small facial patches without expanding to full-body frames.
    if images:
        cell_w=max(im.width for _,im,_,_ in images)
        cell_h=max(im.height for _,im,_,_ in images)
        cols=min(4,len(images));rows=(len(images)+cols-1)//cols
        if cell_w*cols*cell_h*rows>16_000_000:raise ValueError('Face atlas too large')
        atlas=Image.new('RGBA',(cell_w*cols,cell_h*rows))
        for i,(name,im,x,y) in enumerate(images):
            u=i%cols*cell_w;v=i//cols*cell_h
            atlas.paste(im,(u,v))
            patches[name]={'source':[u,v,im.width,im.height],'at':[x,y,im.width,im.height]}
    else:
        atlas=Image.new('RGBA',(1,1))
    return png(rest),png(atlas),{'width':rest.width,'height':rest.height,'patches':patches,'native_motion':False}

def import_puppet(template,name,assets):
    # Content address prevents duplicated imports and never overwrites projects.
    key=hashlib.sha256(template).hexdigest()[:32]
    stem='Rig_'+key
    assets=Path(assets);assets.mkdir(parents=True,exist_ok=True)
    manifest=assets/(stem+'.json')
    if manifest.is_file():
        obj=json.loads(manifest.read_bytes())
        if (obj.get('id')==key and obj.get('version')==1
            and obj.get('image')=='Assets/'+stem+'.png'
            and obj.get('atlas')=='Assets/RigFace_'+key+'.png'
            and all((assets/Path(obj[k]).name).is_file() for k in ('image','atlas'))):
            return obj
        raise ValueError('Existing Director asset is incomplete')
    rest,atlas,info=pack(template)
    info.update(name=(re.sub(r'[\x00-\x1f]+','',name).strip()[:80] or 'Imported puppet'),
                id=key,version=1, image='Assets/'+stem+'.png',
                atlas='Assets/RigFace_'+key+'.png',manifest='Assets/'+stem+'.json')
    if max(len(rest),len(atlas))>25_000_000:raise ValueError('Director asset exceeds image limit')
    # Publish manifest last. Temporary writes are atomic and original
    # Adobe file is never stored over or modified.
    targets=[(assets/Path(info['image']).name,rest),(assets/Path(info['atlas']).name,atlas),
             (manifest,json.dumps(info).encode())]
    if any(path.exists() for path,_ in targets):
        raise ValueError('Director asset already exists; no overwrite')
    created=[]
    try:
        for path,blob in targets:
            with tempfile.NamedTemporaryFile(dir=assets,delete=False) as temp:
                tmp=Path(temp.name)
                try:temp.write(blob)
                except Exception:
                    tmp.unlink(missing_ok=True)
                    raise
            try:
                # Atomic no-clobber publish, even if an external writer races.
                import os
                os.link(tmp,path)
                created.append(path)
            finally:tmp.unlink(missing_ok=True)
    except Exception:
        for path in reversed(created):path.unlink(missing_ok=True)
        raise
    return info
