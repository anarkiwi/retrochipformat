"""CRT cartridge images."""

from typing import NamedTuple

from .layout import FormatError, layout

_LAYOUT = layout("crt")
_HEADER, _CHIP = _LAYOUT.records["header"], _LAYOUT.records["chip"]
#: The signature of each machine's cartridges, the C64's first.
MAGICS = _HEADER.fields["magic"].allowed
#: Chip types, and the C64's hardware types, by name.
KINDS, HW_TYPES = _LAYOUT.values["kind"], _LAYOUT.values["hw_type"]


class Chip(NamedTuple):
    """A CHIP packet: ``kind`` (a value of :data:`KINDS`), ``bank``, load ``addr`` and bytes."""

    kind: int
    bank: int
    addr: int
    data: bytes


class Cartridge(NamedTuple):
    """A CRT image. ``exrom`` and ``game`` are the lines as the header sets them, 0 active."""

    hw_type: int
    exrom: int
    game: int
    name: str
    chips: tuple[Chip, ...]
    version: int = 0x0100
    subtype: int = 0
    magic: bytes = MAGICS[0]


def read(data) -> Cartridge:
    """The cartridge in CRT image ``data``.

    A packet whose length is less than its chip's needs is followed by the next one at the
    chip's end.
    """
    data = bytes(data)
    head = _HEADER.unpack(data)
    if not _HEADER.size <= head["length"] <= len(data):
        raise FormatError(f"a CRT header of {head['length']} bytes")
    chips, at = [], head["length"]
    while at < len(data):
        row = _CHIP.unpack(data, at)
        start = at + _CHIP.size
        end = start + row["size"]
        if row["length"] < _CHIP.size or end > len(data):
            raise FormatError(f"a truncated CHIP packet at {at}")
        chips.append(Chip(row["kind"], row["bank"], row["addr"], data[start:end]))
        at = max(at + row["length"], end)
    name = head["name"].split(b"\0", 1)[0].decode("latin-1")
    keys = ("version", "subtype", "magic")
    return Cartridge(
        head["hw_type"], head["exrom"], head["game"], name, tuple(chips), *(head[k] for k in keys)
    )


def write(cart: Cartridge) -> bytes:
    """``cart`` as a CRT image, its name cut to the header's 32 bytes."""
    fields = cart._asdict()
    chips = fields.pop("chips")
    fields["name"] = cart.name.encode("latin-1")[: _HEADER.fields["name"].size]
    out = [_HEADER.pack(length=_HEADER.size, **fields)]
    for chip in chips:
        size = len(chip.data)
        row = {"kind": chip.kind, "bank": chip.bank, "addr": chip.addr, "size": size}
        out += [_CHIP.pack(length=_CHIP.size + size, **row), chip.data]
    return b"".join(out)
