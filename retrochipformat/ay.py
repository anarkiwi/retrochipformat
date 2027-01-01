"""AY/EMUL files: Z80 music routines with their load map, stack and entry points."""

from dataclasses import dataclass, field

from .layout import FormatError, layout

_SPACE = 1 << 16
_LAYOUT = layout("ay")


@dataclass(frozen=True, slots=True)
class Song:
    """One tune. ``length`` counts play calls, 0 where the file leaves it open. Without a
    ``play`` address the tune drives itself from init or its own interrupt handler."""

    name: str
    length: int
    register: int
    stack: int
    init: int
    play: int
    blocks: tuple[tuple[int, bytes], ...] = field(repr=False)


def _blocks(data, rows):
    for row in rows:
        at = row["data_at"]
        if not 0 <= at < len(data):
            raise FormatError("AY pointer outside file")
        yield row["start"], data[at : at + min(row["size"], _SPACE - row["start"])]


def read(data) -> tuple[Song, ...]:
    """Every song of AY/EMUL file ``data``. Blocks are cut at the end of memory and file."""
    data = bytes(data)
    songs = []
    for song in _LAYOUT.read(data)["songs"]:
        body = song["data"]
        blocks = tuple(_blocks(data, body["blocks"]))
        if not blocks:
            raise FormatError("AY song without code")
        points = body["points"]
        songs.append(
            Song(
                name=song["name"].decode("latin-1").strip(),
                length=body["length"],
                register=body["register"],
                stack=points["stack"],
                init=points["init"] or blocks[0][0],
                play=points["play"],
                blocks=blocks,
            )
        )
    return tuple(songs)
