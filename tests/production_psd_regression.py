"""Run with the private production PSD and approved master, never commit either asset.

python tests/production_psd_regression.py source.psd master.puppet
"""
import io
import sys
import zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fit_layers as fit
import puppet_export as puppet
from PIL import Image

def main(source, template):
    master = puppet.master_artwork(template)
    src = fit.pixel_layers(fit.parse(source)[3])
    assert all(n in src for n in ("right eyeball", "left eyeball", "neutral"))
    source_preview = Image.open(io.BytesIO(fit.preview(source)))
    for n in ("right eyeball", "left eyeball", "neutral"):
        part = src[n]
        t,l,b,r = part["bounds"]
        # The resting source preview must show the actual selected pose,
        # not the last visible blink/viseme in the PSD.
        sample = ((r-l)//2, (b-t)//2)
        expected = fit.rgba(part).getpixel(sample)
        assert expected[3] >= 250
        assert max(abs(x-y) for x,y in zip(source_preview.getpixel((l+sample[0],t+sample[1])),expected)) <= 3, n
    for profile in ("standard", "proportional", "anchored", "shared"):
        messages=[]
        output = fit.fit(master, source, profile, lambda *args: messages.append(" ".join(map(str,args))))
        assert puppet.layout(master) == puppet.layout(output)
        baseline = (fit.experimental_fit(master,source,profile) if profile=="shared" else
                    fit.baseline_fit(master,source,proportional=profile=="proportional",anchored=profile=="anchored"))
        old = fit.pixel_layers(fit.parse(baseline)[3])
        new = fit.pixel_layers(fit.parse(output)[3])
        for name in ("right arm","left arm","right leg","left leg"):
            assert old[name]["pixels"] == new[name]["pixels"], (profile,name)
        assert fit.rgba(new["neutral"]).getchannel("A").getbbox()
        assert old["face background"]["pixels"] != new["face background"]["pixels"]
        face = new["face background"]; mouth = new["neutral"]
        ft,fl,_,_ = face["bounds"]; mt,ml,mb,mr = mouth["bounds"]
        assert fit.rgba(mouth).tobytes() == fit.rgba(face).crop((ml-fl,mt-ft,mr-fl,mb-ft)).tobytes()
        if profile=="standard":
            assert old["torso"]["pixels"][-1] != new["torso"]["pixels"][-1]
            assert any("Shoulder cap: trimmed" in line for line in messages)
        # PSD flattened composite must agree with the actual layer preview.
        header,_,_,_,_,merged=fit.parse(output)
        expected=fit.neutral_canvas(output)
        assert merged == b"\0\0"+b"".join(plane.tobytes() for plane in expected.split())
        with zipfile.ZipFile(io.BytesIO(template)) as a, zipfile.ZipFile(io.BytesIO(puppet.export_puppet(template,output))) as b:
            assert a.namelist()==b.namelist() and b.testzip() is None
            for name in a.namelist():
                if not name.lower().endswith(".psd"): assert a.read(name)==b.read(name), name
        print(profile, "PASS")

    messages=[]
    output=fit.fit(master,source,"preserve",lambda *a: messages.append(" ".join(map(str,a))))
    assert not puppet.compatible_layout(master,output)
    assert puppet.compatible_layout(master,output,allow_geometry=True)
    preserved=fit.pixel_layers(fit.parse(output)[3])
    for name,rec in preserved.items():
        assert rec["bounds"]==src[name]["bounds"], name
        if name!="face background":
            assert rec["pixels"]==src[name]["pixels"], name
    assert fit.neutral_canvas(output).tobytes()==source_preview.tobytes()
    assert any("native attachment remapping" in line for line in messages)
    try:
        puppet.export_puppet(template,output)
    except ValueError:
        pass
    else:
        raise AssertionError("Strict export must reject changed geometry")
    with zipfile.ZipFile(io.BytesIO(template)) as a, zipfile.ZipFile(io.BytesIO(puppet.export_puppet(template,output,allow_geometry=True))) as b:
        assert a.namelist()==b.namelist() and b.testzip() is None
        for name in a.namelist():
            if not name.lower().endswith(".psd"): assert a.read(name)==b.read(name), name
    print("preserve PASS: exact resting image, all source bounds and limb/mouth channels retained")

    # Retargeted mode must preserve pixels while updating the exact native
    # Skin and Puppet graph; strict/fallback modes above remain unchanged.
    import rig_geometry as native
    import re
    result=puppet.export_puppet(template,output,allow_geometry=True,retarget_geometry=True)
    assert fit.neutral_canvas(puppet.master_artwork(result)).tobytes()==source_preview.tobytes()
    with zipfile.ZipFile(io.BytesIO(template)) as a, zipfile.ZipFile(io.BytesIO(result)) as b:
        rope=next(name for name in a.namelist() if name.endswith("/projectdata.rope"))
        assert a.read(rope)!=b.read(rope) and b.testzip() is None
        records=native.read_frames(b.read(rope))
        objects={r[3]:r for r in records if r[3] is not None}
        for rec in records:
            if rec[1]==0 and rec[2]==2:
                pos=0
                while pos<len(rec[4]):
                    end=rec[4].index(b"\0",pos)+1
                    assert rec[4][end:end+20] in objects
                    pos=end+20
            if rec[1]==0 and rec[2]==1:
                for digest in re.findall(rb"(?m)^(?:tree|parent) ([0-9a-f]{40})$",rec[4]):
                    assert bytes.fromhex(digest.decode()) in objects
        assert records[-1][4][-20:] in objects
        new,_,_=native.geometries(output)
        skin=next(r[4].decode() for r in records if r[1:3]==(0,3) and r[4].startswith(b"Skin{"))
        # Every Skin cache rectangle must equal its updated source geometry.
        for m in native.BOUNDS.finditer(skin):
            t,l,bottom,right=new[native.key(m[9])]
            assert tuple(float(m[i]) for i in (4,5,6,7))==(bottom-t+2,l-1,t-1,right-l+2)
        mouth=next(r[4].decode() for r in records if r[1:3]==(0,3) and r[4].startswith(b"Puppet{") and re.search(rb'_originatingSkinPPath0 = PPath\{\s*p = "[^"]+/Mouth"',r[4]))
        expected=tuple(-v for v in native.center(new["mouth"]))
        assert all(tuple(float(m[i]) for i in (3,4))==expected for m in native.POSITION.finditer(mouth))
    print("native retarget PASS: source image, cached bounds, mouth matrices and object references")

    # Hidden seam padding must not change the facial artwork or original
    # nontransparent limb pixels, or move explicitly authored joint handles.
    from PIL import ImageChops
    padded=fit.fit(master,source,"preserve-seams")
    normal=fit.pixel_layers(fit.parse(output)[3])
    smooth=fit.pixel_layers(fit.parse(padded)[3])
    refs={n:src[n]["bounds"] for n in ("right arm","left arm","right leg","left leg")}
    for name,x in normal.items():
        y=smooth[name]
        if name not in refs:
            assert x["pixels"]==y["pixels"] and x["bounds"]==y["bounds"],name
            continue
        t,l,b,r=x["bounds"];nt,nl,nb,nr=y["bounds"]
        assert nt<=t<=nt+8 and nl<=l<=nl+8 and nb-8<=b<=nb and nr-8<=r<=nr
        old=fit.rgba(x);new=fit.rgba(y).crop((l-nl,t-nt,r-nl,b-nt))
        mask=old.getchannel("A").point(lambda a:255 if a else 0)
        diff=ImageChops.difference(old,new)
        assert not any(ImageChops.multiply(plane,mask).getbbox() for plane in diff.split()),name
    diff=ImageChops.difference(fit.neutral_canvas(output),fit.neutral_canvas(padded))
    assert not any(plane.getbbox() for plane in diff.split()[:3])
    assert diff.getchannel("A").getextrema()[1]<=5
    result2=puppet.export_puppet(template,padded,allow_geometry=True,retarget_geometry=True,handle_reference=refs)
    with zipfile.ZipFile(io.BytesIO(result)) as a,zipfile.ZipFile(io.BytesIO(result2)) as b:
        assert b.testzip() is None
        def handle_positions(z):
            records=native.read_frames(z.read(rope));ret={}
            for rec in records:
                if rec[1:3]!=(0,3) or not rec[4].startswith(b"Puppet{"):continue
                txt=rec[4].decode()
                owner=re.search(r'_originatingSkinPPath0 = PPath\{\s*p = "([^"]+)"',txt)
                if not owner:continue
                owner=native.key(owner[1].split("/")[-1])
                if owner not in refs:continue
                section=txt.split("_tTaggedLocations = {")[1].split("_tTaggedPSLG = {")[0]
                points=re.findall(r'(?m)^\s*([^\n]+?) = \{\n\s*('+native.NUM+r'),\n\s*('+native.NUM+r'),',section)
                ret[owner]={key.strip():(float(x),float(y)) for key,x,y in points if key.strip()!="origin"}
            return ret
        a_points=handle_positions(a);b_points=handle_positions(b)
        for name,points in a_points.items():
            ca=native.center(normal[name]["bounds"]);cb=native.center(smooth[name]["bounds"])
            for handle,(x,y) in points.items():
                xx,yy=b_points[name][handle]
                assert abs(x+ca[0]-xx-cb[0])<1e-8 and abs(y+ca[1]-yy-cb[1])<1e-8,(name,handle)
    print("seam underlap PASS: original RGB and authored joint positions preserved")

if __name__=="__main__":
    main(*(Path(p).read_bytes() for p in sys.argv[1:]))
