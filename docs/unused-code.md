# Code that is there but does nothing

Features found in the program that are switched off, never reached or empty. Each
entry says what shows it. Addresses are for the `us` release, names are those of
`annotations/us`. Everything here was read in the code; what was also run in the
emulator says so. Files that are never loaded are in `unused-files.md`.

## Motion blur while boosting

`g_raceScreen` (`0217A9E4`) points to a small block. Its first word is a mode:

| mode | effect |
|---|---|
| 0 | normal picture |
| 1 | 3D on both screens: they take turns, the picture of the other one is captured (`02055E54`) |
| 2 | blur: every new 3D picture is mixed with the last one by the display capture unit (`02055D5C`) |

The code for mode 2 is all there. `Kart_StartBoost` (`0206D020`) calls `BoostBlur_Start`
(`02055C80`), the end of a boost and most kinds of damage call `BoostBlur_Release`
(`02055C5C`), and the capture function works out how much of the old picture stays.
The set-up (`02055F68`) makes the upper screen show the captured picture, which lies
in video memory bank D.
But start and release do nothing unless the mode is 2, and the mode is written in
only two places: `RaceScreen_Create` (`02056158`) sets 0, and `RaceScreen_SetMode`
(`02056114`) is called once, from `0203AD58`, with 0 or 1. So the blur can never
run.

Tried in the emulator with changed memory: mode 2 alone does not work any more. When
it is set before the set-up, the upper screen shows only noise, because bank D
now belongs to the ARM7: the start of the wireless driver (`Wvr_StartUpAsync`,
`0201E7A8`) hands it over. With the bank taken back (0x80 in the register `04000243`)
the picture is normal, and a mushroom smears it, 5 parts new to 11 parts old,
until the boost ends. When mode 2 is set only during the race, nothing is seen,
because the screen does not show the captured picture.

## Dragging the spiny shell

Items held behind the kart have a style in their row of the item table (word `+14`).
The spiny shell (`02159CC0`) has the same style as the green and red shell, and the
code that holds, draws and drops it would work. It is not held because its use
function, `SpinyShell_Use` (`020FCB30`), sets the word `+170` of the held item, and
`HeldItem_UpdateSingle` (`020EF4A0`) then lets it go on its first update. The use
functions of the Blooper (`021031E8`) and Boo (`02102668`) set the same word.

In the emulator, with `+170` cleared once, the spiny shell stays behind the kart as
long as L is held and flies off when it is let go. Without the change it leaves
at once.

## Zoom of the lower map

The scale of the close map is a variable, `g_raceHud` (`0217B330`) `+854`.
`MapIcons_Update` (`020BE9D4`) reads it every frame, works out the inverse and a new
matrix for the background (`RaceMap_UpdateMatrix`, `020B503C`), and places all icons
with it. So the map could zoom while driving. The only code that writes the variable
is `RaceHud_Init` (`020B03BC`), once per race:

| course | value |
|---|---|
| battle courses, mission courses 0x30-0x33 | 0x64 |
| course 0x2E | 0x40 |
| all others | 0x86 |

No button or touch changes it. Writing other values during a race in the emulator (0x40
to 0x300) zooms the map at once, and the icons stay in the right places.

## Scrolling map outside replays

One of the lower views (number 2) shows the map and moves it with the direction
buttons (`RaceMap_UpdateScroll`, `020B5290`). It can only be reached in the replay
of a time trial, where the button that changes the view goes through three views and
not two.

## Slipping sound on stairs

Two triangles of `mansion_course` have surface type 20, variant 4. That surface has
a driving sound, the two steps, but its entry for slipping is the value for "none",
0xFFFF. The driving code tests for that value. Turning the kart on the spot does not
(`KartSound_UpdateSpinTurn`, `0210B4E0`): it starts effect 0xFFFF. When the sound is
updated (`Emitter_Update`, `0210CA4C`), the search for the entry returns nothing and
the program reads the bytes at addresses 4 and 5.

This was tried in the emulator, by giving the kart that surface while it turned on
the spot: the search for 0xFFFF and the read at address 4 happen as described, and
the game goes on. On a console it would probably crash, because these addresses lie
in none of the memory regions that the program sets up for the protection unit when
it starts. That was not tested.

## Font test

Scene 5 of the game is a test page for the three menu fonts. It still has its code
and its archive, but nothing asks for it and it hangs when it is started. With one
instruction changed it works in the emulator. See "Test" in [scenes.md](scenes.md).

## Shy Guy

Shy Guy (character 12) cannot be chosen: the character page offers 8 to 12 drivers,
numbers 0 to 11. The page has a step that sets character 12 with kart 36
(`020261C4`, inside `CharacterPage_Update`). It is entered only when the program was
started by download play. No other code that sets up a race was found to choose 12.

With the two numbers written into the settings of a Grand Prix in the emulator, he
drives a normal race. He has his kart and his own icon on the map and in the list, and
wears green.

## Empty functions still called

| address | called from | was probably |
|---|---|---|
| `0210FA3C` | `Kart_UpdateShrink` | a sound for the end of being small |
| `020A1E3C` | `Kart_StartStar` | something in battle mode for the star |
| `0210D58C` | `SceneSound_StopFading` | the slow twin of `0210D570` |

## Variables that are never read

Each of these is set somewhere, but nothing in the program reads it. In the
emulator, a time trial and a battle (`us`) and a Grand Prix race (`demo_us`) were
run with a watch on those of the ARM9. After start-up there was no read.

| variable | what is set |
|---|---|
| `g_osVcountAlarmUnused1`, `g_osVcountAlarmUnused2` | 0 when the picture line alarms are set up |
| `g_soundUnusedByte`, `g_soundUnusedFlag` | -1 and 1 in `Sound_Init` |
| `g_remoteFsUnused` | 0 in `RemoteFs_InitCommon` |
| `g_flashFogAddedDensity` | how much the lightning flash adds to every entry of the fog table |
| `g_flashFogLastCourseWord` | the last word of the course's fog table, in the same function |
| `g_kartCameraUnused` | 0 whenever `KartCamera_Collide` starts |
| `g_namePlatesUnused` | 0 when the name plates are loaded |
| `g_battleOpening` | the 4 bytes that the opening of a battle allocates, 0 at its end |
| `g_pmWakeReported` | 0 before sleep mode, 1 when the ARM7 reports that the console has woken up |
| `g_onlineMatchKeysUnused` | the second halfword of each match key, always 0 |
| `g_fsRomUnusedPair1`, `g_fsRomUnusedPair2`, `g_cardUnused` | 0 when the ARM7 sets up the card |

The two spring demos (`demo_us`, `demo_eu`) have a few more: `g_raceMusicUnused` (-1 when
the race music starts), `g_recordUnused` (0 in `SceneRecord_Init`) and four words that
`MenuKart_Create` clears.
