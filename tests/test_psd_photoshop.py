"""Photoshop-encoding tests: rewrite() must produce the on-disk style
of a known-working puppet (RLE channels/composite, luni names, image
resources) while staying pixel-identical, and validate_psd_encoding
must reject Neo's legacy bare RAW encoding."""
import struct
import unittest

import psd_photoshop


def _raw_channel(plane):
    return b"\x00\x00" + plane


def _record(name, rect, planes, group=False):
    chans = list(planes.items())
    rec = bytearray()
    rec += struct.pack(">IIII", *rect)
    rec += struct.pack(">H", len(chans))
    for cid, raw in chans:
        rec += struct.pack(">hI", cid, len(raw))
    rec += b"8BIM" + b"norm"
    rec += bytes([255, 0, 8, 0])
    extra = bytearray()
    extra += struct.pack(">I", 0)
    extra += struct.pack(">I", 0)
    nb = name.encode("latin1")
    extra += bytes([len(nb)]) + nb
    extra += b"\x00" * ((4 - ((1 + len(nb)) % 4)) % 4)
    if group:
        extra += (b"8BIM" + b"lsct" + struct.pack(">I", 4)
                  + struct.pack(">I", 1))
    rec += struct.pack(">I", len(extra)) + extra
    return bytes(rec), [raw for _cid, raw in chans]


def _raw_psd():
    W, H = 6, 4
    leaf_planes = {cid: bytes((i * 7 + cid) % 256 for i in range(4 * 3))
                   for cid in (0, 1, 2, -1)}
    group_rec, group_data = _record("+Head", (0, 0, 0, 0),
                                    {cid: b"\x00\x00" for cid in (0, 1, 2, -1)},
                                    group=True)
    leaf_rec, leaf_data = _record("Face Background", (0, 0, 3, 4), {
        cid: _raw_channel(p) for cid, p in leaf_planes.items()})
    div_rec, div_data = _record("</Layer group>", (0, 0, 0, 0),
                                {cid: b"\x00\x00" for cid in (0, 1, 2, -1)})
    layer = struct.pack(">h", -3) + group_rec + leaf_rec + div_rec
    layer += b"".join(group_data + leaf_data + div_data)
    if len(layer) % 2:
        layer += b"\x00"
    lm = struct.pack(">I", len(layer)) + layer + struct.pack(">I", 0)
    header = (b"8BPS" + struct.pack(">H", 1) + b"\x00" * 6
              + struct.pack(">H", 4) + struct.pack(">II", H, W)
              + struct.pack(">HH", 8, 3))
    composite = b"\x00\x00" + b"".join(
        bytes((i * 3 + c) % 256 for i in range(W * H)) for c in range(4))
    return (header + struct.pack(">I", 0) + struct.pack(">I", 0)
            + struct.pack(">I", len(lm)) + lm + composite)


class PhotoshopEncodingTest(unittest.TestCase):
    def test_rewrite_matches_working_master_encoding(self):
        raw = _raw_psd()
        with self.assertRaises(ValueError):
            psd_photoshop.validate_psd_encoding(raw)
        new = psd_photoshop.rewrite(raw)
        summary = psd_photoshop.validate_psd_encoding(new)
        self.assertEqual(summary["channels"], "rle")
        self.assertEqual(summary["composite"], "rle")
        self.assertEqual(summary["layers"], 3)

    def test_rewrite_is_pixel_identical(self):
        raw = _raw_psd()
        a = psd_photoshop._parse(raw, 0)
        b = psd_photoshop._parse(psd_photoshop.rewrite(raw), 1)
        for la, lb in zip(a["layers"], b["layers"]):
            self.assertEqual(la.planes, lb.planes)
        self.assertEqual(a["composite_planes"], b["composite_planes"])

    def test_to_raw_round_trip(self):
        raw = _raw_psd()
        self.assertEqual(psd_photoshop.to_raw(raw), raw)
        back = psd_photoshop.to_raw(psd_photoshop.rewrite(raw))
        a = psd_photoshop._parse(raw, 0)
        b = psd_photoshop._parse(back, 0)
        for la, lb in zip(a["layers"], b["layers"]):
            self.assertEqual(la.planes, lb.planes)
        self.assertEqual(a["composite_planes"], b["composite_planes"])



    def test_luni_blocks_carry_length_field(self):
        # Regression for the v3 blank import: _luni once omitted the
        # 4-byte data-length field, so Ch read the Unicode character
        # count as the block length, derailed on the name bytes and
        # rejected the whole PSD (puppet imported with no artwork).
        new = psd_photoshop.rewrite(_raw_psd())
        d = psd_photoshop._parse(new, 1)
        for layer in d["layers"]:
            raw = layer.addl_raw
            self.assertEqual(raw[:4], b"8BIM")
            self.assertEqual(raw[4:8], b"luni")
            sz, = struct.unpack(">I", raw[8:12])
            cnt, = struct.unpack(">I", raw[12:16])
            self.assertEqual(sz, 4 + 2 * cnt)
            self.assertEqual(raw[16:16 + 2 * cnt].decode("utf-16-be"),
                             layer.name)

    def test_validate_rejects_lengthless_luni(self):
        import psd_photoshop as pp
        orig = pp._luni

        def bad_luni(name):
            body = struct.pack(">I", len(name)) + name.encode("utf-16-be")
            blk = b"8BIM" + b"luni" + body
            if len(blk) % 2:
                blk += b"\x00"
            return blk

        pp._luni = bad_luni
        try:
            broken = pp.rewrite(_raw_psd())
        finally:
            pp._luni = orig
        with self.assertRaises(ValueError):
            pp.validate_psd_encoding(broken)


if __name__ == "__main__":
    unittest.main()
