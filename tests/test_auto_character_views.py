import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image
from character_views import CharacterViews, VIEW_PRESETS
import comfy_client

def png():
    b=io.BytesIO()
    Image.new("RGBA",(32,48),(100,150,200,255)).save(b,format="PNG")
    return b.getvalue()

class AutoViewsTests(unittest.TestCase):
    def test_persistent_views_deduplicate_and_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=CharacterViews(tmp)
            source=png()
            queued=[]
            def queue(graph):
                queued.append(graph)
                if len(queued)==3:raise OSError("mock failure")
                return {"prompt_id":str(len(queued))}
            def history(job):
                return {job:{"status":{"completed":True},"outputs":{"test":{"images":[{"type":"output","filename":"pose_1_.png","subfolder":"NeoPuppet"}]}}}}
            with patch.object(comfy_client,"upload_image",return_value="reference.png") as upload, patch.object(comfy_client,"queue",side_effect=queue),patch.object(comfy_client,"history",side_effect=history),patch.object(comfy_client,"image",return_value=source):
                record=store.create(source,"Sid")
                key=record["id"]
                self.assertEqual(store.create(source,"Sid again")["id"],key)
                store.pool.shutdown(wait=True)
                self.assertEqual(len(queued),5)
                self.assertEqual(upload.call_count,1)
                result=store.get(key)
                self.assertEqual(sum(v["state"]=="ready" for v in result["views"]),4)
                failure=next(v for v in result["views"] if v["state"]=="error")
                # Re-open on a fresh process/store; retry only the failed view.
                reopened=CharacterViews(tmp)
                self.assertEqual(reopened.list()[0]["id"],key)
                reopened.retry(key,failure["view"])
                reopened.pool.shutdown(wait=True)
                self.assertEqual(len(queued),6)
                self.assertTrue(all(v["state"]=="ready" for v in reopened.get(key)["views"]))
                for view in VIEW_PRESETS:
                    self.assertEqual(reopened.file(key,view+".png").read_bytes(),source)
    def test_invalid_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=CharacterViews(tmp)
            with self.assertRaises(OSError):store.create(b"not a png","Invalid")
            with self.assertRaises(ValueError):store.file("../","reference.png")
            store.pool.shutdown()
if __name__=="__main__":unittest.main()
