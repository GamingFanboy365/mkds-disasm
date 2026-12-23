# The race

How the driving part of the game works: karts, items, computer drivers, laps,
battles, the lower screen and the sound that goes with them. Addresses are for the
`us` release, names are those of `annotations/us/race.txt`; the layouts of the big
structures are in `annotations/notes/race.txt`, so `python3 tools/look.py us NAME`
shows both. Features that are switched off are in `unused-code.md`.

Numbers with a fraction have 12 bits after the point (0x1000 is 1.0). The game runs
at 60 frames per second, and times below are frames.

## Overview

| address | names | what |
|---|---|---|
| `01FFB130` | `Kart_` | movement of a kart, in fast memory; most of the rest is between `020641D4` and `02072E00` |
| `0203B2C0` | `RaceState_`, `Race_`, `RaceMission_` | laps, ranks, clock, finish |
| `02061830` | `RaceMain_` | sets up, updates and draws a race |
| `0207BECC` | `KartAi_` | computer drivers |
| `0208AE60` | `KartParam_` | parameter tables of karts and characters |
| `020797D8` | `KartModels_` | models and palettes of the drivers |
| `020A0DBC` | `Battle_` | rules of the battles, also used by missions with a boss |
| `020B03BC` | `RaceHud_`, `Hud`..., `RaceMap_`, `MapIcon` | both screens' displays, map |
| `0208C4E8` | `KartSparks_`, `Blast_`, ... | effects, see below |
| `020E7460` | `Lakitu_` | lap board, wrong way, rescue |
| `020ED2F8` | `Item`..., `Shell_`, `RedShell_`, ... | items |
| `02105504` | `RaceSound_`, `RaceMusic_`, `KartSound_`, `Emitter_` | sound of the race |

What to play is in `g_raceSettings` (`021759A0`), what has happened so far in
`g_raceState` (`021755FC`). `g_karts` (`0217ACF8`) has the karts, 0x5A8 bytes each,
and `g_driverItems` (`027E00C8`) what each driver carries.

## Karts

`KartParam_Load` reads `kartphysicalparam.bin` and `charphysicalparam.bin`. A kart
has 50 rows to choose from: 37 for the karts and 13 for the characters in a battle,
where the row is the character number + 0x25. Each driver gets a copy that is
changed by the engine class:

| class | top speed | turning while drifting |
|---|---|---|
| 0 (50cc) | x 0.7 | 0x28 less |
| 1 (100cc) | x 0.85 | 0x14 less |
| 2 (150cc) | unchanged | unchanged |

A row of the kart table has 0x98 bytes:

| offset | content |
|---|---|
| `+00` | size of the kart |
| `+0E` | length of a mini-turbo |
| `+10` | top speed |
| `+14`, `+20` | acceleration in three steps, normally and while drifting |
| `+2C` | slowing down |
| `+30`, `+32`, `+34` | turning, turning while drifting, way back from a drift |
| `+38` | speed on each of 12 kinds of ground |
| `+68` | turning on each of 12 kinds of ground; divided by the value of the character |

**Boosts** (`Kart_StartBoost`, `0206D020`). There are four kinds: mushroom or dash
panel, mini-turbo, start, and return after a fall. A panel gives 60 frames, a
mushroom 90.

**Mini-turbo** (`Kart_ChargeMiniTurbo`, `020681F0`). While drifting, pressing left
and right in turn moves a counter up, at most once every 10 frames. Step 2 brings
the first sparks and a sound, step 3 the second sparks: the mini-turbo is ready. It
lasts for the time in the kart's row.

**Start.** The accelerator fills a charge before the lights go out. Above 0xD9A it
gives a boost, longer in five steps; above 0xF34 the engine stalls for 120.

**Slipstream** (`Kart_StartSlipstream`, `02069068`). 15 frames close behind another
kart give 180 of extra speed.

**Ground.** `kart_surface_table` (`02154D8C`) has a row for each of the 22 surface
types: a function to run and the dust to show. Types 2, 3 and 5 are off-road. 7 and
18 are dash panels, 12 is a jump ramp and 15 the start of a cannon.

**Damage.** The state is at `+180` of the kart, and `kart_damage_update_table`
(`021655C4`) has a function per state: spinning, rolling, tumbling, being thrown up.
Lightning makes all others small, for 510 frames in first place down to 90 in eighth
(`02154A54`).

**Falling.** After 85 frames of falling Lakitu is called, and after 120 the kart is
put at its return point.

## Items

| number | item | number | item |
|---|---|---|---|
| 0 | green shell | 9 | three green shells |
| 1 | red shell | 10 | three bananas |
| 2 | banana | 11 | three red shells |
| 3 | fake box | 12 | star |
| 4 | mushroom | 13 | golden mushroom |
| 5 | three mushrooms | 14 | Bullet Bill |
| 6 | Bob-omb | 15 | Blooper |
| 7 | spiny shell | 16 | Boo |
| 8 | lightning | 17 | box dropped by a driver who is out |

A driver has a roulette, a slot for the item won, and up to three objects held
behind or around the kart. `g_itemKinds` has a row per item: whether it may appear,
whether it may appear online, how it is held and what using it does. Three shells
and three bananas are not allowed online.

An object on the course belongs to one of 14 classes (`g_itemClasses`, `0217BC14`).
Their order is not that of the items: 0 green shell, 1 red shell, 2 banana,
3 mushroom, 4 star, 5 spiny shell, 6 lightning, 7 fake box, 8 dropped box, 9 Bob-omb,
10 Blooper, 11 Boo, 12 golden mushroom, 13 Bullet Bill.
A class is a list of functions, for example update, draw, hit a kart, break, send to
others, and a pool of objects of fixed size.

**Which item** (`ItemOdds_Roll`, `020F8A04`). `ItemSlotList.dat` gives odds per
place and item; there is one table for people, one for computers and one for
missions. Some items are left out before the draw:

* those with no free object, or when the objects on the course weigh more than 40
  together
* a Blooper that comes too soon after the last (900 or 1200 frames), and a spiny
  shell or lightning (1800 or 2100)

The odds of items 9 and up also depend on the item value of the kart: unchanged for
0, a quarter for 1, otherwise three times as high. The same value sets the mushrooms
in time trials: 2, 1 or 3.

**Shells.** A red shell goes straight, looks for the item route of the course,
follows it, and chases a kart once it is near (`red_shell_state_table`, `0216C628`).
A spiny shell joins the route of the leader, chases, circles, rises, dives and
explodes (`0216C694`).

**Online and local races.** Each console decides what happens to its own items and
sends events to the others (`ItemNet_`, `020FE450` to `020FEC30`): 0 used or
dropped, 1 made, 2 gone, 3 new target. An event that does not fit into the next
packet waits in a list, and a received one waits until its frame has come. Karts of
other consoles are drawn from the last known position, speed and angle, and go on by
themselves for up to 25 frames if nothing arrives.

## Computer drivers

Computers steer along the drivers' route of the course map. Their set of functions
depends on the kind of race (`KartAi_SetHandlers`, `0208C284`): race, battle,
mission or award scene, credits. `kartAIparam.bin` has a row per course and level.
The level is the engine class in a Grand Prix and the chosen strength in the other
modes.

**The way.** A computer keeps a route position (`RoutePos_`, `0207FD28` to
`02080E2C`): the next point, the previous one and the direction between them. A
point is passed when the kart is beyond it or within its width. Where the route
forks, the next point is drawn at random (`RoutePos_NextRandom`, `02080B1C`); in the
credits it follows from the number of the kart. The kart does not aim at the point
itself but at a place beside it, with an offset that wanders
(`KartAi_AimBesidePoint`, `0207F668`). With ink on them, computers weave
(`KartAi_Steer`, `01FFD224`).

**Drifts** are written in the route. A setting of the point (1 to 4) starts a drift
to the left or right, with or without a mini-turbo, if the kart is fast enough and a
draw allows it; 5 ends the drift (`KartAi_UpdateDrift`, `0207F05C`).

**Stuck.** A kart that is slow and at a wall for 20 frames counts as stuck
(`KartAi_CheckStuck`, `0207E668`). After 120 frames it goes back to the previous
point, after 180 more it looks for an area of type 4, which names a point to go to,
and after another 180 it is put back on the course.

**Speed and catching up.** Every 8 frames `KartAi_UpdateSpeed` (`0207DE84`) sets a
new speed. Each computer has a place it should hold, dealt out before the start: in
a Grand Prix the strongest rivals get the first two, depending on the gap in points
(`KartAi_ReadSeriesGap`, `02085BEC`), the others are drawn. `KartAi_CatchUpSpeed`
(`0207D9F0`) then does this:

* ahead of its place: x 0.9
* too far ahead of the next computer, or too close to others: x 0.97
* too far behind the first computer: extra speed that grows with the distance
* otherwise x 1.05, up to the top speed, or x 0.98 when just behind the computer
  ahead

The gap that is allowed grows with the leader's progress through the race: a tenth
of the full gap at the start, all of it after 30 percent. Computers go by the people
in the race; only when no person is left against them do they go by each other.

**Items.** When an item is ready, one rule says whether to hold it behind the kart
(`KartAi_ChooseDragRule`, `0207BECC`) and one how to use it (`KartAi_ChooseUseRule`,
`0207C144`). Each level has a table with a function and a waiting time per item.
Shells, bananas, fake boxes and Bob-ombs can be held; a held item is used after a
while or when the next one arrives.

* Mushrooms are used only when the kart points at its aim: within 20 degrees in a
  race and 10 in a battle.
* The leader throws backwards and the last ones forwards; in between it depends on
  the item (`KartAi_UseItemByRank`, `0207CD74`).
* Only the highest level looks for a rival to throw at (`KartAi_UseItemAtRival`,
  `0207D194`; `KartAi_FindRival`, `0207F2E4`).
* The game presses the buttons of a pad for them (`Pads_PressForComputer`,
  `0204360C`), so the item code does not know who plays.

**Battles.** A computer looks at one other kart every 8 frames and takes it as
target when it is near and at about the same height; the lowest level has no target.
At forks it takes the branch towards the target or a shine, and away from a target
with a star. After each hit it draws how many balloons it wants to have, 0 to 3, and
blows them up when there is time (`KartAi_CheckRefillBalloon`, `02088D34`).

## Effects

Particle effects belong to small objects with a block per driver, most of them made
by a `..._Create` and moved by a `..._Update` function.

* **Dust, splashes, landing** (`KartEffects_`, `g_kartEffects`, `0217AE64`). The
  surface gives a kind of dust from 0 to 8, and each kind has a function that sets
  up both wheels. The local driver gets a richer version than the others.
* **Drift sparks** (`KartSparks_`, `g_kartSparks`, `0217B058`). Two layers for the
  local driver, one for the rest. The first charge of the mini-turbo shows a burst
  for 8 frames, the full charge one for 10.
* **Blasts** (`Blast_`, `g_blasts`, `0217B060`). One pool for five kinds
  (`blast_kind_table`, `0216618C`): Bob-omb, spiny shell, a kart falling into water,
  wave, splash.
* **Weather** (`CourseWeather_Create`, `02082AEC`). Falling particles follow the
  camera on `old_frappe_64` and `old_luigi_agb`, leans with the speed and fades when
  the race is over.
* **Lightning** (`LightningEffect_`) puts one bolt at each kart in turn. Boost
  flames, slipstream, star and the jet of the Bullet Bill are separate objects.
* **Trails** (`g_trails`, `0217B06C`) of the spiny shell and of the tyres in the
  award scene.
* **Signs** (`RaceSigns_`, `g_raceSigns`, `0217B014`): start, goal, win and the like
  are models, placed as if they were flat.
* **Name plates** (`NamePlates_`, `g_namePlates`, `0217AEB0`) with emblem and name,
  sorted by distance from the camera.

## Laps, places and finish

Each driver has a checkpoint and a key checkpoint. A lap counts when all key
checkpoints were passed in order (`Race_EnterCheckpoint`, `0203E370`, and
`Race_CountLap`, `0203E550`). The place comes from the progress: laps, plus the way
between two checkpoints (`Race_UpdateDriverProgress`, `0203DF74`;
`Race_UpdateRanks`, `0203D9D4`).

## Battles

`g_battle` (`0217B1DC`) has a score per driver. In a balloon battle it is the number
of balloons, with the spare ones counted apart; in a shine battle the number of
shines. A bump with a mushroom steals (`Battle_HandleMushroomBump`, `020A1EE4`). If
both karts use one, they exchange a balloon each.

In a shine battle a countdown removes the drivers with the fewest shines, all of
those who are level at a time (`Battle_KnockOutLowest`, `020A1520`), except when
everybody has the same number. The battle ends when only one team is left.

A driver who is out can still drop boxes on the course, every 600 frames.

## Random numbers

The game's generator keeps 64 bits: multiply by 0x5D588B656C078965, add 0x269EC3,
take the upper 32 bits. A number below n is those 32 bits times n, upper word. There
are several, each with a state of its own. Three belong to the race and get their
start values in `RaceState_Init` (`020401AC`):

| `g_raceState` | use | start value |
|---|---|---|
| `+47C` | what must be equal on all consoles: items, objects | see below |
| `+498` | things that only matter here | clock of the console |
| `+4B0` | fixed series | always 0xA094A2F |

The first one starts from the clock in a normal race. With wireless the parent sends
it. In these cases it is a constant, so the race goes the same way every time:

| race | start value |
|---|---|
| time trial | 0x34A8F71 |
| mission | 0x158B76F |
| over the internet | 0x5B12F73 |
| scene kind 5 (award) | 0xC240793 |
| scene kind 6 (credits) | 0x71ABC95 |

The replay of a time trial takes it from the settings.

The sound program on the ARM7 has its own (`SND_Random`, `037FBF70`): 32 bits, times
0x19660D plus 0x3C6EF35F, upper 16 bits. It always starts at 0x12345678 and also
takes a step each time the sound thread runs (`SND_ThreadMain`, `037FC1C8`).

**The jingle at power-on.** Sequence 75 is the first that is played, about 83 frames
after the start in the emulator. It draws two numbers from 0 to 100 with that
generator. One picks between two versions of the first part, the other between two
of the second. In both, 20 or less gives the rarer version, a chance of 21 in 101.
So 4 combinations exist, and because the start value is fixed, the choice only
depends on how many steps the generator took before.

## R.O.B.'s colours

The model files of all releases are the same, but R.O.B. (character 11) has other
colours in Japan. When a driver is loaded, `KartModel_ApplyRegionColours`
(`020792C8`) replaces the palettes of the character and of two of his karts (34 and
35), unless the driver's region is 0. The region is a constant in the program
(`System_ReadOwnerInfo`, `0204AD44`):

| `jp` | `us` | `eu` | `kr` |
|---|---|---|---|
| 0 | 1 | 2 | 4 |

So only `jp` shows the colours that are in the file. The region travels with the
driver, so in a race over the network each R.O.B. keeps the colours of his owner's
card.

## Shy Guys

A group that joins by download play drives as Shy Guys. Each gets a colour of its
own from `HH_color.NCLR` (`KartModels_ApplyShyGuyColours`, `0207800C`). He also works in
a normal race when he is written into the settings, see `unused-code.md`.

## Ghosts

Not positions but buttons are stored: pairs of a button state and the number of
frames it lasted (`GhostRecorder_AddFrame`, `0204A798`). Playing back feeds them to
the kart in place of a pad (`GhostRecorder_ReadFrame`, `0204A664`). This works
because a time trial always starts the random numbers at the same value. The format
is in `save-data.md`.

## Lower screen

What is shown is at `+828` of `g_raceHud` (`0217B330`):

| value | view |
|---|---|
| 0 | list of drivers and the whole course |
| 1 | map close to the kart, turning with it |
| 2 | map moved with the direction buttons, only in replays of time trials |
| 3 | map from above that follows the kart |
| 4 | map at the end of a race |
| 5, 6 | results, results of a time trial |

The map shows objects, not only karts. `map_icon_kinds` (`021691E4`) has 47 rows
with four functions each, and a row is used if the course has its object. In time
trials Select shows the path driven so far (`MapTrail_Update`, `020C43C4`).

## Sound of the karts

The engine has a number of revs that moves in steps towards a target, which depends
on the accelerator and the speed (`KartSound_UpdateEngineRevs`, `02024A88`); the
revs give the pitch. Sounds of other karts start later the further away they are
(`SoundDelay_Add`, `0210DDF4`). The music gets quieter next to a Boo and faster in
the last lap. Some objects move to the music: `MusicCue_` (`0210F744`) counts the
frames since the sequence last changed one of its variables. Tables of the sounds
are described in `sound.md`.

## Lakitu

`lakitu_state_table` (`0216C31C`) has seven states, two functions each: away, wrong
way, lap board, start signal, rescue, flying away and coming. The sign for the wrong
way comes after the kart has faced backwards for 60 frames, and he moves around
walls and objects (`Lakitu_AvoidObstacles`, `020E8AC8`).
