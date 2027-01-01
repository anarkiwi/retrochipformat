"""CBM DOS images: geometry, allocation, directories and damaged chains."""

import pytest

from retrochipformat import FormatError, disk

SIZES = {"d64": 683, "d64-40": 768, "d64-42": 802, "d71": 1366, "d81": 3200}


@pytest.fixture(name="image", params=SIZES)
def _image(request):
    return disk.new(request.param, b"A DISK", b"ID")


def test_geometry(image):
    geom = disk.geometry_of(image)
    assert geom.blocks == SIZES[geom.name] and len(image) == geom.blocks * 256
    assert disk.geometry_of(bytes(len(image) + geom.blocks)) is geom
    assert geom.offset(len(geom.sectors), geom.sectors[-1] - 1) == len(image) - 256
    for track, sector in ((0, 0), (len(geom.sectors) + 1, 0), (1, geom.sectors[0]), (1, -1)):
        with pytest.raises(FormatError):
            geom.offset(track, sector)
    with pytest.raises(FormatError):
        geom.bam(0)
    with pytest.raises(FormatError):
        disk.geometry_of(image[:-1])
    with pytest.raises(FormatError):
        disk.read_directory(image[:-1], geom)


def test_known_offsets():
    d64, d71, d81 = (disk.GEOMETRIES[name] for name in ("d64", "d71", "d81"))
    assert d64.offset(18, 0) == 0x16500 and d64.label == 0x16590
    assert d64.bam(1) == (0x16504, 0x16505, 3)
    assert d71.bam(36) == (0x165DD, d71.offset(53, 0), 3)
    assert d81.offset(40, 0) == 0x61800 and d81.bam(41) == (0x61A10, 0x61A11, 5)


def test_new_disk(image):
    label = disk.read_directory(image)
    free = {"d64": 664, "d64-40": 749, "d64-42": 783, "d71": 1328, "d81": 3160}
    assert label.blocks_free == free[disk.geometry_of(image).name]
    assert (label.name, label.disk_id, label.entries) == (b"A DISK", b"ID", ())
    assert label.dos_type == (b"3D" if len(image) == 819200 else b"2A")


def test_files_round_trip(image):
    free = disk.read_directory(image).blocks_free
    files = {b"ONE": b"\x01\x08" + bytes(252), b"TWO": bytes(range(256)) * 20, b"THREE": b"x"}
    for name, kind in zip(files, ("prg", "seq", "usr")):
        disk.write_file(image, name, files[name], kind)
    found = disk.read_files(image)
    assert {f.entry["name"].rstrip(b"\xa0"): f.data for f in found} == files
    assert [disk.file_type(f.entry) for f in found] == [2, 1, 3]
    assert [f.entry["blocks"] for f in found] == [1, 21, 1]
    assert disk.read_directory(image).blocks_free == free - 23


def test_first_file_lands_where_the_drive_puts_it():
    image = disk.new("d64", b"", b"00")
    disk.write_file(image, b"F", bytes(600))
    entry = disk.entries(image)[0]
    assert (entry["track"], entry["sector"]) == (17, 0)
    at = disk.GEOMETRIES["d64"].offset(17, 0)
    assert tuple(image[at : at + 2]) == (17, 10)


def test_directory_grows_by_its_interleave():
    image = disk.new("d64", b"", b"00")
    for i in range(20):
        disk.write_file(image, b"F%d" % i, b"x")
    at = disk.GEOMETRIES["d64"].offset(18, 1)
    assert tuple(image[at : at + 2]) == (18, 4)
    assert len(disk.read_files(image)) == 20


def test_deleted_slots_are_used_again():
    image = disk.new("d81", b"", b"00")
    for name in (b"A", b"B"):
        disk.write_file(image, name, b"x")
    image[disk.entries(image)[0].at] = 0
    assert [e["name"][:1] for e in disk.entries(image)] == [b"A", b"B"]
    assert len(disk.read_files(image)) == 1
    disk.write_file(image, b"C", b"y")
    assert [e["name"][:1] for e in disk.entries(image)] == [b"C", b"B"]


def test_refused_files_leave_the_image_alone():
    image = disk.new("d64", b"", b"00")
    disk.write_file(image, b"F", b"x")
    before = bytes(image)
    bad = [(b"F", b"x", "prg"), (b"G", b"", "prg"), (b"G", b"x", "rel"), (b"G" * 17, b"x", "prg")]
    for args in (*bad, (b"G", bytes(254 * 664), "prg")):
        with pytest.raises(FormatError):
            disk.write_file(image, *args)
        assert image == before
    with pytest.raises(FormatError):
        disk.new("d64", b"", b"0")
    image[disk.GEOMETRIES["d64"].bam(3)[0]] = 1
    with pytest.raises(FormatError, match="track 3"):
        disk.write_file(image, b"G", b"x")


def test_a_full_directory_is_refused():
    image = disk.new("d64", b"", b"00")
    for i in range(144):
        disk.write_file(image, b"%d" % i, b"x")
    before = bytes(image)
    with pytest.raises(FormatError, match="full"):
        disk.write_file(image, b"MORE", b"x")
    assert image == before


def test_broken_chains_keep_what_was_read():
    image = disk.new("d64", b"", b"00")
    disk.write_file(image, b"F", b"x" * 600)
    at = disk.GEOMETRIES["d64"].offset(17, 10)
    for link, error in (((17, 0), "loops at T17S0"), ((99, 0), "no sector T99S0")):
        image[at : at + 2] = bytes(link)
        (found,) = disk.read_files(image)
        assert found.data == b"x" * 508 and error in found.error
    start = disk.GEOMETRIES["d64"].offset(18, 1)
    image[start : start + 2] = b"\x63\0"
    with pytest.raises(FormatError, match="directory"):
        disk.write_file(image, b"G", b"x")
