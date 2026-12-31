import json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
import series_manager


class SeriesManager(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.work = Path(self.t.name)
        self.mgr = series_manager.SeriesManager(self.work)

    def tearDown(self):
        self.t.cleanup()

    def test_seed_sid_victorious(self):
        series = self.mgr.list_series()
        self.assertEqual([s['id'] for s in series], ['sid-victorious'])
        detail = self.mgr.get_series('sid-victorious')
        self.assertEqual(detail['name'], 'Sid Victorious')
        self.assertEqual(detail['analytics']['subscribers'], 139)
        self.assertEqual(detail['analytics']['total_views'], 56382)
        self.assertEqual(detail['analytics']['breakout_views'], 39368)
        self.assertEqual(len(detail['episodes']), 10)
        self.assertEqual(detail['episodes'][0]['title'], 'Every Little Helps')
        self.assertEqual(detail['episodes'][-1]['title'], 'Vote for Sid')
        names = {c['name'] for c in detail['characters']}
        self.assertEqual(names, {'Sid Victorious', 'Sharon', 'Daz', 'Chardonnay',
                                 'Tyler', 'Barry', 'Councillor Pritchard',
                                 'Big Dave', 'Buster'})
        self.assertEqual(len(detail['locations']), 16)
        locs = {l['id'] for l in detail['locations']}
        self.assertIn('crown-and-crisis', locs)
        self.assertIn('news-studio', locs)
        # Manifests are JSON files in the data volume layout.
        root = self.work / 'Series' / 'sid-victorious'
        self.assertTrue((root / 'series.json').is_file())
        self.assertTrue((root / 'characters' / 'sid.json').is_file())
        self.assertTrue((root / 'locations' / 'supermarket.json').is_file())
        json.loads((root / 'series.json').read_text())

    def test_seed_does_not_overwrite_edits(self):
        self.mgr.upsert_item('sid-victorious', 'characters',
                             {'id': 'sid', 'name': 'Sid Victorious',
                              'role': 'Lead', 'description': 'Edited.'})
        again = series_manager.SeriesManager(self.work)
        sid = [c for c in again.get_series('sid-victorious')['characters']
               if c['id'] == 'sid'][0]
        self.assertEqual(sid['description'], 'Edited.')

    def test_upsert_and_delete(self):
        item = self.mgr.upsert_item('sid-victorious', 'locations',
                                    {'name': 'Bookies', 'description': 'Daz owes them.'})
        self.assertEqual(item['id'], 'bookies')
        self.assertTrue(self.mgr.delete_item('sid-victorious', 'locations', 'bookies'))
        self.assertFalse(self.mgr.delete_item('sid-victorious', 'locations', 'bookies'))
        ids = {l['id'] for l in self.mgr.get_series('sid-victorious')['locations']}
        self.assertNotIn('bookies', ids)

    def test_rejects_traversal_and_bad_input(self):
        for bad in ('../etc', 'a/b', 'UPPER', '', '-x', 'a' * 65):
            with self.assertRaises(ValueError):
                self.mgr.get_series(bad)
            with self.assertRaises(ValueError):
                self.mgr.delete_item('sid-victorious', 'characters', bad)
        with self.assertRaises(ValueError):
            self.mgr.upsert_item('sid-victorious', 'characters', {'name': ''})
        with self.assertRaises(ValueError):
            self.mgr.upsert_item('sid-victorious', 'characters',
                                 {'name': 'X', 'description': 'y' * 2001})
        with self.assertRaises(ValueError):
            self.mgr.upsert_item('nope', 'characters', {'name': 'X'})
        with self.assertRaises(ValueError):
            self.mgr.upsert_item('sid-victorious', 'props', {'name': 'X'})
        self.assertIsNone(self.mgr.get_series('unknown-series'))

    def test_slugify(self):
        self.assertEqual(series_manager.slugify("Sid's Car!"), 'sid-s-car')
        self.assertEqual(series_manager.slugify('Crown & Crisis'), 'crown-crisis')


if __name__ == '__main__':
    unittest.main()
