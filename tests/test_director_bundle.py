"""Portable project regression, including safe conflicts and tampered archives."""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
import sys
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import director_bundle as B

def folders(root):
    for name in ('Assets','Scenes','Projects','Audio'): (root/name).mkdir()
def fixture(root):
    folders(root)
    ident='a'*32
    rig='Assets/Rig_'+ident+'.json'
    image='Assets/Rig_'+ident+'.png'
    atlas='Assets/RigFace_'+ident+'.png'
    Image.new('RGBA',(4,8),'red').save(root/image)
    Image.new('RGBA',(1,1),'black').save(root/atlas)
    (root/rig).write_text(json.dumps({'version':1,'id':ident,'image':image,'atlas':atlas,'name':'Fixture','width':4,'height':8}))
    (root/'Audio/Clip_test.bin').write_bytes(b'test-audio')
    project='Projects/Test.json'
    obj={'name':'Fixture','shots':[{'sid':'Hidden','bg':'Slate','items':[{'im':image,'rig':rig}],'audioClips':[{'path':'Audio/Clip_test.bin'}]}]}
    (root/project).write_text(json.dumps(obj))
    (root/'Assets/Unrelated.png').write_bytes(b'not referenced')
    return project,obj

class PackageTests(unittest.TestCase):
    def test_round_trip_reuse_and_no_unrelated_files(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source=root/'source';target=root/'target';source.mkdir();target.mkdir();folders(target)
            project,obj=fixture(source);archive=root/'test.zip'
            manifest=B.export_bundle(source,project,archive)
            self.assertEqual(len(manifest['files']),5)
            first=B.import_bundle(target,archive)
            self.assertEqual(first['added'],4)
            self.assertEqual(json.loads((target/first['project']).read_text()),obj)
            self.assertFalse((target/'Assets/Unrelated.png').exists())
            second=B.import_bundle(target,archive)
            self.assertEqual(second['reused'],4)
            self.assertNotEqual(first['project'],second['project'])
    def test_conflict_rolls_back(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source=root/'source';target=root/'target';source.mkdir();target.mkdir();folders(target)
            project,_=fixture(source);archive=root/'test.zip';B.export_bundle(source,project,archive)
            (target/'Audio/Clip_test.bin').write_bytes(b'different')
            with self.assertRaisesRegex(ValueError,'Existing asset differs'):B.import_bundle(target,archive)
            self.assertEqual(list((target/'Projects').iterdir()),[])
            self.assertEqual(list((target/'Assets').iterdir()),[])
            self.assertEqual((target/'Audio/Clip_test.bin').read_bytes(),b'different')
    def test_tampering_and_traversal(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source=root/'source';target=root/'target';source.mkdir();target.mkdir();folders(target)
            project,_=fixture(source);archive=root/'test.zip';B.export_bundle(source,project,archive)
            for tamper in ('checksum','traversal','duplicate'):
                out=root/(tamper+'.zip')
                with zipfile.ZipFile(archive) as src,zipfile.ZipFile(out,'w') as dst:
                    for name in src.namelist():
                        data=src.read(name)
                        if tamper=='checksum' and name=='Audio/Clip_test.bin':data=b'X'+data[1:]
                        dst.writestr(name,data)
                    if tamper=='traversal':dst.writestr('../escape',b'bad')
                    if tamper=='duplicate':dst.writestr('Audio/Clip_test.bin',b'bad')
                with self.assertRaises(ValueError):B.import_bundle(target,out)
                self.assertEqual(list((target/'Projects').iterdir()),[])
    def test_partner_draft_includes_other_rig_assets(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);project,obj=fixture(root)
            ident='b'*32
            image='Assets/Rig_'+ident+'.png';atlas='Assets/RigFace_'+ident+'.png'
            rig='Assets/Rig_'+ident+'.json'
            Image.new('RGBA',(4,8),'blue').save(root/image)
            Image.new('RGBA',(1,1),'black').save(root/atlas)
            (root/rig).write_text(json.dumps({'version':1,'id':ident,'image':image,'atlas':atlas,'name':'Partner','width':4,'height':8}))
            obj['lyricsDraft']={'partner':rig}
            (root/project).write_text(json.dumps(obj))
            paths=B.dependencies(root,project)
            self.assertTrue({rig,image,atlas}.issubset(paths))
    def test_scene_video_round_trip_and_invalid_type(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source=root/'source';target=root/'target';source.mkdir();target.mkdir();folders(target)
            project,obj=fixture(source);archive=root/'test.zip'
            video='Scenes/Clip_test.mp4'
            (source/video).write_bytes(b'\x00\x00\x00\x18ftypisom'+b'\x00'*20)
            obj['shots'][0].update(scene=video,bg='Custom')
            (source/project).write_text(json.dumps(obj))
            B.export_bundle(source,project,archive)
            first=B.import_bundle(target,archive)
            self.assertEqual((target/video).read_bytes(),(source/video).read_bytes())
            self.assertEqual(json.loads((target/first['project']).read_text()),obj)
            (source/video).write_bytes(b'not a video container')
            B.export_bundle(source,project,archive)
            with self.assertRaisesRegex(ValueError,'Invalid video'):B.import_bundle(target,archive)
            with self.assertRaises(ValueError):B.safe_path('Assets/Bad.mp4')
    def test_missing_dependency(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);project,_=fixture(root)
            (root/'Audio/Clip_test.bin').unlink()
            with self.assertRaisesRegex(ValueError,'Missing package asset'):B.export_bundle(root,project,root/'bad.zip')

if __name__=='__main__':unittest.main()
