import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import rig_geometry as rg
import native_walk

class ActiveNativeTests(unittest.TestCase):
    def test_ignore_obsolete_behavior_object(self):
        header=b"Rope10LMm\x04\xc3\xff\xcf\t";records=[]
        def object_(kind,data):
            digest=rg.object_id(kind,data)
            payload=digest+rg.number(len(data))+rg.number(len(data))+data
            records.append(rg.frame(header,0,kind,payload))
            return digest
        object_(3,b'Puppet{\nold Adobe.Walk.js\n}')
        current=object_(3,b'Puppet{\ncurrent\n}')
        project=object_(2,b"100644 Character\0"+current)
        root=object_(2,b"40000 ProjectItems\0"+project)
        commit=object_(1,b"tree "+root.hex().encode()+b"\n\nTest")
        records.append(rg.frame(header,1,1,b"\x0frefs/heads/main"+commit))
        self.assertEqual(native_walk.active_puppets(b"".join(records)),[("/ProjectItems/Character","Puppet{\ncurrent\n}")])
    def test_invalid_native_file(self):
        with self.assertRaises(ValueError):native_walk.active_puppets(b"not a Rope10 log")
if __name__=="__main__":unittest.main()
