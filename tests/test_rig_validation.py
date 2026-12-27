import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import rig_validation
import fit_layers

class RigValidationTests(unittest.TestCase):
    def test_overlap_and_near_contact(self):
        a=((0,0,10,10),Image.new('L',(10,10),255))
        b=((8,0,18,10),Image.new('L',(10,10),255))
        c=((10,0,20,10),Image.new('L',(10,10),255))
        d=((16,0,26,10),Image.new('L',(10,10),255))
        self.assertEqual(rig_validation._mask_overlap(a,b),20)
        self.assertEqual(rig_validation._mask_overlap(a,c),0)
        self.assertGreater(rig_validation._mask_overlap(a,c,4),0)
        self.assertEqual(rig_validation._mask_overlap(a,d,4),0)
        self.assertTrue(rig_validation._near(a,5,5))
        self.assertFalse(rig_validation._near(a,20,20))

    def test_summary_prioritizes_warnings_and_never_calls_visual_verified(self):
        result={'kind':'psd','issues':[],'note':'Not a motion test'}
        for i in range(15):rig_validation.issue(result,'info','note',str(i))
        rig_validation.issue(result,'warning','gap','A gap')
        rig_validation.issue(result,'error','blank','Blank')
        rig_validation.finish(result)
        out=rig_validation.summary(result,2)
        self.assertEqual([i['severity'] for i in out['issues']],['error','warning'])
        self.assertEqual(out['more'],15)
        self.assertTrue(out['blocking'])

    @unittest.skipUnless(os.getenv('NEO_TEST_PSD'),'private fixture not configured')
    def test_production_psd_has_real_face_and_unoverlapped_seams(self):
        data=Path(os.environ['NEO_TEST_PSD']).read_bytes()
        r=rig_validation.inspect_psd(data)
        self.assertEqual(r['layers']['left eyeball']['state'],'present')
        self.assertEqual(r['layers']['neutral']['state'],'present')
        self.assertFalse(r['blocking'])
        self.assertTrue(all(s['solid_overlap_pixels']==0 for s in r['seams'].values()))
        self.assertTrue(any(i['code']=='seam-overlap' for i in r['issues']))

    @unittest.skipUnless(os.getenv('NEO_TEST_PSD'),'private fixture not configured')
    def test_duplicate_neutral_and_empty_face_detected(self):
        data=Path(os.environ['NEO_TEST_PSD']).read_bytes()
        records=fit_layers.parse(data)[3];layers=fit_layers.pixel_layers(records)
        fit_layers.set_rgba(layers['ah'],fit_layers.rgba(layers['neutral']))
        blink=fit_layers.rgba(layers['left blink'])
        fit_layers.set_rgba(layers['left blink'],Image.new('RGBA',blink.size))
        changed=fit_layers.rebuild(data,records)
        audit=rig_validation.inspect_psd(changed)
        self.assertTrue(any(i['code']=='neutral-duplicates' and 'ah' in i['message'] for i in audit['issues']))
        self.assertEqual(audit['layers']['left blink']['state'],'empty')

    @unittest.skipUnless(os.getenv('NEO_TEST_CORRECTED'),'private fixture not configured')
    def test_corrected_walk_flags_missing_face_and_preserves_motion(self):
        file=Path(os.environ['NEO_TEST_CORRECTED']);original=file.read_bytes()
        r=rig_validation.inspect_puppet(original)
        self.assertTrue(r['native_walk'])
        self.assertEqual(r['layers']['neutral']['state'],'present')
        self.assertEqual(r['layers']['left blink']['state'],'empty')
        self.assertTrue(any(i['code']=='viseme-slots' for i in r['issues']))
        self.assertIn('walk',r['director_actions'])
        self.assertIn('point-left',r['director_actions'])
        self.assertIn('Neo Ankle',r['joints']['left leg'])
        self.assertFalse(r['blocking'])
        self.assertEqual(file.read_bytes(),original)

    @unittest.skipUnless(os.getenv('NEO_TEST_MASTER'),'private fixture not configured')
    def test_unmodified_front_master_not_claimed_walk_ready(self):
        r=rig_validation.inspect_puppet(Path(os.environ['NEO_TEST_MASTER']).read_bytes())
        self.assertNotIn('walk',r['director_actions'])
        self.assertIn('wave-left',r['director_actions'])
        self.assertEqual(r['layers']['right eyeball']['state'],'missing')
        self.assertTrue(any(i['code']=='eye-baked' for i in r['issues']))
        self.assertFalse(r['blocking'])
