"""Rewrite Neo's RAW-encoded PSDs in Photoshop's on-disk style.

Neo's internal PSD pipeline (fit_layers) stores every channel RAW,
writes no Unicode layer names, no layer IDs, no image resources and a
RAW flattened composite. Adobe's own saves (e.g. the Maddy puppet)
store PackBits/RLE channel data, a 'luni' Unicode name and a unique
'lyid' on every layer, group protection/colour blocks, a global
'Patt'/'FMsk' tail and an RLE composite. Character Animator's PSD
decoder renders the bare RAW variant unreliably in combined puppets
(colour-bar placeholders over Face/Mouth layers), so every PSD that
leaves the studio is normalised here first.

Pure stdlib: pixel data is copied plane-for-plane, only the container
encoding changes. rewrite() round-trips pixel-identical.
"""
import struct

RESINFO_72DPI = bytes.fromhex("00480000000100010048000000010001")
GLOBAL_TAIL = (struct.pack(">I", 0)
               + b"8BIM" + b"Patt" + struct.pack(">I", 0)
               + b"8BIM" + b"FMsk" + struct.pack(">I", 12)
               + bytes.fromhex("0000ffff0000000000000032"))


def _packbits_row(row):
    out = bytearray()
    n = len(row)
    i = 0
    while i < n:
        run = 1
        while i + run < n and row[i + run] == row[i] and run < 128:
            run += 1
        if run >= 2:
            out.append(257 - run)
            out.append(row[i])
            i += run
        else:
            lit = bytearray()
            while i < n and len(lit) < 128:
                r = 1
                while i + r < n and row[i + r] == row[i] and r < 128:
                    r += 1
                if r >= 2 and lit:
                    break
                lit.append(row[i])
                i += 1
            out.append(len(lit) - 1)
            out.extend(lit)
    return bytes(out)


def _rle_channel(plane, w, h):
    if w * h == 0:
        return struct.pack(">H", 1)
    counts = []
    body = bytearray()
    for y in range(h):
        enc = _packbits_row(plane[y * w:(y + 1) * w])
        counts.append(len(enc))
        body.extend(enc)
    return struct.pack(">H", 1) + struct.pack(">%dH" % h, *counts) + bytes(body)


def _rle_decode(data, w, h):
    if w * h == 0:
        return b""
    counts = struct.unpack(">%dH" % h, data[2:2 + 2 * h])
    p = 2 + 2 * h
    out = bytearray()
    for y in range(h):
        end = p + counts[y]
        while p < end:
            b = data[p]
            p += 1
            if b < 128:
                out.extend(data[p:p + b + 1])
                p += b + 1
            elif b > 128:
                out.extend([data[p]] * (257 - b))
                p += 1
    if len(out) != w * h:
        raise ValueError("RLE channel decoded to %d bytes, expected %d"
                         % (len(out), w * h))
    return bytes(out)


class _Layer:
    pass


def _parse(data, expect_comp):
    """Parse a PSD whose channels all use compression `expect_comp`."""
    if data[:4] != b"8BPS":
        raise ValueError("Not a PSD")
    d = {}
    d["header"] = data[:26]
    d["nch"], = struct.unpack(">H", data[12:14])
    d["H"], d["W"] = struct.unpack(">II", data[14:22])
    p = 26
    cm, = struct.unpack(">I", data[p:p + 4])
    d["color_data"] = data[p:p + 4 + cm]
    p += 4 + cm
    ir, = struct.unpack(">I", data[p:p + 4])
    d["img_res_len"] = ir
    p += 4 + ir
    lm, = struct.unpack(">I", data[p:p + 4])
    p += 4
    li, = struct.unpack(">I", data[p:p + 4])
    p += 4
    cnt, = struct.unpack(">h", data[p:p + 2])
    p += 2
    d["count_signed"] = cnt
    layers = []
    for _ in range(abs(cnt)):
        L = _Layer()
        L.rect = struct.unpack(">IIII", data[p:p + 16])
        p += 16
        nch, = struct.unpack(">H", data[p:p + 2])
        p += 2
        L.chan_info = []
        for _ in range(nch):
            cid, clen = struct.unpack(">hI", data[p:p + 6])
            p += 6
            L.chan_info.append([cid, clen])
        L.blend_sig = data[p:p + 4]
        L.blend = data[p + 4:p + 8]
        p += 8
        L.opacity, L.clipping, L.flags, L.filler = data[p:p + 4]
        p += 4
        extra_len, = struct.unpack(">I", data[p:p + 4])
        p += 4
        es = p
        ml, = struct.unpack(">I", data[p:p + 4])
        L.mask_block = data[p:p + 4 + ml]
        p += 4 + ml
        bl, = struct.unpack(">I", data[p:p + 4])
        L.blend_block = data[p:p + 4 + bl]
        p += 4 + bl
        nl = data[p]
        L.name_raw = data[p:p + 1 + nl]
        p += 1 + nl
        p += (4 - ((1 + nl) % 4)) % 4
        L.name = L.name_raw[1:].decode("macroman", errors="replace")
        L.addl_raw = data[p:es + extra_len]
        p = es + extra_len
        layers.append(L)
    for L in layers:
        h = L.rect[2] - L.rect[0]
        w = L.rect[3] - L.rect[1]
        L.planes = {}
        for cid, clen in L.chan_info:
            if clen >= 2 and w * h > 0:
                comp, = struct.unpack(">H", data[p:p + 2])
                if comp != expect_comp:
                    raise ValueError(
                        "Layer %r channel %d compression %d, expected %d"
                        % (L.name, cid, comp, expect_comp))
                L.planes[cid] = (_rle_decode(data[p:p + clen], w, h)
                                 if comp == 1 else data[p + 2:p + clen])
                if len(L.planes[cid]) != w * h:
                    raise ValueError("Layer %r channel %d size mismatch"
                                     % (L.name, cid))
            else:
                L.planes[cid] = b""
            p += clen
    d["layers"] = layers
    comp_at = p + (lm - li - 4) + 4  # skip global tail inside LM section
    # LM section starts after its 4-byte length; its content is li field +
    # layer info + tail. comp_at computed from section start:
    lm_start = 26 + len(d["color_data"]) + 4 + ir
    comp_at = lm_start + 4 + lm
    comp, = struct.unpack(">H", data[comp_at:comp_at + 2])
    d["composite_comp"] = comp
    W, H, nch = d["W"], d["H"], d["nch"]
    planes = []
    if comp == 0:
        q = comp_at + 2
        for _ in range(nch):
            planes.append(data[q:q + W * H])
            q += W * H
    elif comp == 1:
        rows = H * nch
        counts = struct.unpack(">%dH" % rows,
                               data[comp_at + 2:comp_at + 2 + 2 * rows])
        q = comp_at + 2 + 2 * rows
        body = data[q:]
        # decode plane by plane using a fresh cursor over body
        off = 0
        for c in range(nch):
            plane = bytearray()
            for y in range(H):
                cntb = counts[c * H + y]
                seg = body[off:off + cntb]
                off += cntb
                r = 0
                while r < len(seg):
                    b = seg[r]
                    r += 1
                    if b < 128:
                        plane.extend(seg[r:r + b + 1])
                        r += b + 1
                    elif b > 128:
                        plane.extend([seg[r]] * (257 - b))
                        r += 1
            planes.append(bytes(plane))
    else:
        raise ValueError("Composite compression %d unsupported" % comp)
    d["composite_planes"] = planes
    return d


def _luni(name):
    # PSD tagged-block layout: signature, key, 4-byte data length, data.
    # luni data = 4-byte character count + UTF-16BE characters. Omitting
    # the length field (the v3 bug) makes Photoshop/Ch read the character
    # count as the length and derails every following block, so the whole
    # PSD is rejected and the puppet imports blank.
    body = struct.pack(">I", len(name)) + name.encode("utf-16-be")
    blk = b"8BIM" + b"luni" + struct.pack(">I", len(body)) + body
    if len(body) % 2:
        blk += b"\x00"
    return blk


def _block(key, payload):
    blk = b"8BIM" + key + struct.pack(">I", len(payload)) + payload
    if len(blk) % 2:
        blk += b"\x00"
    return blk


def _lsct_raw(L):
    raw = L.addl_raw
    p = 0
    while p + 8 <= len(raw):
        if raw[p:p + 4] not in (b"8BIM", b"8B64"):
            break
        key = raw[p + 4:p + 8]
        sz, = struct.unpack(">I", raw[p + 8:p + 12])
        tot = 12 + sz
        tot += tot % 2
        if key == b"lsct":
            return raw[p:p + tot]
        p += tot
    return None


def rewrite(psd):
    """Return `psd` re-encoded in Photoshop's on-disk style (RLE)."""
    d = _parse(psd, expect_comp=0)
    out = bytearray()
    out += d["header"]
    out += d["color_data"]
    res = (b"8BIM" + struct.pack(">H", 0x03ED) + b"\x00\x00"
           + struct.pack(">I", len(RESINFO_72DPI)) + RESINFO_72DPI)
    out += struct.pack(">I", len(res)) + res
    li = bytearray()
    li += struct.pack(">h", d["count_signed"])
    encoded = []
    for idx, L in enumerate(d["layers"]):
        h = L.rect[2] - L.rect[0]
        w = L.rect[3] - L.rect[1]
        chans = [(cid, _rle_channel(L.planes[cid], w, h))
                 for cid, _ in L.chan_info]
        encoded.append(chans)
        li += struct.pack(">IIII", *L.rect)
        li += struct.pack(">H", len(chans))
        for cid, enc in chans:
            li += struct.pack(">hI", cid, len(enc))
        li += L.blend_sig + L.blend
        li += bytes([L.opacity, L.clipping, L.flags, L.filler])
        addl = bytearray()
        addl += _luni(L.name)
        addl += _block(b"lyid", struct.pack(">I", idx + 1))
        if _lsct_raw(L) is not None:
            addl += _lsct_raw(L)
            addl += _block(b"lspf", struct.pack(">I", 0))
            addl += _block(b"lclr", b"\x00" * 8)
        extra = bytearray()
        extra += L.mask_block + L.blend_block + L.name_raw
        extra += b"\x00" * ((4 - (len(L.name_raw) % 4)) % 4)
        extra += addl
        li += struct.pack(">I", len(extra)) + extra
    for chans in encoded:
        for _cid, enc in chans:
            li += enc
    lm = bytearray()
    lm += struct.pack(">I", len(li)) + li + GLOBAL_TAIL
    out += struct.pack(">I", len(lm)) + lm
    W, H = d["W"], d["H"]
    counts = []
    body = bytearray()
    for plane in d["composite_planes"]:
        for y in range(H):
            enc = _packbits_row(plane[y * W:(y + 1) * W])
            counts.append(len(enc))
            body += enc
    out += struct.pack(">H", 1)
    out += struct.pack(">%dH" % len(counts), *counts) + body
    return bytes(out)


def validate_psd_encoding(psd):
    """Fail unless `psd` matches the Photoshop-style encoding of a
    known-working puppet (Maddy): RLE layer channels with exact RLE
    lengths, a 'luni' name on every layer, non-empty image resources
    and an RLE 4-plane composite. Returns a summary dict."""
    d = _parse(psd, expect_comp=1)
    if d["composite_comp"] != 1:
        raise ValueError("PSD composite is not RLE-compressed")
    if len(d["composite_planes"]) != d["nch"] or d["nch"] != 4:
        raise ValueError("PSD composite is not 4-channel RGBA")
    for plane in d["composite_planes"]:
        if len(plane) != d["W"] * d["H"]:
            raise ValueError("PSD composite plane size mismatch")
    if d["img_res_len"] <= 0:
        raise ValueError("PSD has no image resources")
    missing = [L.name for L in d["layers"] if b"luni" not in L.addl_raw]
    if missing:
        raise ValueError("PSD layers missing Unicode names: %r"
                         % missing[:5])
    # Walk every layer's additional-info blocks exactly as Photoshop
    # does: each block must carry a valid signature and length and the
    # walk must land exactly on the end of the extra data. A malformed
    # luni length (v3) passes looser parsers but makes Ch reject the
    # whole PSD, so fail here instead of shipping it.
    lyids = []
    for L in d["layers"]:
        raw = L.addl_raw
        p = 0
        saw_luni = False
        while p < len(raw):
            if raw[p:p + 4] not in (b"8BIM", b"8B64"):
                raise ValueError(
                    "Layer %r block %d has bad signature %r"
                    % (L.name, p, raw[p:p + 4]))
            key = raw[p + 4:p + 8]
            sz, = struct.unpack(">I", raw[p + 8:p + 12])
            body = raw[p + 12:p + 12 + sz]
            if len(body) != sz:
                raise ValueError("Layer %r block %r overruns extra data"
                                 % (L.name, key))
            if key == b"luni":
                saw_luni = True
                cnt, = struct.unpack(">I", body[:4])
                if sz != 4 + 2 * cnt:
                    raise ValueError(
                        "Layer %r luni length %d inconsistent with "
                        "character count %d" % (L.name, sz, cnt))
                uname = body[4:].decode("utf-16-be", errors="strict")
                if uname != L.name:
                    raise ValueError(
                        "Layer %r luni name %r does not match Pascal name"
                        % (L.name, uname))
            if key == b"lyid":
                lyid, = struct.unpack(">I", body[:4])
                lyids.append(lyid)
            p += 12 + sz + (sz % 2)
        if p != len(raw):
            raise ValueError(
                "Layer %r additional blocks end at %d, extra data is %d"
                % (L.name, p, len(raw)))
        if not saw_luni:
            raise ValueError("Layer %r has no luni block" % L.name)
    if len(lyids) != len(set(lyids)):
        raise ValueError("Duplicate lyid values in PSD")
    return {"layers": len(d["layers"]), "channels": "rle",
            "composite": "rle", "image_resources": d["img_res_len"],
            "addl_blocks": "ok", "lyids_unique": len(lyids)}


def to_raw(psd):
    """Inverse of rewrite(): decode an RLE/Photoshop-style PSD back to
    Neo's internal RAW form. No-op on PSDs that are already RAW, so
    internal pipeline steps (merge, repair, rename) can normalise
    their inputs regardless of where they came from."""
    if len(psd) < 30 or psd[:4] != b"8BPS":
        raise ValueError("Not a PSD")
    p = 26
    cm, = struct.unpack(">I", psd[p:p + 4])
    p += 4 + cm
    ir, = struct.unpack(">I", psd[p:p + 4])
    p += 4 + ir
    lm, = struct.unpack(">I", psd[p:p + 4])
    comp_at = p + 4 + lm
    comp, = struct.unpack(">H", psd[comp_at:comp_at + 2])
    if comp == 0:
        return psd
    d = _parse(psd, expect_comp=1)
    out = bytearray()
    out += d["header"]
    out += d["color_data"]
    out += struct.pack(">I", 0)  # internal form: no image resources
    li = bytearray()
    li += struct.pack(">h", d["count_signed"])
    encoded = []
    for L in d["layers"]:
        chans = []
        for cid, _ in L.chan_info:
            chans.append((cid, b"\x00\x00" + L.planes[cid]))
        encoded.append(chans)
        li += struct.pack(">IIII", *L.rect)
        li += struct.pack(">H", len(chans))
        for cid, enc in chans:
            li += struct.pack(">hI", cid, len(enc))
        li += L.blend_sig + L.blend
        li += bytes([L.opacity, L.clipping, L.flags, L.filler])
        extra = bytearray()
        extra += L.mask_block + L.blend_block + L.name_raw
        extra += b"\x00" * ((4 - (len(L.name_raw) % 4)) % 4)
        extra += L.addl_raw
        li += struct.pack(">I", len(extra)) + extra
    for chans in encoded:
        for _cid, enc in chans:
            li += enc
    lm2 = bytearray()
    lm2 += struct.pack(">I", len(li)) + li + struct.pack(">I", 0)
    out += struct.pack(">I", len(lm2)) + lm2
    out += b"\x00\x00" + b"".join(d["composite_planes"])
    return bytes(out)


def puppet_to_raw(puppet_bytes):
    """Replace a puppet's gathered PSD with its RAW internal form."""
    import io
    import zipfile
    with zipfile.ZipFile(io.BytesIO(puppet_bytes)) as src:
        entries = src.infolist()
        psds = [i.filename for i in entries
                if i.filename.lower().endswith(".psd")]
        if len(psds) != 1:
            raise ValueError("Expected a single-artwork puppet")
        raw = to_raw(src.read(psds[0]))
        if raw == src.read(psds[0]):
            return puppet_bytes
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as dest:
            dest.comment = src.comment
            for i in entries:
                dest.writestr(i, raw if i.filename == psds[0]
                              else src.read(i))
        return out.getvalue()
