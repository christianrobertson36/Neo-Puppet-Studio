import os
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import native_walk

class ReferenceAuditTests(unittest.TestCase):
    def test_empty_reference(self):
        report=native_walk.authored_structure([('/ProjectItems/Example','Puppet{\n}')])
        self.assertEqual(report,{'walk_anatomy':[],'trigger_groups':[],'unresolved_trigger_references':[]})

    @unittest.skipUnless(os.getenv('NEO_TEST_JET'),'private reference not configured')
    def test_uploaded_jet(self):
        report=native_walk.inspect(Path(os.environ['NEO_TEST_JET']).read_bytes())
        self.assertTrue(report['walk_behavior'])
        self.assertFalse(report['two_body_views_detected'])
        self.assertEqual(len(report['trigger_groups']),4)
        keys={t['key'] for g in report['trigger_groups'] for t in g['triggers']}
        self.assertEqual(keys,set('12QWERTYZXCB'))
        self.assertEqual(report['unresolved_trigger_references'],[])
        body=next(a for a in report['walk_anatomy'] if a['path'].endswith('/Body'))
        self.assertTrue({'LeftHip','RightHip','LeftShoulder','RightShoulder','Neck','Waist'}.issubset(body['tags']))

if __name__=='__main__':unittest.main()
