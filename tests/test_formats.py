"""The format modules, on images laid out byte by byte."""

import numpy as np
import pytest

from retrochipformat import FormatError, ay, crt, layout, t64, tap

CRT = (
    b"C64 CARTRIDGE   \0\0\0\x40\x01\x01\0\x05\0\x01\x02\0\0\0\0\0".ljust(0x20, b"\0")
    + b"OCEAN".ljust(0x20, b"\0")
    + b"CHIP\0\0\0\x13\0\0\0\x01\x80\0\0\x03abc"
    + b"CHIP\0\0\0\x12\0\x02\0\x02\xa0\0\0\x02de"
)


def test_crt():
    cart = crt.read(CRT)
    assert cart[:4] == (crt.HW_TYPES["ocean"], 0, 1, "OCEAN")
    assert (cart.version, cart.subtype, cart.magic) == (0x0101, 2, crt.MAGICS[0])
    assert cart.chips == (
        crt.Chip(crt.KINDS["rom"], 1, 0x8000, b"abc"),
        crt.Chip(crt.KINDS["flash"], 2, 0xA000, b"de"),
    )
    assert crt.write(cart) == CRT
    chips = layout("crt").read(CRT)["chips"]
    assert [c["data"] for c in chips] == [c.data for c in cart.chips]


def test_crt_packets_with_wrong_lengths():
    short = CRT.replace(b"CHIP\0\0\0\x13", b"CHIP\0\0\0\x10")
    assert crt.read(short).chips == crt.read(CRT).chips
    for damage in (CRT[:-1], CRT + b"CHIP", CRT[:0x40] + b"CHOP" + CRT[0x44:], CRT[:0x30]):
        with pytest.raises(FormatError):
            crt.read(damage)
    for length in (0x20, 0x1000):
        with pytest.raises(FormatError):
            crt.read(CRT[:0x10] + length.to_bytes(4, "big") + CRT[0x14:])


def test_crt_of_another_machine():
    data = b"VIC20 CARTRIDGE " + CRT[16:]
    assert crt.write(crt.read(data)) == data


def _t64(rows, body, slots=None):
    at = 0x40 + 32 * len(rows)
    head = layout("t64").records["header"].pack(slots=len(rows) if slots is None else slots)
    entry = layout("t64").records["entry"]
    entries = [
        entry.pack(kind=k, file_type=0x82, start=s, end=e, offset=at + o, name=n.ljust(16))
        for k, s, e, o, n in rows
    ]
    return head + b"".join(entries) + body


def test_t64_trusts_gaps_over_end_addresses():
    rows = [
        (1, 0x0801, 0x0804, 0, b"GOOD"),
        (1, 0x1000, 0xC3C6, 4, b"BOGUS END"),
        (3, 0, 0, 2, b"SNAPSHOT"),
        (1, 0x2000, 0, 6, b"NO END"),
    ]
    files = t64.read(_t64(rows, b"abcdefgh", slots=30))
    assert [(f.name, f.data) for f in files] == [
        (b"GOOD", b"abc"),
        (b"BOGUS END", b"ef"),
        (b"NO END", b"gh"),
    ]
    assert files[1][1:3] == (0x1000, 0xC3C6)
    with pytest.raises(FormatError):
        t64.read(b"C65" + bytes(61))


def test_p00():
    target = layout("p00")
    data = target.records["header"].pack(name=b"CRISIS") + b"\x01\x08xyz"
    assert data.startswith(b"C64File\0CRISIS\0") and len(data) == 26 + 5
    node = target.read(data)
    assert node["name"].rstrip(b"\0") == b"CRISIS" and node["data"] == b"\x01\x08xyz"


def test_a78():
    target = layout("a78")
    data = bytearray(0x80) + b"rom!"
    data[1:10], data[0x34], data[0x36], data[0x38] = b"ATARI7800", 4, 0x42, 10
    node = target.read(data)
    flags = {name for name, mask in target.bits["cart_type"].items() if node["cart_type"] & mask}
    assert node["rom"] == b"rom!" and flags == {"supergame", "pokey_450"}
    assert node["controllers"] == (0, target.values["controllers"]["savekey"])


def test_vectrex():
    data = b"g GCE 1998\x80\xfd\x0d" + bytes(20)
    node = layout("vec").read(data)
    assert node["year"] == b"1998" and node["music"] == 0xFD0D
    for wrong in (b"g GCX" + data[5:], data[:10] + data[11:]):
        with pytest.raises(FormatError):
            layout("vec").read(wrong)


def _ay(blocks=((0x8000, 3, b"abc"), (0xFFFE, 3, b"xyz")), init=0):
    """One song: header, song, data, points, blocks with their end mark, name, block bytes."""
    rec = layout("ay").records
    table, body, points, rows = 20, 24, 38, 44
    name = rows + 6 * len(blocks) + 2
    at, packed, tail = name + 5, b"", b""
    for i, (start, size, code) in enumerate(blocks):
        packed += rec["block"].pack(rows + 6 * i, start=start, size=size, data_at=at + len(tail))
        tail += code
    return (
        rec["header"].pack(songs_at=table)
        + rec["song"].pack(table, name_at=name, data_at=body)
        + rec["data"].pack(body, length=500, register=7, points_at=points, blocks_at=rows)
        + rec["points"].pack(points, stack=0xF000, init=init, play=0x8003)
        + packed
        + b"\0\0TUNE\0"
        + tail
    )


def test_ay():
    songs = ay.read(_ay())
    song = songs[0]
    assert len(songs) == 1
    assert (song.name, song.length, song.register, song.stack) == ("TUNE", 500, 7, 0xF000)
    assert (song.init, song.play) == (0x8000, 0x8003)
    assert song.blocks == ((0x8000, b"abc"), (0xFFFE, b"xy"))
    assert ay.read(_ay(init=0x9000))[0].init == 0x9000


def test_ay_damage():
    for data in (_ay(blocks=()), b"ZXAYEMUX" + _ay()[8:], _ay()[:30], _ay()[:-6]):
        with pytest.raises(FormatError):
            ay.read(data)


def _tap(version, body, length=None, magic=b"C64-TAPE-RAW", video=0):
    size = len(body) if length is None else length
    return magic + bytes((version, 0, video, 0)) + size.to_bytes(4, "little") + bytes(body)


def test_tap_versions():
    body = [0x30, 0, 1, 2, 0, 0x42]
    assert tap.read(_tap(0, body)).durations.tolist() == [384, 2048, 8, 16, 2048, 528]
    one = tap.read(_tap(1, body))
    assert one.durations.tolist() == [384, 0x000201, 528] and tap.full_waves(one) is one.durations
    half = tap.read(_tap(2, [1, 2, 3]))
    assert tap.full_waves(half).tolist() == [24, 24]
    assert tap.read(_tap(1, [5], length=99)).durations.tolist() == [40]
    assert tap.read(_tap(1, [5, 6], length=1)).durations.tolist() == [40]


@pytest.mark.parametrize("version", [1, 2])
@pytest.mark.parametrize("platform, magic", [(0, b"C64"), (1, b"C64"), (2, b"C16")])
def test_tap_round_trip(version, platform, magic):
    cycles = np.array([8, 2040, 2041, 2048, 1, 0xFFFFFF, 0x010000, 16])
    data = tap.write(tap.Tap(version, platform, 1, cycles))
    back = tap.read(data)
    assert back[:3] == (version, platform, 1) and back.durations.tolist() == cycles.tolist()
    assert tap.write(back) == data and data[:3] == magic


def test_tap_version_0_rounds_and_overflows():
    data = tap.write(tap.Tap(0, 0, 0, [1, 12, 20, 2040, 2041]))
    assert list(data[20:]) == [1, 2, 2, 255, 0]


def test_tap_refusals():
    for data in (_tap(3, []), _tap(1, [], video=9), _tap(1, [7, 0, 1, 2]), b"C64-TAPE-RAW"):
        with pytest.raises(FormatError):
            tap.read(data)
    for version, cycles in ((3, [8]), (1, [0]), (1, [1 << 24])):
        with pytest.raises(FormatError):
            tap.write(tap.Tap(version, 0, 0, cycles))
    empty = tap.read(_tap(2, []))
    assert tap.full_waves(empty).size == 0
