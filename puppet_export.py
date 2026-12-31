"""Experimental artwork replacement; native rig data remains untouched."""
import io
import struct
import zipfile

import psd_photoshop

def layout(data):
    f=io.BytesIO(data)
    def read(n):
        b=f.read(n)
        if len(b)!=n: raise ValueError("Truncated PSD")
        return b
    def num(fmt):
        return struct.unpack(">"+fmt,read(struct.calcsize(">"+fmt)))[0]
    header=read(26)
    if header[:6]!=b"8BPS\x00\x01": raise ValueError("Expected PSD version 1")
    for _ in range(2):
        f.seek(num("I"),1)
    if not num("I") or not num("I"): raise ValueError("PSD has no layers")
    count=abs(num("h"))
    records=[]
    for _ in range(count):
        bounds=read(16)
        channels=num("H")
        channel_ids=tuple((num("h"),num("I"))[0] for _ in range(channels))
        blend=read(12)
        end=num("I")+f.tell()
        for _ in range(2):
            f.seek(num("I"),1)
        n=num("B")
        name=read(n)
        f.seek((-(n+1))%4,1)
        tags=[]
        while f.tell()+12<=end:
            sig=read(4); key=read(4); size=num("I")
            if sig not in (b"8BIM",b"8B64") or f.tell()+size>end: break
            if key in (b"luni",b"lsct",b"lsdk"):
                tags.append((key,read(size)))
            else: f.seek(size,1)
            if size%2: f.seek(1,1)
        f.seek(end)
        records.append((bounds,channel_ids,blend,name,tuple(tags)))
    return header,records

def compatible_layout(master, artwork, allow_geometry=False):
    mh,mr=layout(master); ah,ar=layout(artwork)
    if not allow_geometry:
        return (mh,mr)==(ah,ar)
    # Only the pixel-layer rectangles may change. Names, flags, groups
    # and channel identities must still match the master exactly; the
    # canvas may be a uniform scale of the master canvas (2x export),
    # with layer bounds inside the scaled canvas.
    if len(mr)!=len(ar): return False
    if mh!=ah:
        if mh[:14]!=ah[:14] or mh[22:]!=ah[22:]: return False
        m_h,m_w=struct.unpack(">II",mh[14:22])
        a_h,a_w=struct.unpack(">II",ah[14:22])
        if not m_h or not m_w or a_h*m_w!=a_w*m_h: return False
    height,width=struct.unpack(">II",ah[14:22])
    for m,a in zip(mr,ar):
        if m[1:]!=a[1:]: return False
        mt,ml,mb,mr_=struct.unpack(">iiii",m[0])
        if mb<=mt or mr_<=ml:
            if m[0]!=a[0]: return False
        else:
            t,l,b,r=struct.unpack(">iiii",a[0])
            if not (0<=t<b<=height and 0<=l<r<=width): return False
    return True

def export_puppet(template, artwork, allow_geometry=False, retarget_geometry=False, report=None, handle_reference=None):
    with zipfile.ZipFile(io.BytesIO(template)) as source:
        entries=source.infolist()
        if len(entries)>1000 or sum(i.file_size for i in entries)>200_000_000:
            raise ValueError("Template exceeds archive limits")
        if len({i.filename for i in entries})!=len(entries):
            raise ValueError("Duplicate archive entries")
        if source.testzip(): raise ValueError("Damaged template")
        psds=[i.filename for i in entries if i.filename.lower().endswith(".psd")]
        if len(psds)!=1 or not any(i.filename.endswith("/projectdata.rope") for i in entries):
            raise ValueError("Expected a single-artwork Adobe puppet")
        master=source.read(psds[0])
        if not compatible_layout(master,artwork,allow_geometry):
            raise ValueError("Artwork layout differs from master: layer names, bounds, hierarchy and canvas must match")
        # Ship the PSD in Photoshop's on-disk encoding (RLE channels,
        # Unicode layer names/IDs, RLE composite): Ch's decoder
        # renders Neo's bare RAW encoding unreliably.
        artwork=psd_photoshop.rewrite(artwork)
        psd_photoshop.validate_psd_encoding(artwork)
        replacements={psds[0]:artwork}
        if retarget_geometry and layout(master)!=layout(artwork):
            import rig_geometry
            ropes=[i.filename for i in entries if i.filename.endswith("/projectdata.rope")]
            if len(ropes)!=1:raise ValueError("Expected one native project log")
            replacements[ropes[0]],mapping=rig_geometry.rewrite_rope(source.read(ropes[0]),master,artwork,report or (lambda *args:None),handle_reference=handle_reference)
            # Update a loose ref only when it refers to an object rehashed
            # by the native log. All unrelated entries remain byte-identical.
            for i in entries:
                if "/refs/" in i.filename and i.file_size==41:
                    ref=source.read(i)
                    try:old=bytes.fromhex(ref.strip().decode("ascii"))
                    except (UnicodeError,ValueError):continue
                    if old in mapping:replacements[i.filename]=mapping[old].hex().encode()+b"\n"
        out=io.BytesIO()
        with zipfile.ZipFile(out,"w") as dest:
            dest.comment=source.comment
            for i in entries:
                dest.writestr(i,replacements[i.filename] if i.filename in replacements else source.read(i))
        return out.getvalue()

def master_artwork(template):
    with zipfile.ZipFile(io.BytesIO(template)) as source:
        entries=source.infolist()
        if len(entries)>1000 or sum(i.file_size for i in entries)>200_000_000:
            raise ValueError("Template exceeds archive limits")
        psds=[i for i in entries if i.filename.lower().endswith(".psd")]
        if len(psds)!=1: raise ValueError("Expected exactly one PSD")
        artwork=source.read(psds[0])
        layout(artwork)
        return artwork

def master_geometry(template):
    header, records = layout(master_artwork(template))
    return {
        "width": struct.unpack(">I",header[18:22])[0],
        "height": struct.unpack(">I",header[14:18])[0],
        "layers": [
            {"name": next((v[4:].decode("utf-16-be",errors="replace").rstrip("\\x00") for k,v in tags if k==b"luni"),name.decode("macroman",errors="replace")),
             "bounds": list(struct.unpack(">iiii",bounds)),
             "group": any(k in (b"lsct",b"lsdk") and len(v)>=4 and struct.unpack(">I",v[:4])[0] in (1,2,3) for k,v in tags)}
            for bounds,channels,blend,name,tags in records
        ]
    }

