"""Server-side ffmpeg render queue: stitch Director scene clips + soundtrack.

V1 scope: shots that reference a scene clip (Scenes/*.mp4|webm) are trimmed/
padded to their shot length, scaled/cropped to the output format and
concatenated; the project soundtrack (Audio/*.bin) is laid over the result.
Puppet/layer/camera animation from the browser Director is not rendered here.
"""
import json, queue, re, secrets, subprocess, threading, time
from pathlib import Path

FORMATS = {'portrait': (1080, 1920), 'landscape': (1920, 1080)}
PROJECT_RE = re.compile(r'Projects/[A-Za-z0-9_-]{1,80}\.json')
SCENE_RE = re.compile(r'Scenes/[A-Za-z0-9_-]{1,80}\.(mp4|webm)')
SOUND_RE = re.compile(r'Audio/[A-Za-z0-9_-]{1,80}\.bin')

def _safe(work, rel, regex):
    if not isinstance(rel, str) or not regex.fullmatch(rel):
        raise ValueError(f'Unsafe or unsupported path: {rel!r}')
    f = work / rel
    if f.is_symlink() or not f.is_file():
        raise ValueError(f'Missing file: {rel}')
    return f

def plan(work, project_rel, fmt=None):
    work = Path(work)
    data = json.loads(_safe(work, project_rel, PROJECT_RE).read_bytes())
    fmt = fmt or data.get('format') or 'landscape'
    if fmt not in FORMATS:
        raise ValueError('format must be portrait or landscape')
    shots = []
    for shot in data.get('shots') or []:
        scene = shot.get('scene')
        if not scene:
            continue
        length = float(shot.get('len') or 0)
        if not 0 < length <= 600:
            raise ValueError('Shot length out of range')
        shots.append((_safe(work, scene, SCENE_RE), length))
    if not shots:
        raise ValueError('Project has no scene clips to render')
    if len(shots) > 200:
        raise ValueError('Too many shots')
    sound = data.get('soundPath')
    sound = _safe(work, sound, SOUND_RE) if sound else None
    return {'name': str(data.get('name') or 'Neo render')[:80], 'format': fmt,
            'dims': FORMATS[fmt], 'shots': shots, 'sound': sound,
            'total': sum(l for _, l in shots)}

def ffmpeg_cmd(p, output):
    w, h = p['dims']
    cmd = ['ffmpeg', '-y', '-v', 'error']
    for f, _ in p['shots']:
        cmd += ['-i', str(f)]
    if p['sound']:
        cmd += ['-i', str(p['sound'])]
    parts = []
    for i, (_, length) in enumerate(p['shots']):
        parts.append(
            f'[{i}:v]trim=0:{length},setpts=PTS-STARTPTS,'
            f'tpad=stop_mode=clone:stop_duration={length},trim=0:{length},setpts=PTS-STARTPTS,'
            f'scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},'
            f'setsar=1,fps=30,format=yuv420p[v{i}]')
    parts.append(''.join(f'[v{i}]' for i in range(len(p['shots']))) +
                 f"concat=n={len(p['shots'])}:v=1:a=0[vout]")
    if p['sound']:
        parts.append(f"[{len(p['shots'])}:a]atrim=0:{p['total']},asetpts=PTS-STARTPTS,"
                     f'apad,atrim=0:{p["total"]},aresample=48000[aout]')
    else:
        parts.append(f"anullsrc=channel_layout=stereo:sample_rate=48000,"
                     f"atrim=0:{p['total']}[aout]")
    cmd += ['-filter_complex', ';'.join(parts), '-map', '[vout]', '-map', '[aout]',
            '-c:v', 'libx264', '-preset', 'medium', '-crf', '18',
            '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart',
            '-t', str(p['total']), str(output)]
    return cmd

def slug(name):
    return re.sub(r'[^A-Za-z0-9]+', '_', name).strip('_')[:40] or 'Neo_render'

class RenderQueue:
    def __init__(self, work, runner=subprocess.run):
        self.work = Path(work); self.runner = runner
        self.jobs = {}; self.lock = threading.Lock(); self.q = queue.Queue()
        threading.Thread(target=self._worker, daemon=True).start()
    def submit(self, project_rel, fmt=None):
        p = plan(self.work, project_rel, fmt)  # validate before queueing
        job_id = secrets.token_hex(4)
        job = {'id': job_id, 'status': 'queued', 'project': project_rel,
               'name': p['name'], 'format': p['format'], 'total': p['total'],
               'file': None, 'error': None, 'created': time.time()}
        with self.lock:
            self.jobs[job_id] = job
        self.q.put((job_id, p))
        return dict(job)
    def status(self, job_id):
        with self.lock:
            job = self.jobs.get(job_id)
            return dict(job) if job else None
    def list(self):
        with self.lock:
            return [dict(j) for j in sorted(self.jobs.values(),
                                             key=lambda j: -j['created'])]
    def _worker(self):
        while True:
            job_id, p = self.q.get()
            try:
                self._run(job_id, p)
            finally:
                self.q.task_done()
    def _run(self, job_id, p):
        with self.lock:
            self.jobs[job_id]['status'] = 'rendering'
        exports = self.work / 'Exports'; exports.mkdir(exist_ok=True, parents=True)
        name = f"{int(time.time()*1000)}_{job_id}_{slug(p['name'])}.mp4"
        tmp = exports / (name + '.part.mp4'); out = exports / name
        try:
            r = self.runner(ffmpeg_cmd(p, tmp), capture_output=True,
                            text=True, timeout=3600)
            if r.returncode or not tmp.is_file() or tmp.stat().st_size == 0:
                raise RuntimeError((r.stderr or 'ffmpeg failed')[-500:])
            tmp.replace(out)
            with self.lock:
                self.jobs[job_id].update(status='done', file=name,
                                         size=out.stat().st_size)
        except Exception as e:
            tmp.unlink(missing_ok=True)
            with self.lock:
                self.jobs[job_id].update(status='failed', error=str(e)[-500:])
