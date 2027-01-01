"""CBM DOS disk images: geometry, directory, free sectors and files of D64, D71 and D81.

Images may be followed by one error byte per sector, which nothing here reads or changes.
"""

from itertools import accumulate
from typing import NamedTuple

from .layout import FormatError, Node, layout

SECTOR = 256
_LAYOUT = layout("cbmdos")
_ENTRY = _LAYOUT.records["entry"]
#: File types by name, and the flags beside them in a directory entry's ``file_type``.
FILE_TYPES, FLAGS = _LAYOUT.values["file_type"], _LAYOUT.bits["file_type"]
_TYPE_MASK, _PAD = 0x0F, b"\xa0"
_SLOTS = range(2, SECTOR, 32)
_BODY = SECTOR - 2


class Geometry:
    """A disk's layout: ``sectors`` holds each track's sector count, track 1 first."""

    def __init__(self, name, table):
        self.name, self.table = name, table
        self.sectors = tuple(n for tracks, n in table["zones"] for _ in range(tracks))
        self.directory = tuple(table["directory"])
        self._starts = (0, *accumulate(self.sectors))
        self.reserved = frozenset({self.directory[0], *table.get("reserved", ())})

    @property
    def blocks(self) -> int:
        """Sectors on the disk."""
        return self._starts[-1]

    def offset(self, track, sector) -> int:
        """Position of a sector in the image."""
        if not 1 <= track <= len(self.sectors) or not 0 <= sector < self.sectors[track - 1]:
            raise FormatError(f"{self.name}: no sector T{track}S{sector}")
        return (self._starts[track - 1] + sector) * SECTOR

    def bam(self, track) -> tuple[int, int, int]:
        """Positions of ``track``'s free count and bitmap, and the bitmap's length."""
        for row in self.table["bam"]:
            first, last = row["tracks"]
            if first <= track <= last:
                count, bitmap = (
                    self.offset(*at) + start + step * (track - first)
                    for at, start, step in (row["count"], row["bitmap"])
                )
                return count, bitmap, row["bytes"]
        raise FormatError(f"{self.name}: no BAM of track {track}")

    @property
    def label(self) -> int:
        """Position of the disk's name."""
        return self.offset(self.directory[0], 0) + self.table["label"]


def _geometries():
    tables = _LAYOUT.extra["disk"]
    for name, table in tables.items():
        yield name, Geometry(name, tables.get(table.get("base"), {}) | table)


GEOMETRIES = dict(_geometries())
_BY_SIZE = {g.blocks * size: g for g in GEOMETRIES.values() for size in (SECTOR, SECTOR + 1)}


class Directory(NamedTuple):
    """A disk's label, as stored without padding, its free sectors and directory entries."""

    name: bytes
    disk_id: bytes
    dos_type: bytes
    blocks_free: int
    entries: tuple[Node, ...]


class File(NamedTuple):
    """A file's directory entry and bytes, with ``error`` set where its chain broke."""

    entry: Node
    data: bytes
    error: str


def geometry_of(data) -> Geometry:
    """The geometry of an image, which its size gives."""
    if len(data) not in _BY_SIZE:
        raise FormatError(f"not a disk image: {len(data)} bytes")
    return _BY_SIZE[len(data)]


def _geometry(data, geometry):
    if geometry is None:
        return geometry_of(data)
    if len(data) < geometry.blocks * SECTOR:
        raise FormatError(f"{geometry.name}: {len(data)} bytes")
    return geometry


def chain(data, geometry, track, sector):
    """``(positions, error)`` of the sectors linked from ``track`` and ``sector``, up to the
    last or to a link that loops or leaves the disk."""
    found = {}
    while track:
        try:
            at = geometry.offset(track, sector)
        except FormatError as error:
            return list(found), str(error)
        if at in found:
            return list(found), f"sector chain loops at T{track}S{sector}"
        found[at] = None
        track, sector = data[at], data[at + 1]
    return list(found), ""


def _body(data, at):
    """A sector's bytes. The last one's link gives its last used index, below 2 meaning all."""
    last = data[at + 1] if data[at] == 0 and data[at + 1] > 1 else SECTOR - 1
    return bytes(data[at + 2 : at + last + 1])


def _slots(data, geometry, strict=False):
    sectors, error = chain(data, geometry, *geometry.directory)
    if strict and error:
        raise FormatError(f"no directory: {error}")
    return [_ENTRY.unpack(data, at + slot) for at in sectors for slot in _SLOTS]


def entries(data, geometry=None) -> tuple[Node, ...]:
    """The used directory entries in order, and deleted ones that still have a name."""
    rows = _slots(data, _geometry(data, geometry))
    return tuple(row for row in rows if row["file_type"] or any(row["name"]))


def read_directory(data, geometry=None) -> Directory:
    """The label, free sectors and entries of a disk image."""
    geom = _geometry(data, geometry)
    at = geom.label
    name, disk_id, dos = (
        bytes(data[at + lo : at + hi]).rstrip(_PAD) for lo, hi in ((0, 16), (18, 20), (21, 23))
    )
    tracks = (t for t in range(1, len(geom.sectors) + 1) if t not in geom.reserved)
    return Directory(
        name, disk_id, dos, sum(data[geom.bam(t)[0]] for t in tracks), entries(data, geom)
    )


def read_file(data, entry, geometry=None) -> File:
    """The file of directory ``entry``, as far as its chain can be followed."""
    sectors, error = chain(data, _geometry(data, geometry), entry["track"], entry["sector"])
    return File(entry, b"".join(_body(data, at) for at in sectors), error)


def file_type(entry) -> int:
    """A directory entry's type without its flags."""
    return entry["file_type"] & _TYPE_MASK


def read_files(data, geometry=None) -> tuple[File, ...]:
    """The closed files of the known types, other than deleted ones, in directory order."""
    geom = _geometry(data, geometry)
    return tuple(
        read_file(data, entry, geom)
        for entry in entries(data, geom)
        if entry["file_type"] & FLAGS["closed"] and 0 < file_type(entry) < len(FILE_TYPES)
    )


def _padded(name):
    if len(name) > 16:
        raise FormatError("a name is at most 16 bytes")
    return bytes(name).ljust(16, _PAD)


def _set_free(image, geometry, track, mask):
    count, bitmap, size = geometry.bam(track)
    image[count] = mask.bit_count()
    image[bitmap : bitmap + size] = mask.to_bytes(size, "little")


def new(geometry, name, disk_id) -> bytearray:
    """An empty formatted disk. ``name`` and the two-byte ``disk_id`` are PETSCII."""
    geom = GEOMETRIES[geometry] if isinstance(geometry, str) else geometry
    table = geom.table
    if len(disk_id) != 2:
        raise FormatError("a disk ID is two bytes")
    image = bytearray(geom.blocks * SECTOR)
    track, first = geom.directory
    head = geom.offset(track, 0)
    image[head : head + 4] = bytes(table["start"])
    label = _padded(name) + 2 * _PAD + disk_id + _PAD + table["dos"].encode()
    image[geom.label : geom.label + table["label_size"]] = label.ljust(table["label_size"], _PAD)
    for *at, start, flags in table.get("bam_start", ()):
        at = geom.offset(*at)
        image[at : at + 7] = bytes(start) + disk_id + bytes((flags,))
    image[geom.offset(track, first) + 1] = 0xFF
    for number, count in enumerate(geom.sectors, 1):
        free = (1 << count) - 1
        if number == track:
            free &= -2 << first
        elif number in geom.reserved:
            free = 0
        _set_free(image, geom, number, free)
    return image


def _free(image, geometry):
    """``{track: bitmap}`` of free sectors, whose counts must agree."""
    masks = {}
    for track, sectors in enumerate(geometry.sectors, 1):
        count, bitmap, size = geometry.bam(track)
        mask = int.from_bytes(image[bitmap : bitmap + size], "little") & ((1 << sectors) - 1)
        if mask.bit_count() != image[count]:
            raise FormatError(f"invalid BAM count on track {track}")
        masks[track] = mask
    return masks


def _allocate(masks, geometry, track, sector, step):
    """Take the free sector ``step`` after ``sector``, or the next after it, wrapping once."""
    if not masks[track]:
        raise FormatError("disk full")
    count, start = geometry.sectors[track - 1], sector + step
    if start >= count:
        start = max(0, start - count - 1)
    available = (masks[track] & (-1 << start)) or masks[track]
    bit = available & -available
    masks[track] ^= bit
    return bit.bit_length() - 1


def _reserve(masks, geometry, count):
    """``count`` sectors outward from the directory, its nearer side with space first."""
    middle, step = geometry.directory[0], geometry.table["interleave"]
    sides = [range(middle - 1, 0, -1), range(middle + 1, len(masks) + 1)]
    near = [next((abs(t - middle) for t in side if masks[t]), len(masks) + 1) for side in sides]
    if near[1] < near[0]:
        sides.reverse()
    taken = []
    for side in sides:
        sector = 0
        for track in side:
            while masks[track] and len(taken) < count:
                sector = _allocate(masks, geometry, track, sector, step if taken else 0)
                taken.append((track, sector))
    if len(taken) < count:
        raise FormatError("disk full")
    return taken


def write_file(image, name, data, kind="prg", geometry=None) -> bytearray:
    """Save ``data`` in the bytearray ``image`` as the drive's DOS would, and return it.

    ``kind`` is ``"prg"``, ``"seq"`` or ``"usr"``. Past the file's end, its last sector keeps
    the one before's bytes, which share its buffer. An image that cannot take the file is left
    as it was.
    """
    geom, table = _geometry(image, geometry), _LAYOUT.values["file_type"]
    if kind not in ("prg", "seq", "usr"):
        raise FormatError(f"cannot write a file of type {kind}")
    if not data:
        raise FormatError("empty file")
    raw, slots = _padded(name), _slots(image, geom, strict=True)
    if any(slot["file_type"] and slot["name"] == raw for slot in slots):
        raise FormatError("file exists")
    masks = _free(image, geom)
    before = dict(masks)
    sectors = _reserve(masks, geom, -(-len(data) // _BODY))
    at = next((slot.at for slot in slots if not slot["file_type"]), None)
    if at is None:
        at = _extend(image, geom, masks, slots[-1].at - _SLOTS[-1])
    track, sector = sectors[0]
    image[at : at + _ENTRY.size] = _ENTRY.pack(
        file_type=FLAGS["closed"] | table[kind],
        track=track,
        sector=sector,
        name=raw,
        blocks=len(sectors),
    )
    buffer = bytearray(SECTOR)
    for i, where in enumerate(sectors):
        body = bytes(data[i * _BODY : (i + 1) * _BODY])
        link = sectors[i + 1] if i + 1 < len(sectors) else (0, len(body) + 1)
        buffer[: 2 + len(body)] = bytes(link) + body
        at = geom.offset(*where)
        image[at : at + SECTOR] = buffer
    for track, mask in masks.items():
        if mask != before[track]:
            _set_free(image, geom, track, mask)
    return image


def _extend(image, geometry, masks, last):
    """Link a new directory sector after the one at ``last``: the position of its first slot."""
    track = geometry.directory[0]
    sector = (last - geometry.offset(track, 0)) // SECTOR
    step = geometry.table["directory_interleave"]
    sector = _allocate(masks, geometry, track, sector, step)
    image[last : last + 2] = bytes((track, sector))
    at = geometry.offset(track, sector)
    image[at : at + SECTOR] = b"\0\xff".ljust(SECTOR, b"\0")
    return at + _SLOTS[0]
