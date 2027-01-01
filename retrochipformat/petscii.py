"""PETSCII and screen codes as Unicode or ASCII, in both character sets.

``upper`` has capitals and graphics, ``lower`` small letters and capitals. Index
:data:`PETSCII` or :data:`SCREEN` by set and then by code.
"""

import tomllib
from importlib.resources import files

_DATA = tomllib.loads((files(__package__) / "data/text/petscii.toml").read_text("utf-8"))
#: What :data:`PETSCII` has for a control code.
CONTROL = "\N{REPLACEMENT CHARACTER}"


def _glyphs(variant=None):
    for name, rows in _DATA["glyphs"].items():
        row = list("".join(rows))
        for code, char in (_DATA["variants"][variant][name] if variant else {}).items():
            row[int(code, 16)] = char
        yield name, "".join(row)


def _screen_code(code):
    first = _DATA["blocks"][code >> 5]
    return None if first < 0 else first + (code & 0x1F)


#: The screen code of each PETSCII code, ``None`` for control codes.
SCREEN_CODES = tuple(
    _DATA["exceptions"].get(f"0x{code:02X}", _screen_code(code)) for code in range(256)
)


def screen(variant=None) -> dict[str, str]:
    """The character of each of the 256 screen codes by set, reversed ones as plain.

    ``variant`` is ``None`` for the C64 and C128, or ``"vic20"``, which the PET shares.
    """
    return {name: row * 2 for name, row in _glyphs(variant)}


def petscii(variant=None) -> dict[str, str]:
    """The character of each of the 256 PETSCII codes by set, as :func:`screen`."""
    return {
        name: "".join(CONTROL if code is None else row[code] for code in SCREEN_CODES)
        for name, row in _glyphs(variant)
    }


SCREEN, PETSCII = screen(), petscii()


def ascii_table(table, other=".") -> str:
    """``table`` with the pound sign and arrows as the ASCII in their places, and ``other``
    for what has none."""
    table = table.translate(str.maketrans(_DATA["ascii"]))
    return "".join(char if char.isascii() else other for char in table)
