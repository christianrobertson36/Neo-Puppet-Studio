import io
import os
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

import universal_import as ui

JOINTS = {
    'nose': (543, 210), 'neck': (543, 360),
    'right_shoulder': (430, 470), 'right_elbow': (300, 620),
    'right_wrist': (170, 800), 'left_shoulder': (660, 470),
    'left_elbow': (790, 620), 'left_wrist': (920, 800),
    'right_hip': (470, 860), 'right_knee': (440, 1120),
    'right_ankle': (430, 1330), 'left_hip': (620, 860),
    'left_knee': (650, 1120), 'left_ankle': (660, 1330),
    'right_eye': (505, 190), 'left_eye': (580, 190),
    'right_ear': (460, 230), 'left_ear': (630, 230),
}


def character_png():
    im = Image.new('RGBA', (1086, 1448))
    d = ImageDraw.Draw(im)
    d.ellipse((430, 60, 660, 390), fill=(230, 180, 150, 255))
    d.polygon([(400, 430), (690, 430), (660, 900), (430, 900)],
              fill=(40, 40, 90, 255))
    for side in ('left', 'right'):
        d.line([JOINTS[side + '_shoulder'], JOINTS[side + '_elbow'],
                JOINTS[side + '_wrist']], fill=(40, 40, 90, 255), width=90)
        d.line([JOINTS[side + '_hip'], JOINTS[side + '_knee'],
                JOINTS[side + '_ankle']], fill=(70, 90, 140, 255), width=110)
    buf = io.BytesIO()
    im.save(buf, format='PNG')
    return buf.getvalue()


class UniversalImportTests(unittest.TestCase):
    def test_parse_openpose_payload(self):
        flat = []
        for name in ('nose', 'neck', 'right_shoulder', 'right_elbow',
                     'right_wrist', 'left_shoulder', 'left_elbow',
                     'left_wrist', 'right_hip', 'right_knee', 'right_ankle',
                     'left_hip', 'left_knee', 'left_ankle', 'right_eye',
                     'left_eye', 'right_ear', 'left_ear'):
            flat += [*JOINTS[name], 0.9]
        joints, confidence, _ = ui.parse_keypoints(
            {'outputs': {'4': {'text': [str({'people': [
                {'pose_keypoints_2d': flat}]})]}}})
        self.assertEqual(joints['left_knee'], JOINTS['left_knee'])
        self.assertGreater(confidence['neck'], 0.8)

    def test_segment_layers_cover_body(self):
        image = ui.normalize(ui.cutout(Image.open(io.BytesIO(character_png())))[0],
                             (1086, 1448))
        layers = ui.segment(image, JOINTS, {})
        for name in ('face background', 'torso', 'left arm', 'right arm',
                     'left leg', 'right leg'):
            self.assertIsNotNone(layers[name].getchannel('A').getbbox(), name)

    def test_cutout_removes_white_background(self):
        im = Image.new('RGBA', (100, 100), (255, 255, 255, 255))
        ImageDraw.Draw(im).ellipse((25, 25, 75, 75), fill=(200, 0, 0, 255))
        out, warnings, stats = ui.cutout(im)
        self.assertEqual(out.getpixel((0, 0))[3], 0)
        self.assertTrue(warnings)

    def test_cutout_keeps_enclosed_white(self):
        im = Image.new('RGBA', (200, 200), (255, 255, 255, 255))
        d = ImageDraw.Draw(im)
        d.ellipse((50, 50, 150, 150), fill=(40, 40, 90, 255))
        d.ellipse((85, 85, 115, 115), fill=(255, 255, 255, 255))  # eye
        out, warnings, stats = ui.cutout(im)
        self.assertEqual(out.getpixel((0, 0))[3], 0)
        self.assertEqual(out.getpixel((100, 100))[3], 255)

    def test_cutout_removes_noisy_bg_and_shadow_keeps_eye(self):
        # Bootneck regression: near-white noisy background, pale grey
        # shadow wedge touching the subject, enclosed white eye.
        import random
        random.seed(7)
        im = Image.new('RGBA', (200, 200), (254, 254, 254, 255))
        px = im.load()
        for y in range(200):
            for x in range(200):
                v = random.randint(250, 255)
                px[x, y] = (v, v - random.randint(0, 6), v, 255)
        d = ImageDraw.Draw(im)
        d.ellipse((55, 165, 150, 195), fill=(212, 204, 198, 255))  # shadow
        d.ellipse((50, 40, 150, 180), fill=(90, 95, 60, 255))      # body
        d.ellipse((85, 75, 115, 105), fill=(255, 255, 255, 255))    # eye
        out, warnings, stats = ui.cutout(im)
        self.assertEqual(out.getpixel((0, 0))[3], 0)
        self.assertEqual(out.getpixel((100, 190))[3], 0)   # shadow gone
        self.assertEqual(out.getpixel((100, 90))[3], 255)  # eye kept
        self.assertEqual(out.getpixel((100, 150))[3], 255) # body kept

    def test_clean_alpha_removes_stray_fragment(self):
        im = Image.new('RGBA', (400, 600))
        d = ImageDraw.Draw(im)
        d.ellipse((150, 50, 250, 180), fill=(200, 150, 120, 255))
        d.rectangle((170, 180, 230, 500), fill=(40, 40, 90, 255))
        d.ellipse((10, 540, 60, 590), fill=(255, 0, 0, 200))  # fragment
        d.ellipse((255, 300, 300, 345), fill=(0, 200, 0, 255))  # prop
        d.rectangle((0, 0, 400, 8), fill=(255, 255, 255, 40))  # fringe
        out, stats = ui.clean_alpha(im)
        self.assertEqual(out.getpixel((35, 565))[3], 0)
        self.assertEqual(out.getpixel((277, 322))[3], 255)
        self.assertEqual(out.getchannel('A').getbbox(), (150, 50, 301, 501))
        self.assertGreaterEqual(stats['components_removed'], 1)

    def _rope(self, puppet):
        import native_walk, zipfile
        with zipfile.ZipFile(io.BytesIO(puppet)) as z:
            rope = [n for n in z.namelist()
                    if n.endswith('/projectdata.rope')][0]
            return dict(native_walk.active_puppets(z.read(rope)))

    def test_full_import_front_no_walk_2x(self):
        master_path = os.environ.get('NEO_MASTER_RIG', '/tmp/NeoStudio/MasterRig.puppet')
        if not Path(master_path).exists():
            self.skipTest('MasterRig.puppet fixture not supplied')
        result = ui.import_character(
            character_png(), 'TestChar', Path(master_path).read_bytes(),
            detect=lambda b: (JOINTS, {k: 0.9 for k in JOINTS}, {}),
            view='front', upscale=False)
        self.assertTrue(result['psd'].startswith(b'8BPS'))
        self.assertFalse(result['report']['validation']['blocking'])
        # 2x export canvas, character fills the height.
        self.assertEqual(result['report']['canvas'], [2172, 2896])
        import struct
        self.assertEqual(struct.unpack('>II', result['psd'][14:22]),
                         (2896, 2172))
        old = self._rope(result['puppet'])
        # Front view: no Walk tags or behaviour anywhere in the rope.
        self.assertFalse(any('Adobe.Walk' in t for t in old.values()))
        # No pupils/fixed tags: Eye Gaze + Handle Fixer removed from root.
        self.assertNotIn('Adobe.EyeGaze.js', result['report']['root_behaviors'])
        self.assertNotIn('Adobe.HandleFixer.js',
                         result['report']['root_behaviors'])
        self.assertEqual(result['report']['walk_tags'], [])
        self.assertFalse(result['report']['walk_behavior'])
        for side in ('Left', 'Right'):
            arm = [t for p, t in old.items() if p.endswith('/' + side + ' Arm')][0]
            leg = [t for p, t in old.items() if p.endswith('/' + side + ' Leg')][0]
            eye = [t for p, t in old.items() if p.endswith('/' + side + ' Eye')][0]
            # Idle/drag rigging stays: draggables, sticks, eye tags.
            self.assertIn('Adobe.Dragger.Draggable', arm)
            self.assertIn('Adobe.Dragger.Draggable', leg)
            self.assertIn('Neo Upper Arm Stick', arm)
            self.assertIn('Neo Thigh Stick', leg)
            self.assertIn('Adobe.Face.' + side + 'Eye', eye)
        mouth = [t for p, t in old.items() if p.endswith('/Mouth')][0]
        self.assertIn('Adobe.LipSynch.Ah', mouth)
        # Standard trigger set authored natively with key presses.
        groups = {g['name']: g
                  for g in result['report']['triggers']['groups']}
        self.assertEqual(set(groups), {'Neo Eyes', 'Head Direction',
                                       'Left Arm', 'Right Arm',
                                       'Expression', 'Legs'})
        by_key = {}
        for g in groups.values():
            for t in g['triggers']:
                by_key.setdefault(t['key'], []).append(t)
        for key in '1234567QADTG HOKMUPSBN'.replace(' ', ''):
            self.assertIn(key, by_key, key)
        # Every pose/expression/head trigger has a real layer target.
        for name in ('Wave', 'Point Left', 'Point Right', 'Thumbs Up',
                     'Angry', 'Happy', 'Shocked', 'Sarcastic',
                     'Hold Mic', 'Hold Pint', 'Hold Phone', 'Sit',
                     'Quarter Left', 'Profile Right', 'Head Down',
                     'Closed eyes'):
            targets = [t['targets'] for g in groups.values()
                       for t in g['triggers'] if t['name'] == name]
            self.assertTrue(targets and targets[0], name)
        for layer in ('wave arm', 'sit legs', 'angry expression', 'smile',
                      'head profile left'):
            self.assertIn(layer, result['report']['layers'])
        # Bootneck regression: trigger layers must exist in the Skin
        # tree (Ch: "couldn't find required item .../Body/Wave Arm")
        # and no Sid template path may survive in another character.
        import universal_triggers as ut, zipfile
        summary = ut.validate_skin_bindings(result['puppet'],
                                            result['psd'])
        self.assertEqual(summary['gathered_psd'], 'TestChar.psd')
        with zipfile.ZipFile(io.BytesIO(result['puppet'])) as z:
            self.assertIn('Ch Media/Gathered Media/TestChar.psd',
                          z.namelist())
            self.assertFalse(any('sindey' in n or 'Sidpng' in n
                                 for n in z.namelist()))
        self.assertFalse(any('sindey' in p or 'Sidpng' in p
                             or 'Sid Victorious' in p for p in old))
        self.assertTrue(any(p.endswith('/TestChar') for p in old))
        # Torso must not stretch to the feet (fragment/leftover bug).
        torso = result['report']['layer_bounds']['torso']
        self.assertLess(torso[2], 2896 * 0.75)

    def test_full_import_side_walk_tags(self):
        master_path = os.environ.get('NEO_MASTER_RIG', '/tmp/NeoStudio/MasterRig.puppet')
        if not Path(master_path).exists():
            self.skipTest('MasterRig.puppet fixture not supplied')
        side_joints = dict(JOINTS)
        # Profile: far-side joints close behind near-side joints.
        for near, far in (('left_shoulder', 'right_shoulder'),
                          ('left_elbow', 'right_elbow'),
                          ('left_wrist', 'right_wrist'),
                          ('left_hip', 'right_hip'),
                          ('left_knee', 'right_knee'),
                          ('left_ankle', 'right_ankle'),
                          ('left_eye', 'right_eye'),
                          ('left_ear', 'right_ear')):
            x, y = JOINTS[near]
            side_joints[far] = (x - 35, y + 6)
        result = ui.import_character(
            character_png(), 'TestChar', Path(master_path).read_bytes(),
            detect=lambda b: (side_joints, {k: 0.9 for k in JOINTS}, {}),
            view='side-right', upscale=False)
        self.assertFalse(result['report']['validation']['blocking'])
        old = self._rope(result['puppet'])
        # Walk must be bound to the ROOT puppet (Ch Rig panel list),
        # not a nested group, and unsupported behaviours are gone.
        roots = [p for p, t in old.items()
                 if '_isRootInPuppetFile = true' in t]
        self.assertEqual(len(roots), 1)
        self.assertIn('Adobe.Walk.js', result['report']['root_behaviors'])
        self.assertEqual(result['report']['walk_owner'], roots[0])
        self.assertNotIn('Adobe.EyeGaze.js', result['report']['root_behaviors'])
        self.assertNotIn('Adobe.HandleFixer.js',
                         result['report']['root_behaviors'])
        self.assertEqual(result['report']['duplicate_walk_tags'], [])
        self.assertEqual(result['report']['walk_params'].get('start'), 1)
        body = [t for p, t in old.items() if p.endswith('/Body')][0]
        for side in ('Left', 'Right'):
            arm = [t for p, t in old.items() if p.endswith('/' + side + ' Arm')][0]
            leg = [t for p, t in old.items() if p.endswith('/' + side + ' Leg')][0]
            # Body owns Shoulder/Hip; limb origins must not duplicate them
            # (Ch: "handle tagged as Shoulder/Hip is not being used").
            self.assertIn('Adobe.Walk.' + side + 'Shoulder', body)
            self.assertIn('Adobe.Walk.' + side + 'Hip', body)
            self.assertNotIn('Adobe.Walk.' + side + 'Shoulder', arm)
            self.assertNotIn('Adobe.Walk.' + side + 'Hip', leg)
            for tag in ('Elbow', 'Wrist'):
                self.assertIn('Adobe.Walk.' + side + tag, arm)
            for tag in ('Knee', 'Ankle', 'Heel', 'Toe'):
                self.assertIn('Adobe.Walk.' + side + tag, leg)
        self.assertIn('Adobe.Walk.Waist', body)
        self.assertIn('Adobe.Walk.Neck', body)

    def test_job_rejects_unsafe_asset(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            importer = ui.UniversalImporter(folder)
            with self.assertRaises(ValueError):
                importer.submit('../etc/passwd.png', 'X')


if __name__ == '__main__':
    unittest.main()
