"""Read-only Neo rig preflight. Pixel checks are not a simulation of Adobe."""
import hashlib
import io
import math
import re
import struct
import zipfile
from collections import defaultdict
from PIL import Image, ImageChops, ImageFilter
import fit_layers
import native_walk
import puppet_export
import director_puppets
import rig_geometry

BODY=('face background','torso','right arm','left arm','right leg','left leg')
FACE=tuple(native_walk.FACE_LAYERS)+('left eyeball','right eyeball')

def issue(result,level,code,message):
    result['issues'].append({'severity':level,'code':code,'message':message})

def finish(result):
    counts={k:sum(i['severity']==k for i in result['issues']) for k in ('error','warning','info')}
    result.update(counts=counts,blocking=bool(counts['error']),
                  status='blocked' if counts['error'] else 'review' if counts['warning'] else 'structurally-ready')
    return result

def _mask_overlap(a,b,radius=0):
    """Count solid overlap in a small intersection; optionally dilate one mask."""
    (at,al,ab,ar),am=a
    (bt,bl,bb,br),bm=b
    if radius:
        # Crop only a narrow region of the first mask around the second.
        l,t,r,bot=max(al,bl-radius),max(at,bt-radius),min(ar,br+radius),min(ab,bb+radius)
        if r<=l or bot<=t:return 0
        padded=Image.new('L',(r-l+2*radius,bot-t+2*radius))
        padded.paste(am.crop((l-al,t-at,r-al,bot-at)),(radius,radius))
        am=padded.filter(ImageFilter.MaxFilter(radius*2+1))
        al,at,ar,ab=l-radius,t-radius,r+radius,bot+radius
    l,t,r,bot=max(al,bl),max(at,bt),min(ar,br),min(ab,bb)
    if r<=l or bot<=t:return 0
    return ImageChops.multiply(am.crop((l-al,t-at,r-al,bot-at)),
                               bm.crop((l-bl,t-bt,r-bl,bot-bt))).histogram()[255]

def _near(mask,x,y,radius=4):
    (t,l,b,r),im=mask
    x,y=round(x-l),round(y-t)
    l,t=max(0,x-radius),max(0,y-radius)
    r,b=min(im.width,x+radius+1),min(im.height,y+radius+1)
    return r>l and b>t and im.crop((l,t,r,b)).getbbox() is not None

def _psd(artwork):
    header,_,_,records,_,_=fit_layers.parse(artwork)
    height,width=struct.unpack('>II',header[14:22])
    if not 0<width*height<=16_000_000:raise ValueError('Canvas exceeds supported Neo preflight dimensions')
    result={'kind':'psd','canvas':[width,height],'issues':[],'layers':{},'seams':{},'joints':{},
            'note':'Read-only pixel and structural checks. Adobe movement and visual quality are not verified.'}
    found=defaultdict(list)
    for rec in records:
        t,l,b,r=rec['bounds']
        if b>t and r>l:found[fit_layers.layer_key(rec['name'])].append(rec)
    masks={};digests={}
    for name in (*BODY,*FACE):
        candidates=found.get(name,[])
        if not candidates:
            result['layers'][name]={'state':'missing'};continue
        if len(candidates)!=1:
            result['layers'][name]={'state':'ambiguous','count':len(candidates)};continue
        rec=candidates[0];t,l,b,r=rec['bounds']
        hidden=bool(rec['record'][18+6*len(rec['channels'])+10]&2)
        info={'bounds':list(rec['bounds']),'hidden':hidden}
        result['layers'][name]=info
        if not (0<=t<b<=height and 0<=l<r<=width):
            info['state']='unverified';issue(result,'warning','outside-canvas',name+' extends outside the PSD canvas');continue
        try:
            im=fit_layers.rgba(rec)
            mask=im.getchannel('A').point(lambda a:255 if a>=96 else 0)
            state='present' if mask.getbbox() else 'empty' if not im.getchannel('A').getbbox() else 'faint'
            info.update(state=state,solid_pixels=mask.histogram()[255])
            if state=='present':masks[name]=(rec['bounds'],mask)
            if name in FACE and state=='present':
                # Ignore invisible RGB; compare the visible shape, not the layer name.
                normalized=Image.alpha_composite(Image.new('RGBA',im.size),im)
                digests[name]=(im.size,hashlib.sha256(normalized.tobytes()).hexdigest())
        except (ValueError,OSError,KeyError,IndexError):
            info['state']='unverified'
    layers=result['layers']
    unique_body=all(layers[n]['state']!='ambiguous' for n in BODY)
    if not unique_body:issue(result,'info','multiple-view-layers','Duplicate body-layer names may belong to separate view groups; per-view seam and pivot checks are not conclusive.')
    for n in BODY:
        if layers[n]['state'] in ('missing','empty','faint','unverified'):
            issue(result,'warning','body-artwork',n+': '+layers[n]['state']+'; verify the layer or use the intended view rig.')
        elif layers[n].get('hidden'):issue(result,'warning','body-hidden',n+' is hidden in the PSD.')
    for n in ('left eyeball','right eyeball'):
        if layers[n]['state']=='missing':
            issue(result,'info','eye-baked',n+' is not separate; it may be baked into Face Background. Visually check the eye.')
        elif layers[n]['state']!='present':
            issue(result,'warning','eye-artwork',n+': '+layers[n]['state']+'; verify the resting eye artwork.')
    for n in ('left blink','right blink','neutral'):
        if layers[n]['state']!='present':issue(result,'warning','face-slot',n+': '+layers[n]['state']+'; facial animation may not work.')
    missing=[n for n in native_walk.FACE_LAYERS if n not in ('neutral','left blink','right blink') and layers[n]['state']!='present']
    if missing:issue(result,'warning','viseme-slots','Missing, empty or unverified visemes: '+', '.join(missing)+'.')
    duplicate=[n for n in digests if n!='neutral' and n in native_walk.FACE_LAYERS and n not in ('left blink','right blink') and digests[n]==digests.get('neutral')]
    if duplicate:issue(result,'warning','neutral-duplicates','Visemes have exactly the same visible pixels as Neutral: '+', '.join(duplicate)+'.')
    for side in ('left','right'):
        if digests.get(side+' eyeball') is not None and digests.get(side+' eyeball')==digests.get(side+' blink'):
            issue(result,'warning','blink-duplicate',side+' blink matches the separate eyeball pixels exactly.')
    if unique_body and 'torso' in masks:
        for n in BODY:
            if n=='torso' or n not in masks:continue
            area=_mask_overlap(masks[n],masks['torso'])
            ratio=area/max(1,layers[n]['solid_pixels'])
            near=area>0 or _mask_overlap(masks[n],masks['torso'],4)>0
            result['seams'][n]={'solid_overlap_pixels':area,'overlap_fraction':round(ratio,4),'within_four_pixels':near}
            if not area:
                issue(result,'warning','seam-overlap',n+' has no solid overlap with torso'+(' (within 4 px)' if near else ' (no contact within 4 px)')+'. Check for separation during movement.')
            elif n.endswith('arm') and ratio>.45:
                issue(result,'warning','shoulder-overlap',n+' has large torso overlap ('+str(round(ratio*100))+'% of solid arm pixels). Review duplicate shoulder artwork.')
    # A raw Neo layout needs some visible body artwork. Unsupported encoded
    # external PSD channels remain unverified rather than falsely declared empty.
    if all(layers[n]['state']=='empty' for n in BODY):
        issue(result,'error','blank-body','All six expected body artwork layers are fully transparent.')
    return result,masks

def inspect_psd(data):
    result,_=_psd(data)
    return finish(result)

def _native_points(data,result,masks):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        ropes=[n for n in z.namelist() if n.endswith('/projectdata.rope')]
        if len(ropes)!=1:return
        owners=native_walk.active_puppets(z.read(ropes[0]))
    for name in ('left arm','right arm','left leg','right leg'):
        if name not in masks:continue
        matches=[text for path,text in owners if path.casefold().endswith('/body parts/'+name)]
        if len(matches)!=1:continue
        text=matches[0].split('_tTaggedLocations = {',1)
        if len(text)!=2:continue
        text=text[1].split('_tTaggedPSLG',1)[0]
        cx,cy=rig_geometry.center(masks[name][0])
        keys=('__user_origin','Neo Knee','Neo Ankle') if name.endswith('leg') else ('__user_origin','Neo Elbow','Neo Wrist')
        found={}
        for key in keys:
            pattern=r'\["'+re.escape(key)+r'"\]'
            match=re.search(pattern+r'\s*=\s*\{\s*('+rig_geometry.NUM+r'),\s*('+rig_geometry.NUM+r'),',text)
            if not match:continue
            x,y=cx+float(match[1]),cy+float(match[2])
            if not math.isfinite(x+y):continue
            near=bool(_near(masks[name],x,y))
            found[key]={'xy':[round(x,2),round(y,2)],'near_limb_alpha':near}
            if not near:issue(result,'warning','joint-alpha',name+' '+key.replace('__user_origin','origin')+' is not near solid limb pixels (PSD-coordinate estimate).')
            if key=='__user_origin' and 'torso' in masks:
                contact=bool(_near(masks['torso'],x,y))
                found[key]['near_torso_alpha']=contact
                if not contact:issue(result,'warning','attachment-alpha',name+' origin is not near solid torso pixels; review the attachment in Adobe.')
        if found:result['joints'][name]=found
        if '__user_origin' not in found:issue(result,'info','automatic-origin',name+' has no verified explicit origin; automatic/native placement may differ.')

def _native_joint_tags(data,result,walk_behavior=False):
    """Flag limbs/eyes with no Adobe joint tags: they import as unrigged
    artwork in Character Animator (no elbow/knee bend, no walk), which
    pixel/seam checks alone do not catch. A puppet with no Walk
    behaviour and no Walk tags at all is an intentional front/idle
    view (walking lives on the side profiles): report that as info,
    not a warning, when Dragger handles and sticks are present."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            ropes=[n for n in z.namelist() if n.endswith('/projectdata.rope')]
            if len(ropes)!=1:return
            owners=native_walk.active_puppets(z.read(ropes[0]))
    except (ValueError,OSError,zipfile.BadZipFile):
        return
    # Shoulder/Hip/Waist/Neck Walk tags are Body-owned (duplicating them
    # on limb origins makes Ch report them unused); limbs carry the rest.
    expected={
        'left arm':('LeftElbow','LeftWrist'),
        'right arm':('RightElbow','RightWrist'),
        'left leg':('LeftKnee','LeftAnkle','LeftHeel','LeftToe'),
        'right leg':('RightKnee','RightAnkle','RightHeel','RightToe'),
    }
    front_idle=(not walk_behavior
                and not any('Adobe.Walk' in t for _,t in owners))
    if not front_idle:
        body=[t for path,t in owners if path.casefold().endswith('/body')]
        if len(body)==1:
            missing=[t for t in ('LeftShoulder','RightShoulder','LeftHip',
                     'RightHip','Waist','Neck')
                     if 'Adobe.Walk.'+t not in body[0]]
            if missing:
                issue(result,'warning','joint-tags','body missing Adobe Walk tags: '+', '.join(missing)+'. Walk needs Body-owned shoulder/hip/waist/neck handles.')
        counts={}
        for _,t in owners:
            for tag in re.findall(r'\["(Adobe\.Walk\.[^"]+)"\]',t):
                counts[tag]=counts.get(tag,0)+1
        dup=sorted(t for t,c in counts.items() if c>1)
        if dup:
            issue(result,'warning','duplicate-walk-tags','Duplicate Walk tags (Ch reports the extra handles unused): '+', '.join(dup))
    for name,tags in expected.items():
        matches=[t for path,t in owners if path.casefold().endswith('/body parts/'+name)]
        if len(matches)!=1:continue
        missing=[t for t in tags if 'Adobe.Walk.'+t not in matches[0]]
        if missing and front_idle:
            if 'Adobe.Dragger.Draggable' in matches[0] and 'Stick' in matches[0]:
                issue(result,'info','front-idle-rig',name+' has Dragger/stick handles and no Walk tags (front idle/talk view; walking uses a side profile).')
            else:
                issue(result,'warning','joint-tags',name+' has no Walk tags and no Dragger/stick handles; it imports as unrigged artwork.')
        elif missing:
            issue(result,'warning','joint-tags',name+' missing Adobe joint tags: '+', '.join(missing)+'. This limb will not bend/walk correctly in Character Animator; use the walk/jet rig export or tag handles in Adobe.')
    for side in ('Left','Right'):
        matches=[t for path,t in owners if path.casefold().endswith('/head parts/'+side.casefold()+' eye')]
        if len(matches)==1 and 'Adobe.Face.'+side+'Eye' not in matches[0]:
            issue(result,'warning','eye-tag',side.lower()+' eye missing Adobe.Face.'+side+'Eye tag; eye tracking/blink may not bind in Character Animator.')


def inspect_puppet(data,native=None):
    artwork=puppet_export.master_artwork(data)
    result,masks=_psd(artwork)
    result['kind']='puppet'
    if native is None:native=native_walk.inspect(data)
    result['native_walk']=bool(native['walk_behavior'])
    result['native_trigger_groups']=len(native.get('trigger_groups',[]))
    result['native_directional_body_views']=bool(native.get('two_body_views_detected'))
    if not native['walk_behavior']:issue(result,'info','native-walk','No native Adobe Walk behavior detected.')
    elif native['missing_leg_tags']:issue(result,'warning','native-walk-tags','Native Walk missing tags: '+', '.join(native['missing_leg_tags']))
    if native['walk_behavior'] and not native.get('two_body_views_detected'):
        issue(result,'info','single-view-walk','No complete left/right directional body group pair detected; single-view Walk may still work.')
    if native.get('unresolved_trigger_references'):
        issue(result,'warning','trigger-references','Unresolved native trigger references: '+', '.join(native['unresolved_trigger_references'])[:300])
    if not native.get('trigger_groups'):issue(result,'info','native-triggers','No native trigger groups detected. Director actions are independent.')
    _native_points(data,result,masks)
    _native_joint_tags(data,result,native['walk_behavior'])
    try:motion=director_puppets.motion_pack(data)
    except (ValueError,OSError,IndexError,StopIteration,OverflowError,struct.error):motion=None
    result['director_actions']=motion[1]['actions'][:] if motion else []
    if motion:
        for p in motion[1]['parts']:
            if p['name'].endswith('arm') and p.get('pivot') and p.get('joint') and p.get('end'):
                if math.dist(p['pivot'],p['joint'])>2 and math.dist(p['joint'],p['end'])>2:result['director_actions'].append('point-'+p['name'].split()[0])
    if 'walk' not in result['director_actions']:issue(result,'info','director-walk','Director walking is not verified for this rig; use an authored walk-ready view.')
    return finish(result)

def safe_puppet(data,native=None):
    try:return inspect_puppet(data,native)
    except (ValueError,OSError,IndexError,KeyError,RuntimeError,zipfile.BadZipFile,struct.error) as exc:
        result={'kind':'puppet','issues':[],'note':'The native format could not be fully inspected. Test in Adobe.'}
        issue(result,'warning','unsupported-preflight','Preflight could not fully inspect this rig: '+str(exc)[:200])
        return finish(result)

def summary(result,max_issues=12):
    ordered=sorted(result['issues'],key=lambda x:('error','warning','info').index(x['severity']))
    return {k:result[k] for k in ('kind','status','counts','blocking','note')}|{'issues':ordered[:max_issues],
            'director_actions':result.get('director_actions',[]),'more':max(0,len(result['issues'])-max_issues)}
