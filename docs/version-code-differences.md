# Differences between the programs of the releases

The four retail programs, and the Japanese trial version `demo_jp`, were compared function by
function with `tools/port.py diff`, which leaves lists in `build/diff/`; the two trial versions of
spring 2005 were compared with each other. Differences that are only another address, another
register or another order of the same steps are left out here. Addresses are those of `us` unless
a release is named.

In order of the build: `us`, `eu`, `jp`, `kr`. Each keeps the changes of the ones
before it, except where the region matters.

| | `us` | `eu` | `jp` | `kr` |
|---|---|---|---|---|
| region number | 1 | 2 | 0 | 4 |
| languages | the five western ones, by the console's setting | same | Japanese only | Korean only |
| notice at the start | ESRB | rights reserved | rights reserved | rights reserved |
| library for the online service | October 2005 | same | five days newer | January 2007 |
| functions of `us` that differ or have no counterpart | | 3 | 39 | 395 |

## `us` and `eu`

Three functions, and the names of a few files.

- `0204AD44` sets up `g_system`: the region number is 2 instead of 1. The languages are chosen
  in the same way; German, French, Italian, Spanish and English follow the console.
- `0205DEE0` starts the connection setup with the option 0x20 in `us` and 0 in `eu`.
- `02180648` in overlay 0 picks the message for the third choice of Wi-Fi opponents.
  In `eu`, with Japanese or English, it is message 6, "continental", instead of 4,
  "regional".

File names: the notice at the start (`ESRB_Online_…` or `allRightsReserved_…`), the logo at the end
of the credits (`logo_end_marioKart_m_b_01` or `_02`), and the title screen
(`title_m1` or `title_m1_EU`). Both cards contain all of these files.

What follows from the region number, in both programs:

- `Language_GetSuffix`: English on region 2 uses the last entry of the table of suffixes.
  In the retail releases that is `us` too, so nothing changes.
- Dates (`02116A4C`): region 0 writes year/month/day, 1 month/day/year, 2
  day/month/year, and with dots in German.
- The keyboard for names starts with Japanese characters on region 0 and with letters
  elsewhere.
- The region is sent to other players and stored in ghosts.

## `us` and `jp`

Mistakes that were repaired:

- **List of a ghost too long** (`GhostRecorder_AddFrame`). When the last free place is passed,
  `us` still writes one pair, two bytes after the end of the block. `jp` ends the
  recording there.
- **Records without a ghost** (`TimeTrialRecord_IsCourseEmpty`, `02060268`). `us` calls a course
  empty as soon as there is no own ghost for it, even if best times are stored. `jp`
  calls it not empty if there is a ghost, and looks at the times otherwise.
- **Credits** (`0203A908`). Between frames 1621 and 1979 `jp` does not let one skip
  the credits.
- **Wi-Fi closed or not** (`02049AA4`, `0204998C`, `02049F60`, `020487FC`, `020607B0`, `021805E8`).
  `us` only looks whether Wi-Fi was started at all when it decides about sleeping,
  notices and deleting a friend. `jp` also checks that the connection was set up and has
  not failed. So after a lost connection a console can sleep again, for example.
- **Rivals that vanish** (`NetRace_CheckTimeouts`, `0205B0F4`). The part that takes
  players without a sign of life out of the race is a function of its own in `jp`
  (`0205B2E0`); it changes the rating only if the connection still exists.
- **Selection pages for several players** (`0202C0D4`): the slide position of the eight players
  is set back when a page opens.
- **Local wireless** (`LocalNet_InitTransfer`, `0204F240`): the state of the connection is reset
  completely before a transfer.
- **Sound during download play** (`0210823C`, `02108344`, `021087F4`, `0210E98C`, `02111158`,
  `021076E8`). On a console that got the game by download, freeing and loading of sound
  data is protected by a lock, as another thread may play sound at the same time.

Consequences of language and region:

- `0204AD44`: region 0 and language 0, fixed.
- `SearchIcon_Load` (`020D1640`): only the font and the messages `MBChild_ja`.
- `0205DEE0`: the connection setup gets language 0 and the option 0x10.
- "Mario Kart" logos at the end in another version.

The rest is in the library for the online service in overlay 0 (`021A6F50` to
`021AFE28`, `02185950`, `0219F510`): the version of 12 October instead of 7 October 2005.
Fields of its connections are cleared at the right place, a thread is woken only if
it sleeps, and the routine for incoming packets is split into more functions.
In the encrypted connections (`Ssl_`):

- A record announced as longer than 0x4805 bytes ends the connection. `us` does not check the
  length.
- `Ssl_ReceivePart` (`jp` `021A94A4`) collects what has come of a record without waiting for the
  rest. `Ssl_GetReceivedSize` uses it, so asking how much is there no longer blocks, and
  answers -1 when the connection is broken. In `us` it waits for the whole record.
- `Ssl_HandleRecord` (`jp` `021AA118`) was cut out of `Ssl_ReceiveRecord`, as both ways need it.
- Closing a socket only hands the job to the library's thread (`SocketCore_PostAnywhere`) and
  does not wait for it.

`0203FED4`, `0204DED2` and `020BEB9C` only look different: the same code was divided
in another way.

## `us` and `kr`

`kr` was made more than a year later and compiled differently, which is why hundreds of
functions differ in the order of instructions and the choice of registers. What is
different in content:

- All repairs of `jp` in the game itself are in it too.
- Region 4 and language 6, both fixed. The table of suffixes has `kr` as a new
  entry in place 6. The functions for language files (`020B4B98`, `020D1640`) know seven
  languages.
- Dates are written in the Japanese order for region 4.
- Ghosts have only two bits for the region, so Korean ghosts are stored as
  region 0.
- **Race over Wi-Fi** (`0205A108` to `0205CE00`): the structure `g_netRace` is 16 bytes longer, for two
  new values per player: how far his last message is behind one's own clock, and the longest
  silence so far. Both are set to zero at the start of a race. The memory for the
  connection grew from 0x50000 to 0x52800 bytes.
- **Left-over measuring line** (`kr` `0205B748`). In every frame of such a race a line
  is made from the two values, one field for each player: `--` for oneself, `**` for an
  empty place, `LO` for a negative delay. It is written to a local array and thrown away, so
  this was a display for the developers whose output was taken out.
- **Title** (`TitleScene_Init`): no text is written on the title any more; `title.bmg` is not
  named.
- **Matching over Wi-Fi**: `Wifi_StartMatching` (`02120D50`) sets a small field to 4
  for one of the ways of matching and to 0 for the others; its purpose is not clear. The
  numbers of the library's states changed, 8 instead of 11 for one of them, for example.
- **Connection setup** (overlay 3): nearly every function has another number in it. These
  are the numbers of the messages: the Korean list is much shorter. It is started
  with language 6 and the option 0.
  The larger of its two fonts is a Korean one for language 6 and the old one for any other
  language (`SetupText_Init`, `kr` `021C9288`); the smaller one is the same.
- **Moving the setup to another console** (`SetupMove_GetLanguageDigit`, `kr` `021B99C4`): the
  digit for the language in the message to the other console is 8 for Korean, and 7 for English
  if the option 0x20 is set. `us` only counts from 1 by the language.
- **Leaving the connection setup**: the two task lists have a switch now
  (`SetupTask_SetEnabled`, `kr` `021CA238`). They are switched off before their memory is
  freed.
- **Online library** (overlay 0): version 1.0.10250 of January 2007, with changes everywhere.
  What `jp` changed in the encrypted connections is in it too.
- **Friends online** (`OnlineFriends_StartUpdate`, `kr` `02195794`). In `us` the update of the
  list of friends first signs in to a statistics server and stores and reads values there. In
  `kr` this step only keeps the arguments and counts as done; the functions of the client for
  that server (`StatsServer_`) that connect, sign in and store are gone.
- **Owner's settings** (`OwnerSettings_`, `kr` `020396C4` to `0203A124`). At the start `kr`
  reads the settings again from their chip, both copies with checksum and counter, and puts the
  better one at `027FFC80`. On consoles that have the longer settings with a second language
  field, that field is used if the header of the card names China or Korea. Without a valid
  copy the settings are zero. As the language of `kr` is fixed, nothing of this can be seen in
  the game.
- `Language_IsJapanese`, `RaceHudArt_IsJapanese` and `OpeningTitle_GetAlignment` answer 2 for
  Korean.

## `jp` and `demo_jp`

`demo_jp` was built after `jp`, for consoles in shops. It has all courses and karts, and the
repairs of `jp`. Addresses in this section are those of `demo_jp`.

What can be played:

- **Title** (`TitleState02_Update`, `020ADC8C`). Only the first entry works; touching another
  gives the sound for "not possible". After it comes a page about the controls
  (`TitleControls_`, `020AD8B8` to `020ADB98`), which waits for A or a touch. The name of the
  player is not asked for.
- **Modes** (`MenuPage_TopSelect_Update`, `020CBEC8`). Of the five modes only Grand Prix and
  missions can be chosen.
- **Classes** (`EngineClassPage_`). The mirror class is never shown, whatever is unlocked.
- **Cups** (`CupPage_StateChoose`, `02118A84`). Only the first and the fifth place work, the
  Mushroom and the Shell Cup. `CupPage_IsCupOpen` still calls four cups open.
- **Missions** (`MissionLevelPage_CountOpenLevels`, overlay 1 `021A01D8`). Only the first level
  is open.
- The rules for the other modes are cut down too, though the menu does not lead there. A series
  of races (`CourseOrder_Build`, `020461D4`) has the two cups and three battle courses that
  `us` offers only when a console plays by download, three of the six battle courses can be
  chosen, and two of the three entries of the time trial menu are refused.
- The races behind the title come from the same two cups (`DemoRace_ChooseOpenCup`,
  `0203BA88`).

Nothing is kept:

- `SaveIo_Init` (`0204BDAC`) notes that there is no memory for saving, without looking.
- The functions that store a Grand Prix result, a time, a kart level and an unlocked item are
  empty. Results of missions are kept in RAM for the first level, and are cleared when the menu
  of the modes opens.
- Pages for cups and courses show no trophies, times or ranks.

How it ends:

- **Playing time** (`TrialTime_CountFrame`, `0203A4D4`). Frames of races outside the Grand Prix
  are counted, also over several races. After 36000, ten minutes, the closing screen comes. The
  menu of the modes sets the counter back. A Grand Prix has no limit.
- **Closing screen** (`Scene_RunThankYou`, `02062170`). This is a new scene, number 16. It
  comes also after the results of a Grand Prix, when a race is left, and with the buttons that
  lead to the title in `us`. It stays for six seconds, then the console restarts.
- **Two minutes without a button or a touch** (`Scene_Run`, `0204888C`) restart the console
  from every scene, without the closing screen.
- **Restart** (`OS_ResetSystem`, `0200FD84`). The program is loaded from the card again. The
  retail versions do not contain this part of the library.
- **Restart by the card** (`TrialReset_Run`, `02061A10`). Before that the game reads the header
  of the owner's settings. If the type byte there is 1, and another byte is not 0x18, the
  console is one made for shops: the game tells the ARM7 that a restart comes and sends a
  request over the lines on which cards otherwise have their memory for saving, again and
  again, until it is turned off or restarted from outside. On any other console it does
  nothing.

## `demo_us` and `demo_eu`

The two trial versions of spring 2005 are compared with each other here; what they lack against
the finished game is in [regional-data.md](regional-data.md#demo_eu-and-demo_us), their scenes
are in [scenes.md](scenes.md#the-spring-trial-versions). `demo_us` is for one player, `demo_eu`
for two to eight consoles with a card each. The code of both modes is in both programs. What
decides is a mark in `g_system`, at `+28`: `demo_eu` sets it behind the logo, and then the menu
of scene 1 is skipped. Of about 4370 functions of the ARM9, 55 of `demo_eu` have no counterpart
in `demo_us`, 61 the other way round, and 99 differ. The ARM7 programs match. Addresses in this
section are those of `demo_eu` unless `demo_us` is named.

How a game goes:

| | `demo_us` | `demo_eu` |
|---|---|---|
| logo | goes on after 90 frames | links the consoles first; one alone stays here |
| title, A or START or a touch | leads to the menu | tells the others that this player is ready |
| title, nothing pressed for 750 frames | a race of computers with a blinking picture | waits |
| character | chosen | drawn, each only once |
| course | cup chosen, races in its order | the next of a fixed list of eight |
| other drivers | computers | the linked players, computers for the rest |
| after a race | the next course of the cup | title, for the next course |

**Finding each other** (`SceneLogo_LinkConsoles`, `02005000`). Nobody chooses a host.

1. Each console takes turns, with waits of random length: it looks for others
   (`AutoLink_StateSearch`, `02036664`), then lets itself be found (`AutoLink_StateOffer`,
   `02036DA4`). When two meet, the higher wireless address counts
   (`AutoLink_HasHigherAddress`, `02037340`): that console adds those the other has collected to
   its own, the other one waits to be called.
2. Whoever has collected seven others becomes the host. `demo_us` knows only this way, so there
   it needs eight consoles. In `demo_eu` one other is enough, if 3600 frames have passed since
   the last one was found, about a minute.
3. The host (`AutoLink_StateBecomeParent`, `020360A0`) waits until all seven are there; in
   `demo_eu` for at most 600 frames.
4. `LocalSync_Update` (`02035690`) then exchanges names and emblems. If one console does not
   answer for 3600 frames, there is an error.

`demo_us` can reach its copy of this code only through the wireless scene, which comes first
when the program was received by download play.

**Ready** (`E3Title_UpdateReady`, `02070848`). The race comes when all linked players have
pressed. With two or more ready, the others get 1800 frames, counted anew with each that joins.
Whoever has not pressed by then is driven by the computer.

**Courses.** Both have the same eight, three laps each. `demo_us` offers them as two cups:
`cross_course`, `bank_course`, `beach_course`, `mansion_course`, and `old_mario_sfc`,
`old_momo_64`, `old_peach_agb`, `old_luigi_gc`. `demo_eu` takes one of each in turn
(`E3Menu_ChooseDemoRace`, `020800EC`): `cross_course`, `old_mario_sfc`, `bank_course`,
`old_momo_64`, `beach_course`, `old_peach_agb`, `mansion_course`, `old_luigi_gc`, and again from
the start. The order starts anew when the consoles are linked anew. The places on the grid move
on by one per course, so that it is not always the same player who starts in front
(`Series_GetStartPlace`, `02029468`).

**Characters.** Both have the same eight, and each always drives the first of its karts.

**When a console drops out**, its driver is out and the race goes on
(`Race_RetireDriver`, `020236C8`). After the race the others go back to the logo and look for
each other again. If the link itself is lost, `demo_eu` returns to the logo, `demo_us` to the
title.

**Items.** The odds and kinds are the same; three things differ:

- In `demo_eu` a Bob-omb that falls off a kart does not go off by itself, or because a kart is
  near, for 270 frames (`Bobomb_DropFromKart`, `020B8108`). The finished game has this function,
  `demo_us` does not.
- A red shell in `demo_eu` that has found no kart after 1800 frames leaves the route and goes
  straight on (`020B2A9C`), as in the finished game. In `demo_us` it follows the route without
  end.
- Red and spiny shells of `demo_eu` give up a driver who is out; the spiny shell takes the next
  one in rank (`020B29F0`, `020B723C`).

So `demo_us`, though built a month later, probably comes from an older state of the items or
from a branch of its own.

Only `demo_us` has:

- **Leaving by itself** (`Scene_IsLeftIdle`, `0202D078`). Two minutes without a button or a touch
  in the menu, a race or the result lead back to the title.
- **Sleep** when the console is closed (`PM_EnterSleep`). In `demo_eu` the whole part of the
  library is missing, which fits a game that must not lose its link.

Only `demo_eu` has:

- **The memory for saving** (`SaveIo_Init`, `0202D808`). `demo_us` notes that there is none,
  without looking. The player sees nothing of it: only the emblem editor and the best times of a
  time trial are written, and neither can be reached.
