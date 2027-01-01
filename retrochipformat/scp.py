"""SuperCard Pro images: the flux of each revolution of each track. Needs numpy."""

from typing import NamedTuple

import numpy as np

from .layout import FormatError, layout

_LAYOUT = layout("scp")
_HEADER, _TRACK = _LAYOUT.records["header"], _LAYOUT.records["track"]
_REVOLUTION, _SPLICES = _LAYOUT.records["revolution"], _LAYOUT.records["splices"]
_EXTENSION, _CHUNK = _LAYOUT.records["extension"], _LAYOUT.records["chunk"]
_SPLICES_TAG = _LAYOUT.constant("splices_tag")
_TRACKS = _HEADER.fields["tracks"].count
_WIDTHS = {8: np.dtype("u1"), 16: np.dtype(">u2")}
#: The header's flags, and its ``heads``, by name.
FLAGS, HEADS = _LAYOUT.bits["flags"], _LAYOUT.values["heads"]
#: Ticks a second at resolution 0. Resolution n divides them by n + 1.
CLOCK = _LAYOUT.constant("clock_hz")


class Revolution(NamedTuple):
    """A revolution's length in ticks, and its flux as the words :func:`intervals` reads."""

    ticks: int
    words: np.ndarray


class Track(NamedTuple):
    """A track's revolutions, and its write splice in ticks from the index, 0 if unknown."""

    revolutions: tuple[Revolution, ...]
    splice: int = 0


class Scp(NamedTuple):
    """An image: tracks by number, which on most is twice the cylinder plus the side.

    ``width`` is the bits in a word.
    """

    tracks: dict[int, Track]
    disk_type: int = 0
    flags: int = FLAGS["indexed"]
    heads: int = HEADS["both"]
    resolution: int = 0
    version: int = 0x19
    width: int = 16


def intervals(words) -> np.ndarray:
    """The ticks between transitions in ``words``.

    Each zero carries into the next interval, so join the words of revolutions first where one
    may span the index. Zeros at the end are dropped.
    """
    words = np.asarray(words)
    ends = np.flatnonzero(words)
    carries = np.diff(ends, prepend=-1) - 1
    return words[ends].astype(np.int64) + (carries << 8 * words.dtype.itemsize)


def encode(ticks) -> np.ndarray:
    """Intervals of ``ticks`` as 16-bit words. A multiple of 65536, which those cannot hold,
    becomes one tick longer."""
    ticks = np.asarray(ticks, np.int64).reshape(-1)
    if ticks.size and ticks.min() < 1:
        raise FormatError("an interval of less than a tick")
    ends = np.cumsum((ticks >> 16) + 1)
    words = np.zeros(ends[-1] if ends.size else 0, _WIDTHS[16])
    words[ends - 1] = np.maximum(ticks & 0xFFFF, 1)
    return words


def _splices(data, end):
    """The write splice of each track, from a chunk before ``end``."""
    at = _HEADER.size
    if data.startswith(_EXTENSION.fields["magic"].allowed[0], at):
        end = min(end, at + _EXTENSION.size + _EXTENSION.unpack(data, at)["length"])
        at += _EXTENSION.size
        while at + _CHUNK.size <= end:
            chunk = _CHUNK.unpack(data, at)
            at += _CHUNK.size
            if chunk["tag"] == _SPLICES_TAG and chunk["length"] >= _SPLICES.size:
                return _SPLICES.unpack(data, at)["splices"]
            at += chunk["length"]
    return (0,) * _TRACKS


def _track(data, at, count, dtype):
    _TRACK.unpack(data, at)
    first = at + _TRACK.size
    for i in range(count):
        row = _REVOLUTION.unpack(data, first + i * _REVOLUTION.size)
        start = at + row["flux_at"]
        if start + row["count"] * dtype.itemsize > len(data):
            raise FormatError(f"the flux at {start} runs past the image")
        yield Revolution(row["ticks"], np.frombuffer(data, dtype, row["count"], start))


def read(data) -> Scp:
    """The tracks of SCP image ``data``, whose checksum is not checked."""
    data = bytes(data)
    head = _HEADER.unpack(data)
    width = head["width"] or 16
    if width not in _WIDTHS or head["flags"] & FLAGS["extended"]:
        raise FormatError(f"SCP flags {head['flags']:#x} and words of {width} bits")
    used = {number: at for number, at in enumerate(head["tracks"]) if at}
    splices = _splices(data, min(used.values(), default=len(data)))
    tracks = {
        number: Track(tuple(_track(data, at, head["revolutions"], _WIDTHS[width])), splices[number])
        for number, at in used.items()
    }
    keys = ("disk_type", "flags", "heads", "resolution", "version")
    return Scp(tracks, *(head[key] for key in keys), width)


def _packed(number, track, dtype):
    """The track's record, its revolutions' and their words."""
    words = [np.asarray(revolution.words) for revolution in track.revolutions]
    if not all(np.can_cast(row.dtype, dtype, "safe") for row in words):
        raise FormatError(f"track {number}: words of more than {8 * dtype.itemsize} bits")
    at, rows = _TRACK.size + len(words) * _REVOLUTION.size, []
    for revolution, row in zip(track.revolutions, words):
        rows.append(_REVOLUTION.pack(ticks=revolution.ticks, count=row.size, flux_at=at))
        at += row.size * dtype.itemsize
    body = (row.astype(dtype).tobytes() for row in words)
    return b"".join([_TRACK.pack(number=number), *rows, *body])


def write(image: Scp) -> bytes:
    """``image`` as an SCP image, without a footer. Each of its tracks must have as many
    revolutions."""
    tracks = dict(sorted(image.tracks.items()))
    counts = {len(track.revolutions) for track in tracks.values()} or {0}
    if len(counts) > 1 or not tracks.keys() <= {*range(_TRACKS)}:
        raise FormatError(f"tracks {[*tracks]} of {sorted(counts)} revolutions")
    if image.width not in _WIDTHS or image.flags & FLAGS["extended"]:
        raise FormatError(f"SCP flags {image.flags:#x} and words of {image.width} bits")
    splices = [tracks[i].splice if i in tracks else 0 for i in range(_TRACKS)]
    body, at, offsets = [], _HEADER.size, [0] * _TRACKS
    if any(splices):
        chunk = _CHUNK.pack(tag=_SPLICES_TAG, length=_SPLICES.size) + _SPLICES.pack(splices=splices)
        body.append(_EXTENSION.pack(length=len(chunk)) + chunk)
        at += len(body[0])
    for number, track in tracks.items():
        offsets[number] = at
        body.append(_packed(number, track, _WIDTHS[image.width]))
        at += len(body[-1])
    fields = image._asdict()
    del fields["tracks"]
    fields |= {"width": image.width % 16, "revolutions": counts.pop(), "tracks": offsets}
    fields |= {"flags": image.flags & ~FLAGS["footer"]}
    fields |= {"first": min(tracks, default=0), "last": max(tracks, default=0)}
    start = _HEADER.fields["tracks"].offset
    summed = b"".join([_HEADER.pack(**fields)[start:], *body])
    checksum = int(np.frombuffer(summed, np.uint8).sum(dtype=np.uint32))
    if image.flags & FLAGS["writable"]:
        checksum = 0
    return _HEADER.pack(checksum=checksum, **fields)[:start] + summed
