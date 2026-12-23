# Differences between the programs of the releases

The four retail programs were compared function by function with
`tools/port.py diff`, which leaves lists in `build/diff/`. Differences that are only another
address, another register or another order of the same steps are left out here. Addresses
are those of `us` unless a release is named.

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
- **Online library** (overlay 0): version 1.0.10250 of January 2007, with changes everywhere.
