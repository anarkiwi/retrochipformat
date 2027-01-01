"""TAP cassette images. Needs numpy."""

from typing import NamedTuple

import numpy as np

from .layout import FormatError, layout

_LAYOUT = layout("tap")
_HEADER = _LAYOUT.records["header"]
#: The signature of the C16's images, second, and of every other platform's.
MAGICS = _HEADER.fields["magic"].allowed
#: Platforms and video standards by name.
PLATFORMS, VIDEO = _LAYOUT.values["platform"], _LAYOUT.values["video"]
#: The cycles in one unit of a duration byte.
UNIT = 8
#: The cycles a version 0 overflow byte stands for, one unit more than a byte can hold.
OVERFLOW = 256 * UNIT
_LAST, _LIMIT = 255 * UNIT, 1 << 24


class Tap(NamedTuple):
    """A TAP image: ``durations`` in the platform's cycles, of half waves in version 2."""

    version: int
    platform: int
    video: int
    durations: np.ndarray


def _long(body):
    """Positions of the zero bytes of ``body`` that start a cycle count."""
    at, end = [], 0
    for zero in np.flatnonzero(body == 0).tolist():
        if zero >= end:
            at.append(zero)
            end = zero + 4
    if end > body.size:
        raise FormatError(f"TAP data ends inside the long pulse at {at[-1]}")
    return np.array(at, np.int64)


def read(data) -> Tap:
    """TAP image ``data``, whose stored length is trusted up to the image's end."""
    data = bytes(data)
    head = _HEADER.unpack(data)
    version, platform, video = head["version"], head["platform"], head["video"]
    if version > 2 or platform not in PLATFORMS.values() or video not in VIDEO.values():
        raise FormatError(f"TAP version {version}, platform {platform}, video {video} is unknown")
    count = min(head["length"], len(data) - _HEADER.size)
    body = np.frombuffer(data, np.uint8, count, _HEADER.size)
    durations = body.astype(np.int64) * UNIT
    if version == 0:
        durations[body == 0] = OVERFLOW
    elif (at := _long(body)).size:
        count = body[at[:, None] + np.arange(1, 4)].astype(np.int64)
        durations[at] = count @ (1, 1 << 8, 1 << 16)
        keep = np.ones(body.size, bool)
        keep[at[:, None] + np.arange(1, 4)] = False
        durations = durations[keep]
    return Tap(version, platform, video, durations)


def write(tap: Tap) -> bytes:
    """``tap`` as an image.

    Versions 1 and 2 keep each duration exactly, as a byte where that can hold it, else as a
    zero byte and a 24-bit count. Version 0 rounds to units and overflows.
    """
    cycles = np.asarray(tap.durations, np.int64).reshape(-1)
    if tap.version not in (0, 1, 2):
        raise FormatError(f"TAP version {tap.version} is unknown")
    if cycles.size and (cycles.min() < 1 or cycles.max() >= _LIMIT):
        raise FormatError(f"durations must be in [1, {_LIMIT})")
    if tap.version == 0:
        units = np.clip(np.rint(cycles / UNIT), 1, 255)
        body = np.where(cycles > _LAST, 0, units).astype(np.uint8)
    else:
        short = (cycles % UNIT == 0) & (cycles <= _LAST)
        sizes = np.where(short, 1, 4)
        starts = np.cumsum(sizes) - sizes
        body = np.zeros(int(sizes.sum()), np.uint8)
        body[starts[short]] = cycles[short] // UNIT
        at, long = starts[~short], cycles[~short]
        for k in range(3):
            body[at + 1 + k] = (long >> (8 * k)) & 0xFF
    fields = {"version": tap.version, "platform": tap.platform, "video": tap.video}
    magic = MAGICS[tap.platform == PLATFORMS["c16"]]
    head = _HEADER.pack(magic=magic, length=body.size, **fields)
    return head + body.tobytes()


def full_waves(tap: Tap) -> np.ndarray:
    """``tap``'s durations as full waves: version 2's summed in pairs, a lone last half wave
    alone."""
    cycles = tap.durations
    if tap.version != 2:
        return cycles
    return np.add.reduceat(cycles, np.arange(0, cycles.size, 2)) if cycles.size else cycles
