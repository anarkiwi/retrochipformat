"""PETSCII and screen codes, by what a C64 shows for them."""

import pytest

from retrochipformat import petscii
from retrochipformat.petscii import PETSCII, SCREEN, SCREEN_CODES, ascii_table


def show(table, codes):
    """``codes`` as text."""
    return "".join(table[code] for code in codes)


def test_the_same_codes_in_both_sets():
    ready = bytes([0x12, 0x05, 0x01, 0x04, 0x19, 0x2E])
    assert show(SCREEN["upper"], ready) == "READY."
    assert show(SCREEN["lower"], ready) == "ready."
    assert show(PETSCII["upper"], b'LOAD"*",8,1') == 'LOAD"*",8,1'
    assert show(PETSCII["lower"], b"\xc8ELLO") == show(PETSCII["lower"], b"hELLO") == "Hello"
    assert show(PETSCII["upper"], b"\xd3\xda\xd8\xc1") == "♥♦♣♠"


def test_reversed_codes_read_as_plain():
    for table in SCREEN.values():
        assert len(table) == 256 and table[:128] == table[128:]


def test_control_codes_have_no_character():
    controls = {*range(0x20), *range(0x80, 0xA0)}
    assert {code for code in range(256) if SCREEN_CODES[code] is None} == controls
    for table in PETSCII.values():
        assert {code for code in range(256) if table[code] == petscii.CONTROL} == controls


def test_every_character_is_reached():
    assert {*SCREEN_CODES} - {None} == {*range(128)}
    assert SCREEN_CODES[0xFF] == SCREEN_CODES[0xDE] and PETSCII["upper"][0xFF] == "π"


def test_other_machines():
    vic = petscii.petscii("vic20")["upper"]
    assert vic[0x5C] == "\\" and PETSCII["upper"][0x5C] == "£"
    assert sum(a != b for a, b in zip(petscii.screen("vic20")["lower"], SCREEN["lower"])) == 4
    with pytest.raises(KeyError):
        petscii.screen("plus4")


def test_ascii_table():
    plain = ascii_table(PETSCII["lower"])
    assert show(plain, b"\\^_\xa0\x0d\x60aA[") == "\\^_...Aa["
    assert ascii_table(SCREEN["upper"], " ")[0x40:0x80] == " " * 64
