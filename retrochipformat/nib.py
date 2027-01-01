"""NIB and NB2 images: raw reads of each halftrack by a 1541."""

from typing import NamedTuple

from .layout import FormatError, layout

_LAYOUT = layout("nib")
_HEADER, _ENTRY = _LAYOUT.records["header"], _LAYOUT.records["entry"]
_TABLE = _HEADER.parts["entries"]["at"]
#: The flags beside the speed zone in an entry's ``density``.
FLAGS = _LAYOUT.bits["density"]
#: The bytes in one capture, and the captures an NB2 has of a halftrack.
CAPTURE = _LAYOUT.constant("capture_size")
PASSES = _LAYOUT.constant("densities") * _LAYOUT.constant("passes")


class Entry(NamedTuple):
    """A halftrack, 2 for track 1, its density byte and its capture.

    An NB2's ``data`` is 16 captures, four passes at density 0 first.
    """

    halftrack: int
    density: int
    data: bytes


class Nib(NamedTuple):
    """An image's entries, version and whether halftracks were read."""

    entries: tuple[Entry, ...]
    version: int = 3
    halftracks: bool = False


def read(data) -> Nib:
    """The captures of NIB or NB2 image ``data``, an NB2 if it has room for one's captures."""
    data = bytes(data)
    head = _HEADER.unpack(data)
    table = data[_TABLE : _HEADER.size]
    halftracks = table[::2].split(b"\0", 1)[0]
    room, count = len(data) - _HEADER.size, len(halftracks)
    size = CAPTURE * (PASSES if room >= count * CAPTURE * PASSES else 1)
    if room < count * size:
        raise FormatError(f"{count} captures do not fit in {len(data)} bytes")
    starts = range(_HEADER.size, _HEADER.size + count * size, size)
    rows = zip(halftracks, table[1::2], (data[at : at + size] for at in starts))
    return Nib(tuple(Entry(*row) for row in rows), head["version"], bool(head["halftracks"]))


def write(image: Nib) -> bytes:
    """``image`` as a NIB, or as an NB2 if its entries have 16 captures."""
    sizes = {len(entry.data) for entry in image.entries}
    if len(sizes) > 1 or not sizes <= {CAPTURE, CAPTURE * PASSES}:
        raise FormatError(f"captures of {sorted(sizes)} bytes")
    if not all(entry.halftrack for entry in image.entries):
        raise FormatError("there is no halftrack 0")
    table = b"".join(_ENTRY.pack(halftrack=h, density=d) for h, d, _ in image.entries)
    if _TABLE + len(table) > _HEADER.size:
        raise FormatError(f"{len(image.entries)} entries")
    head = _HEADER.pack(version=image.version, halftracks=image.halftracks)
    head = head[:_TABLE] + table.ljust(_HEADER.size - _TABLE, b"\0")
    return b"".join([head, *(entry.data for entry in image.entries)])
