"""Reference-informed, single-body native rig authoring on Neo artwork.

Only the supported Neo hierarchy is accepted. Jet's artwork, IDs and
authored positions are not reused. Leg landmarks are estimates on the
actual fitted alpha masks, not a reflection of the opposite leg.
"""
import re
import uuid
import rig_geometry as rg

def point(x,y):
    return (float(x),float(y))

def handle(name,tags):
    return ('\t\t\tHandle{\n\t\t\t\t_aChildren = {\n\t\t\t\t},\n'
            '\t\t\t\t_bUserEditable = true,\n\t\t\t\t_locationTag = LocationTag{\n'
            '\t\t\t\t\tbindingId_ = false,\n\t\t\t\t\tname_ = "'+name+'",\n\t\t\t\t},\n'
            '\t\t\t\t_manualProperties = "",\n\t\t\t\t_sName = "",\n\t\t\t\t_tTags = {\n'
            +''.join('\t\t\t\t\t["Adobe.'+t+'"] = false,\n' for t in tags)
            +'\t\t\t\t},\n\t\t\t},\n')

def loc(name,p):
    return '\t\t["'+name+'"] = {\n\t\t\t'+rg.fmt(p[0])+',\n\t\t\t'+rg.fmt(p[1])+',\n\t\t},\n'

def interpolate(a,b,k):
    return tuple(x+(y-x)*k for x,y in zip(a,b))

def landmarks(rec,side,torso):
    import fit_layers
    alpha=fit_layers.rgba(rec).getchannel('A')
    w,h=alpha.size
    if w<20 or h<30:raise ValueError('Leg artwork is too small')
    def sample(frac,across=.5):
        target=round((h-1)*frac)
        for off in range(max(1,round(h*.045))):
            for y in set((target-off,target+off)):
                if y<0 or y>=h:continue
                xs=[x for x in range(w) if alpha.getpixel((x,y))>=128]
                if len(xs)>=max(3,w*.025):
                    x=xs[round((len(xs)-1)*across)]
                    return point(x-w/2,y-h/2)
        raise ValueError('Leg landmark does not have opaque artwork: '+side)
    # Feet in the baseline are front-facing and splay outward; use the
    # opaque shoe row to locate the two contact points independently.
    # Attachment must occupy real shared opaque artwork, not an empty
    # region or a point below the jacket. Use smooth-seams where needed.
    t,l,b,r=rec['bounds'];tt,tl,tb,tr=torso['bounds']
    ta=fit_layers.rgba(torso).getchannel('A')
    shared=[]
    for y in range(max(t,tt),min(b,tb,t+max(1,round(h*.2)))):
        for x in range(max(l,tl),min(r,tr)):
            if alpha.getpixel((x-l,y-t))>=128 and ta.getpixel((x-tl,y-tt))>=128:
                shared.append((x-l,y-t))
    if not shared:raise ValueError(side+' hip has no torso overlap. Use smooth seams and separately layered legs.')
    mx=sum(x for x,y in shared)/len(shared);my=sum(y for x,y in shared)/len(shared)
    x,y=min(shared,key=lambda p:(p[0]-mx)**2+(p[1]-my)**2)
    hip=point(x-w/2,y-h/2)
    knee=sample(.45);ankle=sample(.77)
    heel=sample(.91,.75 if side=='Right' else .25)
    toe=sample(.91,.15 if side=='Right' else .85)
    if abs(heel[0]-toe[0])<w*.05:raise ValueError('Shoe too narrow for heel/toe contacts')
    return {'Hip':hip,'Knee':knee,'Ankle':ankle,'Heel':heel,'Toe':toe}

def new_leg(text,side,points):
    # Keep original skin binding and GUID. Replace only the mesh handles.
    if not text.endswith('\n}\n'):raise ValueError('Unsupported leg object')
    a=text.index('\n\t_origin = ');b=text.index('\n\t_originalTracking = ',a)
    names={k:'Neo '+k for k in ('Knee','Ankle','Heel','Toe')}
    children=''.join(handle(names[k],['Walk.'+side+k]+(['Dragger.Draggable'] if k=='Ankle' else [])) for k in names)
    vectors={}
    for name,first,last in [('Neo Thigh Stick','Hip','Knee'),('Neo Shin Stick','Knee','Ankle'),('Neo Foot Stick','Heel','Toe')]:
        p,q=points[first],points[last]
        center=interpolate(p,q,.5);start,end=interpolate(p,q,.02),interpolate(p,q,.98)
        vectors[name]=(center,rg.subtract(start,center),rg.subtract(end,center))
        children+=handle(name,[])
    origin='\n\t_origin = Handle{\n\t\t_aChildren = {\n'+children+'\t\t},\n\t\t_bUserEditable = true,\n\t\t_locationTag = LocationTag{\n\t\t\tbindingId_ = false,\n\t\t\tname_ = "__user_origin",\n\t\t},\n\t\t_manualProperties = "",\n\t\t_sName = "'+side+' Leg",\n\t\t_tTags = {\n\t\t},\n\t},'
    text=text[:a]+origin+text[b:]
    locs=loc('__user_origin',points['Hip'])+loc('origin',(0,0))
    locs+=''.join(loc(names[k],points[k]) for k in names)
    locs+=''.join(loc(name,values[0]) for name,values in vectors.items())
    pslg=''
    for name,(_,start,end) in vectors.items():
        pslg+='\t\t["'+name+'"] = PSLG{\n\t\t\t_aPositions = {\n'
        for p in (start,end):pslg+='\t\t\t\t{\n\t\t\t\t\t'+rg.fmt(p[0])+',\n\t\t\t\t\t'+rg.fmt(p[1])+',\n\t\t\t\t},\n'
        pslg+='\t\t\t},\n\t\t},\n'
    return text[:text.index('\n\t_tTaggedLocations = ')]+'\n\t_tTaggedLocations = {\n'+locs+'\t},\n\t_tTaggedPSLG = {\n'+pslg+'\t},\n}\n'

def user_origin(text):
    m=re.search(r'(?m)^\t\t__user_origin = \{\n\s*('+rg.NUM+r'),\n\s*('+rg.NUM+r'),',text)
    if not m:raise ValueError('Expected existing arm origin')
    return point(*m.groups())

def add_body_handles(text,points,walk=True):
    marker='\t_origin = Handle{\n\t\t_aChildren = {\n\t\t},'
    if text.count(marker)!=1:raise ValueError('Unsupported custom body handles')
    # Front view (walk=False) keeps the same body handles for idle/drag
    # but with no Adobe.Walk tags: walking belongs to side profiles.
    content=''.join(handle('Neo '+k,['Walk.'+k] if walk else []) for k in points)
    text=text.replace(marker,'\t_origin = Handle{\n\t\t_aChildren = {\n'+content+'\t\t},',1)
    return text.replace('\t_tTaggedLocations = {\n','\t_tTaggedLocations = {\n'+''.join(loc('Neo '+k,p) for k,p in points.items()),1)

EMPTY_COLLECTION='\t_oTriggerCollection = TriggerCollection{\n\t},'
def blink_collection(root):
    if root.count(EMPTY_COLLECTION)!=1:raise ValueError('Existing trigger groups need manual review')
    entries=''
    for id,name,key in [('Tr1-Open','Open eyes','N'),('Tr2-Blink','Closed eyes','B')]:
        entries+=f'''								{{
									id = "{id}",
									v = Trigger{{
										_nMidiChannel = false,
										_nMidiNote = false,
										_sTriggerGuid = "{uuid.uuid4()}",
										_sUiName = "{name}",
										_triggerKey = "{key}",
										_triggerLatch = 2,
									}},
								}},
'''
    group='''\t_oTriggerCollection = TriggerCollection{
		_idaTriggerGroups = IDArray_001{
			_aIDArray = {
				{
					id = "Tg1-Neo Eyes",
					v = TriggerGroup{
						_bAllowMultipleLatches = false,
						_defaultTriggerID = "Tr1-Open",
						_idaTriggers = IDArray_001{
							_aIDArray = {
'''+entries+'''							},
							_lastID = 2,
							_sPrefix = "Tr",
						},
						_priority = "MostRecent",
						_sUiName = "Neo Eyes",
					},
				},
			},
			_lastID = 1,
			_sPrefix = "Tg",
		},
	},'''
    return root.replace(EMPTY_COLLECTION,group,1)

def blink_binding(text,side,add_eye_tag=True):
    def update(m):
        chunk=m[0]
        if not re.search(r'_ppath = PPath\{\s*p = "[^"]+/'+side+r' Blink"',chunk):return chunk
        needle='\t\t\t\t\t_tTriggers = {\n\t\t\t\t\t},'
        if chunk.count(needle)!=1:raise ValueError('Existing blink triggers need review')
        return chunk.replace(needle,'\t\t\t\t\t_tTriggers = {\n\t\t\t\t\t\t["Tg1-Neo Eyes/Tr2-Blink"] = true,\n\t\t\t\t\t},',1)
    updated=re.sub(r'(?ms)^\t{4}v = SkinBinding\{\n.*?^\t{4}\},',update,text)
    if updated==text:raise ValueError('Missing '+side+' Blink binding')
    # The master right eye lacks the eye origin tag; add it without changing
    # its coordinates or existing blink binding.
    if add_eye_tag and 'Adobe.Face.'+side+'Eye"' not in updated:
        a=updated.index('\n\t_origin = ');b=updated.index('\n\t_originalTracking = ',a)
        part=updated[a:b].replace('\t\t_tTags = {\n','\t\t_tTags = {\n\t\t\t["Adobe.Face.'+side+'Eye"] = false,\n',1)
        updated=updated[:a]+part+updated[b:]
    return updated

def author(old,owner,records,boxes,walk_template,empty_behaviors,report):
    body=owner+' Parts/Body'
    if body not in old or 'torso' not in boxes:raise ValueError('Missing native body/torso')
    # Walk is added to the ROOT puppet by walk_upgrade.add_root_walk;
    # the nested character group keeps its (empty) behaviour list.
    updated={}
    body_center=rg.center(boxes['body'])
    body_points={}
    for side in ('Left','Right'):
        leg=body+' Parts/'+side+' Leg';arm=body+' Parts/'+side+' Arm'
        if leg not in old or arm not in old:raise ValueError('Missing native '+side+' limbs')
        k=side.lower()+' leg';p=landmarks(records[k],side,records['torso'])
        updated[leg]=new_leg(old[leg],side,p)
        shift=rg.subtract(rg.center(boxes[k]),body_center)
        body_points[side+'Hip']=tuple(a+b for a,b in zip(p['Hip'],shift))
        shift=rg.subtract(rg.center(boxes[side.lower()+' arm']),body_center)
        body_points[side+'Shoulder']=tuple(a+b for a,b in zip(user_origin(old[arm]),shift))
        # Move shoulder tag ownership only. Keep arm origin, draggables,
        # sticks, attachments and rest matrices identical to normal export.
        line='\t\t\t["Adobe.Walk.'+side+'Shoulder"] = false,\n'
        if old[arm].count(line)!=1:raise ValueError('Expected native shoulder tag')
        updated[arm]=old[arm].replace(line,'',1)
        report('[Jet rig]',side,'leg estimated alpha landmarks',p)
    t,l,b,r=boxes['torso']
    body_points['Waist']=rg.subtract(((l+r)/2,t+(b-t)*.8),body_center)
    body_points['Neck']=rg.subtract(((l+r)/2,t+(b-t)*.03),body_center)
    updated[body]=add_body_handles(old[body],body_points)
    # Existing waist tag belongs to the separate dependent torso; relocate
    # to the body as in the reference, without shifting the torso binding.
    torso=[p for p in old if p.endswith('/Torso')]
    if len(torso)!=1:raise ValueError('Expected one dependent torso')
    updated[torso[0]]=old[torso[0]].replace('\t\t\t["Adobe.Walk.Waist"] = false,\n','',1)
    roots=[p for p,t in old.items() if '_isRootInPuppetFile = true' in t]
    if len(roots)!=1:raise ValueError('Expected a unique native root')
    import fit_layers
    if all(side+' blink' in records and fit_layers.rgba(records[side+' blink']).getchannel('A').getbbox()
           for side in ('left','right')):
        updated[roots[0]]=blink_collection(old[roots[0]])
        for side in ('Left','Right'):
            path=owner+' Parts/Head Parts/'+side+' Eye'
            if path not in old:raise ValueError('Missing native eye')
            updated[path]=blink_binding(old[path],side)
        report('[Jet rig] B closes eyes, N opens eyes')
    else:
        report('[Jet rig] Eye triggers skipped: both blink layers need visible artwork')
    report('[Jet rig] Body-owned shoulders, hips, waist and neck')
    return updated
