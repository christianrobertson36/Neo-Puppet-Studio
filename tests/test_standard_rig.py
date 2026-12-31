import unittest

from PIL import Image, ImageDraw

import standard_rig


def fake_character(w, h):
    img = Image.new("RGBA", (w + 40, h + 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle((20, 20, 20 + w, 20 + h), fill=(200, 120, 80, 255))
    return img


def fake_joints(cx, top, height):
    fr = {"nose": .05, "neck": .10, "right_shoulder": .14,
          "left_shoulder": .14, "right_elbow": .36, "left_elbow": .36,
          "right_wrist": .52, "left_wrist": .52, "right_hip": .55,
          "left_hip": .55, "right_knee": .78, "left_knee": .78,
          "right_ankle": .99, "left_ankle": .99,
          "right_eye": .04, "left_eye": .04,
          "right_ear": .06, "left_ear": .06}
    return {k: (cx, top + f * height) for k, f in fr.items()}


class StandardRigTest(unittest.TestCase):
    def test_two_sizes_same_height_baseline(self):
        heights = []
        for w, h in ((300, 900), (700, 1500)):
            img, joints, extra, info = standard_rig.apply_standard(
                fake_character(w, h), fake_joints(100, 20, h), {})
            box = img.getchannel("A").getbbox()
            heights.append(box[3] - box[1])
            self.assertEqual(box[3], standard_rig.BASELINE_Y)
            self.assertEqual((box[0] + box[2]) // 2,
                             standard_rig.CENTER_X)
            self.assertIn("scale_factor", info)
        self.assertEqual(heights, [standard_rig.TARGET_HEIGHT] * 2)

    def test_template_blend_moves_proportions(self):
        img, joints, extra, info = standard_rig.apply_standard(
            fake_character(300, 900), fake_joints(100, 20, 900), {})
        fr = standard_rig.joint_fractions(joints)
        # detected hip .55 blended 50% toward template .50 -> ~.525
        self.assertAlmostEqual(fr["right_hip"], .525, delta=.02)
        # ankle stays at the feet
        self.assertGreater(fr["right_ankle"], .95)

    def test_place_standard_reports_scale(self):
        img, info = standard_rig.place_standard(fake_character(200, 1000))
        self.assertAlmostEqual(info["scale_factor"],
                               standard_rig.TARGET_HEIGHT / 1001, places=3)
        self.assertEqual(info["placed_height"], standard_rig.TARGET_HEIGHT)


if __name__ == "__main__":
    unittest.main()
