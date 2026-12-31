"""Read-only native Walk master inspection. Never invent Adobe behavior objects."""
import io
import re
import zipfile
import rig_geometry
import puppet_export
import fit_layers

def active_puppets(rope):
    objects={}
    head=None
    for _,mode,kind,digest,raw,*_ in rig_geometry.read_frames(rope):
        if mode==0:objects[digest]=(kind,raw)
        elif kind==1 and raw[1:-20]==b"refs/heads/main":head=raw[-20:]
    if head not in objects or objects[head][0]!=1:
        raise ValueError("Native main commit not found")
    match=re.match(rb"tree ([0-9a-f]{40})\n",objects[head][1])
    if not match:raise ValueError("Invalid native commit tree")
    found=[]
    def visit(digest,path,depth=0):
        if depth>80:raise ValueError("Native tree nesting exceeded")
        kind,raw=objects[digest]
        if kind==3:
            if raw.startswith(b"Puppet{\n"):found.append((path,raw.decode()))
            return
        if kind!=2:raise ValueError("Unexpected native tree entry")
        pos=0
        while pos<len(raw):
            end=raw.index(b"\0",pos)
            name=raw[pos:end].split(b" ",1)[1].decode("utf-8")
            sha=raw[end+1:end+21]
            if len(sha)!=20:raise ValueError("Truncated native tree entry")
            pos=end+21
            visit(sha,path+"/"+name,depth+1)
    try:visit(bytes.fromhex(match[1].decode()),"")
    except (KeyError,IndexError,UnicodeError) as e:raise ValueError("Incomplete native project tree") from e
    if not found:raise ValueError("No active native puppet objects")
    return found

def authored_structure(puppets):
    """Report authored controls and their actual layer binding targets."""
    targets={}
    groups=[]
    anatomy=[]
    for path,body in puppets:
        tags=sorted(set(re.findall(r'\["Adobe\.Walk\.([^"]+)"\]\s*=',body)))
        if tags:anatomy.append({"path":path,"tags":tags})
        for binding in re.finditer(r'(?ms)^\t{4}v = (?:SkinBinding|PuppetBinding)\{\n.*?^\t{4}\},',body):
            match=re.search(r'_ppath = PPath\{\s*p = "([^"]+)"',binding[0])
            trigger_block=re.search(r'_tTriggers = \{(.*?)^\s*\},',binding[0],re.M|re.S)
            if match and trigger_block:
                for ref in re.findall(r'\["([^"]+)"\]\s*=\s*true',trigger_block[1]):
                    targets.setdefault(ref,[]).append({"owner":path,"layer":match[1]})
        for group in re.finditer(r'(?ms)^\t{5}id = "([^"]+)",\n\t{5}v = TriggerGroup\{\n(.*?)^\t{5}\},',body):
            # Trigger IDs are local to their parent group.
            def field(text,name):
                m=re.search(r'^\t+_'+name+r' = "([^"]*)",',text,re.M)
                return m[1] if m else None
            gtext=group[2]
            name=re.search(r'(?m)^\t{6}_sUiName = "([^"]*)",',gtext)
            default=re.search(r'_defaultTriggerID = "([^"]*)"',gtext)
            entries=[]
            for trigger in re.finditer(r'(?ms)^\t{9}id = "([^"]+)",\n\t{9}v = Trigger\{\n(.*?)^\t{9}\},',gtext):
                tid,ttext=trigger.groups()
                key=field(ttext,'triggerKey')
                latch=re.search(r'_triggerLatch = (\d+)',ttext)
                entries.append({"id":tid,"name":field(ttext,'sUiName'),"key":key,
                                "latch":int(latch[1]) if latch else None})
            groups.append({"owner":path,"id":group[1],"name":name[1] if name else group[1],
                           "default":default[1] if default else None,"triggers":entries})
    known=set()
    for group in groups:
        for trigger in group["triggers"]:
            key=group["id"]+"/"+trigger["id"];known.add(key)
            trigger["targets"]=targets.get(key,[])
    return {"walk_anatomy":anatomy,"trigger_groups":groups,
            "unresolved_trigger_references":sorted(set(targets)-known)}

FACE_LAYERS = ('left blink','right blink','neutral','ah','d','ee','f','l','m','oh','r','s','uh','w-oo')

def face_artwork(artwork):
    """Distinguish named placeholders from nonempty raw Neo artwork."""
    result = dict.fromkeys(FACE_LAYERS, 'missing')
    try:
        records = fit_layers.parse(artwork)[3]
    except (ValueError, OSError):
        return dict.fromkeys(FACE_LAYERS, 'unverified')
    for name in FACE_LAYERS:
        matches = [r for r in records if fit_layers.layer_key(r['name']) == name
                   and r['bounds'][2] > r['bounds'][0] and r['bounds'][3] > r['bounds'][1]]
        if len(matches) > 1:
            result[name] = 'ambiguous'
        elif matches:
            try:
                result[name] = 'present' if fit_layers.rgba(matches[0]).getchannel('A').getbbox() else 'empty'
            except (ValueError, OSError):
                result[name] = 'unverified'
    return result

def body_bindings(puppets):
    """Binding order and attachment are native, not PSD stacking guesses."""
    groups = []
    for path, body in puppets:
        if not path.endswith('/Body'):
            continue
        bindings = []
        for m in re.finditer(r'(?ms)^\t{4}v = (?:SkinBinding|PuppetBinding)\{\n.*?^\t{4}\},', body):
            target = re.search(r'_ppath = PPath\{\s*p = "([^"]+)"', m[0])
            attachments = re.findall(r'_tagAttachTo = LocationTag\{\s*bindingId_ = ([^,]+),\s*name_ = "([^"]+)"', m[0])
            attachment = attachments[-1] if attachments else None
            warps = re.findall(r'_warpWithParent = (true|false)', m[0])
            if target:
                bindings.append(dict(layer=target[1].rsplit('/',1)[-1],
                    attach_binding=attachment[0].strip('"') if attachment else None,
                    attach_handle=attachment[1] if attachment else None,
                    warp_with_parent=warps[-1]=='true' if warps else None))
        groups.append(dict(path=path, bindings=bindings))
    return groups

def inspect(template):
    artwork=puppet_export.master_artwork(template)
    with zipfile.ZipFile(io.BytesIO(template)) as z:
        ropes=[n for n in z.namelist() if n.endswith("/projectdata.rope")]
        if len(ropes)!=1:raise ValueError("Expected one native project log")
        puppets=active_puppets(z.read(ropes[0]))
    # Ch lists/drives behaviours bound to the ROOT puppet only; a Walk
    # on a nested group is invisible in the Rig panel and does not walk.
    roots=[t for _,t in puppets if '_isRootInPuppetFile = true' in t]
    behaviors=re.findall(r'_behaviorPPath = PPath\{\s*p = "/\$Behaviors/([^"]+)"', roots[0]) if len(roots)==1 else []
    tags=sorted(set(re.findall(r'\["Adobe\.Walk\.([^"]+)"\]\s*=',"\n".join(t for _,t in puppets))))
    # Report PSD view groups separately from tags; head-only groups do not establish body walking.
    _,records=puppet_export.layout(artwork)
    angle_groups=[]
    stack=[]
    for _,_,_,name,extra in records:
        decoded=next((v[4:].decode("utf-16-be",errors="replace") for k,v in extra if k==b"luni"),name.decode("macroman",errors="replace")).strip("\x00").lstrip("+").strip()
        section=next((int.from_bytes(v[:4],"big") for k,v in extra if k in (b"lsct",b"lsdk") and len(v)>=4),0)
        if section==3 or decoded=="</Layer group>":stack.append([])
        elif section in (1,2) and stack:
            children=stack.pop()
            if decoded.lower() in {"frontal","front","left profile","right profile","left quarter","right quarter"}:
                descendant={x.lower() for x in children}
                has_legs=any("left leg" in x for x in descendant) and any("right leg" in x for x in descendant)
                angle_groups.append({"name":decoded,"has_both_leg_layers":has_legs})
            if stack:stack[-1].extend([decoded]+children)
        elif stack:stack[-1].append(decoded)
    missing=[]
    for side in ("Left","Right"):
        if side+"Hip" not in tags and "Waist" not in tags and "Hip" not in tags:missing.append(side+" hip or waist")
        if side+"Knee" not in tags:missing.append(side+" knee")
        if side+"Ankle" not in tags and side+"Heel" not in tags:missing.append(side+" ankle or heel")
    walk=any(re.fullmatch(r"Adobe\.Walk\d*\.js",name,re.I) for name in behaviors)
    walk_anywhere=any(re.search(r'p = "/\$Behaviors/Adobe\.Walk\d*\.js"',t) for _,t in puppets)
    walk_owners=[]
    for path,body in puppets:
        for match in re.finditer(r'_behaviorPPath = PPath\{\s*p = "/\$Behaviors/Adobe\.Walk\d*\.js",\s*\},\s*_sparseParams = \{(.*?)\n\s*\},\s*_uiName',body,re.S):
            params=dict(re.findall(r'(\w+) = \{\s*value = ([-\d.]+|true|false),',match[1]))
            walk_owners.append({"path":path,"parameters":params})
    profile_names={a["name"].lower() for a in angle_groups if a["has_both_leg_layers"]}
    two_profiles=bool(profile_names & {"left profile","left quarter"}) and bool(profile_names & {"right profile","right quarter"})
    return {**authored_structure(puppets),"face_artwork":face_artwork(artwork),"body_bindings":body_bindings(puppets),"walk_behavior":walk,"walk_nested_only":bool(walk_anywhere and not walk),"behaviors":behaviors,"walk_tags":tags,"missing_leg_tags":missing,"view_groups":angle_groups,
            "two_body_views_detected":two_profiles,"candidate":walk and not missing and two_profiles,
            "walk_owners":walk_owners,"note":"Structural inspection only. "+("Native Walk detected without two directional body groups; single-view walking is possible. " if walk and not two_profiles else "")+"Confirm handles, keyboard Start and movement in Adobe. "+str(walk_owners)}
