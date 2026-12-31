import sys, tempfile, unittest, wave
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
import mouth_rig

try:
    import numpy as np
    from PIL import Image
except ImportError:
    np = None


class Visemes(unittest.TestCase):
    def test_char_mapping(self):
        self.assertEqual(mouth_rig.viseme_for_char('m'), 'closed')
        self.assertEqual(mouth_rig.viseme_for_char('o'), 'o')
        self.assertEqual(mouth_rig.viseme_for_char('f'), 'teeth')
        self.assertEqual(mouth_rig.viseme_for_char('a'), 'open')

    def test_silence_closes_mouth(self):
        viseme, openness = mouth_rig.mouth_state('hello there', 0.3, 0.0)
        self.assertEqual((viseme, openness), ('closed', 0.0))

    def test_loud_vowel_opens(self):
        viseme, openness = mouth_rig.mouth_state('aaaa', 0.5, 1.0)
        self.assertEqual(viseme, 'open')
        self.assertGreater(openness, 0.7)


class Anchors(unittest.TestCase):
    def test_validate_anchor(self):
        a = mouth_rig.validate_anchor(
            {'x': 0.5, 'y': 0.3, 'w': 0.05, 'view': 'profile-left',
             'eyes': {'x': 0.5, 'y': 0.22, 'w': 0.04}})
        self.assertEqual(a['view'], 'profile-left')
        self.assertEqual(a['patch_scale'], 1.0)

    def test_rejects_bad_view(self):
        with self.assertRaises(ValueError):
            mouth_rig.validate_anchor(
                {'x': 0.5, 'y': 0.3, 'w': 0.05, 'view': 'back'})

    def test_rejects_out_of_range(self):
        with self.assertRaises(ValueError):
            mouth_rig.validate_anchor({'x': 1.5, 'y': 0.3, 'w': 0.05})


@unittest.skipIf(np is None, 'numpy required')
class DetectionAndTracking(unittest.TestCase):
    def test_detect_anchor_on_skin_blob(self):
        im = Image.new('RGB', (400, 400), (40, 60, 90))
        from PIL import ImageDraw
        d = ImageDraw.Draw(im)
        d.ellipse([150, 60, 250, 210], fill=(232, 178, 148))  # clay face
        a = mouth_rig.detect_anchor(im)
        self.assertAlmostEqual(a['x'], 0.5, delta=0.08)
        self.assertGreater(a['y'], 0.3)
        self.assertLess(a['y'], 0.6)

    def test_tracker_follows_moving_patch(self):
        rng = np.random.default_rng(7)
        base = (rng.random((240, 320, 3)) * 255).astype(np.uint8)
        anchor = {'x': 0.5, 'y': 0.55, 'w': 0.08, 'view': 'front',
                  'eyes': {'x': 0.5, 'y': 0.4, 'w': 0.07}}
        tracker = mouth_rig.AnchorTracker(base, anchor)
        moved = np.roll(base, shift=(4, 6), axis=(0, 1))
        x, y = tracker.update(moved)
        self.assertGreater(x, 0.5 * 320 + 2)
        self.assertGreater(y, 0.55 * 240 + 1)

    def test_draw_mouth_all_views(self):
        arr = np.full((300, 400, 3), (230, 180, 150), dtype=np.uint8)
        for view in mouth_rig.VIEWS:
            for viseme in mouth_rig.VISEMES:
                frame = Image.fromarray(arr).convert('RGBA')
                mouth_rig.draw_mouth(frame, 200, 160, 60, view, viseme, 0.8,
                                     arr=arr)
                mouth_rig.draw_eyes(frame, 200, 100, 70, view,
                                    blink=False, stabilise=True, arr=arr)
                mouth_rig.draw_eyes(frame, 200, 100, 70, view,
                                    blink=True, arr=arr)


class Spec(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.work = Path(self.t.name)
        for d in ('Scenes', 'Audio', 'Exports'):
            (self.work / d).mkdir()
        (self.work / 'Scenes/a.mp4').write_bytes(b'x')
        with wave.open(str(self.work / 'Audio/d.wav'), 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000)
            w.writeframes(b'\x00\x10' * 4800)

    def tearDown(self):
        self.t.cleanup()

    def spec(self):
        return {'name': 'test', 'duration': 5, 'audio': 'Audio/d.wav',
                'shots': [{'clip': 'Scenes/a.mp4', 'start': 0, 'end': 5}],
                'segments': [{'start': 0, 'end': 5, 'character': 'Sid',
                              'anchor': {'x': 0.5, 'y': 0.3, 'w': 0.05,
                                         'view': 'front'},
                              'lines': [{'start': 0, 'end': 4,
                                         'text': 'hello'}]}]}

    def test_validate_spec(self):
        clean = mouth_rig.validate_spec(self.work, self.spec())
        self.assertEqual(clean['width'], 1920)
        self.assertEqual(len(clean['segments'][0]['lines']), 1)

    def test_rejects_traversal(self):
        spec = self.spec()
        spec['shots'][0]['clip'] = 'Scenes/../a.mp4'
        with self.assertRaises(ValueError):
            mouth_rig.validate_spec(self.work, spec)

    def test_audio_energy(self):
        frames, hop = mouth_rig.audio_energy(self.work / 'Audio/d.wav')
        self.assertTrue(frames)
        self.assertGreater(max(frames), 0.5)


if __name__ == '__main__':
    unittest.main()
