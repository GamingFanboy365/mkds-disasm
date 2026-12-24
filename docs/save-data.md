# Save data

The card has 256 KB of flash memory for saving. The code for it has names that start
with `SaveIo_` (reading, writing, disguise), `Save_` (the blocks and their contents)
and `WorkerThread_` in `annotations/us/menu.txt`. The layout below is the same in all
releases; it was read from the `us` code.

## Blocks

The file begins with eight characters: `MKDS` and the version `SV10`. After that come
blocks, each with a four-character mark at its start (in the first one the mark follows
the eight characters).

| mark | content | first copy | second copy | size |
|---|---|---|---|---|
| `NKSY` | system: name, unlocked things, flags | `00000` | `30F00` | `100` |
| `NKEM` | own emblem | `00100` | `31000` | `300` |
| `NKGP` | Grand Prix records | `00400` | `31300` | `400` |
| `NKTA` | time trial records | `00800` | `31700` | `1600` |
| `NKMR` | mission records | `01E00` | `32D00` | `100` |
| `NKFL` | list of friends | `01F00` | `32E00` | `C00` |
| `NKFE` | emblems of friends, 12 blocks | `02B00` + n * `B00` | `33A00` + n * `B00` | `B00` |
| `NKPG` | own ghosts, one per course, 32 blocks | `0AF00` + n * `E00` | none | `E00` |
| `NKDG` | received ghosts, 10 blocks | `26F00` + n * `1000` | none | `1000` |

The used part ends at `3BE00`. All numbers are hexadecimal.

`g_saveData` (`0217A9E8`) holds pointers to the blocks in memory. Ghosts are read when they
are needed, everything else at the logo.

## Check sum and disguise

The last four bytes of a block are:

| offset from the end | content |
|---|---|
| -4 | two bytes from the console's tick counter, so usually different for each writing |
| -2 | CRC-16 of the block, high byte first (polynomial 0x1021, start value 0) |

For the check sum the two random bytes count as zero. Afterwards the whole block, in the first one
without those eight characters, is changed word by word: each 32-bit word is combined by exclusive or with the sum of one word
from each of four tables of 11, 17, 19 and 29 words (`021545D8`, `02154604`,
`02154648`, `02154694`). The position moves on by one per word in the first table, and
each table that is through moves the next one on. The starting position in the
table of 29 is random too, and is not stored: on reading, the game tries all
29 on the first word until the expected mark appears.

So the same content looks different after each saving. The secret is only in
the program; there is nothing bound to the console.

## Reading and repairing

At the logo all blocks with two copies are read. The first copy is taken if its mark and
check sum are right, otherwise the second. The results are:

| result | meaning | what happens |
|---|---|---|
| 0 | fine | |
| 2 | card does not answer | notice, the game stops |
| 3 | some block bad in both copies | message; the bad blocks are reset, the good ones kept |
| 4 | first eight characters differ | everything is created anew without a question |

There is no conversion from older versions: a file whose version is not `SV10`
is treated like an empty card.

The two copies are written one after the other, first copy first, so one of them is always
whole when the power fails. Code for choosing the newer copy is there, but
the bytes it compares are cleared before, so it always decides for the first.

Writing is a job for the worker thread (`WorkerThread_…`), which also loads pictures
and models, so that menus keep moving; the library reads back what it wrote and tries again when it differs.

Holding A, B, X, Y, L and R while the logo is shown leads to the question whether
all data shall be erased, with No selected. Yes erases everything and asks for the
nickname again. If the save data is empty, it is erased without a question. Both were
seen in the emulator.

## Contents

Offsets are within the block. Names are 10 characters of 2 bytes.

**System** (`NKSY`)

| offset | content |
|---|---|
| `+0C` | nickname |
| `+20` | unlock bits, 4 bytes, see `scenes.md` |
| `+24` | rating for Wi-Fi matches, starts at 5000 |
| `+26` | own ghosts present, a bit per course |
| `+2A` | received ghosts present, a bit per place |
| `+31` | flags: bit 0 nickname set, bit 3 do not use the own emblem |
| `+4C` | user data of the online service |

**Emblem** (`NKEM`): `+4` bit 0 one was drawn, `+8` picture of 32 x 32 pixels with 16 colours,
0x200 bytes.

**Grand Prix** (`NKGP`): from `+4`, 28 bytes for each of 4 classes x 8 cups: driver and kart,
points, rank, trophy (0 gold, 1 silver, 2 bronze, 3 none), time, name. The rank rises
from 0, the worst letter, to 7, three stars; 9 means "none".

The stars beside a name come from here: `Save_GetStarRank` (`02056208`) takes the lowest
rank of all 32 cups. If it is 5, 6 or 7 the player has one, two or three stars; one
cup without a star, or not yet driven, is enough to have none.

**Time trial** (`NKTA`): from `+4`, 28 bytes for each of 6 tables x 32 courses: driver, time,
kart, name. Tables 0 to 4 are the five best times; table 5 is the best lap.

**Missions** (`NKMR`): from `+4`, a byte for each of the levels x 9 stages: bit 0 done,
bits 1-7 rank.

**Ghost** (`NKPG`, `NKDG`)

| offset | content |
|---|---|
| `+04` | driver (4 bits), kart (6), course (6), year (7), month (4), day (5) |
| `+08` | bit 0 valid, bit 1 has an emblem, bits 2-3 region, 8-14 minutes, 15-21 seconds, 22-31 milliseconds |
| `+0C` | name |
| `+20` | five lap times, 3 bytes each |
| `+2F` | stars |
| `+30` | recorded buttons, 0xDCC bytes |

A received ghost carries the emblem (0x200 bytes) at `+30` and the buttons after it.

The region has only two bits. Korea is region 4 in the program, so a ghost made on
a Korean card is stored as region 0, Japan.

A recording is a list of pairs: the state of the buttons and for how many frames it
lasted (`GhostRecorder_AddFrame`, `0204A798`). The list has room for 1764 pairs, and when
it is full the recording stops. The `us` and `eu` programs write one pair, two bytes, too far just before that;
`jp` and `kr` check it, see `version-code-differences.md`.
