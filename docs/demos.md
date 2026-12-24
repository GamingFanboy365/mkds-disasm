# The spring demos

`demo_us` (30 May 2005) and `demo_eu` (28 April 2005) are half a year older than the finished
game. This page is about their program: how it differs from the finished one, and what it holds
that a player never sees. Other pages have the rest:

- files and data: [regional-data.md](regional-data.md#demo_eu-and-demo_us), sound:
  [sound.md](sound.md#the-older-archive-in-demo_us-and-demo_eu)
- scenes and how they look in the emulator: [scenes.md](scenes.md#the-spring-trial-versions)
- the two compared with each other, and `demo_jp`:
  [version-code-differences.md](version-code-differences.md#demo_us-and-demo_eu)

Addresses are those of `demo_us`. The code of `demo_eu` is the same wherever nothing else is said
there.

## Size and make

| | `demo_us` | `us` |
|---|---|---|
| functions of the ARM9 | 4389 | 11520 |
| of these Thumb | 15 | 5698 |
| overlays | none | 0, 1, 3 (and 2 with data) |
| functions of the ARM7 | 1100 | 1110 |

- Nearly all code is ARM code. The finished game has its menus and half of its library in Thumb
  code, which is smaller, so few functions are the same to the byte even where the source must have
  been: 2258 have a certain counterpart, 1251 of them with the same instructions.
- The library is older; the wireless driver of the ARM7 is version 2.39.00, later 2.64.00.
- The whole online part, the ARM9 side of the microphone, the bosses, and the menus for records,
  options and ghosts are missing.

## Racing

**Computers and items** (`KartAi_UseItemAtRandom`, `02049E20`). A computer presses the item
button again and again, with 30 to 179 frames between. The finished game has rules for each item:
whether to hold it behind the kart, when to use it, and whether to throw it back.

**Kinds of item** (`Item_CopyClasses`, `020B0D3C`). The table of items as objects already has the
14 places of the finished game in the same order. Five of them hold the same empty entry: fake
item box, dropped box, Blooper, Boo and Bullet Bill. The list of items a driver can hold has 17
numbers in an order of its own; 11, 13, 14 and 16 are empty there (`Item_InitKinds`, `020B32AC`)
and have no chance in the race tables of `ItemSlotList.dat`.

**Waiting times** (`ItemOdds_Roll`, `020B5700`). Only the spiny shell and lightning have to wait
after the last one, 1800 frames each.

**Hits** (`kart_damage_update_table`, `020E8608`). There are nine ways to be hit, against six:

| number | what | later |
|---|---|---|
| 1, 2 | spin | the same |
| 3 | overturned (`Kart_UpdateOverturned`, `0203E4D8`) | gone |
| 5 | turning back onto the wheels (`Kart_UpdateRighting`, `0203D0A8`); follows 3 | gone |
| 4, 6, 7, 9 | thrown up and tumbling, four kinds | the same |
| 8 | tumbling, like 7 with other limits (`0203D19C`) | nothing starts it, gone |

A kart is overturned when it comes down with its roof towards the ground
(`Kart_CheckOverturned`, `0203E9A4`). It slides on, turning, until its time is up.

**Broken boxes** (`BoxShards_`, `02037AF4` to `02039740`). Item boxes and wooden boxes break
into shards that have a small system of their own, with room for 100. The finished game has
no such system.

**Lakitu** holds the start signal himself: he comes with the lights and leaves 180 frames after the
start (`LakituState_StartSignalUpdate`, `020A73D4`).

**Sound** is simpler. The sound of a passing kart does not change its pitch (the finished game
has `Doppler_Update`), and a race has 9 fixed sound handles, later 12.

**Course maps.** The program reads 16 kinds of section. Maps older than version 0x1F have none
for cannons, and it can still read those.

## Objects on the courses

The type table has 103 entries, the finished one 125.

Only in the spring demos:

| object | what | where |
|---|---|---|
| 4 | water | `mario_course`, 1 |
| 7 | lava with a moving picture (`ObjKoopaLava_`, `02068BA8`) | `koopa_course`, 1 |
| 313 | hedge (`ObjGrassMario_`, `0205C9FC`) | `garden_course`, 1 |
| 324 | fixed pin of a pinball table, a pole with a round red head; karts bounce off it (`ObjPin_`, `0205A69C`) | `pinball_course`, 35; `luigi_course`, 21 |

- The finished game still places 56 objects of number 324, now in `donkey_course` and
  `luigi_course`, and one 313 in `old_yoshi_gc`, but has no code for either, so they never appear.
- **Two numbers changed their meaning.** 432 (0x1B0) is a puddle, with 14 in `old_luigi_agb`; later
  it is an iron ball, and the puddles are number 13. 8 is a source of sound, with three in `bank_course` (`ObjBankSound_`); later
  it is one object per course that switches the fixed sounds on.
- **Coins** (104) are there, 50 in mission map 5 and 40 in 6. A coin that is taken jumps
  up and vanishes (`ObjCoin_Update`, `0205859C`).
- **Monty Moles throw stones** (`ThrownStones_`, `020A3D8C` to `020A4578`, model `cho_isi`), in
  `garden_course` and `old_momo_64`. Nothing of this is left later.
- Not there yet: 12 to 16, 110 to 112, 310, 329, 345, 434 to 438, and the bosses from 501 on.

**Missions** can be won in three ways: by laps, by reaching an area of the map
(`Kart_UpdateBefore`, `0203BACC`), or by hitting so many objects of up to three numbers
(`RaceMission_CountObjectHit`, `020583C0`). If no number is given, everything from 401 to 499
counts, the enemies and other moving things. Each mission has a time limit, and is lost when it
has passed (`RaceState_UpdateClock`, `02025F94`). [missions.md](missions.md) has the later, longer
list of goals.

## Cups and rank

`next_race_cup_courses` (`020D846C`) has ten cups of four courses. The last two are those of the
demo. The first eight, which no menu offers, hold all 32 courses: the nitro cups as in the finished
game, the retro cups one per console (SNES, N64, GBA, GCN). 13 of the 32 courses have the same
overview map, that of `old_yoshi_gc`; the eight of the demo have their own.

The result shows a rank from E to three stars (`E3Result_ComputeGrade`, `02029680`), with the same
limits for points and driving as `Series_GetGrandPrixGrade` in `us`.

## On the screen

- Text on the race and connection screens is drawn from an older kind of font (`OldFont_`,
  `02014F38` to `0201575C`).
- The map knows 15 kinds of mark (`map_icon_table`, `020EB368`), against more than 40.
- After each race a table with the points of all drivers comes up (`HudPoints_`), and in a time
  trial a list of the five best times (`HudRecords_`, `0208C3C0` to `0208CA60`).
- In a time trial the map can show the last 40 places where the kart was; Y turns it on and off
  (`MapKartTrails_Update`, `0208B0F8`).

## What no player sees

**Debug menu** (`DebugMenu_Update`, `02021F24`). The code that ends every frame asks for a menu at
`g_debugMenu` (`020F433C`) and runs it if there is one. While L is held, Select opens and closes
it and left and right change between its two pages. One page runs a chosen function, the other
moves a cursor over numbers and raises or lowers the digit under it with X and Y. It can also
time parts of the program: R starts, stops and clears a measurement of the average and the
longest time. Nothing in the program ever creates it, and its drawing is an empty function, so
this is only the shared part of a tool that was taken out.

**Time trials.** Only the setup menu can start one. The game keeps the faster run as a ghost for
the next try, in RAM only (`SceneRace_Exit`, `02023368`). The menu after the race can also show
the replay, and there L makes it slower and R faster again, in three steps: every frame, every
second one, every fourth one (`SceneRace_ChangeWatchSpeed`, `020232B8`). The finished game cannot
change the speed.

**Setup menu** (scene 4, `SetupMenu_Update`, `02073F9C`). It has seven pages: kind of game, class,
character, kart, who drives, course and mission. Everything can be chosen, over a link for several
consoles too, and it then sends files and the start of the random numbers to the others. It
draws nothing. Its drawing function only switches off the layers of one screen.

**Script test** (scene 5). The language is a small one, and is read as text while it runs
(`Script_Run`, `020789B4`): labels, jumps, conditions, variables, and expressions with
`+ - * /`, brackets and a few functions (`Script_Evaluate`, `0207ACDC`). It prepares a way out for
errors with the C function `setjmp`, but the program has no function that jumps back. The
finished game has nothing of it; its scene 5 is a test of fonts.

**Emblem editor** (scene 3, `EmblemEdit_Update`). This is not an early state of the editor in
overlay 1 but another program. It has:

- a pen in three sizes, whose points are joined with lines
- three ways to fill: an area, every point of one colour, the whole picture
- taking up a colour from the picture, and one step back
- finished pictures to start from, and the saved emblem
- a question at the end: save and stop, stop, save, or go on

**Saving.** Emblems (`SaveData_StoreEmblem`, `0203499C`) and the five best times of each course are
stored in one block for the player and one per course. `demo_us` never reaches the memory, and in
both the places that save cannot be reached.

## `demo_jp`

The demo of November 2005 has nothing to do with the two above. It was made from the finished `jp`:
11496 of 11526 functions have their counterpart in it, 52 of these are changed, and the ARM7 program
is the same in every function. The changes lock most of the menus, switch off saving and
restart the console; they are listed in
[version-code-differences.md](version-code-differences.md#jp-and-demo_jp).
