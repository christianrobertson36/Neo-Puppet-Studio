"""Combined three-view universal puppet (Frontal + Left/Right profile).

Merges the three single-view universal exports (front talk/idle puppet
with the full trigger set, plus the two Walk side profiles) into ONE
Character Animator puppet:

    +<Character>
      +Frontal        (visible by default, no Adobe.Walk tags)
      +Left profile   (hidden, Walk tags)
      +Right profile  (hidden, Walk tags)

A "View" trigger group switches views: F = Frontal (default),
J = Left profile, L = Right profile.  All existing front triggers
(Head Direction 1-7, arms, expression, legs, B/N blink) are kept;
blink also drives the profile eyes.  The native Adobe Walk behaviour
is bound on the ROOT puppet (Ch only lists/drives root behaviours),
with armSwing 22 / strength 55 etc. copied from the side exports;
Walk tags exist only inside the two profile subtrees (each tag once
per profile, as in Adobe's own multi-view walk puppets).

Rope merge: the front puppet's Rope10 log is kept and new objects are
appended (cloned view puppets with retargeted skin/puppet ppaths and
fresh GUIDs, a merged Skin layer tree, new git-style trees, a new
commit whose parent is the front head, and a refs/heads/main update
frame) -- the same append pattern Ch itself uses when saving.  The
PSD concatenates the three view layer subtrees under the character group,
renaming each view group and hiding the profiles.

Honesty: this is rope authoring, verified by re-parsing (see
validate_combined).  It has NOT been opened in Character Animator;
Walk view-switching, Face/LipSync tag choice across views and trigger
visibility must be confirmed in Adobe.
"""
import collections
import copy
import gzip
import io
import re
import struct
import uuid
import zipfile

import fit_layers
import psd_photoshop
import puppet_identity
import universal_triggers
import native_walk
import rig_geometry as rg
import walk_upgrade
from universal_triggers import BINDING_RE, EMPTY_TRIGGERS

# (view name, trigger key, visible by default)
VIEWS = (("Frontal", "F", True),
         ("Left profile", "J", False),
         ("Right profile", "L", False))
VIEW_GROUP_ID = "Tg7-View"
_NS = uuid.UUID("6f1c081b-317f-4ca9-95fd-9c7822185059")


def _guid(*parts):
    return str(uuid.uuid5(_NS, "/".join(parts)))


def _load(puppet_bytes):
    with zipfile.ZipFile(io.BytesIO(puppet_bytes)) as z:
        if z.testzip():
            raise ValueError("Damaged puppet archive")
        ropes = [n for n in z.namelist() if n.endswith("/projectdata.rope")]
        psds = [n for n in z.namelist() if n.lower().endswith(".psd")]
        if len(ropes) != 1 or len(psds) != 1:
            raise ValueError("Expected one rope log and one PSD")
        rope = z.read(ropes[0])
        psd = z.read(psds[0])
        archive_info = z.read("_archive_info").decode()
        entries = [(copy.copy(i), z.read(i)) for i in z.infolist()]
        comment = z.comment
    puppets = dict(native_walk.active_puppets(rope))
    skins = [raw.decode() for _h, mode, kind, _d, raw, _c, _o
             in rg.read_frames(rope)
             if mode == 0 and kind == 3 and raw.startswith(b"Skin{\n")]
    if not skins:
        raise ValueError("No Skin object in rope")
    roots = [p for p, t in puppets.items()
             if "_isRootInPuppetFile = true" in t]
    if len(roots) != 1:
        raise ValueError("Expected a unique root puppet")
    return {"rope": rope, "psd": psd, "puppets": puppets,
            "skin": skins[-1], "root": roots[0],
            "archive_info": archive_info, "entries": entries,
            "comment": comment, "rope_name": ropes[0],
            "psd_name": psds[0]}


def _container_path(puppets):
    """Path of the single character group puppet (…/Sidpng)."""
    roots = [p for p, t in puppets.items()
             if "_isRootInPuppetFile = true" in t]
    root = puppets[roots[0]]
    targets = []
    for m in BINDING_RE.finditer(root):
        if m.group(2) == "PuppetBinding":
            targets.append(re.search(r'_ppath = PPath\{\s*p = "([^"]+)"',
                                     m.group(0)).group(1))
    if len(targets) != 1 or targets[0] not in puppets:
        raise ValueError("Expected one character group under the root")
    return targets[0]


def _rename_record(rec, name, hidden=None):
    rec = dict(rec)
    rec["name"] = name
    record = bytearray(rec["record"])
    nch = len(rec["channels"])
    if hidden is not None:
        flag_at = 18 + 6 * nch + 10
        if hidden:
            record[flag_at] |= 2
        else:
            record[flag_at] &= ~2
    off = 18 + 6 * nch + 12
    extra_len = struct.unpack(">I", record[off:off + 4])[0]
    body = off + 4
    mask_len = struct.unpack(">I", record[body:body + 4])[0]
    blend_at = body + 4 + mask_len
    blend_len = struct.unpack(">I", record[blend_at:blend_at + 4])[0]
    name_at = blend_at + 4 + blend_len
    old_len = record[name_at]
    old_field = 1 + old_len + (-(1 + old_len)) % 4
    enc = name.encode("macroman")
    new_field = bytes([len(enc)]) + enc
    new_field += b"\0" * ((-(len(new_field))) % 4)
    record = record[:name_at] + new_field + record[name_at + old_field:]
    struct.pack_into(">I", record, off,
                     extra_len - old_field + len(new_field))
    rec["record"] = bytes(record)
    return rec


def _merge_psd(sources, group_name):
    front = sources["Frontal"]
    front_records = fit_layers.parse(front["psd"])[3]
    marker = next(r for r in front_records if r["name"] == "</Layer group>")
    group_rec = next(r for r in front_records
                     if r["name"] == "+" + group_name)
    records = [_rename_record(marker, "</Layer group>", hidden=False)]
    # Bottom -> top: Right profile, Left profile, Frontal.
    for view, _key, visible in reversed(VIEWS):
        recs = fit_layers.parse(sources[view]["psd"])[3]
        if recs[-1]["name"] != "+" + group_name:
            raise ValueError("Unexpected top PSD group in %s view" % view)
        records.extend(dict(r) for r in recs[:-1])
        records.append(_rename_record(recs[-1], "+" + view,
                                      hidden=not visible))
    records.append(_rename_record(group_rec, "+" + group_name,
                                  hidden=False))
    # Regenerate the flattened composite from the Frontal view only,
    # always as 4-channel RGBA: reusing the front PSD stored composite
    # propagated a legacy 3-channel composite (universal_triggers wrote
    # RGB only), which Ch decodes as rainbow colour bars.
    canvas = fit_layers.neutral_canvas(front["psd"])
    composite = b"\0\0" + b"".join(
        plane.tobytes() for plane in canvas.split()[:4])
    return fit_layers.rebuild(front["psd"], records, composite)


def _skin_top_entry(skin):
    marker = "\t_tLayers_v10 = {\n"
    start = skin.index(marker) + len(marker)
    depth = 0
    i = start
    while True:
        ch = skin[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                if skin[i + 1:i + 3] != ",\n":
                    raise ValueError("Unsupported Skin layer entry layout")
                return skin[start:i + 3]
        i += 1


def _skin_bounds(entry):
    m = re.search(r"bounds = \{\n\t+height = ([\d.]+),\n\t+left = ([\d.]+),"
                  r"\n\t+top = ([\d.]+),\n\t+width = ([\d.]+),", entry)
    h, l, t, w = (float(x) for x in m.groups())
    return (t, l, t + h, l + w)


def _merge_skin(sources, group_name):
    entries, bounds = {}, {}
    for view, _key, visible in VIEWS:
        entry = _skin_top_entry(sources[view]["skin"])
        bounds[view] = _skin_bounds(entry)
        entry = entry.replace('name = "+%s"' % group_name,
                              'name = "+%s"' % view, 1)
        idx = entry.rfind("visible = true")
        if idx < 0:
            raise ValueError("Skin view entry has no visible flag")
        entry = (entry[:idx] + "visible = " +
                 ("true" if visible else "false") +
                 entry[idx + len("visible = true"):])
        entries[view] = entry
    union = (min(b[0] for b in bounds.values()),
             min(b[1] for b in bounds.values()),
             max(b[2] for b in bounds.values()),
             max(b[3] for b in bounds.values()))

    def rewrite_index(entry, view_index):
        def sub(m):
            indent = m.group(1)
            nums = [int(x) for x in re.findall(r"(\d+),", m.group(2))]
            if not nums or nums[0] != 1:
                raise ValueError("Unexpected Skin aIndexPath")
            new = [1, view_index] + nums[1:]
            return (indent + "aIndexPath = {\n" +
                    "".join(indent + "\t" + str(n) + ",\n" for n in new) +
                    indent + "},")
        return re.sub(r"(?m)^(\t+)aIndexPath = \{\n((?:\t+\d+,\n)+)\t+\},",
                      sub, entry)

    view_entries = []
    for i, (view, _key, _vis) in enumerate(VIEWS, start=1):
        entry = rewrite_index(entries[view], i)
        view_entries.append("".join(
            "\t\t" + line if line.strip() else line
            for line in entry.splitlines(keepends=True)))
    t, l, b, r = union
    container = (
        "\t\t{\n"
        "\t\t\taIndexPath = {\n\t\t\t\t1,\n\t\t\t},\n"
        "\t\t\tbIsAIArtGroup = false,\n"
        "\t\t\tbIsClipped = false,\n"
        "\t\t\tbIsSyntheticLayerList = false,\n"
        "\t\t\tblendMode = \"passThrough\",\n"
        "\t\t\tbounds = {\n"
        "\t\t\t\theight = %s,\n\t\t\t\tleft = %s,\n"
        "\t\t\t\ttop = %s,\n\t\t\t\twidth = %s,\n"
        "\t\t\t},\n"
        "\t\t\tguideLayer = false,\n"
        "\t\t\tname = \"+%s\",\n"
        "\t\t\topacity = 1,\n"
        "\t\t\toversampleValue = 1,\n"
        "\t\t\tsId = \"0\",\n"
        "\t\t\tsPixelHash = false,\n"
        "\t\t\tsubLayers = {\n"
        % (rg.fmt(b - t), rg.fmt(l), rg.fmt(t), rg.fmt(r - l), group_name)
        + "".join(view_entries) +
        "\t\t\t},\n"
        "\t\t\ttSerializedGuides = {\n\t\t\t},\n"
        "\t\t\tvisible = true,\n"
        "\t\t},\n")
    total = container.count("sId = ")
    counter = [total]

    def sid_sub(_m):
        value = counter[0]
        counter[0] -= 1
        return 'sId = "%d"' % value
    container = re.sub(r'sId = "[^"]*"', sid_sub, container)
    front_skin = sources["Frontal"]["skin"]
    marker = "\t_tLayers_v10 = {\n"
    head_end = front_skin.index(marker) + len(marker)
    tail = front_skin[head_end + len(_skin_top_entry(front_skin)):]
    if not tail.startswith("\t\tsAppVers"):
        raise ValueError("Unsupported Skin tail layout")
    skin = front_skin[:head_end] + container + tail
    skin = re.sub(
        r"(_contentBounds = \{\n)\t+height = [\d.]+,\n\t+left = [\d.]+,"
        r"\n\t+top = [\d.]+,\n\t+width = [\d.]+,",
        lambda m: (m.group(1) + "\t\theight = %s,\n\t\tleft = %s,\n"
                   "\t\ttop = %s,\n\t\twidth = %s,"
                   % (rg.fmt(b - t), rg.fmt(l), rg.fmt(t), rg.fmt(r - l))),
        skin, count=1)
    return skin, bounds, union


def _set_position(chunk, pos):
    return rg.POSITION.sub(
        lambda m: (m[1] + m[2] + rg.fmt(pos[0]) + ",\n" + m[2] +
                   rg.fmt(pos[1]) + ","), chunk)


def _prepare(source, name):
    """Repair a single-view export's Skin tree and rename the Sid
    template identity to the character's own name."""
    repaired = universal_triggers.repair_puppet_skin(source)
    with zipfile.ZipFile(io.BytesIO(repaired)) as z:
        psd = z.read([n for n in z.namelist()
                      if n.lower().endswith(".psd")][0])
    puppet, _psd = puppet_identity.rename_puppet(repaired, psd, name)
    return puppet


def combine_puppets(front, left, right, report=lambda *a: None, name=None):
    """front/left/right: .puppet bytes of the three universal exports.
    name: character name; sources are Skin-repaired and renamed from
    the Sid template identity to it.  Returns (combined_puppet_bytes,
    combined_psd_bytes, report_dict)."""
    # Sources may be Photoshop-encoded exports; normalise them back
    # to the internal RAW form the merge/repair steps parse.
    front, left, right = (psd_photoshop.puppet_to_raw(front),
                          psd_photoshop.puppet_to_raw(left),
                          psd_photoshop.puppet_to_raw(right))
    if name:
        front, left, right = (_prepare(front, name), _prepare(left, name),
                              _prepare(right, name))
    sources = {"Frontal": _load(front), "Left profile": _load(left),
               "Right profile": _load(right)}
    # All three must share the same character-group layout.
    containers = {v: _container_path(s["puppets"])
                  for v, s in sources.items()}
    if len(set(containers.values())) != 1:
        raise ValueError("Views do not share a character group path: %r"
                         % containers)
    container_path = containers["Frontal"]
    group_name = container_path.rsplit("/", 1)[-1]
    parts_prefix = container_path + " Parts/"
    # Skin ppath prefix from the container's originating skin path.
    front = sources["Frontal"]
    m = re.search(r'_originatingSkinPPath0 = PPath\{\s*p = "([^"]+)"',
                  front["puppets"][container_path])
    skin_group_path = m.group(1)          # …/sindey 2.psd/+Sidpng
    if not skin_group_path.endswith("/+" + group_name):
        raise ValueError("Unexpected originating skin path")
    skin_file_path = skin_group_path[: -len("/+" + group_name)]

    merged_psd = _merge_psd(sources, group_name)
    # Final export encoding: Photoshop-style RLE PSD (see
    # psd_photoshop) - Ch renders the bare RAW form with
    # colour-bar placeholders over Face/Mouth layers.
    merged_psd = psd_photoshop.rewrite(merged_psd)
    skin, view_bounds, union = _merge_skin(sources, group_name)
    container_center = rg.center(union)
    view_centers = {v: rg.center(view_bounds[v]) for v, _k, _vis in VIEWS}
    report("[combined] PSD/Skin merged; container centre", container_center)

    # Clone every view subtree under <group> Parts/<View>[ Parts/…].
    new_puppets = {}
    for view, _key, _vis in VIEWS:
        for path, text in sources[view]["puppets"].items():
            if "_isRootInPuppetFile = true" in text:
                continue
            if path == container_path:
                new_path = parts_prefix + view
            elif path.startswith(parts_prefix):
                new_path = parts_prefix + view + " Parts/" + \
                    path[len(parts_prefix):]
            else:
                raise ValueError("Puppet outside character group: " + path)
            t = text.replace(container_path + " Parts/",
                             parts_prefix + view + " Parts/")
            t = t.replace(skin_group_path + "/",
                          skin_group_path + "/+" + view + "/")
            t = t.replace(skin_group_path + '"',
                          skin_group_path + "/+" + view + '"')
            if path == container_path:
                t = t.replace('_sName = "%s"' % group_name,
                              '_sName = "%s"' % view, 1)
                t = re.sub(r'_sGuid = "[^"]*"',
                           '_sGuid = "%s"' % _guid(view, "view"), t, count=1)
            elif view != "Frontal":
                t = re.sub(r'_sGuid = "[^"]*"',
                           '_sGuid = "%s"' % _guid(view, path), t, count=1)
            new_puppets[new_path] = t

    # Container puppet: Locations skin + one PuppetBinding per view,
    # each bound to its View trigger (Frontal is the group default).
    root_path = front["root"]
    root = front["puppets"][root_path]
    root_template = next(m.group(0) for m in BINDING_RE.finditer(root)
                         if m.group(2) == "PuppetBinding")
    container = front["puppets"][container_path]
    locations = next(m.group(0) for m in BINDING_RE.finditer(container)
                     if m.group(2) == "SkinBinding")
    locations = _set_position(locations,
                              (-container_center[0], -container_center[1]))
    chunks = [locations]
    for i, (view, _key, _vis) in enumerate(VIEWS):
        chunk = re.sub(r'id = "B\d+"', 'id = "B%d"' % (i + 2),
                       root_template, count=1)
        chunk = chunk.replace('p = "%s"' % container_path,
                              'p = "%s"' % (parts_prefix + view))
        chunk = _set_position(
            chunk, rg.subtract(view_centers[view], container_center))
        if chunk.count(EMPTY_TRIGGERS) != 1:
            raise ValueError("View binding template already has triggers")
        ref = "%s/Tr%d-%s" % (VIEW_GROUP_ID, i + 1, view)
        chunk = chunk.replace(
            EMPTY_TRIGGERS,
            "\t\t\t\t\t_tTriggers = {\n"
            "\t\t\t\t\t\t[\"%s\"] = true,\n"
            "\t\t\t\t\t}," % ref, 1)
        chunks.append(chunk)
    matches = list(BINDING_RE.finditer(container))
    container = (container[:matches[0].start()] + "\n".join(chunks) +
                 container[matches[-1].end():])
    container = re.sub(r"(\t_idaBindings = IDArray_001\{.*?\t\t_lastID = )\d+",
                       r"\g<1>4", container, count=1, flags=re.S)
    new_puppets[container_path] = container

    # Root: add Walk (armSwing 22 / strength 55, as authored on the
    # side exports) and the View trigger group; recentre on container.
    if "Adobe.Walk" in root:
        raise ValueError("Front root already has Walk")
    root2 = walk_upgrade.add_root_walk(root)
    entries = ""
    for i, (view, key, _vis) in enumerate(VIEWS):
        entries += ("\t" * 8 + "{\n"
                    + "\t" * 9 + 'id = "Tr%d-%s",\n' % (i + 1, view)
                    + "\t" * 9 + "v = Trigger{\n"
                    + "\t" * 10 + "_nMidiChannel = false,\n"
                    + "\t" * 10 + "_nMidiNote = false,\n"
                    + "\t" * 10 + '_sTriggerGuid = "%s",\n'
                    % _guid("trigger", view)
                    + "\t" * 10 + '_sUiName = "%s",\n' % view
                    + "\t" * 10 + '_triggerKey = "%s",\n' % key
                    + "\t" * 10 + "_triggerLatch = 2,\n"
                    + "\t" * 9 + "},\n" + "\t" * 8 + "},\n")
    group = ("\t" * 4 + "{\n"
             + "\t" * 5 + 'id = "%s",\n' % VIEW_GROUP_ID
             + "\t" * 5 + "v = TriggerGroup{\n"
             + "\t" * 6 + "_bAllowMultipleLatches = false,\n"
             + "\t" * 6 + '_defaultTriggerID = "Tr1-Frontal",\n'
             + "\t" * 6 + "_idaTriggers = IDArray_001{\n"
             + "\t" * 7 + "_aIDArray = {\n" + entries
             + "\t" * 7 + "},\n" + "\t" * 7 + "_lastID = 3,\n"
             + "\t" * 7 + '_sPrefix = "Tr",\n' + "\t" * 6 + "},\n"
             + "\t" * 6 + '_priority = "MostRecent",\n'
             + "\t" * 6 + '_sUiName = "View",\n'
             + "\t" * 5 + "},\n" + "\t" * 4 + "},\n")
    # Append after the last existing trigger group (Tg6-Legs, _lastID 6).
    marker = '\t\t\t},\n\t\t\t_lastID = 6,\n\t\t\t_sPrefix = "Tg",'
    if root2.count(marker) != 1:
        raise ValueError("Front trigger collection layout unsupported")
    root2 = root2.replace(
        marker,
        group + '\t\t\t},\n\t\t\t_lastID = 7,\n\t\t\t_sPrefix = "Tg",', 1)
    # Root canvas centre from its skin binding position (-centre).
    skin_pos = re.search(r"position = \{\n\t+([-\d.]+),\n\t+([-\d.]+),",
                         root)
    canvas_center = (-float(skin_pos.group(1)), -float(skin_pos.group(2)))

    def fix_root(m):
        if m.group(2) != "PuppetBinding":
            return m.group(0)
        return _set_position(
            m.group(0), rg.subtract(container_center, canvas_center))
    root2 = BINDING_RE.sub(fix_root, root2)
    new_puppets[root_path] = root2

    # Rope: append new blobs/trees/commit/ref to the front log.
    frames = rg.read_frames(front["rope"])
    header = frames[0][0]
    existing = {d for _h, mode, _k, d, _r, _c, _o in frames if mode == 0}
    objs = {d: (kind, raw) for _h, mode, kind, d, raw, _c, _o in frames
            if mode == 0}
    old_head = None
    for _h, mode, kind, _d, raw, _c, _o in frames:
        if mode == 1 and kind == 1 and raw[1:-20] == b"refs/heads/main":
            old_head = raw[-20:]
    old_commit = objs[old_head][1].decode()
    old_root_tree = bytes.fromhex(
        re.match(r"tree ([0-9a-f]{40})", old_commit).group(1))

    def tree_entries(digest):
        raw = objs[digest][1]
        pos, out = 0, {}
        while pos < len(raw):
            end = raw.index(b"\0", pos)
            mode, name = raw[pos:end].decode().split(" ", 1)
            out[name] = (mode, raw[end + 1:end + 21])
            pos = end + 21
        return out

    appended = []

    def add_object(kind, raw):
        digest = rg.object_id(kind, raw)
        if digest not in existing:
            existing.add(digest)
            packed = gzip.compress(raw, mtime=0) if kind == 3 else raw
            appended.append(rg.frame(
                header, 0, kind,
                digest + rg.number(len(raw)) + rg.number(len(packed))
                + packed))
        return digest

    def add_tree(entries):
        entries = sorted(entries,
                         key=lambda e: e[0] + ("/" if e[1] == "40000"
                                               else ""))
        raw = b"".join(("%s %s" % (mode, name)).encode() + b"\0" + digest
                       for name, mode, digest in entries)
        return add_object(2, raw)

    def blob(text):
        return add_object(3, text.encode())

    # Rebuild the tree path from the container up to the root, reusing
    # every sibling subtree (.project/.ui etc.) from the front log.
    # Path segments, e.g. ProjectItems/.Parts/Sid Victorious Parts/
    # sindey 2/sindey 3.psd Parts/Sidpng (+ "Sidpng Parts" beside it).
    segments = container_path.strip("/").split("/")
    # Leaf: the folder holding the container puppet + "<group> Parts".
    sidpng_parts_entries = []
    for view, _k, _vis in VIEWS:
        base = parts_prefix + view + " Parts/"
        body_parts = add_tree([
            (n, "100644", blob(new_puppets[base + "Body Parts/" + n]))
            for n in ("Left Arm", "Left Leg", "Right Arm", "Right Leg")])
        head_parts = add_tree([
            (n, "100644", blob(new_puppets[base + "Head Parts/" + n]))
            for n in ("Left Eye", "Mouth", "Right Eye")])
        view_parts = add_tree([
            ("Body", "100644", blob(new_puppets[base + "Body"])),
            ("Body Parts", "40000", body_parts),
            ("Head", "100644", blob(new_puppets[base + "Head"])),
            ("Head Parts", "40000", head_parts),
            ("Torso", "100644", blob(new_puppets[base + "Torso"]))])
        sidpng_parts_entries.append(
            (view, "100644", blob(new_puppets[parts_prefix + view])))
        sidpng_parts_entries.append((view + " Parts", "40000", view_parts))
    leaf_entries = [(group_name, "100644", blob(container)),
                    (group_name + " Parts", "40000",
                     add_tree(sidpng_parts_entries))]
    # Walk up: each ancestor tree = old entries with the child replaced;
    # the skin blob sits beside the "…Parts" folder one level up.
    skin_digest = blob(skin)
    # Find old tree digests along the container path.
    chain = [old_root_tree]
    for seg in segments[:-1]:
        chain.append(tree_entries(chain[-1])[seg][1])
    # chain[i] is the tree for segments[:i]; leaf folder is chain[-1].
    child_name = segments[-2]
    child_digest = add_tree(leaf_entries)
    for depth in range(len(segments) - 2, -1, -1):
        entries = []
        for name, (mode, digest) in tree_entries(chain[depth]).items():
            if name == child_name:
                entries.append((name, "40000", child_digest))
            elif depth == len(segments) - 2 and \
                    name == skin_file_path.rsplit("/", 1)[-1]:
                entries.append((name, "100644", skin_digest))
            elif depth == 1 and name == root_path.rsplit("/", 1)[-1]:
                entries.append((name, "100644", blob(root2)))
            else:
                entries.append((name, mode, digest))
        child_digest = add_tree(entries)
        child_name = segments[depth - 1] if depth else None
    new_root_tree = child_digest
    author = re.search(r"^author .*$", old_commit, re.M).group(0)
    committer = re.search(r"^committer .*$", old_commit, re.M).group(0)
    commit = ("tree %s\nparent %s\n%s\n%s\n\n.Import"
              % (new_root_tree.hex(), old_head.hex(),
                 author, committer)).encode()
    commit_digest = add_object(1, commit)
    appended.append(rg.frame(header, 1, 1,
                             b"\x0frefs/heads/main" + commit_digest))
    new_rope = front["rope"] + b"".join(appended)
    report("[combined] rope %d -> %d bytes (%d appended frames)"
           % (len(front["rope"]), len(new_rope), len(appended)))

    # Archive: front entries, merged rope/PSD, Walk behaviour defaults
    # from the side export (new unique ID for the combined puppet).
    archive_info = sources["Left profile"]["archive_info"]
    archive_info = re.sub(r'sUniqueID = "[^"]*"',
                          'sUniqueID = "%s"' % _guid("combined", group_name),
                          archive_info)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as dest:
        dest.comment = front["comment"]
        for info, data in front["entries"]:
            if info.filename == front["rope_name"]:
                data = new_rope
            elif info.filename == front["psd_name"]:
                data = merged_psd
            elif info.filename == "_archive_info":
                data = archive_info.encode()
            dest.writestr(info, data)
    puppet = out.getvalue()
    summary = validate_combined(puppet, merged_psd)
    report("[combined] validated:", summary["views"],
           "root behaviours", summary["root_behaviors"])
    return puppet, merged_psd, summary


def validate_combined(puppet, psd=None):
    """Re-parse a combined puppet and enforce the merge contract.
    Returns a report dict; raises ValueError on any violation."""
    src = _load(puppet)
    puppets, root_path = src["puppets"], src["root"]
    container_path = _container_path(puppets)
    group_name = container_path.rsplit("/", 1)[-1]
    parts_prefix = container_path + " Parts/"
    roots = [p for p, t in puppets.items()
             if "_isRootInPuppetFile = true" in t]
    if roots != [root_path]:
        raise ValueError("Expected exactly one root puppet")
    root_behaviors = walk_upgrade.behavior_names(puppets[root_path])
    walk_owners = [p for p, t in puppets.items()
                   if "Adobe.Walk.js" in walk_upgrade.behavior_names(t)]
    if walk_owners != [root_path]:
        raise ValueError("Walk behaviour must be on the root only: %r"
                         % walk_owners)
    m = re.search(r'p = "/\$Behaviors/Adobe\.Walk\.js",\s*\},\s*'
                  r'_sparseParams = \{(.*?)\n\s*\},\s*_uiName',
                  puppets[root_path], re.S)
    walk_params = {k: float(v) for k, v in
                   re.findall(r"(\w+) = \{\s*value = ([-\d.]+),",
                              m.group(1))} if m else {}
    if walk_params.get("armSwing") != 22 or \
            walk_params.get("strength") != 55:
        raise ValueError("Root Walk params changed: %r" % walk_params)
    # Walk tags: none in Frontal, each tag once per profile.
    view_tags = {}
    for view, _k, _vis in VIEWS:
        tags = []
        for path, text in puppets.items():
            if path.startswith(parts_prefix + view):
                tags += re.findall(r'\["(Adobe\.Walk\.[^"]+)"\]', text)
        view_tags[view] = tags
    if view_tags["Frontal"]:
        raise ValueError("Frontal view contains Walk tags")
    for view in ("Left profile", "Right profile"):
        if len(view_tags[view]) != len(set(view_tags[view])) or \
                len(view_tags[view]) < 12:
            raise ValueError("%s Walk tags incomplete/duplicated: %r"
                             % (view, view_tags[view]))
    if set(view_tags["Left profile"]) != set(view_tags["Right profile"]):
        raise ValueError("Profile Walk tag sets differ")
    # Skin layers must warp with parent.
    skin_warp_false = []
    for path, text in puppets.items():
        for mm in re.finditer(r"(?ms)^\t{4}v = SkinBinding\{\n.*?^\t{4}\},",
                              text):
            if "_warpWithParent = false" in mm.group(0):
                skin_warp_false.append(path)
    if skin_warp_false:
        raise ValueError("skin_warp_false: %r" % sorted(set(skin_warp_false)))
    # GUIDs unique.
    guids = [re.search(r'_sGuid = "([^"]+)"', t).group(1)
             for t in puppets.values()]
    if len(guids) != len(set(guids)):
        raise ValueError("Duplicate puppet GUIDs")
    # Triggers resolve; View group F/J/L with Frontal default.
    structure = native_walk.authored_structure(puppets.items())
    if structure["unresolved_trigger_references"]:
        raise ValueError("Unresolved trigger references: %r"
                         % structure["unresolved_trigger_references"])
    groups = {g["id"]: g for g in structure["trigger_groups"]}
    view_group = groups.get(VIEW_GROUP_ID)
    if not view_group or view_group["default"] != "Tr1-Frontal":
        raise ValueError("View trigger group/default missing")
    view_keys = {t["name"]: t["key"] for t in view_group["triggers"]}
    if view_keys != {"Frontal": "F", "Left profile": "J",
                     "Right profile": "L"}:
        raise ValueError("View trigger keys wrong: %r" % view_keys)
    for t in view_group["triggers"]:
        if len(t["targets"]) != 1:
            raise ValueError("View trigger %s targets %r"
                             % (t["name"], t["targets"]))
    # PSD: view groups present, frontal visible, profiles hidden;
    # every skin/puppet binding ppath resolves.
    if psd is None:
        psd = src["psd"]
    # The flattened composite must be decodable as 4-channel RGBA when
    # stored raw: a legacy 3-channel composite (universal_triggers wrote
    # RGB only) decodes in Ch as rainbow colour bars over the puppet.
    _hdr, _pre, _cnt, _recs, _tail, _comp = fit_layers.parse(psd)
    if _comp[:2] == b"\0\0":
        _cw, _ch = struct.unpack(">II", _hdr[14:22])[::-1]
        if len(_comp) != 2 + 4 * _cw * _ch:
            raise ValueError(
                "PSD composite is not 4-channel RGBA: %d bytes for "
                "%dx%d canvas" % (len(_comp), _cw, _ch))
    records = fit_layers.parse(psd)[3]
    psd_paths, stack = {}, []
    for rec in reversed(records):
        is_group = (rec["bounds"][2] <= rec["bounds"][0] or
                    rec["bounds"][3] <= rec["bounds"][1])
        if rec["name"] == "</Layer group>":
            stack.pop()
        elif is_group:
            path = "/".join(stack + [rec["name"]])
            psd_paths[path] = rec
            stack.append(rec["name"])
        else:
            psd_paths["/".join(stack + [rec["name"]])] = rec
    visibility = {}
    for view, _k, _vis in VIEWS:
        rec = psd_paths.get("+" + group_name + "/+" + view)
        if rec is None:
            raise ValueError("PSD view group missing: +" + view)
        flag = rec["record"][18 + 6 * len(rec["channels"]) + 10]
        visibility[view] = not bool(flag & 2)
    if visibility != {"Frontal": True, "Left profile": False,
                      "Right profile": False}:
        raise ValueError("PSD view visibility wrong: %r" % visibility)
    skin_file_path = None
    m = re.search(r'_originatingSkinPPath0 = PPath\{\s*p = "([^"]+)"',
                  puppets[container_path])
    skin_file_path = m.group(1)[: -len("/+" + group_name)]
    bad = []
    for path, text in puppets.items():
        for mm in BINDING_RE.finditer(text):
            pp = re.search(r'_ppath = PPath\{\s*p = "([^"]+)"',
                           mm.group(0)).group(1)
            if mm.group(2) == "SkinBinding":
                rel = pp[len(skin_file_path):].lstrip("/")
                if rel and rel not in psd_paths:
                    bad.append(pp)
            elif pp not in puppets:
                bad.append(pp)
    if bad:
        raise ValueError("Unresolved binding ppaths: %r" % bad)
    # Authoritative: every PSD layer (trigger variants included) must
    # exist in the Skin tree Ch resolves bindings through, artwork
    # must be the gathered PSD, and no Sid template reference may
    # survive in another character's puppet.
    # Encoding must match a known-working (Photoshop-saved) puppet:
    # RLE channels/composite, Unicode layer names, resources.
    encoding = psd_photoshop.validate_psd_encoding(psd)
    skin_summary = universal_triggers.validate_skin_bindings(puppet, psd)
    identity = puppet_identity.validate_identity(puppet, psd, group_name)
    return {
        "views": [v for v, _k, _vis in VIEWS],
        "view_visibility": visibility,
        "puppets": len(puppets),
        "root": root_path,
        "root_behaviors": root_behaviors,
        "walk_owner": walk_owners[0],
        "walk_params": walk_params,
        "walk_tags_per_profile": len(view_tags["Left profile"]),
        "walk_tags_frontal": 0,
        "skin_warp_false": [],
        "trigger_groups": [
            {"id": g["id"], "name": g["name"], "default": g["default"],
             "triggers": [{"name": t["name"], "key": t["key"],
                           "targets": len(t["targets"])}
                          for t in g["triggers"]]}
            for g in structure["trigger_groups"]],
        "unresolved_trigger_references": [],
        "skin_layers": skin_summary["skin_layers"],
        "psd_encoding": encoding,
        "identity": identity,
        "psd_records": len(records),
        "psd_paths": len(psd_paths),
    }
