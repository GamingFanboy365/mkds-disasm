# Unused and leftover files

Files that the game probably never loads, and leftovers inside files that it does.
Unless noted, the facts were checked in `us` and hold for `eu` too, whose data is
the same.

**What "unused" rests on.** The program contains the names of the files it opens,
some of them as patterns such as `ghost_%03d.bin`. A name that is missing from it
is strong evidence, but the names of all courses are present, so for courses the
argument is their contents. `python3 tools/survey.py unnamed ROM` lists files whose
names do not occur; it also lists some files whose names are put together
from parts, such as the cup pictures, so the list needs reading with care.

## Archives

| Archive | State |
|---|---|
| `KartModelMain.carc` | not named by the retail programs, only by the spring trial versions; replaced by `KartModelMainA.carc` and `B` |
| `KartModelMenu.carc` | named, next to the folder `KartModelMenu/` with the same 140 file names; 64 of them are identical |
| `Main/MapObj.carc` | not named; 9 files with an old object table and old item box models |
| `Scene/Edit.carc` | not named; 13 files of an emblem editor. `Scene/Emblem.carc` is the one in use |
| `Scene/Name.carc` | not named; only a dummy file |
| `Scene/Test.carc` | fonts and pictures of a font test that is still in the program but cannot be reached and hangs, see [scenes.md](scenes.md) |
| `data/dwc/utility.bin` | second copy of the Wi-Fi setup; the program opens `dwc/utility.bin` |

### KartModelMain.carc

Its directories are nearly those of its two successors: it has `character/oyama`,
`kart/oyama` and `kart/heyho` in addition and lacks those of Dry Bones (`karon`). Only 25
of its 136 files are equal to one of theirs.

- **A character that is nowhere else.** `character/oyama` holds a character model
  `E_OY`, and there are two karts `kart_OY_b` and `kart_OY_c` with shadows
  `sh_OY_*`. The model is Toad's, so this was a slot waiting for its own. The two spring trial versions have the same directory, and their
  programs contain the directory name; the retail programs do not.
- **Two karts for Shy Guy**, `kart_HH_b` and `kart_HH_c`. The archives in use
  have his character but no kart models of his own.
- **Placeholders.** `robo` uses Mario's model and `waluigi` Luigi's. Many karts
  are the same standard kart with a number on it.
- **Dry Bones is missing**, and so are emblems for some characters.
- The driving values in `kartphysicalparam.bin` have 37 rows of 144 bytes. The
  final file has 50 rows of 152 bytes. The menu archive has a state in between, 50
  rows of 148 bytes.

### KartModelMenu.carc

An older state of the folder of the same name. Its `kartmenuparam.bin`, six
numbers per kart as on the selection screen, differs from the final one in 86 of
300 values, mostly by one to three points and at most by 13.

### Main/MapObj.carc

Its table of object sizes, `grpconf.tbl`, has 91 rows, against 133 in the one in use. It is older than
the spring trial versions, whose table has 107 rows. `demo_eu` has the same
archive; `demo_us` does not.

## Courses

`python3 tools/survey.py courses ROM`

Nine course archives look abandoned:

`old_mario_gc`, `luigi_course`, `dokan_course`, `test1_course`, `donkey_course`,
`wario_course`, `nokonoko_course`, `test_circle`, `mini_block_course`

They have these things in common, and no other racing or battle course has any of
them:

- The course map is older than version 0x25 (`courses` prints the version).
- The textures are still inside the model. All other courses have them in the
  `Tex` archive.
- Their bottom-screen map shows a different course. All nine carry the same files,
  a drawing of the shape of `old_yoshi_gc`. The two staff roll courses have them
  too. In `demo_us`, 32 courses, `old_yoshi_gc` itself included, had this overview map,
  so it was the usual placeholder.
- There is no course name for them in the message files.
- The eight racing ones have no staff ghost time and no race time. In the staff
  table, which has room for 40 courses, exactly their places are empty.

None of the nine can be driven as it is: started in place of a mission's course in the
emulator, `us` crashes while loading each of them. The loader (`0206331C`) asks
for the textures as a file of their own, `course_model.nsbtx`, which these
courses do not have. When it is given the model in place of the missing file,
`mini_block_course` becomes playable. That is not enough for `old_mario_gc` and
`test1_course`, for reasons not known; the others were not tried that way.

| Course | Since the spring trial versions |
|---|---|
| `dokan_course`, `nokonoko_course`, `test1_course`, `test_circle`, `wario_course` | unchanged |
| `mini_block_course` | unchanged, except that a boss model was removed |
| `luigi_course`, `old_mario_gc` | one or two object models changed |
| `donkey_course` | collision, course map (0x1E to 0x22) and model changed |

What they show (`python3 tools/extract_3d.py ROM --previews --only NAME`):

| Course | Model |
|---|---|
| `old_mario_gc` | a castle course |
| `luigi_course`, `donkey_course` | early pinball tables; in the spring trial versions `Donkey_course` is a grassy hill track instead |
| `dokan_course` | a track with a long red section on a flat checkered plane |
| `test1_course` | a rainbow-coloured track in a starry sky, with a checkered block named `test_brock` |
| `wario_course` | an early version of `stadium_course` |
| `nokonoko_course` | a small island with a beach |
| `test_circle` | a plain asphalt ring with a start line |
| `mini_block_course` | a small arena with four blocks |

`donkey_course` was therefore still being worked on in the summer of 2005.

`test_circle` left a trace in the final game: the item route of `StaffRoll` and
`StaffRollTrue` has the same six points, to the last digit, although those
courses look different. These two archives differ from each other only in the
course map.

`MR_stage4` is a tenth case. It is a variant of `old_kinoko_gc` with its own
collision and maps in version 0x24. No mission of the menu runs on it: mission 49
has a map there, but the mission file sends it to `old_kinoko_gc`. The only entry
that names `mr_stage4` is mission 52, which is unused itself.

## Missions

`python3 tools/survey.py missions ROM`

28 of the 91 entries of the mission file are not in the menu order:

1, 5, 16, 18, 19, 22, 23, 24, 30, 31, 32, 36, 42, 45, 46, 52, 56, 57, 58, 59, 63,
65, 67, 68, 71, 73, 74, 87

They still have a course, a character, a kart, a time and a goal. None of them has
a map, and all point to text 0, so they could not be played as they are.
Missions 1 and 5 have maps in the spring trial versions, on `old_yoshi_gc` and
`old_mario_sfc`.

## Leftovers in course maps

`python3 tools/survey.py leftovers ROM`

**Routes nobody takes.** 25 maps contain paths that no object and no camera of the
map names. Among the races these are `mansion_course` (route 2),
`old_choco_64` (4), `old_frappe_64` (1), `old_luigi_gc` (7), `old_peach_agb` (3),
`pinball_course` (7), `snow_course` (6) and `town_course` (1), one route each.
`old_mario_gc` has three. In mission maps some may belong to a boss, whose program
could pick them by number, so those are less certain.

The eight extra routes of `mario_course` are not left over: object 426 names four
more routes in its settings.

**Camera speeds without a route.** 26 maps have cameras with a speed along a route
but no route to follow. They were probably moving cameras once.

**Cameras that nothing starts.** In `mansion_course` cameras 0 and 1, and in
`snow_course` cameras 22 and 23, are not named by an area, by another camera
or as an opening camera. They have types 3 and 4, like the pairs of the opening
scene, and lead on to cameras that are part of it. They are probably an earlier
beginning of that scene.

## Objects

`python3 tools/survey.py objects ROM [ID]`

112 different object numbers are placed in the 124 maps. `grpconf.tbl` lists
133. These 21 are in the table and in no map:

4, 7, 106, 108, 111, 112, 311, 315, 321, 323, 327, 330, 404, 407, 415, 418, 427,
430, 505, 506, 510

Read against the code ([map-objects.md](map-objects.md)), they fall into groups:

| | Numbers |
|---|---|
| created by the program for a race, so in use | 106, 108, 111, 112, 315, 407, 415, 418, 427, 430, 510 |
| working code that nothing uses | 321, 323, 327 |
| a row in the program's table without a definition; the Thwomp borrows its hit reactions | 404 |
| no code at all | 4, 7, 311, 330, 505, 506 |

Four of them were placed in the
spring trial versions: 4 in `mario_course`, 7 in `koopa_course`, 321 in
`town_course` (18 times) and 323 in `snow_course` (22 times).

301 is placed only in `nokonoko_course`, and 324 only in `donkey_course` and
`luigi_course`, so they never appear either. In `demo_us`, 324 is a
pin of a pinball table, a pole with a round red head: 35 stand in `pinball_course` and 21
in `luigi_course`. In the emulator a kart that drives into one is pushed back, and the pin
stays where it is. The retail
versions still place the same 56, in `donkey_course` and `luigi_course`, and still carry the
model, but have no code for them.

Models in course archives whose names the program does not have:

| Course | Files |
|---|---|
| `old_mario_gc` | `mario_tree` |
| `old_yoshi_gc` | `kamome` (gull), with an animation |
| `mansion_course`, `old_hyudoro_64` | `teresa_shadow` |
| `luigi_course`, `donkey_course` | `pin1`, `pin_head1` |
| `nokonoko_course` | `beach_waterB`, `noko_waterA`, `noko_waterC`, `nokonoko_sea`, `yoshi_tree` |
| `test1_course` | `test_brock` |

`old_kinoko_gcTex.carc` contains a stray palette for the map of another course,
`old_luigi_gc_top.NCLR`.

The other way round, the program names `/Net/net_course_map.nkm` and
`wifi_vs_matching.bnbl`, and there are no such files.

## Graphics and texts

- `Boot/dbgfont.NCGR`: a debug font.
- `Scene/Ending.carc`: `logo_end_marioKart_m_b_00` and `_02` with their screens.
- `Scene/Record.carc`: `Record_all_m_b` and `Record_all_s_b`.
- `Scene/Menu.carc`: `select_cup_m_picture`, `select_engine_m_leaf` and two
  screens ending in `_light`.
- `Scene/Race.carc`: `race_m_logo`. `Scene/Result.carc`: `cup_name_left_o_dummy`.
- `Static2D.carc`: a Japanese font and texts for download play, also in the
  western releases.
- `Scene/Menu.carc`: `gp/select_engine_m_leaf.NSCR` has no tiles that fit it.
- `title_s.nce.ncer`, the pictures of the title menu: cells 0 to 2 say "Press the A
  button" in the language of the archive. The layout `title_s.bncl`, from which the
  program makes all it draws there (`TitleScene_DrawItems`), places only the other
  twelve. This is so in every language of `us` and `kr`.
- `option.bmg`: message 1, in every language, is a label for a rumble setting. The settings
  page asks for 0, 2 and 4 only (`option_settings_page_row_messages`) and has two rows, in all
  retail releases and `demo_jp`. Nothing was found that drives a rumble cartridge.
- `title_m1_EU.NSCR` and `title_true_m1_EU.NSCR`, the title logo with TM instead
  of R, are also in `us`, `jp` and `kr`, which do not name them.
- `Course/MR_stage4Tex.carc` has a map screen, `local3.NSCR`, that belongs to
  `old_kinoko_gc` and shows nonsense with the tiles next to it.
- `Scene/Option.carc` of `kr` still has the whole options screen in Japanese.
- `Scene/Logo.carc`: every release has both the copyright notice and the age
  rating notice, but each program names only one (see regional-data.md).

**Pictures in the spring trial versions.** `Scene/Menu.carc` of `demo_us` and
`demo_eu` contains a complete early mock-up of the menus in Japanese, with entries
for mini games and "Mission Run", a "Nitro Grand Prix", an "Oldies Grand Prix" and
placeholder karts. Their programs do not name its files. `Scene/Race.carc` has two
notices about communication errors that are not named either. `Scene/Test.carc`,
which is named, has 28 cells with a Mario, most of them seen from the side.

**Old mission texts.** In `jp`, `kr` and `demo_jp` the Japanese archives
`Scene/Logo_ja.carc` and `Scene/Nickname_ja.carc` contain a `mission.bmg`, which
has nothing to do with those screens. Its eight texts fit the first missions of
the spring trial versions, with the same times and numbers. The western archives
have a dummy file in that place.

**Leftovers in `kr`.** The Korean release still carries the closing screen
`Scene/Thankyou.carc` and the title screen files of the Japanese trial version
(`title_controls_*`, `title_demo_*`), which its program does not name. It was
therefore probably built from the files of `demo_jp`, not of `jp`. Two more
leftovers are `data/dwc/utility_backup.bin`, the Wi-Fi setup without Korean, and
`wifi_backup.bmg` in the Korean Wi-Fi menu, whose texts are the English ones.

**A tool in the texts.** `common.bmg` of `kr` has 155 messages where all others
have 140. The last 15, in Japanese and Korean, belong to a separate program that
asks for a Mario Kart DS card and writes its save data: it unlocks everything or
stores a ghost. The game itself has no such screen in its files.
