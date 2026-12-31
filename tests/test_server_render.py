import json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
import server_render

class Plan(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.work = Path(self.t.name)
        for d in ('Projects','Scenes','Audio','Exports'): (self.work/d).mkdir()
        (self.work/'Scenes/a.mp4').write_bytes(b'x')
        (self.work/'Scenes/b.webm').write_bytes(b'x')
        (self.work/'Audio/song.bin').write_bytes(b'x')
        (self.work/'Projects/p.json').write_text(json.dumps({
            'name':'Bring Back the 90s – Teaser','format':'portrait',
            'soundPath':'Audio/song.bin',
            'shots':[{'scene':'Scenes/a.mp4','len':2},
                     {'scene':'Scenes/b.webm','len':3},
                     {'name':'puppet only','len':5}]}))
    def tearDown(self): self.t.cleanup()
    def test_plan_portrait(self):
        p = server_render.plan(self.work, 'Projects/p.json')
        self.assertEqual(p['dims'], (1080,1920)); self.assertEqual(p['total'], 5)
        self.assertEqual(len(p['shots']), 2)
    def test_plan_landscape_override(self):
        p = server_render.plan(self.work, 'Projects/p.json', 'landscape')
        self.assertEqual(p['dims'], (1920,1080))
    def test_rejects_traversal(self):
        with self.assertRaises(ValueError):
            server_render.plan(self.work, 'Projects/../p.json')
    def test_cmd(self):
        p = server_render.plan(self.work, 'Projects/p.json')
        cmd = server_render.ffmpeg_cmd(p, Path('/tmp/o.mp4'))
        joined = ' '.join(cmd)
        self.assertIn('concat=n=2', joined); self.assertIn('crop=1080:1920', joined)
        self.assertIn('libx264', joined)
    def test_queue_fake_runner(self):
        def fake(cmd, **kw):
            Path(cmd[-1]).write_bytes(b'mp4data')
            class R: returncode=0; stderr=''
            return R()
        q = server_render.RenderQueue(self.work, runner=fake)
        job = q.submit('Projects/p.json')
        q.q.join()
        done = q.status(job['id'])
        self.assertEqual(done['status'], 'done')
        self.assertTrue((self.work/'Exports'/done['file']).is_file())
if __name__ == '__main__': unittest.main()
