"""Standard trigger/key-press set for universal puppet exports.

Native authoring, copied from the existing B/N blink encoding
(jet_rig.blink_collection / blink_binding): TriggerGroup/Trigger objects
in the root puppet's _oTriggerCollection, and _tTriggers entries on
SkinBinding/PuppetBinding objects. Variant artwork layers are added to
the PSD (hidden, like blink/viseme layers) with cloned SkinBindings, so
Character Animator shows/hides them per trigger-group semantics
(default trigger visible, hide-others within the group).

Artwork honesty: pose variants are the character's own segmented arm/leg
layers rotated about the shoulder/hip; expression/head-direction layers
are drawn/transformed placeholders from the resting face; mic/pint/phone
props are simple drawn placeholders. Replace the PSD layers with real
artwork for final quality -- the trigger wiring stays.

Key map (front puppet; 1-7 reserved for Head Direction, B/N eyes):
  1 Frontal 2 Quarter Left 3 Quarter Right 4 Profile Left
  5 Profile Right 6 Head Up 7 Head Down
  Q Wave  A Point Left  D Point Right  T Thumbs Up
  G Angry H Happy    O Shocked     K Sarcastic
  M Hold Mic  U Hold Pint  P Hold Phone  S Sit
  B Blink (closed)  N Open eyes  V Reset pose/expression
Side-profile puppets keep B/N blink and walk with Left/Right arrows
(native Adobe Walk behaviour, arrow-key start).
"""
import io
import math
import re
import struct
import uuid
import zipfile

from PIL import Image, ImageDraw

import fit_layers
import native_walk
import rig_geometry as rg
import walk_upgrade

# (group id slug, ui name, default trigger slug,
#  [(trigger slug, ui name, key), ...])
GROUPS = [
    ("Neo Eyes", "Neo Eyes", "Open", [
        ("Open", "Open eyes", "N"),
        ("Blink", "Closed eyes", "B"),
    ]),
    ("Head Direction", "Head Direction", "Frontal", [
        ("Frontal", "Frontal", "1"),
        ("Quarter Left", "Quarter Left", "2"),
        ("Quarter Right", "Quarter Right", "3"),
        ("Profile Left", "Profile Left", "4"),
        ("Profile Right", "Profile Right", "5"),
        ("Up", "Head Up", "6"),
        ("Down", "Head Down", "7"),
    ]),
    ("Left Arm", "Left Arm", "Rest", [
        ("Rest", "Rest", "V"),
        ("Wave", "Wave", "Q"),
        ("Point Right", "Point Right", "D"),
        ("Thumbs Up", "Thumbs Up", "T"),
        ("Hold Mic", "Hold Mic", "M"),
        ("Hold Pint", "Hold Pint", "U"),
        ("Hold Phone", "Hold Phone", "P"),
    ]),
    ("Right Arm", "Right Arm", "Rest", [
        ("Rest", "Rest", "V"),
        ("Point Left", "Point Left", "A"),
    ]),
    ("Expression", "Expression", "Neutral", [
        ("Neutral", "Neutral", "V"),
        ("Angry", "Angry", "G"),
        ("Happy", "Happy", "H"),
        ("Shocked", "Shocked", "O"),
        ("Sarcastic", "Sarcastic", "K"),
    ]),
    ("Legs", "Legs", "Stand", [
        ("Stand", "Stand", "V"),
        ("Sit", "Sit", "S"),
    ]),
]

KEYMAP = [
    {"key": "1", "action": "Head: Frontal (default)", "view": "front"},
    {"key": "2", "action": "Head: Quarter Left", "view": "front"},
    {"key": "3", "action": "Head: Quarter Right", "view": "front"},
    {"key": "4", "action": "Head: Profile Left", "view": "front"},
    {"key": "5", "action": "Head: Profile Right", "view": "front"},
    {"key": "6", "action": "Head: Up", "view": "front"},
    {"key": "7", "action": "Head: Down", "view": "front"},
    {"key": "Q", "action": "Wave", "view": "front"},
    {"key": "A", "action": "Point Left", "view": "front"},
    {"key": "D", "action": "Point Right", "view": "front"},
    {"key": "T", "action": "Thumbs Up", "view": "front"},
    {"key": "G", "action": "Angry expression", "view": "front"},
    {"key": "H", "action": "Happy expression (+ Smile mouth)", "view": "front"},
    {"key": "O", "action": "Shocked expression", "view": "front"},
    {"key": "K", "action": "Sarcastic expression", "view": "front"},
    {"key": "M", "action": "Hold Mic", "view": "front"},
    {"key": "U", "action": "Hold Pint", "view": "front"},
    {"key": "P", "action": "Hold Phone", "view": "front"},
    {"key": "S", "action": "Sit", "view": "front"},
    {"key": "B", "action": "Blink (closed eyes)", "view": "front+side"},
    {"key": "N", "action": "Open eyes", "view": "front+side"},
    {"key": "V", "action": "Reset arms/expression/legs to rest", "view": "front"},
    {"key": "Left/Right arrows", "action": "Walk left/right (native Walk behaviour)",
     "view": "side-left/side-right"},
]

BINDING_RE = re.compile(
    r"(?ms)^\t{3}\{\n\t{4}id = \"(B\d+)\",\n\t{4}v = (\w+)\{\n.*?^\t{3}\},")
EMPTY_TRIGGERS = "\t\t\t\t\t_tTriggers = {\n\t\t\t\t\t},"


def group_id(index, slug):
    return "Tg%d-%s" % (index + 1, slug)


def trigger_id(index, slug):
    return "Tr%d-%s" % (index + 1, slug)


def trigger_ref(group_slug, trigger_slug):
    for gi, (gslug, _name, _default, triggers) in enumerate(GROUPS):
        if gslug != group_slug:
            continue
        for ti, (tslug, _tname, _key) in enumerate(triggers):
            if tslug == trigger_slug:
                return group_id(gi, gslug) + "/" + trigger_id(ti, tslug)
    raise ValueError("Unknown trigger %s/%s" % (group_slug, trigger_slug))


def trigger_collection():
    """Full _oTriggerCollection text, byte-layout copied from the
    existing blink collection in jet_rig.blink_collection."""
    groups = ""
    for gi, (gslug, gname, default, triggers) in enumerate(GROUPS):
        entries = ""
        for ti, (tslug, tname, key) in enumerate(triggers):
            entries += (
                "\t" * 8 + "{\n"
                + "\t" * 9 + 'id = "%s",\n' % trigger_id(ti, tslug)
                + "\t" * 9 + "v = Trigger{\n"
                + "\t" * 10 + "_nMidiChannel = false,\n"
                + "\t" * 10 + "_nMidiNote = false,\n"
                + "\t" * 10 + '_sTriggerGuid = "%s",\n' % uuid.uuid4()
                + "\t" * 10 + '_sUiName = "%s",\n' % tname
                + "\t" * 10 + '_triggerKey = "%s",\n' % key
                + "\t" * 10 + "_triggerLatch = 2,\n"
                + "\t" * 9 + "},\n"
                + "\t" * 8 + "},\n")
        default_index = [t[0] for t in triggers].index(default)
        groups += (
            "\t" * 4 + "{\n"
            + "\t" * 5 + 'id = "%s",\n' % group_id(gi, gslug)
            + "\t" * 5 + "v = TriggerGroup{\n"
            + "\t" * 6 + "_bAllowMultipleLatches = false,\n"
            + "\t" * 6 + '_defaultTriggerID = "%s",\n'
            % trigger_id(default_index, default)
            + "\t" * 6 + "_idaTriggers = IDArray_001{\n"
            + "\t" * 7 + "_aIDArray = {\n"
            + entries
            + "\t" * 7 + "},\n"
            + "\t" * 7 + "_lastID = %d,\n" % len(triggers)
            + "\t" * 7 + '_sPrefix = "Tr",\n'
            + "\t" * 6 + "},\n"
            + "\t" * 6 + '_priority = "MostRecent",\n'
            + "\t" * 6 + '_sUiName = "%s",\n' % gname
            + "\t" * 5 + "},\n"
            + "\t" * 4 + "},\n")
    return (
        "\t_oTriggerCollection = TriggerCollection{\n"
        "\t\t_idaTriggerGroups = IDArray_001{\n"
        "\t\t\t_aIDArray = {\n"
        + groups
        + "\t\t\t},\n"
        "\t\t\t_lastID = %d,\n" % len(GROUPS)
        + "\t\t\t_sPrefix = \"Tg\",\n"
        "\t\t},\n"
        "\t},")


def _set_binding_trigger(chunk, ref):
    if chunk.count(EMPTY_TRIGGERS) != 1:
        raise ValueError("Binding already has triggers; manual review")
    return chunk.replace(
        EMPTY_TRIGGERS,
        "\t\t\t\t\t_tTriggers = {\n"
        "\t\t\t\t\t\t[\"%s\"] = true,\n"
        "\t\t\t\t\t}," % ref, 1)


def _binding_ppath(chunk):
    m = re.search(r'_ppath = PPath\{\s*p = "([^"]+)"', chunk)
    return m[1] if m else None


def _clone_binding(chunk, new_id, ppath, bounds, ref, strip_tags=False):
    """Clone a SkinBinding for a new layer. Position = -layer centre,
    matching every existing skin binding in the master template."""
    out = re.sub(r'id = "B\d+"', 'id = "%s"' % new_id, chunk, count=1)
    out = re.sub(r'(p = ")[^"]+(")', r"\g<1>" + ppath + r"\g<2>", out, count=1)
    cx, cy = rg.center(bounds)
    out = rg.POSITION.sub(
        lambda m: m[1] + m[2] + rg.fmt(-cx) + ",\n" + m[2] + rg.fmt(-cy) + ",",
        out)
    if strip_tags:
        out = re.sub(r'(?m)^\t+\["Adobe\.[^"]+"\] = false,\n', "", out)
    # Clone source may already carry a default-trigger binding.
    out = re.sub(r"(?ms)^\t{5}_tTriggers = \{.*?^\t{5}\},",
                 EMPTY_TRIGGERS, out, count=1)
    return _set_binding_trigger(out, ref)


def _add_bindings(text, additions):
    """additions: [(clone_source_ppath_suffix, new_ppath, bounds, ref,
    strip_tags)] appended to this puppet's _idaBindings."""
    matches = list(BINDING_RE.finditer(text))
    if not matches:
        raise ValueError("No bindings to clone")
    by_suffix = {}
    for m in matches:
        pp = _binding_ppath(m[0])
        if pp:
            by_suffix[pp.rsplit("/", 1)[-1]] = m[0]
    last = max(int(m[1][1:]) for m in matches)
    chunks = []
    for suffix, ppath, bounds, ref, strip_tags in additions:
        if suffix not in by_suffix:
            raise ValueError("Clone source binding missing: " + suffix)
        last += 1
        chunks.append(_clone_binding(by_suffix[suffix], "B%d" % last,
                                     ppath, bounds, ref, strip_tags))
    insert_at = matches[-1].end()
    text = text[:insert_at] + "\n" + "\n".join(chunks) + text[insert_at:]
    # Bump _idaBindings _lastID (the one right after _idaBindings).
    pattern = re.compile(r"(\t_idaBindings = IDArray_001\{.*?\t\t_lastID = )\d+",
                         re.S)
    text, n = pattern.subn(lambda m: m[1] + str(last), text, count=1)
    if n != 1:
        raise ValueError("Bindings _lastID not found")
    return text


def _bind_existing(text, assignments):
    """assignments: {ppath_suffix: trigger_ref} on existing bindings."""
    def update(m):
        pp = _binding_ppath(m[0])
        suffix = pp.rsplit("/", 1)[-1] if pp else None
        if suffix in assignments:
            return _set_binding_trigger(m[0], assignments[suffix])
        return m[0]
    out = BINDING_RE.sub(update, text)
    return out


# ---------- artwork variants (placeholder, from the character's layers) --

def _full_layer(records, name, size):
    rec = records[name]
    t, l, b, r = rec["bounds"]
    out = Image.new("RGBA", size)
    out.alpha_composite(fit_layers.rgba(rec), (l, t))
    return out


def _rotate_to(image, pivot, current_point, target_degrees):
    """Rotate whole layer about pivot so pivot->current_point ends up
    pointing at target_degrees (screen coords, 0=right, 90=down)."""
    current = math.degrees(math.atan2(current_point[1] - pivot[1],
                                      current_point[0] - pivot[0]))
    # PIL rotate() is counter-clockwise; screen angles grow clockwise.
    return image.rotate(current - target_degrees, center=pivot,
                        resample=Image.Resampling.BICUBIC)


def _rotated_point(pivot, point, current_degrees, target_degrees):
    dist = math.dist(pivot, point)
    rad = math.radians(target_degrees)
    return (pivot[0] + dist * math.cos(rad), pivot[1] + dist * math.sin(rad))


def _skin_tone(face, joints):
    eye_dist = max(40.0, math.dist(joints["left_eye"], joints["right_eye"]))
    samples = []
    for fx in (-0.55, -0.35, 0.35, 0.55):
        for fy in (0.55, 0.8, 1.05):
            x = int(joints["nose"][0] + eye_dist * fx)
            y = int(joints["nose"][1] + eye_dist * fy)
            if 0 <= x < face.width and 0 <= y < face.height:
                px = face.getpixel((x, y))
                if px[3] > 200:
                    samples.append(px)
    if samples:
        samples.sort(key=lambda p: sum(p[:3]))
        return samples[len(samples) // 2]
    return (232, 190, 160, 255)


def _expression(kind, size, joints, skin):
    """Drawn brow/mouth overlay. Placeholder artwork."""
    out = Image.new("RGBA", size)
    d = ImageDraw.Draw(out)
    le, re_ = joints["left_eye"], joints["right_eye"]
    eye_dist = max(40.0, math.dist(le, re_))
    mouth = (joints["nose"][0],
             joints["nose"][1] + (joints["neck"][1] - joints["nose"][1]) * 0.25)
    brow_w = max(8, int(eye_dist * 0.13))
    dark = (45, 32, 28, 255)
    mw, mh = eye_dist * 0.85, eye_dist * 0.42

    def brow(eye, dy, tilt):
        y = eye[1] - eye_dist * 0.42 + dy
        d.line([(eye[0] - eye_dist * 0.34, y + tilt),
                (eye[0] + eye_dist * 0.34, y - tilt)],
               fill=dark, width=brow_w)

    def mouth_patch():
        d.ellipse((mouth[0] - mw, mouth[1] - mh, mouth[0] + mw,
                   mouth[1] + mh), fill=skin)

    if kind == "Angry":
        brow(le, 0, -eye_dist * 0.16)
        brow(re_, 0, eye_dist * 0.16)
        mouth_patch()
        d.arc((mouth[0] - mw * 0.7, mouth[1] - mh * 0.2,
               mouth[0] + mw * 0.7, mouth[1] + mh * 1.5),
              start=200, end=340, fill=dark, width=brow_w)
    elif kind == "Happy":
        brow(le, -eye_dist * 0.14, eye_dist * 0.05)
        brow(re_, -eye_dist * 0.14, -eye_dist * 0.05)
        for eye in (le, re_):
            cx, cy = eye[0], eye[1] + eye_dist * 0.55
            r = eye_dist * 0.30
            d.ellipse((cx - r, cy - r * 0.6, cx + r, cy + r * 0.6),
                      fill=(240, 130, 130, 110))
    elif kind == "Shocked":
        brow(le, -eye_dist * 0.30, 0)
        brow(re_, -eye_dist * 0.30, 0)
        for eye in (le, re_):
            r = eye_dist * 0.30
            d.ellipse((eye[0] - r, eye[1] - r, eye[0] + r, eye[1] + r),
                      outline=dark, width=max(4, brow_w // 2))
        mouth_patch()
        d.ellipse((mouth[0] - mw * 0.42, mouth[1] - mh * 0.95,
                   mouth[0] + mw * 0.42, mouth[1] + mh * 0.95),
                  fill=(70, 30, 30, 255), outline=dark, width=brow_w // 2)
    elif kind == "Sarcastic":
        brow(le, -eye_dist * 0.26, eye_dist * 0.10)
        brow(re_, eye_dist * 0.02, 0)
        mouth_patch()
        d.line([(mouth[0] - mw * 0.65, mouth[1] + mh * 0.25),
                (mouth[0] + mw * 0.35, mouth[1] + mh * 0.05),
                (mouth[0] + mw * 0.75, mouth[1] - mh * 0.45)],
               fill=dark, width=brow_w, joint="curve")
    return out


def _smile(size, joints, skin):
    out = Image.new("RGBA", size)
    d = ImageDraw.Draw(out)
    eye_dist = max(40.0, math.dist(joints["left_eye"], joints["right_eye"]))
    mouth = (joints["nose"][0],
             joints["nose"][1] + (joints["neck"][1] - joints["nose"][1]) * 0.25)
    mw, mh = eye_dist * 0.85, eye_dist * 0.42
    d.ellipse((mouth[0] - mw, mouth[1] - mh, mouth[0] + mw, mouth[1] + mh),
              fill=skin)
    d.arc((mouth[0] - mw * 0.75, mouth[1] - mh * 1.1,
           mouth[0] + mw * 0.75, mouth[1] + mh * 0.9),
          start=15, end=165, fill=(45, 32, 28, 255),
          width=max(6, int(eye_dist * 0.10)))
    return out


def _prop(kind, hand, unit):
    """Simple drawn prop centred on the hand. Placeholder artwork."""
    size = int(unit * 3.2)
    out = Image.new("RGBA", (size, size))
    d = ImageDraw.Draw(out)
    cx = cy = size // 2
    u = unit
    if kind == "mic":
        d.rounded_rectangle((cx - u * 0.16, cy - u * 0.1, cx + u * 0.16,
                             cy + u * 1.25), radius=u * 0.14,
                            fill=(35, 35, 40, 255))
        d.ellipse((cx - u * 0.52, cy - u * 1.25, cx + u * 0.52,
                   cy - u * 0.15), fill=(70, 70, 80, 255),
                  outline=(180, 180, 190, 255), width=max(3, int(u * 0.06)))
        for i in range(-2, 3):
            d.line([(cx - u * 0.45, cy - u * 0.7 + i * u * 0.18),
                    (cx + u * 0.45, cy - u * 0.7 + i * u * 0.18)],
                   fill=(150, 150, 160, 255), width=max(2, int(u * 0.04)))
    elif kind == "pint":
        d.polygon([(cx - u * 0.55, cy - u * 1.0), (cx + u * 0.55, cy - u * 1.0),
                   (cx + u * 0.42, cy + u * 1.1), (cx - u * 0.42, cy + u * 1.1)],
                  fill=(225, 150, 35, 235), outline=(240, 240, 230, 255))
        d.ellipse((cx - u * 0.58, cy - u * 1.28, cx + u * 0.58,
                   cy - u * 0.82), fill=(250, 246, 235, 255))
        d.rectangle((cx - u * 0.55, cy - u * 1.02, cx + u * 0.55,
                     cy - u * 0.72), fill=(250, 246, 235, 255))
    elif kind == "phone":
        d.rounded_rectangle((cx - u * 0.48, cy - u * 1.15, cx + u * 0.48,
                             cy + u * 0.95), radius=u * 0.16,
                            fill=(25, 25, 30, 255))
        d.rounded_rectangle((cx - u * 0.38, cy - u * 0.95, cx + u * 0.38,
                             cy + u * 0.68), radius=u * 0.08,
                            fill=(120, 190, 235, 255))
    layer = Image.new("RGBA", (size, size))
    layer.alpha_composite(out)
    return layer, (int(hand[0] - cx), int(hand[1] - cy))


def _head_variant(head, joints, kind):
    """Transformed copy of the resting head. Placeholder artwork."""
    nose = joints["nose"]
    if kind in ("Quarter Left", "Profile Left"):
        scale_x = 0.85 if kind.startswith("Quarter") else 0.65
        shift = -abs(joints["left_eye"][0] - joints["right_eye"][0]) * 0.35
    elif kind in ("Quarter Right", "Profile Right"):
        scale_x = 0.85 if kind.startswith("Quarter") else 0.65
        shift = abs(joints["left_eye"][0] - joints["right_eye"][0]) * 0.35
    else:
        scale_x, shift = 1.0, 0.0
    w, h = head.size
    squeezed = head.resize((max(2, int(w * scale_x)), h),
                           Image.Resampling.LANCZOS)
    out = Image.new("RGBA", head.size)
    x = int(nose[0] - nose[0] * scale_x + shift)
    y = 0
    if kind == "Up":
        y = -int((joints["neck"][1] - joints["nose"][1]) * 0.10)
    elif kind == "Down":
        y = int((joints["neck"][1] - joints["nose"][1]) * 0.14)
    out.alpha_composite(squeezed, (x, y))
    return out


def variant_layers(psd, joints):
    """{layer_name: (full-canvas image, insert_before_record_name,
    owner_suffix, group, trigger)} for the front view."""
    header, _prefix, _count, records, _tail, _comp = fit_layers.parse(psd)
    height, width = struct.unpack(">II", header[14:22])
    size = (width, height)
    recs = fit_layers.pixel_layers(records)
    j = joints
    left_arm = _full_layer(recs, "left arm", size)
    right_arm = _full_layer(recs, "right arm", size)
    face = _full_layer(recs, "face background", size)
    head = face.copy()
    head.alpha_composite(_full_layer(recs, "neutral", size))
    skin = _skin_tone(face, j)
    unit = max(30.0, math.dist(j["left_eye"], j["right_eye"]) * 1.7)
    layers = {}

    def arm_variant(name, arm, side, target, trigger, prop=None, thumb=False):
        pivot, wrist = j[side + "_shoulder"], j[side + "_wrist"]
        current = math.degrees(math.atan2(wrist[1] - pivot[1],
                                          wrist[0] - pivot[0]))
        img = _rotate_to(arm, pivot, wrist, target)
        hand = _rotated_point(pivot, wrist, current, target)
        if thumb:
            d = ImageDraw.Draw(img)
            r = unit * 0.42
            d.ellipse((hand[0] - r, hand[1] - r, hand[0] + r, hand[1] + r),
                      fill=skin)
            d.rounded_rectangle(
                (hand[0] - unit * 0.16, hand[1] - unit * 1.25,
                 hand[0] + unit * 0.20, hand[1] - unit * 0.25),
                radius=unit * 0.16, fill=skin)
        if prop:
            prop_img, at = _prop(prop, hand, unit)
            img.alpha_composite(prop_img, at)
        group = "Left Arm" if side == "left" else "Right Arm"
        layers[name] = (img, "Torso", "Body", group, trigger)

    arm_variant("Wave Arm", left_arm, "left", -58, "Wave")
    arm_variant("Point Right Arm", left_arm, "left", -8, "Point Right")
    arm_variant("Point Left Arm", right_arm, "right", 168, "Point Left")
    arm_variant("Thumbs Up Arm", left_arm, "left", -52, "Thumbs Up",
                thumb=True)
    arm_variant("Mic Arm", left_arm, "left", 18, "Hold Mic", prop="mic")
    arm_variant("Pint Arm", left_arm, "left", 18, "Hold Pint", prop="pint")
    arm_variant("Phone Arm", left_arm, "left", 18, "Hold Phone", prop="phone")

    sit = Image.new("RGBA", size)
    for side, target in (("left", 58), ("right", 122)):
        leg = _full_layer(recs, side + " leg", size)
        sit.alpha_composite(
            _rotate_to(leg, j[side + "_hip"], j[side + "_ankle"], target))
    dropped = Image.new("RGBA", size)
    dropped.alpha_composite(sit, (0, int(size[1] * 0.045)))
    layers["Sit Legs"] = (dropped, "+Right Arm", "Body", "Legs", "Sit")

    for kind in ("Angry", "Happy", "Shocked", "Sarcastic"):
        layers[kind + " Expression"] = (
            _expression(kind, size, j, skin), "+Head", "Head",
            "Expression", kind)
    for kind in ("Quarter Left", "Quarter Right", "Profile Left",
                 "Profile Right", "Up", "Down"):
        layers["Head " + kind] = (
            _head_variant(head, j, kind), "+Head", "Head",
            "Head Direction", kind)
    layers["Smile"] = (_smile(size, j, skin), None, "Mouth",
                       "Expression", "Happy")
    return layers


# ---------- PSD + rope authoring ------------------------------------------

def _new_record(template_rec, name, image):
    """Clone a pixel layer record with a new name/artwork, hidden like
    blink/viseme layers. image is full-canvas; stored trimmed."""
    box = image.getchannel("A").getbbox()
    if not box:
        raise ValueError("Variant layer is empty: " + name)
    left, top, right, bottom = box
    crop = image.crop(box)
    rec = dict(template_rec)
    rec["name"] = name
    rec["bounds"] = (top, left, bottom, right)
    rec["channels"] = list(template_rec["channels"])
    record = bytearray(template_rec["record"])
    struct.pack_into(">iiii", record, 0, top, left, bottom, right)
    # Hidden flag (blink/viseme convention): trigger shows the layer.
    flag_at = 18 + 6 * len(rec["channels"]) + 10
    record[flag_at] |= 2
    # Rebuild the name field: mask/blend-range lengths precede it.
    nch = len(rec["channels"])
    off = 18 + 6 * nch + 12
    extra_len = struct.unpack(">I", record[off:off + 4])[0]
    body = off + 4
    mask_len = struct.unpack(">I", record[body:body + 4])[0]
    blend_at = body + 4 + mask_len
    blend_len = struct.unpack(">I", record[blend_at:blend_at + 4])[0]
    name_at = blend_at + 4 + blend_len
    old_name_len = record[name_at]
    name_field = 1 + old_name_len + (-(1 + old_name_len)) % 4
    encoded = name.encode("macroman")
    new_field = bytes([len(encoded)]) + encoded
    new_field += b"\0" * ((-(len(new_field))) % 4)
    record = (record[:name_at] + new_field
              + record[name_at + name_field:])
    struct.pack_into(">I", record, off,
                     extra_len - name_field + len(new_field))
    rec["record"] = bytes(record)
    rec["pixels"] = {cid: b"\0\0" + plane.tobytes()
                     for cid, plane in zip((0, 1, 2, -1), crop.split())}
    # Channel order in the record may differ; pixels keyed by channel id
    # must match RGBA planes: 0=R 1=G 2=B -1=A (fit_layers.rgba).
    return rec


def add_layers_to_psd(psd, layers):
    header, _p, _c, records, _t, _comp = fit_layers.parse(psd)
    templates = fit_layers.pixel_layers(records)
    out = list(records)
    bounds = {}
    for name, (image, before, _owner, _group, _trigger) in layers.items():
        template = templates["face background"]
        rec = _new_record(template, name, image)
        bounds[name] = rec["bounds"]
        if before is None:  # Smile: inside Mouth, after Neutral
            idx = next(i for i, r in enumerate(out)
                       if r["name"] == "Neutral") + 1
        else:
            idx = next(i for i, r in enumerate(out) if r["name"] == before)
        out.insert(idx, rec)
    canvas = fit_layers.neutral_canvas(psd, out)
    composite = b"\0\0" + b"".join(p.tobytes() for p in canvas.split()[:4])
    return fit_layers.rebuild(psd, out, composite), bounds


# ---------- Skin layer tree sync / validation ---------------------------
# Character Animator resolves every SkinBinding ppath through the Skin
# object's _tLayers_v10 tree, NOT by scanning the PSD.  Variant layers
# added to the PSD + bindings but missing from that tree make Ch fail
# import with "couldn't find required item at project path .../Wave Arm"
# (Christian, Bootneck combined, 2026-12-31).  Keep the tree in sync
# with the PSD and validate it on every export.

def _brace_span(text, open_at):
    """(start, end) of the {...} block whose '{' is at open_at."""
    depth = 0
    i = open_at
    while i < len(text):
        ch = text[i]
        if ch == '"':
            i += 1
            while i < len(text) and text[i] != '"':
                i += 2 if text[i] == "\\" else 1
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return open_at, i + 1
        i += 1
    raise ValueError("Unbalanced braces in Skin object")


def _skin_entry(text):
    def first(pattern, default=None):
        m = re.search(pattern, text)
        return m.group(1) if m else default
    node = {
        "name": first(r'name = "([^"]*)"'),
        "blendMode": first(r'blendMode = "([^"]*)"', ""),
        "bounds": tuple(float(first(r"%s = ([-\d.]+)," % k, "0"))
                        for k in ("top", "left", "height", "width")),
        "sId": first(r'sId = "([^"]*)"', "0"),
        "opacity": first(r"opacity = ([-\d.]+),", "1"),
        "oversampleValue": first(r"oversampleValue = ([-\d.]+),", "1"),
        "bIsAIArtGroup": first(r"bIsAIArtGroup = (\w+),", "false"),
        "bIsClipped": first(r"bIsClipped = (\w+),", "false"),
        "bIsSyntheticLayerList": first(
            r"bIsSyntheticLayerList = (\w+),", "false"),
        "guideLayer": first(r"guideLayer = (\w+),", "false"),
        "sPixelHash": first(r"sPixelHash = (\w+),", "false"),
        # Own visible flag is the last one in the entry (after children).
        "visible": re.findall(r"visible = (\w+),", text)[-1] == "true",
        "children": [],
    }
    if node["name"] is None:
        raise ValueError("Skin layer entry without a name")
    top, left, height, width = node["bounds"]
    node["bounds"] = (top, left, top + height, left + width)
    m = re.search(r"subLayers = \{", text)
    if m:
        _s, e = _brace_span(text, m.end() - 1)
        node["children"] = _skin_entries(text[m.end():e - 1])
    return node


def _skin_entries(segment):
    entries = []
    pos = 0
    while True:
        m = re.search(r"(?m)^\t+\{\n", segment[pos:])
        if not m:
            return entries
        start = pos + m.end() - 2
        _s, end = _brace_span(segment, start)
        entries.append(_skin_entry(segment[start:end]))
        pos = end


def parse_skin_tree(skin):
    marker = "\t_tLayers_v10 = {\n"
    at = skin.index(marker)
    _s, end = _brace_span(skin, at + len(marker) - 2)
    return _skin_entries(skin[at + len(marker):end - 1])


def _render_skin_entry(node, depth, index_path):
    ind = "\t" * (depth * 2)
    f = ind + "\t"
    top, left, bottom, right = node["bounds"]
    out = [ind + "{\n",
           f + "aIndexPath = {\n"]
    out += [f + "\t%d,\n" % n for n in index_path]
    out += [
        f + "},\n",
        f + "bIsAIArtGroup = %s,\n" % node["bIsAIArtGroup"],
        f + "bIsClipped = %s,\n" % node["bIsClipped"],
        f + "bIsSyntheticLayerList = %s,\n" % node["bIsSyntheticLayerList"],
        f + 'blendMode = "%s",\n' % node["blendMode"],
        f + "bounds = {\n",
        f + "\theight = %s,\n" % rg.fmt(bottom - top),
        f + "\tleft = %s,\n" % rg.fmt(left),
        f + "\ttop = %s,\n" % rg.fmt(top),
        f + "\twidth = %s,\n" % rg.fmt(right - left),
        f + "},\n",
        f + "guideLayer = %s,\n" % node["guideLayer"],
        f + 'name = "%s",\n' % node["name"],
        f + "opacity = %s,\n" % node["opacity"],
        f + "oversampleValue = %s,\n" % node["oversampleValue"],
        f + 'sId = "%s",\n' % node["sId"],
        f + "sPixelHash = %s,\n" % node["sPixelHash"],
        f + "subLayers = {\n",
    ]
    for i, child in enumerate(node["children"], start=1):
        out.append(_render_skin_entry(child, depth + 1, index_path + [i]))
    out += [
        f + "},\n",
        f + "tSerializedGuides = {\n",
        f + "},\n",
        f + "visible = %s,\n" % ("true" if node["visible"] else "false"),
        ind + "},\n",
    ]
    return "".join(out)


def _psd_tree(psd):
    records = fit_layers.parse(psd)[3]
    root, stack = [], []
    current = root
    for rec in reversed(records):
        if rec["name"] == "</Layer group>":
            if not stack:
                raise ValueError("PSD layer group stack underflow")
            current = stack.pop()
            continue
        top, left, bottom, right = rec["bounds"]
        flag = rec["record"][18 + 6 * len(rec["channels"]) + 10]
        node = {"name": rec["name"], "bounds": rec["bounds"],
                "visible": not bool(flag & 2), "children": [],
                "group": bottom <= top or right <= left}
        current.append(node)
        if node["group"]:
            stack.append(current)
            current = node["children"]
    if stack:
        raise ValueError("PSD layer group stack not closed")

    def union(node):
        if node["children"]:
            boxes = [union(c) for c in node["children"]]
            node["bounds"] = (min(b[0] for b in boxes),
                              min(b[1] for b in boxes),
                              max(b[2] for b in boxes),
                              max(b[3] for b in boxes))
        return node["bounds"]
    for node in root:
        union(node)
    return root


def _tree_paths(nodes, prefix=""):
    paths = set()
    for node in nodes:
        path = prefix + node["name"]
        paths.add(path)
        paths |= _tree_paths(node["children"], path + "/")
    return paths


def psd_layer_paths(psd):
    return _tree_paths(_psd_tree(psd))


def skin_layer_paths(skin):
    return _tree_paths(parse_skin_tree(skin))


def sync_skin_layers(skin, psd):
    """Insert every PSD layer missing from the Skin tree (trigger
    variants included), in PSD order, hidden as in the PSD."""
    skin_root = parse_skin_tree(skin)
    psd_root = _psd_tree(psd)
    used_ids = set()

    def collect(nodes):
        for node in nodes:
            used_ids.add(node["sId"])
            collect(node["children"])
    collect(skin_root)
    next_id = [max([int(i) for i in used_ids if i.isdigit()] or [0]) + 1]

    def merge(skin_children, psd_children):
        merged, taken = [], set()
        for pnode in psd_children:
            match = None
            for i, snode in enumerate(skin_children):
                if i not in taken and snode["name"] == pnode["name"]:
                    match, taken = snode, taken | {i}
                    break
            if match is None:
                match = {
                    "name": pnode["name"],
                    "blendMode": "passThrough" if pnode["group"] else "",
                    "bounds": pnode["bounds"],
                    "sId": str(next_id[0]),
                    "opacity": "1", "oversampleValue": "1",
                    "bIsAIArtGroup": "false", "bIsClipped": "false",
                    "bIsSyntheticLayerList": "false",
                    "guideLayer": "false", "sPixelHash": "false",
                    "visible": pnode["visible"], "children": [],
                }
                next_id[0] += 1
            match["children"] = merge(match["children"], pnode["children"])
            merged.append(match)
        merged += [s for i, s in enumerate(skin_children) if i not in taken]
        return merged

    merged = merge(skin_root, psd_root)
    marker = "\t_tLayers_v10 = {\n"
    at = skin.index(marker)
    _s, end = _brace_span(skin, at + len(marker) - 2)
    body = "".join(_render_skin_entry(node, 1, [i])
                   for i, node in enumerate(merged, start=1))
    # sAppVers lives inside _tLayers_v10 after the layer entries.
    vers = re.search(r"(?m)^\t\tsAppVers = [^\n]*\n",
                     skin[at + len(marker):end - 1])
    if vers:
        body += vers.group(0)
    return skin[:at + len(marker)] + body + skin[end - 1:]


def _latest_skin(rope):
    skins = [(digest, raw.decode())
             for _h, mode, kind, digest, raw, _c, _o
             in rg.read_frames(rope)
             if mode == 0 and kind == 3 and raw.startswith(b"Skin{\n")]
    if not skins:
        raise ValueError("No Skin object in rope")
    return skins[-1]


def _scrub_skin_alias(skin, gathered_psd):
    """Point the Skin alias at the gathered PSD inside the puppet,
    never at an external file on someone's desktop."""
    import json as _json
    # Match a working Ch-exported gathered-media alias exactly
    # (approved master / Maddy): ABSOLUTE fullpath ending
    # <Name>.tmp/Ch Media/Gathered Media/<Name>.psd, ascendcount_base=1
    # (.tmp.chproj up to the .tmp folder), ascendcount_target=3
    # (PSD up through Gathered Media + Ch Media to the .tmp folder),
    # platform/server keys present, compact JSON.  A relative
    # "Ch Media\\Gathered Media\\X.psd" fullpath makes Ch fail with
    # "Alias: Invalid ascend count '1'".
    stem = gathered_psd[:-4] if gathered_psd.lower().endswith(".psd") \
        else gathered_psd
    alias = {"ascendcount_base": 1, "ascendcount_target": 3,
             "fullpath": "C:\\%s.tmp\\Ch Media\\Gathered Media\\%s"
                         % (stem, gathered_psd),
             "platform": 1, "server_name": "",
             "server_volume_name": "", "target_is_folder": False}
    encoded = _json.dumps(alias, separators=(",", ":")).replace(
        "\\", "\\\\").replace('"', '\\"')
    # Lambda replacement: a plain string repl would let re.subn eat
    # half the backslashes, leaving \G (invalid JSON escape) in the
    # alias path -- Ch then fails with "Unexpected char: G".
    skin, n = re.subn(r'aliasJSON = "(?:[^"\\]|\\.)*"',
                      lambda _m: 'aliasJSON = "%s"' % encoded,
                      skin, count=1)
    if n != 1:
        raise ValueError("Skin aliasJSON not found")
    return skin.replace("_bAutoUpdateFromFilesystem = true",
                        "_bAutoUpdateFromFilesystem = false")


def validate_skin_bindings(puppet, psd=None):
    """Every SkinBinding must resolve in BOTH the embedded PSD and the
    Skin layer tree; artwork must be the gathered PSD, never an
    external file reference."""
    with zipfile.ZipFile(io.BytesIO(puppet)) as z:
        names = z.namelist()
        rope = z.read([n for n in names
                       if n.endswith("/projectdata.rope")][0])
        psd_names = [n for n in names if n.lower().endswith(".psd")]
        if len(psd_names) != 1:
            raise ValueError("Expected exactly one embedded PSD, got %r"
                             % psd_names)
        if psd is None:
            psd = z.read(psd_names[0])
        gathered = psd_names[0].rsplit("/", 1)[-1]
    _digest, skin = _latest_skin(rope)
    import json as _json
    for _h, _mode, _kind, _d, _raw, _c, _o in rg.read_frames(rope):
        if _mode == 0 and _kind == 3 and _raw.startswith(b"Skin{\n"):
            for _m in re.finditer(
                    r'aliasJSON = "((?:[^"\\]|\\.)*)"',
                    _raw.decode()):
                try:
                    _alias = _json.loads(
                        _json.loads('"' + _m.group(1) + '"'))
                except Exception as _e:
                    raise ValueError(
                        "Skin aliasJSON is not valid JSON "
                        "(Ch: Unexpected char): %s" % _e)
                _fp = _alias.get("fullpath", "")
                _parts = _fp.replace("/", "\\").split("\\")
                if (list(_alias) != ["ascendcount_base",
                                     "ascendcount_target", "fullpath",
                                     "platform", "server_name",
                                     "server_volume_name",
                                     "target_is_folder"]
                        or _alias.get("ascendcount_base") != 1
                        or _alias.get("ascendcount_target") != 3
                        or _alias.get("platform") != 1
                        or _alias.get("target_is_folder") is not False
                        or len(_parts) < 5
                        or not _parts[0].endswith(":")
                        or not _parts[-4].endswith(".tmp")
                        or _parts[-3:] != ["Ch Media", "Gathered Media",
                                           _parts[-1]]
                        or not _parts[-1].lower().endswith(".psd")):
                    raise ValueError(
                        "Skin alias does not match working gathered-"
                        "media alias (Ch: Invalid ascend count): %r"
                        % (_alias,))
    skin_paths, psd_paths = skin_layer_paths(skin), psd_layer_paths(psd)
    missing = sorted(psd_paths - skin_paths)
    if missing:
        raise ValueError(
            "PSD layers missing from Skin tree (Ch import would fail "
            "with 'couldn't find required item'): " + ", ".join(missing))
    extra = sorted(skin_paths - psd_paths)
    if extra:
        raise ValueError("Skin layers not in embedded PSD: "
                         + ", ".join(extra))
    # NB: a working gathered-media alias IS an absolute path
    # (C:\\<Name>.tmp\\Ch Media\\Gathered Media\\<Name>.psd);
    # the alias-shape check above already rejects any other target.
    puppets = dict(native_walk.active_puppets(rope))
    bad = []
    for path, text in puppets.items():
        for m in BINDING_RE.finditer(text):
            if m.group(2) != "SkinBinding":
                continue
            pp = _binding_ppath(m.group(0))
            if not pp or ".psd" not in pp:
                bad.append(pp)
                continue
            file_seg, _sep, rel = pp.partition(".psd")
            if file_seg.rsplit("/", 1)[-1] + ".psd" != gathered:
                bad.append(pp + " (not the gathered PSD)")
            elif rel.lstrip("/") and rel.lstrip("/") not in skin_paths:
                bad.append(pp)
    if bad:
        raise ValueError("Unresolved SkinBinding ppaths: %r" % bad)
    return {"skin_layers": len(skin_paths), "psd_layers": len(psd_paths),
            "gathered_psd": gathered}


def repair_puppet_skin(puppet, psd=None):
    """Sync an existing export's Skin tree to its embedded PSD."""
    with zipfile.ZipFile(io.BytesIO(puppet)) as z:
        names = z.namelist()
        rope_name = [n for n in names
                     if n.endswith("/projectdata.rope")][0]
        psd_name = [n for n in names if n.lower().endswith(".psd")][0]
        rope = z.read(rope_name)
        if psd is None:
            psd = z.read(psd_name)
        digest, skin = _latest_skin(rope)
        gathered = psd_name.rsplit("/", 1)[-1]
        replacements = {}
        for _h, _mode, _kind, _d, _raw, _c, _o in rg.read_frames(rope):
            if (_mode == 0 and _kind == 3
                    and _raw.startswith(b"Skin{\n")):
                _text = _raw.decode()
                _new = (_scrub_skin_alias(
                    sync_skin_layers(_text, psd), gathered)
                    if _d == digest
                    else _scrub_skin_alias(_text, gathered))
                if _new != _text:
                    replacements[_d] = _new.encode()
        if replacements:
            rope, mapping = walk_upgrade.rewrite(rope, replacements)
        else:
            mapping = {}
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as dest:
            dest.comment = z.comment
            for info in z.infolist():
                if info.filename == rope_name:
                    dest.writestr(info, rope)
                elif info.filename == psd_name:
                    dest.writestr(info, psd)
                elif ("/refs/" in info.filename and info.file_size == 41
                      and z.read(info).strip().decode(
                          "ascii", "ignore") in {k.hex() for k in mapping}):
                    old_sha = bytes.fromhex(
                        z.read(info).strip().decode("ascii"))
                    dest.writestr(info, mapping[old_sha].hex().encode()
                                  + b"\n")
                else:
                    dest.writestr(info, z.read(info))
        result = out.getvalue()
    validate_skin_bindings(result, psd)
    return result


def apply_triggers(puppet, psd, joints, report=lambda *a: None):
    """Front view: add variant layers + native trigger groups/bindings.
    Returns (puppet_bytes, psd_bytes, trigger_summary)."""
    layers = variant_layers(psd, joints)
    new_psd, bounds = add_layers_to_psd(psd, layers)
    with zipfile.ZipFile(io.BytesIO(puppet)) as source:
        psd_name = [n for n in source.namelist()
                    if n.lower().endswith(".psd")][0]
        rope_name = [n for n in source.namelist()
                     if n.endswith("/projectdata.rope")][0]
        rope = source.read(rope_name)
        old = dict(native_walk.active_puppets(rope))
        roots = [p for p, t in old.items()
                 if "_isRootInPuppetFile = true" in t]
        if len(roots) != 1:
            raise ValueError("Expected a unique native root")
        owners = {}
        for suffix in ("Head", "Body", "Mouth"):
            found = [p for p in old if p.endswith("/" + suffix)]
            if len(found) != 1:
                raise ValueError("Expected one " + suffix + " puppet")
            owners[suffix] = found[0]
        # PSD layer path prefix from the Face Background binding.
        face_pp = None
        for m in BINDING_RE.finditer(old[owners["Head"]]):
            pp = _binding_ppath(m[0])
            if pp and pp.endswith("/Face Background"):
                face_pp = pp
        if not face_pp:
            raise ValueError("Face Background binding not found")
        head_prefix = face_pp.rsplit("/", 1)[0]          # .../+Head
        body_prefix = head_prefix.rsplit("/", 1)[0] + "/Body"
        mouth_prefix = head_prefix + "/Mouth"
        prefixes = {"Head": head_prefix, "Body": body_prefix,
                    "Mouth": mouth_prefix}
        clone_source = {"Head": "Face Background", "Body": "Body",
                        "Mouth": "Neutral"}
        updated = {}
        # Root: full trigger collection (replaces blink-only collection,
        # keeping Tg1-Neo Eyes / Tr1-Open / Tr2-Blink ids identical).
        root_text = old[roots[0]]
        pattern = re.compile(
            r"(?ms)^\t_oTriggerCollection = TriggerCollection\{.*?^\t\},")
        root_text, n = pattern.subn(lambda m: trigger_collection(),
                                    root_text, count=1)
        if n != 1:
            raise ValueError("Root trigger collection not found")
        updated[roots[0]] = root_text
        # Existing parts bound to their group's default trigger.
        defaults = {
            "Body": {"Left Arm": trigger_ref("Left Arm", "Rest"),
                     "Right Arm": trigger_ref("Right Arm", "Rest"),
                     "Left Leg": trigger_ref("Legs", "Stand"),
                     "Right Leg": trigger_ref("Legs", "Stand")},
            "Head": {"Face Background": trigger_ref("Head Direction",
                                                    "Frontal"),
                     "Right Eye": trigger_ref("Head Direction", "Frontal"),
                     "Left Eye": trigger_ref("Head Direction", "Frontal"),
                     "Mouth": trigger_ref("Head Direction", "Frontal")},
        }
        for suffix in ("Head", "Body", "Mouth"):
            text = old[owners[suffix]]
            if suffix in defaults:
                text = _bind_existing(text, defaults[suffix])
            additions = []
            for name, (_img, _before, owner, group, trigger) in layers.items():
                if owner != suffix:
                    continue
                additions.append((
                    clone_source[suffix],
                    prefixes[suffix] + "/" + name,
                    bounds[name],
                    trigger_ref(group, trigger),
                    suffix == "Mouth"))
            if additions:
                text = _add_bindings(text, additions)
            updated[owners[suffix]] = text
        changes = {rg.object_id(3, old[p].encode()): t.encode()
                   for p, t in updated.items()}
        # Variant layers must exist in the Skin tree too, or Ch cannot
        # resolve their SkinBindings at import (Wave Arm error).
        skin_digest, skin_text = _latest_skin(rope)
        changes[skin_digest] = _scrub_skin_alias(
            sync_skin_layers(skin_text, new_psd),
            psd_name.rsplit("/", 1)[-1]).encode()
        new_rope, mapping = walk_upgrade.rewrite(rope, changes)
        # Swap in the trigger PSD, preserving every other archive entry.
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as dest:
            dest.comment = source.comment
            for info in source.infolist():
                if info.filename == psd_name:
                    dest.writestr(info, new_psd)
                elif info.filename == rope_name:
                    dest.writestr(info, new_rope)
                elif ("/refs/" in info.filename and info.file_size == 41
                      and source.read(info).strip().decode(
                          "ascii", "ignore") in
                      {k.hex() for k in mapping}):
                    old_sha = bytes.fromhex(
                        source.read(info).strip().decode("ascii"))
                    dest.writestr(info, mapping[old_sha].hex().encode()
                                  + b"\n")
                else:
                    dest.writestr(info, source.read(info))
        result = out.getvalue()
    summary = verify_triggers(result)
    report("[universal] triggers authored:",
           ", ".join("%s=%s" % (t["key"], t["name"])
                     for g in summary["groups"] for t in g["triggers"]
                     if t["key"]))
    return result, new_psd, summary


def verify_triggers(puppet):
    """Re-parse the finished puppet; every trigger must resolve and
    every non-default pose/expression/head trigger must have a target."""
    with zipfile.ZipFile(io.BytesIO(puppet)) as z:
        rope = [n for n in z.namelist()
                if n.endswith("/projectdata.rope")][0]
        puppets = native_walk.active_puppets(z.read(rope))
    validate_skin_bindings(puppet)
    structure = native_walk.authored_structure(puppets)
    if structure["unresolved_trigger_references"]:
        raise ValueError("Unresolved trigger references: "
                         + ", ".join(structure["unresolved_trigger_references"]))
    groups = []
    for group in structure["trigger_groups"]:
        groups.append({
            "name": group["name"], "default": group["default"],
            "triggers": [{"name": t["name"], "key": t["key"],
                          "targets": [x["layer"].rsplit("/", 1)[-1]
                                      for x in t["targets"]]}
                         for t in group["triggers"]]})
    return {"groups": groups, "keymap": KEYMAP}
