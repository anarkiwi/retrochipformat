"""T64 tape containers."""

from typing import NamedTuple

from .layout import layout

_LAYOUT = layout("t64")
_HEADER, _ENTRY = _LAYOUT.records["header"], _LAYOUT.records["entry"]
_FILE = _LAYOUT.values["kind"]["file"]


class File(NamedTuple):
    """A file: its PETSCII ``name`` without padding, load address, stored end and bytes."""

    name: bytes
    start: int
    end: int
    data: bytes


def read(data) -> tuple[File, ...]:
    """The normal files in T64 image ``data``.

    Stored end addresses are unreliable, so a file ends no later than the next one starts,
    and one whose end address gives no usable length runs up to there.
    """
    data = bytes(data)
    slots = min(_HEADER.unpack(data)["slots"], (len(data) - _HEADER.size) // _ENTRY.size)
    rows = [_ENTRY.unpack(data, _HEADER.size + i * _ENTRY.size) for i in range(slots)]
    rows = [row for row in rows if row["kind"] == _FILE]
    starts = sorted({row["offset"] for row in rows} | {len(data)})
    files = []
    for row in rows:
        at = row["offset"]
        room = next((start for start in starts if start > at), at) - at
        size = (row["end"] - row["start"]) & 0xFFFF
        body = data[at : at + (size if 0 < size <= room else room)]
        files.append(File(row["name"].rstrip(b"\xa0").rstrip(b" "), row["start"], row["end"], body))
    return tuple(files)
