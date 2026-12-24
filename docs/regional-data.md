# Data by region

What differs in the files between the releases. Texts are described, not quoted;
`tools/survey.py text ROM PATTERN` prints them from your own image and
`tools/survey.py texts ROM ROM PATTERN` prints the messages that differ.

## Languages

| Release | Languages |
|---|---|
| `us`, `eu` | English (`us`), French, German, Italian, Spanish |
| `jp`, `demo_jp` | Japanese |
| `kr` | Korean and Japanese, 369 and 353 files |
| `demo_us`, `demo_eu` | Japanese; for the race display also English (`us` and `uk`), French, German, Italian and Spanish |

`us` and `eu` contain exactly the same data files, all five languages included.
Which ones the player gets is decided by the program.

## Notices at the start

All retail releases and `demo_jp` have two notices in `Scene/Logo.carc`: one that
all rights are reserved, and an ESRB notice about online play. The files are
identical everywhere. The `us` program names the ESRB files, all others name the
rights notice.

`us` and `eu` also share a second screen for the title, `title_m1_EU.NSCR`; only the
`eu` program names it.

The Japanese title logo has the name in Japanese below, the Korean one in Korean.
The Korean title picture gives the years 2005-2007, that of `us` only 2005.

## Names

`python3 tools/survey.py text ROM kart_select.bmg`

- **R.O.B.** is called R.O.B. in the five western languages and HVC-012 in
  Japanese and Korean. His karts follow: ROB-BLS is HVC-BLS, and ROB-LGS is
  HVC-LGS (`jp`) or HVC-LEGS (`kr`). The model files are the same everywhere.
- **Computer players** are labelled CPU in English, Spanish and Italian, ORDI in
  French, and COM in German, Japanese and Korean.
- **Karts.** Most names were made anew. Some examples:

  | English | Japanese |
  |---|---|
  | POLTERGUST 4000 | オバキューム |
  | RAMBI RIDER | ジャングルカーゴ |
  | ZIPPER | トリッパー |
  | MUSHMELLOW | マッシュ |

  The standard karts carry the initials of the driver, so the Japanese ones have
  other letters: TD for Toad is KO, BW for Bowser is KP, DB for Dry Bones is KA.
- **Courses.** Several names say something else in Japanese:

  | English | Japanese |
  |---|---|
  | DELFINO SQUARE | モンテタウン |
  | AIRSHIP FORTRESS | キラーシップ |
  | DK PASS | DKスノーマウンテン |
  | PALM SHORE | サザンリーフ |
  | DESERT HILLS | サンサンさばく |

- **Retro courses.** The western languages show the old system with special
  characters of the font. Japanese and Korean spell it: SFC, 64, GBA or GC.
- **German** uses special characters for the short form of Dry Bones, whose full
  name is long.

## Mistakes and uneven copies

- **French ghost list.** In `ghost.bmg` messages 49 and 50 have the old system
  twice, once in front of the course name and once behind it. Messages 81 and 82
  repeat the two names correctly.
- **English ghost texts.** `ghost.bmg` is stored in several scenes. Messages 13
  and 17 read differently in the copies for `MenuDL` and `Record` than in the one
  for `Ghost`, and message 86 in the one for `MenuDL` alone.
- **Spanish rules.** The copies of `rule.bmg` differ in the spacing of two
  messages.
- **CONTINENTAL**, message 6 of `wifi.bmg`, is filled in English and empty in
  all other languages.
- **French menu.** One file is spelled `Select_game_m_b.NCGR` with a capital S;
  the program and the other languages have a small one.

## The Korean release

`python3 tools/survey.py compare jp.nds kr.nds -v`

- New fonts, and Korean archives next to the Japanese ones.
- A picture of the console in the emblem editor (`emblem_camera_s_DS`) was
  redrawn: both halves have the same width, where the other releases show a
  lower half wider than the upper. The new one is probably a DS Lite.
- The emblem editor, the menus, the choice of character and kart and the race display have
  changed palettes. Of the results only one picture for battles changed, and one of the
  ghost scene.
- The staff roll has 44 entries instead of 47, with a part for the Korean version.
- The Wi-Fi setup `dwc/utility.bin` has Korean keyboards, texts and a font added.
  It is smaller all the same, 929,892 bytes against 1,069,000.
- Leftovers of the Japanese trial version and of a save data tool are described in
  unused-files.md.

## Trial versions

### demo_eu and demo_us

These are two builds of one state of the game, a month apart, on 16 MB images
where the finished game needs 32 MB. They have no overlays. Their data is almost
the same:

- Changed: the build date, the model of `old_momo_64`, and three pictures with
  character names, with DONKEY in `demo_eu` and DK in `demo_us`.
- Only `demo_eu`: `Main/MapObj.carc`; a second mission file with 8 entries in
  `Scene/E3Menu.carc`. Neither archive is named by its program.
- Only `demo_us`: screens for a single-player trial in the title archive
  (`E3_title_demo_*`, two warnings and a rating) and one in the race display.

What they show against the final game:

| Subject | Spring 2005 | Final |
|---|---|---|
| Course maps | versions 0x1E to 0x22, 57 maps | up to 0x25, 124 maps |
| Course archives | one per course | two per course, the second (`Tex`) with textures |
| Bottom-screen maps | 32 courses with the same overview map, that of `old_yoshi_gc` | own maps for all courses in use but the staff roll |
| Missions | 10 | 91, of which 63 are used |
| Object table in the program | 102 rows | 124 rows |
| Table of object sizes (`grpconf.tbl`) | 107 rows | 133 rows |
| Placed objects | 93 kinds | 112 kinds |
| Items | 17 numbers, 9 tables | 18 numbers, 11 tables |
| Points | 8 rows | 20 rows |
| Karts | one archive, no Dry Bones, with the character `oyama` | two archives |
| Sound archive | 1,854,816 bytes | 3,321,568 bytes |

- The table of courses already has all racing and battle courses in the final
  order, the unused ones included. The mission stages, the award scene and the
  staff roll come after them in the final game.
- `MR_stage2` to `MR_stage4` have no model. Their overview map is the stand-in, their
  detailed one that of `airship_course`.
- `mini_block_course` contains the boss model `boss_donketu` and the map of
  mission 10. That mission moved to `MR_stage1` later, but its map is still in
  `mini_block_course` in the final game, unchanged.
- `Scene/Edit.carc` is a different, earlier drawing editor, with files called
  `Oekaki...`. `Scene/Test.carc` has a message file with two test messages, in
  one-byte characters where all other texts are in two-byte ones.
- `Scene/Record.carc` has three pictures, `snap01.nbfs` to `snap03.nbfs`.

### demo_jp

Built after the finished game, with the same courses, karts, missions and sound.
It adds a closing screen, `Scene/Thankyou.carc`, and files for a trial version
sign and a page of controls on the title screen (`title_demo_*`,
`title_controls_*`). It lacks the files of one of the two title pictures,
`title_true_*`. The colours and layouts for choosing a mode, a cup and a battle
stage differ, probably to show what cannot be chosen.
