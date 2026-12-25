"""Fit raw generated PSD channels to master layer bounds, retaining master metadata."""
import io, struct
from PIL import Image

def parse(data):
    f=io.BytesIO(data)
    def take(n):
        b=f.read(n)
        if len(b)!=n: raise ValueError("Truncated PSD")
        return b
    def n(fmt): return struct.unpack(">"+fmt,take(struct.calcsize(">"+fmt)))[0]
    header=take(26)
    if header[:6]!=b"8BPS\0\1" or header[22:26]!=b"\0\x08\0\x03": raise ValueError("Expected 8-bit RGB PSD")
    for _ in range(2): f.seek(n("I"),1)
    prefix=data[:f.tell()]
    outer=n("I"); outer_end=f.tell()+outer
    inner=n("I"); inner_end=f.tell()+inner
    count=n("h"); records=[]
    for _ in range(abs(count)):
        start=f.tell(); bounds=struct.unpack(">iiii",take(16)); channels=[]
        for j in range(n("H")):
            cid=n("h"); offset=f.tell()-start; length=n("I"); channels.append((cid,offset,length))
        take(12); extra=n("I"); end=f.tell()+extra
        for _ in range(2): f.seek(n("I"),1)
        name=take(n("B")).decode("macroman",errors="replace")
        f.seek(end)
        records.append(dict(bounds=bounds,channels=channels,name=name,record=data[start:end],pixels={}))
    for rec in records:
        for cid,offset,length in rec["channels"]: rec["pixels"][cid]=take(length)
    return header,prefix,count,records,data[inner_end:outer_end],data[outer_end:]

def experimental_fit(master, artwork, profile="standard"):
    mh,prefix,count,targets,tail,_=parse(master)
    sh,_,_,sources,_,_=parse(artwork)
    def key(name): return name.lstrip("+").strip().casefold()
    lookup={}
    for s in sources:
        t,l,b,r=s["bounds"]
        if b>t and r>l:
            k=key(s["name"])
            if k in lookup: raise ValueError("Ambiguous source layer: "+k)
            lookup[k]=s
    records=[]; pixels=[]
    target_lookup={key(v["name"]):v for v in targets}
    def face_rows(source,target):
        st,sl,sb,sr=source["bounds"]; t,l,b,r=target["bounds"]
        anchors=[(0.,0.),(1.,1.)]
        for name in ("neutral",):
            sm=lookup.get(name); tm=target_lookup.get(name)
            if sm and tm:
                sy=( (sm["bounds"][0]+sm["bounds"][2])/2-st)/(sb-st)
                ty=( (tm["bounds"][0]+tm["bounds"][2])/2-t)/(b-t)
                if 0.05<sy<.95 and 0.05<ty<.95: anchors.append((ty,sy))
        anchors.sort()
        return anchors

    width,height=struct.unpack(">II",mh[14:22])[::-1]
    if width*height>16000000: raise ValueError("Master canvas too large")
    for target in targets:
        t,l,b,r=target["bounds"]; w,h=r-l,b-t
        record=bytearray(target["record"])
        if w<=0 or h<=0:
            records.append(record)
            pixels.extend(target["pixels"][cid] for cid,_,_ in target["channels"])
            continue
        source=lookup.get(key(target["name"]))
        if source is None: raise ValueError("Missing artwork layer: "+target["name"])
        st,sl,sb,sr=source["bounds"]; sw,sh=sr-sl,sb-st
        if max(w*h,sw*sh)>16000000: raise ValueError("Layer too large")
        # Fit torso and legs using a shared vertical waist anchor, rather than
        # independently stretching the overlapping hip circles.
        torso=lookup.get("torso")
        mt=target_lookup.get("torso")
        part=key(target["name"])
        is_leg=part in ("left leg","right leg")
        if is_leg and torso and mt:
            # The source and target torso bottoms define the shared overlap.
            source_anchor=min(sb,max(st,torso["bounds"][2]))
            target_anchor=min(b,max(t,mt["bounds"][2]))
        else:
            source_anchor=target_anchor=None
        # Map upper torso and sleeve rows to a shared attachment height.
        # Preserve all pixels; do not erase rectangular shoulder regions.
        upper_anchor=None
        if part=="torso" or part in ("left arm","right arm"):
            arms=[(lookup.get(n),target_lookup.get(n)) for n in ("left arm","right arm")]
            pairs=[(sa,ta) for sa,ta in arms if sa and ta]
            if pairs:
                sa_y=sum(sa["bounds"][0]+.18*(sa["bounds"][2]-sa["bounds"][0]) for sa,ta in pairs)/len(pairs)
                ta_y=sum(ta["bounds"][0]+.18*(ta["bounds"][2]-ta["bounds"][0]) for sa,ta in pairs)/len(pairs)
                if st+2<sa_y<sb-2 and t+2<ta_y<b-2:
                    upper_anchor=(sa_y-st,round(ta_y-t))
        # Optional common body transform for characters with unusual proportions.
        # Map every body layer through the same coordinate system so seams
        # coincide. Keep the master bounds and reject clipping via preview.
        common=None
        if profile=="shared" and part in ("torso","left arm","right arm","left leg","right leg"):
            body_names=("torso","left arm","right arm","left leg","right leg")
            ss=[lookup[n]["bounds"] for n in body_names if n in lookup]
            tt=[target_lookup[n]["bounds"] for n in body_names if n in target_lookup]
            if len(ss)==len(tt)==5:
                sy0=min(q[0] for q in ss); sy1=max(q[2] for q in ss)
                ty0=min(q[0] for q in tt); ty1=max(q[2] for q in tt)
                sx0=min(q[1] for q in ss); sx1=max(q[3] for q in ss)
                tx0=min(q[1] for q in tt); tx1=max(q[3] for q in tt)
                if ty1>ty0 and tx1>tx0:
                    ax=(sx1-sx0)/(tx1-tx0); ay=(sy1-sy0)/(ty1-ty0)
                    common=(ax,0,sx0+(l-tx0)*ax-sl,0,ay,sy0+(t-ty0)*ay-st)
        for cid,offset,_ in target["channels"]:
            raw=source["pixels"].get(cid)
            if raw is None or raw[:2]!=b"\0\0" or len(raw)!=2+sw*sh: raise ValueError("Expected raw source channel: "+target["name"])
            image=Image.frombytes("L",(sw,sh),raw[2:])
            if common is not None:
                image=image.transform((w,h),Image.Transform.AFFINE,common,Image.Resampling.BICUBIC,fillcolor=0)
            elif key(target["name"])=="face background":
                anchors=face_rows(source,target)
                fitted=Image.new("L",(w,h))
                for (ta,sa),(tb,sb) in zip(anchors,anchors[1:]):
                    y0,y1=round(ta*h),round(tb*h)
                    if y1>y0:
                        fitted.paste(image.resize((w,y1-y0),Image.Resampling.LANCZOS,box=(0,sa*sh,sw,sb*sh)),(0,y0))
                image=fitted
            elif is_leg and source_anchor is not None and st<source_anchor<sb and t<target_anchor<b:
                cut=source_anchor-st; outcut=target_anchor-t
                fitted=Image.new("L",(w,h))
                fitted.paste(image.resize((w,outcut),Image.Resampling.LANCZOS,box=(0,0,sw,cut)),(0,0))
                fitted.paste(image.resize((w,h-outcut),Image.Resampling.LANCZOS,box=(0,cut,sw,sh)),(0,outcut))
                image=fitted
            elif upper_anchor and 0<upper_anchor[1]<h:
                cut,outcut=upper_anchor
                fitted=Image.new("L",(w,h))
                fitted.paste(image.resize((w,outcut),Image.Resampling.LANCZOS,box=(0,0,sw,cut)),(0,0))
                fitted.paste(image.resize((w,h-outcut),Image.Resampling.LANCZOS,box=(0,cut,sw,sh)),(0,outcut))
                image=fitted
            else:
                image=image.resize((w,h),Image.Resampling.LANCZOS)
            if key(target["name"])=="neutral" and cid==-1:
                image=Image.new("L",(w,h),0)
            channel=b"\0\0"+image.tobytes()
            struct.pack_into(">I",record,offset,len(channel));pixels.append(channel)
        records.append(record)
    layer=struct.pack(">h",count)+b"".join(records)+b"".join(pixels)
    if len(layer)%2: layer+=b"\0"
    outer=struct.pack(">I",len(layer))+layer+tail
    # Composite preview uses the new artwork, scaled to master canvas.
    _,_,_,_,_,composite=parse(artwork)
    source_h,source_w=struct.unpack(">II",artwork[14:22])
    channels=struct.unpack(">H",mh[12:14])[0]
    source_channels=struct.unpack(">H",artwork[12:14])[0]
    size=source_w*source_h
    if composite[:2]!=b"\0\0" or len(composite)<2+size*source_channels or channels!=source_channels:
        raise ValueError("Unsupported composite format")
    preview=b"\0\0"+b"".join(Image.frombytes("L",(source_w,source_h),composite[2+i*size:2+(i+1)*size]).resize((width,height),Image.Resampling.LANCZOS).tobytes() for i in range(channels))
    return prefix+struct.pack(">I",len(outer))+outer+preview

def preview(artwork):
    header,_,_,records,_,_=parse(artwork)
    h,w=struct.unpack(">II",header[14:22])
    canvas=Image.new("RGBA",(w,h))
    for rec in records:
        t,l,b,r=rec["bounds"]
        if b<=t or r<=l: continue
        if rec["record"][16+2+6*len(rec["channels"])+10]&2: continue
        planes=[]
        for cid in (0,1,2,-1):
            raw=rec["pixels"].get(cid)
            if not raw or raw[:2]!=b"\0\0" or len(raw)!=2+(r-l)*(b-t):
                raise ValueError("Preview requires raw RGBA layers")
            planes.append(Image.frombytes("L",(r-l,b-t),raw[2:]))
        canvas.alpha_composite(Image.merge("RGBA",planes),(l,t))
    out=io.BytesIO()
    canvas.save(out,format="PNG")
    return out.getvalue()


def baseline_fit(master, artwork, proportional=False, anchored=False):
    mh,prefix,count,targets,tail,_=parse(master)
    sh,_,_,sources,_,_=parse(artwork)
    def key(name): return name.lstrip("+").strip().casefold()
    lookup={}
    for s in sources:
        t,l,b,r=s["bounds"]
        if b>t and r>l:
            k=key(s["name"])
            if k in lookup: raise ValueError("Ambiguous source layer: "+k)
            lookup[k]=s
    records=[]; pixels=[]
    target_lookup={key(v["name"]):v for v in targets}
    def face_rows(source,target):
        st,sl,sb,sr=source["bounds"]; t,l,b,r=target["bounds"]
        anchors=[(0.,0.),(1.,1.)]
        for name in ("neutral",):
            sm=lookup.get(name); tm=target_lookup.get(name)
            if sm and tm:
                sy=( (sm["bounds"][0]+sm["bounds"][2])/2-st)/(sb-st)
                ty=( (tm["bounds"][0]+tm["bounds"][2])/2-t)/(b-t)
                if 0.05<sy<.95 and 0.05<ty<.95: anchors.append((ty,sy))
        anchors.sort()
        return anchors

    width,height=struct.unpack(">II",mh[14:22])[::-1]
    if width*height>16000000: raise ValueError("Master canvas too large")
    for target in targets:
        t,l,b,r=target["bounds"]; w,h=r-l,b-t
        record=bytearray(target["record"])
        if w<=0 or h<=0:
            records.append(record)
            pixels.extend(target["pixels"][cid] for cid,_,_ in target["channels"])
            continue
        source=lookup.get(key(target["name"]))
        if source is None: raise ValueError("Missing artwork layer: "+target["name"])
        st,sl,sb,sr=source["bounds"]; sw,sh=sr-sl,sb-st
        if max(w*h,sw*sh)>16000000: raise ValueError("Layer too large")
        placement=None
        if proportional or anchored:
            alpha=source["pixels"].get(-1)
            if alpha and alpha[:2]==b"\0\0" and len(alpha)==2+sw*sh:
                box=Image.frombytes("L",(sw,sh),alpha[2:]).getbbox()
                if box:
                    bw,bh=box[2]-box[0],box[3]-box[1]
                    tx,ty,tw,th=0,0,w,h
                    if anchored:
                        ma=target["pixels"].get(-1)
                        if not ma or ma[:2]!=b"\0\0" or len(ma)!=2+w*h:
                            raise ValueError("Anchored fit requires raw master alpha: "+target["name"])
                        mb=Image.frombytes("L",(w,h),ma[2:]).getbbox()
                        if mb:
                            tx,ty=mb[:2];tw,th=mb[2]-tx,mb[3]-ty
                    scale=min(tw/bw,th/bh)
                    nw,nh=max(1,round(bw*scale)),max(1,round(bh*scale))
                    placement=(box,nw,nh,tx+(tw-nw)//2,ty+(th-nh)//2)
        for cid,offset,_ in target["channels"]:
            raw=source["pixels"].get(cid)
            if raw is None or raw[:2]!=b"\0\0" or len(raw)!=2+sw*sh: raise ValueError("Expected raw source channel: "+target["name"])
            image=Image.frombytes("L",(sw,sh),raw[2:])
            if placement:
                box,nw,nh,x,y=placement
                fitted=Image.new("L",(w,h))
                fitted.paste(image.crop(box).resize((nw,nh),Image.Resampling.LANCZOS),(x,y))
                image=fitted
            elif key(target["name"])=="face background":
                anchors=face_rows(source,target)
                fitted=Image.new("L",(w,h))
                for (ta,sa),(tb,sb) in zip(anchors,anchors[1:]):
                    y0,y1=round(ta*h),round(tb*h)
                    if y1>y0:
                        fitted.paste(image.resize((w,y1-y0),Image.Resampling.LANCZOS,box=(0,sa*sh,sw,sb*sh)),(0,y0))
                image=fitted
            else:
                image=image.resize((w,h),Image.Resampling.LANCZOS)
            if key(target["name"])=="neutral" and cid==-1:
                image=Image.new("L",(w,h),0)
            channel=b"\0\0"+image.tobytes()
            struct.pack_into(">I",record,offset,len(channel));pixels.append(channel)
        records.append(record)
    layer=struct.pack(">h",count)+b"".join(records)+b"".join(pixels)
    if len(layer)%2: layer+=b"\0"
    outer=struct.pack(">I",len(layer))+layer+tail
    # Composite preview uses the new artwork, scaled to master canvas.
    _,_,_,_,_,composite=parse(artwork)
    source_h,source_w=struct.unpack(">II",artwork[14:22])
    channels=struct.unpack(">H",mh[12:14])[0]
    source_channels=struct.unpack(">H",artwork[12:14])[0]
    size=source_w*source_h
    if composite[:2]!=b"\0\0" or len(composite)<2+size*source_channels or channels!=source_channels:
        raise ValueError("Unsupported composite format")
    preview=b"\0\0"+b"".join(Image.frombytes("L",(source_w,source_h),composite[2+i*size:2+(i+1)*size]).resize((width,height),Image.Resampling.LANCZOS).tobytes() for i in range(channels))
    return prefix+struct.pack(">I",len(outer))+outer+preview


def fit(master, artwork, profile="standard"):
    if profile == "shared":
        return experimental_fit(master, artwork, profile)
    return baseline_fit(master, artwork, proportional=profile=="proportional", anchored=profile=="anchored")
