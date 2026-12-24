# Formats of the data files

The layouts that `tools/mkds/files.py` reads and `tools/extract_data.py` turns into
readable files. Graphics, models, collision and sound are not covered here.
All numbers are little-endian. "fx32" is a signed 32-bit number with 12 bits
after the point, "fx16" the same in 16 bits.

A field is described here only if its meaning could be checked against other data;
the check is mentioned where it is not obvious. The rest is called unknown, and
the tool names such fields after their offset (`u14`).

## Extracting

    python3 tools/extract_data.py ROM... [-o OUT] [--only PATTERN] [--list]

Every file is written under the same path as on the cartridge, and an archive
becomes a directory. Next to files with a known layout there is a `.json` version,
and course maps also get an `.svg` seen from above. The default place is
`build/<release>/assets`, which git ignores.

All files of all releases come out without an error:

| Release | Files | With a readable version |
|---|---:|---:|
| `us`, `eu` | 4594 | 238 |
| `jp` | 3165 | 171 |
| `kr` | 3568 | 190 |
| `demo_jp` | 3177 | 171 |
| `demo_eu` | 1522 | 69 |
| `demo_us` | 1520 | 67 |

## Packed files

Byte 0 is the scheme, always 0x10, and the next three bytes are the unpacked size.
Then follow groups of a flag byte and eight items, highest bit first. A clear bit
is one plain byte. A set bit is a two-byte reference: the high four bits plus 3 are
the length, the other twelve plus 1 the distance back.

## Archives (`.carc`)

Unpacked, a header with the tag `NARC` and three parts:

| Part | Contents |
|---|---|
| BTAF | number of files (u16), then start and end of each (u32 each) |
| BTNF | names, in the same form as the name table of the cartridge |
| GMIF | the files themselves |

## Messages (`.bmg`)

`MESGbmg1`, the size, the number of parts, and at 0x10 the encoding: 2 for
UTF-16. One test file of the spring trial versions has 1 and one-byte characters.
The parts start at 0x20.

- INF1: number of messages (u16), size of an entry (u16), four more bytes, then the
  entries, which are offsets into DAT1. Offset 0 is an empty slot.
- DAT1: the texts, ended by a zero. The code 0x1A starts a control sequence; the
  byte after it is the length of the whole sequence. The tools show it as
  `{bytes}`.

## Course maps (`.nkm`)

`NKMD`, version (u16), size of the header (u16), then one offset (u32) for each
section, counted from the end of the header. A section is a four-letter tag, the
number of records (u16), two more bytes, and the records. STAG is the exception:
one record directly after the tag. The versions are compared in
[files.md](files.md); the sizes below are those of version 0x25.

Positions are three fx32 numbers x, y, z with y up. Rotations are three fx32
numbers in degrees.

### OBJI, 60 bytes: objects

| At | Type | Field |
|---:|---|---|
| 0 | fx32 x3 | position |
| 12 | fx32 x3 | rotation |
| 24 | fx32 x3 | scale |
| 36 | u16 | object number |
| 38 | s16 | route it follows, -1 for none |
| 40 | s16 x7 | settings, their meaning depends on the object |
| 54 | s16 | the same for every object: groups that can be hidden, part of the race |
| 56 | u32 | bit 0: the object is there in time trials |

The settings of each object are listed in [map-objects.md](map-objects.md).

### PATH, 4 bytes, and POIT, 20 bytes: routes

PATH: number (u8), 1 for a closed loop (u8), number of points (u16). The points of
all routes stand one after another in POIT, and the counts add up in all 124 maps.
In 112 of the 119 longer routes marked as loops the last point is one ordinary
step from the first.

POIT: position, number within the route (u16), then unknown values. The number at
14 is probably a waiting time; 60 to 120 are common.

### STAG, 40 bytes: the stage

Course number (u16; not the one of the program's table), then laps for races or
seconds for battles (u16). The four u16 numbers from 24 are colours. The rest is
unknown.

### KTPS, KTP2, KTPC, KTPM, 28 bytes: start points

Position, rotation, unknown (s16), number (s16). KTPS is the start, with eight
entries in battle maps, numbered 0 to 7.

### KTPJ, 32 bytes: respawn points

| At | Type | Field |
|---:|---|---|
| 0 | fx32 x3 | position |
| 12 | fx32 x3 | rotation |
| 24 | s16 | point of the drivers' route to go on from |
| 26 | s16 | point of the item route to go on from |
| 28 | s16 | own number |
| 30 | s16 | unknown, always 0 |

The two points are close by: in race maps the item point is among the four nearest
for 292 of 299 respawns.

### CPOI, 36 bytes, and CPAT, 12 bytes: checkpoints

| At | Type | Field |
|---:|---|---|
| 0 | fx32 x4 | the two ends of the line: x, z, x, z |
| 16 | fx32 x2 | direction of the line, (x2 - x1) / length and (z2 - z1) / length |
| 24 | fx32 | distance to the middle of the next checkpoint |
| 28 | s16 | link, set only at the end of a part |
| 30 | s16 | link, set only at the start of a part |
| 32 | s16 | key number, -1 for ordinary checkpoints; 0 is the finish line |
| 34 | u8 | respawn point |
| 35 | u8 | 0, or 1 in two maps, unknown |

The direction agrees with the ends for all 3664 checkpoints of `us`.

CPAT, IPAT and EPAT divide their points into parts:

| At | Type | Field |
|---:|---|---|
| 0 | u16 | first point |
| 2 | u16 | number of points |
| 4 | s8 x3 | parts that follow, -1 for none |
| 7 | s8 x3 | parts that come before |
| 10 | s8, u8 | unknown |

### IPOI, 20 bytes, and EPOI, 24 bytes: item route and drivers' route

Position, radius (fx32), then unknown values. The parts are in IPAT and EPAT.

Battle maps have MEPO and MEPA instead of EPOI and EPAT. A MEPA record is 20
bytes: first point, number of points, then eight and eight links. Here the links
name points, not parts.

### AREA, 72 bytes: areas

| At | Type | Field |
|---:|---|---|
| 0 | fx32 x3 | position, in the middle of the floor |
| 12 | fx32 x3 | size, 1 stands for 100 units |
| 24 | fx32 x9 | the three axes of the box |
| 60 | | unknown |
| 67 | s8 | camera to switch to, -1 for none |
| 68 | u8 | type; 1 for camera areas |

With this reading the camera areas of the race maps contain all 2807 points of the
drivers' routes.

### CAME, 76 bytes: cameras

| At | Type | Field |
|---:|---|---|
| 0 | fx32 x3 | position |
| 12 | fx32 x3 | unknown, mostly 0 |
| 24 | fx32 x3 | probably where it looks at first |
| 36 | fx32 x3 | probably where it looks at last |
| 48 | u16, fx16 x2 | first angle of view in degrees, its sine and cosine |
| 54 | u16, fx16 x2 | last angle of view, the same way |
| 60 | u16 | probably the speed of zooming |
| 62 | u16 | type, 0 to 8 |
| 64 | s16 | route it follows, -1 for none |
| 66 | u16 | speed on the route |
| 68 | u16 | probably the speed of turning |
| 70 | u16 | probably the duration, in 1/60 second |
| 72 | s16 | next camera, -1 for none |
| 74 | u8 x2 | marks the first cameras of a scene |

## Missions (`mission.mr`)

`NKMR`, the number of entries (u32), then entries of 44 bytes. The spring trial
versions have 42 bytes per entry; only the fields up to the course are read there.

| At | Type | Field |
|---:|---|---|
| 0 | u16 | time limit, 1/60 second |
| 2 | u16 | par time for the rank, 1/60 second |
| 4 | s16 | points for the rank per 1000/60 seconds under the par time |
| 6 | u8 | mission number |
| 7 | u8 | type, see [missions.md](missions.md) |
| 8 | u8 | course |
| 9 | u8 | engine class: 0, 1, 2 for 50cc, 100cc, 150cc; 3 only in mission 46 |
| 10 | u8 | character |
| 11 | u8 | kart |
| 12 | u8 | message in `mission.bmg` |
| 14 | u8 | row of the camera distance table, 0 or 1 |
| 15 | u8 | goal, how many of something |
| 16 | s16 | frames between the success and the result |
| 20 | u16 x4 | numbers of the objects that count |
| 28 | u16 | flags, see [missions.md](missions.md) |
| 30 | u8 x2 | character and kart of the opponent, 255 for none |
| 32 | text | name, `mrNN` |

`missionTable.mtbl`: `NKMT`, levels (u16), missions per level (u16), then the
mission numbers, one byte each.

## Tables

| File | Layout |
|---|---|
| `ItemSlotList.dat` | number of tables (u8); each table: places (u8), items (u8), then for each item one byte per place |
| `rankpoint.rpt` | `NKPT`, size of the file (u32), rows of 8 bytes |
| `ranktimeGP.rtt` | `NKTT`, size (u32), number of rows (u16), nine weights of the driving score (u16, see `scenes.md`), then course and three target times for 50cc, 100cc and 150cc (u16 each, 1/60 second) |
| `staff_ghost_time.bin` | 40 u32 in milliseconds, for courses 1 to 40 |
| `kart_appear.ktbl` | `NKKT`, karts (u8), characters (u8), then a byte for each pair |
| `grpconf.tbl` | rows of 16 bytes, one per object, see below |

A row of `grpconf.tbl` overrides what the program says about an object. All eight
numbers are u16, distances and sizes in whole units:

| At | Field |
|---:|---|
| 0 | object number, which may be up to 999 |
| 2 | 0: the next two are not used; 1: use them; 2 or more: use them and draw the object only near the camera |
| 4 | radius for the view test |
| 6 | greatest distance at which it is drawn |
| 8 | shape for hits; 0: this and the sizes are not used |
| 10 | three sizes of that shape |

Some more are written to JSON as plain rows of numbers. Only the size of a row is
known, from the file size and from values that repeat at that distance:

| File | Row |
|---|---|
| `kartphysicalparam.bin` | 38 numbers of 32 bits, 50 rows; older versions 37 or 36 numbers |
| `kartAIparam.bin` | 36 numbers of 32 bits, 40 rows |
| `charphysicalparam.bin` | 2 numbers of 32 bits, 13 rows; older version one of 16 bits |
| `kartmenuparam.bin` | 6 numbers of 16 bits, 50 rows |
| `charmenuparam.bin` | 1 number of 16 bits, 13 rows |
