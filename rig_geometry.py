"""Retarget the known Rope10 Adobe puppet geometry without changing artwork.

Rope10 is a content-addressed object log. Validate each frame and object hash
before writing; unsupported layouts fail closed instead of guessing.
"""
import gzip
import hashlib
import re
import struct
import zlib

import fit_layers

MAGIC=b"Rope10LMm"
NUM=r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
PAIR=re.compile(r"(?m)^([ \t]*)("+NUM+r"),\n\s*("+NUM+r"),$")
POSITION=re.compile(r"(position = \{\n)([ \t]*)("+NUM+r"),\n[ \t]*("+NUM+r"),")
KIND={1:b"commit",2:b"tree",3:b"blob"}

def number(n):
    if n==0 or 8<n<256:return bytes([n])
    raw=n.to_bytes(max(1,(n.bit_length()+7)//8),"big")
    return bytes([len(raw)])+raw

def read_number(data,p):
    n=data[p];p+=1
    if 1<=n<=8:
        return int.from_bytes(data[p:p+n],"big"),p+n
    return n,p

def object_id(kind,raw):
    return hashlib.sha1(KIND[kind]+b" "+str(len(raw)).encode()+b"\0"+raw).digest()

def frame(header,mode,kind,payload):
    encoded=header+bytes([mode,kind])+number(len(payload))+payload
    return encoded+number(len(encoded))[::-1]

def read_frames(data):
    p=0; records=[]
    while p<len(data):
        start=p
        if data[p:p+9]!=MAGIC or p+16>len(data):raise ValueError("Unsupported Rope10 frame")
        header=data[p:p+14];mode,kind=data[p+14:p+16]
        size,q=read_number(data,p+16);end=q+size
        trailer=number(end-start)[::-1]
        if end>len(data) or data[end:end+len(trailer)]!=trailer:raise ValueError("Invalid Rope10 frame length")
        payload=data[q:end];p=end+len(trailer)
        if mode==0 and kind in KIND:
            digest=payload[:20];n,q=read_number(payload,20);stored,q=read_number(payload,q)
            compressed=payload[q:]
            if stored!=len(compressed) or n>20_000_000:raise ValueError("Invalid Rope10 object size")
            if compressed.startswith(b"\x1f\x8b"):
                dec=zlib.decompressobj(31);raw=dec.decompress(compressed,n+1)
                if not dec.eof or dec.unused_data:raise ValueError("Invalid compressed native object")
            else:raw=compressed
            if len(raw)!=n or object_id(kind,raw)!=digest:raise ValueError("Invalid Rope10 object hash")
        elif mode==1 and kind in (1,2):
            digest=None;raw=payload;compressed=b""
        else:raise ValueError("Unsupported Rope10 record")
        records.append((header,mode,kind,digest,raw,compressed,data[start:p]))
    return records

def key(name):return fit_layers.layer_key(name)
def union(rects):
    return tuple(fn(a[i] for a in rects) for i,fn in enumerate((min,min,max,max)))
def center(rect):
    t,l,b,r=rect;return ((l+r)/2,(t+b)/2)
def width(rect):return rect[3]-rect[1]
def height(rect):return rect[2]-rect[0]
def subtract(a,b):return tuple(x-y for x,y in zip(a,b))
def fmt(n):return format(n,".17g")

def geometries(doc):
    header,_,_,records,_,_=fit_layers.parse(doc)
    boxes={};stack=[]
    # Photoshop records in this exporter are in bottom-to-top order;
    # closing markers start a pending group and named zero bounds end it.
    for rec in records:
        t,l,b,r=rec["bounds"];name=key(rec["name"])
        if b>t and r>l:
            if name in boxes:raise ValueError("Duplicate native layer name")
            boxes[name]=(t,l,b,r)
            if stack:stack[-1].append(boxes[name])
        elif name=="</layer group>":stack.append([])
        else:
            if not stack or not stack[-1]:raise ValueError("Invalid native layer hierarchy")
            box=union(stack.pop())
            if name in boxes:raise ValueError("Duplicate native group name")
            boxes[name]=box
            if stack:stack[-1].append(box)
    if stack:raise ValueError("Unclosed native group")
    h,w=struct.unpack(">II",header[14:22])
    return boxes,(0,0,h,w),key(records[-1]["name"])

BOUNDS=re.compile(r"(bounds = \{\n)([ \t]*)(height = )("+NUM+r"),\n[ \t]*left = ("+NUM+r"),\n[ \t]*top = ("+NUM+r"),\n[ \t]*width = ("+NUM+r"),(\n[ \t]*\},\n[ \t]*guideLayer = [^\n]+,\n[ \t]*name = \"([^\"]+)\")")
CONTENT=re.compile(r"(_contentBounds = \{\n)([ \t]*)height = "+NUM+r",\n[ \t]*left = "+NUM+r",\n[ \t]*top = "+NUM+r",\n[ \t]*width = "+NUM+r",")

def bounds_text(box,indent):
    t,l,b,r=box
    # Adobe's Skin cache adds one pixel on all sides of PSD bounds.
    return f"{indent}height = {b-t+2},\n{indent}left = {l-1},\n{indent}top = {t-1},\n{indent}width = {r-l+2},"

def retarget_skin(text,old,new,root):
    seen=set()
    def replace(m):
        name=key(m[9])
        if name not in old or name in seen:raise ValueError("Unsupported Skin layer "+name)
        t,l,b,r=old[name]
        if tuple(float(m[i]) for i in (4,5,6,7))!=(b-t+2,l-1,t-1,r-l+2):
            raise ValueError("Skin cache bounds do not match master PSD: "+name)
        seen.add(name)
        return m[1]+bounds_text(new[name],m[2])+m[8]
    text=BOUNDS.sub(replace,text)
    if seen!=set(old):raise ValueError("Incomplete native Skin geometry")
    text,n=CONTENT.subn(lambda m:m[1]+bounds_text(new[root],m[2]),text)
    if n!=1:raise ValueError("Missing Skin content geometry")
    return text

def retarget_puppet(text,old,new,document,root,report,handle_reference=None,new_document=None):
    owner=re.search(r'_originatingSkinPPath0 = PPath\{\s*p = "([^"]+)"',text)
    if not owner:
        owner=re.search(r'_ppath = PPath\{\s*p = "([^"]+/Torso)"',text)
        if not owner:raise ValueError("Missing native puppet skin path")
    owner=key(owner[1].split("/")[-1])
    if owner not in old:
        if not owner.endswith(".psd"):raise ValueError("Unknown native puppet "+owner)
        old={**old,owner:document};new={**new,owner:new_document or document}
    before=center(old[owner]);after=center(new[owner]);shift=subtract(after,before)
    # Each binding has a live matrix and an original snapshot. A SkinBinding
    # translates document coordinates by the negative *owner* center. A
    # PuppetBinding stores child center minus owner center. Preserve any
    # manually authored offset relative to its original snapshot.
    binding=re.compile(r'(?ms)^\t{4}v = (SkinBinding|PuppetBinding)\{\n.*?^\t{4}\},')
    def adjust(m):
        chunk=m[0];path=re.search(r'_ppath = PPath\{\s*p = "([^"]+)"',chunk)
        if not path:raise ValueError("Missing binding path")
        child=key(path[1].split("/")[-1])
        positions=list(POSITION.finditer(chunk))
        if len(positions)!=2:raise ValueError("Unknown native matrix structure")
        live,snapshot=[tuple(float(a[i]) for i in (3,4)) for a in positions]
        if m[1]=="SkinBinding":
            expected=tuple(-x for x in before);delta=tuple(-x for x in shift)
        else:
            if child not in old:raise ValueError("Unknown child binding "+child)
            expected=subtract(center(old[child]),before)
            delta=subtract(subtract(center(new[child]),after),expected)
            if snapshot==(0.,0.) and child=="torso" and owner=="body":
                # The dependent torso uses a zero auto-attachment matrix.
                expected=(0.,0.);delta=(0.,0.)
        if max(abs(a-b) for a,b in zip(snapshot,expected))>0.01:
            raise ValueError("Unexpected native attachment: "+owner+"/"+child)
        return POSITION.sub(lambda p:p[1]+p[2]+fmt(float(p[3])+delta[0])+",\n"+p[2]+fmt(float(p[4])+delta[1])+",",chunk)
    text,count=binding.subn(adjust,text)
    if not count:raise ValueError("No native binding matrices for "+owner)
    # Keep native tags and stick topology; transform local points about the
    # original/new centers, leaving the artwork itself at source size.
    reference=(handle_reference or {}).get(owner,new[owner])
    rt,rl,rb,rr=reference;nt,nl,nb,nr=new[owner]
    if not (nt<=rt<rb<=nb and nl<=rl<rr<=nr):raise ValueError("Invalid seam handle reference")
    sx=width(reference)/width(old[owner]);sy=height(reference)/height(old[owner])
    dx,dy=subtract(center(reference),center(new[owner]))
    at=text.find("\n\t_tTaggedLocations = {")
    if at<0:raise ValueError("Missing native handle coordinates")
    prefix,suffix=text[:at],text[at:]
    if owner=="torso":
        # Dependent torso auto-origin is the torso/body center difference.
        origin=re.compile(r"(__user_origin = \{\n)([ \t]*)("+NUM+r"),\n[ \t]*("+NUM+r"),")
        target=subtract(center(new["torso"]),center(new["body"]))
        suffix=origin.sub(lambda m:m[1]+m[2]+fmt(target[0])+",\n"+m[2]+fmt(target[1])+",",suffix)
    else:
        # Stick vectors are relative to their own handle; explicit handle
        # positions also need a center correction for added underlap.
        split=suffix.index("\n\t_tTaggedPSLG = {")
        points,vectors=suffix[:split],suffix[split:]
        loc=re.compile(r'(?m)^([ \t]*)([^\n]+?) = \{\n([ \t]*)('+NUM+r'),\n[ \t]*('+NUM+r'),')
        def move(m):
            x,y=float(m[4]),float(m[5])
            if m[2].strip()!="origin":x=x*sx+dx;y=y*sy+dy
            else:x*=sx;y*=sy
            return m[1]+m[2]+" = {\n"+m[3]+fmt(x)+",\n"+m[3]+fmt(y)+","
        suffix=loc.sub(move,points)+PAIR.sub(lambda m:m[1]+fmt(float(m[2])*sx)+",\n"+m[1]+fmt(float(m[3])*sy)+",",vectors)
    report("Retargeted native attachment and handles:",owner)
    return prefix+suffix

def rewrite_rope(data,master,artwork,report,handle_reference=None):
    old,document,root=geometries(master);new,doc2,root2=geometries(artwork)
    # Canvas may be a uniform scale of the master (2x export): binding
    # deltas and handle transforms below are scale-correct because new
    # layer boxes, centers and handle references are in scaled coords.
    if (old.keys()!=new.keys() or root!=root2
            or doc2[2]*document[3]!=doc2[3]*document[2]):
        raise ValueError("Incompatible native geometry")
    records=read_frames(data);mapping={};out=[];skins=puppets=0
    for header,mode,kind,digest,raw,compressed,original in records:
        changed=raw
        if mode==0:
            if kind==3 and raw.startswith(b"Skin{\n"):
                changed=retarget_skin(raw.decode(),old,new,root).encode();skins+=1
            elif kind==3 and raw.startswith(b"Puppet{\n"):
                changed=retarget_puppet(raw.decode(),old,new,document,root,report,handle_reference,new_document=doc2).encode();puppets+=1
            elif kind==2:
                pos=0;parts=[]
                while pos<len(raw):
                    end=raw.index(b"\0",pos)+1
                    sha=raw[end:end+20]
                    if len(sha)!=20:raise ValueError("Truncated native tree")
                    parts.append(raw[pos:end]+mapping.get(sha,sha));pos=end+20
                changed=b"".join(parts)
            elif kind==1:
                changed=re.sub(rb"(?m)^(tree|parent) ([0-9a-f]{40})$",lambda m:m[1]+b" "+mapping.get(bytes.fromhex(m[2].decode()),bytes.fromhex(m[2].decode())).hex().encode(),raw)
            if changed!=raw:
                new_id=object_id(kind,changed);mapping[digest]=new_id
                packed=gzip.compress(changed,mtime=0) if compressed.startswith(b"\x1f\x8b") else changed
                out.append(frame(header,mode,kind,new_id+number(len(changed))+number(len(packed))+packed))
            else:out.append(original)
        elif kind==1:
            if len(raw)<20:raise ValueError("Invalid native ref")
            sha=raw[-20:];changed=raw[:-20]+mapping.get(sha,sha)
            out.append(frame(header,mode,kind,changed) if changed!=raw else original)
        else:out.append(original)
    if skins!=1 or puppets<5:raise ValueError("Unsupported native project structure")
    result=b"".join(out);read_frames(result)
    report("Validated native object log:",skins,"skin,",puppets,"puppets")
    return result,mapping
