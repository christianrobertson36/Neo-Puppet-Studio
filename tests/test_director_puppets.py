"""Director import regressions, including optional private Adobe fixtures."""
import io
import os
import tempfile
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import director_puppets
import face_slots
import fit_layers

class DirectorPuppetTests(unittest.TestCase):
    def test_pack_positions_and_deduplicate(self):
        rest=Image.new('RGBA',(40,50))
        rest.paste((10,20,30,255),(5,7,35,47))
        layer={'name':'Ah','bounds':(14,10,18,16)}
        mouth=Image.new('RGBA',(6,4),(200,20,40,255))
        empty=Image.new('RGBA',(6,4))
        slots={'ah':(layer,mouth),'ee':(layer,empty)}
        with patch('face_slots._records',return_value=(b'psd',[layer],slots)), patch('fit_layers.neutral_canvas',return_value=rest) as neutral, patch('director_puppets.motion_pack',return_value=None):
            raw,atlas,info=director_puppets.pack(b'test')
            self.assertEqual(neutral.call_args.args[1],[])
            self.assertEqual(Image.open(io.BytesIO(raw)).size,(30,40))
            self.assertEqual(info['patches'],{'ah':{'source':[0,0,6,4],'at':[5,7,6,4]}})
            self.assertEqual(Image.open(io.BytesIO(atlas)).tobytes(),mouth.tobytes())
            self.assertFalse(info['native_motion'])
            with tempfile.TemporaryDirectory() as d:
                first=director_puppets.import_puppet(b'test','Demo',d)
                second=director_puppets.import_puppet(b'test','Other name',d)
                self.assertEqual(first,second)
                self.assertEqual(len(list(Path(d).iterdir())),3)

    def test_failed_publish_rolls_back(self):
        with tempfile.TemporaryDirectory() as d, patch('director_puppets.pack',return_value=(b'a',b'b',{})), patch('director_puppets.motion_pack',return_value=None):
            real=os.link
            def fail_second(src,dst):
                if 'RigFace' in str(dst):raise OSError('simulated failure')
                real(src,dst)
            with patch('os.link',side_effect=fail_second),self.assertRaises(OSError):
                director_puppets.import_puppet(b'test','Demo',d)
            self.assertEqual(list(Path(d).iterdir()),[])

    @unittest.skipUnless(os.getenv('NEO_TEST_MASTER'),'private fixture not configured')
    def test_master_face_artwork(self):
        original=Path(os.environ['NEO_TEST_MASTER']).read_bytes()
        raw,atlas,info=director_puppets.pack(original)
        self.assertEqual(len(info['patches']),13)
        artwork,records,_=face_slots._records(original)
        expected=fit_layers.neutral_canvas(artwork,[r for r in records if fit_layers.layer_key(r['name']) not in face_slots.SLOTS])
        self.assertEqual(Image.open(io.BytesIO(raw)).tobytes(),expected.crop(expected.getbbox()).tobytes())

    @unittest.skipUnless(os.getenv('NEO_TEST_CORRECTED'),'private fixture not configured')
    def test_corrected_walk_import_and_no_invented_face(self):
        path=Path(os.environ['NEO_TEST_CORRECTED'])
        before=path.read_bytes()
        with tempfile.TemporaryDirectory() as d:
            info=director_puppets.import_puppet(before,'Licensing Boss',d)
            self.assertEqual(info['patches'],{})
            self.assertFalse(info['native_motion'])
            self.assertIn('walk',info['motion']['actions'])
            self.assertIn('wave-left',info['motion']['actions'])
            self.assertEqual(len(info['motion']['parts']),5)
            with Image.open(Path(d)/Path(info['motion']['atlas']).name) as atlas:
                self.assertGreater(atlas.height,100)
            self.assertEqual(path.read_bytes(),before)
