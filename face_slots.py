"""Fill existing, empty Neo face slots without rebuilding the Adobe rig."""
import base64
import io
import json
import re
import struct
import zipfile

from PIL import Image
import fit_layers
import native_walk
import puppet_export

SLOTS = tuple(n for n in native_walk.FACE_LAYERS if n != 'neutral')
MAX_IMAGE = 8_000_000
MAX_SLOT_PIXELS = 1_000_000

def _records(template):
    artwork = puppet_export.master_artwork(template)
    header, _, _, records, _, _ = fit_layers.parse(artwork)
    height, width = struct.unpack('>II', header[14:22])
    if not 0 < width * height <= 16_000_000:
        raise ValueError('Unsupported canvas size')
    with zipfile.ZipFile(io.BytesIO(template)) as z:
        ropes = [n for n in z.namelist() if n.endswith('/projectdata.rope')]
        if len(ropes) != 1:
            raise ValueError('Expected one native rig log')
        owners = native_walk.active_puppets(z.read(ropes[0]))
    bindings = set()
    for path, text in owners:
        if not path.endswith(('/Left Eye','/Right Eye','/Mouth')):
            continue
        for binding in re.finditer(r'(?ms)^\t{4}v = SkinBinding\{\n.*?^\t{4}\},', text):
            match = re.search(r'_ppath = PPath\{\s*p = "([^"]+)"', binding[0])
            if not match:
                continue
            name = fit_layers.layer_key(match[1].rsplit('/',1)[-1])
            if name in SLOTS:
                bindings.add(name)
    slots = {}
    for name in SLOTS:
        matches = [r for r in records if fit_layers.layer_key(r['name']) == name
                   and r['bounds'][2] > r['bounds'][0] and r['bounds'][3] > r['bounds'][1]]
        if len(matches) != 1 or name not in bindings:
            continue
        r = matches[0]; t,l,b,rr = r['bounds']
        if not (0 <= t < b <= height and 0 <= l < rr <= width and (b-t)*(rr-l) <= MAX_SLOT_PIXELS):
            continue
        try:
            im = fit_layers.rgba(r)
        except (OSError, ValueError):
            continue
        slots[name] = (r,im)
    return artwork, records, slots

def inspect(template):
    artwork, records, slots = _records(template)
    # Use only the original resting artwork for references. The original
    # composite and any existing face art are never changed by this tool.
    rest = fit_layers.neutral_canvas(artwork, records)
    out = []
    for name in SLOTS:
        if name not in slots:
            out.append({'name':name, 'state':'unsupported'})
            continue
        r,im = slots[name]; t,l,b,rr = r['bounds']
        crop = rest.crop((l,t,rr,b))
        buf = io.BytesIO(); crop.save(buf,format='PNG')
        out.append(dict(name=name, state='present' if im.getchannel('A').getbbox() else 'empty',
                        width=rr-l,height=b-t,bounds=[l,t,rr,b],
                        reference='data:image/png;base64,'+base64.b64encode(buf.getvalue()).decode('ascii')))
    return {'slots':out}

def decode_request(data):
    """Length-prefixed JSON manifest + puppet + PNG payloads, no file paths."""
    if len(data)<4:
        raise ValueError('Invalid face artwork upload')
    n=struct.unpack('>I',data[:4])[0]
    if not 0<n<=8192 or len(data)<4+n:
        raise ValueError('Invalid face artwork manifest')
    try:
        manifest=json.loads(data[4:4+n])
        puppet_size=manifest['puppet_bytes']
        images=manifest['images']
        if type(puppet_size) is not int or not 0<puppet_size<=100_000_000 or not isinstance(images,list) or not 0<len(images)<=len(SLOTS):
            raise ValueError()
        pos=4+n; end=pos+puppet_size
        if end>len(data):raise ValueError()
        puppet=data[pos:end]; pos=end; uploads={}
        for row in images:
            slot,size=row['slot'],row['length']
            if slot not in SLOTS or slot in uploads or type(size) is not int or not 0<size<=MAX_IMAGE or pos+size>len(data):
                raise ValueError()
            uploads[slot]=data[pos:pos+size];pos+=size
        if pos!=len(data):raise ValueError()
    except (ValueError,TypeError,KeyError,UnicodeError):
        raise ValueError('Invalid or duplicate face artwork upload') from None
    return puppet,uploads

def fill(template, uploads):
    if not uploads or any(name not in SLOTS for name in uploads):
        raise ValueError('Select one or more supported blink or mouth slots')
    artwork, records, slots = _records(template)
    for name,data in uploads.items():
        if name not in slots:
            raise ValueError(name+': no supported existing native slot')
        r,original = slots[name]
        if original.getchannel('A').getbbox():
            raise ValueError(name+': existing artwork is not empty; preserved')
        if not 0 < len(data) <= MAX_IMAGE:
            raise ValueError(name+': PNG size exceeds 8 MB')
        try:
            with Image.open(io.BytesIO(data)) as image:
                if image.format!='PNG' or image.size!=original.size or getattr(image,'n_frames',1)!=1:
                    raise ValueError(f'{name}: expected a single {original.width} × {original.height} PNG')
                if image.mode not in ('RGBA','LA') and 'transparency' not in image.info:
                    raise ValueError(name+': PNG must have an alpha channel')
                im=image.convert('RGBA')
        except (OSError, Image.DecompressionBombError) as e:
            raise ValueError(name+': invalid PNG') from e
        if not im.getchannel('A').getbbox():
            raise ValueError(name+': uploaded artwork is transparent')
        fit_layers.set_rgba(r, im)
    revised=fit_layers.rebuild(artwork,records)
    result=puppet_export.export_puppet(template,revised)
    # Check all non-PSD archive members byte for byte, including native
    # geometry, attachment matrices, Walk values, and trigger bindings.
    with zipfile.ZipFile(io.BytesIO(template)) as old, zipfile.ZipFile(io.BytesIO(result)) as new:
        if old.namelist()!=new.namelist() or new.testzip() or any(old.read(n)!=new.read(n) for n in old.namelist() if not n.lower().endswith('.psd')):
            raise ValueError('Native rig preservation check failed')
    parsed=fit_layers.parse(revised)[3]
    before=fit_layers.parse(artwork)[3]
    for a,b in zip(before,parsed):
        if fit_layers.layer_key(a['name']) not in uploads and a['pixels']!=b['pixels']:
            raise ValueError('Unselected artwork changed')
    if fit_layers.parse(artwork)[-1]!=fit_layers.parse(revised)[-1]:
        raise ValueError('Resting PSD composite changed')
    return result

def queue_draft(reference, slot):
    """Queue one opt-in face draft on the existing local ComfyUI service."""
    import comfy_client
    import comfy_workflow
    if slot not in SLOTS or not 0<len(reference)<=MAX_IMAGE:
        raise ValueError('Invalid face draft request')
    try:
        with Image.open(io.BytesIO(reference)) as im:
            if im.format!='PNG' or not 0<im.width*im.height<=MAX_SLOT_PIXELS:
                raise ValueError('Expected a PNG face crop')
            image=im.convert('RGB')
            if max(image.size)<512:
                scale=512/max(image.size)
                image=image.resize(tuple(max(1,round(v*scale)) for v in image.size),Image.Resampling.LANCZOS)
            buf=io.BytesIO();image.save(buf,format='PNG')
    except (OSError,Image.DecompressionBombError) as e:
        raise ValueError('Invalid face reference PNG') from e
    ref=comfy_client.upload_image(buf.getvalue())
    return comfy_client.queue(comfy_workflow.build_face_workflow(ref,slot))
