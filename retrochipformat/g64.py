"""G64 and G71 images: the GCR bytes of each halftrack, as a drive's head passes them."""

import struct
from typing import NamedTuple

from .layout import FormatError, Node, layout

_LAYOUT = layout("g64")
_HEADER, _TRACK = _LAYOUT.records["header"], _LAYOUT.records["track"]
_TAG, _EXT = _LAYOUT.records["ext_tag"], _LAYOUT.records["ext"]
#: The track formats and protections an ``ext`` record names.
FORMATS, EXTENSIONS = _LAYOUT.values["format"], _LAYOUT.values["extension"]
#: The table entries of one side, and the halftrack of the first.
SIDE, FIRST = _LAYOUT.constant("side_halftracks"), _LAYOUT.constant("first_halftrack")
_SHIFTS = (6, 4, 2, 0)
_ZONES = tuple(bytes(packed >> shift & 3 for shift in _SHIFTS) for packed in range(256))


class Track(NamedTuple):
    """A halftrack's bytes, and its speed zone, 0 to 3, or the ``bytes`` zone of each one."""

    data: bytes
    speed: int | bytes


class G64(NamedTuple):
    """An image: tracks by side and halftrack, where ``(0, 2)`` is track 1 and ``(0, 3)`` 1.5.

    ``track_size`` is the room each has and ``halftracks`` the size of the table. ``ext`` has
    the SPS extension's record of each table entry, or is ``None``.
    """

    tracks: dict[tuple[int, int], Track]
    track_size: int = _LAYOUT.constant("usual_track_size")
    halftracks: int = SIDE
    ext: tuple[Node, ...] | None = None


def _bytes(data, at, size):
    if at + size > len(data):
        raise FormatError(f"{size} bytes at {at} run past the image")
    return data[at : at + size]


def read(data) -> G64:
    """The tracks of G64 or G71 image ``data``."""
    data = bytes(data)
    head = _HEADER.unpack(data)
    count, end = head["halftracks"], _HEADER.size + 8 * head["halftracks"]
    if count > 2 * SIDE:
        raise FormatError(f"{count} halftracks")
    table = struct.unpack(f"<{2 * count}I", _bytes(data, _HEADER.size, 8 * count))
    ext = None
    if data.startswith(_TAG.pack(), end):
        first = end + _TAG.size
        ext = tuple(_EXT.unpack(data, first + i * _EXT.size) for i in range(count))
    tracks = {}
    for entry, (at, speed) in enumerate(zip(table, table[count:])):
        if not at:
            continue
        size = _TRACK.unpack(data, at)["length"]
        if speed > 3:
            packed = _bytes(data, speed, (size + 3) // 4)
            speed = b"".join(map(_ZONES.__getitem__, packed))[:size]
        side, index = divmod(entry, SIDE)
        tracks[side, index + FIRST] = Track(_bytes(data, at + _TRACK.size, size), speed)
    return G64(tracks, head["track_size"], count, ext)


def _pack_zones(zones, size):
    length = (size + 3) // 4
    zones = zones.ljust(4 * length, b"\0")
    packed = sum(int.from_bytes(zones[i::4]) << shift for i, shift in enumerate(_SHIFTS))
    return packed.to_bytes(length)


def write(image: G64) -> bytes:
    """``image`` as a G64, or as a G71 if its table has a second side.

    The table and the room for a track grow to what the tracks need.
    """
    size = max([image.track_size, *(len(track.data) for track in image.tracks.values())])
    count = max(image.halftracks, 2 * SIDE if any(side for side, _ in image.tracks) else 0)
    magic = _HEADER.fields["magic"].allowed[count > SIDE]
    head = _HEADER.pack(magic=magic, halftracks=count, track_size=size)
    ext = b""
    if image.ext is not None:
        rows = [_EXT.pack(**row) for row in image.ext[:count]]
        ext = _TAG.pack() + b"".join(rows).ljust(count * _EXT.size, b"\0")
    at = len(head) + 8 * count + len(ext)
    offsets, speeds, tracks, maps = [0] * count, [0] * count, [], []
    for (side, halftrack), (data, speed) in sorted(image.tracks.items()):
        entry = side * SIDE + halftrack - FIRST
        if side not in (0, 1) or not 0 <= halftrack - FIRST < SIDE or entry >= count:
            raise FormatError(f"no halftrack {halftrack} on side {side}")
        offsets[entry] = at + len(tracks) * (_TRACK.size + size)
        tracks.append(_TRACK.pack(length=len(data)) + bytes(data).ljust(size, b"\0"))
        if isinstance(speed, int):
            speeds[entry], valid = speed, 0 <= speed <= 3
        else:
            valid = len(speed) == len(data) and max(speed, default=0) <= 3
        if not valid:
            raise FormatError(f"halftrack {halftrack} on side {side}: bad speed zones")
        if not isinstance(speed, int):
            maps.append((entry, _pack_zones(speed, size)))
    at += len(tracks) * (_TRACK.size + size)
    for entry, packed in maps:
        speeds[entry] = at
        at += len(packed)
    table = struct.pack(f"<{2 * count}I", *offsets, *speeds)
    return b"".join([head, table, ext, *tracks, *(packed for _, packed in maps)])
