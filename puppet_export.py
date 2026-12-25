"""Experimental artwork replacement; native rig data remains untouched."""
import io
import struct
import zipfile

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

def export_puppet(template, artwork):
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
        if layout(source.read(psds[0]))!=layout(artwork):
            raise ValueError("Artwork layout differs from master: layer names, bounds, hierarchy and canvas must match")
        out=io.BytesIO()
        with zipfile.ZipFile(out,"w") as dest:
            dest.comment=source.comment
            for i in entries:
                dest.writestr(i,artwork if i.filename==psds[0] else source.read(i))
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
