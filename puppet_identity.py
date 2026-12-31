"""Give a universal export the character's own identity.

The master rig template is Sid's puppet, so every export used to carry
Sid's project paths (``Sid Victorious Parts/sindey 2/sindey 2.psd/
+Sidpng/...``), an external alias to the PSD on Christian's desktop,
and Sid's archive names -- for every character.  Character Animator
then reported missing items under Sid's paths for e.g. Bootneck.

rename_puppet rewrites the whole identity consistently: rope tree
entry names, Puppet/Skin object path strings, the PSD top group, the
gathered-media PSD filename, the .tmp.chproj name, _archive_info and
the Skin alias (now the gathered PSD, auto-update off).  Validation
fails if any template marker survives.
"""
import copy
import gzip
import io
import json
import re
import struct
import zipfile

import fit_layers
import rig_geometry as rg

TEMPLATE_MARKERS = ("Sid Victorious", "sindey", "Sidpng")
SAFE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,60}$")


def _replacements(name):
    return [
        ("Sid Victorious Parts", name + " Parts"),
        ("sindey 3.psd Parts", name + ".psd Parts"),
        ("sindey 2.psd", name + ".psd"),
        ("sindey 2", name),
        ("+Sidpng", "+" + name),
        ("Sidpng Parts", name + " Parts"),
        ("Sidpng", name),
        ("Sid Victorious", name),
    ]


def _rename_text(text, name):
    for old, new in _replacements(name):
        text = text.replace(old, new)
    return text


def _scrub_alias(skin, name):
    # Exact working gathered-media alias shape (see
    # universal_triggers._scrub_skin_alias): absolute fullpath with
    # <Name>.tmp folder so ascendcount_base=1 / target=3 resolve;
    # a relative fullpath gives Ch "Invalid ascend count '1'".
    alias = {
        "ascendcount_base": 1,
        "ascendcount_target": 3,
        "fullpath": "C:\\%s.tmp\\Ch Media\\Gathered Media\\%s.psd"
                    % (name, name),
        "platform": 1,
        "server_name": "",
        "server_volume_name": "",
        "target_is_folder": False,
    }
    encoded = json.dumps(alias, separators=(",", ":")).replace(
        "\\", "\\\\").replace('"', '\\"')
    # Lambda replacement: a plain string repl would let re.subn eat
    # half the backslashes, leaving \G (invalid JSON escape) in the
    # alias path -- Ch then fails with "Unexpected char: G".
    skin, n = re.subn(r'aliasJSON = "(?:[^"\\]|\\.)*"',
                      lambda _m: 'aliasJSON = "%s"' % encoded,
                      skin, count=1)
    if n != 1:
        raise ValueError("Skin aliasJSON not found")
    skin = skin.replace("_bAutoUpdateFromFilesystem = true",
                        "_bAutoUpdateFromFilesystem = false")
    return skin


def _rename_psd_group(psd, name):
    records = fit_layers.parse(psd)[3]
    top = records[-1]
    if top["name"] == "+" + name:
        return psd
    if top["name"] != "+Sidpng":
        raise ValueError("Unexpected PSD top group: " + top["name"])
    rec = dict(top)
    rec["name"] = "+" + name
    record = bytearray(rec["record"])
    nch = len(rec["channels"])
    off = 18 + 6 * nch + 12
    extra_len = struct.unpack(">I", record[off:off + 4])[0]
    body = off + 4
    mask_len = struct.unpack(">I", record[body:body + 4])[0]
    blend_at = body + 4 + mask_len
    blend_len = struct.unpack(">I", record[blend_at:blend_at + 4])[0]
    name_at = blend_at + 4 + blend_len
    old_len = record[name_at]
    old_field = 1 + old_len + (-(1 + old_len)) % 4
    enc = rec["name"].encode("macroman")
    new_field = bytes([len(enc)]) + enc
    new_field += b"\0" * ((-(len(new_field))) % 4)
    record = record[:name_at] + new_field + record[name_at + old_field:]
    struct.pack_into(">I", record, off,
                     extra_len - old_field + len(new_field))
    rec["record"] = bytes(record)
    records = list(records[:-1]) + [rec]
    composite = fit_layers.parse(psd)[5]
    return fit_layers.rebuild(psd, records, composite)


def _rename_rope(rope, name):
    tree_names = {
        "Sid Victorious Parts": name + " Parts",
        "sindey 2": name,
        "sindey 3.psd Parts": name + ".psd Parts",
        "sindey 2.psd": name + ".psd",
        "Sidpng": name,
        "Sidpng Parts": name + " Parts",
    }
    mapping = {}
    out = []
    for header, mode, kind, digest, raw, compressed, original \
            in rg.read_frames(rope):
        new = raw
        if mode == 0:
            if kind == 3 and (raw.startswith(b"Puppet{\n")
                              or raw.startswith(b"Skin{\n")):
                text = _rename_text(raw.decode(), name)
                if raw.startswith(b"Skin{\n"):
                    text = _scrub_alias(text, name)
                new = text.encode()
            elif kind == 2:
                pos, parts = 0, []
                while pos < len(raw):
                    end = raw.index(b"\0", pos)
                    mode_name = raw[pos:end].decode()
                    mode_part, _, entry = mode_name.partition(" ")
                    entry = tree_names.get(entry, entry)
                    sha = raw[end + 1:end + 21]
                    parts.append(("%s %s" % (mode_part, entry)).encode()
                                 + b"\0" + mapping.get(sha, sha))
                    pos = end + 21
                # Tree entries must stay sorted as git/Ch expect.
                parts.sort(key=lambda p: p.split(b"\0")[0].split(b" ", 1)[1]
                           + (b"/" if p.startswith(b"40000") else b""))
                new = b"".join(parts)
            elif kind == 1:
                new = re.sub(
                    rb"(?m)^(tree|parent) ([0-9a-f]{40})$",
                    lambda m: m[1] + b" " + mapping.get(
                        bytes.fromhex(m[2].decode()),
                        bytes.fromhex(m[2].decode())).hex().encode(),
                    raw)
            if new != raw:
                new_id = rg.object_id(kind, new)
                mapping[digest] = new_id
                packed = (gzip.compress(new, mtime=0)
                          if compressed.startswith(b"\x1f\x8b") else new)
                out.append(rg.frame(
                    header, mode, kind,
                    new_id + rg.number(len(new))
                    + rg.number(len(packed)) + packed))
            else:
                out.append(original)
        elif kind == 1 and raw[-20:] in mapping:
            out.append(rg.frame(header, mode, kind,
                                raw[:-20] + mapping[raw[-20:]]))
        else:
            out.append(original)
    result = b"".join(out)
    rg.read_frames(result)
    return result, mapping


def rename_puppet(puppet, psd, name):
    """Return (puppet, psd) carrying only the character's own name."""
    if not SAFE_NAME.fullmatch(name or ""):
        raise ValueError("Invalid character name for puppet: %r" % name)
    psd = _rename_psd_group(psd, name)
    with zipfile.ZipFile(io.BytesIO(puppet)) as source:
        names = source.namelist()
        rope_name = [n for n in names
                     if n.endswith("/projectdata.rope")][0]
        psd_names = [n for n in names if n.lower().endswith(".psd")]
        if len(psd_names) != 1:
            raise ValueError("Expected exactly one embedded PSD")
        rope, mapping = _rename_rope(source.read(rope_name), name)
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as dest:
            dest.comment = source.comment
            for info in source.infolist():
                data = source.read(info)
                filename = _rename_text(info.filename, name)
                if info.filename == rope_name:
                    data = rope
                elif info.filename == psd_names[0]:
                    data = psd
                    filename = ("Ch Media/Gathered Media/%s.psd" % name)
                elif info.filename == "_archive_info":
                    data = _rename_text(data.decode(), name).encode()
                elif ("/refs/" in info.filename and info.file_size == 41
                      and data.strip().decode("ascii", "ignore")
                      in {k.hex() for k in mapping}):
                    old_sha = bytes.fromhex(data.strip().decode("ascii"))
                    data = mapping[old_sha].hex().encode() + b"\n"
                new_info = copy.copy(info)
                new_info.filename = filename
                dest.writestr(new_info, data)
        result = out.getvalue()
    validate_identity(result, psd, name)
    return result, psd


def validate_identity(puppet, psd, name):
    """No template (Sid) references may survive in another character's
    puppet; the gathered PSD and root path must be the character's."""
    with zipfile.ZipFile(io.BytesIO(puppet)) as z:
        names = z.namelist()
        rope = z.read([n for n in names
                       if n.endswith("/projectdata.rope")][0])
        archive_info = z.read("_archive_info").decode()
    haystacks = {"archive entries": "\n".join(names),
                 "_archive_info": archive_info,
                 "PSD layer names": "\n".join(
                     r["name"] for r in fit_layers.parse(psd)[3])}
    for _h, mode, kind, _d, raw, _c, _o in rg.read_frames(rope):
        if mode == 0 and kind == 3 and raw[:7] in (b"Puppet{", b"Skin{\n\t"):
            haystacks.setdefault("rope objects", "")
            haystacks["rope objects"] += raw.decode(errors="replace")
        elif mode == 0 and kind == 2:
            haystacks.setdefault("rope trees", "")
            haystacks["rope trees"] += raw.decode(errors="replace")
    for where, text in haystacks.items():
        for marker in TEMPLATE_MARKERS:
            if marker in text:
                raise ValueError(
                    "Template reference %r survives in %s of %s puppet"
                    % (marker, where, name))
    gathered = [n for n in names if n.lower().endswith(".psd")]
    if gathered != ["Ch Media/Gathered Media/%s.psd" % name]:
        raise ValueError("Gathered PSD is not the character's own: %r"
                         % gathered)
    if 'rootPuppetPPath = "/ProjectItems/%s"' % name not in archive_info:
        raise ValueError("Root puppet path is not /ProjectItems/" + name)
    return {"name": name, "gathered_psd": gathered[0],
            "template_markers": []}
