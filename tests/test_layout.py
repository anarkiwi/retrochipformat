"""The layout engine: field types, parts and what it refuses."""

import numpy as np
import pytest

from retrochipformat import FormatError, Layout, identify, layout, load, names

DEMO = """
endian = "little"
[record.header]
size = 12
[record.header.fields]
magic = [0, "4s", ["SAVE", "LOAD"]]
version = [4, "s8"]
rows = [6, "u16"]
text_at = [8, "rel16"]
[record.header.parts]
entries = { record = "entry", count = "rows+1", step = "length" }
text = { bytes = "text", at = "text_at" }
[record.entry]
size = 4
[record.entry.fields]
length = [0, "u16"]
colours = [2, "u8[2]"]
[constants]
end = ["2s", "OK"]
pair = ["u16[2]", [1, 2]]
"""


@pytest.fixture(name="demo")
def _demo(tmp_path):
    path = tmp_path / "demo.toml"
    path.write_text(DEMO, "utf-8")
    return load(path)


def test_reads_fields_and_parts(demo):
    data = b"LOAD\xff\0\x01\0\x0c\0\0\0" + b"\x06\0\x01\x02??" + b"\x04\0\x03\x04" + b"end\0x"
    node = demo.read(data)
    assert demo.name == "demo" and node["magic"] == b"LOAD" and node["version"] == -1
    assert [(e.at, e["colours"]) for e in node["entries"]] == [(12, (1, 2)), (18, (3, 4))]
    assert node["text_at"] == 20 and node["text"] == b"\x03\x04end"


def test_constants_and_step_terms(tmp_path, demo):
    assert demo.constant("end") == b"OK" and demo.constant("pair") == (1, 2) and not demo.extra
    path = tmp_path / "gap.toml"
    path.write_text(DEMO.replace('step = "length"', 'step = "length+2"'), "utf-8")
    data = b"LOAD\0\0\x01\0\0\0\0\0" + b"\x04\0\x01\x02??" + b"\x04\0\x03\x04"
    assert [e.at for e in load(path).read(data)["entries"]] == [12, 18]


def test_packs_what_it_unpacks(demo):
    header, entry = demo.records["header"], demo.records["entry"]
    data = header.pack(at=100, version=-2, rows=3, text_at=90)
    assert data == b"SAVE\xfe\0\x03\0" + (90 - 108).to_bytes(2, "little", signed=True) + b"\0\0"
    assert header.unpack(b"\0" * 100 + data, 100)["text_at"] == 90
    assert entry.pack() == bytes(4) and entry.pack(colours=(8, 9)) == b"\0\0\x08\x09"


def test_pack_refuses_bad_values(demo):
    header = demo.records["header"]
    for values in ({"magic": b"NOPE"}, {"rows": 1 << 16}, {"colour": 1}):
        with pytest.raises(FormatError):
            header.pack(**values)
    with pytest.raises(FormatError, match="longer"):
        layout("p00").records["header"].pack(name=bytes(17))


def test_dtype_matches_unpack(demo):
    entry = demo.records["entry"]
    data = b"\x01\x02\x03\x04\x05\x06\x07\x08"
    rows = np.frombuffer(data, entry.dtype())
    for i, row in enumerate(rows):
        want = entry.unpack(data, 4 * i)
        assert row["length"] == want["length"] and tuple(row["colours"]) == want["colours"]
    assert layout("crt").records["header"].dtype().itemsize == 64


@pytest.mark.parametrize(
    "data",
    [
        b"SAVE",
        b"SAVX" + bytes(40),
        b"SAVE\0\0\0\0\x0c\0\0\0\0\0\0\0",
        b"SAVE\0\0\x05\0\x04\0\0\0\x04\0\0\0",
        b"SAVE\0\0\0\0\xff\x7f\0\0\x04\0\0\0",
    ],
)
def test_read_is_strict(demo, data):
    with pytest.raises(FormatError):
        demo.read(data)


@pytest.mark.parametrize(
    "old, new",
    [
        ('"s8"', '"f8"'),
        ("colours = ", "at = "),
        ('[6, "u16"]', '[3, "u16"]'),
        ('[6, "u16"]', '[11, "u16"]'),
        ('["SAVE", "LOAD"]', '"SAV"'),
        ('"rel16"', '"rel16[2]"'),
        ("rows+1", "lines"),
        ('step = "length"', 'step = "lenght"'),
        ('step = "length"', 'step = "length-1"'),
        ('step = "length"', 'stop = "length+1"'),
        ('["2s", "OK"]', '["3s", "OK"]'),
        ('step = "length"', 'stride = "length"'),
        ('record = "entry"', 'record = "row"'),
        ('bytes = "text"', 'bytes = "text", record = "entry"'),
        ("entries =", "rows ="),
        ('record = "entry"', 'record = "header"'),
    ],
)
def test_bad_layouts_are_refused(tmp_path, old, new):
    assert DEMO.count(old) >= 1
    path = tmp_path / "bad.toml"
    path.write_text(DEMO.replace(old, new, 1), "utf-8")
    with pytest.raises(FormatError):
        load(path)


def test_packaged_layouts():
    assert names() == tuple(
        "a78 ay cbmdos crt g64 gcr imd kryoflux mfm nib p00 p64 scp t64 tap vec vsf".split()
    )
    for name in names():
        target = layout(name)
        assert isinstance(target, Layout) and target.source.startswith("http")
        fields = {f for r in target.records.values() for f in r.fields}
        assert {*target.values, *target.bits} <= fields
    assert layout("cbmdos").extra.keys() == {"disk"} and not layout("crt").extra
    with pytest.raises(KeyError):
        layout("../layout")


def test_identify_prefers_the_longest_signature():
    for name in {*names()} - {"cbmdos", "gcr", "kryoflux", "mfm"}:
        header = layout(name).root
        assert identify(header.pack()) == name
    assert identify(b"C64S tape image file") == "t64"
    assert identify(b"") is None and identify(b"nothing") is None
