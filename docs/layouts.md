# Layout files

`layout(name)` reads a packaged file and `load(path)` one of your own.

```toml
source = "https://example.org/format.html"
endian = "little"                # or "big"

[record.header]                  # the first record is where the file starts
size = 12
[record.header.fields]
magic = [0, "4s", "SAVE"]        # offset, type, and the value or values allowed
version = [4, "u8"]
rows = [6, "u16"]
text_at = [8, "rel16"]
[record.header.parts]
entries = { record = "entry", count = "rows", step = "length" }
text = { bytes = "text", at = "text_at" }

[record.entry]
size = 4
[record.entry.fields]
length = [0, "u16"]
colours = [2, "u8[2]"]

[values.version]                 # what a field may hold, by name
first = 1

[bits.rows]                      # the flags of a field, by name
packed = 0x8000

[constants]                      # the format's other numbers, each with its type
clock_hz = ["u32", 40_000_000]
```

A field cannot be named `at`, which is a record's position.

## Fields

| Type | Value |
| --- | --- |
| `u8` `u16` `u32`, `s8` `s16` `s32` | an integer |
| `u8[4]` | a tuple of integers |
| `16s` | bytes, as stored |
| `rel16` | a position, stored as a signed distance from the field itself |

Fields may leave gaps but not overlap. Strings in the file are Latin-1.

## Parts

A part is a `record`, or `bytes`. Numbers may be a field of the record that
holds the part, such as `"rows"`, with a constant added, such as `"last+1"`.

| Key | Meaning | Default |
| --- | --- | --- |
| `at` | position in the file | the end of the record |
| `bytes` | length, `"rest"` of the file, or `"text"` up to a zero byte | |
| `count` | how many records; `"rest"` fills the file | one record, not a list |
| `stop` | a field of the repeated record that is zero in the one after the last | |
| `step` | distance to the next record; may be a field of the repeated record, with a constant added | its size |

## Constants

`Layout.constant(name)` is an integer, a tuple for an array type such as `"u8[16]"`,
or bytes. Rust has each as a `const` of its type.

## Other tables

Any other table is kept in `Layout.extra` for the format's module. `cbmdos.toml`
has each disk's zones, label, BAM and interleave, and `vsf.toml` the record and
versions of each module.

## Character sets

`data/text/petscii.toml` is not a layout. It has the 128 characters of each of
the C64's two sets in screen code order, and the rule that gives a PETSCII
code's screen code. `petscii.screen("vic20")` has the VIC-20's and PET's. The
characters are those the Unicode proposal L2/19-025 assigns, except that
PETSCII `$FF` is pi, as the KERNAL draws it.

## Reading and writing

`Layout.read(data)` returns nested `Node` dictionaries of fields and parts, each
with its position `at`. A second argument names a record to read in place of the
first. Reading is strict: anything outside the data, or a constant
that differs, is a `FormatError`, which is a `ValueError`. The format modules
accept the damage that real files are known to have.

`Layout.records[name]` has `unpack(data, at)`, `pack(**values)` and, with numpy,
`dtype()` for arrays of records. Parts are not written: pack each record and
join them.
