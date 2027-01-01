"""Disk track images, laid out byte by byte."""

from binascii import crc_hqx
from zlib import crc32

import numpy as np
import pytest

from retrochipformat import FormatError, disk, g64, identify, imd, layout, nib, p64, scp


def _words(*values, size=4):
    return b"".join(value.to_bytes(size, "little") for value in values)


# Halftracks 2, with zone 2, and 4, with a zone for each of its five bytes.
G64 = (
    b"GCR-1541\0\x03\x06\0"
    + _words(36, 0, 44)
    + _words(2, 0, 52)
    + (b"\x02\0\xff\x55".ljust(8, b"\0") + b"\x05\0abcde\0")
    + b"\x1b\xc0"
)


def test_g64():
    image = g64.read(G64)
    assert image.tracks == {
        (0, 2): g64.Track(b"\xff\x55", 2),
        (0, 4): g64.Track(b"abcde", b"\0\x01\x02\x03\x03"),
    }
    assert image[1:] == (6, 3, None) and identify(G64) == "g64"
    assert g64.write(image) == G64


def test_g71_and_growth():
    data = g64.write(g64.G64({(1, 3): g64.Track(b"ab", 0)}, track_size=1))
    assert data[:12] == b"GCR-1571\0\xa8\x02\0" and len(data) == 12 + 8 * 168 + 4
    assert data[12 + 4 * 85 : 12 + 4 * 86] == _words(12 + 8 * 168)
    assert g64.read(data).tracks == {(1, 3): g64.Track(b"ab", 0)}


def test_g64_ext():
    rows = bytes(range(16)) + bytes(32)
    data = G64[:36] + b"EXT\x01" + rows + G64[36:]
    data = data[:12] + _words(88, 0, 96, 2, 0, 104) + data[36:]
    image = g64.read(data)
    assert dict(image.ext[0]) == {
        "splice": 0x03020100,
        "write_area": 0x07060504,
        "bitcell_ns": 0x0B0A0908,
        "fill": 12,
        "reserved": 13,
        "format": 14,
        "extension": 15,
    }
    assert g64.write(image) == data
    assert g64.write(image._replace(ext=image.ext[:1])) == data
    assert g64.FORMATS["rapidlok"] == 5 and g64.EXTENSIONS["rapidlok_key"] == 4


@pytest.mark.parametrize(
    "data",
    [
        G64[:-1],
        G64[:30],
        G64[:8],
        b"GCR-1581" + G64[8:],
        G64[:8] + b"\x01" + G64[9:],
        G64[:9] + b"\xa9" + G64[10:] + bytes(2000),
        G64[:12] + _words(500) + G64[16:],
        G64[:36] + b"\xff\xff" + G64[38:],
    ],
)
def test_g64_refusals(data):
    with pytest.raises(FormatError):
        g64.read(data)


@pytest.mark.parametrize(
    "key, track",
    [
        ((0, 1), (b"a", 0)),
        ((0, 86), (b"a", 0)),
        ((2, 2), (b"a", 0)),
        ((0, 2), (b"a", 4)),
        ((0, 2), (b"abc", b"\0\0")),
        ((0, 2), (b"ab", b"\0\x04")),
        ((0, 2), (b"", b"\x01")),
        ((0, 2), (bytes(65536), 0)),
    ],
)
def test_g64_write_refusals(key, track):
    with pytest.raises(FormatError):
        g64.write(g64.G64({key: g64.Track(*track)}))


def _nib(table, size, version=3, flag=1):
    head = b"MNIB-1541-RAW" + bytes((version, 0, flag)) + bytes(table)
    body = b"".join(bytes([i + 1]) * size for i in range(len(table) // 2))
    return head.ljust(256, b"\0") + body


@pytest.mark.parametrize("captures", [1, 16])
def test_nib(captures):
    size = 0x2000 * captures
    data = _nib([2, 3, 3, 0x43], size)
    image = nib.read(data)
    assert image.entries == ((2, 3, b"\x01" * size), (3, 0x43, b"\x02" * size))
    assert image[1:] == (3, True) and identify(data) == "nib"
    assert image.entries[1].density & nib.FLAGS["no_sync"]
    assert nib.write(image) == data
    for damage in (data[: 256 + 0x2000 * 2 - 1], data[:255], b"X" + data[1:]):
        with pytest.raises(FormatError):
            nib.read(damage)


def test_nib_full_table():
    data = _nib([1, 0] * 120, 0x2000, flag=0)
    image = nib.read(data)
    assert len(image.entries) == 120 and nib.write(image) == data
    entry = image.entries[0]
    for entries in (
        (entry,) * 121,
        (entry._replace(halftrack=0),),
        (entry._replace(data=b"short"),),
        (entry, entry._replace(data=bytes(0x20000))),
    ):
        with pytest.raises(FormatError):
            nib.write(nib.Nib(entries))


def _scp(tracks, body, flags=1, revolutions=2, width=0, checksum=None):
    table = b"".join(_words(tracks.get(number, 0)) for number in range(168))
    total = sum(table + body) if checksum is None else checksum
    head = bytes((0x19, 0x04, revolutions, min(tracks), max(tracks), flags, width, 0, 1))
    return b"SCP" + head + _words(total) + table + body


FLUX = b"TRK\x03" + _words(70010, 3, 28, 300, 1, 34) + b"\0\x0a\0\0\x11\x70" + b"\x01\x2c"


def test_scp():
    data = _scp({3: 0x2B0}, FLUX)
    image = scp.read(data)
    assert image[1:] == (4, scp.FLAGS["indexed"], 0, 1, 0x19, 16) and [*image.tracks] == [3]
    first, second = image.tracks[3].revolutions
    assert (first.ticks, second.ticks, image.tracks[3].splice) == (70010, 300, 0)
    assert scp.intervals(first.words).tolist() == [10, 0x10000 + 0x1170]
    assert scp.intervals(second.words).tolist() == [300]
    assert scp.write(image) == data and identify(data) == "scp"


def test_scp_splices():
    splices = bytes(4 * 3) + _words(777) + bytes(4 * 164)
    chunks = b"ABCD" + _words(2) + b"xx" + b"WRSP" + _words(676) + bytes(4) + splices
    data = _scp({3: 0x2B0 + 8 + len(chunks)}, b"EXTS" + _words(len(chunks)) + chunks + FLUX)
    image = scp.read(data)
    assert image.tracks[3].splice == 777
    plain = b"EXTS" + _words(684) + chunks[10:] + FLUX
    assert scp.write(image) == _scp({3: 0x2B0 + 692}, plain)
    assert scp.read(data.replace(b"WRSP", b"WRSQ")).tracks[3].splice == 0


def test_scp_flags_on_writing():
    image = scp.read(_scp({3: 0x2B0}, FLUX, flags=0x31))
    assert scp.write(image) == _scp({3: 0x2B0}, FLUX, flags=0x11, checksum=0)


def test_scp_words_of_8_bits():
    data = _scp({0: 0x2B0}, b"TRK\0" + _words(261, 2, 16) + b"\0\x05", revolutions=1, width=8)
    image = scp.read(data)
    assert scp.intervals(image.tracks[0].revolutions[0].words).tolist() == [261]
    assert scp.write(image) == data


def test_scp_flux_words():
    assert scp.encode([5, 65535, 65537, 65536]).tobytes() == b"\0\5\xff\xff\0\0\0\1\0\0\0\1"
    assert scp.encode([]).size == 0 and scp.intervals(scp.encode([])).size == 0
    joined = np.concatenate([scp.encode([7])[:0], np.zeros(1, ">u2"), scp.encode([7])])
    assert scp.intervals(joined).tolist() == [65543]
    with pytest.raises(FormatError):
        scp.encode([0])


def test_scp_refusals():
    good = _scp({3: 0x2B0}, FLUX)
    for data in (
        good[:-1],
        good[: 0x2B0 + 20],
        good[:0x2AF],
        b"SCQ" + good[3:],
        good.replace(b"TRK", b"TRX"),
        _scp({3: 0x2B0}, FLUX, flags=0x41),
        _scp({3: 0x2B0}, FLUX, width=12),
    ):
        with pytest.raises(FormatError):
            scp.read(data)
    one = scp.Track((scp.Revolution(9, scp.encode([9])),))
    wide = scp.Track((scp.Revolution(9, np.array([1 << 20])),))
    for image in (
        scp.Scp({0: one, 1: scp.Track(one.revolutions * 2)}),
        scp.Scp({168: one}),
        scp.Scp({0: one}, width=12),
        scp.Scp({0: one}, flags=0x40),
        scp.Scp({0: wide}),
    ):
        with pytest.raises(FormatError):
            scp.write(image)
    assert scp.read(scp.write(scp.Scp({}))).tracks == {}


TEXT = b"IMD 1.18: 01/01/2000 00:00:00\r\nnote"
IMD = (
    (TEXT + b"\x1a")
    + (b"\x05\x00\x41\x03\x00" + b"\x01\x03\x02" + b"\0\0\x01")
    + (b"\x01" + bytes(range(128)) + b"\x04\xe5" + b"\0")
    + (b"\x02\x01\x80\x02\xff" + b"\x07\x09" + b"\x01\x04" + b"\x80\0\0\x01")
    + (b"\x07" + bytes(range(1, 129)) + b"\x06\x11")
)


def test_imd():
    image = imd.read(IMD)
    first, second = image.tracks
    assert image.header == TEXT and identify(IMD) == "imd"
    assert first[:3] == (imd.MODES["mfm_250k"], 0, 1)
    assert first.sectors == (
        imd.Sector(1, 0, 0, 128, bytes(range(128))),
        imd.Sector(3, 0, 0, 128, b"\xe5" * 128, deleted=True),
        imd.Sector(2, 0, 1, 128, None),
    )
    assert second[:3] == (imd.MODES["fm_250k"], 1, 0)
    assert second.sectors == (
        imd.Sector(7, 1, 0, 128, bytes(range(1, 129)), deleted=True, error=True),
        imd.Sector(9, 4, 0, 256, b"\x11" * 256, error=True),
    )
    assert imd.write(image) == IMD


def test_imd_sizes():
    def sizes(*values):
        sectors = tuple(imd.Sector(1, 0, 0, size, b"z" * size) for size in values)
        return imd.write(imd.Imd(b"IMD ", (imd.Track(0, 0, 0, sectors),)))[5:]

    assert sizes() == b"\0\0\0\0\xff"
    assert sizes(16384) == b"\0\0\0\x01\x07" + b"\x01" + b"\x02z"
    assert sizes(300) == b"\0\0\0\x01\xff" + b"\x01" + b"\x2c\x01" + b"\x02z"
    assert sizes(0) == b"\0\0\0\x01\xff" + b"\x01" + b"\0\0" + b"\x01"
    with pytest.raises(FormatError):
        sizes(65536)


@pytest.mark.parametrize(
    "data",
    [
        IMD[:-1],
        IMD[:40],
        TEXT,
        b"IMX" + IMD[3:],
        b"IMD \x1a" + b"\0\0\0\x01\x08\x01\x02z",
        b"IMD \x1a" + b"\0\0\0\x01\0\x01\x09z",
    ],
)
def test_imd_refusals(data):
    with pytest.raises(FormatError):
        imd.read(data)


def test_imd_write_refusals():
    sector = imd.Sector(1, 0, 0, 1, b"z")
    for header, head, row in (
        (b"IMG ", 0, sector),
        (b"IMD \x1a", 0, sector),
        (b"IMD ", 64, sector),
        (b"IMD ", 0, sector._replace(number=256)),
        (b"IMD ", 0, sector._replace(data=b"zz")),
    ):
        with pytest.raises(FormatError):
            imd.write(imd.Imd(header, (imd.Track(0, 0, head, (row,)),)))


def _p64(*chunks, flags=1):
    body = b"".join(
        tag + _words(len(data), crc32(data)) + data for tag, data in (*chunks, (b"DONE", b""))
    )
    return b"P64-1541" + _words(0, flags, len(body), crc32(body)) + body


def test_p64():
    data = _p64((b"HTP\x24", _words(7, 3) + b"abc"), (b"HTP\x83", _words(0, 0)), flags=3)
    image = p64.read(data)
    assert image.tracks == {(0, 36): p64.Pulses(7, b"abc"), (1, 3): p64.Pulses(0, b"")}
    assert image.flags == p64.FLAGS["write_protected"] | p64.FLAGS["double_sided"]
    assert p64.write(image) == data and identify(data) == "p64"
    assert p64.read(_p64((b"NOTE", b"x")) + b"more").tracks == {}


@pytest.mark.parametrize("size", [1, 11])
def test_p64_leftover_bytes_are_ignored(size):
    body = _p64((b"HTP\x24", _words(7, 3) + b"abc"))[24:] + b"\xff" * size
    data = b"P64-1541" + _words(0, 0, len(body), crc32(body)) + body
    assert p64.read(data).tracks == {(0, 36): p64.Pulses(7, b"abc")}


def test_p64_refusals():
    good = _p64((b"HTP\x24", _words(7, 3) + b"abc"))
    chunk = bytearray(good[24:])
    chunk[8] ^= 1
    resigned = good[:16] + _words(len(chunk), crc32(chunk)) + chunk
    short = good[24:-13]
    short = good[:16] + _words(len(short), crc32(short)) + short
    bad = (good[:-1], good[:40] + b"X" + good[41:], good[:20], b"P65" + good[3:], resigned, short)
    for data in bad:
        with pytest.raises(FormatError):
            p64.read(data)
    with pytest.raises(FormatError):
        p64.read(_p64((b"HTP\x24", _words(7, 4) + b"abc")))
    for key in ((2, 2), (0, 128)):
        with pytest.raises(FormatError):
            p64.write(p64.P64({key: p64.Pulses(0, b"")}))


def test_gcr_zones_are_those_of_a_d64():
    gcr = layout("gcr")
    firsts, sectors = gcr.constant("zone_first_track"), gcr.constant("zone_sectors")
    assert len({*gcr.constant("codes")}) == 16
    for track, count in enumerate(disk.GEOMETRIES["d64"].sectors, 1):
        zone = max(z for z in range(4) if firsts[z] <= track < (99, *firsts)[z])
        assert sectors[zone] == count
    header = gcr.records["header"].pack(checksum=0x12, sector=0, track=18, id2=0x42, id1=0x41)
    assert header == b"\x08\x12\0\x12BA\0\0" and gcr.records["data"].size == 260


def test_mfm_framing():
    mfm = layout("mfm")
    sync = bytes([mfm.constant("sync")] * mfm.constant("sync_count"))
    assert crc_hqx(sync, mfm.constant("crc_start")) == mfm.constant("crc_sync")
    row = bytes((0xFE, 39, 1, 10, 2))
    crc = crc_hqx(row, mfm.constant("crc_sync"))
    node = mfm.records["id"].unpack(row + crc.to_bytes(2, "big"))
    assert node["crc"] == crc and node["sector"] == 10
    assert mfm.records["id"].pack(**node) == row + crc.to_bytes(2, "big")


def test_kryoflux_blocks():
    stream = layout("kryoflux")
    data = b"\x0d\x02\x0c\0" + _words(4096, 17, 900)
    block = stream.read(data)
    assert block["kind"] == stream.values["kind"]["index"]
    assert dict(stream.read(block["payload"], "index")) == {
        "position": 4096,
        "sample_counter": 17,
        "index_counter": 900,
    }
    clock, divisor = stream.constant("sample_clock")
    assert clock / divisor == pytest.approx(24027428.5714285)
