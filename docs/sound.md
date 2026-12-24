# Sound

All sound is in one archive, `data/Sound/sound_data.sdat`. The file format is
described in [formats-sound.md](formats-sound.md); this page is about what the
game keeps in it.

Everything below can be checked with

    python3 tools/sound_survey.py ROM... [--compare|--dead|--code|--surfaces|--names]

Release names are those of `tools/mkds/versions.py`. Code addresses are for the
`us` release unless another one is named.

## Two archives, seven releases

| | us, eu, jp, kr, demo_jp | demo_us, demo_eu |
|---|---|---|
| size in bytes | 3,321,568 | 1,854,816 |
| names of the entries | no | yes |
| sequences | 76 | 36 |
| sequence archives (entries) | 5 (596, 346, 182, 24, 8) | 4 (5, 1, 323, 72) |
| banks | 99 | 35 |
| wave archives (waves) | 104 (864) | 37 (461) |
| players | 10 | 9 |
| groups | 2 | 38 |
| streams | 0 | 0 |

Within each column the file is the same byte for byte: there is no regional
difference in the sound data of the retail game, and the Japanese trial
version carries the complete retail archive. Every wave is ADPCM.

## Organisation (retail)

* **Sequences** 0-75 are the music and jingles. Each names its own bank; most
  banks pair one wave archive of their own with archive 80, which is shared.
* **Sequence archive 0** has the effects. **Archive 1** is the first 346
  entries of archive 0 again, with the same commands and settings; the program
  loads it in place of archive 0 for a smaller sound set (see below).
* **Sequence archive 2** has the driver voices: 13 characters with 14 entries
  each. The code computes `character * 14 + event` (`0210B1CC`), and each
  character has a bank of its own, 3 to 15.
* **Sequence archives 3 and 4** (24 and 8 entries) are loaded separately; 3
  goes with bank 44.
* **Groups** 0 and 1 are the lists loaded at the start. Both load the voices,
  sequences 62 (final lap) and 73 (star) and banks 45-47; group 1 adds
  sequence 1 and bank 1.
* Banks 45, 46 and 47 have the same 13 programs, probably one per character,
  with different waves. No sequence names the last two; the code at `0210AAB8`
  adds a number from the kart's settings to 45 and starts the effect with that
  bank instead of its own.

### Stand-in wave archives

Seven wave archives are named by no bank, yet they are used. The program loads
one, enters its address in the archive's file table under another archive's
file, and so makes every bank that names the other play the stand-in.

| loaded | in place of | when |
|---|---|---|
| 97 | 0 | reduced set, `0210ED20` |
| 98 | 80 | reduced set, `0210ED20` |
| 62 | 61 | reduced set, `0210E680` |
| 99 | 49 | with sequence 74, `0210E98C` |
| 100 | 88 | with sequence 43, `0210E98C` |
| 52 | 51 | with sequence 15, `0210E98C` |
| 19 | 18 | with bank 16, `0210E98C` |

Each has as many waves as the one it replaces, in a smaller file: the waves are
the same or have a lower sampling rate (17 of the 90 in archive 97, 27 of the 38
in archive 98, nearly all in the others). Sequence archive 1 replaces archive 0 in the same
way. This is probably the sound for consoles that received the game over the
air, where memory and transfer time count.

## How the program chooses music

Found by following the calls to the library routine that starts a sequence
(`0212ED58`), which has a single caller, `0210D7DC`. `--code` finds the same
tables in every retail release and in demo_jp, and prints them by course name.

| us | eu | jp | kr | demo_jp | what |
|---|---|---|---|---|---|
| `0202553C` | `0202553C` | `0202553C` | `02025568` | `02025644` | switch: course number to music record |
| `0215316C` | `0215316C` | `02153290` | `0214D208` | `02153D98` | music records, 4 bytes each |
| `0216CBB8` | `0216CBD8` | `0216CC58` | `0216705C` | `0216D944` | race jingles by mode, 6 words each |
| `02154228` | `02154228` | `0215434C` | `0214E354` | `02154E24` | course names, 8 bytes each |

* A music record holds the sequence in its second byte and up to two extra
  banks, for the sounds of the course, in the third and fourth; 255 means
  none. The first byte is 2 for tunes that start with the scene and 255 for
  those of the courses, which `RaceSound_Update` starts 40 frames after START.
* `0202511C` picks the record for scenes outside a race. In mode 4 it can
  replace the sequence by 42 or 44, depending on a byte of the race settings.
* The six words of a mode are the jingle for a good, middling and poor finish,
  the results music for a good and a poor finish, and the opening fanfare. The
  line before mode 0 belongs to the boss missions (`02111190`). A happy driver in
  first place gets the good one, a happy one elsewhere the middling, all others
  the poor one (`Race_GetFinishGrade`, `02110E58`).
* Fixed numbers in the code: 62 and 73 as above; 71 and 72 (`02105A30`, called
  from overlay 1); 63, 64, 65, 67 and 68 (`0211127C`); 0, 4, 69 and 70
  (`0204A428`), the last two for `StaffRoll` and `StaffRollTrue`.

Several courses share a tune: 19 (`pinball_course`, `stadium_course`),
26 (`old_peach_agb`, `old_luigi_agb`), 33 (`old_yoshi_gc`, `old_luigi_gc`) and
74 (`cross_course`, `mario_course`).

Eight courses that are in the name table have no record: `old_mario_gc`,
`luigi_course`, `dokan_course`, `test1_course`, `donkey_course`,
`wario_course`, `nokonoko_course` and `test_circle`. For them the switch
returns record 54, which is past the end of the table.

## Unused and unreachable (retail)

`--dead` lists what the archive itself shows; the first point needed the code.

* **Sequence 5** is never played. Every other number is accounted for by the
  tables and constants above; 5 is in none of them. It is a complete piece
  that loops, stored between the menu tunes 4 and 6 and using the same bank.
* **Wave archive 4** is a copy of archive 3, and **archive 43** is empty. No
  bank names either and no stand-in uses them. In demo_us, two empty archives
  are the same file as 43: `WAVE_TITLE` and `WAVT_BRASS2`.
* **Waves 3 and 4 of archive 86** are used by no instrument.
* **Silent parts.** Some sequences ask for a program their bank does not have,
  so those notes make no sound: 21 (program 43, two notes, the second again in
  each repeat), 25 (54), 30 (10), 35 (9), 43 (8), 44 (12) and 62 (9). In 25,
  30, 35, 43, 44 and 62 it is a whole track. Archive 0 entries 272 and 463 have
  the same fault. A few more sequences strike keys outside the range of their
  drum set.
* **Removed effects in archive 0.** 344 bytes at 0x220, between the entries 72
  and 6, are a run of complete little sequences no entry points to, many with
  a header reserving two tracks. There are more leftovers between entries,
  mostly one sound each: after 97, 117, 252 and 525 for example.
* **Muted effects.** Entries 280 and 284 of archive 0 jump straight to an end
  command. The original sound still follows each of them.
* **Entry 461** starts two extra tracks without reserving them, which the
  driver refuses. No other sequence does this.
* **Sequence 10** has 300 bytes of tracks that are never started. It reserves
  ten tracks, and its first track starts numbers 5 and 9 at the same place.

## Surface sounds

`0210BB74` turns the surface under a kart into an effect: a table of columns by
type and variant (`0215A6FC`), then a row for driving, slipping, landing or
braking (`0216CA64`). `--surfaces` prints the rows and scans the course files for
gaps.

* Two triangles of `mansion_course` (type 20, variant 4) have a driving sound,
  the alternating step pair 124/125, but the value for "none" as slipping
  sound. The driving code tests for it, but turning on the spot does not and
  asks for effect 0xFFFF; see [unused-code.md](unused-code.md).
* 33 triangles of `mini_dokan_gc` (type 15, variants 1-3) use a column one past
  the end of the rows. Slipping there gives the first landing sound; braking
  gives the number 0xD050, which is not an entry.
* No surface selects entry 112. It is still used: `0210B594` plays it, and 111,
  for landings, by a number that is probably the depth of water.

## The older archive in demo_us and demo_eu

It keeps its names (`--names`), and they explain much of the retail archive.
`--compare` matches the two by content:

* No sequence, bank or filled wave archive is identical, but 201 waves are.
* 34 of the 36 sequences share melody with a retail one, though the instruments
  and arrangement were reworked. `SEQ_CIRCUIT2` and `SEQ_GOAL_RESULT1` match
  nothing in retail. `SEQ_CIRCUIT`, `SEQ_COURSE_IN_FANFARE` and `SEQ_1STGOAL`
  are only a weak match, so probably were largely rewritten.
* Retail sequences without a counterpart are 2-6, 10-14, 27, 28, 37-45, 49-56,
  58-61, 63, 66-72 and 75.
* Of the 323 effects in `SEQARC_SE_COMMON`, 116 have the same commands as a
  retail entry. Among them is `SETEST`, a test sound by its name, which is
  retail entry 525; whether retail plays it was not traced. Retail entry 112
  is `SET_CHAKUCHI_WATER_DEEP`, and the retail entry 272 with the missing
  program is `SET_SHIZUMU_SU`.
* 19 effects of the demo have names but play nothing: 17 are muted like the two
  above with the sound left behind, among them five `SET_MANHOLE_` effects.
* `SEQ_COUNTRY` already asks for the missing program 10 that its retail
  counterpart, sequence 30, still asks for.
