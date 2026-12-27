"""Regression tests for artwork-only repair, including optional private fixtures."""
import io
import json
import os
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch
import zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from PIL import Image
import face_slots
import native_walk
import fit_layers
import puppet_export
import walk_upgrade

def png(size, mode='RGBA', color=(40,60,80,255)):
    stream=io.BytesIO()
    Image.new(mode,size,color).save(stream,format='PNG')
    return stream.getvalue()

def envelope(puppet,items):
    m=json.dumps({'puppet_bytes':len(puppet),'images':[{'slot':k,'length':len(v)} for k,v in items]}).encode()
    return struct.pack('>I',len(m))+m+puppet+b''.join(v for k,v in items)

class FaceSlotsTests(unittest.TestCase):
    def test_strict_envelope(self):
        data=envelope(b'puppet',[('ah',b'image'),('left blink',b'blink')])
        self.assertEqual(face_slots.decode_request(data),(b'puppet',{'ah':b'image','left blink':b'blink'}))
        for bad in [data[:-1],data+b'x',b'',envelope(b'puppet',[('ah',b'a'),('ah',b'b')]),envelope(b'puppet',[('torso',b'a')])]:
            with self.subTest(bad=bad[:20]), self.assertRaises(ValueError):
                face_slots.decode_request(bad)

    def test_png_validation_before_archive_write(self):
        for image,error in [(png((5,4)),'expected a single'),(png((4,4),'RGB',(1,2,3)),'alpha channel'),
                            (png((4,4),color=(0,0,0,0)),'transparent'),(b'not a PNG','invalid PNG')]:
            with patch('face_slots._records',return_value=(b'',[],{'ah':({},Image.new('RGBA',(4,4)))})):
                with self.subTest(error=error),self.assertRaisesRegex(ValueError,error):
                    face_slots.fill(b'',{'ah':image})
        with patch('face_slots._records',return_value=(b'',[],{'ah':({},Image.new('RGBA',(4,4),(0,0,0,255)))})):
            with self.assertRaisesRegex(ValueError,'not empty'):
                face_slots.fill(b'',{'ah':png((4,4))})

    def test_local_draft_is_explicit_and_crop_specific(self):
        with patch('comfy_client.upload_image',return_value='neo.png') as upload, patch('comfy_client.queue',return_value={'prompt_id':'test'}) as queue:
            result=face_slots.queue_draft(png((43,50)),'left blink')
            self.assertEqual(result,{'prompt_id':'test'})
            with Image.open(io.BytesIO(upload.call_args.args[0])) as im:
                self.assertEqual(max(im.size),512)
            graph=queue.call_args.args[0]
            self.assertIn('Close the visible eye',graph['7']['inputs']['prompt'])
            self.assertNotIn('Show one complete character',graph['7']['inputs']['prompt'])
            self.assertEqual(graph['5']['inputs']['image'],'neo.png')
            with self.assertRaisesRegex(ValueError,'Invalid face draft'):
                face_slots.queue_draft(png((43,50)),'torso')
            self.assertEqual(queue.call_count,1)

    @unittest.skipUnless(os.getenv('NEO_TEST_CORRECTED'),'private fixture not configured')
    def test_repair_corrected_rig(self):
        original=Path(os.environ['NEO_TEST_CORRECTED']).read_bytes()
        slots=face_slots.inspect(original)['slots']
        self.assertEqual(len(slots),13)
        self.assertTrue(all(s['state']=='empty' for s in slots))
        chosen={'left blink','right blink','ah'}
        # Deliberately synthetic test colours, not production artwork.
        uploads={s['name']:png((s['width'],s['height'])) for s in slots if s['name'] in chosen}
        result=face_slots.fill(original,uploads)
        with zipfile.ZipFile(io.BytesIO(original)) as old,zipfile.ZipFile(io.BytesIO(result)) as new:
            self.assertEqual(old.namelist(),new.namelist())
            for n in old.namelist():
                if not n.lower().endswith('.psd'):
                    self.assertEqual(old.read(n),new.read(n),n)
        before=puppet_export.master_artwork(original);after=puppet_export.master_artwork(result)
        self.assertTrue(puppet_export.compatible_layout(before,after))
        a=fit_layers.pixel_layers(fit_layers.parse(before)[3]);b=fit_layers.pixel_layers(fit_layers.parse(after)[3])
        self.assertEqual(set(k for k in a if a[k]['pixels']!=b[k]['pixels']),chosen)
        self.assertEqual(fit_layers.parse(before)[-1],fit_layers.parse(after)[-1])
        before_info=native_walk.inspect(original);after_info=native_walk.inspect(result)
        self.assertEqual(before_info['body_bindings'],after_info['body_bindings'])
        self.assertEqual(before_info['walk_owners'],after_info['walk_owners'])
        self.assertEqual(after_info['face_artwork']['ah'],'present')
        self.assertEqual(after_info['face_artwork']['ee'],'empty')
        with self.assertRaisesRegex(ValueError,'not empty'):
            face_slots.fill(result,uploads)
        # Existing eye trigger workflow can now create actual layer references.
        triggered=walk_upgrade.add_eye_triggers(result)
        report=native_walk.inspect(triggered)
        self.assertEqual(report['body_bindings'],before_info['body_bindings'])
        self.assertEqual(report['walk_owners'],before_info['walk_owners'])
        self.assertEqual(report['unresolved_trigger_references'],[])
        self.assertEqual(len(report['trigger_groups']),1)
