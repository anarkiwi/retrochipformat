"""Binary file layouts of retro machines. ``docs/layouts.md`` describes the TOML files.

:func:`layout` gives a packaged format and :func:`load` one of your own. The modules ``crt``,
``t64``, ``disk``, ``g64``, ``nib``, ``scp``, ``p64``, ``imd``, ``vsf``, ``ay`` and ``tap`` read
the formats that need more than their layout; ``scp`` and ``tap`` need numpy.
"""

from .layout import Field, FormatError, Layout, Node, Record, identify, layout, load, names

__all__ = [
    "Field",
    "FormatError",
    "Layout",
    "Node",
    "Record",
    "identify",
    "layout",
    "load",
    "names",
]
