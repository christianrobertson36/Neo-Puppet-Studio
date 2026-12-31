"""Voice system v1 for Neo Studio.

Primary backend: Voicebox (Qwen3-TTS voice cloning/design) over HTTP.
    VOICEBOX_URL   default http://192.168.1.177:31031
    VOICEBOX_TIMEOUT  per-line generation timeout seconds (default 180)
Flow (verified against Voicebox 0.6.0 OpenAPI): POST /generate
{profile_id, text, language, instruct, engine} -> GenerationResponse;
poll GET /generate/{id}/status until completed/failed; GET /audio/{id}
returns the wav bytes. Profiles: GET/POST /profiles (designed voices use
voice_type='designed', default_engine='qwen_voice_design', design_prompt);
cloning samples: POST /profiles/{id}/samples multipart file+reference_text.

Fallbacks, in order, when Voicebox/profile is unavailable: local piper
(CLI or piper-tts module + a .onnx model in <work>/Voices/models/),
espeak-ng/espeak CLI, then a silent wav with estimated timing. Fallback
is always reported per line (backend_used + warnings) -- silent audio is
never passed off as speech.

Assignments persist in <work>/Voices/voices.json, seeded (in memory and
on first write) with designed-voice prompts for the Sid Victorious cast.
Seeding never overwrites an existing assignment. Profiles are NOT
auto-created during synthesize(); call ensure_profiles(create=True) once
(explicit, from an endpoint/CLI) to create the designed profiles in
Voicebox and store their profile_ids. Until then synthesize() resolves a
profile by exact profile_name match, else falls back with a warning.

synthesize() writes per line:
    Audio/<slug>_sNN_lNNN_<character>.wav     the wav
    Audio/Clip_<slug>_sNN_lNNN_<character>.bin  same bytes; Director only
        loads audioClips matching Audio/Clip_*.bin and app.py only serves
        png/json/bin/mp4/webm, so the .bin copy is what a project uses.
    Audio/<slug>_timing.json                  lines, timing, visemes

Lip-sync: lip_sync_job() reports LatentSync availability honestly
(env LATENTSYNC_HOME / `latentsync` on PATH / importable module). There
is no runner wired yet, so it never fabricates a job; the viseme track
from synthesize() is the usable lip-sync data today.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
import wave
from pathlib import Path

try:
    from script_editor import estimate_duration, slugify
except ImportError:  # pragma: no cover - direct module load fallback
    def slugify(name):
        slug = re.sub(r'[^a-z0-9]+', '-', str(name or '').lower()).strip('-')
        return slug[:64].strip('-') or 'untitled'

    def estimate_duration(text, wpm=150):
        words = len(re.findall(r"[\w'’]+", str(text or '')))
        return round(max(0.6, words * 60.0 / max(40.0, float(wpm))), 3)

DEFAULT_VOICEBOX_URL = 'http://192.168.1.177:31031'
BACKENDS = ('auto', 'voicebox', 'piper', 'espeak', 'silent')
SAMPLE_RATE = 22050

# Designed-voice seeds for the Sid Victorious cast (series_manager roles).
# All prompts describe original fictional voices, not real people.
CHARACTER_VOICES = {
    'Sid Victorious': {
        'aliases': ['Sid'], 'profile_name': 'Sid Victorious (Neo)',
        'design_prompt': 'Original fictional British man in his fifties, '
            'broad Northern English accent, loud aggrieved baritone with '
            'gravel, fast ranting delivery, dramatic emphasis, '
            'permanently outraged comic timing.',
        'personality': 'Permanently aggrieved; schemes big, executes '
            'badly, declares victory anyway.'},
    'Sharon': {
        'aliases': [], 'profile_name': 'Sharon (Neo)',
        'design_prompt': 'Original fictional British woman in her '
            'fifties, Northern English accent, dry unimpressed alto, '
            'flat deadpan delivery, slow deliberate timing, withering '
            'understatement.',
        'personality': "The household's actual government; deflates Sid "
            'in one line.'},
    'Daz': {
        'aliases': [], 'profile_name': 'Daz (Neo)',
        'design_prompt': 'Original fictional British man in his '
            'forties, Northern English accent, cheerful laddish tenor, '
            'slightly nasal, upbeat conspiratorial delivery, always '
            'about to suggest a terrible plan.',
        'personality': "Sid's best mate; knows a bloke, supplies the "
            'fatal flaw.'},
    'Chardonnay': {
        'aliases': [], 'profile_name': 'Chardonnay (Neo)',
        'design_prompt': 'Original fictional British woman in her '
            'twenties, Northern English accent with influencer '
            'uptalk, bright soprano, fast social-media delivery, '
            'performative enthusiasm.',
        'personality': 'Lives online, films everything, monetising '
            "her dad's rants."},
    'Tyler': {
        'aliases': [], 'profile_name': 'Tyler (Neo)',
        'design_prompt': 'Original fictional British teenage boy, '
            'Northern English accent, flat bored tenor, monotone '
            'deadpan delivery, minimal effort, occasional sigh.',
        'personality': 'Family IT department; fixes in seconds what '
            'Sid declared war on.'},
    'Barry': {
        'aliases': [], 'profile_name': 'Barry (Neo)',
        'design_prompt': 'Original fictional British man in his '
            'sixties, Northern English accent, prim nasal baritone, '
            'precise pedantic delivery, neighbourhood-watch '
            'self-righteousness.',
        'personality': 'Neighbour; keeps a notebook, reports Sid to '
            'the council.'},
    'Councillor Pritchard': {
        'aliases': ['Pritchard'], 'profile_name': 'Councillor Pritchard (Neo)',
        'design_prompt': 'Original fictional British man in his '
            'fifties, smooth received-pronunciation-leaning accent, '
            'oily warm baritone, consultation-speak delivery, '
            'smiling bureaucratic evasiveness.',
        'personality': "Grimlington council's smiling face; fluent in "
            'consultation-speak.'},
    'Big Dave': {
        'aliases': ['BigDave', 'Dave'], 'profile_name': 'Big Dave (Neo)',
        'design_prompt': 'Original fictional British man in his '
            'fifties, Northern English accent, very deep calm bass, '
            'slow unhurried delivery, landlord authority, minimal '
            'words maximum weight.',
        'personality': "Landlord of Sid's local. \"Sit down, Sid.\""},
    'Buster': {
        'aliases': [], 'profile_name': 'Buster (Neo)', 'speak': False,
        'design_prompt': 'Non-speaking dog. No dialogue voice; barks, '
            'snores and judgemental silence only.',
        'personality': 'Family dog. Says nothing, judges everything.'},
}
_ALIASES = {}
for _name, _seed in CHARACTER_VOICES.items():
    _ALIASES[slugify(_name)] = _name
    for _alias in _seed.get('aliases', []):
        _ALIASES[slugify(_alias)] = _name

# Director viseme set (director-production.js): index into this list,
# -1 = rest/closed.
VISEMES = ['ah', 'oh', 'w-oo', 'ee', 'l', 'm']
_DIGRAPHS = [('oo', 'w-oo'), ('ou', 'w-oo'), ('ow', 'oh'), ('oa', 'oh'),
             ('ee', 'ee'), ('ea', 'ee'), ('ie', 'ee'), ('ai', 'ee'),
             ('ay', 'ee'), ('th', 'l'), ('sh', 'ee'), ('ch', 'ee'),
             ('ph', 'm'), ('wh', 'w-oo')]
_LETTER_VISEME = {}
for _letters, _viseme in [('aeiou', None), ('mbpfv', 'm'), ('w', 'w-oo'),
                          ('ltdn', 'l'), ('szcjxy', 'ee'), ('kghr', 'ah'),
                          ('q', 'w-oo')]:
    for _ch in _letters:
        _LETTER_VISEME[_ch] = _viseme
_LETTER_VISEME.update({'a': 'ah', 'e': 'ee', 'i': 'ee', 'o': 'oh',
                       'u': 'w-oo', 'y': 'ee'})


def canonical_character(name):
    return _ALIASES.get(slugify(name), str(name or '').strip())


def viseme_track(text, duration=None, rate=1.0):
    """[{t, duration, viseme, mouth_index}] spread over the line duration.

    Grapheme-based approximation (not ASR): vowels/digraphs carry the
    mouth shape, m/b/p/f/v close it, punctuation is a rest.
    """
    text = str(text or '')
    if duration is None:
        duration = estimate_duration(text) / max(0.25, float(rate or 1.0))
    duration = float(duration)
    units = []  # (viseme, weight)
    i, low = 0, text.lower()
    while i < len(low):
        ch = low[i]
        if ch in ' \t':
            i += 1
            continue
        if ch in '.!?…,;:':
            units.append(('rest', 2.0 if ch in '.!?…' else 1.0))
            i += 1
            continue
        pair = low[i:i + 2]
        digraph = next((v for d, v in _DIGRAPHS if pair == d), None)
        if digraph:
            units.append((digraph, 1.6))
            i += 2
            continue
        viseme = _LETTER_VISEME.get(ch)
        if viseme:
            units.append((viseme, 1.5 if ch in 'aeiou' else 0.8))
        i += 1
    if not units:
        units = [('rest', 1.0)]
    total = sum(w for _, w in units)
    track, t = [], 0.0
    for viseme, weight in units:
        span = duration * weight / total
        if track and track[-1]['viseme'] == viseme:
            track[-1]['duration'] = round(track[-1]['duration'] + span, 3)
        else:
            track.append({'t': round(t, 3), 'duration': round(span, 3),
                          'viseme': viseme,
                          'mouth_index': VISEMES.index(viseme)
                          if viseme in VISEMES else -1})
        t += span
    return track


def _write_silent_wav(path, duration):
    frames = int(SAMPLE_RATE * max(0.05, float(duration)))
    with wave.open(str(path), 'wb') as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(b'\x00\x00' * frames)


def _wav_duration(path):
    try:
        with wave.open(str(path), 'rb') as wav:
            return round(wav.getnframes() / float(wav.getframerate()), 3)
    except (wave.Error, EOFError, OSError, ZeroDivisionError):
        return None


class VoiceStudio:
    """Character voice assignments + synthesis under <work>/Audio/."""

    def __init__(self, work, voicebox_url=None):
        self.work = Path(work)
        self.audio_dir = self.work / 'Audio'
        self.voices_dir = self.work / 'Voices'
        self.voices_path = self.voices_dir / 'voices.json'
        self.models_dir = self.voices_dir / 'models'
        self.voicebox_url = (voicebox_url or
                             os.environ.get('VOICEBOX_URL') or
                             DEFAULT_VOICEBOX_URL).rstrip('/')
        self.voicebox_timeout = float(
            os.environ.get('VOICEBOX_TIMEOUT', '180'))
        self.lock = threading.Lock()
        self._status_cache = None

    # -- assignments --------------------------------------------------------
    def _seed_assignments(self):
        return {name: {'character': name, 'backend': 'auto',
                       'profile_name': seed['profile_name'],
                       'profile_id': None, 'voice_type': 'designed',
                       'design_prompt': seed['design_prompt'],
                       'personality': seed.get('personality', ''),
                       'language': 'en', 'engine': 'qwen_voice_design',
                       'model': None, 'speaker_id': None, 'rate': 1.0,
                       'speak': seed.get('speak', True)}
                for name, seed in CHARACTER_VOICES.items()}

    def _load_assignments(self):
        assignments = self._seed_assignments()
        if self.voices_path.is_file() and not self.voices_path.is_symlink():
            try:
                data = json.loads(self.voices_path.read_text())
            except (OSError, ValueError):
                data = {}
            stored = data.get('assignments', data) \
                if isinstance(data, dict) else {}
            if isinstance(stored, dict):
                for name, entry in stored.items():
                    if isinstance(entry, dict):
                        canonical = canonical_character(name)
                        merged = dict(assignments.get(canonical, {}))
                        merged.update(entry)
                        merged['character'] = canonical
                        assignments[canonical] = merged
        return assignments

    def _save_assignments(self, assignments):
        self.voices_dir.mkdir(parents=True, exist_ok=True)
        if self.voices_path.is_symlink():
            raise ValueError('Voices path is a symlink')
        payload = {'version': 1, 'voicebox_url': self.voicebox_url,
                   'assignments': assignments}
        with tempfile.NamedTemporaryFile('w', dir=self.voices_dir,
                                         delete=False, suffix='.tmp') as tmp:
            json.dump(payload, tmp, indent=2, ensure_ascii=False)
            tmp.write('\n')
            name = tmp.name
        os.replace(name, self.voices_path)

    def list_voices(self):
        return {'assignments': self._load_assignments(),
                'path': 'Voices/voices.json',
                'voicebox_url': self.voicebox_url,
                'backends': self.backend_status()}

    def get_voice(self, character):
        return self._load_assignments().get(canonical_character(character))

    def set_voice(self, character, voice=None, **options):
        """Assign a voice. `voice` = Voicebox profile_id (or profile name
        if it is not a UUID); options: backend, profile_id, profile_name,
        design_prompt, personality, language, engine, model, speaker_id,
        rate, speak."""
        canonical = canonical_character(character)
        if not canonical:
            raise ValueError('character is required')
        allowed = {'backend', 'profile_id', 'profile_name', 'design_prompt',
                   'personality', 'language', 'engine', 'model',
                   'speaker_id', 'rate', 'speak', 'voice_type'}
        unknown = set(options) - allowed
        if unknown:
            raise ValueError('Unknown voice options: ' +
                             ', '.join(sorted(unknown)))
        if voice is not None:
            key = 'profile_id' if re.fullmatch(
                r'[0-9a-fA-F-]{32,36}', str(voice)) else 'profile_name'
            options.setdefault(key, voice)
        if 'backend' in options and options['backend'] not in BACKENDS:
            raise ValueError('backend must be one of ' + ', '.join(BACKENDS))
        if 'rate' in options:
            rate = float(options['rate'])
            if not 0.25 <= rate <= 3.0:
                raise ValueError('rate must be between 0.25 and 3.0')
            options['rate'] = rate
        with self.lock:
            assignments = self._load_assignments()
            entry = dict(assignments.get(canonical) or
                         {'character': canonical, 'backend': 'auto',
                          'profile_name': f'{canonical} (Neo)',
                          'profile_id': None, 'language': 'en',
                          'rate': 1.0, 'speak': True})
            entry.update(options)
            entry['character'] = canonical
            assignments[canonical] = entry
            self._save_assignments(assignments)
        return entry

    def delete_voice(self, character):
        canonical = canonical_character(character)
        with self.lock:
            assignments = self._load_assignments()
            if canonical not in assignments:
                return False
            del assignments[canonical]
            self._save_assignments(assignments)
        return True

    # -- backend discovery ----------------------------------------------------
    def _piper_models(self):
        if self.models_dir.is_dir():
            return sorted(str(p) for p in self.models_dir.glob('*.onnx'))
        return []

    def backend_status(self, refresh=False):
        if self._status_cache is not None and not refresh:
            return self._status_cache
        piper_exe = shutil.which('piper') or shutil.which('piper-tts')
        try:
            import piper  # noqa: F401
            piper_module = True
        except Exception:
            piper_module = False
        espeak_exe = shutil.which('espeak-ng') or shutil.which('espeak')
        voicebox = {'available': False, 'url': self.voicebox_url,
                    'detail': 'not checked'}
        try:
            health = self._request_json('GET', '/health', timeout=3)
            voicebox = {'available': health.get('status') == 'healthy',
                        'url': self.voicebox_url, 'health': health}
        except Exception as exc:
            voicebox['detail'] = f'{type(exc).__name__}: {exc}'
        status = {
            'voicebox': voicebox,
            'piper': {'available': bool((piper_exe or piper_module)
                                        and self._piper_models()),
                      'executable': piper_exe, 'module': piper_module,
                      'models': self._piper_models()},
            'espeak': {'available': bool(espeak_exe),
                       'executable': espeak_exe},
            'silent': {'available': True,
                       'detail': 'silent wav + estimated timing/visemes'},
            'latentsync': self._latentsync_status(),
        }
        self._status_cache = status
        return status

    def _latentsync_status(self):
        home = os.environ.get('LATENTSYNC_HOME')
        exe = shutil.which('latentsync')
        try:
            import latentsync  # noqa: F401
            module = True
        except Exception:
            module = False
        available = bool((home and Path(home).is_dir()) or exe or module)
        return {'available': available, 'home': home, 'executable': exe,
                'module': module,
                'detail': 'detected; no runner wired yet' if available
                else 'LatentSync not found (set LATENTSYNC_HOME or '
                     'install it); viseme track is the lip-sync data'}

    def lip_sync_job(self, video_path=None, audio_path=None,
                     character=None, text=None, duration=None):
        """Honest stub: reports LatentSync availability, never fakes a job."""
        status = self._latentsync_status()
        return {'engine': 'LatentSync', 'available': status['available'],
                'status': 'available_not_wired' if status['available']
                else 'unavailable',
                'job_id': None, 'executed': False,
                'video_path': video_path, 'audio_path': audio_path,
                'character': canonical_character(character)
                if character else None,
                'detail': status['detail'],
                'visemes': viseme_track(text, duration) if text else []}

    lipsync_job = lip_sync_job

    # -- Voicebox HTTP ---------------------------------------------------------
    def _request(self, method, path, body=None, content_type=None,
                 timeout=None):
        data = body
        headers = {}
        if isinstance(body, (dict, list)):
            data = json.dumps(body).encode()
            headers['Content-Type'] = 'application/json'
        elif content_type:
            headers['Content-Type'] = content_type
        request = urllib.request.Request(
            self.voicebox_url + path, data=data, headers=headers,
            method=method)
        with urllib.request.urlopen(
                request, timeout=timeout or self.voicebox_timeout) as resp:
            return resp.read(), resp.headers.get_content_type()

    def _request_json(self, method, path, body=None, timeout=None):
        raw, _ = self._request(method, path, body=body, timeout=timeout)
        return json.loads(raw.decode() or '{}')

    def voicebox_profiles(self):
        data = self._request_json('GET', '/profiles', timeout=10)
        return data if isinstance(data, list) else data.get('profiles', [])

    def ensure_profiles(self, create=True, characters=None):
        """Resolve/create designed Voicebox profiles for the cast.

        Returns {character: {profile_id, profile_name, created, error}}.
        With create=False it only reports what exists. Created/resolved
        profile_ids are saved into Voices/voices.json.
        """
        assignments = self._load_assignments()
        names = [canonical_character(c) for c in characters] \
            if characters else list(assignments)
        try:
            existing = {p.get('name'): p for p in self.voicebox_profiles()}
        except Exception as exc:
            return {name: {'profile_id': None, 'created': False,
                           'error': f'Voicebox unreachable: {exc}'}
                    for name in names}
        result, changed = {}, False
        for name in names:
            entry = assignments.get(name)
            if entry is None:
                result[name] = {'profile_id': None, 'created': False,
                                'error': 'unknown character'}
                continue
            profile_name = entry.get('profile_name') or f'{name} (Neo)'
            profile = existing.get(profile_name)
            created, error = False, None
            if profile is None and create and entry.get('speak', True):
                try:
                    profile = self._request_json('POST', '/profiles', {
                        'name': profile_name,
                        'description': f'Neo Productions designed voice '
                                       f'for {name}.',
                        'language': entry.get('language', 'en'),
                        'voice_type': 'designed',
                        'design_prompt': entry.get('design_prompt'),
                        'default_engine': entry.get(
                            'engine', 'qwen_voice_design'),
                        'personality': entry.get('personality')},
                        timeout=30)
                    created = True
                except Exception as exc:
                    error = f'{type(exc).__name__}: {exc}'
            profile_id = (profile or {}).get('id') or entry.get('profile_id')
            if profile_id and entry.get('profile_id') != profile_id:
                entry['profile_id'] = profile_id
                changed = True
            result[name] = {'profile_id': profile_id,
                            'profile_name': profile_name,
                            'created': created, 'error': error}
        if changed:
            with self.lock:
                self._save_assignments(assignments)
        return result

    def add_profile_sample(self, character_or_profile_id, file_path,
                           reference_text):
        """Upload a cloning sample: POST /profiles/{id}/samples."""
        profile_id = character_or_profile_id
        entry = self.get_voice(character_or_profile_id)
        if entry and entry.get('profile_id'):
            profile_id = entry['profile_id']
        path = Path(file_path)
        if not path.is_file():
            raise ValueError(f'Sample file not found: {file_path}')
        boundary = 'neo-' + uuid.uuid4().hex
        body = b''.join([
            f'--{boundary}\r\nContent-Disposition: form-data; '
            f'name="reference_text"\r\n\r\n{reference_text}\r\n'.encode(),
            f'--{boundary}\r\nContent-Disposition: form-data; '
            f'name="file"; filename="{path.name}"\r\n'
            f'Content-Type: application/octet-stream\r\n\r\n'.encode(),
            path.read_bytes(), f'\r\n--{boundary}--\r\n'.encode()])
        raw, _ = self._request(
            'POST', f'/profiles/{profile_id}/samples', body=body,
            content_type=f'multipart/form-data; boundary={boundary}',
            timeout=60)
        return json.loads(raw.decode() or '{}')

    def _voicebox_generate(self, entry, text, emotion=None):
        profile_id = entry.get('profile_id')
        if not profile_id:
            wanted = entry.get('profile_name')
            for profile in self.voicebox_profiles():
                if profile.get('name') == wanted:
                    profile_id = profile.get('id')
                    break
        if not profile_id:
            raise RuntimeError(
                f"no Voicebox profile for {entry.get('character')} "
                f"({entry.get('profile_name')}); run "
                f"ensure_profiles(create=True)")
        payload = {'profile_id': profile_id, 'text': text,
                   'language': entry.get('language', 'en')}
        instruct = []
        if emotion and emotion != 'neutral':
            instruct.append(f'Speak in a {emotion} tone.')
        rate = float(entry.get('rate') or 1.0)
        if rate > 1.1:
            instruct.append('Speak briskly.')
        elif rate < 0.9:
            instruct.append('Speak slowly.')
        if instruct:
            payload['instruct'] = ' '.join(instruct)[:500]
        if entry.get('engine'):
            payload['engine'] = entry['engine']
        generation = self._request_json('POST', '/generate', payload)
        generation_id = generation.get('id')
        deadline = time.time() + self.voicebox_timeout
        while generation.get('status') not in ('completed', 'failed',
                                               'error', 'cancelled'):
            if time.time() > deadline or not generation_id:
                raise RuntimeError('Voicebox generation timed out')
            time.sleep(2)
            generation = self._request_json(
                'GET', f'/generate/{generation_id}/status', timeout=10)
        if generation.get('status') != 'completed':
            raise RuntimeError('Voicebox generation failed: ' +
                               str(generation.get('error') or
                                   generation.get('status')))
        raw, _ = self._request('GET', f'/audio/{generation_id}',
                               timeout=60)
        if not raw.startswith(b'RIFF'):
            raise RuntimeError('Voicebox returned non-wav audio '
                               f'({len(raw)} bytes)')
        return raw, generation

    # -- local fallbacks --------------------------------------------------------
    def _piper_generate(self, entry, text, target):
        model = entry.get('model')
        if model and not Path(model).is_file():
            candidate = self.models_dir / Path(model).name
            model = str(candidate) if candidate.is_file() else None
        if not model:
            models = self._piper_models()
            model = models[0] if models else None
        if not model:
            raise RuntimeError('no piper .onnx model in Voices/models/')
        exe = shutil.which('piper') or shutil.which('piper-tts')
        rate = float(entry.get('rate') or 1.0)
        if exe:
            cmd = [exe, '--model', model, '--output_file', str(target)]
            if entry.get('speaker_id') is not None:
                cmd += ['--speaker', str(entry['speaker_id'])]
            if rate != 1.0:
                cmd += ['--length-scale', str(round(1.0 / rate, 3))]
            subprocess.run(cmd, input=text.encode(), check=True,
                           timeout=120, capture_output=True)
        else:
            from piper import PiperVoice  # piper-tts optional backend
            voice = PiperVoice.load(model)
            with wave.open(str(target), 'wb') as wav:
                voice.synthesize_wav(text, wav)
        if not target.is_file() or target.stat().st_size == 0:
            raise RuntimeError('piper produced no audio')

    def _espeak_generate(self, entry, text, target):
        exe = shutil.which('espeak-ng') or shutil.which('espeak')
        if not exe:
            raise RuntimeError('espeak-ng/espeak not installed')
        rate = float(entry.get('rate') or 1.0)
        voice = entry.get('profile_name') or 'en'
        if not re.fullmatch(r'[A-Za-z0-9_+\-]{1,40}', str(voice)):
            voice = 'en'
        subprocess.run([exe, '-v', voice, '-s', str(int(150 * rate)),
                        '-w', str(target), text],
                       check=True, timeout=60, capture_output=True)

    # -- synthesis ---------------------------------------------------------------
    def _normalise_lines(self, script_id, lines):
        """Accept lines list / parsed dict / project dict / script slug."""
        if lines is None and isinstance(script_id, (list, dict)):
            lines, script_id = script_id, None
        if lines is None and isinstance(script_id, str):
            slug = slugify(script_id)
            project_path = self.work / 'Projects' / (slug + '.json')
            if not project_path.is_file():
                raise ValueError(f'No project Projects/{slug}.json and '
                                 'no lines supplied')
            lines = json.loads(project_path.read_text())
            script_id = slug
        out = []
        if isinstance(lines, dict) and 'scenes' in lines:
            for s in lines['scenes']:
                for line in s.get('lines', []):
                    if line.get('type') == 'dialogue':
                        out.append(dict(line, scene_index=s.get('index', 0)))
        elif isinstance(lines, dict) and 'shots' in lines:
            script = lines.get('script') or {}
            script_id = script_id or script.get('slug')
            for index, shot in enumerate(lines['shots']):
                for line in shot.get('dialogue', []):
                    out.append({'character': line.get('character') or
                                line.get('actorId') or 'Narrator',
                                'text': line.get('text', ''),
                                't': line.get('t'), 'scene_index': index,
                                'emotion': line.get('emotion')})
        elif isinstance(lines, list):
            for line in lines:
                if isinstance(line, str):
                    m = re.match(r'^([^:]{1,40}):\s*(.+)$', line)
                    out.append({'character': m.group(1) if m else 'Narrator',
                                'text': m.group(2) if m else line})
                elif isinstance(line, dict):
                    out.append({
                        'character': line.get('character') or
                        line.get('speaker') or line.get('actorId') or
                        'Narrator',
                        'text': line.get('text') or line.get('dialogue')
                        or '',
                        't': line.get('t'),
                        'scene_index': line.get('scene_index', 0),
                        'emotion': line.get('emotion')})
        cleaned = [line for line in out if str(line['text']).strip()]
        if not cleaned:
            raise ValueError('No dialogue lines to synthesize')
        return slugify(script_id or 'script'), cleaned

    def synthesize(self, script_id=None, lines=None, backend='auto'):
        """Synthesize dialogue -> wav/clip paths + timing json in Audio/.

        script_id: slug of Projects/<slug>.json, or omitted when lines
        given. lines: list of {character, text, scene_index?, t?,
        emotion?} / "Name: text" strings / parsed script dict / project
        dict. backend: auto|voicebox|piper|espeak|silent (auto =
        voicebox -> piper -> espeak -> silent; explicit backends still
        fall back to silent timing, reported in warnings).
        """
        if backend not in BACKENDS:
            raise ValueError('backend must be one of ' + ', '.join(BACKENDS))
        slug, dialogue = self._normalise_lines(script_id, lines)
        assignments = self._load_assignments()
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        results, warnings = [], []
        scene_clocks = {}
        for index, line in enumerate(dialogue):
            character = canonical_character(line['character'])
            entry = dict(assignments.get(character) or
                         {'character': character, 'backend': 'auto',
                          'profile_name': f'{character} (Neo)',
                          'profile_id': None, 'language': 'en',
                          'rate': 1.0, 'speak': True})
            text = str(line['text']).strip()
            scene_index = int(line.get('scene_index') or 0)
            rate = float(entry.get('rate') or 1.0)
            estimated = round(estimate_duration(text) / rate, 3)
            stem = (f'{slug[:40]}_s{scene_index + 1:02d}_'
                    f'l{index + 1:03d}_{slugify(character)[:20]}')[:80]
            wav_path = self.audio_dir / (stem + '.wav')
            clip_path = self.audio_dir / ('Clip_' + stem + '.bin')
            wanted = backend if backend != 'auto' else \
                entry.get('backend', 'auto')
            order = ['voicebox', 'piper', 'espeak', 'silent'] \
                if wanted == 'auto' else [wanted, 'silent']
            if not entry.get('speak', True):
                order = ['silent']
                warnings.append(f'{character} is marked non-speaking; '
                                'silent timing track only.')
            used, generation = None, None
            for candidate in order:
                try:
                    if candidate == 'voicebox':
                        raw, generation = self._voicebox_generate(
                            entry, text, line.get('emotion'))
                        wav_path.write_bytes(raw)
                    elif candidate == 'piper':
                        self._piper_generate(entry, text, wav_path)
                    elif candidate == 'espeak':
                        self._espeak_generate(entry, text, wav_path)
                    else:
                        _write_silent_wav(wav_path, estimated)
                    used = candidate
                    break
                except Exception as exc:
                    warnings.append(
                        f'Line {index + 1} ({character}): {candidate} '
                        f'unavailable ({exc}); falling back.')
            duration = _wav_duration(wav_path) or \
                (generation or {}).get('duration') or estimated
            shutil.copyfile(wav_path, clip_path)
            start = line.get('t')
            if start is None:
                start = scene_clocks.get(scene_index, 0.0)
            scene_clocks[scene_index] = max(
                scene_clocks.get(scene_index, 0.0),
                float(start) + float(duration) + 0.25)
            results.append({
                'index': index, 'scene_index': scene_index,
                'character': character, 'text': text,
                'emotion': line.get('emotion') or 'neutral',
                't': round(float(start), 3),
                'duration': round(float(duration), 3),
                'estimated_duration': estimated,
                'wav_path': 'Audio/' + wav_path.name,
                'clip_path': 'Audio/' + clip_path.name,
                'backend_requested': wanted, 'backend_used': used,
                'silent': used == 'silent',
                'voice': {'profile_name': entry.get('profile_name'),
                          'profile_id': entry.get('profile_id')},
                'generation_id': (generation or {}).get('id'),
                'visemes': viseme_track(text, duration, rate)})
        timing = {'script_id': slug, 'backend_requested': backend,
                  'voicebox_url': self.voicebox_url,
                  'silent': all(r['silent'] for r in results),
                  'total_duration': round(max(
                      (r['t'] + r['duration'] for r in results),
                      default=0.0), 3),
                  'lines': results, 'warnings': warnings}
        timing_path = self.audio_dir / (slug[:60] + '_timing.json')
        timing_path.write_text(json.dumps(timing, indent=2,
                                          ensure_ascii=False) + '\n')
        timing['timing_path'] = 'Audio/' + timing_path.name
        return timing
