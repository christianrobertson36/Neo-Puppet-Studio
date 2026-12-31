import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).parent.parent))
import integrations


class Integrations(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.work = Path(self.t.name)
        self.calls = []

        def fake_opener(url, data, headers, timeout):
            self.calls.append((url, json.loads(data), headers))
            return 200, b'{"ok":true}'

        self.mgr = integrations.Integrations(self.work, opener=fake_opener)

    def tearDown(self):
        self.t.cleanup()

    def test_config_roundtrip_masked_and_persisted(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(self.mgr.get_config()['n8n_configured'])
            out = self.mgr.set_config(
                {'n8n_webhook_url': 'https://n8n.example/webhook/secretpath123'})
            self.assertTrue(out['n8n_configured'])
            self.assertEqual(out['n8n_source'], 'config')
            self.assertNotIn('secretpath123', json.dumps(out))
            # Persisted in the data dir; a fresh instance sees it.
            saved = json.loads(
                (self.work / 'Integrations' / 'config.json').read_text())
            self.assertIn('secretpath123', saved['n8n_webhook_url'])
            again = integrations.Integrations(self.work)
            self.assertTrue(again.get_config()['n8n_configured'])
            # Clearing falls back to (absent) env.
            self.assertFalse(self.mgr.set_config(
                {'n8n_webhook_url': ''})['n8n_configured'])

    def test_config_env_fallback(self):
        env = {'N8N_WEBHOOK_URL': 'http://localhost:5678/webhook/abc'}
        with mock.patch.dict(os.environ, env, clear=True):
            cfg = integrations.Integrations(self.work).get_config()
            self.assertTrue(cfg['n8n_configured'])
            self.assertEqual(cfg['n8n_source'], 'env')

    def test_config_rejects_bad_urls_and_credentials(self):
        for bad in ('ftp://x/y', 'https://user:pass@x/y', 'not a url',
                    'https://x/y#frag', 'x' * 3000):
            with self.assertRaises(ValueError):
                self.mgr.set_config({'n8n_webhook_url': bad})
        with self.assertRaises(ValueError):
            self.mgr.set_config({'api_key': 'nope'})
        with self.assertRaises(ValueError):
            self.mgr.set_config({'other': 'x'})
        with self.assertRaises(ValueError):
            self.mgr.set_config({})

    def test_test_and_trigger_n8n(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            # Unconfigured: reported as a failed job, never raises.
            job = self.mgr.test_n8n()
            self.assertEqual(job['status'], 'failed')
            self.assertIn('No n8n webhook', job['error'])
            self.mgr.set_config(
                {'n8n_webhook_url': 'http://n8n.local:5678/webhook/prepare'})
            ping = self.mgr.test_n8n()
            self.assertEqual(ping['status'], 'sent')
            self.assertEqual(ping['http_status'], 200)
            self.assertEqual(self.calls[-1][1]['event'], 'neo.ping')
            trig = self.mgr.trigger_n8n('job_abc123')
            self.assertEqual(trig['status'], 'sent')
            self.assertEqual(self.calls[-1][1]['job'], 'job_abc123')
            self.assertEqual(self.calls[-1][1]['event'], 'prepare-character')
            trig2 = self.mgr.trigger_n8n({'job': 'j2', 'character': 'Sid'})
            self.assertEqual(self.calls[-1][1]['character'], 'Sid')
            # Webhook URL never leaks into job records.
            self.assertNotIn('webhook/prepare',
                             json.dumps(self.mgr.list_jobs()))
            with self.assertRaises(ValueError):
                self.mgr.trigger_n8n('../evil')
            with self.assertRaises(ValueError):
                self.mgr.trigger_n8n({'access_token': 'nope'})

    def test_n8n_http_error_and_unreachable(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.mgr.set_config({'n8n_webhook_url': 'https://n8n.example/hook'})
            err = integrations.Integrations(
                self.work, opener=lambda *a: (500, b'boom'))
            job = err.test_n8n()
            self.assertEqual((job['status'], job['http_status']),
                             ('failed', 500))
            down = integrations.Integrations(
                self.work,
                opener=lambda *a: (_ for _ in ()).throw(OSError('refused')))
            job = down.trigger_n8n('j1')
            self.assertEqual(job['status'], 'failed')
            self.assertIn('unreachable', job['error'])

    def test_drive_manifest_import_queues_items(self):
        (self.work / 'Assets').mkdir()
        (self.work / 'Assets' / 'Sid.png').write_bytes(b'png')
        manifest = {
            'source': 'google-drive',
            'folder': {'id': 'folder1',
                       'name': 'Neo Productions/Sid Victorious'},
            'folders': [{'name': 'Scenes'}],
            'files': [
                {'id': 'f1', 'name': 'Sid.png', 'mimeType': 'image/png',
                 'size': '12345', 'path': 'Characters/Sid.png'},
                {'id': 'f2', 'name': 'Bring Back the 90s.mp3',
                 'mimeType': 'audio/mpeg', 'size': 999},
                {'id': 'f3', 'name': 'scene 5.mp4', 'size': 10},
            ],
        }
        job = self.mgr.drive_manifest_import(json.dumps(manifest))
        self.assertEqual(job['kind'], 'drive-import')
        self.assertEqual(job['status'], 'awaiting_download')
        self.assertEqual(job['counts'], {'files': 3, 'awaiting_download': 2,
                                         'already_present': 1})
        targets = {i['name']: (i['target'], i['status'])
                   for i in job['items']}
        self.assertEqual(targets['Sid.png'],
                         ('Assets/Sid.png', 'already_present'))
        self.assertEqual(targets['Bring Back the 90s.mp3'][0],
                         'Audio/Bring_Back_the_90s.mp3')
        self.assertEqual(targets['scene 5.mp4'][0], 'Scenes/scene_5.mp4')
        self.assertIn('connector', job['next_steps'])
        # Bare list form also works; all-present batch reports done.
        done = self.mgr.drive_manifest_import([{'name': 'Sid.png'}])
        self.assertEqual(done['status'], 'done')

    def test_drive_manifest_rejects_bad_input(self):
        bad_manifests = [
            'not json', {}, {'files': []}, {'files': 'x'},
            {'files': [{'name': '../evil.png'}]},
            {'files': [{'name': 'a/b.png'}]},
            {'files': [{'name': 'notes.exe'}]},
            {'files': [{'name': 'Sid.png', 'path': '../Sid.png'}]},
            {'files': [{'name': 'Sid.png', 'size': -1}]},
            {'files': [{'id': 'x', 'name': 'A.png'},
                       {'id': 'x', 'name': 'B.png'}]},
            {'files': [{'name': 'Sid One.png'}, {'name': 'Sid_One.png'}]},
            {'files': [{'name': 'Sid.png'}], 'access_token': 'nope'},
            {'files': [{'name': 'Sid.png', 'refresh_token': 'nope'}]},
            {'files': [{'name': 'x.png'}] * 501},
        ]
        for manifest in bad_manifests:
            with self.assertRaises(ValueError, msg=repr(manifest)[:80]):
                self.mgr.drive_manifest_import(manifest)
        self.assertEqual(self.mgr.list_jobs(), [])  # nothing queued

    def test_jobs_status_and_update(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.mgr.drive_manifest_import([{'name': 'Sid.png'}])
            self.mgr.test_n8n()
            jobs = self.mgr.list_jobs()
            self.assertEqual([j['kind'] for j in jobs],
                             ['n8n-test', 'drive-import'])  # newest first
            self.assertEqual(len(self.mgr.list_jobs(kind='drive-import')), 1)
            with self.assertRaises(ValueError):
                self.mgr.list_jobs(kind='nope')
            summary = self.mgr.status()
            self.assertEqual(summary['jobs_total'], 2)
            self.assertEqual(summary['last_n8n_test']['status'], 'failed')
            one = self.mgr.status(jobs[1]['id'])
            self.assertEqual(one['kind'], 'drive-import')
            self.assertIsNone(self.mgr.status('unknown'))
            updated = self.mgr.update_job(jobs[1]['id'], 'done',
                                          note='uploaded manually')
            self.assertEqual(updated['status'], 'done')
            self.assertEqual(self.mgr.status(jobs[1]['id'])['note'],
                             'uploaded manually')
            self.assertIsNone(self.mgr.update_job('unknown', 'done'))
            with self.assertRaises(ValueError):
                self.mgr.update_job(jobs[1]['id'], 'bogus')
            # Jobs persist across instances.
            again = integrations.Integrations(self.work)
            self.assertEqual(len(again.list_jobs()), 2)


if __name__ == '__main__':
    unittest.main()
