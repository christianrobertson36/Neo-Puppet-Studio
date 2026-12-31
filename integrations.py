"""Drive-manifest import queue + n8n webhook wiring for Neo Puppet Studio.

V1 scope, honestly:

* Google Drive: this module holds NO Google credentials and never talks to
  Drive. It accepts a *manifest* (JSON listing files/folders, e.g. produced
  by the existing Muse Google Drive connector or pasted by hand), validates
  it, and queues one import job whose items wait in ``awaiting_download``
  until the actual bytes arrive via that connector or a manual upload in
  Studio/Director. Items whose suggested target already exists in the data
  dir are reported as ``already_present``.
* n8n: the webhook URL is saved in ``<work>/Integrations/config.json``
  (falling back to the existing ``N8N_WEBHOOK_URL`` environment variable,
  which the current ``/prepare/...`` flow in app.py still reads directly).
  ``test_n8n`` sends a distinct ``neo.ping`` event; ``trigger_n8n`` posts a
  prepare-job payload. The completion callback already exists in app.py:
  n8n calls ``POST /finish-character`` with header ``X-Character-Job: <job>``
  once it has written Puppet.psd/Cutout.png for that job.

Jobs and config persist as JSON in the data dir (atomic replace, symlink
refusal, capped history) so status survives restarts/redeploys. Webhook
URLs are masked in ``get_config``/job records: the full URL can act as a
secret, so it is never echoed back to the browser.

Parent wiring (app.py is intentionally untouched by this change)::

    import integrations
    integrations_mgr = integrations.Integrations(work)
    # GET  /integrations                 -> templates/integrations.html
    # GET  /manual                       -> docs/manual.md (render or serve)
    # GET  /api/integrations/config      -> integrations_mgr.get_config()
    # POST /api/integrations/config      -> set_config(body)
    # POST /api/integrations/n8n/test    -> test_n8n()
    # POST /api/integrations/n8n/trigger -> trigger_n8n(body)
    # POST /api/integrations/drive-manifest -> drive_manifest_import(body)
    # GET  /api/integrations/jobs        -> list_jobs()
    # GET  /api/integrations/status      -> status()
    # POST endpoints: keep the existing X-Neo/Origin checks from app.py.
"""
import json
import os
import re
import secrets
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

MAX_MANIFEST_BYTES = 1_000_000
MAX_FILES = 500
MAX_FOLDERS = 200
MAX_FILE_SIZE = 2_000_000_000
MAX_JOBS_KEPT = 200
MAX_PAYLOAD_BYTES = 64_000
MAX_URL = 2048

# Extension -> data-dir folder the rest of Studio already understands.
TARGET_FOLDERS = {
    '.png': 'Assets', '.jpg': 'Assets', '.jpeg': 'Assets',
    '.webp': 'Assets', '.psd': 'Assets', '.puppet': 'Assets',
    '.mp4': 'Scenes', '.webm': 'Scenes',
    '.mp3': 'Audio', '.wav': 'Audio', '.m4a': 'Audio', '.ogg': 'Audio',
    '.json': 'Projects', '.txt': 'Projects', '.lrc': 'Projects',
    '.zip': 'Imports',
}
# Keys that must never be accepted/stored: no credentials, anywhere.
CREDENTIAL_KEYS = {
    'access_token', 'refresh_token', 'id_token', 'client_secret',
    'client_id', 'password', 'passwd', 'api_key', 'apikey', 'secret',
    'authorization', 'cookie', 'private_key', 'service_account',
    'credentials', 'token',
}
CONFIG_KEYS = {'n8n_webhook_url'}
JOB_STATUSES = {'queued', 'awaiting_download', 'already_present', 'sent',
                'done', 'failed', 'cancelled'}
DRIVE_NEXT_STEPS = (
    'No Drive credentials are stored in Neo Studio and this server cannot '
    'download from Google Drive by itself. Download each file with the '
    'existing Muse Google Drive connector (or manually from Drive in your '
    'browser), then upload it in Puppet Studio (/) or Director (/director) '
    'so it lands in the suggested target folder. Re-submit the manifest '
    'afterwards: items already on the server report as already_present.'
)


def _reject_credentials(value, where='manifest'):
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str) and key.strip().lower() in CREDENTIAL_KEYS:
                raise ValueError(
                    f'{where} contains a credential field ({key!r}); '
                    'Neo Studio never accepts or stores credentials')
            _reject_credentials(item, where)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _reject_credentials(item, where)


def _clean_text(value, field, limit=300):
    if value is None:
        return ''
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f'{field} must be text up to {limit} characters')
    if re.search(r'[\x00-\x1f\x7f]', value):
        raise ValueError(f'{field} contains control characters')
    return value.strip()


def _safe_rel_path(value, field):
    """A Drive-side relative path: display/target hint only, never trusted
    as a filesystem path. Reject traversal/absolute/backslash forms."""
    text = _clean_text(value, field, 500)
    if not text:
        return ''
    if text.startswith(('/', '\\')) or '\\' in text or ':' in text.split('/')[0]:
        raise ValueError(f'{field} must be a relative path: {value!r}')
    parts = text.split('/')
    if any(part in ('', '.', '..') for part in parts):
        raise ValueError(f'{field} contains an unsafe path segment: {value!r}')
    return text


def _target_name(name):
    """Map a Drive filename to the [A-Za-z0-9_-]{1,80}.ext shape the
    existing Studio library routes accept."""
    stem, dot, ext = name.rpartition('.')
    if not dot:
        stem, ext = name, ''
    stem = re.sub(r'[^A-Za-z0-9_-]+', '_', stem).strip('_-')[:80].strip('_-')
    if not stem:
        stem = 'imported'
    return stem + ('.' + ext.lower() if ext else '')


def _mask_url(url):
    if not url:
        return None
    parts = urlsplit(url)
    tail = parts.path.rstrip('/').rsplit('/', 1)[-1]
    masked_tail = (tail[:4] + '…') if len(tail) > 4 else '…'
    return f'{parts.scheme}://{parts.netloc}/…/{masked_tail}'


def validate_webhook_url(url):
    """Return the cleaned URL, or '' to clear. LAN http is allowed (local
    n8n on TrueNAS); embedded credentials and fragments are not."""
    if url is None:
        return ''
    if not isinstance(url, str) or len(url) > MAX_URL:
        raise ValueError('n8n_webhook_url must be a URL up to 2048 characters')
    url = url.strip()
    if not url:
        return ''
    if re.search(r'[\s\x00-\x1f\x7f]', url):
        raise ValueError('n8n_webhook_url contains whitespace/control characters')
    parts = urlsplit(url)
    if parts.scheme not in ('http', 'https') or not parts.hostname:
        raise ValueError('n8n_webhook_url must be an http(s) URL with a host')
    if parts.username or parts.password:
        raise ValueError('n8n_webhook_url must not embed a username/password')
    if parts.fragment:
        raise ValueError('n8n_webhook_url must not contain a #fragment')
    return url


def _default_opener(url, data, headers, timeout):
    req = urllib.request.Request(url, data=data, headers=headers, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return response.status, response.read(65536)
    except urllib.error.HTTPError as exc:  # n8n answered; report its status
        return exc.code, exc.read(65536)


class Integrations:
    """Drive manifest queue + n8n webhook config/test/trigger + status.

    ``opener(url, data, headers, timeout) -> (status, body_bytes)`` is
    injectable for tests; the default posts JSON with urllib.
    """

    def __init__(self, work, opener=None, timeout=15):
        self.work = Path(work)
        self.root = self.work / 'Integrations'
        self.opener = opener or _default_opener
        self.timeout = timeout
        self.lock = threading.Lock()
        if self.root.is_symlink():
            raise ValueError('Integrations folder is a symlink')
        self.root.mkdir(parents=True, exist_ok=True)

    # -- storage ---------------------------------------------------------
    def _path(self, name):
        path = self.root / name
        if path.is_symlink():
            raise ValueError(f'{name} is a symlink')
        return path

    def _read_json(self, name, default):
        path = self._path(name)
        if not path.is_file():
            return default
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            return default
        return data if isinstance(data, type(default)) else default

    def _write_json(self, name, data):
        path = self._path(name)
        with tempfile.NamedTemporaryFile('w', dir=self.root, delete=False,
                                         suffix='.tmp') as tmp:
            json.dump(data, tmp, indent=2, ensure_ascii=False)
            tmp.write('\n')
            tmp_name = tmp.name
        os.replace(tmp_name, path)

    def _load_config(self):
        config = self._read_json('config.json', {})
        url = config.get('n8n_webhook_url') or ''
        source = 'config' if url else None
        if not url:
            url = (os.environ.get('N8N_WEBHOOK_URL') or '').strip()
            source = 'env' if url else None
        return {'n8n_webhook_url': url, 'source': source}

    def _record_job(self, job):
        with self.lock:
            jobs = self._read_json('jobs.json', [])
            jobs.append(job)
            self._write_json('jobs.json', jobs[-MAX_JOBS_KEPT:])
        return json.loads(json.dumps(job))  # detached copy

    # -- config ----------------------------------------------------------
    def get_config(self):
        """Public config view. The webhook URL is masked on purpose."""
        config = self._load_config()
        return {
            'n8n_configured': bool(config['n8n_webhook_url']),
            'n8n_webhook_url_masked': _mask_url(config['n8n_webhook_url']),
            'n8n_source': config['source'],
            'drive_credentials_stored': False,
            'drive_next_steps': DRIVE_NEXT_STEPS,
            'finish_character_callback': (
                'POST /finish-character with header X-Character-Job: <job> '
                '(already implemented in app.py)'),
        }

    def set_config(self, config):
        """Save {'n8n_webhook_url': 'https://…/webhook/…'} ('' clears it,
        falling back to N8N_WEBHOOK_URL). No other keys, no credentials."""
        if not isinstance(config, dict):
            raise ValueError('config must be a JSON object')
        _reject_credentials(config, 'config')
        unknown = set(config) - CONFIG_KEYS
        if unknown:
            raise ValueError('Unknown config keys: ' + ', '.join(sorted(unknown)))
        if 'n8n_webhook_url' not in config:
            raise ValueError('config must include n8n_webhook_url')
        url = validate_webhook_url(config['n8n_webhook_url'])
        with self.lock:
            self._write_json('config.json', {'n8n_webhook_url': url})
        return self.get_config()

    # -- n8n -------------------------------------------------------------
    def _post_n8n(self, kind, payload):
        config = self._load_config()
        job = {'id': secrets.token_hex(8), 'kind': kind,
               'created': time.time(), 'event': payload.get('event')}
        if not config['n8n_webhook_url']:
            job.update(status='failed',
                       error='No n8n webhook URL configured '
                             '(set one here or via N8N_WEBHOOK_URL)')
            return self._record_job(job)
        try:
            data = json.dumps(payload).encode()
        except (TypeError, ValueError):
            raise ValueError('payload must be JSON-serialisable')
        if len(data) > MAX_PAYLOAD_BYTES:
            raise ValueError('payload too large')
        try:
            status, body = self.opener(
                config['n8n_webhook_url'], data,
                {'Content-Type': 'application/json'}, self.timeout)
        except Exception as exc:  # network/DNS/timeout: report, don't raise
            job.update(status='failed',
                       error=f'n8n unreachable: {exc}'[:300])
            return self._record_job(job)
        snippet = body.decode('utf-8', 'replace')[:500] if body else ''
        job.update(status='sent' if 200 <= status < 300 else 'failed',
                   http_status=status, response=snippet)
        if job['status'] == 'failed':
            job['error'] = f'n8n answered HTTP {status}'
        return self._record_job(job)

    def test_n8n(self):
        """Ping the webhook with a distinct event so the n8n workflow can
        branch/ignore it instead of treating it as a prepare job. Make
        sure the workflow checks `event` before doing prepare work."""
        return self._post_n8n('n8n-test', {
            'event': 'neo.ping', 'source': 'neo-puppet-studio',
            'ts': int(time.time()),
            'note': 'Connection test from Neo Studio Integrations. '
                    'Not a character prepare job.',
        })

    def trigger_n8n(self, payload=None):
        """Trigger the prepare-character workflow.

        ``payload`` may be a job id string (sent as {'job': id}, matching
        the existing /prepare flow), a dict merged into the payload, or
        None. The workflow finishes by calling POST /finish-character
        with header X-Character-Job: <job> (already in app.py)."""
        body = {'event': 'prepare-character', 'source': 'neo-puppet-studio',
                'ts': int(time.time())}
        if isinstance(payload, str):
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', payload):
                raise ValueError('job id must be 1-128 letters/digits/-/_')
            body['job'] = payload
        elif payload is not None:
            if not isinstance(payload, dict):
                raise ValueError('payload must be a job id or a JSON object')
            _reject_credentials(payload, 'payload')
            body.update(payload)
            body.setdefault('event', 'prepare-character')
        return self._post_n8n('n8n-trigger', body)

    # -- Drive manifest import -------------------------------------------
    def drive_manifest_import(self, manifest):
        """Validate a Drive manifest and queue an import job.

        Accepts a dict, a bare file list, or JSON text/bytes::

            {"source": "google-drive",
             "folder": {"id": "…", "name": "Neo Productions/Sid Victorious"},
             "folders": [{"id": "…", "name": "Scenes"}],
             "files": [{"id": "…", "name": "Sid.png",
                        "mimeType": "image/png", "size": 12345,
                        "modifiedTime": "2026-12-30T…Z",
                        "path": "Characters/Sid.png"}]}

        Nothing is downloaded (no credentials); each item is queued as
        awaiting_download, or already_present if its suggested target
        file already exists in the data dir.
        """
        if isinstance(manifest, (str, bytes)):
            raw = manifest.encode() if isinstance(manifest, str) else manifest
            if len(raw) > MAX_MANIFEST_BYTES:
                raise ValueError('manifest too large (max 1 MB)')
            try:
                manifest = json.loads(raw)
            except ValueError:
                raise ValueError('manifest is not valid JSON')
        if isinstance(manifest, list):
            manifest = {'files': manifest}
        if not isinstance(manifest, dict):
            raise ValueError('manifest must be a JSON object or file list')
        _reject_credentials(manifest)
        files = manifest.get('files')
        if not isinstance(files, list) or not files:
            raise ValueError('manifest.files must be a non-empty list')
        if len(files) > MAX_FILES:
            raise ValueError(f'manifest lists too many files (max {MAX_FILES})')
        folders = manifest.get('folders') or []
        if not isinstance(folders, list) or len(folders) > MAX_FOLDERS:
            raise ValueError(f'manifest.folders must be a list (max {MAX_FOLDERS})')
        folder = manifest.get('folder') or {}
        if isinstance(folder, str):
            folder = {'name': folder}
        if not isinstance(folder, dict):
            raise ValueError('manifest.folder must be an object or name')

        folder_names = []
        for entry in folders:
            if not isinstance(entry, dict):
                raise ValueError('each manifest.folders entry must be an object')
            name = _safe_rel_path(entry.get('path') or entry.get('name'),
                                  'folder name')
            if not name:
                raise ValueError('each folder needs a name')
            folder_names.append(name)

        items, seen_ids, seen_targets = [], set(), set()
        for entry in files:
            if not isinstance(entry, dict):
                raise ValueError('each manifest.files entry must be an object')
            name = _clean_text(entry.get('name'), 'file name')
            if not name or '/' in name or '\\' in name or name in ('.', '..'):
                raise ValueError(f'bad file name: {entry.get("name")!r}')
            ext = ('.' + name.rpartition('.')[2].lower()) if '.' in name else ''
            if ext not in TARGET_FOLDERS:
                raise ValueError(
                    f'unsupported file type {name!r}; supported: '
                    + ', '.join(sorted(TARGET_FOLDERS)))
            drive_id = _clean_text(entry.get('id'), 'file id', 200)
            if drive_id:
                if drive_id in seen_ids:
                    raise ValueError(f'duplicate Drive file id: {drive_id}')
                seen_ids.add(drive_id)
            size = entry.get('size')
            if size is not None:
                if isinstance(size, str) and size.isdigit():
                    size = int(size)  # Drive API returns size as a string
                if not isinstance(size, int) or isinstance(size, bool) \
                        or not 0 <= size <= MAX_FILE_SIZE:
                    raise ValueError(f'bad size for {name!r}')
            rel_path = _safe_rel_path(entry.get('path'), 'file path')
            target = f"{TARGET_FOLDERS[ext]}/{_target_name(name)}"
            if target in seen_targets:
                raise ValueError(f'two files map to the same target: {target}')
            seen_targets.add(target)
            present = (self.work / target).is_file() \
                and not (self.work / target).is_symlink()
            items.append({
                'name': name, 'drive_id': drive_id or None,
                'mime_type': _clean_text(
                    entry.get('mimeType') or entry.get('mime_type'),
                    'mimeType', 200) or None,
                'size': size, 'path': rel_path or None,
                'modified_time': _clean_text(
                    entry.get('modifiedTime') or entry.get('modified_time'),
                    'modifiedTime', 64) or None,
                'target': target,
                'status': 'already_present' if present else 'awaiting_download',
            })

        job = {
            'id': secrets.token_hex(8), 'kind': 'drive-import',
            'created': time.time(),
            'status': 'done' if all(i['status'] == 'already_present'
                                    for i in items) else 'awaiting_download',
            'source': _clean_text(manifest.get('source'), 'source', 64)
                      or 'google-drive',
            'folder': {'id': _clean_text(folder.get('id'), 'folder id', 200)
                             or None,
                       'name': _safe_rel_path(folder.get('name'),
                                              'folder name') or None},
            'folders': folder_names,
            'items': items,
            'counts': {
                'files': len(items),
                'awaiting_download': sum(
                    i['status'] == 'awaiting_download' for i in items),
                'already_present': sum(
                    i['status'] == 'already_present' for i in items),
            },
            'next_steps': DRIVE_NEXT_STEPS,
        }
        return self._record_job(job)

    # -- status ----------------------------------------------------------
    def list_jobs(self, kind=None, limit=50):
        """Newest first. ``kind``: drive-import | n8n-test | n8n-trigger."""
        if kind is not None and kind not in ('drive-import', 'n8n-test',
                                             'n8n-trigger'):
            raise ValueError('unknown job kind')
        limit = max(1, min(int(limit), MAX_JOBS_KEPT))
        with self.lock:
            jobs = self._read_json('jobs.json', [])
        selected = [j for j in jobs if kind is None or j.get('kind') == kind]
        return json.loads(json.dumps(selected[-limit:][::-1]))

    def status(self, job_id=None):
        """One job by id, or an overall summary when job_id is None."""
        jobs = self.list_jobs(limit=MAX_JOBS_KEPT)
        if job_id is not None:
            for job in jobs:
                if job.get('id') == job_id:
                    return job
            return None
        counts = {}
        for job in jobs:
            key = f"{job.get('kind')}:{job.get('status')}"
            counts[key] = counts.get(key, 0) + 1
        last_test = next((j for j in jobs if j.get('kind') == 'n8n-test'),
                         None)
        return {'config': self.get_config(), 'job_counts': counts,
                'jobs_total': len(jobs), 'last_n8n_test': last_test,
                'recent_jobs': jobs[:10]}

    # Alias matching the other managers' naming in app.py.
    get_status = status

    def update_job(self, job_id, status, note=None):
        """Mark a queued job done/failed/cancelled after a manual upload."""
        if status not in JOB_STATUSES:
            raise ValueError('unknown job status')
        with self.lock:
            jobs = self._read_json('jobs.json', [])
            for job in jobs:
                if job.get('id') == job_id:
                    job['status'] = status
                    job['updated'] = time.time()
                    if note is not None:
                        job['note'] = _clean_text(note, 'note', 500)
                    self._write_json('jobs.json', jobs)
                    return json.loads(json.dumps(job))
        return None
