"""Universal Standard Rig for Neo Studio v2.

Every character imported through the standard path is normalised to the
same canvas, the same pixel height, the same feet baseline and the same
centre line, with joints blended toward one template skeleton (adapted
to the character's own detected anatomy).  Combined with the shared
trigger set (universal_triggers), the shared Walk parameters
(walk_upgrade / universal_combined) and the shared behaviour list from
the master template, all characters come out the same size in Character
Animator and can share movements and replays.
"""
from PIL import Image

import universal_import as _ui  # reuse premultiplied-safe resize

CANVAS = (2172, 2896)          # export canvas, identical for everyone
TARGET_HEIGHT = 2750           # character alpha height in px, everyone
BASELINE_Y = 2872              # feet line (ankle bottoms sit on this)
CENTER_X = 1086                # horizontal centre line
TEMPLATE_BLEND = 0.5           # 0 = pure anatomy, 1 = pure template

# Joint heights as fractions of character height, measured from the top
# of the head (0) to the feet (1).  One skeleton for every character.
TEMPLATE_FRACTIONS = {
    "nose": 0.045, "neck": 0.085,
    "right_eye": 0.038, "left_eye": 0.038,
    "right_ear": 0.050, "left_ear": 0.050,
    "right_shoulder": 0.115, "left_shoulder": 0.115,
    "right_elbow": 0.315, "left_elbow": 0.315,
    "right_wrist": 0.475, "left_wrist": 0.475,
    "right_hip": 0.500, "left_hip": 0.500,
    "right_knee": 0.735, "left_knee": 0.735,
    "right_ankle": 0.965, "left_ankle": 0.965,
}

STANDARD = {
    "canvas": list(CANVAS),
    "target_height": TARGET_HEIGHT,
    "baseline_y": BASELINE_Y,
    "center_x": CENTER_X,
    "template_blend": TEMPLATE_BLEND,
    "template_fractions": TEMPLATE_FRACTIONS,
    "triggers": "universal standard set (1-7 head, Q/A/D/T/G/H/O/K/M/U/P/S/B/N/V)",
    "walk_params": {"armSwing": 22, "strength": 55, "movementSpeed": 50,
                    "strideLength": 45, "elbowBend": 20, "toeBend": 25,
                    "sway": 10},
}


def place_standard(image):
    """Scale/position an RGBA character so its alpha height is exactly
    TARGET_HEIGHT, centred on CENTER_X, feet on BASELINE_Y.
    Returns (image, info) where info carries the applied scale."""
    box = image.getchannel("A").getbbox()
    if box is None:
        raise ValueError("standard rig: image has no visible pixels")
    left, top, right, bottom = box
    height = bottom - top
    scale = TARGET_HEIGHT / height
    width = right - left
    if width * scale > CANVAS[0]:  # very wide character: fit width instead
        scale = CANVAS[0] / width
    new_size = (max(1, round(width * scale)), max(1, round(height * scale)))
    trimmed = image.crop(box)
    resized = _ui.resize_rgba(trimmed, new_size)
    out = Image.new("RGBA", CANVAS)
    offset = (CENTER_X - new_size[0] // 2, BASELINE_Y - new_size[1])
    out.alpha_composite(resized, offset)
    info = {"scale_factor": round(scale, 4),
            "placed_height": new_size[1], "placed_width": new_size[0],
            "offset": list(offset), "source_bbox": list(box)}
    return out, info


def apply_standard(image, joints, extra):
    """place_standard for the artwork plus the matching joint transform.

    Joint x positions follow the artwork exactly (anatomy preserved);
    joint y positions are blended TEMPLATE_BLEND of the way toward the
    template skeleton fractions, so proportions match across cast
    members without erasing each character's own build.
    Returns (image, joints, extra, info)."""
    box = image.getchannel("A").getbbox()
    if box is None:
        raise ValueError("standard rig: image has no visible pixels")
    left, top, right, bottom = box
    height = bottom - top
    scale = TARGET_HEIGHT / height
    if (right - left) * scale > CANVAS[0]:
        scale = CANVAS[0] / (right - left)
    placed_height = round(height * scale)
    top_std = BASELINE_Y - placed_height
    cx = (left + right) / 2

    def affine(x, y):
        return (CENTER_X + (x - cx) * scale, top_std + (y - top) * scale)

    new_joints = {}
    for name, (x, y) in joints.items():
        nx, ny = affine(x, y)
        frac = TEMPLATE_FRACTIONS.get(name)
        if frac is not None:
            template_y = top_std + frac * placed_height
            ny = ny * (1 - TEMPLATE_BLEND) + template_y * TEMPLATE_BLEND
        new_joints[name] = (nx, ny)
    new_extra = {k: [(*affine(x, y), c) for x, y, c in points]
                 for k, points in extra.items()}
    placed, info = place_standard(image)
    info.update({"top": top_std, "placed_height": placed_height,
                 "template_blend": TEMPLATE_BLEND})
    return placed, new_joints, new_extra, info


def joint_fractions(joints):
    """Measured joint fractions of a finished rig, for reports/tests."""
    ys = [y for _, y in joints.values()]
    top, bottom = min(ys), max(ys)
    height = bottom - top or 1
    return {k: round((y - top) / height, 3) for k, (x, y) in joints.items()}
