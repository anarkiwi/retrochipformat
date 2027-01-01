"""P64 images: the flux pulses of each halftrack, left range-coded."""

from typing import NamedTuple
from zlib import crc32

from .layout import FormatError, layout

_LAYOUT = layout("p64")
_HEADER, _CHUNK = _LAYOUT.records["header"], _LAYOUT.records["chunk"]
_PULSES, _SIDE = _LAYOUT.records["pulses"], _LAYOUT.bits["index"]["side"]
_TAG, _END = _LAYOUT.constant("pulses_tag"), _LAYOUT.constant("end_tag")
#: The header's flags by name.
FLAGS = _LAYOUT.bits["flags"]


class Pulses(NamedTuple):
    """How many pulses a halftrack has, and their range-coded positions and strengths."""

    count: int
    coded: bytes


class P64(NamedTuple):
    """An image: pulses by side and halftrack, where ``(0, 2)`` is track 1, and its flags."""

    tracks: dict[tuple[int, int], Pulses]
    flags: int = 0


def read(data) -> P64:
    """The halftracks of P64 image ``data``, whose CRCs must be right.

    Bytes after the last chunk that are too few for another are ignored.
    """
    data = bytes(data)
    head = _HEADER.unpack(data)
    data = data[: _HEADER.size + head["size"]]
    body = data[_HEADER.size :]
    if len(body) != head["size"] or crc32(body) != head["crc"]:
        raise FormatError("the P64 image is truncated or its CRC is wrong")
    tracks, at = {}, _HEADER.size
    while at + _CHUNK.size <= len(data):
        chunk, start = _CHUNK.unpack(data, at), at + _CHUNK.size
        at = start + chunk["length"]
        coded = data[start:at]
        if len(coded) != chunk["length"] or crc32(coded) != chunk["chunk_crc"]:
            raise FormatError(f"the P64 chunk at {chunk.at} is truncated or its CRC is wrong")
        if chunk["tag"] == _TAG:
            row = _LAYOUT.read(coded, "pulses")
            tracks[divmod(chunk["index"], _SIDE)] = Pulses(row["count"], row["coded"])
    return P64(tracks, head["flags"])


def _chunk(tag, index, data):
    return _CHUNK.pack(tag=tag, index=index, length=len(data), chunk_crc=crc32(data)) + data


def write(image: P64) -> bytes:
    """``image`` as a P64 image."""
    chunks = []
    for (side, halftrack), (count, coded) in sorted(image.tracks.items()):
        if side not in (0, 1) or not 0 <= halftrack < _SIDE:
            raise FormatError(f"no halftrack {halftrack} on side {side}")
        data = _PULSES.pack(count=count, coded_size=len(coded)) + coded
        chunks.append(_chunk(_TAG, halftrack | side * _SIDE, data))
    body = b"".join([*chunks, _chunk(_END[:-1], _END[-1], b"")])
    return _HEADER.pack(flags=image.flags, size=len(body), crc=crc32(body)) + body
