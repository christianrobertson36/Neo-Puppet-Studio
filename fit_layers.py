"""Fit raw generated PSD channels to master layer bounds, retaining master metadata."""
import io, struct
from PIL import Image, ImageChops, ImageFilter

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


def dilate(mask, radius):
    """Square (Chebyshev) dilation, identical to MaxFilter(2*radius+1)
    but separable shift-OR steps, so large radii stay fast."""
    out = mask
    for axis in (0, 1):
        grown = 0
        while grown < radius:
            step = min(radius - grown, grown * 2 + 1)
            for sign in (-1, 1):
                shifted = Image.new("L", out.size, 0)
                shifted.paste(out, (sign * step, 0) if axis == 0 else (0, sign * step))
                out = ImageChops.lighter(out, shifted)
            grown += step
    return out


def canvas_scale(master_header, source_header):
    """Uniform canvas scale source/master, or None if headers differ
    in anything but height/width or the scale is not uniform."""
    if master_header[:14] != source_header[:14] or master_header[22:] != source_header[22:]:
        return None
    mh, mw = struct.unpack(">II", master_header[14:22])
    sh, sw = struct.unpack(">II", source_header[14:22])
    if not mh or not mw or sh * mw != sw * mh:
        return None
    return sh / mh


def rescale_canvas(doc, height, width):
    """Copy of a PSD with only the header canvas size changed."""
    header = bytearray(doc[:26])
    struct.pack_into(">II", header, 14, height, width)
    return bytes(header) + doc[26:]


def layer_key(name):
    return name.lstrip("+").strip().casefold()

def pixel_layers(records):
    return {layer_key(r["name"]): r for r in records
            if r["bounds"][2] > r["bounds"][0] and r["bounds"][3] > r["bounds"][1]}

def rgba(rec):
    t,l,b,r=rec["bounds"]
    if not 0<(b-t)*(r-l)<=16000000: raise ValueError("Invalid layer size")
    planes=[]
    for cid in (0,1,2,-1):
        raw=rec["pixels"].get(cid)
        if not raw or raw[:2]!=b"\0\0" or len(raw)!=2+(r-l)*(b-t):
            raise ValueError("Expected raw RGBA layer: "+rec["name"])
        planes.append(Image.frombytes("L",(r-l,b-t),raw[2:]))
    return Image.merge("RGBA",planes)

def set_rgba(rec, image):
    for cid,plane in zip((0,1,2,-1),image.split()):
        if cid in rec["pixels"]: rec["pixels"][cid]=b"\0\0"+plane.tobytes()

def rebuild(doc, records, composite=None):
    header,prefix,count,_,tail,old_composite=parse(doc)
    encoded=[]; pixels=[]
    for rec in records:
        record=bytearray(rec["record"])
        for cid,offset,_ in rec["channels"]:
            raw=rec["pixels"][cid]
            struct.pack_into(">I",record,offset,len(raw))
            pixels.append(raw)
        encoded.append(record)
    layer=struct.pack(">h",-len(records) if count<0 else len(records))+b"".join(encoded)+b"".join(pixels)
    if len(layer)%2: layer+=b"\0"
    outer=struct.pack(">I",len(layer))+layer+tail
    return prefix+struct.pack(">I",len(outer))+outer+(old_composite if composite is None else composite)

def neutral_canvas(doc, records=None):
    header,_,_,original,_,_=parse(doc)
    h,w=struct.unpack(">II",header[14:22])
    if not 0<w*h<=16000000: raise ValueError("Canvas too large")
    records=original if records is None else records
    keys=pixel_layers(records)
    canvas=Image.new("RGBA",(w,h))
    for rec in records:
        t,l,b,r=rec["bounds"]
        if b<=t or r<=l: continue
        name=layer_key(rec["name"])
        # Production PSDs mark all alternate shapes visible. Show the
        # resting pose, not a stack of every viseme and blink.
        if name in ("ah","d","ee","f","l","m","oh","r","s","uh","w-oo"): continue
        if name.endswith(" blink") and name.replace(" blink"," eyeball") in keys: continue
        if rec["record"][18+6*len(rec["channels"])+10]&2: continue
        canvas.alpha_composite(rgba(rec),(l,t))
    return canvas

def preview(artwork):
    out=io.BytesIO()
    neutral_canvas(artwork).save(out,format="PNG")
    return out.getvalue()

def solid_span(im, y, left=0):
    box=im.getchannel("A").crop((0,y,im.width,y+1)).point(lambda v:255 if v>=128 else 0).getbbox()
    return (box[0]+left,box[2]+left) if box else None

def correct_shoulders(source, fitted, report):
    # Recognize the production split: sleeves start on the same source
    # row where the torso's silhouette abruptly narrows. Do not alter
    # the native arm layers or apply this to rounded/overlapping joints.
    torso=source.get("torso")
    arms=[source.get(n) for n in ("right arm","left arm")]
    if not torso or not all(arms): return
    st,sl,sb,sr=torso["bounds"]
    cut=arms[0]["bounds"][0]
    if abs(cut-arms[1]["bounds"][0])>3 or not st+3<cut<sb-3: return
    src=rgba(torso)
    before=solid_span(src,cut-st-3,sl); after=solid_span(src,cut-st+3,sl)
    if not before or not after or after[0]-before[0]<8 or before[1]-after[1]<8: return
    dst=fitted["torso"]; t,l,b,r=dst["bounds"]; im=rgba(dst); alpha=im.getchannel("A")
    cap_end=t+round((cut-st)*(b-t)/(sb-st))
    head=fitted.get("face background")
    if not head: return
    ht,hl,hb,hr=head["bounds"]; head_img=rgba(head)
    head_span=solid_span(head_img,head_img.height-1,hl)
    if not head_span: return
    sleeve=[]
    for name in ("right arm","left arm"):
        part=fitted[name]; at,al,ab,ar=part["bounds"]; arm_img=rgba(part)
        first=next(((at+i,span) for i in range(min(40,arm_img.height))
                    if (span:=solid_span(arm_img,i,al))),None)
        if not first: return
        sleeve.append((at,al,arm_img,first))
    # Constrain only the redundant upper torso cap to the silhouette
    # between the neck edge and the unchanged sleeve outer edges.
    removed=0
    # Continue to the point where both sleeves naturally cover the torso
    # edge; stopping at the source cut would create a new horizontal step.
    cap_end=min(b,cap_end+round((b-t)*.08))
    for y in range(t,cap_end):
        limits=[]
        for side,(at,al,arm,first) in enumerate(sleeve):
            ay,span=first
            if y<ay:
                q=max(0,min(1,(y-t)/max(1,ay-t)))
                edge=round(head_span[side]*(1-q)+span[side]*q)
            else:
                row=solid_span(arm,min(arm.height-1,y-at),al)
                edge=(row or span)[side]
            limits.append(edge)
        # Small feather avoids a hard antialiased edge; the arms stay intact.
        for x in range(im.width):
            distance=min(x+l-limits[0],limits[1]-1-(x+l))
            if distance<2:
                old=alpha.getpixel((x,y-t)); new=round(old*max(0,min(1,(distance+1)/3)))
                if new<old: alpha.putpixel((x,y-t),new); removed+=1
    im.putalpha(alpha);set_rgba(dst,im)
    report("Shoulder cap: trimmed",removed,"torso alpha pixels; native arm channels unchanged")

def seam_underlap(target, canvas_size, report, amount=8):
    """Add hidden overlap below existing artwork; never repaint existing pixels."""
    w,h=canvas_size
    # The PSD is composited back-to-front: legs, arms, torso. Only extend
    # the lower layer beneath a layer that already covers those pixels.
    original={name:(rec["bounds"],rgba(rec)) for name,rec in target.items()
              if name in ("right leg","left leg","right arm","left arm","torso")}
    for name,covers in (("right leg",("torso","left leg")),("left leg",("torso",)),
                       ("right arm",("torso",)),("left arm",("torso",))):
        if name not in original:continue
        rec=target[name];(t,l,b,r),art=original[name]
        nt,nl,nb,nr=max(0,t-amount),max(0,l-amount),min(h,b+amount),min(w,r+amount)
        size=(nr-nl,nb-nt)
        base=Image.new("RGBA",size);base.paste(art,(l-nl,t-nt))
        alpha=base.getchannel("A")
        near=dilate(alpha.point(lambda a:255 if a>=128 else 0), amount)
        empty=alpha.point(lambda a:255 if a==0 else 0)
        added=Image.new("L",size)
        for cover in covers:
            if cover not in original:continue
            (dt,dl,db,dr),donor=original[cover]
            if max(nt,dt)>=min(nb,db) or max(nl,dl)>=min(nr,dr):continue
            cover_img=Image.new("RGBA",size);cover_img.paste(donor,(dl-nl,dt-nt))
            covered=cover_img.getchannel("A").point(lambda a:255 if a>=250 else 0)
            mask=ImageChops.multiply(ImageChops.multiply(near,empty),covered)
            if mask.getbbox() is None:continue
            base.paste(cover_img,(0,0),mask);added=ImageChops.lighter(added,mask)
            report("Hidden seam overlap:",name,"under",cover,"pixels=",mask.histogram()[255])
        extent=added.getbbox()
        if extent is None:continue
        x0=min(l-nl,extent[0]);y0=min(t-nt,extent[1])
        x1=max(r-nl,extent[2]);y1=max(b-nt,extent[3])
        rec["bounds"]=(nt+y0,nl+x0,nt+y1,nl+x1)
        record=bytearray(rec["record"]);struct.pack_into(">iiii",record,0,*rec["bounds"])
        rec["record"]=bytes(record);set_rgba(rec,base.crop((x0,y0,x1,y1)))


def preserve_proportions(master, artwork, report, smooth_seams=False):
    """Keep source pixels and canvas coordinates; retain master PSD identities.

    The master rig database is NOT rewritten. Adobe may need to reposition
    its existing handles after importing artwork with different bounds.
    """
    mh,_,_,targets,_,_=parse(master)
    sh,_,_,sources,_,_=parse(artwork)
    scale=canvas_scale(mh,sh)
    if scale is None:
        raise ValueError("Preserve proportions requires matching master and source canvas dimensions (or a uniform canvas scale) and RGB format")
    if scale!=1:
        # Same layer identities on a uniformly scaled canvas (e.g. 2x
        # export): source bounds/pixels are kept, header canvas follows
        # the source so layer bounds stay inside the document.
        master=rescale_canvas(master,*struct.unpack(">II",sh[14:22]))
    def unique_pixels(records):
        result={}
        for rec in records:
            t,l,b,r=rec["bounds"]
            if b<=t or r<=l: continue
            name=layer_key(rec["name"])
            if name in result: raise ValueError("Ambiguous layer: "+name)
            result[name]=rec
        return result
    source=unique_pixels(sources); target=unique_pixels(targets)
    missing=set(target)-set(source)
    if missing: raise ValueError("Missing source layers: "+", ".join(sorted(missing)))
    extra=set(source)-set(target)
    if extra-{"right eyeball","left eyeball"}:
        raise ValueError("Unsupported extra artwork layers: "+", ".join(sorted(extra)))
    # Open eyes have no independent layer in this master. Keep their exact
    # source coordinates inside the face; do not bake the neutral mouth,
    # since its original layer can now cover the complete mouth region.
    if extra:
        face=source.get("face background")
        if not face: raise ValueError("Missing face background for open eyes")
        ft,fl,fb,fr=face["bounds"]; img=rgba(face)
        for name in sorted(extra):
            eye=source[name]; t,l,b,r=eye["bounds"]
            if not (ft<=t<b<=fb and fl<=l<r<=fr):
                raise ValueError("Eye outside face background: "+name)
            img.alpha_composite(rgba(eye),(l-fl,t-ft))
            report("Restored open eye at original coordinates:",name)
        set_rgba(face,img)
    h,w=struct.unpack(">II",sh[14:22])
    for name,dst in target.items():
        src=source[name]
        t,l,b,r=src["bounds"]
        if not (0<=t<b<=h and 0<=l<r<=w):
            raise ValueError("Source layer outside canvas: "+name)
        rgba(src)  # verify raw channel lengths and format
        if set(dst["pixels"])!={-1,0,1,2} or set(src["pixels"])!={-1,0,1,2}:
            raise ValueError("Preserve proportions requires raw RGBA layers: "+name)
        old=dst["bounds"]
        dst["bounds"]=src["bounds"]
        record=bytearray(dst["record"])
        struct.pack_into(">iiii",record,0,*src["bounds"])
        dst["record"]=bytes(record)
        dst["pixels"]=dict(src["pixels"])
        if old!=dst["bounds"]:report("Source geometry:",name,old,"->",dst["bounds"])
    if smooth_seams: seam_underlap(target,(w,h),report,amount=max(1,round(8*scale)))
    canvas=neutral_canvas(master,targets)
    channels=struct.unpack(">H",mh[12:14])[0]
    composite=b"\0\0"+b"".join(p.tobytes() for p in canvas.split()[:channels])
    report("Preserve proportions: no resizing; hidden seam underlap only" if smooth_seams else "Preserve proportions: no resizing, shoulder trimming or limb pixel changes")
    report("Source geometry ready for native attachment remapping; test movement in Adobe")
    return rebuild(master,targets,composite)


def fit(master, artwork, profile="standard", report=None):
    report=report or (lambda *args: None)
    if profile in ("preserve","preserve-seams"): return preserve_proportions(master,artwork,report,smooth_seams=profile=="preserve-seams")
    source=pixel_layers(parse(artwork)[3])
    targets=pixel_layers(parse(master)[3])
    records=parse(artwork)[3]; src=pixel_layers(records)
    face=src.get("face background")
    missing_eyes=[n for n in ("right eyeball","left eyeball") if n in src and n not in targets]
    baked=bool(face and missing_eyes)
    if baked:
        img=rgba(face); ft,fl,fb,fr=face["bounds"]
        for n in missing_eyes+ (["neutral"] if "neutral" in src else []):
            part=src[n]; pt,pl,pb,pr=part["bounds"]
            if not (ft<=pt<pb<=fb and fl<=pl<pr<=fr):
                raise ValueError("Facial feature outside face background: "+n)
            img.alpha_composite(rgba(part),(pl-fl,pt-ft))
            report("Resting face: restored",n,"from source artwork")
        set_rgba(face,img)
        artwork=rebuild(artwork,records)
    fitted=experimental_fit(master,artwork,profile) if profile=="shared" else baseline_fit(master,artwork,proportional=profile=="proportional",anchored=profile=="anchored")
    out_records=parse(fitted)[3]; dest=pixel_layers(out_records)
    if baked and "neutral" in dest:
        face=dest["face background"]; ft,fl,fb,fr=face["bounds"]
        mouth=dest["neutral"]; mt,ml,mb,mr=mouth["bounds"]
        # Exact resting pixels at the master's existing neutral handle
        # region; keep its native layer ID, bounds and visibility intact.
        set_rgba(mouth,rgba(face).crop((ml-fl,mt-ft,mr-fl,mb-ft)))
        report("Neutral: restored fitted resting pixels; master mouth bounds retained")
        report("WARNING: master lacks open-eye layers and has different facial bounds; blink/viseme alignment requires Adobe verification")
    elif "neutral" in dest and "neutral" in source:
        report("Neutral: retained source alpha")
    if profile=="standard":
        correct_shoulders(source,dest,report)
    else:
        report("Shoulder cap correction is limited to standard fit")
    canvas=neutral_canvas(fitted,out_records)
    channels=struct.unpack(">H",fitted[12:14])[0]
    preview=b"\0\0"+b"".join(p.tobytes() for p in canvas.split()[:channels])
    return rebuild(fitted,out_records,preview)
