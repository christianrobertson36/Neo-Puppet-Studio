"""Auto mouth rig for Neo Studio (prototype v1).

Places a parametric clay-style mouth (and optional blink / stabilised eyes)
on a tracked face anchor instead of regenerating the face, so the mouth
cannot float away from the head the way a lip-sync composite can.

Pipeline per dialogue segment:
  1. Anchor: supplied manually (UI nudge) or estimated by detect_anchor()
     on the first frame / character still.
  2. Tracking: fixed template patch (eyes/nose region above the mouth)
     matched frame-by-frame with normalised SSD search; loop jumps and
     low-confidence frames fall back to a wide re-search around the
     original anchor. The template is never updated, so morphing eyes or
     a moving Wan mouth cannot drag the anchor away.
  3. Visemes: dialogue text mapped to mouth shapes (closed/open/O/teeth/
     smile/rest) timed across the segment and gated by the real audio
     energy (RMS of the dialogue wav), smoothed so shapes do not pop.
  4. Composite: skin-toned feathered patch (sampled from the cheek each
     frame) covers the original mouth, then the viseme sprite is drawn
     at the tracked anchor. Front, three-quarter and profile views have
     separate sprite geometry; profile mouths are wedges at the face edge.
"""
import json, math, queue, re, secrets, subprocess, threading, time, wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

try:
    import numpy as np
except ImportError:  # pragma: no cover - container installs numpy
    np = None

VIEWS = ('front', 'three-quarter', 'profile-left', 'profile-right')
VISEMES = ('rest', 'closed', 'open', 'wide', 'o', 'teeth', 'smile')
CLIP_RE = re.compile(r'Scenes/[A-Za-z0-9_-]{1,80}\.(mp4|webm)')
AUDIO_RE = re.compile(r'Audio/[A-Za-z0-9_-]{1,80}\.(bin|wav|mp3)')
ASSET_RE = re.compile(r'Assets/[A-Za-z0-9_-]{1,80}\.png')

# ---------------------------------------------------------------- visemes

_CHAR_VISEME = {}
for _chars, _v in [('mbp', 'closed'), ('fvszx', 'teeth'), ('ouqw', 'o'),
                   ('aei', 'open'), ('y', 'smile'), ('tdnlrkgchj', 'wide')]:
    for _c in _chars:
        _CHAR_VISEME[_c] = _v
_OPENNESS = {'rest': 0.05, 'closed': 0.0, 'smile': 0.12, 'teeth': 0.22,
             'wide': 0.45, 'o': 0.62, 'open': 0.9}


def viseme_for_char(ch):
    return _CHAR_VISEME.get(ch.lower(), 'rest')


def audio_energy(path, hop=0.04):
    """RMS energy per hop seconds from a PCM wav; [] if unreadable."""
    if np is None or not path:
        return [], hop
    try:
        with wave.open(str(path)) as w:
            rate, n, ch, width = (w.getframerate(), w.getnframes(),
                                  w.getnchannels(), w.getsampwidth())
            raw = w.readframes(n)
    except (OSError, wave.Error):
        return [], hop
    if width != 2:
        return [], hop
    data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    step = max(1, int(rate * hop))
    frames = [float(np.sqrt(np.mean(data[i:i + step] ** 2)))
              for i in range(0, len(data), step)]
    peak = max(frames) if frames else 0.0
    if peak > 0:
        frames = [min(1.0, f / (peak * 0.85)) for f in frames]
    return frames, hop


def mouth_state(text, progress, energy):
    """(viseme, openness 0..1) at a point in a dialogue line."""
    if energy < 0.07:
        return 'closed', 0.0
    letters = [c for c in (text or '') if c.isalpha() or c == ' ']
    if not letters:
        return 'open', 0.35 + 0.5 * energy
    idx = min(len(letters) - 1, max(0, int(progress * len(letters))))
    viseme = viseme_for_char(letters[idx])
    if letters[idx] == ' ':
        viseme = 'rest'
    openness = _OPENNESS[viseme] * (0.35 + 0.75 * energy)
    if viseme not in ('closed', 'rest') and energy > 0.15:
        openness = max(openness, 0.30)
    return viseme, max(0.0, min(1.0, openness))


# ---------------------------------------------------------------- anchors

def detect_anchor(image):
    """Estimate a mouth anchor on a character still / first frame.

    Skin-tone clustering in the upper part of frame; the largest plausible
    face blob near the horizontal centre wins. Clay faces defeat normal
    face detectors, so confidence is deliberately modest and the UI always
    offers a manual nudge which overrides this estimate.
    """
    if np is None:
        raise ValueError('numpy is required for anchor detection')
    im = image.convert('RGB')
    small = im.resize((max(1, im.width // 4), max(1, im.height // 4)))
    a = np.asarray(small).astype(np.int16)
    r, g, b = a[:, :, 0], a[:, :, 1], a[:, :, 2]
    skin = (r > 110) & (g > 55) & (b > 25) & (r > g) & (g >= b - 12) \
        & ((r - b) > 48) & ((r - g) > 18)
    h, w = skin.shape
    skin[int(h * 0.72):, :] = False  # faces live in the upper frame
    seen = np.zeros_like(skin)
    best = None
    for y in range(h):
        for x in range(w):
            if not skin[y, x] or seen[y, x]:
                continue
            stack, pts = [(y, x)], []
            seen[y, x] = True
            while stack:
                cy, cx = stack.pop()
                pts.append((cy, cx))
                for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    ny, nx = cy + dy, cx + dx
                    if 0 <= ny < h and 0 <= nx < w and skin[ny, nx] \
                            and not seen[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((ny, nx))
            if len(pts) < 40:
                continue
            ys = [p[0] for p in pts]; xs = [p[1] for p in pts]
            bw, bh = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
            if bh < 8 or bw < 5 or bh > h * 0.55 or bw > w * 0.45:
                continue
            centre_penalty = abs((min(xs) + max(xs)) / 2 / w - 0.5)
            score = len(pts) * (1.0 - centre_penalty)
            if best is None or score > best[0]:
                best = (score, min(xs), min(ys), max(xs), max(ys))
    if best is None:
        return {'x': 0.5, 'y': 0.32, 'w': 0.06, 'view': 'front',
                'confidence': 0.1, 'method': 'fallback-centre'}
    _, x0, y0, x1, y1 = best
    face_w = (x1 - x0 + 1) / w
    return {'x': round((x0 + x1) / 2 / w, 4),
            'y': round((y0 + 0.78 * (y1 - y0)) / h, 4),
            'w': round(max(0.02, face_w * 0.42), 4),
            'eyes': {'x': round((x0 + x1) / 2 / w, 4),
                     'y': round((y0 + 0.42 * (y1 - y0)) / h, 4),
                     'w': round(face_w * 0.62, 4)},
            'view': 'front', 'confidence': 0.45, 'method': 'skin-cluster'}


def validate_anchor(anchor):
    if not isinstance(anchor, dict):
        raise ValueError('anchor must be an object {x, y, w, view}')
    try:
        x, y, w = float(anchor['x']), float(anchor['y']), float(anchor['w'])
    except (KeyError, TypeError, ValueError):
        raise ValueError('anchor needs numeric x, y, w (0..1 of frame)')
    if not (0 <= x <= 1 and 0 <= y <= 1 and 0.005 <= w <= 0.4):
        raise ValueError('anchor out of range')
    view = anchor.get('view', 'front')
    if view not in VIEWS:
        raise ValueError(f'view must be one of {VIEWS}')
    out = {'x': x, 'y': y, 'w': w, 'view': view,
           'patch_scale': max(0.6, min(2.2, float(anchor.get('patch_scale') or 1.0)))}
    eyes = anchor.get('eyes')
    if isinstance(eyes, dict):
        try:
            ex, ey, ew = float(eyes['x']), float(eyes['y']), float(eyes['w'])
        except (KeyError, TypeError, ValueError):
            raise ValueError('eyes anchor needs numeric x, y, w')
        if not (0 <= ex <= 1 and 0 <= ey <= 1 and 0.005 <= ew <= 0.5):
            raise ValueError('eyes anchor out of range')
        out['eyes'] = {'x': ex, 'y': ey, 'w': ew}
    return out


# ---------------------------------------------------------------- tracking

class AnchorTracker:
    """Fixed-template tracker for the face patch above the mouth."""

    def __init__(self, frame_rgb, anchor):
        if np is None:
            raise ValueError('numpy is required for mouth tracking')
        self.anchor = anchor
        h, w = frame_rgb.shape[:2]
        self.fw, self.fh = w, h
        self.mx, self.my = anchor['x'] * w, anchor['y'] * h
        self.home = (self.mx, self.my)
        mouth_w = anchor['w'] * w
        eyes = anchor.get('eyes')
        if eyes:
            cx, cy = eyes['x'] * w, (eyes['y'] * h + self.my) / 2
            pw = max(24.0, eyes['w'] * w * 1.45)
            ph = max(20.0, (self.my - eyes['y'] * h) * 1.35)
        else:
            cx, cy = self.mx, self.my - mouth_w * 1.15
            pw, ph = mouth_w * 2.8, mouth_w * 2.3
        self.patch_c = (cx, cy)
        self.offset = (self.mx - cx, self.my - cy)
        self.pw, self.ph = int(pw), int(ph)
        gray = self._gray(frame_rgb)
        self.template = self._patch(gray, cx, cy)
        self.confidence = 1.0
        self.pos = (self.mx, self.my)

    @staticmethod
    def _gray(frame_rgb):
        return frame_rgb[:, :, :3].astype(np.float32) @ \
            np.array([0.299, 0.587, 0.114], dtype=np.float32)

    def _patch(self, gray, cx, cy):
        x0 = int(round(cx - self.pw / 2)); y0 = int(round(cy - self.ph / 2))
        x0 = max(0, min(self.fw - self.pw, x0))
        y0 = max(0, min(self.fh - self.ph, y0))
        return gray[y0:y0 + self.ph, x0:x0 + self.pw].copy(), (x0, y0)

    def _search(self, gray, cx, cy, radius):
        tpl, _ = self.template
        th, tw = tpl.shape
        x0 = max(0, int(cx - tw / 2) - radius)
        y0 = max(0, int(cy - th / 2) - radius)
        x1 = min(self.fw - tw, int(cx - tw / 2) + radius)
        y1 = min(self.fh - th, int(cy - th / 2) + radius)
        if x1 < x0 or y1 < y0:
            return None
        region = gray[y0:y1 + th, x0:x1 + tw]
        windows = np.lib.stride_tricks.sliding_window_view(region, (th, tw))
        # Zero-mean normalised cross-correlation, downsampled for speed.
        # NCC is far more robust than SSD when Wan lighting/skin shifts.
        step = 3 if tw * th > 3600 else 2 if tw * th > 900 else 1
        t = tpl[::step, ::step].reshape(-1).astype(np.float32)
        t = t - t.mean()
        win = windows[:, :, ::step, ::step].reshape(
            windows.shape[0], windows.shape[1], -1).astype(np.float32)
        win = win - win.mean(axis=2, keepdims=True)
        denom = np.sqrt(np.sum(win * win, axis=2) * float(t @ t)) + 1e-6
        ncc = (win @ t) / denom
        # Home prior: heads stay near their anchor; penalise far matches.
        ys, xs = np.mgrid[0:ncc.shape[0], 0:ncc.shape[1]]
        dist2 = ((x0 + xs + tw / 2 - (self.home[0] - self.offset[0])) ** 2
                 + (y0 + ys + th / 2 - (self.home[1] - self.offset[1])) ** 2)
        ncc = ncc - dist2 / (2.0 * (self.fw * 0.09) ** 2) * 0.25
        idx = int(np.argmax(ncc))
        dy, dx = divmod(idx, ncc.shape[1])
        score = (1.0 - float(ncc[dy, dx])) * 2600.0
        return (x0 + dx + tw / 2, y0 + dy + th / 2, score)

    def update(self, frame_rgb, gray=None):
        if gray is None:
            gray = self._gray(frame_rgb)
        cx = self.pos[0] - self.offset[0]
        cy = self.pos[1] - self.offset[1]
        radius = max(10, int(self.fw * 0.028))
        found = self._search(gray, cx, cy, radius)
        # Loop jump / lost track: wide re-search around the home anchor.
        if found is None or found[2] > 2600:
            home_c = (self.home[0] - self.offset[0],
                      self.home[1] - self.offset[1])
            wide = self._search(gray, home_c[0], home_c[1],
                                max(radius * 3, int(self.fw * 0.07)))
            if wide and (found is None or wide[2] < found[2]):
                found = wide
        if found is None:
            self.confidence = 0.0
            return self.pos
        tx, ty = found[0] + self.offset[0], found[1] + self.offset[1]
        self.confidence = max(0.0, 1.0 - found[2] / 5200.0)
        if self.confidence < 0.52:
            # Lost/turned head: hold position, ease back toward home.
            self.pos = (self.pos[0] + (self.home[0] - self.pos[0]) * 0.04,
                        self.pos[1] + (self.home[1] - self.pos[1]) * 0.04)
            return self.pos
        # Limit per-frame travel so a bad match cannot teleport the mouth,
        # and clamp total travel from the home anchor.
        max_step = max(5.0, self.fw * 0.02)
        dx = max(-max_step, min(max_step, tx - self.pos[0]))
        dy = max(-max_step, min(max_step, ty - self.pos[1]))
        nx = self.pos[0] + dx * 0.6
        ny = self.pos[1] + dy * 0.6
        nx = max(self.home[0] - self.fw * 0.038,
                 min(self.home[0] + self.fw * 0.038, nx))
        ny = max(self.home[1] - self.fh * 0.05,
                 min(self.home[1] + self.fh * 0.05, ny))
        self.pos = (nx, ny)
        return self.pos


# ---------------------------------------------------------------- sprites

def _skin_sample(arr, x, y, mouth_w, view):
    """Cheek colour beside the mouth, for the cover patch. arr: RGB array."""
    h, w = arr.shape[:2]
    offsets = [(-0.58, -0.18), (0.58, -0.18), (-0.5, 0.32), (0.5, 0.32), (0, 0.55)]
    if view == 'profile-left':
        offsets = [(0.55, -0.15), (0.45, 0.35), (0.75, 0.1)]
    elif view == 'profile-right':
        offsets = [(-0.55, -0.15), (-0.45, 0.35), (-0.75, 0.1)]
    samples = []
    for ox, oy in offsets:
        sx = int(max(0, min(w - 1, x + ox * mouth_w)))
        sy = int(max(0, min(h - 1, y + oy * mouth_w)))
        samples.append(tuple(int(v) for v in arr[sy, sx][:3]))
    samples.sort(key=lambda c: sum(c))
    return samples[len(samples) // 2]


def _feather_patch(frame, cx, cy, pw, ph, colour):
    patch = Image.new('RGBA', (max(2, int(pw)), max(2, int(ph))), colour + (255,))
    mask = Image.new('L', patch.size, 0)
    d = ImageDraw.Draw(mask)
    inset_x, inset_y = patch.width * 0.16, patch.height * 0.20
    d.ellipse([inset_x, inset_y, patch.width - inset_x,
               patch.height - inset_y], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(max(2.5, pw * 0.16)))
    patch.putalpha(mask)
    frame.alpha_composite(patch, (int(cx - pw / 2), int(cy - ph / 2)))


def draw_mouth(frame, cx, cy, mouth_w, view, viseme, openness, arr=None, patch_scale=1.0):
    """Draw one clay mouth at (cx, cy); frame is RGBA, modified in place."""
    skin = _skin_sample(arr if arr is not None else np.asarray(frame.convert('RGB')), cx, cy, mouth_w, view)
    profile = view.startswith('profile')
    facing = -1 if view == 'profile-left' else 1
    # Cover the original (Wan-animated) mouth first.
    if profile:
        _feather_patch(frame, cx + facing * mouth_w * 0.05, cy,
                       mouth_w * 0.95 * patch_scale, mouth_w * 0.78 * patch_scale, skin)
    else:
        _feather_patch(frame, cx, cy, mouth_w * 1.22 * patch_scale, mouth_w * 0.82 * patch_scale, skin)
    d = ImageDraw.Draw(frame, 'RGBA')
    lip = (122, 52, 44, 255)
    dark = (74, 26, 24, 255)
    teeth = (246, 242, 230, 255)
    tongue = (196, 96, 96, 255)
    w = mouth_w * (0.55 if profile else 0.74 if view == 'three-quarter' else 0.80)
    if viseme == 'o':
        w *= 0.48
    h = mouth_w * (0.06 + 0.58 * openness)
    if viseme in ('closed', 'rest', 'smile') or openness < 0.04:
        lift = mouth_w * (0.10 if viseme == 'smile' else 0.04)
        if profile:
            x0 = cx - facing * w * 0.1
            d.line([x0, cy, x0 + facing * w, cy - lift * 0.4],
                   fill=lip, width=max(3, int(mouth_w * 0.09)))
        else:
            d.arc([cx - w / 2, cy - h, cx + w / 2, cy + h + lift],
                  start=15, end=165, fill=lip,
                  width=max(3, int(mouth_w * 0.09)))
        return
    if profile:
        x_edge = cx + facing * w * 0.55
        x_back = cx - facing * w * 0.45
        box = [min(x_back, x_edge), cy - h / 2, max(x_back, x_edge), cy + h / 2]
        d.pieslice(box, start=90 if facing > 0 else 270,
                   end=270 if facing > 0 else 90, fill=dark)
        if openness > 0.3:
            tw = w * 0.34
            d.rectangle([min(x_edge, x_edge - facing * tw), cy - h / 2,
                         max(x_edge, x_edge - facing * tw), cy - h * 0.08],
                        fill=teeth)
        d.arc(box, start=90 if facing > 0 else 270,
              end=270 if facing > 0 else 90, fill=lip,
              width=max(2, int(mouth_w * 0.06)))
        return
    box = [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]
    d.ellipse(box, fill=dark)
    if viseme == 'teeth' or openness > 0.28:
        th = h * (0.44 if viseme == 'teeth' else 0.26)
        d.pieslice([cx - w * 0.42, cy - h / 2, cx + w * 0.42, cy - h / 2 + th * 2],
                   start=180, end=360, fill=teeth)
        if viseme == 'teeth':
            d.line([cx - w * 0.4, cy, cx + w * 0.4, cy],
                   fill=(120, 70, 60, 255), width=max(1, int(mouth_w * 0.04)))
    if openness > 0.55:
        d.pieslice([cx - w * 0.34, cy + h * 0.02, cx + w * 0.34, cy + h * 0.62],
                   start=0, end=180, fill=tongue)
    d.ellipse(box, outline=lip, width=max(2, int(mouth_w * 0.06)))


def draw_eyes(frame, cx, cy, pair_w, view, blink=False, stabilise=False, arr=None):
    """Blink overlay, or full stabilised clay eyes replacing morphing ones."""
    skin = _skin_sample(arr if arr is not None else np.asarray(frame.convert('RGB')),
                        cx, cy + pair_w * 0.5, pair_w * 0.6, view)
    profile = view.startswith('profile')
    eyes = [(cx, pair_w * 0.34)] if profile else \
        [(cx - pair_w * 0.27, pair_w * 0.27), (cx + pair_w * 0.27, pair_w * 0.27)]
    for ex, ew in eyes:
        eh = ew * 0.78
        if blink:
            _feather_patch(frame, ex, cy, ew * 1.12, eh * 1.02, skin)
            d = ImageDraw.Draw(frame, 'RGBA')
            d.arc([ex - ew / 2, cy - eh * 0.55, ex + ew / 2, cy + eh * 0.45],
                  start=15, end=165, fill=(90, 55, 45, 255),
                  width=max(2, int(ew * 0.09)))
        elif stabilise:
            _feather_patch(frame, ex, cy, ew * 1.16, eh * 1.06, skin)
            d = ImageDraw.Draw(frame, 'RGBA')
            d.ellipse([ex - ew / 2, cy - eh / 2, ex + ew / 2, cy + eh / 2],
                      fill=(250, 248, 242, 255),
                      outline=(105, 70, 58, 255),
                      width=max(1, int(ew * 0.06)))
            iris = ew * 0.34
            d.ellipse([ex - iris / 2, cy - iris / 2, ex + iris / 2, cy + iris / 2],
                      fill=(52, 38, 32, 255))
            pupil = ew * 0.17
            d.ellipse([ex - pupil / 2, cy - pupil / 2,
                       ex + pupil / 2, cy + pupil / 2], fill=(12, 10, 10, 255))
            glint = max(1.5, ew * 0.07)
            d.ellipse([ex + ew * 0.08, cy - eh * 0.22,
                       ex + ew * 0.08 + glint, cy - eh * 0.22 + glint],
                      fill=(255, 255, 255, 255))


def blink_at(t, seed=0):
    """Deterministic blink: ~130 ms every 3.1-4.6 s, offset per character."""
    period = 3.1 + (seed % 5) * 0.37
    phase = (t + seed * 1.73) % period
    return phase < 0.13


# ---------------------------------------------------------------- render

def _safe(work, rel, regex):
    if not isinstance(rel, str) or not regex.fullmatch(rel):
        raise ValueError(f'Unsafe or unsupported path: {rel!r}')
    f = Path(work) / rel
    if f.is_symlink() or not f.is_file():
        raise ValueError(f'Missing file: {rel}')
    return f


def validate_spec(work, spec):
    if not isinstance(spec, dict):
        raise ValueError('spec must be an object')
    shots = spec.get('shots')
    if not isinstance(shots, list) or not 1 <= len(shots) <= 60:
        raise ValueError('spec.shots must be a list of 1..60 shots')
    duration = float(spec.get('duration') or 0)
    if not 0 < duration <= 1800:
        raise ValueError('spec.duration out of range')
    clean_shots = []
    for shot in shots:
        start, end = float(shot['start']), float(shot['end'])
        if not 0 <= start < end <= duration + 0.01:
            raise ValueError('shot start/end out of range')
        clean_shots.append({
            'clip': _safe(work, shot.get('clip'), CLIP_RE),
            'start': start, 'end': end,
            'clip_offset': float(shot.get('clip_offset') or 0),
            'darken': float(shot.get('darken') or 0),
            'title': str(shot.get('title') or '')[:80],
            'subtitle': str(shot.get('subtitle') or '')[:80],
            'title_style': shot.get('title_style') if shot.get('title_style') in ('corner', 'center') else 'corner',
        })
    segments = spec.get('segments') or []
    if not isinstance(segments, list) or len(segments) > 400:
        raise ValueError('spec.segments must be a list of at most 400')
    clean_segments = []
    for seg in segments:
        start, end = float(seg['start']), float(seg['end'])
        if not 0 <= start < end <= duration + 0.01:
            raise ValueError('segment start/end out of range')
        lines = seg.get('lines')
        if lines is None:
            lines = [{'start': start, 'end': end,
                      'text': str(seg.get('text') or '')[:2000]}]
        if not isinstance(lines, list) or len(lines) > 100:
            raise ValueError('segment.lines must be a list of at most 100')
        clean_lines = []
        for line in lines:
            ls, le = float(line['start']), float(line['end'])
            if not start - 0.01 <= ls < le <= end + 0.01:
                raise ValueError('line start/end outside segment presence')
            clean_lines.append({'start': ls, 'end': le,
                                'text': str(line.get('text') or '')[:2000]})
        clean_segments.append({
            'start': start, 'end': end,
            'character': str(seg.get('character') or '')[:40],
            'lines': clean_lines,
            'anchor': validate_anchor(seg.get('anchor')),
            'blink': bool(seg.get('blink', True)),
            'stabilise_eyes': bool(seg.get('stabilise_eyes')),
            'seed': int(seg.get('seed') or 0),
        })
    audio = spec.get('audio')
    audio = _safe(work, audio, AUDIO_RE) if audio else None
    width = int(spec.get('width') or 1920)
    height = int(spec.get('height') or 1080)
    if (width, height) not in ((1920, 1080), (1080, 1920), (1280, 720)):
        raise ValueError('output must be 1920x1080, 1080x1920 or 1280x720')
    return {'name': str(spec.get('name') or 'Mouth rig')[:80],
            'duration': duration, 'width': width, 'height': height,
            'fps': 30, 'shots': clean_shots, 'segments': clean_segments,
            'audio': audio}


def _probe_duration(path):
    out = subprocess.run(
        ['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
         '-of', 'csv=p=0', str(path)], capture_output=True, text=True)
    return float(out.stdout.strip())


def _decode_shot(clip, seconds, width, height, fps, offset=0.0):
    """Yield RGB frames (numpy) for a shot, looping the source clip."""
    clip_len = _probe_duration(clip)
    cmd = ['ffmpeg', '-v', 'error', '-stream_loop', '-1',
           '-ss', str(offset % clip_len), '-i', str(clip),
           '-t', str(seconds), '-vf',
           f'scale={width}:{height}:flags=bilinear:force_original_aspect_ratio=increase,'
           f'crop={width}:{height},fps={fps}',
           '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-']
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    size = width * height * 3
    try:
        while True:
            raw = proc.stdout.read(size)
            if len(raw) < size:
                break
            yield np.frombuffer(raw, dtype=np.uint8).reshape(height, width, 3)
    finally:
        proc.stdout.close()
        proc.wait()


def _font(size, bold=True):
    names = ['/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
             '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'] if bold else \
            ['/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf']
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def render(spec, output, progress=None):
    """Render a validated spec to output mp4. Returns stats dict."""
    if np is None:
        raise ValueError('numpy is required for the mouth rig')
    width, height, fps = spec['width'], spec['height'], spec['fps']
    energy, hop = audio_energy(spec['audio']) if spec['audio'] else ([], 0.04)
    # Trackers are created per segment from its first visible frame; the
    # tracking frame is the downscaled source so search stays cheap, then
    # anchor coordinates are scaled to output space.
    track_w = 640
    track_scale = track_w / width
    cmd = ['ffmpeg', '-y', '-v', 'error',
           '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{width}x{height}',
           '-r', str(fps), '-i', '-']
    if spec['audio']:
        cmd += ['-i', str(spec['audio'])]
    else:
        cmd += ['-f', 'lavfi', '-i', 'anullsrc=channel_layout=stereo:sample_rate=48000']
    cmd += ['-map', '0:v', '-map', '1:a', '-c:v', 'libx264',
            '-preset', 'veryfast', '-crf', '19', '-pix_fmt', 'yuv420p',
            '-c:a', 'aac', '-b:a', '192k', '-ar', '48000',
            '-t', str(spec['duration']), '-movflags', '+faststart', str(output)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    stats = {'frames': 0, 'segments': len(spec['segments']),
             'min_confidence': 1.0}
    smooth = {}   # id(segment) -> smoothed openness
    trackers = {}
    try:
        for shot in spec['shots']:
            seconds = shot['end'] - shot['start']
            frames = _decode_shot(shot['clip'], seconds, width, height, fps,
                                  shot['clip_offset'])
            title_overlay = None
            if shot['title']:
                title_overlay = Image.new('RGBA', (width, height), (0, 0, 0, 0))
                td = ImageDraw.Draw(title_overlay)
                if shot['title_style'] == 'center':
                    tx, ty, tsize = width * 0.06, height * 0.42, int(width * 0.042)
                else:
                    tx, ty, tsize = width * 0.025, height * 0.03, int(width * 0.026)
                td.text((tx, ty), shot['title'], font=_font(tsize),
                        fill=(255, 255, 255, 255), stroke_width=2,
                        stroke_fill=(0, 0, 0, 160))
                if shot['subtitle']:
                    td.text((tx, ty + tsize * 1.45), shot['subtitle'],
                            font=_font(int(width * 0.02), bold=False),
                            fill=(235, 235, 235, 255), stroke_width=1,
                            stroke_fill=(0, 0, 0, 160))
            for i, arr in enumerate(frames):
                t = shot['start'] + i / fps
                if t >= shot['end']:
                    break
                frame = Image.fromarray(arr).convert('RGBA')
                if shot['darken']:
                    black = Image.new('RGBA', frame.size,
                                      (0, 0, 0, int(255 * min(0.85, shot['darken']))))
                    frame.alpha_composite(black)
                small = None
                small_gray = None
                for seg in spec['segments']:
                    if not (seg['start'] - 0.001 <= t < seg['end']):
                        continue
                    anchor = seg['anchor']
                    key = id(seg)
                    if small is None:
                        small = arr[::3, ::3] if width >= 1920 else \
                            np.asarray(frame.convert('RGB').resize(
                                (track_w, int(height * track_scale))))
                    if key not in trackers:
                        trackers[key] = AnchorTracker(small, anchor)
                    tracker = trackers[key]
                    if small_gray is None:
                        small_gray = AnchorTracker._gray(
                            np.ascontiguousarray(small))
                    mx, my = tracker.update(small, small_gray)
                    stats['min_confidence'] = min(stats['min_confidence'],
                                                  tracker.confidence)
                    scale = width / small.shape[1]
                    cx, cy = mx * scale, my * scale
                    mouth_w = anchor['w'] * width
                    e = 0.5
                    if energy:
                        idx = min(len(energy) - 1, int(t / hop))
                        e = energy[idx]
                    line = next((l for l in seg['lines']
                                 if l['start'] <= t < l['end']), None)
                    if line:
                        progress_in_line = (t - line['start']) / \
                            max(0.01, line['end'] - line['start'])
                        viseme, openness = mouth_state(line['text'],
                                                       progress_in_line, e)
                    else:
                        viseme, openness = 'rest', 0.03
                    prev = smooth.get(key, openness)
                    openness = prev + (openness - prev) * 0.55
                    smooth[key] = openness
                    eyes = anchor.get('eyes')
                    if eyes and (seg['blink'] or seg['stabilise_eyes']):
                        # Eyes move with the tracked mouth offset.
                        dx = cx - anchor['x'] * width
                        dy = cy - anchor['y'] * height
                        draw_eyes(frame, eyes['x'] * width + dx,
                                  eyes['y'] * height + dy,
                                  eyes['w'] * width, anchor['view'],
                                  blink=seg['blink'] and blink_at(t, seg['seed']),
                                  stabilise=seg['stabilise_eyes'], arr=arr)
                    draw_mouth(frame, cx, cy, mouth_w, anchor['view'],
                               viseme, openness, arr=arr, patch_scale=anchor.get('patch_scale', 1.0))
                if title_overlay is not None:
                    frame.alpha_composite(title_overlay)
                proc.stdin.write(frame.convert('RGB').tobytes())
                stats['frames'] += 1
                if progress and stats['frames'] % 90 == 0:
                    progress(min(0.99, t / spec['duration']))
    finally:
        proc.stdin.close()
    err = proc.stderr.read().decode(errors='ignore')
    if proc.wait() or not Path(output).is_file():
        raise RuntimeError('mouth rig render failed: ' + err[-500:])
    if progress:
        progress(1.0)
    return stats


class MouthRigQueue:
    def __init__(self, work, runner=None):
        self.work = Path(work)
        self.jobs = {}
        self.lock = threading.Lock()
        self.q = queue.Queue()
        threading.Thread(target=self._worker, daemon=True).start()

    def submit(self, spec):
        clean = validate_spec(self.work, spec)
        job_id = secrets.token_hex(4)
        job = {'id': job_id, 'status': 'queued', 'name': clean['name'],
               'duration': clean['duration'], 'progress': 0.0,
               'file': None, 'error': None, 'created': time.time()}
        with self.lock:
            self.jobs[job_id] = job
        self.q.put((job_id, clean))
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
            job_id, spec = self.q.get()
            try:
                with self.lock:
                    self.jobs[job_id]['status'] = 'rendering'
                exports = self.work / 'Exports'
                exports.mkdir(exist_ok=True, parents=True)
                slug = re.sub(r'[^A-Za-z0-9]+', '_', spec['name']).strip('_')[:40] \
                    or 'mouth_rig'
                name = f"{int(time.time() * 1000)}_{job_id}_{slug}.mp4"
                tmp = exports / (name + '.part.mp4')
                out = exports / name

                def progress(p, jid=job_id):
                    with self.lock:
                        self.jobs[jid]['progress'] = round(p, 3)

                stats = render(spec, tmp, progress)
                tmp.replace(out)
                with self.lock:
                    self.jobs[job_id].update(
                        status='done', file=name, size=out.stat().st_size,
                        progress=1.0, stats=stats)
            except Exception as e:
                with self.lock:
                    self.jobs[job_id].update(status='failed',
                                             error=str(e)[-500:])
            finally:
                self.q.task_done()
