"""ImageDisk images: the sectors of each track, with their IDs and how they read."""

from typing import NamedTuple

from .layout import FormatError, layout

_LAYOUT = layout("imd")
_HEADER, _TRACK = _LAYOUT.records["header"], _LAYOUT.records["track"]
_SECTOR, _KINDS = _LAYOUT.records["sector"], _LAYOUT.values["kind"]
_HEAD = _LAYOUT.bits["head"]
_EOF, _TABLE = bytes([_LAYOUT.constant("eof")]), _LAYOUT.constant("size_table")
#: The data rate and encoding of a track's ``mode``, by name.
MODES = _LAYOUT.values["mode"]
#: The sizes that a track whose sectors all have one gives by code.
SIZES = tuple(128 << code for code in range(8))


class Sector(NamedTuple):
    """A sector's ID, as read from the disk, and its bytes, ``None`` if they could not be read.

    ``deleted`` is set for a deleted data mark and ``error`` for a bad data CRC.
    """

    number: int
    cylinder: int
    head: int
    size: int
    data: bytes | None
    deleted: bool = False
    error: bool = False


class Track(NamedTuple):
    """A track's ``mode``, a value of :data:`MODES`, its position and its sectors in order."""

    mode: int
    cylinder: int
    head: int
    sectors: tuple[Sector, ...]


class Imd(NamedTuple):
    """An image: its text, which starts with ``IMD``, and tracks."""

    header: bytes
    tracks: tuple[Track, ...]


class _Reader:
    """Takes an image's bytes in order."""

    def __init__(self, data, at):
        self.data, self.at = data, at

    def take(self, size):
        """The next ``size`` bytes."""
        self.at += size
        if self.at > len(self.data):
            raise FormatError("the IMD image is truncated")
        return self.data[self.at - size : self.at]

    def sector(self, size):
        """The next sector's bytes, deleted data mark and error."""
        kind = self.take(_SECTOR.size)[0]
        if kind == _KINDS["unavailable"]:
            return None, False, False
        if kind not in _KINDS.values():
            raise FormatError(f"an IMD sector of kind {kind}")
        compressed, deleted, error = (bool(kind - 1 >> bit & 1) for bit in range(3))
        data = self.take(1) * size if compressed else self.take(size)
        return data, deleted, error

    def track(self):
        """The next track."""
        mode, cylinder, flags, count, code = _TRACK.unpack(self.take(_TRACK.size)).values()
        head = flags & _HEAD["number"]
        numbers = self.take(count)
        cylinders = self.take(count) if flags & _HEAD["cylinder_map"] else [cylinder] * count
        heads = self.take(count) if flags & _HEAD["head_map"] else [head] * count
        if code == _TABLE:
            table = self.take(2 * count)
            sizes = [low | high << 8 for low, high in zip(table[::2], table[1::2])]
        elif code < len(SIZES):
            sizes = [SIZES[code]] * count
        else:
            raise FormatError(f"an IMD sector size of {code}")
        ids = zip(numbers, cylinders, heads, sizes)
        return Track(mode, cylinder, head, tuple(Sector(*row, *self.sector(row[3])) for row in ids))


def read(data) -> Imd:
    """The text and tracks of IMD image ``data``."""
    data = bytes(data)
    _HEADER.unpack(data)
    header, found, _ = data.partition(_EOF)
    if not found:
        raise FormatError("no end to the IMD header")
    reader, tracks = _Reader(data, len(header) + 1), []
    while reader.at < len(data):
        tracks.append(reader.track())
    return Imd(header, tuple(tracks))


def _packed(sector):
    data = sector.data
    if data is None:
        return _SECTOR.pack(kind=_KINDS["unavailable"])
    if len(data) != sector.size:
        raise FormatError(f"sector {sector.number} has {len(data)} bytes, not {sector.size}")
    compressed = bool(data) and data.count(data[:1]) == len(data)
    kind = 1 + compressed + 2 * bool(sector.deleted) + 4 * bool(sector.error)
    return _SECTOR.pack(kind=kind) + (data[:1] if compressed else data)


def write(image: Imd) -> bytes:
    """``image`` as an IMD image, with sectors of one repeated byte compressed."""
    if not image.header.startswith(_HEADER.fields["magic"].allowed) or _EOF in image.header:
        raise FormatError("not the text of an IMD image")
    out = [image.header, _EOF]
    for mode, cylinder, head, sectors in image.tracks:
        if not 0 <= head <= _HEAD["number"]:
            raise FormatError(f"there is no head {head}")
        sizes = {sector.size for sector in sectors}
        code = SIZES.index(*sizes) if len(sizes) == 1 and sizes <= {*SIZES} else _TABLE
        try:
            numbers, cylinders, heads = (bytes(s[i] for s in sectors) for i in range(3))
            table = (
                b"".join(s.size.to_bytes(2, "little") for s in sectors) if code == _TABLE else b""
            )
        except (ValueError, OverflowError) as error:
            raise FormatError(f"cylinder {cylinder}: {error}") from error
        flags, maps = head, [numbers]
        if any(value != cylinder for value in cylinders):
            flags, maps = flags | _HEAD["cylinder_map"], [*maps, cylinders]
        if any(value != head for value in heads):
            flags, maps = flags | _HEAD["head_map"], [*maps, heads]
        row = {"mode": mode, "cylinder": cylinder, "head": flags, "count": len(sectors)}
        out += [_TRACK.pack(size_code=code, **row), *maps, table, *map(_packed, sectors)]
    return b"".join(out)
