"""Binary layouts described in TOML: fixed records, and the parts that follow or point at them."""

import re
import struct
import tomllib
from functools import cache
from importlib.resources import files
from pathlib import Path

INTEGERS = {"u8": "B", "s8": "b", "u16": "H", "s16": "h", "u32": "I", "s32": "i"}
RELATIVE = "rel16"
_TYPE = re.compile(r"(?:(\d+)s|(\w+?)(?:\[(\d+)\])?)")
_TERM = re.compile(r"(\w+?)(?:\+(\d+))?")
_NAME = re.compile(r"(\w+)")
_PART_KEYS = {"record", "bytes", "at", "count", "step", "stop"}


class FormatError(ValueError):
    """Data that does not have the layout it was read with, or a malformed layout."""


class Node(dict):
    """A record's fields and parts by name, and the position ``at`` it was read from."""

    def __init__(self, at, values):
        super().__init__(values)
        self.at = at


class Field:
    """One field of a record: ``size`` bytes at ``offset``.

    ``kind`` is a key of :data:`INTEGERS`, ``"bytes"`` or :data:`RELATIVE`, a signed 16-bit
    distance from the field itself that reads as the position it points at. ``count`` is the
    length of an array of integers, else ``None``. ``allowed`` holds the only values the field
    may have, or nothing.
    """

    def __init__(self, name, offset, kind, allowed=()):
        match = _TYPE.fullmatch(kind)
        if not match or (match[2] and match[2] not in {*INTEGERS, RELATIVE}):
            raise FormatError(f"{name}: unknown type {kind!r}")
        self.name, self.offset = name, offset
        self.kind = match[2] or "bytes"
        self.count = int(match[3]) if match[3] else None
        if self.kind == RELATIVE and self.count is not None:
            raise FormatError(f"{name}: a pointer cannot be an array")
        allowed = allowed if isinstance(allowed, (list, tuple)) else (allowed,)
        self.allowed = tuple(v.encode("latin-1") if isinstance(v, str) else v for v in allowed)
        if self.kind == "bytes":
            self.code = match[0]
        else:
            self.code = f"{self.count or 1}{INTEGERS.get(self.kind, 'h')}"
        self.size = struct.calcsize("<" + self.code)
        if self.kind == "bytes" and any(len(v) != self.size for v in self.allowed):
            raise FormatError(f"{name}: a constant of the wrong length")

    def default(self):
        """The value packed when none is given."""
        if self.allowed:
            return self.allowed[0]
        if self.kind == "bytes":
            return b""
        return 0 if self.count is None else (0,) * self.count


class Record:
    """Fields at fixed offsets in ``size`` bytes, and the :attr:`parts` they locate."""

    def __init__(
        self, name, size, order, fields, parts
    ):  # pylint: disable=too-many-positional-arguments
        self.name, self.size, self.order, self.parts = name, size, order, parts
        self.fields = {key: Field(key, *row) for key, row in fields.items()}
        if "at" in self.fields:
            raise FormatError(f"{name}: a field cannot be named at, which is a record's position")
        end = 0
        for field in sorted(self.fields.values(), key=lambda f: f.offset):
            if field.offset < end or field.offset + field.size > size:
                raise FormatError(f"{name}.{field.name} overlaps or leaves the record")
            end = field.offset + field.size

    def field(self, data, name, at=0):
        """Field ``name`` of the record at ``at`` in ``data``, which may end after the field."""
        field = self.fields[name]
        where = at + field.offset
        if at < 0 or where + field.size > len(data):
            raise FormatError(f"{self.name}.{name} at {where} is outside the data")
        values = struct.unpack_from(self.order + field.code, data, where)
        if field.kind == RELATIVE:
            return where + values[0]
        value = values[0] if field.count is None else values
        if field.allowed and value not in field.allowed:
            raise FormatError(f"{self.name}.{name} at {where} is {value!r}")
        return value

    def unpack(self, data, at=0) -> Node:
        """The fields of the record at ``at`` in ``data``."""
        if at < 0 or at + self.size > len(data):
            raise FormatError(f"{self.name} at {at} is outside the data")
        return Node(at, {name: self.field(data, name, at) for name in self.fields})

    def pack(self, at=0, **values) -> bytes:
        """The record with ``values``, for position ``at``. Short bytes are padded with zeros
        and fields not given are their constant or zero."""
        if unknown := values.keys() - self.fields.keys():
            raise FormatError(f"{self.name} has no {', '.join(sorted(unknown))}")
        out = bytearray(self.size)
        for name, field in self.fields.items():
            value = values.get(name, field.default())
            if field.allowed and value not in field.allowed:
                raise FormatError(f"{self.name}.{name} cannot be {value!r}")
            if field.kind == "bytes" and len(value) > field.size:
                raise FormatError(f"{self.name}.{name} is longer than {field.size} bytes")
            if field.kind == RELATIVE:
                value -= at + field.offset
            row = (value,) if field.count is None else value
            try:
                struct.pack_into(self.order + field.code, out, field.offset, *row)
            except struct.error as error:
                raise FormatError(f"{self.name}.{name}: {error}") from error
        return bytes(out)

    def dtype(self):
        """The record as a numpy dtype, for arrays of it. Pointers stay relative."""
        import numpy as np  # pylint: disable=import-outside-toplevel

        formats = [
            (f"S{f.size}" if f.kind == "bytes" else (self.order + f.code[-1], f.count or ()))
            for f in self.fields.values()
        ]
        offsets = [f.offset for f in self.fields.values()]
        return np.dtype(
            {"names": [*self.fields], "formats": formats, "offsets": offsets, "itemsize": self.size}
        )


def _term(spec, node):
    """A number, or the value of a field with an optional ``+n``."""
    if isinstance(spec, int):
        return spec
    name, more = _TERM.fullmatch(spec).groups()
    return node[name] + int(more or 0)


class Layout:  # pylint: disable=too-many-instance-attributes
    """A file format: :attr:`records`, the one the file starts with, and named numbers.

    ``values`` maps a field to ``{name: number}`` of what it may hold and ``bits`` to
    ``{name: mask}`` of its flags. :attr:`constants` are the format's other :class:`Field`
    types and values, which :meth:`constant` gives by name. :attr:`extra` holds the file's other
    tables.
    """

    def __init__(self, name, table):
        self.name, self.source = name, table.get("source", "")
        order = {"little": "<", "big": ">"}[table["endian"]]
        self.records = {
            key: Record(key, row["size"], order, row["fields"], row.get("parts", {}))
            for key, row in table["record"].items()
        }
        self.root = self.records[table.get("root", next(iter(self.records)))]
        self.values, self.bits = table.get("values", {}), table.get("bits", {})
        self.constants = {
            name: Field(name, 0, kind, [tuple(value) if isinstance(value, list) else value])
            for name, (kind, value) in table.get("constants", {}).items()
        }
        known = {"source", "endian", "root", "record", "values", "bits", "constants"}
        self.extra = {key: value for key, value in table.items() if key not in known}
        for record in self.records.values():
            self._check(record, ())

    def _check(self, record, above):
        if record.name in above:
            raise FormatError(f"{record.name} contains itself")
        for name, part in record.parts.items():
            if name in record.fields or part.keys() - _PART_KEYS:
                raise FormatError(f"{record.name}.{name} is not a part")
            if ("record" in part) == ("bytes" in part):
                raise FormatError(f"{record.name}.{name} is neither a record nor bytes")
            terms = [part.get("at", 0), part.get("count", 0), part.get("bytes", 0)]
            for term in terms:
                if isinstance(term, int) or term in ("rest", "text"):
                    continue
                match = _TERM.fullmatch(term)
                if not match or match[1] not in record.fields:
                    raise FormatError(f"{record.name}.{name}: no field {term!r}")
            if "record" in part:
                if part["record"] not in self.records:
                    raise FormatError(f"{record.name}.{name}: no record {part['record']!r}")
                child = self.records[part["record"]]
                for key, pattern in (("step", _TERM), ("stop", _NAME)):
                    if isinstance(term := part.get(key), str):
                        match = pattern.fullmatch(term)
                        if not match or match[1] not in child.fields:
                            raise FormatError(f"{record.name}.{name}: no field {term!r}")
                self._check(child, (*above, record.name))

    def constant(self, name):
        """The value of a constant: an integer, a tuple of them, or bytes."""
        return self.constants[name].default()

    def read(self, data, record=None) -> Node:
        """All of ``data``, which must keep to the layout exactly, as the first record or as
        the one named ``record``."""
        return self._node(bytes(data), self.records[record] if record else self.root, 0)

    def _node(self, data, record, at):
        node = record.unpack(data, at)
        parts = {name: self._part(data, record, node, part) for name, part in record.parts.items()}
        node.update(parts)
        return node

    def _part(self, data, record, node, part):
        at = _term(part["at"], node) if "at" in part else node.at + record.size
        if "bytes" in part:
            return self._bytes(data, at, part["bytes"], node)
        child = self.records[part["record"]]
        if "count" not in part and "stop" not in part:
            return self._node(data, child, at)
        count, rows = part.get("count", "rest"), []
        left = len(data) if count == "rest" else _term(count, node)
        while len(rows) < left and not (count == "rest" and "stop" not in part and at == len(data)):
            if "stop" in part and not child.field(data, part["stop"], at):
                break
            rows.append(self._node(data, child, at))
            step = _term(part.get("step", child.size), rows[-1])
            if step < 1:
                raise FormatError(f"{child.name} at {at} has no length")
            at += step
        return rows

    @staticmethod
    def _bytes(data, at, size, node):
        if not 0 <= at <= len(data):
            raise FormatError(f"position {at} is outside the data")
        if size == "rest":
            return data[at:]
        if size == "text":
            return data[at:].split(b"\0", 1)[0]
        end = at + _term(size, node)
        if end > len(data):
            raise FormatError(f"{end - at} bytes at {at} run past the data")
        return data[at:end]


def load(path) -> Layout:
    """The layout in the TOML file at ``path``."""
    path = Path(path)
    return Layout(path.stem, tomllib.loads(path.read_text("utf-8")))


@cache
def layout(name) -> Layout:
    """The packaged layout ``name``, one of :func:`names`."""
    if name not in names():
        raise KeyError(name)
    return load(files(__package__) / "data" / f"{name}.toml")


@cache
def names() -> tuple[str, ...]:
    """The packaged layouts."""
    found = (path.name for path in (files(__package__) / "data").iterdir())
    return tuple(sorted(name.removesuffix(".toml") for name in found if name.endswith(".toml")))


def identify(data) -> str | None:
    """The packaged layout whose signature ``data`` starts with, the longest if several do."""
    best, length = None, 0
    for name in names():
        root = layout(name).root
        size = sum(f.size for f in root.fields.values() if f.kind == "bytes" and f.allowed)
        if size <= length:
            continue
        try:
            for field in root.fields.values():
                if field.kind == "bytes" and field.allowed:
                    root.field(data, field.name)
        except FormatError:
            continue
        best, length = name, size
    return best
