"""Existing rig operations must not alter geometry or claim empty facial art."""
import io
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import native_walk
import walk_upgrade
import puppet_export
from PIL import Image

def active(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return dict(native_walk.active_puppets(z.read(next(n for n in z.namelist() if n.endswith('/projectdata.rope')))))

class ExistingRigTests(unittest.TestCase):
    def test_artwork_status(self):
        records=[dict(name='Left Blink',bounds=(0,0,2,2)),dict(name='Right Blink',bounds=(0,0,2,2)),
                 dict(name='Neutral',bounds=(0,0,2,2)),dict(name='Neutral',bounds=(0,0,2,2))]
        with patch('fit_layers.parse',return_value=(None,None,None,records,None,None)), patch('fit_layers.rgba',side_effect=[Image.new('RGBA',(2,2),(0,0,0,255)),Image.new('RGBA',(2,2),(0,0,0,0))]):
            status=native_walk.face_artwork(b'')
        self.assertEqual(status['left blink'],'present')
        self.assertEqual(status['right blink'],'empty')
        self.assertEqual(status['neutral'],'ambiguous')
        self.assertEqual(status['ah'],'missing')

    def test_empty_blinks_rejected_before_rewrite(self):
        with patch('puppet_export.master_artwork',return_value=b''),patch('native_walk.face_artwork',return_value={'left blink':'empty','right blink':'empty'}):
            with self.assertRaisesRegex(ValueError,'real closed-eye artwork'):
                walk_upgrade.add_eye_triggers(b'')

    @unittest.skipUnless(os.getenv('NEO_TEST_MASTER'),'private fixture not configured')
    def test_existing_master_eye_triggers_preserve_other_native_objects(self):
        original=Path(os.environ['NEO_TEST_MASTER']).read_bytes()
        revised=walk_upgrade.add_eye_triggers(original)
        self.assertEqual(puppet_export.master_artwork(original),puppet_export.master_artwork(revised))
        before,after=active(original),active(revised)
        self.assertEqual(before.keys(),after.keys())
        changed=[p for p in before if before[p]!=after[p]]
        self.assertEqual(len(changed),3)
        for side in ('Left','Right'):
            p=next(p for p in changed if p.endswith('/'+side+' Eye'))
            self.assertEqual(after[p].replace('\t\t\t\t\t\t["Tg1-Neo Eyes/Tr2-Blink"] = true,\n',''),before[p])
        info=native_walk.inspect(revised)
        self.assertEqual(info['body_bindings'],native_walk.inspect(original)['body_bindings'])
        self.assertEqual(info['unresolved_trigger_references'],[])
        with self.assertRaisesRegex(ValueError,'Existing triggers'):
            walk_upgrade.add_eye_triggers(revised)

    def test_gentle_parameters_are_idempotent(self):
        old=walk_upgrade.WALK
        new=walk_upgrade.gentle_walk_params(old)
        self.assertIn('toeBend = {\n'+'\t'*7+'value = 0,',new)
        self.assertIn('pinFeet = {\n'+'\t'*7+'value = false,',new)
        self.assertEqual(walk_upgrade.gentle_walk_params(new),new)
        with self.assertRaisesRegex(ValueError,'parameter block'):
            walk_upgrade.gentle_walk_params('')
    
    @unittest.skipUnless(os.getenv('NEO_TEST_ORIGINAL_WALK'),'private fixture not configured')
    def test_gentle_walk_keeps_native_geometry(self):
        original=Path(os.environ['NEO_TEST_ORIGINAL_WALK']).read_bytes()
        revised=walk_upgrade.apply_gentle_walk(original)
        before,after=active(original),active(revised)
        self.assertEqual(before.keys(),after.keys())
        changed=[p for p in before if before[p]!=after[p]]
        self.assertEqual(len(changed),1)
        self.assertEqual(after[changed[0]],walk_upgrade.gentle_walk_params(before[changed[0]]))
        info=native_walk.inspect(revised)
        self.assertEqual(info['walk_owners'][0]['parameters'],walk_upgrade.GENTLE_WALK)
        self.assertEqual(info['body_bindings'],native_walk.inspect(original)['body_bindings'])
        self.assertEqual(puppet_export.master_artwork(original),puppet_export.master_artwork(revised))
        self.assertEqual(walk_upgrade.apply_gentle_walk(revised),revised)

    @unittest.skipUnless(os.getenv('NEO_TEST_CORRECTED'),'private fixture not configured')
    def test_corrected_walk_reference(self):
        original=Path(os.environ['NEO_TEST_CORRECTED']).read_bytes()
        info=native_walk.inspect(original)
        self.assertEqual(info['walk_owners'][0]['parameters']['strideLength'],'49')
        self.assertEqual(info['walk_owners'][0]['parameters']['pinFeet'],'false')
        self.assertEqual(info['walk_owners'][0]['parameters']['toeBend'],'0')
        bindings=info['body_bindings'][0]['bindings']
        self.assertEqual([b['layer'] for b in bindings],['Body','Left Leg','Right Leg','Left Arm','Torso','Right Arm'])
        for b in bindings:
            if b['layer'].endswith(' Leg'):
                self.assertEqual((b['attach_binding'],b['attach_handle']),('B1','origin'))
        self.assertEqual(info['face_artwork']['neutral'],'present')
        self.assertEqual(info['face_artwork']['left blink'],'empty')
        self.assertEqual(info['trigger_groups'],[])
        with self.assertRaisesRegex(ValueError,'real closed-eye artwork'):
            walk_upgrade.add_eye_triggers(original)
