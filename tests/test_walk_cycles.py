import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image
from character_views import CharacterViews
from comfy_workflow import WALK_PRESETS
import comfy_client

def png(color):
    stream=io.BytesIO()
    Image.new("RGB",(32,48),color).save(stream,format="PNG")
    return stream.getvalue()

class WalkTests(unittest.TestCase):
    def test_eight_phases_same_reference_seed_and_regenerate(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=CharacterViews(tmp,presets=WALK_PRESETS,url_prefix="/walk-cycles",shared_seed=True)
            graphs=[]
            def queue(graph):
                graphs.append(graph)
                return {"prompt_id":str(len(graphs))}
            def history(job):
                return {job:{"status":{"completed":True},"outputs":{"12":{"images":[{"type":"output","filename":job+".png"}]}}}}
            source=png("white")
            with patch.object(comfy_client,"upload_image",return_value="side.png") as upload,patch.object(comfy_client,"queue",side_effect=queue),patch.object(comfy_client,"history",side_effect=history),patch.object(comfy_client,"image",side_effect=lambda name,sub:png((int(name.split('.')[0])*20,0,0))):
                cycle=store.create(source,"Sid")
                store.pool.shutdown(wait=True)
                key=cycle["id"]
                self.assertEqual(len(graphs),8)
                self.assertEqual(upload.call_count,1)
                self.assertEqual(len({g["10"]["inputs"]["seed"] for g in graphs}),1)
                self.assertEqual(len({g["7"]["inputs"]["prompt"] for g in graphs}),8)
                self.assertTrue(all(g["5"]["inputs"]["image"]=="side.png" for g in graphs))
                record=store.get(key)
                self.assertTrue(all(v["state"]=="ready" and v["url"].startswith("/walk-cycles/") for v in record["views"]))
                resumed=CharacterViews(tmp,presets=WALK_PRESETS,url_prefix="/walk-cycles",shared_seed=True)
                resumed.retry(key,"walk-04",regenerate=True)
                resumed.pool.shutdown(wait=True)
                self.assertEqual(len(graphs),9)
                self.assertNotEqual(graphs[-1]["10"]["inputs"]["seed"],graphs[0]["10"]["inputs"]["seed"])
                self.assertEqual(resumed.get(key)["views"][3]["attempt"],1)
                self.assertTrue(all(v["state"]=="ready" for v in resumed.get(key)["views"]))
if __name__=="__main__":unittest.main()
