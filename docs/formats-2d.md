# 2D formats

What `tools/extract_2d.py` reads: palettes, tiles, screens, sprites and their
animations, fonts, layout lists and a few raw pictures. Everything here was
worked out from the files of the seven known releases and checked against them;
where a field never takes more than one value, the text says so. All numbers are
little-endian.

| Extension | Signature | Content |
|---|---|---|
| `.NCLR` | `RLCN`, `RPCN` in old files | palette |
| `.NCGR`, `.nce.ncgr` | `RGCN` | tiles |
| `.NSCR` | `RCSN` | screen: a map of tiles |
| `.NCER`, `.nce.ncer` | `RECN` | cells: pictures put together from sprites |
| `.NANR` | `RNAN` | cell animations |
| `.NFTR` | `RTFN` | font |
| `.bncl` | `JNCL` | list of placed cells |
| `.bnbl` | `JNBL` | list of touch boxes |
| `.bnll` | `JNLL` | list of placed texts |
| `.lld` | none | list of placed animations (emblem editor) |
| `.spa` | ` APS` | particles; see [formats-3d.md](formats-3d.md) for the format |
| `.nbfc`/`.nbfp`, `.char`/`.pltt` | none | icon and its palette |
| `.nbfs` | none | 256x192 picture |
| `ghost_NNN.bin` | `NKDG` | recorded run; holds the driver's emblem |

Upper and lower case are mixed in extensions. "Old files" are 39 palettes, 39
tile files, 14 cell and 14 animation files, all in `demo_eu` and `demo_us`.
There are no files for multi-cells.

## Common frame

The files whose signature starts with `R` begin alike:

| At | Size | |
|---|---|---|
| 0 | 4 | signature |
| 4 | 2 | `FEFF`; 0 in old files |
| 6 | 2 | version |
| 8 | 4 | file size |
| 12 | 2 | header size, 16 |
| 14 | 2 | number of sections |

A section is a four-letter tag, stored backwards (`TTLP` for `PLTT`), its size
and its body. The size counts the 8 bytes of tag and size, except in old files
and in two more of the early demos: there it counts the body only. The reader
tries the first meaning and takes the second when the sections do not add up.

## Palette (NCLR)

`PLTT`: depth (u32: 3 for banks of 16 colours, 4 for 256), extended palette flag
(u32), size of the colours (u32), offset of the colours in the body (u32, 16).
The size field is often wrong, for example 0; the length of the section is not.

`PCMP`, optional: number of banks (u16), `BEEF`, offset 8 (u32), then the number
of the bank (u16) that each 16 colours of the file go to.

A colour has 5 bits each of red, green and blue, red lowest. Colour 0 of a bank
is clear in sprites and screens.

## Tiles (NCGR)

`CHAR`:

| At | Size | |
|---|---|---|
| 0 | 2 | rows of tiles |
| 2 | 2 | columns; both are `FFFF` when tiles are numbered in one row |
| 4 | 4 | 3: 4 bits a pixel, 4: 8 bits |
| 8 | 4 | numbering for sprites: 0 two-dimensional, `10` one-dimensional |
| 12 | 4 | 0; pixels are stored tile by tile |
| 16 | 4 | size of the pixels |
| 20 | 4 | offset of the pixels, 24 |

A tile is 8x8 pixels, row by row; with 4 bits, the low half is the left pixel.

*Two-dimensional*: the tiles are a sheet 32 wide, and a sprite takes a rectangle
out of it. *One-dimensional*: a sprite's tiles follow each other. The numbers
found are 1621 files with 4 bits and numbering 0, 837 with 4 bits and `10`, and
480 with 8 bits and numbering 0. Larger steps of the one-dimensional numbering
(set in bits 20 and 21) are supported but do not occur.

`CPOS`, optional: position and size of the block in the picture it was cut from.

## Screen (NSCR)

`SCRN`: width and height in pixels (u16), colour mode (u16), kind (u16), size of
the map (u32), the map.

| Kind | Entry |
|---|---|
| 0, text | 16 bits: tile (0-9), mirrored sideways (10), upside down (11), bank (12-15) |
| 1, rotating | 8 bits: tile |
| 2, rotating with 16-bit entries | as kind 0 |

A text screen larger than 256 pixels is stored in blocks of 32x32 entries, left
to right, then down, as the hardware wants it. The other kinds are plain rows.

Colour mode 0 stands for 16 banks of 16 colours, 1 for one of 256, 2 for banks
of 256. It is not always true: `desert_courseTex` has a mode 2 screen on tiles
with 4 bits. The tile file decides.

## Cells (NCER)

A cell is a picture made of hardware sprites. `CEBK`: number of cells (u16),
"has boxes" flag (u16), offset of the cell table (u32, 24), sprite numbering
(u32: 0 one-dimensional, 4 two-dimensional; old files have a stray number here,
and the tile file decides).

A cell record is 8 bytes, or 16 with a box: number of sprites (u16), attributes
(u16), offset of the first sprite from the end of the table (u32), then right,
bottom, left, top (s16). The box is not always the outline of the sprites; it
differs in 2985 of 15067 cells.

A sprite is the hardware's three 16-bit values:

| Value | Bits | |
|---|---|---|
| 1 | 0-7 | y, signed |
| | 8, 9 | rotated; double size, or hidden when not rotated |
| | 10, 11 | 0 normal, 1 see-through, 2 window |
| | 12, 13 | mosaic; 256 colours |
| | 14, 15 | shape: square, wide, tall |
| 2 | 0-8 | x, signed |
| | 12, 13 | mirrored sideways, upside down |
| | 14, 15 | size |
| 3 | 0-9 | first tile |
| | 10, 11 | priority, 0 in front |
| | 12-15 | bank |

With equal priority the earlier sprite is in front. Of 47209 sprites 2272 are
see-through and 63 are windows; none is rotated, hidden or has 256 colours.

`LABL`, optional: offsets (u32) of names, then the names. `UEXT` is a number
without visible use.

Cells such as "NEW RECORD" with `01:23:457` below it are mock-ups that show how
a whole panel should look. A few of them need tiles beyond the end of their file.

## Cell animations (NANR)

`ABNK`: number of animations and of all frames (u16), offsets of the
animations, the frames and the contents (u32).

- Animation, 16 bytes: number of frames, first frame of the loop, kind of
  content, 1 (u16 each), play mode (u32), offset of its frames (u32).
- Frame, 8 bytes: offset of the content (u32), display frames it stays (u16),
  `BEEF`.
- Content: the number of the cell (u16) for kind 0. The reader also knows kind 1
  (turn, scale, position) and 2 (position), but only old files store the 16
  bytes of kind 1, although they say 0.

All 755 animations have play mode 2, a forward loop from frame 0, and no frame is
turned or scaled.

## Font (NFTR)

Offsets point behind the 8-byte head of a section.

- `FINF`: a zero byte, line height (u8), glyph for unknown characters (u16),
  default left edge, width, advance, encoding, then the offsets (u32) of the
  next three. The encoding is 1: UTF-16.
- `CGLP`: width and height of a glyph (u8), bytes per glyph (u16), baseline (s8),
  largest width (u8), bits per pixel (u8), flags (u8), the glyphs. The pixels
  run on across rows without a gap, highest bit first.
- `CWDH`: first and last glyph (u16), offset of the next such section (u32), then
  left edge (s8), width (u8) and advance (s8) of each.
  The width is that of the visible glyph.
- `CMAP`: first and last character (u16), kind (u16), two unused bytes, offset of
  the next map (u32). Kind 0: the first glyph, the rest count up. Kind 1: a
  glyph for each character, `FFFF` for none. Kind 2: a count, then pairs of
  character and glyph.

The version of the fonts in use is `0100`. Those of `Edit.carc` and `Test.carc`
have version 1 and differ: `CWDH` holds two bytes for each glyph, the left edge
and what is left of the advance, and in `FINF` advance and encoding are 0. Their
characters are Unicode as well.

## Layout lists

`JNCL`, `JNBL` and `JNLL` have a head of 8 bytes: signature, 0 and the number of
records (u16 each).

| List | Record |
|---|---|
| `JNCL` | x, y (u16), cell (u32) |
| `JNBL` | x, y (u16), width, height (u8) |
| `JNLL` | x, y (u16), two more u16, offset of the text in the file (u32); UTF-16, ends with 0 |

The low 12 bits of x and y are a signed position on the 256x192 screen. Bits 12
and 13 say what stands there: 0 the left or upper edge, 1 the middle, 2 the right
or lower edge. In text lists, bits 14 and 15 of x say how the lines of a text
are set within its longest one: 0 left, 1 centred, 2 right.

The two extra numbers of a text (`UiLabel_Create`, `021243AC` in `us`):

- First: space added between letters (s8), then between lines (s8).
- Second: colour in the low byte, bits 8-11 the palette of the sprite, bits 12-15
  the number of the font (`MenuFont_Get`).

The fields account for the size of every file exactly.

Later cells lie on top. The drop shadows, two pixels lower right of their
buttons, come first, then the plain buttons, then the chosen ones, so a finished
picture shows everything as chosen.

`.lld`: number of records (u16), the records of 8 bytes, and one more that is
all 0. A record is the number of an animation, x, y and a flag that is not
understood (u16 each).

## Raw pictures

- **Cartridge icon**, in the banner: 32x32 pixels, 4x4 tiles of 4 bits, and 16
  colours. `mkds_banner02.nbfc` with `.nbfp`, and `mb_icon.char` with `.pltt` in
  the early demos, are the same without the banner around them.
- **`snap01.nbfs`** to `snap03`, early demos only: 256x192 pixels of 16 bits,
  which are colours as in a palette.
- **Emblem** in `ghost_NNN.bin`: 32x32 pixels of 4 bits at 0x30, plain rows
  without tiles. The colours of the emblem editor's `emblem_s_b.NCLR` fit it.

## Which files belong together

No file names its partners; the program loads them by name. The extractor
goes by names in turn:

1. A name is split into words. `b` and `bg` (background) and `o` and `obj`
   (sprites) say what it is for, and never match the other kind.
2. The candidate that shares the most words wins, if its tiles suffice, its
   depth and numbering agree and its palette has the banks in use.
3. With names equally close, the same archive comes first, then the one without
   the language, then those with a shorter name. For `Race_ta_us.carc` these are
   `Race_ta.carc`, `Race_us.carc` and `Race.carc`. The language archives hold
   tiles and cells, their palettes are in the common one.

Three groups do not follow their names:

- `Kart_icon_o_all` has 36 cells, three karts for each of 12 drivers. Palettes
  `Kart_icon_o_A`, `_B` and `_C` are for the first, second and third kart.
- `race_mr_m_o` and `race_battle_m_o` have 128 tiles, but their cells use more.
  They replace the first 128 tiles of `race_m_o`.
- `emblem_camera_s_b` and `_o` have a palette of their own name with wrong
  colours, which the program does not name. `emblem_s_b` and `_o` fit.

Without a palette the output is grey, and its JSON says so.

## What the extractor writes

`python3 tools/extract_2d.py ROM [-o OUT] [--only PATTERN] [--list] [-j N]`

The single pictures of a file are in `FILE.cells`, `FILE.animations` or
`FILE.textures`, so all extraction scripts can write to the same place.
An archive becomes a directory, and `FILE.json` beside each picture names the
tiles and palette used, how well their names agree, and what is missing.

| Input | Output |
|---|---|
| palette | swatches, 16 in a row |
| tiles | a sheet of all tiles |
| screen | the picture |
| cells | `FILE.cells/`: a PNG for each cell; `FILE.png`: all, with their numbers |
| animation | `FILE.animations/`: an animated PNG each; times in the JSON |
| font | all glyphs; characters and widths in the JSON |
| layout list | the records; for cells also the assembled screen |
| particles | the textures, singly and together |

See-through and window sprites are drawn solid. The texts of a `.bnll` are not
drawn.

## Open

- `Menu.carc:gp/select_engine_m_leaf.NSCR` and, in `kr`,
  `Title.carc:title_download_m1_EU.NSCR` and `m2` have no tiles that fit.
- `MR_stage4Tex.carc:Map2D/local3.NSCR` comes out scrambled. It is the same
  file as in `old_kinoko_gcTex.carc`, so it belongs to that course's tiles.
