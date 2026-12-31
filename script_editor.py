"""Script editor v1 for Neo Studio.

Parses a pasted, human-written script into scenes/lines and builds a
Director-compatible project JSON (the shape templates/director.html saves:
{name, shots:[{name,len,bg,scene,items,sid,idx,mirror,close,mood,keys,
dialogue,audioClips,x,y,size,z,px,py,layers}], soundPath, motion, format,
triggers, triggerRecord}) at <work>/Projects/<slug>.json.

Accepted script syntax (all case-insensitive where shown):
    TITLE: Every Little Helps            (optional, first lines)
    INT. LIVING ROOM - DAY               scene heading (INT/EXT/INT./EXT.)
    EXT. HIGH STREET - NIGHT
    LOCATION: The Crown & Crisis (pub)   scene location (new scene if the
                                         current one already has lines)
    SCENE 2: The Argument                explicit scene
    [camera: close-up, slow zoom]        camera cue (also CAMERA: ...)
    SFX: doorbell rings                  sound cue (also [SFX: ...])
    MUSIC: jaunty brass sting            music cue (also [MUSIC: ...])
    SID                                  character cue (CAPS, own line)
    (angry, pointing)                    parenthetical emotion/action
    That's it. I'm writing to the council!
    Sharon (dry): You wrote last week.   Name: / Name (emotion): dialogue
    Daz: (whispering) I know a bloke.    inline parenthetical
    Sid walks to the window.             plain line = action/narration cue

Defaults: emotion 'neutral', action 'idle', camera wide/static
(z=100, px=py=0). Dialogue timing is estimated sequentially per scene
(see estimate_duration); voice_system replaces it with real audio timing.

Missing-asset reporting compares characters/locations against the
series_manager manifests in <work>/Series/<series-id>/ when present,
otherwise against series_manager's seed data (read-only; this module
never seeds or edits Series data).
"""
import json
import os
import re
import tempfile
import threading
from pathlib import Path

MAX_SCRIPT_CHARS = 200000
MAX_SCENES = 60
MAX_LINES_PER_SCENE = 500

EMOTIONS = ('neutral', 'angry', 'happy', 'sad', 'surprised', 'scared',
            'dry', 'sarcastic', 'excited', 'whispering', 'shouting',
            'smug', 'tired', 'proud', 'confused', 'loving', 'stern')
_EMOTION_WORDS = {
    'angry': 'angry', 'furious': 'angry', 'annoyed': 'angry',
    'happy': 'happy', 'cheerful': 'happy', 'grinning': 'happy',
    'sad': 'sad', 'tearful': 'sad', 'miserable': 'sad',
    'surprised': 'surprised', 'shocked': 'surprised', 'stunned': 'surprised',
    'scared': 'scared', 'terrified': 'scared', 'nervous': 'scared',
    'dry': 'dry', 'deadpan': 'dry', 'unimpressed': 'dry',
    'sarcastic': 'sarcastic', 'sarcasm': 'sarcastic',
    'excited': 'excited', 'thrilled': 'excited',
    'whispering': 'whispering', 'whisper': 'whispering', 'quietly': 'whispering',
    'shouting': 'shouting', 'yelling': 'shouting', 'screaming': 'shouting',
    'smug': 'smug', 'triumphant': 'smug', 'victorious': 'smug',
    'tired': 'tired', 'exhausted': 'tired', 'yawning': 'tired',
    'proud': 'proud', 'confused': 'confused', 'baffled': 'confused',
    'loving': 'loving', 'tender': 'loving', 'stern': 'stern',
    'calm': 'neutral', 'neutral': 'neutral',
}
# Parenthetical / action verb -> Director rig action (director-production.js
# actionNames: wave-left/right, walk, idle, point-left/right, sit, guitar, sing)
_ACTION_WORDS = [
    (r'\bpoint(?:s|ing|ed)?\b.*\bleft\b|\bleft\b.*\bpoint', 'point-left'),
    (r'\bpoint', 'point-right'),
    (r'\bwave[sd]?\b.*\bleft\b|\bleft\b.*\bwave', 'wave-left'),
    (r'\bwav(?:e|es|ing)\b', 'wave-right'),
    (r'\bwalk(?:s|ing|ed)?\b|\bstorms?\b|\bmarches?\b|\bstomps?\b', 'walk'),
    (r'\bsit(?:s|ting)?\b|\bsat\b', 'sit'),
    (r'\bguitar\b|\bstrum', 'guitar'),
    (r'\bsing(?:s|ing)?\b|\bsang\b', 'sing'),
    (r'\bstand(?:s|ing)?\b|\bidle\b|\bwaits?\b|\bstares?\b', 'idle'),
]
_MOOD = {  # Director hmood options: Neutral / Grin / Grit / Surprise
    'happy': 'Grin', 'excited': 'Grin', 'smug': 'Grin', 'proud': 'Grin',
    'loving': 'Grin', 'angry': 'Grit', 'stern': 'Grit', 'shouting': 'Grit',
    'surprised': 'Surprise', 'scared': 'Surprise', 'confused': 'Surprise',
}
_CAMERA_SHOTS = [
    (r'extreme close|ecu\b', 'extreme-close-up', 190, True),
    (r'close[- ]?up|\bcu\b', 'close-up', 150, True),
    (r'medium close|mcu\b', 'medium-close-up', 130, True),
    (r'medium|\bms\b', 'medium', 115, False),
    (r'extreme wide|establishing', 'extreme-wide', 100, False),
    (r'wide|long shot|\bws\b', 'wide', 100, False),
    (r'over[- ]the[- ]shoulder|\bots\b', 'over-shoulder', 125, False),
    (r'low angle', 'low-angle', 115, False),
    (r'high angle|overhead|top shot', 'high-angle', 115, False),
    (r'pov|point of view', 'pov', 120, True),
]
_CAMERA_MOVES = [
    (r'zoom in|push in|dolly in', 'zoom-in'),
    (r'zoom out|pull back|dolly out', 'zoom-out'),
    (r'pan left', 'pan-left'), (r'pan right', 'pan-right'),
    (r'tilt up', 'tilt-up'), (r'tilt down', 'tilt-down'),
    (r'handheld|shaky', 'handheld'), (r'tracking|follow', 'tracking'),
    (r'static|locked|still', 'static'),
]
DEFAULT_CAMERA = {'shot': 'wide', 'movement': 'static', 'z': 100,
                  'px': 0, 'py': 0, 'close': False, 'description': 'wide, static'}

_HEADING_RE = re.compile(
    r'^(INT|EXT|INT\.?/EXT|EXT\.?/INT|I/E)\.?\s+(.+?)(?:\s+[-–—]\s+(.+))?$', re.I)
_LOCATION_RE = re.compile(r'^LOCATION\s*:\s*(.+)$', re.I)
_SCENE_RE = re.compile(r'^SCENE\s*(?:\d+\s*)?[:.\-–—]\s*(.+)$', re.I)
_TITLE_RE = re.compile(r'^(?:TITLE|EPISODE)\s*:\s*(.+)$', re.I)
_CAMERA_RE = re.compile(r'^\[?\s*CAMERA\s*[:\-]\s*(.+?)\]?$', re.I)
_SFX_RE = re.compile(r'^\[?\s*(?:SFX|SOUND(?:\s+EFFECT)?)\s*[:\-]\s*(.+?)\]?$', re.I)
_MUSIC_RE = re.compile(r'^\[?\s*(?:MUSIC|SONG|STING)\s*[:\-]\s*(.+?)\]?$', re.I)
_PAREN_RE = re.compile(r'^\((.+)\)$')
# Name: dialogue / Name (emotion): dialogue -- name is 1-4 capitalised words
_INLINE_RE = re.compile(
    r"^([A-Z][A-Za-z'’.\-]*(?:\s+(?:[A-Z][A-Za-z'’.\-]*|&)){0,3})"
    r"(?:\s*\(([^)]{1,80})\))?\s*:\s+(.+)$")
_CAPS_CUE_RE = re.compile(r"^[A-Z][A-Z0-9'’.\- ]{0,39}$")
_NOT_CUES = {'INT', 'EXT', 'SFX', 'MUSIC', 'CAMERA', 'LOCATION', 'TITLE',
             'SCENE', 'THE END', 'END', 'FADE IN', 'FADE OUT', 'CUT TO',
             'CONTINUED', 'MORE', 'V.O.', 'O.S.'}


def slugify(name):
    slug = re.sub(r'[^a-z0-9]+', '-', str(name or '').lower()).strip('-')
    return (slug[:64].strip('-') or 'untitled')


def estimate_duration(text, wpm=150):
    """Seconds to speak `text` at ~150 wpm, plus punctuation pauses."""
    text = str(text or '').strip()
    if not text:
        return 0.0
    words = len(re.findall(r"[\w'’]+", text))
    seconds = words * 60.0 / max(40.0, float(wpm))
    seconds += 0.35 * len(re.findall(r'[.!?…]+', text))
    seconds += 0.15 * len(re.findall(r'[,;:—–]', text))
    return round(max(0.6, seconds), 3)


def parse_camera(description, base=None):
    """Camera dict from a free-text cue, inheriting unspecified fields."""
    cam = dict(base or DEFAULT_CAMERA)
    text = str(description or '').strip()
    low = text.lower()
    for pattern, shot, z, close in _CAMERA_SHOTS:
        if re.search(pattern, low):
            cam.update(shot=shot, z=z, close=close)
            break
    for pattern, move in _CAMERA_MOVES:
        if re.search(pattern, low):
            cam['movement'] = move
            if move == 'zoom-in':
                cam['z'] = min(200, cam['z'] + 25)
            elif move == 'zoom-out':
                cam['z'] = max(100, cam['z'] - 15)
            elif move == 'pan-left':
                cam['px'] = -160
            elif move == 'pan-right':
                cam['px'] = 160
            elif move == 'tilt-up':
                cam['py'] = -90
            elif move == 'tilt-down':
                cam['py'] = 90
            break
    cam['description'] = text or cam.get('description', 'wide, static')
    return cam


def _emotion_action(text):
    """Split a parenthetical into (emotion, raw_action, rig_action)."""
    low = str(text or '').lower()
    emotion = next((v for k, v in _EMOTION_WORDS.items()
                    if re.search(r'\b' + k + r'\b', low)), None)
    rig = next((a for p, a in _ACTION_WORDS if re.search(p, low)), None)
    return emotion, (str(text).strip() or None), rig


def _title_case_name(name):
    name = re.sub(r'\s+', ' ', str(name)).strip(' .')
    if name.isupper():
        name = name.title()
    return name


def _new_scene(index, name=None, heading=None, interior_exterior=None,
               location=None, time_of_day=None):
    return {'index': index, 'name': name or location or f'Scene {index + 1}',
            'heading': heading, 'interior_exterior': interior_exterior,
            'location': location, 'time_of_day': time_of_day,
            'camera': dict(DEFAULT_CAMERA), 'characters': [],
            'lines': [], 'duration': 0.0}


def parse_script(text, title=None):
    """Parse pasted script text -> {title, slug, characters, scenes, warnings}."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError('Script text is required')
    if len(text) > MAX_SCRIPT_CHARS:
        raise ValueError(f'Script exceeds {MAX_SCRIPT_CHARS} characters')
    raw_lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    scenes, warnings = [], []
    scene = None
    speaker = None          # current character cue awaiting/continuing dialogue
    pending = {}            # emotion/action from a parenthetical
    last_dialogue = None

    def ensure_scene():
        nonlocal scene
        if scene is None:
            scene = _new_scene(len(scenes))
            scenes.append(scene)
        if len(scenes) > MAX_SCENES:
            raise ValueError(f'More than {MAX_SCENES} scenes')
        return scene

    def start_scene(**kw):
        nonlocal scene, speaker, pending, last_dialogue
        scene = _new_scene(len(scenes), **kw)
        scenes.append(scene)
        if len(scenes) > MAX_SCENES:
            raise ValueError(f'More than {MAX_SCENES} scenes')
        speaker, pending, last_dialogue = None, {}, None
        return scene

    def add_line(line):
        s = ensure_scene()
        if len(s['lines']) >= MAX_LINES_PER_SCENE:
            raise ValueError('Too many lines in one scene')
        line.setdefault('camera', dict(s['camera']))
        s['lines'].append(line)
        return line

    def add_dialogue(character, dialogue, paren=None):
        nonlocal last_dialogue
        emotion, action, rig = (None, None, None)
        if paren:
            emotion, action, rig = _emotion_action(paren)
        if pending:
            emotion = emotion or pending.get('emotion')
            action = action or pending.get('action')
            rig = rig or pending.get('rig_action')
        # Inline leading parenthetical: "(whispering) I know a bloke."
        m = re.match(r'^\(([^)]{1,80})\)\s*(.+)$', dialogue)
        if m:
            e2, a2, r2 = _emotion_action(m.group(1))
            emotion, action, rig = emotion or e2, action or a2, rig or r2
            dialogue = m.group(2).strip()
        if not emotion:
            if dialogue.isupper() and len(dialogue) > 3:
                emotion = 'shouting'
            elif dialogue.endswith('!'):
                emotion = 'excited'
            else:
                emotion = 'neutral'
        s = ensure_scene()
        if character not in s['characters']:
            s['characters'].append(character)
        last_dialogue = add_line({
            'type': 'dialogue', 'character': character, 'text': dialogue,
            'emotion': emotion, 'action': action or rig or 'idle',
            'rig_action': rig or 'idle',
            'duration': estimate_duration(dialogue)})
        return last_dialogue

    for i, raw in enumerate(raw_lines):
        line = raw.strip()
        nxt = next((r.strip() for r in raw_lines[i + 1:] if r.strip()), '')
        if not line:
            speaker, last_dialogue = None, None
            continue
        if line.startswith('#'):
            continue
        m = _TITLE_RE.match(line)
        if m and not scenes and title is None:
            title = m.group(1).strip()
            speaker = None
            continue
        m = _HEADING_RE.match(line)
        if m and len(line) < 120:
            kind = m.group(1).upper().replace('.', '')
            location = _title_case_name(m.group(2)) if m.group(2).isupper() \
                else m.group(2).strip()
            tod = (m.group(3) or '').strip().title() or None
            start_scene(name=location, heading=line,
                        interior_exterior=kind, location=location,
                        time_of_day=tod)
            continue
        m = _SCENE_RE.match(line)
        if m and not speaker:
            start_scene(name=m.group(1).strip(), heading=line)
            continue
        m = _LOCATION_RE.match(line)
        if m:
            location = m.group(1).strip()
            if scene is None or scene['lines']:
                start_scene(name=location, location=location)
            else:
                scene['location'] = location
                if scene['name'].startswith('Scene '):
                    scene['name'] = location
            speaker = None
            continue
        m = _CAMERA_RE.match(line)
        if m:
            s = ensure_scene()
            s['camera'] = parse_camera(m.group(1), s['camera'])
            add_line({'type': 'camera', 'text': m.group(1).strip(),
                      'camera': dict(s['camera']), 'duration': 0.0})
            speaker = None
            continue
        m = _SFX_RE.match(line) or _MUSIC_RE.match(line)
        if m:
            kind = 'sfx' if _SFX_RE.match(line) else 'music'
            add_line({'type': kind, 'text': m.group(1).strip(),
                      'duration': 1.0 if kind == 'sfx' else 0.0})
            speaker = None
            continue
        m = _PAREN_RE.match(line)
        if m and speaker:
            emotion, action, rig = _emotion_action(m.group(1))
            pending = {'emotion': emotion, 'action': action, 'rig_action': rig}
            continue
        m = _INLINE_RE.match(line)
        # Guard: "Note: ..." narration is rare in scripts; a 1-4 word
        # capitalised prefix before ": " is treated as a speaker cue.
        if m and m.group(1).upper() not in _NOT_CUES:
            speaker = _title_case_name(m.group(1))
            add_dialogue(speaker, m.group(3).strip(), m.group(2))
            pending = {}
            continue
        if (_CAPS_CUE_RE.match(line) and line.upper() not in _NOT_CUES
                and len(line.split()) <= 4 and nxt
                and not nxt.isupper()):
            speaker = _title_case_name(line)
            pending = {}
            continue
        if speaker:
            # Continuation of the current speech (wrapped dialogue line).
            if last_dialogue is not None and \
                    last_dialogue['character'] == speaker:
                last_dialogue['text'] += ' ' + line
                last_dialogue['duration'] = estimate_duration(
                    last_dialogue['text'])
            else:
                add_dialogue(speaker, line)
                pending = {}
            continue
        # Plain line with no speaker: action / narration cue.
        emotion, action, rig = _emotion_action(line)
        add_line({'type': 'action', 'text': line,
                  'action': action, 'rig_action': rig or 'idle',
                  'emotion': emotion or 'neutral', 'duration': 1.5})

    scenes = [s for s in scenes if s['lines'] or s['heading'] or s['location']]
    if not scenes:
        raise ValueError('No scenes found in script')
    characters = []
    clock = 0.0
    for index, s in enumerate(scenes):
        s['index'] = index
        t = 0.0
        for line in s['lines']:
            line['t'] = round(t, 3)
            line['scene_index'] = index
            t += float(line.get('duration') or 0.0)
            if line['type'] in ('dialogue', 'action', 'sfx'):
                t += 0.25  # beat between cues
            if line['type'] == 'dialogue' and \
                    line['character'] not in characters:
                characters.append(line['character'])
        s['duration'] = s['len'] = round(max(2.0, t + 0.25), 3)
        s['start'] = round(clock, 3)
        clock += s['duration']
    if not characters:
        warnings.append('No dialogue found; check character cues '
                        '(CAPS name on its own line, or "Name: dialogue").')
    title = (title or 'Untitled').strip()[:120]
    return {'title': title, 'slug': slugify(title), 'characters': characters,
            'scenes': scenes, 'warnings': warnings,
            'duration': round(clock, 3)}


def _norm(value):
    return re.sub(r'[^a-z0-9]+', ' ', str(value or '').lower()).strip()


def _matches(name, known):
    """True if script name matches a known character/location entry."""
    n = _norm(name)
    if not n:
        return False
    for entry in known:
        for candidate in (entry.get('name'), entry.get('id')):
            c = _norm(candidate)
            if not c:
                continue
            if n == c or n in c or c in n:
                return True
            # First-name match: "Sid" -> "Sid Victorious", "Pritchard" ->
            # "Councillor Pritchard".
            if n in c.split() or c.split()[0] == n.split()[0] and \
                    len(n.split()) == 1:
                return True
    return False


class ScriptStudio:
    """Parse scripts and build Director projects under <work>/Projects/."""

    def __init__(self, work):
        self.work = Path(work)
        self.projects_dir = self.work / 'Projects'
        self.lock = threading.Lock()

    def parse(self, text, title=None):
        return parse_script(text, title=title)

    # -- series data (read-only) -------------------------------------------
    def _series_entries(self, series_id):
        """(characters, locations, source) from manifests or seed data."""
        root = self.work / 'Series' / str(series_id)
        out = {}
        for kind in ('characters', 'locations'):
            items = []
            folder = root / kind
            if folder.is_dir() and not folder.is_symlink():
                for path in sorted(folder.glob('*.json')):
                    if path.is_symlink():
                        continue
                    try:
                        data = json.loads(path.read_text())
                    except (OSError, ValueError):
                        continue
                    if isinstance(data, dict):
                        data.setdefault('id', path.stem)
                        items.append(data)
            out[kind] = items
        if out['characters'] or out['locations']:
            return out['characters'], out['locations'], 'manifests'
        try:
            import series_manager
            if series_id == series_manager.SEED_SERIES['id']:
                return (list(series_manager.SEED_CHARACTERS),
                        list(series_manager.SEED_LOCATIONS), 'seed')
        except Exception:
            pass
        return [], [], 'none'

    def missing_assets(self, parsed, series_id='sid-victorious'):
        """Characters/locations in the script with no series entry, plus
        characters with no obvious rig asset in <work>/Assets/."""
        if isinstance(parsed, str):
            parsed = self.parse(parsed)
        known_chars, known_locs, source = self._series_entries(series_id)
        missing_chars = [c for c in parsed.get('characters', [])
                         if not _matches(c, known_chars)]
        locations = []
        for s in parsed.get('scenes', []):
            loc = s.get('location')
            if loc and loc not in locations:
                locations.append(loc)
        missing_locs = [loc for loc in locations
                        if not _matches(loc, known_locs)]
        asset_names = []
        assets = self.work / 'Assets'
        if assets.is_dir():
            asset_names = [_norm(p.name) for p in assets.iterdir()
                           if p.is_file()]
        rig_missing = [c for c in parsed.get('characters', [])
                       if not any(_norm(c) in a or
                                  _norm(c).split()[0] in a.split()
                                  for a in asset_names)]
        return {'series_id': series_id, 'source': source,
                'characters': missing_chars, 'locations': missing_locs,
                'known_characters': [c.get('name') for c in known_chars],
                'known_locations': [loc.get('name') for loc in known_locs],
                'rig_assets_missing': rig_missing}

    # -- Director project ---------------------------------------------------
    def build_project(self, text_or_parsed, title=None,
                      series_id='sid-victorious', save=True):
        """-> {slug, path, project, parsed, missing_assets}

        path is 'Projects/<slug>.json' (None when save=False). Shots use
        placeholder items (im/rig None) named for each character: Director
        will flag missing images until rigs are attached, which is the
        honest state -- see missing_assets.
        """
        parsed = self.parse(text_or_parsed, title=title) \
            if isinstance(text_or_parsed, str) else text_or_parsed
        if title:
            parsed = dict(parsed, title=title, slug=slugify(title))
        shots = []
        for s in parsed['scenes']:
            cam = s.get('camera') or dict(DEFAULT_CAMERA)
            chars = s.get('characters') or []
            items, layers = [], []
            for n, character in enumerate(chars):
                x = 960 if len(chars) == 1 else \
                    round(960 + (n - (len(chars) - 1) / 2) * 560)
                actor_id = f"{slugify(character)}-{s['index'] + 1}"
                cues = [{'t': line['t'], 'action': line['rig_action']}
                        for line in s['lines']
                        if line['type'] == 'dialogue'
                        and line['character'] == character
                        and line.get('rig_action') not in (None, 'idle')]
                item = {'id': actor_id, 'name': character, 'im': None,
                        'x': x, 'y': 620, 'size': 64, 'front': True,
                        'fx': 'Still', 'tile': -1, 'rot': 0, 'shadow': True,
                        'rig': None, 'rigCues': cues, 'rigViewCues': [],
                        'rigTravel': [], 'rigVoice': True, 'rigBlink': True,
                        'character': character}
                items.append(item)
                layers.append({'id': actor_id, 'x': x, 'y': 620,
                               'size': 64, 'rot': 0})
            by_character = {it['character']: it['id'] for it in items}
            dialogue = [{
                't': line['t'], 'duration': line['duration'],
                'actorId': by_character.get(line['character'], ''),
                'text': line['text'], 'character': line['character'],
                'emotion': line['emotion'], 'action': line['action'],
                'rig_action': line['rig_action'],
                'camera': line.get('camera') or cam, 'caption': True,
            } for line in s['lines'] if line['type'] == 'dialogue']
            keys = [{'t': line['t'], 'x': 0, 'y': 0, 'size': 100,
                     'z': (line.get('camera') or cam)['z'],
                     'px': (line.get('camera') or cam)['px'],
                     'py': (line.get('camera') or cam)['py'],
                     'layers': [dict(layer) for layer in layers]}
                    for line in s['lines'] if line['type'] == 'camera']
            first_emotion = dialogue[0]['emotion'] if dialogue else 'neutral'
            shots.append({
                'name': s['name'], 'len': s['len'], 'bg': 'Slate',
                'scene': None, 'items': items, 'sid': 'Hidden', 'idx': 0,
                'mirror': 1, 'close': bool(cam.get('close')),
                'mood': _MOOD.get(first_emotion, 'Neutral'),
                'keys': keys, 'dialogue': dialogue, 'audioClips': [],
                'x': 0, 'y': 0, 'size': 100, 'z': cam['z'],
                'px': cam['px'], 'py': cam['py'], 'layers': layers,
                # Extra, ignored by Director, kept for script/voice tools:
                'location': s.get('location'),
                'interior_exterior': s.get('interior_exterior'),
                'time_of_day': s.get('time_of_day'),
                'camera': cam,
                'cues': [line for line in s['lines']
                         if line['type'] in ('action', 'sfx', 'music')],
            })
        missing = self.missing_assets(parsed, series_id=series_id)
        project = {
            'name': parsed['title'], 'shots': shots, 'soundPath': None,
            'motion': '45', 'format': 'landscape',
            'triggers': {'q': 'wave-left', 'e': 'wave-right', 'w': 'walk',
                         's': 'idle', 'a': 'point-left', 'd': 'point-right',
                         'z': 'sit', 'g': 'guitar', 'v': 'sing'},
            'triggerRecord': False,
            'script': {'slug': parsed['slug'],
                       'characters': parsed['characters'],
                       'scenes': parsed['scenes'],
                       'warnings': parsed['warnings'],
                       'missing_assets': missing},
        }
        path = None
        if save:
            self.projects_dir.mkdir(parents=True, exist_ok=True)
            target = self.projects_dir / (parsed['slug'] + '.json')
            if target.is_symlink():
                raise ValueError('Project path is a symlink')
            with self.lock, tempfile.NamedTemporaryFile(
                    'w', dir=self.projects_dir, delete=False,
                    suffix='.tmp') as tmp:
                json.dump(project, tmp, indent=2, ensure_ascii=False)
                tmp.write('\n')
                tmp_name = tmp.name
            os.replace(tmp_name, target)
            path = 'Projects/' + target.name
        return {'slug': parsed['slug'], 'path': path, 'project': project,
                'parsed': parsed, 'missing_assets': missing}

    build = build_project
