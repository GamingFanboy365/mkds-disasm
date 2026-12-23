# 3D formats

What `tools/extract_3d.py` reads: models, textures, their animations, course
collision and particle files. Everything here was worked out from the files of
the seven known releases and checked against them; the last section says how,
and what is still open. All numbers are little-endian. *fx32* and *fx16* are
signed fixed-point numbers with 12 fraction bits.

| Extension | Signature | Content |
|---|---|---|
| `.nsbmd` | `BMD0` | models, often with their textures |
| `.nsbtx` | `BTX0` | textures and palettes only |
| `.nsbca` | `BCA0` | joint animation |
| `.nsbta` | `BTA0` | texture placement animation |
| `.nsbtp` | `BTP0` | texture pattern animation (swaps textures) |
| `.nsbma` | `BMA0` | material colour animation |
| `.kcl` | none, starts with `3C 00 00 00` | collision |
| `.spa` | ` APS` | particle emitters and their textures |

## Which texture belongs to which model

A model names its textures and palettes; it does not say where they are.

- Items, course objects and nearly all models of the two early demos (`demo_eu`
  and `demo_us`) carry them in their own `TEX0` part.
- Karts and characters have a `.nsbtx` of the same name next to the `.nsbmd`.
- `course_model` and `course_model_V` (the distant scenery) of
  `data/Course/X.carc` have theirs in `data/Course/XTex.carc`, under the same
  file name.

With these three rules every texture name of every model resolves. Palettes are
usually called `<texture>_pl`, cut to 16 letters, but by no means always.

## Common frame

The first six kinds of files start alike:

| At | Size | |
|---|---|---|
| 0 | 4 | signature |
| 4 | 2 | `FEFF` |
| 6 | 2 | version: 2 for models, 1 for the others |
| 8 | 4 | file size |
| 12 | 2 | header size, 16 |
| 14 | 2 | number of parts, then one 32-bit offset for each |

A part is a four-letter tag, its size and its content: `MDL0`, `TEX0`, `JNT0`,
`SRT0`, `PAT0` or `MAT0`.

### Name tables

Named things are always listed in the same kind of table:

| At | Size | |
|---|---|---|
| 0 | 1 | 0 |
| 1 | 1 | number of entries *n* |
| 2 | 2 | size of the table |
| 6 | 2 | where the records are |
| 8 | 4(*n*+1) | search tree, only needed to look a name up fast |

The records start with their own size and the distance to the names (two 16-bit
numbers), then come *n* records and *n* names of 16 bytes, padded with zeros.
A record is mostly just an offset.

## Models (`MDL0`)

The part holds a name table with the offset of each model from the start of the
part. All files have one model except `dbgprim.nsbmd`, which has four.

| At | |
|---|---|
| 0x00 | size |
| 0x04 | offset of the render list |
| 0x08 | offset of the materials |
| 0x0C | offset of the meshes |
| 0x10 | offset of the blending matrices |
| 0x15 | bone scaling rule: 0, or 1 = a bone can cancel its parent's scale |
| 0x16 | texture placement rule, always 0 |
| 0x17 | number of bones, then of materials, then of meshes (one byte each) |
| 0x1C | position scale (fx32) and its inverse |
| 0x24 | number of vertices, polygons, triangles, quads (16 bits each) |
| 0x2C | bounding box: least x, least y, **greatest** z, width, height, depth (fx16) |
| 0x38 | scale of the bounding box and its inverse |
| 0x40 | name table of the bones, offsets from here |

Four tree and pipe models in the two early demos are of **version 1**, which
lacks the word at 0x10 and the two at 0x38. In twelve models, nearly all in
courses left over from development, the box is only half as big as the model.

### Bones

Flags (16 bits), one fx16, then only what the flags do not rule out:

| Bit | |
|---|---|
| 0 | no translation, else three fx32 |
| 1 | no rotation |
| 2 | no scale, else three fx32 and their three inverses |
| 3 | the rotation is a turn about one axis |
| 4-7 | for these: which of the nine matrix entries is 1 |
| 8-10 | for these: that entry is -1; *c* = -*b*; *d* = -*a* |

A turn about one axis stores only *a* and *b* of the 2x2 rest `a b / c d`. Any
other rotation is a full matrix, whose first entry is the fx16 after the flags
and whose other eight follow. Matrices are written row by row and apply to row
vectors.

### Render list

One byte per operation: the low five bits say what, the high three are options.

| Op | Parameters | |
|---|---|---|
| 0 | | nothing |
| 1 | | end |
| 2 | bone, visible | switch drawing on or off |
| 3 | slot | take the current matrix from the stack |
| 4 | material | select a material |
| 5 | mesh | draw |
| 6 | bone, parent, flags | multiply the bone's matrix onto the current one |
| 7 | bone | turn to face the viewer |
| 8 | bone | the same, but stay upright |
| 9 | slot, *n*, *n* times (slot, bone, weight/256) | blend matrices |
| 11 | | apply the position scale; with option 1 undo it |
| 12 | material, 0 | use the reflection texture mapping |

Ops 6 to 8 take a stack slot to store into (option 1) and one to start from
(option 2), in this order, after their other parameters. Bit 0 of the flags of
op 6 cancels the parent's scale. No file uses op 9 or matrix blending: every
vertex hangs on exactly one bone, chosen inside the mesh.

### Materials

Two 16-bit offsets come first, of a table texture name -> materials and one
palette name -> materials (record: offset of a list of material numbers and
its length). Then follows the name table of the materials themselves.

| At | |
|---|---|
| 0x02 | size |
| 0x04 | diffuse and ambient colour; bit 15: diffuse is also the plain vertex colour |
| 0x08 | specular and emission colour |
| 0x0C | polygon attributes: lights (bits 0-3), mode (4-5; 3 = shadow volume), show back (6) and front (7), translucent pixels set depth (11), alpha (16-20) |
| 0x14 | texture settings: repeat s/t (16, 17), mirror s/t (18, 19), coordinate source (30-31) |
| 0x1E | flags |
| 0x20 | texture width and height |
| 0x24 | two fx32, always 1 |

With flag bit 0 the texture is placed by scale, rotation and offset, which
follow at 0x2C unless bits 1, 2 or 3 rule them out (two fx32, two fx16 for sine
and cosine, two fx32). Rotation occurs only on trophies, together with the
reflection mapping, where normals and not texture coordinates pick the texel.

### Meshes

A 16-byte head gives the offset and size of a list for the geometry hardware:
four command bytes in a word, then the parameters of these four. Only these
commands occur: matrix from stack slot (0x14), colour (0x20), normal (0x21),
texture coordinate (0x22, in 1/16 texel), vertex in its six encodings
(0x23-0x28), begin (0x40: triangles, quads, triangle strip, quad strip) and end
(0x41). A normal means that the game's lights decide the colour; most meshes have
either colours or normals.

## Textures (`TEX0`)

| At | |
|---|---|
| 0x0C | size of the texels / 8 |
| 0x0E | offset of the texture table |
| 0x14 | offset of the texels |
| 0x24 | offset of the texels of block-compressed textures |
| 0x28 | offset of their block infos |
| 0x30 | size of the palettes / 8 |
| 0x34 | offset of the palette table |
| 0x38 | offset of the palettes |

A texture record starts with the hardware's settings: offset / 8 (bits 0-15),
width and height as 8 << *n* (20-22, 23-25), format (26-28), colour 0 is clear
(29). A palette record starts with offset / 8.

| Format | |
|---|---|
| 1 | 5 bits colour, 3 bits alpha |
| 2, 3, 4 | 4, 16, 256 colours |
| 5 | blocks of 4x4 texels |
| 6 | 3 bits colour, 5 bits alpha |
| 7 | direct 15-bit colour, bit 15 = opaque |

Most textures are of format 5. Each block has four bytes, two bits per texel,
and a 16-bit info: palette position / 2 (bits 0-13) and mode. Colours 0 and 1
always come from the palette, and by mode: 0: colour 2 too, 3 is clear; 1:
colour 2 is the average, 3 is clear; 2: all four from the palette; 3: colours 2
and 3 are 5:3 and 3:5 mixtures.

## Animations

Each part is a name table of animations. An animation starts with a four-byte
mark (`J..AC`, `M..AT`, `M..PT`, `M..AM`) and its number of frames.

A changing value is a list of samples. Two bits give the distance of the
samples: 1, 2 or 4 frames. In the last two cases this holds up to a stored
frame, after which there is one sample per frame.

**Joints.** At 6 the number of bones, at 12 and 16 the offsets of the two
rotation pools, at 20 a 16-bit offset per bone. A bone has flags, with its
number in the top byte, and then translation, rotation and scale:

| Bit | |
|---|---|
| 0 | does not move at all |
| 1, 2 | no translation; keep the model's |
| 3-5 | x, y, z constant |
| 6, 7 | no rotation; keep the model's |
| 8 | rotation constant |
| 9, 10 | no scale; keep the model's |
| 11-13 | x, y, z constant |

A changing value has a word (stored frame: bits 16-28, fx16 samples: 29,
distance: 30-31) and an offset. Scales are stored in pairs, value and inverse.
A rotation is a 16-bit index: with bit 15 set into the pool of one-axis turns
(6 bytes: entry and signs as for bones, *a*, *b*), otherwise into the pool of
full ones (10 bytes). These hold the first five matrix entries in the high 13
bits of five numbers; the low three bits of numbers 5, 1, 2, 3, 4, strung
together, are the sixth. The third row is the cross product of the other two.

**Texture placement.** Per material five pairs of words: scale s, scale t,
rotation, offset s, offset t. First word: stored frame (0-15), fx16 (28),
constant (29), distance (30-31). Second word: the value or an offset.

**Texture pattern.** Lists of texture and palette names, and per material a list
of (frame, texture number, palette number).

**Colours.** Per material a word each for diffuse, ambient, specular, emission
and alpha: value or offset (0-15), stored frame (16-28), constant (29), distance
(30-31). Alpha runs from 0 to 31.

## Collision (`.kcl`)

| At | |
|---|---|
| 0x00 | offset of the corner points (three fx32 each) |
| 0x04 | offset of the directions (three fx16 each) |
| 0x08 | offset of the triangles, **minus 16**, as they are numbered from 1 |
| 0x0C | offset of the search tree |
| 0x10 | fx32, 30 in every file |
| 0x14 | least corner of the searched space (three fx32) |
| 0x20 | three masks: position bits that must be 0 inside the space |
| 0x2C | three shifts that make a cell number from a position |
| 0x38 | fx32, 25 in every file |

One unit of a drawn course is 16 units here.

A triangle takes 16 bytes: height (fx32), corner point, the direction it faces,
three directions *A*, *B*, *C* in its plane and at right angles to its edges
(16-bit numbers all), and the attribute. With *N* the facing direction, the
other two corners are

    corner + (B x N) * height / ((B x N) . C)
    corner + (A x N) * height / ((A x N) . C)

A few triangles are flat, for example two each in `clock_course` and
`old_noko_sfc`: this divides by zero, and they are left out.

**Search tree.** The position relative to the least corner, in whole units,
gives the cell `z >> s0 << s2 | y >> s0 << s1 | x >> s0`. Its word is either an
offset, from the start of this group of cells, of a group of eight cells of half
the size (ordered x, y, z), or, with bit 31 set, that of a list. The list
follows after two unused bytes and names triangles until a zero.

**Attribute.** Bits 8-12 are the kind of surface. Bits 5-7 pick a variant.
Bit 15 marks nearly everything to drive on, bit 14 walls and what acts as one. Laying the triangles over the
drawn courses shows what some kinds are for:

| Kind | Found under or at |
|---|---|
| 0 | roads, paving, wood, metal grids |
| 1, 2 | loose sand; packed snow |
| 3, 5 | grass, dirt, sand beside the road |
| 6 | mud |
| 7 | dash panels |
| 8 | walls |
| 10 | deep grass, cliffs, sea bed and snow outside the track |
| 11 | water, lava and planes far below the track |
| 12, 18 | panels that throw a kart into the air |
| 13 | brick, wooden and carpet edges |
| 17 | rocks in a river |

The other kinds are in use but could not be told apart from the files alone.

## Particles (`.spa`)

| At | |
|---|---|
| 4 | version, `12_1`; `02_1` in the two early demos |
| 8 | number of emitters, number of textures (16 bits each) |
| 0x10 | size of the emitters, size of the textures |
| 0x18 | offset of the textures |
| 0x20 | the emitters |

In version `12_1` an emitter has 0x58 bytes, the first four of them flags, and
the byte at 0x47 is its texture number. Some flags add a block at its end: bits
8, 9, 11: 12 bytes; 10, 24, 25, 28: 8; 16: 20; 26, 29: 16; 27: 4. The layout of
`02_1` emitters differs and is not known.

A texture has a 32-byte head: signature ` TPS`, settings, size of the texels,
offset and size of the palette, two unused words, size of everything. Settings:
format as above (bits 0-3), width and height as 8 << *n* (4-7, 8-11), repeat
(12, 13), mirror (14, 15), colour 0 is clear (16). The texels follow the head.

## What the extractor writes

`python3 tools/extract_3d.py ROM [-o OUT] [--only PATTERN] [--previews]`

An archive becomes a directory of the same name. Beside each other are

- `NAME.obj`, `.mtl` and `.gltf`: the model in its resting pose. The glTF file is
  complete in itself and knows about mirrored textures; the OBJ uses unfolded
  copies (`*.mirror_s.png` and so on) instead. Vertices with normals get their
  colour from one made-up light, as the real lights are not in the file.
- `NAME.textures/`: PNG. `TEXTURE@PALETTE.png` is the same texture with another
  palette.
- `NAME.nsbca.json` and so on: animations with all their samples.
- `course_collision.obj`: scaled to fit the drawn course; one material per
  attribute, named after kind and attribute.
- With `--previews`: `*.preview.png`, for courses and collision files also
  `*.top.png` (from above, no ceilings), eight poses per joint animation, and
  every step of a pattern animation as `*.pattern.png`. Numpy is optional but
  makes this much faster.

## How this was checked

- All models: the numbers of vertices and triangles that come out of the
  geometry lists equal those in the model's head, and the corners fill the
  stored bounding box, except for the twelve half-sized ones.
- All 62260 rotations of the joint animations have two rows of length 1 at right
  angles, within rounding.
- Every triangle of every collision file of the US release without flat ones is
  in the search tree's list for its own centre (56103 of 56103).
- In the three `12_1` particle files, all emitters together end exactly where
  the textures begin.

Open: how the scale of a placed texture shifts it vertically (taken here as
measured from the bottom edge), the unnamed collision kinds and bits, and most
emitter settings.
