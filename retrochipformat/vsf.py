"""VICE snapshots: their modules, and the chips whose records the layout describes."""

from typing import NamedTuple

from .layout import FormatError, Node, layout

_LAYOUT = layout("vsf")
_HEADER, _RELEASE = _LAYOUT.records["header"], _LAYOUT.records["release"]
_MODULE, _CHIPS = _LAYOUT.records["module"], _LAYOUT.extra["module"]
#: x64sc's VIC-II models by name.
MODELS = _LAYOUT.values["model"]


class Module(NamedTuple):
    """One module: its name, version and the bytes after its header."""

    name: str
    major: int
    minor: int
    body: bytes


class Snapshot(NamedTuple):
    """A snapshot's machine, such as ``C64SC``, and modules by name."""

    machine: str
    modules: dict[str, Module]


def _text(raw):
    return raw.split(b"\0", 1)[0].decode("latin-1")


def read(data) -> Snapshot:
    """The modules of snapshot ``data``."""
    data = bytes(data)
    machine, at = _text(_HEADER.unpack(data)["machine"]), _HEADER.size
    if data.startswith(_RELEASE.fields["release_magic"].allowed[0], at):
        at += _RELEASE.size
    modules = {}
    while at < len(data):
        row = _MODULE.unpack(data, at)
        end = at + row["length"]
        name = _text(row["name"])
        if row["length"] < _MODULE.size or end > len(data):
            raise FormatError(f"module {name!r} at {at} runs past the snapshot")
        modules[name] = Module(name, row["major"], row["minor"], data[at + _MODULE.size : end])
        at = end
    return Snapshot(machine, modules)


def chip(module: Module) -> Node:
    """The fields of a chip's ``module``, and a REU's ``ram``."""
    known = _CHIPS.get(module.name)
    if known is None:
        raise FormatError(f"no record of module {module.name}")
    first, last = known["minor"]
    if module.major != known["major"] or not first <= module.minor <= last:
        raise FormatError(f"{module.name} version {module.major}.{module.minor} is not known")
    return _LAYOUT.read(module.body, known["record"])
