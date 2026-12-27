"""Convert a Neo Adobe puppet's PSD into reusable Director artwork.

This is a separate browser animation representation, never Adobe motion.
"""
import hashlib
import io
import json
import re
import math
import zipfile
import tempfile
from pathlib import Path

from PIL import Image, ImageChops
import fit_layers
import face_slots
import native_walk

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

LIMBS=('right leg','left leg','right arm','left arm')

def motion_pack(template):
    """Separate original pixels at authored pivots; unsupported rigs stay still."""
    artwork,records,_=face_slots._records(template)
    resting_records=[r for r in records if fit_layers.layer_key(r['name']) not in face_slots.SLOTS]
    rest=fit_layers.neutral_canvas(artwork,resting_records)
    bounds=rest.getchannel('A').getbbox()
    if not bounds:return None
    left,top,right,bottom=bounds
    with zipfile.ZipFile(io.BytesIO(template)) as z:
        rope=next(n for n in z.namelist() if n.endswith('/projectdata.rope'))
        owners=native_walk.active_puppets(z.read(rope))
    def joints(name,rect):
        matches=[body for path,body in owners if path.casefold().endswith('/body parts/'+name)]
        if len(matches)!=1:return None
        block=matches[0].split('_tTaggedLocations = {',1)
        if len(block)!=2:return None
        loc=block[1].split('_tTaggedPSLG',1)[0]
        t,l,b,r=rect
        def point(key):
            token='__user_origin' if key=='__user_origin' else r'\["'+re.escape(key)+r'"\]'
            m=re.search(token+r'\s*=\s*\{\s*([-+0-9.eE]+),\s*([-+0-9.eE]+),',loc)
            if not m:return None
            x=(l+r)/2+float(m[1])-left;y=(t+b)/2+float(m[2])-top
            return [x,y] if math.isfinite(x+y) and l-left-2<=x<=r-left+2 and t-top-2<=y<=b-top+2 else None
        pivot=point('__user_origin')
        if not pivot:return None
        return {'pivot':pivot,'joint':point('Neo Knee' if name.endswith('leg') else 'Neo Elbow'),
                'end':point('Neo Ankle' if name.endswith('leg') else 'Neo Wrist')}
    visible=[]
    for r in resting_records:
        t,l,b,rr=r['bounds']
        if b<=t or rr<=l or r['record'][18+6*len(r['channels'])+10]&2:continue
        visible.append(r)
    parts=[];static=[]
    def flush():
        if not static:return
        im=fit_layers.neutral_canvas(artwork,static).crop(bounds)
        box=im.getchannel('A').getbbox()
        if box:parts.append(({'name':'static','at':list(box[:2])},im.crop(box)))
        static.clear()
    for r in visible:
        name=fit_layers.layer_key(r['name'])
        if name not in LIMBS or sum(fit_layers.layer_key(v['name'])==name for v in visible)!=1:
            static.append(r);continue
        j=joints(name,r['bounds'])
        if not j:static.append(r);continue
        t,l,b,rr=r['bounds'];im=fit_layers.rgba(r)
        box=im.getchannel('A').getbbox()
        if not box:continue
        x=l-left+box[0];y=t-top+box[1]
        if x<0 or y<0 or x+box[2]-box[0]>right-left or y+box[3]-box[1]>bottom-top:
            static.append(r);continue
        flush()
        parts.append(({'name':name,'at':[x,y],**j},im.crop(box)))
    flush()
    available={p['name']:p for p,_ in parts if p['name'] in LIMBS}
    if not available:return None
    # Stack cropped sprites in a shelf atlas in original compositing order.
    width=max(im.width for _,im in parts);height=sum(im.height for _,im in parts)
    if width*height>16_000_000:return None
    # Verify all original pixels survive layer separation, including overlap order.
    rebuilt=Image.new('RGBA',(right-left,bottom-top))
    for meta,im in parts:rebuilt.alpha_composite(im,tuple(meta['at']))
    if any(hi>1 for _,hi in ImageChops.difference(rebuilt,rest.crop(bounds)).getextrema()):
        return None
    atlas=Image.new('RGBA',(width,height));at=0
    for meta,im in parts:
        atlas.paste(im,(0,at));meta['source']=[0,at,im.width,im.height];at+=im.height
    actions=['idle']
    for side in ('left','right'):
        if side+' arm' in available:actions.append('wave-'+side)
    if all(name in available and available[name]['joint'] and available[name]['end']
           for name in ('left leg','right leg')):actions.append('walk')
    if len(actions)==1:return None
    return png(atlas),{'parts':[m for m,_ in parts],'actions':actions}

def import_puppet(template,name,assets):
    # Content address prevents duplicated imports and never overwrites projects.
    key=hashlib.sha256(b"neo-director-v2\0"+template).hexdigest()[:32]
    stem='Rig_'+key
    assets=Path(assets);assets.mkdir(parents=True,exist_ok=True)
    manifest=assets/(stem+'.json')
    if manifest.is_file():
        obj=json.loads(manifest.read_bytes())
        if (obj.get('id')==key and obj.get('version')==2
            and obj.get('image')=='Assets/'+stem+'.png'
            and obj.get('atlas')=='Assets/RigFace_'+key+'.png'
            and all((assets/Path(obj[k]).name).is_file() for k in ('image','atlas'))
            and (not obj.get('motion') or (obj['motion'].get('atlas')=='Assets/RigMotion_'+key+'.png' and (assets/('RigMotion_'+key+'.png')).is_file()))):
            return obj
        raise ValueError('Existing Director asset is incomplete')
    rest,atlas,info=pack(template)
    info.update(name=(re.sub(r'[\x00-\x1f]+','',name).strip()[:80] or 'Imported puppet'),
                id=key,version=2, image='Assets/'+stem+'.png',
                atlas='Assets/RigFace_'+key+'.png',manifest='Assets/'+stem+'.json')
    try:motion=motion_pack(template)
    except (ValueError,OSError,IndexError,StopIteration,OverflowError):motion=None
    if motion:
        motion_png,detail=motion
        if len(motion_png)<=25_000_000:
            info['motion']={**detail,'atlas':'Assets/RigMotion_'+key+'.png'}
    if not info.get('motion'):info['motion_note']='No verified movement layers; resting artwork is available.'
    if max(len(rest),len(atlas))>25_000_000:raise ValueError('Director asset exceeds image limit')
    # Publish manifest last. Temporary writes are atomic and original
    # Adobe file is never stored over or modified.
    targets=[(assets/Path(info['image']).name,rest),(assets/Path(info['atlas']).name,atlas),
             (manifest,json.dumps(info).encode())]
    if info.get('motion'):targets.insert(-1,(assets/('RigMotion_'+key+'.png'),motion_png))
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
