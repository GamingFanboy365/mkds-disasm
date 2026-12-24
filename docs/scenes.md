# Scenes and menus

The game is always in exactly one scene: the title, the menus, a race, the
records and so on. This page says which scenes there are, how one follows
another and which code belongs to each. Addresses are for the `us` release, names
are those of `annotations/us/menu.txt`.

## From start to the first scene

`Main` (`02003000`) starts a task whose entry `02039C98` calls
`Main_InitSystems` (`02039CBC`): archives, settings of the console, wireless, save
data, sound. Then `SceneGroup_RunForever` (`0205DC84`) runs and never returns.

There are two groups of scenes, because the overlay area (`021804C0`) can hold
only one of the two big overlays:

| group | overlay | scenes |
|---|---|---|
| 0 | 1 | all scenes of the offline game |
| 1 | 0 | the Wi-Fi menu and races over Wi-Fi |

Which group runs follows from the way of playing, `g_system` (`021759B0`) `+20`:
0, 1 and 2 give group 0, 3 gives group 1. Value 4 first starts the connection
setup of the console (overlay 3, `SceneGroup_RunWifiSetup`, `0205DEE0`) and then
goes on as 3.

| overlay | load address | content |
|---|---|---|
| 0 | `021804C0` | Wi-Fi menu, then the library for Nintendo's online service |
| 1 | `021804C0` | most pages of the menus, records, options, emblem editor, nickname, ending, mission mode with its bosses |
| 2 | `021804C0` | no code; its variables are the buffer for the files a download child receives |
| 3 | `021B7B60` | Wi-Fi connection setup |

A console that got the game over download play has no overlays and stays in
group 0.

## The scenes

A scene is started by a function in `scene_run_table` (`0215490C`). A second table,
`scene_archive_table` (`021541A8`), gives each number a name, from which the archive in
`Scene/` is found, and the size of its heap.

| number | name in the table | start function | what it is |
|---|---|---|---|
| 0 | Title | `0203C018` | title with its menu |
| 1 | Menu | `02039EEC` | all choices before a race |
| 2 | Race | `02039F9C` | race, battle, mission, and the credits |
| 3 | Emblem | `0204A550` | emblem editor |
| 4 | Menu | `02046A88` | empty, not reachable, see below |
| 5 | Test | `021804C0` (overlay 1, `Scene_RunFontTest`) | test of the menu fonts, not reachable |
| 6 | WLMenu | `0204AFD0` | search for groups over local wireless |
| 7 | Option | `0219E90C` (overlay 1) | options |
| 8 | Record | `02055A4C` | records and the list of friends |
| 9 | Logo | `02057D10` | first scene: company logo, checks the save data |
| 10 | Result | `02059B78` | ceremony tables after a cup, results of a series |
| 11 | Nickname | `0219E804` (overlay 1) | asks for the nickname |
| 12 | WiFiMenu | `021804E0` (overlay 0) | Wi-Fi menu |
| 13 | Ghost | `0205E4E4` | sending and receiving ghosts |
| 14 | Keyboard | `021288A4` | friend code by keyboard, reached from the Wi-Fi menu |
| 15 | Ending | `0219E9F4` (overlay 1) | "thank you" pictures after the credits |

`g_sceneRequest` (`021653B8`) holds the previous, the current and the wanted scene.
The scene's update function writes the wanted number; when none was written the
logo scene follows. Writing a number to `021653BC` from outside starts any scene, which
was used for the tests below (`--scene`, see [emulator.md](emulator.md)).

### Scene 4

Its update functions consist of a return. Only the exit does something: it fills in race
settings. In the emulator both screens stay black, no button has an effect, and the
scene never ends by itself; it is the same when the program is told that it came over
download play. Nothing was found that asks for it. A console that plays by download
uses the pages of scene 1. In the spring trial versions number 4 is the setup menu, so
this is probably what is left of it.

### Test

Scene 5 is a small test of the menu fonts that was left in. Nothing was found that
asks for it. Its entry in `scene_run_table` is `021804C1`, the start of the overlay
area. Group 0 always has overlay 1 loaded, and that overlay begins with
`Scene_RunFontTest`. Overlay 2 lies at the same address but holds no code: it is 32
bytes of zeros with 0x50000 bytes for variables. A console that plays by download
loads it (`LocalSync_StateLoadOverlay`, `02058910`) and uses that space as the heap
for the files the host sends (`DownloadPlay_CreateFileHeap`, `0205A108`).

X changes between a list to choose from and one page for each of the three menu
fonts; Left and Right turn pages of 96 characters. The scene's archive,
`Scene/Test.carc`, still has the pictures for the list and four fonts.

It no longer works as it is. The list (`ChoiceList_Load`, `020CA6C4`) is shared with the
emblem editor and reads its texts from `emblem.bmg`, which the archive does not have.
When scene 5 is requested in the emulator by writing 5 to `021653BC`, it starts and
then hangs in the search for the first text.

With the three texts skipped (0x2100 written to `020CA700`) it works in the emulator.
It starts on the page of the first font, and both screens are black, because
characters are drawn only after Left or Right was pressed. Then the lower screen
shows them, in white on black. Each font has nine pages: control characters (empty), ASCII, Latin
letters in two overlapping pages, one page with nothing but the two forms of Œ,
hiragana, katakana, punctuation and signs, and the symbols of the console: buttons,
faces, weather, card suits, arrows. Below the symbols the fonts differ, for example "SNES GBA N64 GCN" in
the third. After the third font X leads to the list: three empty bars and a cursor.

## The life of a scene

The start function copies a table of callbacks and gives it to `Scene_Run`
(`020487FC`):

| offset | meaning |
|---|---|
| `+00` | init: allocate, load files, build the screens |
| `+04` | update, once per frame; gets the request structure and the frame number |
| `+08` | exit |
| `+0C` | late update, right after the vertical blank: registers and sprite memory |
| `+10`, `+14` | hooks of the race scene for the vertical and horizontal blank |
| `+18`, `+1A` | frames of fade in and fade out (10 for menus, 30 for a race) |

A scene runs as a task with a heap of its own (`Task_Run`, `020364F8`). When it ends
the heap is destroyed as a whole, so nothing has to be freed piece by piece. During fade in and fade out the
update function is called without a request structure, so it draws but reacts to
nothing. `g_sceneRunner` (`021759AC`) holds the phase (`+10C`): 0 init, 1 waiting
until all consoles are ready, 2 running, 3 fade out, 4 closing the link and waiting for
the save before the logo, 5 exit, 6 idle.

`Scene_Run` also takes care of what can interrupt any scene:

- closing the lid. `SceneRunner_CanSleepOnLidClose` (`02049AA4`) tells whether
  the console may sleep;
- L, R, Start and Select held for half a second (`Pads_IsResetHeld`, `020435C4`): the
  game goes back to the logo. `SceneRunner_IsResetForbidden` (`0204998C`) lists when
  this does nothing: while a wireless or Wi-Fi connection is open, in the logo and
  ending scenes and in some race states;
- notices that take the screen over (`SceneRunner_ShowNotice`): lost connection,
  save data that cannot be read or written, card taken out;
- music, by scene (`SceneMusic_FindForScene`).

## Building blocks of the menus

| names | what |
|---|---|
| `Bmg_…` | messages from `.bmg` files, by number |
| `UiItem_…` | array of things to draw, 64 bytes each |
| `UiLabel_…` | text into a tile area |
| `UiCell_…` | cells of a sprite sheet, colours and priority |
| `MsgWindow_…` | the window with a message, with or without a yes/no choice |
| `ReturnButton_…` | the "back" button in the corner |
| `Ui_Interpolate` | moves a value from one position to another in a number of frames |
| `Oam_…` | list of hardware sprites for a frame |
| `Archive_FindSceneFile`, `Archive_FindLanguageFile` | file from the archive of the scene, or from the one of the language |

A screen consists of three layout files of the same name: `.bncl` places cells,
`.bnll` places texts, `.bnbl` lists the rectangles that react to the stylus.

Most pages are little state machines: slide in, wait for input, ask, slide out.
`…Page_State…` runs every frame while the page is in that state, a small
`…_Enter…` writes the number of the next state and sets the frame counter to 0.
`…QueueVramCopies` finds the page's files and has them copied into video memory.

## The frame of the menus

What all pages have in common, in the order in which a page uses it:

1. **Screens.** `ScreenSetup_…` describes both screens (layers, memory banks,
   sprites) in one block; `ScreenSetup_Apply` writes it to the hardware.
2. **Fade.** `ScreenFade_…` opens and closes a screen, to black or white. The first
   state of a page nearly always waits for `ScreenFade_IsOpen`.
3. **Parts.** `ObjParts_…` and `BgParts_…` load an image, its palette and the layout
   files together and make a list of items out of them.
4. **Movement.** `Slide_…` moves a group of items in and out;
   `Ui_GetBounceOffset`, `Ui_GetNudgeOffset` and similar functions give the offset
   for one frame from small tables.
5. **Input.** `Pads_Update` collects buttons and stylus once a frame for ten "pads":
   one for each driver, one for the menus, one for the console itself. A pad can
   get its buttons from the console, from another console or from a recording.
   `TouchInput_…` reads the stylus and, in a race, the microphone.
6. **Special parts.** `ScrollList_…` (ghosts to send or fetch, course vote),
   `MultiSelect_…` (several consoles choose together), `ChoiceWindow_…`, and the
   on-screen keyboard `SoftKeys_…` with five layouts: Japanese, English, European,
   digits and symbols.

What was chosen is kept in `g_menuChoices` (`02174DFC`) while the menus are open. At
the end `NextRace_…` puts it into the block for the next race, and
`RaceSettings_TakeNextRace` (`02044940`) makes that the current one when the race scene
starts. What a later scene must know besides is in `g_sceneCarry` (`0217B468`): how
the menu is entered, who won for the ceremony, whether the credits were shown.

With several consoles three pages do nothing but bring everybody to the same
point before a race, a result and the menu (`ResyncRacePage_…`,
`ResyncResultPage_…`, `ResyncMenuPage_…`).

The **emblem editor** has its own small set: `EmblemCanvas_…` is the picture (one
byte per pixel, with a copy for undo), `EmblemPen_…` the tool, `EmblemItems_…`
the buttons read from a `.lld` file, `EmblemEditor_…` the scene around them.

### Holding R in the Wi-Fi menu

If R is held while the kind of opponents is confirmed, the game looks for a match
with other limits (`WifiMenu_SetQuickMatch`, `02180618` in overlay 0). Normally it
waits 60 seconds for four players before it is content with two; with R two are
enough at once. The window then shows a text of its own, which says that four
people may not come together. The same text appears without R when the minute is
over.

## Pages of the menu scene

`menu_page_table` (`0216AB14`) has 30 entries: a function for the registers and
one for the update.

| pages | what |
|---|---|
| 0-3 | list of the ways of playing: slide in, choose, go back, confirm |
| 4-7 | Grand Prix: engine class, character, kart, cup |
| 8-13 | versus: character, kart, rules, cup, picture of the cup, course |
| 14 | versus or battle, for several consoles |
| 15-17 | battle: character, rules, stage |
| 18, 19 | mission: level, stage |
| 20-26 | time trial: menu, character, kart, cup, picture, course, ghost |
| 27, 28 | leave for the title, or for the ghost scene |
| 29 | start: `MenuScene_FillRaceSettings` (`020CC744`), then scene 2 |

The same character, kart, cup and course pages serve all modes. Pictures of the
cups are read in the background from `/data/CupPicture` (`CupPicture_Load`).

## Other scenes with pages

**Records** (`g_recordScene`, `0217D324`): 0 menu, 1 Grand Prix, 2 time trial,
3 versus and battle, 4 remove a friend.

**Options** (`g_optionScene`, `021A9BB0`): 0 top page (also erases all data),
1 sound and other settings, 2 choice between emblem and nickname, 3 use of the
emblem.

**Wi-Fi menu** (`g_wifiMenu`, `021B4C24`): 0 connecting, 1 top page, 2 choice of
opponents, 3 waiting for opponents, 4 character, 5 kart, 6 course vote, 7 leaving,
8 friend code menu, 9 own friend code.

## Unlocking

After a cup `Unlocks_CheckAll` compares the records with the unlock bits of the
system block (see `save-data.md`) and tells the result scene which messages of
`secret.bmg` to show.

| bit | opens | condition |
|---|---|---|
| 0-3 | Star Cup in 50cc, 100cc, 150cc, mirror | gold in the first two cups of the class |
| 4-7 | Special Cup | gold in the Star Cup |
| 8-11 | Leaf Cup | gold in the first two cups of the lower row |
| 12-15 | Lightning Cup | gold in the Leaf Cup |
| 16 | mirror class | gold in the Special and the Lightning Cup in 150cc |
| 17 | three karts per driver | gold in the Special Cup, 100cc |
| 18 | seven karts per driver | gold in the Special or the Lightning Cup, 150cc |
| 19 | all karts | gold in both, mirror |
| 20 | Dry Bones | gold in the Special Cup, 50cc |
| 21 | Daisy | gold in the Lightning Cup, 50cc |
| 22 | Waluigi | gold in the Lightning Cup, 100cc |
| 23 | R.O.B. | gold in the Special or the Lightning Cup, mirror |
| 24-26 | the credits may be skipped after three seconds: those of route 1, of route 2, of the missions | seen once |

Which kart comes with which step is in `kart_appear.ktbl`: a number per driver and
kart, 0 meaning never.

`GrandPrix_PickCreditsRoute` (`020909CC`) decides about the credits after the Special
or the Lightning Cup. Route 1 needs a trophy in both of them in the same class,
route 2 gold in all 32 cups. The credits run as a race scene on a course of their
own (numbers 0x35 and 0x36), then the ending scene follows.

## The rank after a cup

When the player finishes a race, `RaceGrade_ComputeGrandPrix` (`02040A8C`) rates it with
the weights in the head of `ranktimeGP.rtt` and the counters in `g_raceTally` (`0217ACFC`):

| weight | for |
|---|---|
| 1000 | (target time - time) / target time |
| 150 | time in the lead / target time |
| 25 | a start boost |
| 2 | each mini-turbo |
| 5 | each hit on another driver with an own item |
| 3 | minus one for this many frames off the road or in water |
| 20 | minus, for each hard bump into a wall |
| 30 | minus, for each hit by an enemy or object of the course |
| 70 | minus, for each fall |

`Series_GetGrandPrixGrade` (`0205D190`) starts from 7, three stars, and takes off one to four
steps for less than 40, 36, 30 and 20 points and one to five for a sum of the four
races below 1000, 700, 400, 200 and 0. The lowest rank is 0.

## A code for contests

The time trial page of the records reacts to Up, Down, L, R, Y, A in this order
(`RecordTimeTrial_CheckCodeButtons`, table `021A67FC` in overlay 1). When the
course shown has a best time below four minutes, a window shows
four groups of four characters.

`ContestCode_…` packs ten bytes: the time in milliseconds (18 bits), the place of the
course in the order of the cups (5), driver and kart in one number (9), the first two characters of the
nickname, and a 16-bit check sum. The bytes are chained with exclusive or and
written in an alphabet of 32 characters without 0, 1, I and O. So such a code can be
checked by whoever receives it. The game itself only writes such codes; there is no
code that reads them.

Tried in the emulator with best times written into the save data in memory: 1:23.456 gives the
window, and the code in it, taken apart as described, holds that time, the course,
the driver, the kart, the letters and the right check sum. With 4:00.000, with no time, or with L and R
swapped nothing appears.

## The spring trial versions

`demo_us` and `demo_eu` have no overlays and eleven scenes; the tables are at `020D83F0` and
`020D7158`. The names are in `annotations/demo_us/scenes.txt` and
`annotations/demo_eu/scenes.txt`.

| number | what | who asks for it |
|---|---|---|
| 0 | title of the show version | logo; end of a race |
| 1 | menu of the show version | title, wireless |
| 2 | race | menu; title after 12 seconds without input (`demo_us`) |
| 3 | emblem editor, an early one with `Oekaki…` files | nobody |
| 4 | setup menu, works but draws nothing | the end of a race in mode 2 |
| 5 | script test | nobody |
| 6 | wireless connection | first scene after download play; end of a wireless race |
| 7 | black screens, A leads to the title | nobody |
| 8 | loads `snap01` to `snap03` of `Record.carc`, shows nothing, has no way out | nobody |
| 9 | logo | first scene |
| 10 | result | race |

The **setup menu** lets one choose the way of playing, the course, and
driver, kart and kind of player for each of the eight places, and starts any race
with it. The only request for it comes from leaving a race in mode 2, and
the show menu does not offer that mode, so it cannot be reached by playing. In the
emulator both screens stay black: nothing is ever loaded or drawn. But the
buttons work. A six times starts a race of eight, Right and A four times a time trial,
and Right, Right and A five times a balloon battle against seven computers.

The **script test** (`Test.carc`) moves figures on a scrolling background with
variables called `state`, `count`, `move`, `objX0`, `scriptCount`. Both trial versions
carry a small script language: lines with `:start`, `:end`, `goto(`, and expressions
with `rand()`, `sin(` and `cos(`.

In the emulator it shows three to four Marios walking about on a background of stars, behind the
message "Communication Error. Please wait for the next race."; A leads to the title.

The **emblem editor** works in the emulator: 32 x 32 points, 16 colours of which the first keeps
changing, a cursor for the stylus or the buttons, and with START a menu in Japanese to
stop or go on, with or without saving. The upper screen is plain red.

Scene 8 reads the three **pictures** into memory, but its update functions are
empty and no other code uses the pictures. They show races with Japanese text
and a round speedometer.

To see one of the unused scenes, write its number to `g_sceneRequest` + 4
(`020E77D8` in `demo_us`), or change the number that the scene loop starts with
(`SceneGroup_Run`, register r4, value 9). All of this was seen in `demo_us`.
In `demo_eu` only a first look was taken: 3 and 5 look the same, apart from the text of 5
("Please wait a moment.").
