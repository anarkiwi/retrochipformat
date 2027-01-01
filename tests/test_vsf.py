"""VICE snapshots built module by module."""

import pytest

from retrochipformat import FormatError, identify, vsf

HEADER = b"VICE Snapshot File\x1a\x02\x00" + b"C64SC".ljust(16, b"\0")
RELEASE = b"VICE Version\x1a\x03\x0a\0\0" + bytes(4)


def _module(name, major, minor, body):
    size = (22 + len(body)).to_bytes(4, "little")
    return name.ljust(16, b"\0") + bytes((major, minor)) + size + body


@pytest.mark.parametrize("release", [b"", RELEASE])
def test_modules(release):
    data = HEADER + release + _module(b"MAINCPU", 1, 2, b"abc") + _module(b"SID", 1, 5, b"")
    found = vsf.read(data)
    assert found.machine == "C64SC" and [*found.modules] == ["MAINCPU", "SID"]
    assert found.modules["MAINCPU"] == ("MAINCPU", 1, 2, b"abc")
    assert identify(data) == "vsf"
    for damage in (data[:-1], data[:20], data + bytes(22)):
        with pytest.raises(FormatError):
            vsf.read(damage)


def test_cia():
    body = bytes(range(48))
    chip = vsf.chip(vsf.Module("CIA1", 2, 5, body))
    assert (chip["pra"], chip["ta"], chip["tb_latch"]) == (0, 0x0504, 0x1312)
    assert chip["tod"] == (8, 9, 10, 11) and chip["tod_alarm"] == (23, 24, 25, 26)
    assert (chip["icr"], chip["ta_state"], chip["irq"]) == (20, 0x2A29, 47)


def test_vic():
    body = bytearray(0x759)
    body[0], body[0x22], body[0x49] = vsf.MODELS["ntsc_8562"], 6, 200
    body[0x6F9 + 12 + 4 : 0x6F9 + 12 + 8] = b"\x3f\x3e\0\x01"
    chip = vsf.chip(vsf.Module("VIC-II", 1, 3, bytes(body)))
    assert (chip["model"], chip["regs"][0x21], chip["raster_line"]) == (4, 6, 200)
    assert len(chip["sprites"]) == 8 and len(chip["colour"]) == 1024
    assert {k: chip["sprites"][1][k] for k in ("mc", "mcbase", "exp_flop")} == {
        "mc": 0x3F,
        "mcbase": 0x3E,
        "exp_flop": 1,
    }


def test_sids_and_reu():
    assert vsf.chip(vsf.Module("SID", 1, 5, bytes(range(36))))["sid_regs"][0] == 4
    extra = vsf.chip(vsf.Module("SID3", 1, 5, b"\x20\xd4" + bytes(32)))
    assert extra["base"] == 0xD420
    reu = vsf.chip(vsf.Module("REU1764", 0, 0, b"\0\x02\0\0" + bytes(16) + b"ram"))
    assert reu["size_kb"] == 512 and reu["ram"] == b"ram"


@pytest.mark.parametrize(
    "module", [("DRIVE", 1, 0, b""), ("CIA1", 2, 6, bytes(48)), ("CIA2", 2, 2, bytes(47))]
)
def test_unknown_modules_are_refused(module):
    with pytest.raises(FormatError):
        vsf.chip(vsf.Module(*module))
