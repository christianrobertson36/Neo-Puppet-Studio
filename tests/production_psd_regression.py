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
    assert any("handle coordinates are unchanged" in line for line in messages)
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

if __name__=="__main__":
    main(*(Path(p).read_bytes() for p in sys.argv[1:]))
