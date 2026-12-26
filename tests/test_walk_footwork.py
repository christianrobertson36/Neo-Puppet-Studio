import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image, ImageDraw
import comfy_client
from comfy_workflow import WALK_PRESETS
from walk_footwork import WalkCycles, PHASES, leg_guide, correction_graph

def fixture(n=0):
    im=Image.new("RGB",(160,240),"white")
    ImageDraw.Draw(im).rectangle((55+n,20,100+n,225),fill="black")
    b=io.BytesIO();im.save(b,format="PNG");return b.getvalue()

class FootworkTests(unittest.TestCase):
    def test_cycle_geometry_and_second_image(self):
        self.assertEqual(len(set(leg_guide(fixture(),i) for i in range(8))),8)
        for near,far in PHASES:
            self.assertTrue(near[1] or near[2] or far[1] or far[2])
            self.assertTrue(min(near[1],near[2],far[1],far[2])==0)
        for i in range(4):
            self.assertEqual(PHASES[i],PHASES[i+4][::-1])
        graph=correction_graph("frame.png","guide.png","walk-01",12)
        self.assertEqual(graph["5"]["inputs"]["image"],"frame.png")
        self.assertEqual(graph["13"]["inputs"]["image"],"guide.png")
        self.assertEqual(graph["7"]["inputs"]["image2"],["13",0])
        self.assertIn("EDIT ONLY THE LEGS",graph["7"]["inputs"]["prompt"])
    def test_corrected_cycle_snapshots_original(self):
        with tempfile.TemporaryDirectory() as tmp:
            def new():return WalkCycles(tmp,presets=WALK_PRESETS,url_prefix="/walk-cycles",shared_seed=True)
            store=new();graphs=[];uploads=[]
            def upload(data):
                uploads.append(data);return str(len(uploads))+".png"
            def queue(graph):
                graphs.append(graph);return {"prompt_id":str(len(graphs))}
            def history(job):
                return {job:{"status":{"completed":True},"outputs":{"12":{"images":[{"type":"output","filename":job+".png"}]}}}}
            with patch.object(comfy_client,"upload_image",side_effect=upload),patch.object(comfy_client,"queue",side_effect=queue),patch.object(comfy_client,"history",side_effect=history),patch.object(comfy_client,"image",side_effect=lambda name,sub:fixture(int(name.split('.')[0]))):
                parent=store.create(fixture(),"Sid")["id"]
                store.pool.shutdown(wait=True)
                original=[store.file(parent,v+".png").read_bytes() for v in WALK_PRESETS]
                reopened=new();child=reopened.fix_footwork(parent)["id"]
                self.assertNotEqual(child,parent)
                self.assertEqual(reopened.fix_footwork(parent)["id"],child)
                reopened.pool.shutdown(wait=True)
                self.assertEqual(len(graphs),16);self.assertEqual(len(uploads),17)
                self.assertTrue(all(g["7"]["inputs"]["image2"]==["13",0] for g in graphs[8:]))
                self.assertEqual(uploads[1::2],original)
                self.assertEqual([store.file(parent,v+".png").read_bytes() for v in WALK_PRESETS],original)
                self.assertTrue(all(v["state"]=="ready" for v in reopened.get(child)["views"]))
if __name__=="__main__":unittest.main()
