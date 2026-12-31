import io, json, sys, tempfile, unittest, wave
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
import script_editor
import voice_system

SCRIPT = """TITLE: Every Little Helps

INT. LIVING ROOM - DAY
[camera: close-up, slow zoom in]
SFX: doorbell rings
SID
(angry, pointing)
That's it! I'm writing to the council
about these bins!

Sharon (dry): You wrote last week, love.
Daz: (whispering) I know a bloke with a van.

Sid storms to the window.

LOCATION: The Crown & Crisis (pub)
MUSIC: jaunty brass sting
BIG DAVE
Sit down, Sid.
PRITCHARD: A consultation is under way.
"""


def wav_bytes(seconds=1.0):
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as wav:
        wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(22050)
        wav.writeframes(b'\x01\x00' * int(22050 * seconds))
    return buf.getvalue()


class FakeVoicebox(voice_system.VoiceStudio):
    """In-memory Voicebox: no network."""
    def __init__(self, work):
        super().__init__(work, voicebox_url='http://voicebox.invalid')
        self.profiles = [{'id': 'narrator-1', 'name': 'Northern Satire Narrator'}]
        self.created = []
        self.generated = []

    def _request_json(self, method, path, body=None, timeout=None):
        if path == '/health':
            return {'status': 'healthy', 'gpu_available': True}
        if method == 'GET' and path == '/profiles':
            return list(self.profiles)
        if method == 'POST' and path == '/profiles':
            profile = dict(body, id=f"profile-{len(self.profiles) + 1}")
            self.profiles.append(profile); self.created.append(body)
            return profile
        if method == 'POST' and path == '/generate':
            self.generated.append(body)
            return {'id': 'gen-1', 'status': 'completed', 'duration': 1.0}
        raise AssertionError((method, path))

    def _request(self, method, path, body=None, content_type=None, timeout=None):
        assert path == '/audio/gen-1', path
        return wav_bytes(1.0), 'audio/wav'


class ScriptEditor(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.work = Path(self.t.name)
        self.studio = script_editor.ScriptStudio(self.work)

    def tearDown(self):
        self.t.cleanup()

    def test_parse_scenes_lines_defaults(self):
        parsed = self.studio.parse(SCRIPT)
        self.assertEqual(parsed['title'], 'Every Little Helps')
        self.assertEqual(parsed['slug'], 'every-little-helps')
        self.assertEqual(len(parsed['scenes']), 2)
        first, second = parsed['scenes']
        self.assertEqual(first['interior_exterior'], 'INT')
        self.assertEqual(first['location'], 'Living Room')
        self.assertEqual(first['time_of_day'], 'Day')
        self.assertEqual(first['camera']['shot'], 'close-up')
        self.assertEqual(first['camera']['movement'], 'zoom-in')
        self.assertTrue(first['camera']['close'])
        types = [line['type'] for line in first['lines']]
        self.assertEqual(types, ['camera', 'sfx', 'dialogue', 'dialogue',
                                 'dialogue', 'action'])
        sid, sharon, daz = [l for l in first['lines']
                            if l['type'] == 'dialogue']
        self.assertEqual(sid['character'], 'Sid')
        self.assertIn('about these bins!', sid['text'])  # wrapped line
        self.assertEqual(sid['emotion'], 'angry')
        self.assertEqual(sid['rig_action'], 'point-right')
        self.assertGreater(sid['duration'], 1.0)
        self.assertEqual((sharon['character'], sharon['emotion']),
                         ('Sharon', 'dry'))
        self.assertEqual(daz['emotion'], 'whispering')
        self.assertEqual(second['location'], 'The Crown & Crisis (pub)')
        self.assertEqual(second['camera']['shot'], 'wide')  # default
        self.assertEqual([l['type'] for l in second['lines']],
                         ['music', 'dialogue', 'dialogue'])
        self.assertEqual(parsed['characters'],
                         ['Sid', 'Sharon', 'Daz', 'Big Dave', 'Pritchard'])
        # Sequential timing inside a scene.
        ts = [l['t'] for l in first['lines'] if l['type'] == 'dialogue']
        self.assertEqual(ts, sorted(ts))
        self.assertGreater(first['len'], ts[-1])

    def test_build_project_director_shape_and_missing(self):
        result = self.studio.build_project(SCRIPT)
        self.assertEqual(result['path'],
                         'Projects/every-little-helps.json')
        saved = json.loads((self.work / result['path']).read_text())
        self.assertEqual(saved['name'], 'Every Little Helps')
        self.assertEqual(len(saved['shots']), 2)
        shot = saved['shots'][0]
        for key in ('name', 'len', 'bg', 'scene', 'items', 'sid', 'idx',
                    'mirror', 'close', 'mood', 'keys', 'dialogue',
                    'audioClips', 'x', 'y', 'size', 'z', 'px', 'py',
                    'layers'):
            self.assertIn(key, shot)
        self.assertEqual(shot['sid'], 'Hidden')
        self.assertEqual(shot['mood'], 'Grit')  # Sid is angry
        self.assertEqual([i['name'] for i in shot['items']],
                         ['Sid', 'Sharon', 'Daz'])
        self.assertEqual(shot['items'][0]['rigCues'][0]['action'],
                         'point-right')
        self.assertEqual(len(shot['keys']), 1)
        self.assertEqual(shot['keys'][0]['z'], shot['z'])
        dialogue = shot['dialogue'][0]
        self.assertEqual(dialogue['actorId'], shot['items'][0]['id'])
        self.assertTrue(dialogue['caption'])
        # Sid/Sharon/Daz/Big Dave/Pritchard + living room/pub are all in
        # the Sid Victorious seed data, so nothing is missing vs series.
        missing = result['missing_assets']
        self.assertEqual(missing['source'], 'seed')
        self.assertEqual(missing['characters'], [])
        self.assertEqual(missing['locations'], [])
        self.assertIn('Sid', missing['rig_assets_missing'])  # no Assets/

    def test_missing_assets_unknown_character_location(self):
        parsed = self.studio.parse(
            'INT. MOON BASE - NIGHT\nZORP: Take me to your bins.')
        missing = self.studio.missing_assets(parsed)
        self.assertEqual(missing['characters'], ['Zorp'])
        self.assertEqual(missing['locations'], ['Moon Base'])

    def test_parse_rejects_empty(self):
        with self.assertRaises(ValueError):
            self.studio.parse('   ')


class VoiceSystem(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.work = Path(self.t.name)
        # Port 9 on localhost: connection refused, no external network.
        self.voice = voice_system.VoiceStudio(
            self.work, voicebox_url='http://127.0.0.1:9')

    def tearDown(self):
        self.t.cleanup()

    def test_seeded_assignments_and_set_voice(self):
        voices = self.voice.list_voices()
        self.assertEqual(set(voices['assignments']), {
            'Sid Victorious', 'Sharon', 'Daz', 'Chardonnay', 'Tyler',
            'Barry', 'Councillor Pritchard', 'Big Dave', 'Buster'})
        sid = voices['assignments']['Sid Victorious']
        self.assertEqual(sid['profile_name'], 'Sid Victorious (Neo)')
        self.assertIn('Northern English', sid['design_prompt'])
        self.assertFalse(voices['assignments']['Buster']['speak'])
        self.assertFalse(voices['backends']['voicebox']['available'])
        self.assertTrue(voices['backends']['silent']['available'])
        # Alias + persistence, without clobbering other seeds.
        entry = self.voice.set_voice('Sid', rate=1.2)
        self.assertEqual(entry['character'], 'Sid Victorious')
        stored = json.loads((self.work / 'Voices/voices.json').read_text())
        self.assertEqual(
            stored['assignments']['Sid Victorious']['rate'], 1.2)
        self.assertEqual(self.voice.get_voice('Pritchard')['character'],
                         'Councillor Pritchard')
        with self.assertRaises(ValueError):
            self.voice.set_voice('Sid', backend='nope')

    def test_silent_fallback_timing_and_visemes(self):
        result = self.voice.synthesize('test-episode', [
            {'character': 'Sid', 'text': 'Mum, bring back the bins!',
             'scene_index': 0, 'emotion': 'angry'},
            'Sharon: Sit down, Sid.'])
        self.assertTrue(result['silent'])
        self.assertEqual(result['timing_path'],
                         'Audio/test-episode_timing.json')
        self.assertTrue((self.work / result['timing_path']).is_file())
        for line in result['lines']:
            self.assertEqual(line['backend_used'], 'silent')
            self.assertTrue((self.work / line['wav_path']).is_file())
            self.assertTrue((self.work / line['clip_path']).is_file())
            self.assertRegex(line['clip_path'],
                             r'^Audio/Clip_[\w-]+\.bin$')
            self.assertGreater(line['duration'], 0.5)
            self.assertTrue(line['visemes'])
            self.assertTrue(all(-1 <= v['mouth_index'] <= 5
                                for v in line['visemes']))
        # "Mum" starts with a closed-mouth viseme.
        self.assertEqual(result['lines'][0]['visemes'][0]['viseme'], 'm')
        self.assertTrue(any('voicebox' in w for w in result['warnings']))

    def test_synthesize_from_saved_project(self):
        script_editor.ScriptStudio(self.work).build_project(SCRIPT)
        result = self.voice.synthesize('every-little-helps',
                                       backend='silent')
        self.assertEqual(len(result['lines']), 5)
        self.assertEqual(result['lines'][0]['character'], 'Sid Victorious')
        self.assertEqual(result['lines'][-1]['scene_index'], 1)

    def test_voicebox_primary_and_profile_creation(self):
        fake = FakeVoicebox(self.work)
        ensured = fake.ensure_profiles(create=True,
                                       characters=['Sid', 'Sharon'])
        self.assertTrue(ensured['Sid Victorious']['created'])
        self.assertEqual(fake.created[0]['voice_type'], 'designed')
        self.assertEqual(fake.created[0]['default_engine'],
                         'qwen_voice_design')
        self.assertIn('design_prompt', fake.created[0])
        # Second run resolves instead of recreating.
        again = fake.ensure_profiles(create=True, characters=['Sid'])
        self.assertFalse(again['Sid Victorious']['created'])
        result = fake.synthesize('vb-test', [
            {'character': 'Sid', 'text': 'Every little helps!',
             'emotion': 'angry'}])
        line = result['lines'][0]
        self.assertEqual(line['backend_used'], 'voicebox')
        self.assertFalse(result['silent'])
        self.assertEqual(line['duration'], 1.0)
        self.assertEqual(line['generation_id'], 'gen-1')
        self.assertEqual(fake.generated[0]['profile_id'],
                         ensured['Sid Victorious']['profile_id'])
        self.assertIn('angry', fake.generated[0]['instruct'])
        self.assertTrue((self.work / line['wav_path']).read_bytes()
                        .startswith(b'RIFF'))

    def test_lip_sync_stub_is_honest(self):
        job = self.voice.lip_sync_job(text='Hello mum')
        self.assertEqual(job['engine'], 'LatentSync')
        self.assertFalse(job['executed'])
        self.assertIsNone(job['job_id'])
        self.assertIn(job['status'],
                      ('unavailable', 'available_not_wired'))
        self.assertTrue(job['visemes'])


if __name__ == '__main__':
    unittest.main()
