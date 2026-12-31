"""Universal auto-rig import for Neo Puppet Studio.

Import a full-body character PNG and do everything locally:
cutout (alpha cleaned of stray fragments) -> SDPose keypoints (ComfyUI)
-> anatomical joints -> segmented layers with seam overlap -> corrected
symmetric handles/tags -> PSD + .puppet + report + joint diagram, on a
2x export canvas so the puppet is not pixelated at scene scale.

Views: "front" is idle/talk only (Dragger, blink, lip-sync; NO
Adobe.Walk tags or behaviour). Walking belongs to side profiles:
"side-left"/"side-right" exports carry the Walk behaviour and tags.

Joints come from detected keypoints, never fixed fractions of a layer.
The flawed master rig is only a structural template (layer hierarchy /
native object log); right-leg/eye/arm-origin flaws are overwritten by
authoring both sides symmetrically from the detected skeleton.
"""
import ast
import io
import json
import math
import re
import struct
import threading
import time
import uuid
import zipfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

import comfy_client
import fit_layers
import jet_rig
import native_walk
import puppet_export
import puppet_identity
import rig_geometry as rg
import rig_validation
import universal_triggers
import standard_rig
import walk_upgrade

SAFE_ASSET = re.compile(r"^Assets/[A-Za-z0-9_-]{1,80}\.png$")
SAFE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,60}$")
VISEMES = ("ah", "d", "ee", "f", "l", "m", "oh", "r", "s", "uh", "w-oo")
# OpenPose COCO-18 body indices (character's right = viewer's left).
BODY = {"nose": 0, "neck": 1, "right_shoulder": 2, "right_elbow": 3,
        "right_wrist": 4, "left_shoulder": 5, "left_elbow": 6,
        "left_wrist": 7, "right_hip": 8, "right_knee": 9, "right_ankle": 10,
        "left_hip": 11, "left_knee": 12, "left_ankle": 13,
        "right_eye": 14, "left_eye": 15, "right_ear": 16, "left_ear": 17}
REQUIRED = tuple(BODY)
VIEWS = ("front", "side-left", "side-right")
EXPORT_SCALE = 2  # puppet canvas = master canvas * this (2172x2896)


def _pts(flat):
    return [(float(flat[i]), float(flat[i + 1]), float(flat[i + 2]))
            for i in range(0, len(flat) - 2, 3)]


def parse_keypoints(payload):
    """Accept ComfyUI PreviewAny/history payloads in OpenPose format."""
    found = []

    def walk(value):
        if isinstance(value, dict):
            if "pose_keypoints_2d" in value:
                found.append(value)
            for v in value.values():
                walk(v)
        elif isinstance(value, (list, tuple)):
            for v in value:
                walk(v)
        elif isinstance(value, str) and "pose_keypoints_2d" in value:
            for parser in (json.loads, ast.literal_eval):
                try:
                    walk(parser(value))
                    return
                except Exception:
                    pass
            # PreviewAny may repr() with numpy-ish scalars; extract arrays.
            for key in ("pose_keypoints_2d", "face_keypoints_2d",
                        "hand_left_keypoints_2d", "hand_right_keypoints_2d",
                        "foot_keypoints_2d"):
                m = re.search(re.escape(key) + r"['\"]?\s*[:=]\s*\[([0-9eE.,\s+-]+)\]", value)
                if m:
                    found.append({key: [float(x) for x in m.group(1).split(",") if x.strip()]})

    walk(payload)
    people = [f for f in found if f.get("pose_keypoints_2d")]
    if not people:
        raise ValueError("SDPose returned no body keypoints")
    person = max(people, key=lambda p: sum(_pts(p["pose_keypoints_2d"])[i][2]
                                            for i in BODY.values()
                                            if i < len(_pts(p["pose_keypoints_2d"]))))
    body = _pts(person["pose_keypoints_2d"])
    if len(body) < 18:
        raise ValueError("SDPose body keypoints incomplete (%d points)" % len(body))
    joints, confidence = {}, {}
    for name, idx in BODY.items():
        x, y, c = body[idx]
        joints[name] = (x, y)
        confidence[name] = c
    low = [n for n in REQUIRED if confidence[n] < 0.25]
    if len(low) > 4:
        raise ValueError("SDPose confidence too low for: " + ", ".join(low))
    extra = {}
    for key in ("face_keypoints_2d", "foot_keypoints_2d",
                "hand_left_keypoints_2d", "hand_right_keypoints_2d"):
        for f in found:
            if f.get(key):
                extra[key] = _pts(f[key])
                break
    return joints, confidence, extra


def sdpose_graph(ref):
    return {
        "1": {"class_type": "CheckpointLoaderSimple",
              "inputs": {"ckpt_name": "sdpose_wholebody_fp16.safetensors"}},
        "2": {"class_type": "LoadImage", "inputs": {"image": ref}},
        "3": {"class_type": "SDPoseKeypointExtractor",
              "inputs": {"model": ["1", 0], "vae": ["1", 2],
                         "image": ["2", 0], "batch_size": 1}},
        "4": {"class_type": "PreviewAny", "inputs": {"source": ["3", 0]}},
        "5": {"class_type": "SDPoseDrawKeypoints",
              "inputs": {"keypoints": ["3", 0], "draw_body": True,
                         "draw_hands": True, "draw_face": True,
                         "draw_feet": True, "draw_head": True,
                         "stick_width": 4, "face_point_size": 3,
                         "score_threshold": 0.3}},
        "6": {"class_type": "SaveImage",
              "inputs": {"images": ["5", 0], "filename_prefix": "NeoPuppet/universal-pose"}},
    }


def detect_keypoints(png_bytes, timeout=900):
    ref = comfy_client.upload_image(png_bytes)
    job = comfy_client.queue(sdpose_graph(ref))["prompt_id"]
    deadline = time.time() + timeout
    while time.time() < deadline:
        history = comfy_client.history(job)
        if job in history:
            entry = history[job]
            if entry.get("status", {}).get("status_str") == "error":
                raise RuntimeError("SDPose failed in ComfyUI")
            return parse_keypoints(entry.get("outputs", entry))
        time.sleep(3)
    raise TimeoutError("SDPose timed out (ComfyUI queue busy?)")


def esrgan_graph(ref):
    return {
        "1": {"class_type": "LoadImage", "inputs": {"image": ref}},
        "2": {"class_type": "UpscaleModelLoader",
              "inputs": {"model_name": "RealESRGAN_x4plus.pth"}},
        "3": {"class_type": "ImageUpscaleWithModel",
              "inputs": {"upscale_model": ["2", 0], "image": ["1", 0]}},
        "4": {"class_type": "SaveImage",
              "inputs": {"images": ["3", 0],
                         "filename_prefix": "NeoPuppet/universal-upscale"}},
    }


def upscale_artwork(trimmed, timeout=900):
    """RealESRGAN x4 the trimmed cutout in ComfyUI; alpha reapplied.

    The model sees the character composited over a blurred backdrop of
    its own colours (transparent black would bleed a dark halo into
    the edge); the cleaned alpha, resized to the model output, decides
    the final silhouette. Raises on any ComfyUI problem so the caller
    can fall back to a Lanczos upscale.
    """
    small = resize_rgba(trimmed, (max(1, trimmed.width // 24),
                                  max(1, trimmed.height // 24)))
    backdrop = small.resize(trimmed.size, Image.Resampling.BICUBIC)
    backdrop.alpha_composite(trimmed)
    buf = io.BytesIO()
    backdrop.convert("RGB").save(buf, format="PNG")
    ref = comfy_client.upload_image(buf.getvalue())
    job = comfy_client.queue(esrgan_graph(ref))["prompt_id"]
    deadline = time.time() + timeout
    while time.time() < deadline:
        history = comfy_client.history(job)
        if job in history:
            entry = history[job]
            if entry.get("status", {}).get("status_str") == "error":
                raise RuntimeError("RealESRGAN upscale failed in ComfyUI")
            output = next((im for node in entry.get("outputs", {}).values()
                           for im in node.get("images", [])
                           if im.get("type") == "output"), None)
            if output is None:
                raise RuntimeError("RealESRGAN upscale returned no image")
            data = comfy_client.image(output["filename"],
                                      output.get("subfolder", ""))
            up = Image.open(io.BytesIO(data)).convert("RGB")
            if up.width < trimmed.width * 2:
                raise RuntimeError("Upscale output unexpectedly small")
            alpha = trimmed.getchannel("A").resize(
                up.size, Image.Resampling.LANCZOS)
            result = Image.merge("RGBA", (*up.split(), alpha))
            result, _ = clean_alpha(result)
            return result
        time.sleep(3)
    raise TimeoutError("RealESRGAN upscale timed out (ComfyUI queue busy?)")


def _label_components(mask, w, h):
    """Run-length union-find labelling of a 0/1 mask (4-connectivity).
    Returns (runs, area, boxes, touches) keyed by component root;
    runs are (y, x0, x1, root)."""
    parent = []

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    runs = []
    prev = []
    for y in range(h):
        row = mask[y * w:(y + 1) * w]
        cur = []
        x = 0
        while x < w:
            if row[x]:
                x0 = x
                while x < w and row[x]:
                    x += 1
                label = len(parent)
                parent.append(label)
                for px0, px1, plabel in prev:
                    if px0 < x and x0 < px1:
                        ra, rb = find(label), find(plabel)
                        if ra != rb:
                            parent[max(ra, rb)] = min(ra, rb)
                cur.append((x0, x, label))
                runs.append((y, x0, x, label))
            else:
                x += 1
        prev = cur
    area, boxes, touches = {}, {}, {}
    resolved = []
    for y, x0, x1, label in runs:
        root = find(label)
        resolved.append((y, x0, x1, root))
        area[root] = area.get(root, 0) + (x1 - x0)
        if x0 == 0 or x1 == w or y == 0 or y == h - 1:
            touches[root] = True
        box = boxes.get(root)
        boxes[root] = ((min(box[0], x0), min(box[1], y),
                        max(box[2], x1), max(box[3], y + 1)) if box
                       else (x0, y, x1, y + 1))
    return resolved, area, boxes, touches


def clean_alpha(image, floor=24, core=96):
    """Remove stray alpha fragments; keep the character and its soft edge.

    Generated cutouts carry low-alpha ghost fringe reaching the image
    edges plus detached specks. Left in, they inflate the trim box
    (shrinking the character) and get segmented into the torso as a
    visible fragment. Rules:
    - alpha below `floor` is noise -> transparent;
    - connected components of solid alpha (>= `core`) are labelled by
      run-length union-find; the largest component is the character,
      other components are kept only when legitimately large
      (>= max(256, 0.1% of the largest)) and not small edge-touching
      remnants (< 2% of the largest and touching the border);
    - soft edge pixels (floor <= alpha < core) survive only within a
      few pixels of a kept component, so anti-aliasing is preserved
      but distant ghost fringe is dropped.
    Returns (image, stats). RGB is zeroed where alpha becomes 0 so
    later resizing cannot bleed fragment colours into the edge.
    """
    im = image.convert("RGBA")
    w, h = im.size
    alpha = im.getchannel("A")
    before_box = alpha.getbbox()
    data = alpha.tobytes()
    runs, area, boxes, touches = _label_components(
        bytes(1 if a >= core else 0 for a in data), w, h)
    if not runs:
        raise ValueError("Character image has no solid alpha")
    largest_root = max(area, key=area.get)
    largest = area[largest_root]
    main = boxes[largest_root]
    keep = set()
    for root, size in area.items():
        if root == largest_root:
            keep.add(root)
            continue
        if size < max(256, largest * 0.001):
            continue  # speck
        if touches.get(root) and size < largest * 0.02:
            continue  # small edge remnant
        box = boxes[root]
        gap = max(main[0] - box[2], box[0] - main[2],
                  main[1] - box[3], box[1] - main[3], 0)
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        outer = (cx < w * 0.12 or cx > w * 0.88
                 or cy < h * 0.12 or cy > h * 0.88)
        if size < largest * 0.10 and gap > h * 0.04 and (outer or touches.get(root)):
            continue  # detached fragment far from the character
        keep.add(root)
    core_mask = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(core_mask)
    for y, x0, x1, label in runs:
        if label in keep:
            draw.line([(x0, y), (x1 - 1, y)], fill=255)
    # Soft edge: keep faint alpha only near kept solid artwork.
    edge = max(2, round(w * 6 / 1086))
    near = fit_layers.dilate(core_mask, edge)
    cleaned_alpha = ImageChops.multiply(
        alpha.point(lambda a: a if a >= floor else 0), near)
    # Solid kept pixels must survive even if dilation missed a corner.
    cleaned_alpha = ImageChops.lighter(
        cleaned_alpha, ImageChops.multiply(alpha, core_mask))
    out = Image.merge("RGBA", (*im.split()[:3], cleaned_alpha))
    # Zero RGB where fully transparent (no colour bleed on resize).
    solid = cleaned_alpha.point(lambda a: 255 if a else 0)
    out = Image.merge("RGBA", tuple(
        ImageChops.multiply(plane, solid) for plane in out.split()[:3])
        + (cleaned_alpha,))
    stats = {
        "bbox_before": list(before_box) if before_box else None,
        "bbox_after": list(cleaned_alpha.getbbox() or ()),
        "components": len(area),
        "components_removed": len(area) - len(keep),
        "pixels_removed": sum(1 for a in data if a)
        - sum(1 for a in cleaned_alpha.tobytes() if a),
    }
    return out, stats


def cutout(image):
    """Return cleaned RGBA cutout; remove plain light background first
    if the image is fully opaque, then strip stray alpha fragments."""
    im = image.convert("RGBA")
    alpha = im.getchannel("A")
    opaque = alpha.histogram()[255] / (im.width * im.height)
    warnings = []
    if opaque > 0.97:
        # Plain-background removal by border flood fill: only
        # background-coloured pixels connected to the image border
        # become transparent, so white eyes/hat trim enclosed by the
        # character stay opaque. Background colour is the border
        # median (corner samples are polluted by vignette/shadow).
        w, h = im.size
        px = im.load()
        border = ([px[x, 0] for x in range(w)]
                  + [px[x, h - 1] for x in range(w)]
                  + [px[0, y] for y in range(h)]
                  + [px[w - 1, y] for y in range(h)])
        bg = tuple(sorted(c[i] for c in border)[len(border) // 2]
                   for i in range(3))
        dists = bytes(min(255, max(abs(r - bg[0]), abs(g - bg[1]),
                                   abs(b - bg[2])))
                      for r, g, b, a in im.getdata())
        # Pale neutral fringe/shadow tier (generated PNGs, e.g. the
        # grey wedge under Bootneck's boots): edge-connected light
        # near-grey pixels are background too. Saturated character
        # colours never match; enclosed whites are not border
        # components, so eyes survive. Only on light neutral
        # backgrounds, where "pale grey" cannot be the subject.
        light_neutral = min(bg) >= 200 and max(bg) - min(bg) <= 30
        fringe = bytes(
            1 if (light_neutral and min(r, g, b) >= 160
                  and max(r, g, b) - min(r, g, b) <= 30) else 0
            for r, g, b, a in im.getdata())
        runs, area, boxes, touches = _label_components(
            bytes(1 if (d <= 28 or (f and d <= 100)) else 0
                  for d, f in zip(dists, fringe)), w, h)
        background = {root for root in area if touches.get(root)}
        bg_mask = Image.new("L", (w, h), 0)
        draw = ImageDraw.Draw(bg_mask)
        for y, x0, x1, root in runs:
            if root in background:
                draw.line([(x0, y), (x1 - 1, y)], fill=255)
        # Soft edge only where background meets character; distant
        # background (incl. vignette gradients) is fully transparent
        # and clean_alpha drops any remaining edge remnants.
        near_character = fit_layers.dilate(
            ImageChops.invert(bg_mask), max(2, round(w * 3 / 1086)))
        alpha_data = []
        for dist, is_bg, near in zip(dists, bg_mask.tobytes(),
                                     near_character.tobytes()):
            if not is_bg:
                alpha_data.append(255)
            elif near and 14 < dist <= 28:
                # Soft edge only in the core band; fringe/shadow
                # pixels (dist > 28) go fully transparent, or the
                # shadow wedge reappears next to the character.
                alpha_data.append(min(255, int(255 * (dist - 14) / 28)))
            else:
                alpha_data.append(0)
        im.putalpha(Image.frombytes("L", (w, h), bytes(alpha_data)))
        warnings.append("Image had no transparency; plain background removed "
                        "by border flood fill. Check edges/hair.")
    im, stats = clean_alpha(im)
    if stats["components_removed"] or stats["pixels_removed"] > 64:
        warnings.append(
            "Cleaned alpha: removed %d stray component(s), %d fragment/"
            "fringe pixel(s); trim %s -> %s."
            % (stats["components_removed"], stats["pixels_removed"],
               stats["bbox_before"], stats["bbox_after"]))
    if not im.getchannel("A").getbbox():
        raise ValueError("Character image is fully transparent")
    return im, warnings, stats


def resize_rgba(image, size):
    """Lanczos resize in premultiplied space (no dark transparent halo)."""
    if image.size == size:
        return image.copy()
    r, g, b, a = image.split()
    premul = Image.merge("RGBA", tuple(
        ImageChops.multiply(plane, a) for plane in (r, g, b)) + (a,))
    resized = premul.resize(size, Image.Resampling.LANCZOS)
    r, g, b, a = resized.split()
    # Un-premultiply; where alpha is 0 the colour is irrelevant (0).
    planes = []
    alpha_data = a.tobytes()
    for plane in (r, g, b):
        planes.append(Image.frombytes("L", size, bytes(
            min(255, value * 255 // alpha) if alpha else 0
            for value, alpha in zip(plane.tobytes(), alpha_data))))
    return Image.merge("RGBA", (*planes, a))


def _fit_transform(trimmed_size, canvas):
    """Scale/offset fitting trimmed art into canvas: fill the height,
    centred, feet near the bottom. Returns (scale, offset, size)."""
    w, h = canvas
    scale = min((w * 0.96) / trimmed_size[0], (h * 0.985) / trimmed_size[1])
    size = (max(1, round(trimmed_size[0] * scale)),
            max(1, round(trimmed_size[1] * scale)))
    offset = ((w - size[0]) // 2, h - size[1] - round(h * 0.005))
    return scale, offset, size


def normalize(image, canvas, sharpen=False):
    """Trim alpha, fit into canvas, feet near bottom, centred."""
    box = image.getchannel("A").getbbox()
    trimmed = image.crop(box)
    _, offset, size = _fit_transform(trimmed.size, canvas)
    resized = resize_rgba(trimmed, size)
    if sharpen and size[1] > trimmed.height:
        r, g, b, a = resized.split()
        rgb = Image.merge("RGB", (r, g, b)).filter(
            ImageFilter.UnsharpMask(radius=2, percent=70, threshold=2))
        resized = Image.merge("RGBA", (*rgb.split(), a))
    out = Image.new("RGBA", canvas)
    out.alpha_composite(resized, offset)
    return out


def _capsule(size, points, width):
    mask = Image.new("L", size, 0)
    draw = ImageDraw.Draw(mask)
    if len(points) > 1:
        draw.line(points, fill=255, width=max(1, round(width)), joint="curve")
    r = width / 2
    for x, y in points:
        draw.ellipse((x - r, y - r, x + r, y + r), fill=255)
    return mask


def _extend(a, b, amount):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy) or 1
    return (b[0] + dx / length * amount, b[1] + dy / length * amount)


def segment(image, joints, extra, view="front"):
    """Segment cutout into Neo layers by skeleton capsules + overlap.

    Works for front and side-profile views: capsule widths derive from
    a body unit (nose-neck length) when shoulder/hip spans collapse in
    profile, and uncovered artwork (hat, prop, shoe toe) joins the
    nearest layer instead of being dumped into face/torso, which used
    to stretch the torso bounds to the feet.
    """
    size = image.size
    alpha = image.getchannel("A").point(lambda a: 255 if a >= 96 else 0)
    j = joints
    unit = math.dist(j["nose"], j["neck"]) or size[1] * 0.17
    shoulder_w = max(math.dist(j["left_shoulder"], j["right_shoulder"]),
                     unit * 0.92)
    hip_w = max(math.dist(j["left_hip"], j["right_hip"]), shoulder_w * 0.62)
    masks = {}
    # Head: ellipse over the face extended down through the neck.
    head = Image.new("L", size, 0)
    d = ImageDraw.Draw(head)
    cx = (j["left_ear"][0] + j["right_ear"][0]) / 2 if j["left_ear"][0] else j["nose"][0]
    if view != "front":
        cx = (cx + j["nose"][0]) / 2
    cy = j["nose"][1] - unit * 0.17
    rx, ry = unit * 0.66, unit * 0.88
    d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=255)
    d.line([j["nose"], j["neck"],
            ((j["left_shoulder"][0] + j["right_shoulder"][0]) / 2,
             j["neck"][1] + shoulder_w * 0.22)],
           fill=255, width=max(8, round(shoulder_w * 0.34)), joint="curve")
    masks["face background"] = head
    # Torso: shoulder/hip quad, expanded up to neck and below hips,
    # plus a centre capsule so profile depth is covered.
    torso = Image.new("L", size, 0)
    d = ImageDraw.Draw(torso)
    expand = shoulder_w * 0.16
    poly = [(j["right_shoulder"][0] - expand, j["right_shoulder"][1] - expand * 0.7),
            (j["left_shoulder"][0] + expand, j["left_shoulder"][1] - expand * 0.7),
            (j["left_hip"][0] + expand, j["left_hip"][1] + hip_w * 0.34),
            (j["right_hip"][0] - expand, j["right_hip"][1] + hip_w * 0.34)]
    d.polygon(poly, fill=255)
    d.line([j["neck"], ((j["left_hip"][0] + j["right_hip"][0]) / 2,
                        j["left_hip"][1] + hip_w * 0.3)],
           fill=255, width=max(10, round(shoulder_w * 0.72)))
    masks["torso"] = torso
    for side in ("left", "right"):
        hand = _extend(j[side + "_elbow"], j[side + "_wrist"], shoulder_w * 0.34)
        masks[side + " arm"] = _capsule(
            size, [j[side + "_shoulder"], j[side + "_elbow"], j[side + "_wrist"], hand],
            shoulder_w * 0.34)
        foot = _extend(j[side + "_knee"], j[side + "_ankle"], hip_w * 0.22)
        leg = _capsule(size, [j[side + "_hip"], j[side + "_knee"],
                              j[side + "_ankle"], foot], hip_w * 0.52)
        d = ImageDraw.Draw(leg)
        ax, ay = j[side + "_ankle"]
        d.ellipse((ax - hip_w * 0.34, ay - hip_w * 0.08,
                   ax + hip_w * 0.34, size[1]), fill=255)
        masks[side + " leg"] = leg
    # Dilate into original alpha for seam overlap under covering layers.
    # Radius scales with canvas (12 px at master width, 24 px at 2x).
    radius = max(4, round(size[0] * 12 / 1086))
    grown = {name: fit_layers.dilate(mask, radius)
             for name, mask in masks.items()}
    layers = {}
    for name, mask in grown.items():
        keep = ImageChops.multiply(mask, alpha)
        layer = Image.new("RGBA", size)
        layer.paste(image, (0, 0), keep)
        layers[name] = layer
    # Limb layers must be distinct artwork, not two capsules splitting
    # one leg/arm: where grown limb masks overlap, pixels inside another
    # limb's core capsule (but outside this limb's core) belong to that
    # limb only. Seam overlap under the torso/face is untouched, and the
    # small core-vs-core crossing at the hip/shoulder stays shared.
    limbs = ("left arm", "right arm", "left leg", "right leg")
    for name in limbs:
        if name.endswith("arm"):
            # Arms sit above the torso: torso artwork inside an arm
            # capsule (e.g. the Union Jack under a far arm whose elbow
            # keypoint lands on the jacket) would be dragged along when
            # the arm swings. Clip arms to outside the torso core, keep
            # a shoulder seam disc so the hinge stays covered.
            side = name.split()[0]
            sx, sy = j[side + "_shoulder"]
            seam = _capsule(size, [(sx, sy)], shoulder_w * 0.44)
            keep = ImageChops.multiply(
                layers[name].getchannel("A").point(
                    lambda a: 255 if a >= 96 else 0),
                ImageChops.lighter(ImageChops.invert(masks["torso"]), seam))
            layer = Image.new("RGBA", size)
            layer.paste(image, (0, 0), ImageChops.multiply(keep, alpha))
            layers[name] = layer
        remove = Image.new("L", size, 0)
        for other in limbs:
            if other != name:
                remove = ImageChops.lighter(remove, ImageChops.multiply(
                    masks[other], ImageChops.invert(masks[name])))
        keep = ImageChops.multiply(
            layers[name].getchannel("A").point(lambda a: 255 if a >= 96 else 0),
            ImageChops.invert(remove))
        layer = Image.new("RGBA", size)
        layer.paste(image, (0, 0), ImageChops.multiply(keep, alpha))
        # Drop disconnected specks (skin patches from ripped jeans, fringe
        # bits) that would trail behind the moving limb: keep the main
        # component plus anything at least 2% of its size.
        solid = layer.getchannel("A").point(lambda a: 1 if a >= 96 else 0)
        runs, area, _boxes, _touches = _label_components(
            solid.tobytes(), size[0], size[1])
        if area:
            largest = max(area.values())
            keep_roots = {r for r, s in area.items() if s >= largest * 0.02}
            mask = Image.new("L", size, 0)
            draw = ImageDraw.Draw(mask)
            for y, x0, x1, label in runs:
                if label in keep_roots:
                    draw.line([(x0, y), (x1 - 1, y)], fill=255)
            cleaned = Image.new("RGBA", size)
            cleaned.paste(layer, (0, 0), mask)
            layer = cleaned
        layers[name] = layer
    covered = Image.new("L", size, 0)
    for mask in grown.values():
        covered = ImageChops.lighter(covered, mask)
    leftover = ImageChops.multiply(alpha, ImageChops.invert(covered))
    if leftover.getbbox():
        _assign_leftover(image, layers, grown, leftover)
    # Leftover assignment can re-attach disconnected specks (ripped-jeans
    # skin patches between the legs) to the nearest limb; drop small
    # disconnected components from limb layers again so they cannot
    # trail behind a moving leg/arm.
    for name in limbs:
        solid = layers[name].getchannel("A").point(
            lambda a: 1 if a >= 96 else 0)
        runs, area, _boxes, _touches = _label_components(
            solid.tobytes(), size[0], size[1])
        if not area:
            continue
        largest = max(area.values())
        keep_roots = {r for r, s in area.items() if s >= largest * 0.02}
        if len(keep_roots) == len(area):
            continue
        mask = Image.new("L", size, 0)
        draw = ImageDraw.Draw(mask)
        for y, x0, x1, label in runs:
            if label in keep_roots:
                draw.line([(x0, y), (x1 - 1, y)], fill=255)
        cleaned = Image.new("RGBA", size)
        cleaned.paste(layers[name], (0, 0), mask)
        layers[name] = cleaned
    return layers


def _assign_leftover(image, layers, grown, leftover):
    """Give uncovered artwork to the nearest layer (multi-source BFS
    on a downscaled grid), so a shoe toe joins its leg and a hat the
    face, instead of everything below the neck landing in the torso."""
    names = list(grown)
    step = 8
    gw = max(1, (image.width + step - 1) // step)
    gh = max(1, (image.height + step - 1) // step)
    owner = [-1] * (gw * gh)
    queue = []
    for idx, name in enumerate(names):
        small = grown[name].resize((gw, gh), Image.Resampling.BOX)
        data = small.tobytes()
        for pos, value in enumerate(data):
            if value >= 96 and owner[pos] < 0:
                owner[pos] = idx
                queue.append(pos)
    head = 0
    while head < len(queue):
        pos = queue[head]
        head += 1
        x, y = pos % gw, pos // gw
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < gw and 0 <= ny < gh:
                npos = ny * gw + nx
                if owner[npos] < 0:
                    owner[npos] = owner[pos]
                    queue.append(npos)
    for idx, name in enumerate(names):
        region = Image.frombytes("L", (gw, gh), bytes(
            255 if value == idx else 0 for value in owner))
        region = region.resize(image.size, Image.Resampling.NEAREST)
        part = ImageChops.multiply(leftover, region)
        if part.getbbox():
            layers[name].paste(image, (0, 0), part)


def _box_around(center, w, h, size):
    x, y = center
    left = max(0, min(size[0] - 4, round(x - w / 2)))
    top = max(0, min(size[1] - 4, round(y - h / 2)))
    return (top, left, min(size[1], top + max(4, round(h))),
            min(size[0], left + max(4, round(w))))


def face_layers(image, joints, extra):
    size = image.size
    j = joints
    # In profile the eyes nearly coincide; fall back to a head-size unit
    # so blink/mouth placeholder boxes stay face-sized.
    eye_dist = max(math.dist(j["left_eye"], j["right_eye"]),
                   math.dist(j["nose"], j["neck"]) * 0.30,
                   size[0] * 0.04)
    mouth_center = None
    face = extra.get("face_keypoints_2d") or []
    if len(face) >= 68:
        lips = face[48:68]
        good = [(x, y) for x, y, c in lips if c > 0.2]
        if good:
            mouth_center = (sum(x for x, y in good) / len(good),
                            sum(y for x, y in good) / len(good))
    if mouth_center is None:
        mouth_center = (j["nose"][0], j["nose"][1] +
                        (j["neck"][1] - j["nose"][1]) * 0.42)
    layers, boxes = {}, {}
    for side in ("left", "right"):
        box = _box_around(j[side + "_eye"], eye_dist * 0.92, eye_dist * 0.72, size)
        boxes[side + " blink"] = box
        crop = image.crop((box[1], box[0], box[3], box[2])).copy()
        # Closed-lid placeholder: skin-tone fill + lash line, flagged in report.
        draw = ImageDraw.Draw(crop)
        skin = crop.getpixel((crop.width // 2, max(0, crop.height // 5)))
        draw.ellipse((2, 2, crop.width - 3, crop.height - 3), fill=skin)
        draw.line([(3, crop.height // 2), (crop.width - 4, crop.height // 2)],
                  fill=(40, 30, 25, 255), width=max(2, crop.height // 12))
        full = Image.new("RGBA", size)
        full.alpha_composite(crop, (box[1], box[0]))
        layers[side + " blink"] = full
    mouth_box = _box_around(mouth_center, eye_dist * 1.55, eye_dist * 0.82, size)
    boxes["neutral"] = mouth_box
    neutral = Image.new("RGBA", size)
    neutral.alpha_composite(image.crop((mouth_box[1], mouth_box[0],
                                        mouth_box[3], mouth_box[2])),
                            (mouth_box[1], mouth_box[0]))
    layers["neutral"] = neutral
    # Viseme placeholders: vertical mouth-shape variants of neutral crop.
    scales = {"ah": 1.7, "d": 0.75, "ee": 0.55, "f": 0.65, "l": 0.9, "m": 0.28,
              "oh": 1.25, "r": 0.85, "s": 0.6, "uh": 1.05, "w-oo": 0.8}
    crop = image.crop((mouth_box[1], mouth_box[0], mouth_box[3], mouth_box[2]))
    for name, scale in scales.items():
        variant = crop.resize((crop.width, max(2, round(crop.height * scale))),
                              Image.Resampling.LANCZOS)
        full = Image.new("RGBA", size)
        y = mouth_box[0] + (crop.height - variant.height) // 2
        full.alpha_composite(variant, (mouth_box[1], max(0, y)))
        layers[name] = full
        boxes[name] = mouth_box
    return layers, boxes, mouth_center


def build_source_psd(master_psd, layers):
    """Clone master PSD structure, replace pixel layers with segmented art.

    Layer artwork may be on a uniformly scaled canvas (2x export); the
    PSD header canvas follows the artwork, layer identities unchanged.
    """
    header, _, _, records, _, _ = fit_layers.parse(master_psd)
    height, width = struct.unpack(">II", header[14:22])
    canvas = next(iter(layers.values())).size
    if canvas != (width, height):
        if canvas[0] * height != canvas[1] * width:
            raise ValueError("Artwork canvas is not a uniform scale of master")
        master_psd = fit_layers.rescale_canvas(master_psd, canvas[1], canvas[0])
        width, height = canvas
    for rec in records:
        t, l, b, r = rec["bounds"]
        if b <= t or r <= l:
            continue
        name = fit_layers.layer_key(rec["name"])
        if name not in layers:
            raise ValueError("No segmented layer for master layer: " + rec["name"])
        full = layers[name]
        box = full.getchannel("A").getbbox()
        if not box:
            raise ValueError("Segmented layer is empty: " + name)
        left, top, right, bottom = box
        crop = full.crop(box)
        rec["bounds"] = (top, left, bottom, right)
        record = bytearray(rec["record"])
        struct.pack_into(">iiii", record, 0, *rec["bounds"])
        rec["record"] = bytes(record)
        rec["pixels"] = {cid: b"\0\0" + plane.tobytes()
                         for cid, plane in zip((0, 1, 2, -1), crop.split())}
    canvas = fit_layers.neutral_canvas(master_psd, records)
    composite = b"\0\0" + b"".join(p.tobytes() for p in canvas.split()[:3])
    return fit_layers.rebuild(master_psd, records, composite)


def _limb_text(text, side, kind, points, bounds, walk=True):
    """Rewrite one limb origin/handles/sticks symmetrically from joints.

    points: canvas coords. kind: 'arm' (Shoulder/Elbow/Wrist) or
    'leg' (Hip/Knee/Ankle/Heel/Toe). Origin = shoulder/hip, on torso.
    """
    if not text.endswith("\n}\n"):
        raise ValueError("Unsupported limb object")
    center = rg.center(bounds)
    local = {k: rg.subtract(v, center) for k, v in points.items()}
    if kind == "arm":
        origin_key, handle_keys = "Shoulder", ("Elbow", "Wrist")
        sticks = [("Neo Upper Arm Stick", "Shoulder", "Elbow"),
                  ("Neo Forearm Stick", "Elbow", "Wrist")]
        draggable = "Wrist"
    else:
        origin_key, handle_keys = "Hip", ("Knee", "Ankle", "Heel", "Toe")
        sticks = [("Neo Thigh Stick", "Hip", "Knee"),
                  ("Neo Shin Stick", "Knee", "Ankle"),
                  ("Neo Foot Stick", "Heel", "Toe")]
        draggable = "Ankle"
    names = {k: "Neo " + k for k in handle_keys}
    # Front view: same handles/sticks/origins for idle and dragging,
    # but no Adobe.Walk tags (walking is a side-profile behaviour).
    children = "".join(
        jet_rig.handle(names[k], (["Walk." + side + k] if walk else []) +
                       (["Dragger.Draggable"] if k == draggable else []))
        for k in handle_keys)
    vectors = {}
    for stick, first, last in sticks:
        p, q = local[first], local[last]
        mid = jet_rig.interpolate(p, q, 0.5)
        vectors[stick] = (mid, rg.subtract(jet_rig.interpolate(p, q, 0.02), mid),
                          rg.subtract(jet_rig.interpolate(p, q, 0.98), mid))
        children += jet_rig.handle(stick, [])
    a = text.index("\n\t_origin = ")
    b = text.index("\n\t_originalTracking = ", a)
    origin = ("\n\t_origin = Handle{\n\t\t_aChildren = {\n" + children +
              "\t\t},\n\t\t_bUserEditable = true,\n"
              "\t\t_locationTag = LocationTag{\n\t\t\tbindingId_ = false,\n"
              "\t\t\tname_ = \"__user_origin\",\n\t\t},\n"
              "\t\t_manualProperties = \"\",\n"
              "\t\t_sName = \"" + side + " " + kind.capitalize() + "\",\n"
              # Shoulder/Hip Walk tags live on the Body handles only.
              # Duplicating them on the limb origin made Ch report the
              # limb Shoulder/Hip handles as "not used by any behaviors".
              "\t\t_tTags = {\n\t\t},\n\t},")
    text = text[:a] + origin + text[b:]
    locs = jet_rig.loc("__user_origin", local[origin_key]) + jet_rig.loc("origin", (0, 0))
    locs += "".join(jet_rig.loc(names[k], local[k]) for k in handle_keys)
    locs += "".join(jet_rig.loc(name, v[0]) for name, v in vectors.items())
    pslg = ""
    for name, (_, start, end) in vectors.items():
        pslg += "\t\t[\"" + name + "\"] = PSLG{\n\t\t\t_aPositions = {\n"
        for p in (start, end):
            pslg += "\t\t\t\t{\n\t\t\t\t\t" + rg.fmt(p[0]) + ",\n\t\t\t\t\t" + rg.fmt(p[1]) + ",\n\t\t\t\t},\n"
        pslg += "\t\t\t},\n\t\t},\n"
    # Hinge attach lives on the Body PuppetBinding for this limb group
    # (_warpWithParent = false there, already in the master). The skin
    # layers inside the limb MUST keep _warpWithParent = true, or Ch
    # fails import: "skin layer should warp with parent -- promote to
    # puppet layer first". Drag stretch is prevented by the full-length
    # sticks above, not by unwarping skin.
    return (text[:text.index("\n\t_tTaggedLocations = ")] +
            "\n\t_tTaggedLocations = {\n" + locs + "\t},\n"
            "\t_tTaggedPSLG = {\n" + pslg + "\t},\n}\n")


def _add_torso_sticks(text, points):
    """Full-length torso sticks (neck-waist, shoulder-hip each side)
    so dragging a limb does not stretch the jacket/torso mesh."""
    sticks = [("Neo Torso Stick", "Neck", "Waist"),
              ("Neo Left Torso Stick", "LeftShoulder", "LeftHip"),
              ("Neo Right Torso Stick", "RightShoulder", "RightHip")]
    for name, first, last in sticks:
        if '"' + name + '"' in text:
            continue
        p, q = points[first], points[last]
        mid = jet_rig.interpolate(p, q, 0.5)
        start = rg.subtract(jet_rig.interpolate(p, q, 0.02), mid)
        end = rg.subtract(jet_rig.interpolate(p, q, 0.98), mid)
        # handle into origin children (before closing of _aChildren)
        marker = "\t_origin = Handle{\n\t\t_aChildren = {\n"
        if marker not in text:
            raise ValueError("Body origin layout unsupported for torso sticks")
        text = text.replace(marker, marker + jet_rig.handle(name, []), 1)
        text = text.replace("\t_tTaggedLocations = {\n",
                            "\t_tTaggedLocations = {\n" + jet_rig.loc(name, mid), 1)
        pslg = "\t\t[\"" + name + "\"] = PSLG{\n\t\t\t_aPositions = {\n"
        for pt in (start, end):
            pslg += "\t\t\t\t{\n\t\t\t\t\t" + rg.fmt(pt[0]) + ",\n\t\t\t\t\t" + rg.fmt(pt[1]) + ",\n\t\t\t\t},\n"
        pslg += "\t\t\t},\n\t\t},\n"
        if "\t_tTaggedPSLG = {\n" in text:
            text = text.replace("\t_tTaggedPSLG = {\n",
                                "\t_tTaggedPSLG = {\n" + pslg, 1)
        else:
            text = text.replace("\n}\n", "\n\t_tTaggedPSLG = {\n" + pslg + "\t},\n}\n", 1)
    return text


def author_joints(template, joints, extra, report=lambda *a: None, walk=True):
    """Overwrite all limb/body joints from detected keypoints (symmetric).

    walk=True (side profile): Adobe.Walk tags on limbs/body.
    walk=False (front): identical handles/sticks/origins plus Dragger,
    blink triggers and eye tags, but every Adobe.Walk tag inherited
    from the master is stripped and no Walk behaviour may be present.
    """
    artwork = puppet_export.master_artwork(template)
    boxes, _, _ = rg.geometries(artwork)
    with zipfile.ZipFile(io.BytesIO(template)) as source:
        ropes = [n for n in source.namelist() if n.endswith("/projectdata.rope")]
        if len(ropes) != 1:
            raise ValueError("Expected one native object log")
        rope = source.read(ropes[0])
        old = dict(native_walk.active_puppets(rope))
        owners = [p for p in old if p + " Parts/Body Parts/Left Leg" in old]
        if len(owners) != 1:
            raise ValueError("Expected one supported Neo body")
        owner = owners[0]
        body = owner + " Parts/Body"
        j = joints
        updated = {}
        for side in ("Left", "Right"):
            s = side.lower()
            arm_pts = {"Shoulder": j[s + "_shoulder"], "Elbow": j[s + "_elbow"],
                       "Wrist": j[s + "_wrist"]}
            path = body + " Parts/" + side + " Arm"
            updated[path] = _limb_text(old[path], side, "arm", arm_pts,
                                       boxes[s + " arm"], walk=walk)
            ankle = j[s + "_ankle"]
            # Heel/toe from foot keypoints when present, else shoe alpha row.
            heel = toe = None
            foot = extra.get("foot_keypoints_2d") or []
            if len(foot) >= 6:
                # OpenPose foot: L big toe, L small toe, L heel, R big, R small, R heel
                base = 0 if side == "Left" else 3
                toe = (foot[base][0], foot[base][1])
                heel = (foot[base + 2][0], foot[base + 2][1])
                if foot[base][2] < 0.2 or foot[base + 2][2] < 0.2:
                    heel = toe = None
            if heel is None:
                records = fit_layers.pixel_layers(fit_layers.parse(artwork)[3])
                marks = jet_rig.landmarks(records[s + " leg"], side, records["torso"])
                t, l, b, r = boxes[s + " leg"]
                cx, cy = rg.center(boxes[s + " leg"])
                heel = (cx + marks["Heel"][0], cy + marks["Heel"][1])
                toe = (cx + marks["Toe"][0], cy + marks["Toe"][1])
            leg_pts = {"Hip": j[s + "_hip"], "Knee": j[s + "_knee"],
                       "Ankle": ankle, "Heel": heel, "Toe": toe}
            path = body + " Parts/" + side + " Leg"
            updated[path] = _limb_text(old[path], side, "leg", leg_pts,
                                       boxes[s + " leg"], walk=walk)
            report("[universal]", side, "arm/leg joints from keypoints")
        # Body handles: shoulders/hips/waist/neck from keypoints.
        body_center = rg.center(boxes["body"])
        waist = ((j["left_hip"][0] + j["right_hip"][0]) / 2,
                 (j["left_hip"][1] + j["right_hip"][1]) / 2)
        body_points = {
            "LeftShoulder": rg.subtract(j["left_shoulder"], body_center),
            "RightShoulder": rg.subtract(j["right_shoulder"], body_center),
            "LeftHip": rg.subtract(j["left_hip"], body_center),
            "RightHip": rg.subtract(j["right_hip"], body_center),
            "Waist": rg.subtract(waist, body_center),
            "Neck": rg.subtract(j["neck"], body_center),
        }
        text = old[body]
        if '"Neo LeftShoulder"' in text:
            for key, point in body_points.items():
                pattern = re.compile(r'(\["Neo ' + key + r'"\] = \{\n\s*)' +
                                     rg.NUM + r'(,\n\s*)' + rg.NUM + r'(,)')
                text, n = pattern.subn(lambda m: m[1] + rg.fmt(point[0]) + m[2] +
                                       rg.fmt(point[1]) + m[3], text)
                if n != 1:
                    raise ValueError("Body handle not found: " + key)
            updated[body] = _add_torso_sticks(text, body_points)
        else:
            updated[body] = _add_torso_sticks(
                jet_rig.add_body_handles(text, body_points, walk=walk), body_points)
        # Both eye tags, always. Front view also gets the B/N blink
        # triggers here (the Walk upgrade adds them on side views).
        roots = []
        if not walk:
            records = fit_layers.pixel_layers(fit_layers.parse(artwork)[3])
            roots = [q for q, t in old.items()
                     if "_isRootInPuppetFile = true" in t]
            if (len(roots) == 1 and jet_rig.EMPTY_COLLECTION in old[roots[0]]
                    and all(side + " blink" in records
                            and fit_layers.rgba(records[side + " blink"])
                            .getchannel("A").getbbox()
                            for side in ("left", "right"))):
                updated[roots[0]] = jet_rig.blink_collection(old[roots[0]])
                report("[universal] B closes eyes, N opens eyes (front)")
        for side in ("Left", "Right"):
            path = owner + " Parts/Head Parts/" + side + " Eye"
            if path not in old:
                continue
            text = old[path]
            if not walk and roots and roots[0] in updated:
                try:
                    text = jet_rig.blink_binding(text, side)
                except ValueError:
                    report("[universal] blink trigger skipped for", side, "eye")
            if "Adobe.Face." + side + "Eye" not in text:
                a = text.index("\n\t_origin = ")
                b = text.index("\n\t_originalTracking = ", a)
                part = text[a:b].replace(
                    "\t\t_tTags = {\n",
                    "\t\t_tTags = {\n\t\t\t[\"Adobe.Face." + side + "Eye\"] = false,\n", 1)
                text = text[:a] + part + text[b:]
            if text != old[path]:
                updated[path] = text
        if not walk:
            # Strip every Walk tag inherited from the master (torso
            # Waist, arm/leg tags not overwritten above, body handles).
            tag_line = re.compile(
                r'^\t+\["Adobe\.Walk\.[^"]+"\] = false,\n', re.M)
            for path, text in old.items():
                final = updated.get(path, text)
                stripped = tag_line.sub("", final)
                if stripped != final:
                    updated[path] = stripped
            if any("Adobe.Walk" in updated.get(path, text)
                   for path, text in old.items()):
                raise ValueError("Front view still contains Adobe.Walk")
            report("[universal] front view: no Adobe.Walk tags/behaviour")
        # No pupil layers / HandleFixer.Fixed tags in universal exports:
        # remove Eye Gaze + Handle Fixer from the root so Ch shows no
        # rigging issues for them (Walk side views already stripped in
        # walk_upgrade; this covers the front view too).
        roots = [q for q, t in old.items()
                 if "_isRootInPuppetFile = true" in t]
        if len(roots) == 1:
            stripped = walk_upgrade.strip_unsupported_behaviors(
                updated.get(roots[0], old[roots[0]]))
            # Limb IK: stiff elbows, zero stretchiness (drag must bend
            # joints, not rubber-stretch limbs).
            stripped = re.sub(r'(elbowStrength = \{\s*value = )[-\d.]+',
                              r'\g<1>90', stripped)
            stripped = re.sub(r'(stretchiness = \{\s*value = )[-\d.]+',
                              r'\g<1>0', stripped)
            if stripped != updated.get(roots[0], old[roots[0]]):
                updated[roots[0]] = stripped
                report("[universal] removed Eye Gaze/Handle Fixer "
                       "(no pupil/fixed tags)")
        changes = {rg.object_id(3, old[p].encode()): t.encode()
                   for p, t in updated.items()}
        new_rope, mapping = walk_upgrade.rewrite(rope, changes)
        active = dict(native_walk.active_puppets(new_rope))
        if active != {**old, **updated}:
            raise ValueError("Native object verification failed")
        return walk_upgrade.preserved_archive(source, ropes[0], new_rope, mapping)


def joint_diagram(image, joints):
    out = Image.new("RGBA", image.size, (24, 28, 36, 255))
    out.alpha_composite(image)
    draw = ImageDraw.Draw(out)
    bones = [("neck", "right_shoulder"), ("neck", "left_shoulder"),
             ("right_shoulder", "right_elbow"), ("right_elbow", "right_wrist"),
             ("left_shoulder", "left_elbow"), ("left_elbow", "left_wrist"),
             ("right_shoulder", "right_hip"), ("left_shoulder", "left_hip"),
             ("right_hip", "left_hip"), ("right_hip", "right_knee"),
             ("right_knee", "right_ankle"), ("left_hip", "left_knee"),
             ("left_knee", "left_ankle"), ("nose", "neck")]
    scale = max(1.0, image.width / 1086)
    for a, b in bones:
        draw.line([joints[a], joints[b]], fill=(183, 245, 116, 255),
                  width=max(2, round(5 * scale)))
    for name, (x, y) in joints.items():
        r = max(4, round(9 * scale))
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(255, 90, 90, 255),
                     outline=(255, 255, 255, 255),
                     width=max(1, round(2 * scale)))
        draw.text((x + r + 3, y - r), name, fill=(255, 255, 255, 255))
    buf = io.BytesIO()
    out.convert("RGB").save(buf, format="PNG")
    return buf.getvalue()


def import_character(image_bytes, name, master_puppet, detect=detect_keypoints,
                     view="front", upscale=True, standard=False):
    """Full pipeline. Returns dict with psd/puppet/report/diagram bytes.

    view="front": idle/talk puppet, no Adobe.Walk tags or behaviour.
    view="side-left"/"side-right": walking profile, Walk tags/behaviour.
    Artwork is exported on a 2x master canvas; the original pixels are
    preserved (RealESRGAN-upscaled when ComfyUI offers it, else Lanczos
    + sharpen) and the character fills the canvas height after alpha
    cleaning, instead of shrinking around stray fragments.
    """
    if view not in VIEWS:
        raise ValueError("view must be one of " + ", ".join(VIEWS))
    walk = view != "front"
    warnings = []
    master_psd = puppet_export.master_artwork(master_puppet)
    header = fit_layers.parse(master_psd)[0]
    height, width = struct.unpack(">II", header[14:22])
    canvas = (width * EXPORT_SCALE, height * EXPORT_SCALE)
    image, cut_warnings, clean_stats = cutout(
        Image.open(io.BytesIO(image_bytes)))
    warnings += cut_warnings
    source_size = list(image.size)
    trimmed = image.crop(image.getchannel("A").getbbox())
    # Detect on a master-sized normalize, then map joints through the
    # fit transforms into export-canvas coordinates.
    detect_scale, detect_offset, _ = _fit_transform(trimmed.size, (width, height))
    detect_image = normalize(image, (width, height))
    buf = io.BytesIO()
    detect_image.save(buf, format="PNG")
    joints, confidence, extra = detect(buf.getvalue())
    final_scale, final_offset, _ = _fit_transform(trimmed.size, canvas)

    def remap(point):
        x = (point[0] - detect_offset[0]) / detect_scale
        y = (point[1] - detect_offset[1]) / detect_scale
        return (x * final_scale + final_offset[0],
                y * final_scale + final_offset[1])

    joints = {k: remap(v) for k, v in joints.items()}
    extra = {k: [(*remap((x, y)), c) for x, y, c in points]
             for k, points in extra.items()}
    low = [n for n, c in confidence.items() if c < 0.35]
    if low:
        warnings.append("Low-confidence keypoints (check diagram): " + ", ".join(low))
    artwork = trimmed
    upscale_info = "none (Lanczos + sharpen to 2x canvas)"
    if upscale:
        try:
            artwork = upscale_artwork(trimmed)
            upscale_info = "RealESRGAN_x4plus via ComfyUI (%dx%d)" % artwork.size
        except Exception as exc:
            warnings.append("RealESRGAN upscale unavailable (%s); "
                            "Lanczos + sharpen used." % str(exc)[:160])
    # normalize() trims again; upscaled art has the same aspect/trim.
    normalized = normalize(artwork, canvas,
                           sharpen=upscale_info.startswith("none"))
    std_info = None
    if standard:
        # Universal Standard Rig (v2 default): same canvas, same pixel
        # height, same baseline/centre and template-blended skeleton
        # for every character, so cast members share scale, movements
        # and replays in Character Animator.
        normalized, joints, extra, std_info = standard_rig.apply_standard(
            normalized, joints, extra)
        std_info["source_to_standard_scale"] = round(
            standard_rig.TARGET_HEIGHT / trimmed.height, 4)
        std_info["standard"] = standard_rig.STANDARD
        warnings.append(
            "Universal Standard Rig: scaled x%s to standard height %dpx "
            "on %dx%d canvas, feet on baseline %d, joints blended %d%% "
            "toward the template skeleton."
            % (std_info["source_to_standard_scale"],
               standard_rig.TARGET_HEIGHT, canvas[0], canvas[1],
               standard_rig.BASELINE_Y,
               round(standard_rig.TEMPLATE_BLEND * 100)))
    layers = segment(normalized, joints, extra, view=view)
    face, face_boxes, mouth = face_layers(normalized, joints, extra)
    layers.update(face)
    warnings.append("Blink/viseme layers are generated placeholders from the "
                    "resting face; replace with real artwork for final quality.")
    if walk:
        warnings.append("Side profile: far-side limbs/eye are estimated from "
                        "the profile artwork; check the joint diagram.")
    source_psd = build_source_psd(master_psd, layers)
    log = []
    fitted = fit_layers.fit(master_psd, source_psd, profile="preserve-seams",
                            report=lambda *a: log.append(" ".join(map(str, a))))
    references = {n: rec["bounds"] for n, rec in
                  fit_layers.pixel_layers(fit_layers.parse(source_psd)[3]).items()
                  if n in ("left arm", "right arm", "left leg", "right leg")}
    puppet = puppet_export.export_puppet(
        master_puppet, fitted, allow_geometry=True, retarget_geometry=True,
        report=lambda *a: log.append(" ".join(map(str, a))),
        handle_reference=references)
    if walk:
        # Native Walk + body/eye scaffolding, then overwrite every joint
        # with keypoint positions (jet estimates are discarded).
        puppet = walk_upgrade.upgrade(
            puppet, lambda *a: log.append(" ".join(map(str, a))),
            jet_style=True)
    puppet = author_joints(puppet, joints, extra,
                           lambda *a: log.append(" ".join(map(str, a))),
                           walk=walk)
    if not walk:
        # Standard trigger set: Head Direction 1-7, wave/point/thumbs,
        # expressions, mic/pint/phone, sit, blink B/N, V reset. Native
        # TriggerGroup/_tTriggers authoring + hidden variant layers.
        puppet, fitted, triggers = universal_triggers.apply_triggers(
            puppet, fitted, joints,
            report=lambda *a: log.append(" ".join(map(str, a))))
        warnings.append(
            "Trigger pose/expression/prop layers are placeholders built "
            "from the resting artwork (rotated arms/legs, drawn "
            "expressions/props, transformed head views); replace the "
            "hidden PSD layers with real artwork for final quality. "
            "Keys: 1-7 head, Q wave, A/D point, T thumbs up, "
            "G/H/O/K angry/happy/shocked/sarcastic, M mic, U pint, "
            "P phone, S sit, B blink, N open eyes, V reset.")
    else:
        triggers = None  # verified after identity rename below
    # The master template is Sid's puppet: rename every project path,
    # gathered PSD and alias to this character, and prove every
    # SkinBinding resolves in the embedded PSD + Skin tree.  A puppet
    # still pointing at Sid's paths fails here, not in Ch at import.
    puppet, fitted = puppet_identity.rename_puppet(puppet, fitted, name)
    universal_triggers.validate_skin_bindings(puppet, fitted)
    if triggers is None:
        triggers = universal_triggers.verify_triggers(puppet)
    # Verify the Walk contract in the finished native rope.
    with zipfile.ZipFile(io.BytesIO(puppet)) as archive:
        rope_name = [n for n in archive.namelist()
                     if n.endswith("/projectdata.rope")][0]
        puppets = dict(native_walk.active_puppets(archive.read(rope_name)))
    walk_tags = sorted({tag for text in puppets.values()
                        for tag in re.findall(r'\["(Adobe\.Walk\.[^"]+)"\]', text)})
    # Behaviour list exactly as Ch's Rig panel shows it: the ROOT
    # puppet's bound behaviours. A Walk bound to a nested group is
    # invisible there and does not drive the legs, so it must not count.
    root_paths = [p for p, t in puppets.items()
                  if "_isRootInPuppetFile = true" in t]
    if len(root_paths) != 1:
        raise ValueError("Expected a unique native root")
    root_path = root_paths[0]
    root_behaviors = walk_upgrade.behavior_names(puppets[root_path])
    walk_owners = [p for p, t in puppets.items()
                   if "Adobe.Walk.js" in walk_upgrade.behavior_names(t)]
    walk_behavior = walk_owners == [root_path]
    walk_params = {}
    m = re.search(r'p = "/\$Behaviors/Adobe\.Walk\.js",\s*\},\s*'
                  r'_sparseParams = \{(.*?)\n\s*\},\s*_uiName',
                  puppets[root_path], re.S)
    if m:
        walk_params = {k: float(v) for k, v in re.findall(
            r'(\w+) = \{\s*value = ([-\d.]+),', m.group(1))}
    if set(root_behaviors) & set(walk_upgrade.UNSUPPORTED_BEHAVIORS):
        raise ValueError("Unsupported Eye Gaze/Handle Fixer still on root")
    if walk and not (walk_tags and walk_behavior):
        raise ValueError("Side view is missing root Walk behaviour/tags "
                         "(owners=%r)" % (walk_owners,))
    if not walk and (walk_tags or walk_owners):
        raise ValueError("Front view must not contain Adobe.Walk")
    # Each Walk tag exactly once (Body owns Shoulder/Hip/Waist/Neck).
    tag_counts = {}
    for text in puppets.values():
        for tag in re.findall(r'\["(Adobe\.Walk\.[^"]+)"\]', text):
            tag_counts[tag] = tag_counts.get(tag, 0) + 1
    duplicate_walk_tags = sorted(t for t, c in tag_counts.items() if c > 1)
    # Skin layers must warp with parent; only PuppetBindings (independent
    # limb/view groups) may hinge with _warpWithParent = false.
    skin_warp_false = []
    for path, text in puppets.items():
        for m in re.finditer(r"(?ms)^\t{4}v = SkinBinding\{\n.*?^\t{4}\},", text):
            if "_warpWithParent = false" in m[0]:
                skin_warp_false.append(path)
    if skin_warp_false:
        raise ValueError("Skin layer warpWithParent=false (Ch import error): "
                         + ", ".join(sorted(set(skin_warp_false))))
    if walk and duplicate_walk_tags:
        raise ValueError("Duplicate Walk tags: " + ", ".join(duplicate_walk_tags))
    validation = rig_validation.safe_puppet(puppet)
    fitted_records = fit_layers.pixel_layers(fit_layers.parse(fitted)[3])
    cut_buf = io.BytesIO()
    normalized.save(cut_buf, format="PNG")
    clean_buf = io.BytesIO()
    trimmed.save(clean_buf, format="PNG")
    report = {
        "name": name, "view": view, "walk": walk,
        "standard_rig": std_info,
        "canvas": list(canvas), "master_canvas": [width, height],
        "source_size": source_size, "trimmed_size": list(trimmed.size),
        "clean_alpha": clean_stats, "upscale": upscale_info,
        "joints": {k: [round(x, 1), round(y, 1)] for k, (x, y) in joints.items()},
        "confidence": {k: round(v, 3) for k, v in confidence.items()},
        "mouth_center": [round(mouth[0], 1), round(mouth[1], 1)],
        "layers": sorted(fit_layers.pixel_layers(
            fit_layers.parse(fitted)[3])),
        "layer_bounds": {n: list(rec["bounds"])
                         for n, rec in sorted(fitted_records.items())},
        "walk_tags": walk_tags, "walk_behavior": walk_behavior,
        "root_behaviors": root_behaviors,
        "walk_owner": walk_owners[0] if walk_owners else None,
        "walk_params": walk_params,
        "duplicate_walk_tags": duplicate_walk_tags,
        "skin_warp_false": skin_warp_false,
        "triggers": triggers,
        "warnings": warnings,
        "validation": rig_validation.summary(validation, 20),
        "log": log[-40:],
        "note": ("Front view: idle/talk only, no Walk. Walking uses the "
                 "side-profile puppets. " if not walk else
                 "Side profile: Walk behaviour/tags on this view only. ")
                + "Check joint diagram and test movement in Character Animator.",
    }
    return {"psd": fitted, "puppet": puppet, "report": report,
            "diagram": joint_diagram(normalized, joints),
            "cutout": cut_buf.getvalue(), "cleaned": clean_buf.getvalue()}


def export_stems(name, view):
    """Output stems per view. Front is the main puppet (no Walk) and is
    also written as <name>_universal_front; side profiles are the
    walking puppets <name>_universal_walk_left/right."""
    if view == "front":
        return [name + "_universal", name + "_universal_front"]
    return [name + "_universal_walk_" + view.split("-")[1]]


class UniversalImporter:
    """Background queue: Assets/<still>.png -> Exports/<name>_universal*.*"""

    def __init__(self, work):
        self.work = Path(work)
        self.jobs = {}
        self.lock = threading.Lock()

    def submit(self, asset, name=None, view="front", standard=True):
        if not isinstance(asset, str) or not SAFE_ASSET.fullmatch(asset):
            raise ValueError("asset must be Assets/<name>.png")
        source = self.work / asset
        if source.is_symlink() or not source.is_file():
            raise ValueError("Asset not found: " + asset)
        name = name or Path(asset).stem
        if not isinstance(name, str) or not SAFE_NAME.fullmatch(name):
            raise ValueError("Invalid character name")
        if view not in VIEWS:
            raise ValueError("view must be one of " + ", ".join(VIEWS))
        job_id = uuid.uuid4().hex[:12]
        job = {"id": job_id, "asset": asset, "name": name, "view": view,
               "standard": bool(standard),
               "status": "queued", "created": time.time()}
        with self.lock:
            self.jobs[job_id] = job
        threading.Thread(target=self._run, args=(job_id,), daemon=True).start()
        return dict(job)

    def _run(self, job_id):
        job = self.jobs[job_id]
        try:
            job["status"] = "running"
            master = (self.work / "MasterRig.puppet").read_bytes()
            result = import_character((self.work / job["asset"]).read_bytes(),
                                      job["name"], master, view=job["view"],
                                      standard=job.get("standard", True))
            exports = self.work / "Exports"
            exports.mkdir(exist_ok=True)
            outputs = []
            for stem in export_stems(job["name"], job["view"]):
                (exports / (stem + ".puppet")).write_bytes(result["puppet"])
                (exports / (stem + ".psd")).write_bytes(result["psd"])
                (exports / (stem + "_joints.png")).write_bytes(result["diagram"])
                (exports / (stem + "_cutout.png")).write_bytes(result["cutout"])
                (exports / (stem + "_report.json")).write_text(
                    json.dumps(result["report"], indent=1))
                outputs += [stem + ext for ext in
                            (".puppet", ".psd", "_joints.png",
                             "_cutout.png", "_report.json")]
            job.update(status="done", finished=time.time(),
                       outputs=outputs,
                       validation=result["report"]["validation"],
                       warnings=result["report"]["warnings"])
        except Exception as exc:  # job surface, not a crash
            job.update(status="error", error=str(exc)[:500], finished=time.time())

    def status(self, job_id):
        job = self.jobs.get(job_id)
        return dict(job) if job else None

    def list(self):
        return [dict(j) for j in sorted(self.jobs.values(),
                                         key=lambda j: -j["created"])]
