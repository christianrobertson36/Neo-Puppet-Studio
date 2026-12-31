"""Series / Character / Location manager v1 for Neo Studio.

Data model: JSON manifests in the data volume so they persist across
redeploys (the container's /tmp is a volume):

    <work>/Series/<series-id>/series.json
    <work>/Series/<series-id>/characters/<character-id>.json
    <work>/Series/<series-id>/locations/<location-id>.json

Seeded with Sid Victorious (see docs/sid-victorious-bible.md) on first
use; existing manifests are never overwritten by seeding, so edits made
through the UI/API survive restarts and redeploys.
"""
import json
import os
import re
import tempfile
import threading
from pathlib import Path

ID_RE = re.compile(r'[a-z0-9][a-z0-9-]{0,63}')
MAX_TEXT = 2000
MAX_NAME = 120

SEED_SERIES = {
    'id': 'sid-victorious',
    'name': 'Sid Victorious',
    'tagline': "Britain's Most Unreasonable Man",
    'production': 'Neo Productions',
    'setting': 'Grimlington',
    'tone': 'Dark British satire',
    'audience': '40-75, skewing 55+ male',
    'format': 'Episodes 5-8 minutes; cold-open joke inside 12 seconds '
              '(retention drops 12-22s); vertical Shorts cut from scenes.',
    'analytics': {'subscribers': 139, 'total_views': 56382,
                  'breakout': 'BBC video', 'breakout_views': 39368},
    'bible': 'docs/sid-victorious-bible.md',
    'character_design': 'Whole cast in Sid\'s clay look: long face, big '
                        'nose, spiky proportions, textured clothing, '
                        'A-pose references. Sid reference: '
                        'workspace/user/media_library/image/Sid.png — '
                        'Santa hat is the Christmas variant only; sitcom '
                        'Sid has no Santa hat unless Christian says so.',
    'episodes': [
        {'season': 1, 'number': 1, 'title': 'Every Little Helps'},
        {'season': 1, 'number': 2, 'title': 'Licence to Thrill'},
        {'season': 1, 'number': 3, 'title': 'Bin and Gone'},
        {'season': 1, 'number': 4, 'title': 'Great British Pothole'},
        {'season': 1, 'number': 5, 'title': 'Cash Is King'},
        {'season': 1, 'number': 6, 'title': 'Bring Back the 90s'},
        {'season': 1, 'number': 7, 'title': 'Benefits of Friendship'},
        {'season': 1, 'number': 8, 'title': 'Net Zero Common Sense'},
        {'season': 1, 'number': 9, 'title': 'The Appointment'},
        {'season': 1, 'number': 10, 'title': 'Vote for Sid'},
    ],
}

SEED_CHARACTERS = [
    {'id': 'sid', 'name': 'Sid Victorious', 'role': 'Lead',
     'reference': 'workspace/user/media_library/image/Sid.png',
     'description': "Britain's most unreasonable man. Permanently aggrieved, "
                    'schemes big, executes badly, declares victory anyway. '
                    'Clay look: long face, big nose, spiky blond hair and '
                    'proportions, textured clothing (Union Jack leather '
                    'jacket, striped jumper, ripped jeans, boots), A-pose '
                    'reference. The Santa hat in the reference is the '
                    'Christmas variant only — sitcom Sid has NO Santa hat '
                    'unless Christian says so. No design drift.'},
    {'id': 'sharon', 'name': 'Sharon', 'role': 'Wife',
     'description': "The household's actual government. Dry, unimpressed, "
                    'deflates Sid in one line.'},
    {'id': 'daz', 'name': 'Daz', 'role': 'Mate — schemes',
     'description': "Sid's best mate and partner in terrible plans. "
                    'Always knows a bloke; supplies the fatal flaw.'},
    {'id': 'chardonnay', 'name': 'Chardonnay', 'role': 'Daughter — influencer',
     'description': 'Lives online, films everything, quietly monetising '
                    "her dad's rants."},
    {'id': 'tyler', 'name': 'Tyler', 'role': 'Son — tech',
     'description': "Family IT department. Fixes in seconds what Sid has "
                    'spent the episode declaring war on.'},
    {'id': 'barry', 'name': 'Barry', 'role': 'Neighbour — council reporter',
     'description': 'Next door, keeps a notebook, reports Sid to the '
                    'council for bins, hedges, noise and parking.'},
    {'id': 'councillor-pritchard', 'name': 'Councillor Pritchard',
     'role': 'Councillor — expenses',
     'description': 'Grimlington council\'s smiling face. Fluent in '
                    'consultation-speak; famous for expenses claims.'},
    {'id': 'big-dave', 'name': 'Big Dave', 'role': 'Landlord — Crown & Crisis',
     'description': 'Landlord of Sid\'s local. Big, calm, delivers the '
                    'verdict of ordinary Britain: "Sit down, Sid."'},
    {'id': 'buster', 'name': 'Buster', 'role': 'Dog',
     'description': 'Family dog. Says nothing, judges everything, '
                    'asleep through rants, awake for sausages.'},
]

SEED_LOCATIONS = [
    {'id': 'house-exterior', 'name': "Sid's house — exterior",
     'description': 'Establishing, Barry confrontations, bin wars.'},
    {'id': 'living-room', 'name': 'Living room',
     'description': 'Family scenes, TV news reactions, rant HQ.'},
    {'id': 'kitchen', 'name': 'Kitchen',
     'description': "Sharon's territory; morning rows, kettle diplomacy."},
    {'id': 'bathroom', 'name': 'Bathroom',
     'description': 'Mirror speeches, plumbing disasters.'},
    {'id': 'bedroom', 'name': 'Bedroom',
     'description': 'Night-time grievances, 3 a.m. "and another thing…"'},
    {'id': 'garden', 'name': 'Garden',
     'description': "Fence-line with Barry, DIY schemes, Buster's domain."},
    {'id': 'neighbours-house', 'name': "Neighbours' house (Barry's)",
     'description': 'Curtain-twitching, the notebook.'},
    {'id': 'crown-and-crisis', 'name': 'The Crown & Crisis (pub)',
     'description': "War council with Daz; Big Dave's verdicts."},
    {'id': 'council-offices', 'name': 'Council offices',
     'description': 'Pritchard, forms, queues, "take a ticket".'},
    {'id': 'supermarket', 'name': 'Supermarket',
     'description': 'Self-checkouts, loyalty cards, price rage.'},
    {'id': 'jobcentre', 'name': 'Jobcentre',
     'description': 'Appointments and computer-says-no.'},
    {'id': 'high-street', 'name': 'High street',
     'description': 'Grimlington itself: closed shops, roadworks.'},
    {'id': 'gp-surgery', 'name': 'GP surgery',
     'description': 'Waiting room; receptionist as final boss.'},
    {'id': 'police-station', 'name': 'Police station',
     'description': 'Sid reporting crimes against common sense.'},
    {'id': 'sids-car', 'name': "Sid's car",
     'description': 'Interior rants, parking tickets, Daz riding shotgun.'},
    {'id': 'news-studio', 'name': 'News studio',
     'description': "Rolling-news parody of Sid's latest outrage."},
]

KINDS = ('characters', 'locations')


def slugify(name):
    slug = re.sub(r'[^a-z0-9]+', '-', str(name).lower()).strip('-')
    return slug[:64].strip('-')


def _check_id(value):
    if not isinstance(value, str) or not ID_RE.fullmatch(value):
        raise ValueError('Invalid id: use lowercase letters, digits, hyphens')
    return value


def _check_text(value, field, limit):
    if value is None:
        return ''
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f'{field} must be text up to {limit} characters')
    if re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', value):
        raise ValueError(f'{field} contains control characters')
    return value.strip()


class SeriesManager:
    def __init__(self, work):
        self.root = Path(work) / 'Series'
        self.lock = threading.Lock()
        self.seed()

    # -- paths (safe: ids are slug-validated, no traversal, no symlinks) --
    def _series_dir(self, series_id):
        _check_id(series_id)
        folder = self.root / series_id
        if folder.is_symlink():
            raise ValueError('Series folder is a symlink')
        return folder

    def _item_path(self, series_id, kind, item_id):
        if kind not in KINDS:
            raise ValueError('Unknown kind')
        _check_id(item_id)
        path = self._series_dir(series_id) / kind / (item_id + '.json')
        if path.is_symlink() or path.parent.is_symlink():
            raise ValueError('Manifest path is a symlink')
        return path

    def _write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False,
                                         suffix='.tmp') as tmp:
            json.dump(data, tmp, indent=2, ensure_ascii=False)
            tmp.write('\n')
            name = tmp.name
        os.replace(name, path)

    def _read(self, path):
        if path.is_symlink() or not path.is_file():
            return None
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    # -- seeding (never overwrites existing manifests) --
    def seed(self):
        with self.lock:
            folder = self._series_dir(SEED_SERIES['id'])
            manifest = folder / 'series.json'
            if not manifest.exists():
                self._write(manifest, dict(SEED_SERIES))
            for kind, items in (('characters', SEED_CHARACTERS),
                                ('locations', SEED_LOCATIONS)):
                for item in items:
                    path = self._item_path(SEED_SERIES['id'], kind, item['id'])
                    if not path.exists():
                        self._write(path, dict(item))

    # -- reads --
    def list_series(self):
        out = []
        if self.root.is_dir() and not self.root.is_symlink():
            for folder in sorted(self.root.iterdir()):
                if folder.is_symlink() or not folder.is_dir():
                    continue
                if not ID_RE.fullmatch(folder.name):
                    continue
                data = self._read(folder / 'series.json')
                if data:
                    data = dict(data)
                    data['id'] = folder.name
                    data['characters'] = len(self._items(folder.name, 'characters'))
                    data['locations'] = len(self._items(folder.name, 'locations'))
                    out.append(data)
        return out

    def _items(self, series_id, kind):
        folder = self._series_dir(series_id) / kind
        out = []
        if folder.is_dir() and not folder.is_symlink():
            for path in sorted(folder.glob('*.json')):
                if not ID_RE.fullmatch(path.stem):
                    continue
                data = self._read(path)
                if data:
                    data = dict(data)
                    data['id'] = path.stem
                    out.append(data)
        return out

    def get_series(self, series_id):
        data = self._read(self._series_dir(series_id) / 'series.json')
        if not data:
            return None
        data = dict(data)
        data['id'] = series_id
        data['characters'] = self._items(series_id, 'characters')
        data['locations'] = self._items(series_id, 'locations')
        return data

    # -- CRUD-lite: upsert + delete for characters/locations --
    def upsert_item(self, series_id, kind, payload):
        if kind not in KINDS:
            raise ValueError('Unknown kind')
        if not isinstance(payload, dict):
            raise ValueError('Expected a JSON object')
        if not self._read(self._series_dir(series_id) / 'series.json'):
            raise ValueError('Unknown series')
        name = _check_text(payload.get('name'), 'name', MAX_NAME)
        if not name:
            raise ValueError('name is required')
        item_id = payload.get('id') or slugify(name)
        _check_id(item_id)
        item = {'id': item_id, 'name': name,
                'description': _check_text(payload.get('description'),
                                           'description', MAX_TEXT)}
        if kind == 'characters':
            item['role'] = _check_text(payload.get('role'), 'role', MAX_NAME)
        if payload.get('reference') is not None:
            item['reference'] = _check_text(payload.get('reference'),
                                            'reference', MAX_NAME)
        # Preserve any extra fields already stored (e.g. asset refs).
        path = self._item_path(series_id, kind, item_id)
        with self.lock:
            existing = self._read(path) or {}
            existing.update(item)
            self._write(path, existing)
        return existing

    def delete_item(self, series_id, kind, item_id):
        path = self._item_path(series_id, kind, item_id)
        with self.lock:
            if not path.is_file():
                return False
            path.unlink()
        return True
