import unittest
from scene_animation import build_draft_graph, build_final_graph, SceneAnimator
import tempfile
from pathlib import Path

class Graphs(unittest.TestCase):
    def test_draft(self):
        g = build_draft_graph("x.png", "tiptoe", "NeoScenes/a")
        self.assertEqual(g["8"]["class_type"], "Wan22ImageToVideoLatent")
        self.assertEqual(g["1"]["inputs"]["unet_name"], "wan2.2_ti2v_5B_fp16.safetensors")
    def test_final_dual_expert_lightning(self):
        g = build_final_graph("x.png", "tiptoe", "NeoScenes/b", rife=True, upscale=True)
        self.assertIn("high_noise_14B", g["1"]["inputs"]["unet_name"])
        self.assertIn("low_noise_14B", g["2"]["inputs"]["unet_name"])
        self.assertEqual(g["15"]["inputs"]["end_at_step"], 4)
        self.assertEqual(g["16"]["inputs"]["start_at_step"], 4)
        types = [n["class_type"] for n in g.values()]
        self.assertIn("FrameInterpolate", types)
        self.assertIn("ImageScale", types)
        self.assertEqual(g["8"]["inputs"]["vae_name"], "wan_2.1_vae.safetensors")
    def test_validation(self):
        with tempfile.TemporaryDirectory() as d:
            a = SceneAnimator(Path(d))
            with self.assertRaises(ValueError): a.submit("../etc/passwd.png", "x")
            with self.assertRaises(ValueError): a.submit("Assets/nope.png", "x", quality="ultra")
            with self.assertRaises(ValueError): a.submit("Assets/nope.png", "")

if __name__ == "__main__":
    unittest.main()
