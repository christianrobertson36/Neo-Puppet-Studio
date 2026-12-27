"""Opt-in native single-front-view Walk experiment for the Neo rig family.

Uses the existing left-leg rig as a geometric reference for the unrigged
right leg; no reference-puppet artwork or identifiers are imported.
"""
import copy
import gzip
import io
import re
import zipfile

import fit_layers
import native_walk
import puppet_export
import rig_geometry as rg

EMPTY_BEHAVIORS = '\t_aBoundBehaviors = IDArray_001{\n\t\t_aIDArray = {\n\t\t},\n\t\t_lastID = 0,\n\t\t_sPrefix = "BB",\n\t},'
WALK = '''\t_aBoundBehaviors = IDArray_001{
		_aIDArray = {
			{
				id = "BB1",
				v = BoundBehavior{
					_bShowInTrackItemProperties = true,
					_behaviorPPath = PPath{
						p = "/$Behaviors/Adobe.Walk.js",
					},
					_sparseParams = {
						armSwing = {
							value = 0,
						},
						movementSpeed = {
							value = 75,
						},
						start = {
							value = 1,
						},
						strength = {
							value = 90,
						},
					},
					_uiName = "☃Adobe.Walk.js☃",
				},
			},
		},
		_lastID = 1,
		_sPrefix = "BB",
	},'''
DEFAULTS = dict(armAngle=0, armSwing=50, ease=0.2, elbowBend=45, facing=0,
    gaitStyle=3, hipSway=0, hipSwayRoundness=0, hipSwaySpeed=0, movementSpeed=0,
    phase=0, pinFeet=True, shoulderSway=0, shoulderSwayRoundness=0,
    shoulderSwaySpeed=0, snappiness=0, snappinessPhase=0, speed=100,
    start=0, strength=100, strengthReleaseThreshold=20, strideLength=100,
    toeBend=50, xPosition=0)

def section(text, start, end):
    a=text.index('\n\t'+start+' = ')
    b=text.index('\n\t'+end+' = ',a)
    return text[a:b]

def add_toe(text, side, rec):
    # Sample the actual opaque shoe near the sole, not the layer rectangle.
    alpha=fit_layers.rgba(rec).getchannel('A')
    w,h=alpha.size
    mask=alpha.point(lambda p:255 if p>=128 else 0)
    box=mask.getbbox()
    if not box:raise ValueError('Empty leg artwork')
    y0=max(box[1],box[3]-max(2,round(h*.055)))
    bottom=mask.crop((0,y0,w,box[3]))
    points=[(x,y+y0) for y in range(bottom.height) for x in range(w) if bottom.getpixel((x,y))]
    if not points:raise ValueError('No opaque shoe pixels')
    low=min(x for x,y in points);high=max(x for x,y in points)
    expected=low+(high-low)*(.78 if side=='Left' else .22)
    x,y=min(points,key=lambda p:abs(p[0]-expected)+abs(p[1]-(y0+bottom.height*.5)))
    handle='''			Handle{
				_aChildren = {
				},
				_bUserEditable = true,
				_locationTag = LocationTag{
					bindingId_ = false,
					name_ = "Neo Toe",
				},
				_manualProperties = "",
				_sName = "",
				_tTags = {
					["Adobe.Walk.%sToe"] = false,
				},
			},
''' % side
    marker='\t_origin = Handle{\n\t\t_aChildren = {\n'
    if text.count(marker)!=1 or '"Neo Toe"' in text:raise ValueError('Unsupported leg handle layout')
    text=text.replace(marker,marker+handle,1)
    loc='\t_tTaggedLocations = {\n'
    return text.replace(loc,loc+'\t\t["Neo Toe"] = {\n\t\t\t'+rg.fmt(x-w/2)+',\n\t\t\t'+rg.fmt(y-h/2)+',\n\t\t},\n',1)

def leg_pair(left,right,records,boxes):
    if 'Adobe.Walk.Right' in right or '_aChildren = {\n\t\t},' not in right:
        raise ValueError('Right leg already has custom handles; use normal export')
    if section(right,'_tTaggedLocations','_tTaggedPSLG').count(' = {')!=2 or not right.endswith('\t_tTaggedPSLG = {\n\t},\n}\n'):
        raise ValueError('Unsupported right-leg geometry')
    for tag in ('Hip','Knee','Ankle','Heel'):
        if left.count('Adobe.Walk.Left'+tag+'"')!=1:raise ValueError('Expected native left-leg '+tag)
    # Walk needs to lift the heel; remove its explicit fixed tag in this copy only.
    left=left.replace('\t\t\t\t\t["Adobe.HandleFixer.Fixed"] = false,\n','')
    right_origin=section(left,'_origin','_originalTracking').replace('Left Leg','Right Leg').replace('Adobe.Walk.Left','Adobe.Walk.Right')
    right=right.replace(section(right,'_origin','_originalTracking'),right_origin,1)
    sx=rg.width(boxes['right leg'])/rg.width(boxes['left leg'])
    sy=rg.height(boxes['right leg'])/rg.height(boxes['left leg'])
    # Coordinates and stick vectors are local to the layer's center.
    geometry=left[left.index('\n\t_tTaggedLocations = '):]
    geometry=rg.PAIR.sub(lambda m:m[1]+rg.fmt(-float(m[2])*sx)+',\n'+m[1]+rg.fmt(float(m[3])*sy)+',',geometry)
    right=right[:right.index('\n\t_tTaggedLocations = ')]+geometry
    return add_toe(left,'Left',records['left leg']),add_toe(right,'Right',records['right leg'])

def rewrite(rope, changes):
    mapping={};out=[]
    for header,mode,kind,digest,raw,compressed,original in rg.read_frames(rope):
        new=raw
        if mode==0:
            if kind==3:new=changes.get(digest,raw)
            elif kind==2:
                pos=0;parts=[]
                while pos<len(raw):
                    end=raw.index(b'\0',pos)+1
                    sha=raw[end:end+20]
                    if len(sha)!=20:raise ValueError('Truncated native tree')
                    parts.append(raw[pos:end]+mapping.get(sha,sha));pos=end+20
                new=b''.join(parts)
            elif kind==1:
                new=re.sub(rb'(?m)^(tree|parent) ([0-9a-f]{40})$',lambda m:m[1]+b' '+mapping.get(bytes.fromhex(m[2].decode()),bytes.fromhex(m[2].decode())).hex().encode(),raw)
            if new!=raw:
                new_id=rg.object_id(kind,new);mapping[digest]=new_id
                packed=gzip.compress(new,mtime=0) if compressed.startswith(b'\x1f\x8b') else new
                out.append(rg.frame(header,mode,kind,new_id+rg.number(len(new))+rg.number(len(packed))+packed))
            else:out.append(original)
        elif kind==1 and raw[-20:] in mapping:
            out.append(rg.frame(header,mode,kind,raw[:-20]+mapping[raw[-20:]]))
        else:out.append(original)
    result=b''.join(out)
    rg.read_frames(result)
    return result,mapping

def upgrade(template, report=lambda *args:None, jet_style=False):
    artwork=puppet_export.master_artwork(template)
    boxes,_,_=rg.geometries(artwork)
    records=fit_layers.pixel_layers(fit_layers.parse(artwork)[3])
    if not {'left leg','right leg'}.issubset(records) or not {'left leg','right leg'}.issubset(boxes):
        raise ValueError('Expected both Neo leg artwork layers')
    with zipfile.ZipFile(io.BytesIO(template)) as source:
        if source.testzip():raise ValueError('Damaged puppet')
        ropes=[n for n in source.namelist() if n.endswith('/projectdata.rope')]
        if len(ropes)!=1:raise ValueError('Expected one native object log')
        rope=source.read(ropes[0])
        old=dict(native_walk.active_puppets(rope))
        if any('p = "/$Behaviors/Adobe.Walk.js"' in t for t in old.values()):
            raise ValueError('Walk already present; export normally with this master')
        owners=[p for p in old if p+' Parts/Body Parts/Left Leg' in old and p+' Parts/Body Parts/Right Leg' in old]
        if len(owners)!=1:raise ValueError('Expected one supported Neo front-view body')
        owner=owners[0];lp=owner+' Parts/Body Parts/Left Leg';rp=owner+' Parts/Body Parts/Right Leg'
        if EMPTY_BEHAVIORS not in old[owner]:raise ValueError('Character group contains custom behaviors')
        if jet_style:
            import jet_rig
            updated=jet_rig.author(old,owner,records,boxes,WALK,EMPTY_BEHAVIORS,report)
        else:
            left,right=leg_pair(old[lp],old[rp],records,boxes)
            updated={owner:old[owner].replace(EMPTY_BEHAVIORS,WALK,1),lp:left,rp:right}
        changes={rg.object_id(3,old[p].encode()):t.encode() for p,t in updated.items()}
        new_rope,mapping=rewrite(rope,changes)
        active=dict(native_walk.active_puppets(new_rope))
        if active!={**old,**updated}:raise ValueError('Native object verification failed')
        if '_archive_info' not in source.namelist():raise ValueError('Missing native archive metadata')
        archive=source.read('_archive_info').decode()
        marker='\ttBehaviorDefaults = {\n'
        if archive.count(marker)!=1 or '["Adobe.Walk.js"]' in archive:raise ValueError('Unsupported behavior defaults')
        defaults='\t\t["Adobe.Walk.js"] = {\n'+''.join(f'\t\t\t{k} = {str(v).lower()},\n' for k,v in DEFAULTS.items())+'\t\t},\n'
        replaces={ropes[0]:new_rope,'_archive_info':archive.replace(marker,marker+defaults,1).encode()}
        for info in source.infolist():
            if '/refs/' in info.filename and info.file_size==41:
                try:sha=bytes.fromhex(source.read(info).strip().decode('ascii'))
                except (UnicodeError,ValueError):continue
                if sha in mapping:replaces[info.filename]=mapping[sha].hex().encode()+b'\n'
        out=io.BytesIO()
        with zipfile.ZipFile(out,'w') as dest:
            dest.comment=source.comment
            for info in source.infolist():dest.writestr(copy.copy(info),replaces.get(info.filename,source.read(info)))
    result=out.getvalue()
    if puppet_export.master_artwork(result)!=artwork:raise ValueError('Artwork verification failed')
    report('[walk] Native Walk added to character group; front view only; arrow-key start configured')
    if jet_style:report('[walk] Both legs independently estimated from artwork; see eye-trigger result above')
    else:report('[walk] Both leg rigs present; right leg mirrored from left, toe locations estimated from shoe alpha')
    report('[walk] Artwork unchanged; native motion requires Adobe testing')
    return result

def add_eye_triggers(template):
    """Add only B/N blink bindings to a supported existing native puppet.
    Never retarget, refit, modify behavior parameters or overwrite the input.
    """
    import jet_rig
    artwork = puppet_export.master_artwork(template)
    status = native_walk.face_artwork(artwork)
    missing = [k+' ('+status[k]+')' for k in ('left blink','right blink') if status[k]!='present']
    if missing:
        raise ValueError('Cannot add blink triggers: '+', '.join(missing)+'. Supply real closed-eye artwork first.')
    with zipfile.ZipFile(io.BytesIO(template)) as source:
        if source.testzip():raise ValueError('Damaged puppet')
        ropes=[n for n in source.namelist() if n.endswith('/projectdata.rope')]
        if len(ropes)!=1:raise ValueError('Expected one native object log')
        rope=source.read(ropes[0])
        old=dict(native_walk.active_puppets(rope))
        roots=[p for p,t in old.items() if '_isRootInPuppetFile = true' in t]
        if len(roots)!=1:raise ValueError('Expected one native root')
        structure=native_walk.authored_structure(old.items())
        if structure['trigger_groups'] or structure['unresolved_trigger_references']:
            raise ValueError('Existing triggers detected; no changes made')
        if not any('p = "/$Behaviors/Adobe.Triggers.js"' in t for t in old.values()):
            raise ValueError('Native Triggers behavior missing; add it in Adobe first')
        updated={roots[0]:jet_rig.blink_collection(old[roots[0]])}
        for side in ('Left','Right'):
            matches=[p for p in old if p.endswith('/Head Parts/'+side+' Eye')]
            if len(matches)!=1:raise ValueError('Expected one native '+side+' Eye')
            path=matches[0]
            updated[path]=jet_rig.blink_binding(old[path], side, add_eye_tag=False)
        changes={rg.object_id(3,old[p].encode()):t.encode() for p,t in updated.items()}
        new_rope,mapping=rewrite(rope,changes)
        active=dict(native_walk.active_puppets(new_rope))
        if active!={**old,**updated}:raise ValueError('Native object verification failed')
        refs=native_walk.authored_structure(active.items())
        triggers={t['key']:t for g in refs['trigger_groups'] for t in g['triggers']}
        if set(triggers)!={'B','N'} or len(triggers['B']['targets'])!=2 or refs['unresolved_trigger_references']:
            raise ValueError('Native trigger verification failed')
        return preserved_archive(source, ropes[0], new_rope, mapping)

def preserved_archive(source, rope_name, new_rope, mapping):
    """Replace only the native log and affected loose refs; verify all other bytes."""
    replaces={rope_name:new_rope}
    for info in source.infolist():
        if '/refs/' in info.filename and info.file_size==41:
            try:sha=bytes.fromhex(source.read(info).strip().decode('ascii'))
            except (UnicodeError,ValueError):continue
            if sha in mapping:replaces[info.filename]=mapping[sha].hex().encode()+b'\n'
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w') as dest:
        dest.comment=source.comment
        for info in source.infolist():
            dest.writestr(copy.copy(info),replaces.get(info.filename,source.read(info)))
    result=out.getvalue()
    with zipfile.ZipFile(io.BytesIO(result)) as dest:
        if dest.testzip() or any(source.read(n)!=dest.read(n) for n in source.namelist() if n not in replaces):
            raise ValueError('Archive preservation check failed')
    return result

# User-adjusted three-quarter reference; explicitly in-place, not a directional rig.
GENTLE_WALK = dict(armSwing='39', hipSway='34', movementSpeed='0', pinFeet='false',
                  shoulderSway='0', start='1', strength='74', strideLength='49', toeBend='0')
WALK_PARAMS_RE = re.compile(r'(_behaviorPPath = PPath\{\s*p = "/\$Behaviors/Adobe\.Walk\d*\.js",\s*\},\s*_sparseParams = \{\n)(.*?)(^\t{5}\},\n)', re.M|re.S)

def gentle_walk_params(text):
    matches=list(WALK_PARAMS_RE.finditer(text))
    if len(matches)!=1:raise ValueError('Expected one supported native Walk parameter block')
    m=matches[0]
    params=m[2]
    for key,value in GENTLE_WALK.items():
        pattern=re.compile(r'(^\t{6}'+re.escape(key)+r' = \{\n\t{7}value = )([-\d.]+|true|false)(,\n\t{6}\},\n)',re.M)
        if re.search(r'^\t{6}'+re.escape(key)+r' = ',params,re.M):
            params,n=pattern.subn(lambda m:m[1]+value+m[3],params)
            if n!=1:raise ValueError('Unsupported native Walk parameter: '+key)
        else:
            params+='\t'*6+key+' = {\n'+'\t'*7+'value = '+value+',\n'+'\t'*6+'},\n'
    return text[:m.start(2)]+params+text[m.end(2):]

def apply_gentle_walk(template):
    """Retune an existing Walk behavior, preserving all other native objects."""
    puppet_export.master_artwork(template)  # validate archive bounds and PSD
    with zipfile.ZipFile(io.BytesIO(template)) as source:
        if source.testzip():raise ValueError('Damaged puppet')
        ropes=[n for n in source.namelist() if n.endswith('/projectdata.rope')]
        if len(ropes)!=1:raise ValueError('Expected one native object log')
        rope=source.read(ropes[0])
        old=dict(native_walk.active_puppets(rope))
        owners=[p for p,t in old.items() if re.search(r'p = "/\$Behaviors/Adobe\.Walk\d*\.js"',t)]
        if len(owners)!=1:raise ValueError('Expected exactly one existing Walk behavior')
        owner=owners[0]
        updated=gentle_walk_params(old[owner])
        if updated==old[owner]:return template
        new_rope,mapping=rewrite(rope,{rg.object_id(3,old[owner].encode()):updated.encode()})
        if dict(native_walk.active_puppets(new_rope))!={**old,owner:updated}:raise ValueError('Native object verification failed')
        return preserved_archive(source,ropes[0],new_rope,mapping)
