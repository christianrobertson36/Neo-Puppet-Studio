"""Unit checks and optional private-asset native export regression."""
import io
import os
from pathlib import Path
import sys
import unittest
import zipfile
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import native_walk
import puppet_export
import fit_layers
import walk_upgrade
import rig_geometry as rg

def active(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return dict(native_walk.active_puppets(z.read(next(n for n in z.namelist() if n.endswith('/projectdata.rope')))))

class WalkUpgradeTests(unittest.TestCase):
    def test_rehash_tree_and_commit(self):
        header=b"Rope10LMm\x04\xc3\xff\xcf\t"
        frames=[]
        def add(kind,raw):
            sha=rg.object_id(kind,raw)
            frames.append(rg.frame(header,0,kind,sha+rg.number(len(raw))+rg.number(len(raw))+raw))
            return sha
        old=b'Puppet{\nold\n}'
        new=b'Puppet{\nnew\n}'
        blob=add(3,old)
        project=add(2,b"100644 Character\0"+blob)
        tree=add(2,b"40000 ProjectItems\0"+project)
        commit=add(1,b"tree "+tree.hex().encode()+b"\n\nTest")
        frames.append(rg.frame(header,1,1,b"\x0frefs/heads/main"+commit))
        result,mapping=walk_upgrade.rewrite(b''.join(frames),{blob:new})
        self.assertEqual(native_walk.active_puppets(result),[("/ProjectItems/Character",new.decode())])
        self.assertEqual(len(mapping),4)

    @unittest.skipUnless(os.getenv('NEO_TEST_MASTER') and os.getenv('NEO_TEST_PSD'), 'private fixtures not configured')
    def test_production_artwork_with_native_walk(self):
        master=Path(os.environ['NEO_TEST_MASTER']).read_bytes()
        source=Path(os.environ['NEO_TEST_PSD']).read_bytes()
        artwork=puppet_export.master_artwork(master)
        for profile in ('standard','preserve-seams'):
            with self.subTest(profile=profile):
                fitted=fit_layers.fit(artwork,source,profile)
                preserve=profile=='preserve-seams'
                refs={name:r['bounds'] for name,r in fit_layers.pixel_layers(fit_layers.parse(source)[3]).items() if name in ('left arm','right arm','left leg','right leg')} if preserve else None
                normal=puppet_export.export_puppet(master,fitted,allow_geometry=preserve,retarget_geometry=preserve,handle_reference=refs)
                upgraded=walk_upgrade.upgrade(normal)
                self.assertEqual(puppet_export.master_artwork(upgraded),fitted)
                old,new=active(normal),active(upgraded)
                self.assertEqual(old.keys(),new.keys())
                changed=[p for p in old if old[p]!=new[p]]
                self.assertEqual(len(changed),3)
                self.assertTrue(any(p.endswith('/Left Leg') for p in changed))
                self.assertTrue(any(p.endswith('/Right Leg') for p in changed))
                info=native_walk.inspect(upgraded)
                self.assertTrue(info['walk_behavior'])
                self.assertEqual(info['missing_leg_tags'],[])
                self.assertEqual(info['walk_owners'][0]['parameters']['start'],'1')
                self.assertTrue({'LeftToe','RightToe'}.issubset(info['walk_tags']))
                self.assertFalse(info['candidate'])
                with self.assertRaisesRegex(ValueError,'already present'):
                    walk_upgrade.upgrade(upgraded)

if __name__=='__main__':unittest.main()
