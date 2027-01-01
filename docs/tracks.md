# Disk track images

These modules give what an image stores of each track. They do not decode
sectors, or turn flux into bits.

```python
from retrochipformat import g64, imd, nib, p64, scp

g64.read(data).tracks[0, 36].data              # GCR bytes of side 0, halftrack 36 (track 18)
nib.read(data).entries[0].density & 3          # the zone the first capture was read at
scp.intervals(scp.read(data).tracks[34].revolutions[0].words)    # ticks between transitions
p64.read(data).tracks[0, 36].count             # pulses in the halftrack
imd.read(data).tracks[0].sectors[0].data
```

Halftrack 2 is track 1, and 3 is track 1.5. G64 and P64 tracks are keyed by side
and halftrack. SCP tracks are keyed by their place in the image's table.

| Format | Notes |
| --- | --- |
| G64, G71 | `speed` is the track's zone, or a `bytes` of each byte's zone. `ext` has the SPS extension's records. Tracks longer than the header's size are read. |
| NIB, NB2 | An image with room for 16 captures of each entry is an NB2. |
| SCP | Words stay as stored. An interval may span the index, so join the words of revolutions before `intervals`. Extended images are refused. A footer is not read, and the checksum is not checked. |
| SCP writing | `encode` makes words of intervals. It lengthens a multiple of 65536 ticks by one, as words cannot hold it. |
| P64 | Every CRC is checked. Chunks other than halftracks are left out. |
| IMD | `write` compresses a sector of one repeated byte, and writes a map only where the IDs need one. |

KryoFlux streams mix codes of one to three bytes with out-of-band blocks.
`layout("kryoflux")` has the codes as constants and the blocks as records.

`layout("gcr")` has the nibble codes, the 1541's speed zones and the blocks of a
sector. `layout("mfm")` has the marks, sync words, gaps and CRC of IBM's framing.
