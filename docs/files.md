# The file system

How the data files of the seven releases are arranged and how they compare.
Release names are the short ones of `tools/mkds/versions.py`: `us`, `eu`, `jp`,
`kr`, and the trial versions `demo_eu`, `demo_us` and `demo_jp`. The layouts of
the single formats are in [formats-data.md](formats-data.md), files that nothing
seems to use in [unused-files.md](unused-files.md), and the differences in
language and region in [regional-data.md](regional-data.md).

Everything here can be repeated with `tools/survey.py`; the command is given
with each section.

## Builds

`python3 tools/survey.py info ROM...`

Every release has a text file `data/Boot/builddate.bin` with the moment the
data was built.

| Release | Code | Build file | Cartridge files | With archives open |
|---|---|---|---:|---:|
| `demo_eu` | AM3P | 28 April 2005, 9:57:13 | 86 | 1522 |
| `demo_us` | A39E | 30 May 2005, 18:20:47 | 84 | 1520 |
| `eu` | AMCP | 8 October 2005, 23:05:54 | 606 | 4594 |
| `us` | AMCE | 8 October 2005, 23:09:34 | 606 | 4594 |
| `jp` | AMCJ | 17 October 2005, 20:12:19 | 502 | 3165 |
| `demo_jp` | A39J | 15 November 2005, 11:11:10 | 504 | 3177 |
| `kr` | AMCK | 21 February 2007, 19:59:37 | 532 | 3568 |

The banner of `demo_eu` carries a date of its own, 22 April 2005 17:42, six days
before its build file. No program names the build file, so it is there for
people, not for the game.

`eu` and `us` were built four minutes apart. `demo_jp` is younger than the
finished game in all three first regions.

## Directories

| Place | Contents |
|---|---|
| `data/Boot` | build date, a debug font, the icon sent for download play |
| `data/Course` | one archive per course with map, collision and models, and one ending in `Tex` with textures and the bottom-screen map |
| `data/Scene` | one archive per screen of the menus and of the race display, plus one per language |
| `data/KartModelMainA.carc`, `...B.carc` | characters and karts for the race, their driving values |
| `data/KartModelMenu/` | the same karts and characters for the selection screen, as loose files |
| `data/MainRace.carc`, `Main2D.carc`, `MainEffect.carc` and others | things every race needs: common objects, items, fonts, tables |
| `data/Ghost` | 32 staff ghosts and a table of their times |
| `data/Sound` | one sound archive |
| `data/dwc`, `dwc` | the Wi-Fi connection setup, stored twice |

Archives end in `.carc`. They are packed NARC archives; a few hold a single
file called `dummy.txt`, so that a screen without anything to translate still
has an archive for each language.

## Comparison

`python3 tools/survey.py compare ROM ROM` (add `-v` for the names)

| Pair | Same | Changed | Only in the first | Only in the second |
|---|---:|---:|---:|---:|
| `eu`, `us` | 4593 | 1 | 0 | 0 |
| `eu`, `jp` | 2811 | 4 | 1779 | 350 |
| `jp`, `demo_jp` | 3146 | 14 | 5 | 17 |
| `jp`, `kr` | 3133 | 29 | 3 | 406 |
| `demo_eu`, `demo_us` | 1405 | 5 | 112 | 110 |
| `demo_us`, `us` | 246 | 391 | 883 | 3957 |

- **`eu` and `us`** have the same data. The single changed file is the build
  date. All differences between the two games are in the program.
- **`jp`** differs from them in its languages. Outside the language archives
  only a font, the build date, the list of emblem templates and one menu layout
  changed.
- **`kr`** keeps the Japanese archives and adds Korean ones. The changed files
  are fonts, palettes of the menus, the emblem editor, the staff roll and the
  Wi-Fi setup.
- **`demo_jp`** is the finished Japanese game with a different title screen, a
  closing screen (`Scene/Thankyou.carc`) and other palettes in the menus.
- **Courses, karts, characters, staff ghosts and sound are byte for byte the
  same in the four retail releases and `demo_jp`.** There are no courses,
  karts or tunes that only one region has.
- **`demo_eu` and `demo_us`** differ mainly in the spelling of file names: six
  course archives start with a capital in `demo_eu` only (`Dokan_`, `Donkey_`,
  `Luigi_`, `NokoNoko_`, `Test1_`, `Wario_`). Their contents are compared
  under "Trial versions" in regional-data.md.

## Courses

`python3 tools/survey.py courses ROM`

The program has a table of 54 course archives, and a course number is a position
in it, counted from 1. In the retail releases each entry is a name and a flag;
the two spring trial versions have a shorter list of 47 plain names in the same
order. The tools find the table through its first two names.

| Numbers | Courses |
|---|---|
| 0x01 | `old_yoshi_gc` |
| 0x02-0x08 | `old_mario_gc`, `luigi_course`, `dokan_course`, `test1_course`, `donkey_course`, `wario_course`, `nokonoko_course` |
| 0x09-0x10 | `old_baby_gc`, `old_mario_sfc`, `old_momo_64`, `old_koopa_agb`, `old_peach_agb`, `old_luigi_gc`, `old_noko_sfc`, `old_frappe_64` |
| 0x11-0x14 | `clock_course`, `mansion_course`, `airship_course`, `cross_course` |
| 0x15 | `test_circle` |
| 0x16-0x22 | `bank_course`, `old_hyudoro_64`, `ridge_course`, `mario_course`, `garden_course`, `desert_course`, `town_course`, `rainbow_course`, `snow_course`, `beach_course`, `koopa_course`, `pinball_course`, `stadium_course` |
| 0x23-0x28 | `old_donut_sfc`, `old_choco_64`, `old_luigi_agb`, `old_kinoko_gc`, `old_choco_sfc`, `old_sky_agb` |
| 0x29-0x2F | battle: `mini_block_course`, `mini_block_64`, `mini_dokan_gc`, `mini_stage1` to `mini_stage4` |
| 0x30-0x33 | missions: `mr_stage1` to `mr_stage4` |
| 0x34-0x36 | `Award`, `StaffRoll`, `StaffRollTrue` |

Courses that begin with `old_` are the retro courses; the ending names the system
they come from.

The flag is set for five courses: `beach_course`, `cross_course`,
`mansion_course`, `old_luigi_gc` and `old_momo_64`. Exactly these have a second
archive whose name ends in `D`. In the pairs, collision, course map and objects
are the same; models and textures differ, and the `D` archives have no mission
maps. `ArchivePath_Course` takes them only when the program itself was started by download
play (the halfword at `027FFC40` is 2).

The order of the cups is in `grand_prix_cup_courses` (`0216801C`), four words per cup. After
the eight cups the list goes on with 3, 4, 5, 6 and 7, 8, 2, 0x15, the eight abandoned race
courses as two more groups of four, then the battle courses and the stages 0x30 to 0x36.

### Course map versions

A course map (`.nkm`) carries a version number, and the sections it holds follow
from it. The numbers of the retail releases and `demo_jp` are the same.

| Version | Retail maps | Trial maps (each) | Which |
|---|---:|---:|---|
| 0x1E | 4 | 5 | retail: `dokan_course`, `luigi_course`, `nokonoko_course`, `test1_course`; trial also `donkey_course` |
| 0x20 | 2 | 13 | retail: `mini_block_course`, `test_circle` |
| 0x22 | 4 | 39 | retail: `donkey_course`, `old_mario_gc`, `wario_course`, mission map `mr10` in `mini_block_course` |
| 0x24 | 2 | - | both maps of `MR_stage4` |
| 0x25 | 112 | - | everything else |

What changed on the way:

- 0x1E has no lists KTPC and KTPM, a respawn record of 28 instead of 32 bytes,
  and item points of 16 instead of 20 bytes. Its areas and cameras are empty.
- 0x20 has KTPC and the longer respawn record, but still 16-byte item points.
  Most start records have 32 bytes instead of 28.
- 0x22 has the final record sizes but no KTPM.
- 0x24 and 0x25 have the same lists and sizes. What the last step changed cannot
  be seen in the layout.

Every map in use by a race, a battle or a mission of the menu is version 0x25.

## Missions

`python3 tools/survey.py missions ROM`

`mission.mr` in `Scene/Menu.carc` describes 91 missions, and
`missionTable.mtbl` in `Main2D.carc` puts them in menu order: 7 levels of 9.
Both files are the same in all retail releases and `demo_jp`. The menu order names
63 different missions; the other 28 are listed in unused-files.md. Each of the 63
has a map of its own, `MissionRun/mrNN_tool.nkm`, in the archive of its course.

Two maps are left over: `mr10` in `mini_block_course` and `mr49` in `MR_stage4`.
The mission file runs those missions on `mr_stage1` and `old_kinoko_gc`, whose
archives hold maps of the same name.

The kinds of mission, from the type number, the goal and the texts:

| Type | Kind |
|---:|---|
| 0 | drive through gates, and single cases |
| 1 | collect coins |
| 2 | finish in time |
| 3 | destroy or hit a number of objects |
| 4 | do a number of power slides |
| 6 | race against one opponent |
| 7 | boss |

### Checkpoints of the mission maps

`python3 tools/survey.py leftovers ROM [OLDER-ROM]`

Mission maps have their own checkpoints, and they are often not those of the race
on the same course. Of the 65 mission maps in `us`:

- 8 have exactly the checkpoints of the race map;
- 20 have exactly the checkpoints that the race map of the **trial version** has
  (`demo_us`), while the race map was changed since;
- 8 are on battle courses, which have no checkpoints otherwise;
- 29 differ from both.

So many mission maps were probably copied from the race maps while those were
still being worked on, and did not get the later corrections. The corrections are
mostly to key checkpoints and to the respawn that belongs to a checkpoint, and
seldom to positions. For example the race map of `koopa_course` has 51
checkpoints, its mission maps 44 and 49, and the trial version 48.

## Tables

`python3 tools/survey.py params ROM`

- **Points** (`rankpoint.rpt`): 20 rows for first to eighth place, 8 rows in the
  spring trial versions. The first row is 10, 8, 6, 4, 3, 2, 1, 0. The later rows
  award 15 for a win.
- **Items** (`ItemSlotList.dat`): 11 tables of 18 items. Each column stands for a
  place and adds up to 200, so one step is half a percent. The spring trial
  versions have 9 tables of 17 items. The last item number never has a chance in
  any table.
- **Race times** (`ranktimeGP.rtt`): three times for each of 32 courses, in 1/60
  second. They are target times: `RaceGrade_ComputeGrandPrix` (`02040A8C`) rates each race
  of a cup against them. The head of the file has the weights of that rating.
- **Staff times** (`staff_ghost_time.bin`): 40 course numbers, in 1/1000 second.
  The file exists twice with different times: in `data/Ghost`, which the program
  names, and in `KartModelMainA.carc`. They are not the times of the staff ghosts but
  the limits below which these appear, 1.08 times the time of the ghost in all 32 cases.
- **Karts** (`kart_appear.ktbl`): a number from 0 to 4 for each of 37 karts and
  13 characters: the kart level at which a character gets the kart (`KartAppear_IsKartOpen`). The 13th
  character has 0 everywhere but in the last row.
