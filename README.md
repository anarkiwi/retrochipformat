# retrochipformat

Binary file layouts of retro machines, for Python and Rust. Each format is a
TOML file naming its records, fields, constants and how its parts are found.

| Format | Python | Rust |
| --- | --- | --- |
| CRT cartridges | `crt.read`, `crt.write` | `crt` |
| TAP tapes | `tap.read`, `tap.write` (needs numpy) | `tap` |
| T64 tape containers | `t64.read` | `t64` |
| PC64 files (`.p00`) | `layout("p00")` | `p00` |
| D64, D71 and D81 disks | `disk.read_directory`, `disk.read_files`, `disk.new`, `disk.write_file` | `cbmdos` (directory entries) |
| G64 and G71 track images | `g64.read`, `g64.write` | `g64` |
| NIB and NB2 captures | `nib.read`, `nib.write` | `nib` |
| SuperCard Pro flux images | `scp.read`, `scp.write` (needs numpy) | `scp` |
| P64 flux images | `p64.read`, `p64.write` (pulses stay range-coded) | `p64` |
| KryoFlux streams | `layout("kryoflux")` | `kryoflux` |
| ImageDisk images (`.imd`) | `imd.read`, `imd.write` | `imd` |
| Commodore GCR and IBM MFM | `layout("gcr")`, `layout("mfm")` | `gcr`, `mfm` |
| VICE snapshots | `vsf.read`, `vsf.chip` | `vsf` |
| AY/EMUL music | `ay.read` | `ay` |
| Atari 7800 cartridges (`.a78`) | `layout("a78")` | `a78` |
| Vectrex cartridges | `layout("vec")` | `vec` |
| PETSCII and screen codes | `petscii.PETSCII`, `petscii.SCREEN`, `petscii.ascii_table` | `petscii` |

PSID and RSID are in [pypsid](https://github.com/anarkiwi/pypsid), and the
machines' hardware is in [retrochipmap](https://github.com/anarkiwi/retrochipmap).

## Python

```sh
pip install retrochipformat          # or retrochipformat[numpy] for TAP and SCP
```

```python
from retrochipformat import crt, identify, layout, load

image = open("game.crt", "rb").read()
identify(image)                                # "crt"
cart = crt.read(image)
cart.hw_type == crt.HW_TYPES["ocean"]
crt.write(cart)

a78 = layout("a78")
game = a78.read(open("game.a78", "rb").read())
game["title"], game["rom"]
bool(game["tv_type"] & a78.bits["tv_type"]["pal"])

mine = load("save_game.toml")                  # your own format
mine.records["header"].pack(version=2)
```

## Rust

`no_std`, without dependencies or allocation: one struct per record.

```toml
retrochipformat = { git = "https://github.com/anarkiwi/retrochipformat", tag = "v0.4.0" }
```

```rust
use retrochipformat::a78::{Header, TV_TYPE_PAL};

fn is_pal(image: &[u8]) -> Option<bool> {
    Some(Header::parse(image)?.tv_type & TV_TYPE_PAL != 0)
}
```

## Documentation

- [Layout files](docs/layouts.md)
- [Disk track images](docs/tracks.md)
- [Development](docs/development.md)
