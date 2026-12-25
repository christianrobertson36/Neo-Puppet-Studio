"""Regression tests for queuing one reference as five independent view jobs."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import comfy_client
import comfy_workflow

PNG=b"\x89PNG\r\n\x1a\n"+"fixture".encode()

class ViewTests(unittest.TestCase):
    def test_views_upload_once_and_queue_distinct_prompts(self):
        calls=[]
        def request(path,data=None,headers=None):
            calls.append((path,data))
            if path=="/upload/image":return b'{"name":"reference.png","subfolder":"input"}'
            return json.dumps({"prompt_id":str(len(calls))}).encode()
        with patch.object(comfy_client,"request",side_effect=request):
            result=comfy_client.submit_views(PNG)
        self.assertEqual([p for p,_ in calls],["/upload/image"]+["/prompt"]*5)
        self.assertEqual(list(comfy_workflow.VIEW_PRESETS),[v["view"] for v in result["views"]])
        graphs=[json.loads(d)["prompt"] for _,d in calls[1:]]
        self.assertTrue(all(g["5"]["inputs"]["image"]=="input/reference.png" for g in graphs))
        prompts=[g["7"]["inputs"]["prompt"] for g in graphs]
        self.assertEqual(len(set(prompts)),5)
        self.assertIn("directly facing away",prompts[-1])
        self.assertTrue(all("Rotate the whole character" in p for p in prompts))

    def test_partial_failure_does_not_drop_successful_jobs(self):
        count=0
        def request(path,data=None,headers=None):
            nonlocal count
            if path=="/upload/image":return b'{"name":"reference.png"}'
            count+=1
            if count==3:raise OSError("mock failure")
            return json.dumps({"prompt_id":str(count)}).encode()
        with patch.object(comfy_client,"request",side_effect=request):
            result=comfy_client.submit_views(PNG)
        self.assertEqual(len(result["views"]),5)
        self.assertIn("error",result["views"][2])
        self.assertEqual(sum("prompt_id" in v for v in result["views"]),4)

    def test_invalid_reference_is_rejected(self):
        with self.assertRaises(ValueError):
            comfy_client.submit_views(b"not a PNG")

if __name__=="__main__":
    unittest.main()
