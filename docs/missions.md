# Missions

How the 91 missions of the game run, read from the code of the `us` release. The
file itself is `mission.mr` in `Scene/Menu.carc`; where the missions stand in the
menu is in [files.md](files.md), the objects are in
[map-objects.md](map-objects.md). To list them:
`python3 tools/survey.py missions ROM`

## The record

44 bytes. `NextRace_SetMission` (`02044380`) copies them into the settings of the
next race, from offset 0x28 on.

| At | Type | Field |
|---:|---|---|
| 0 | u16 | time limit in frames, 1/60 second |
| 2 | u16 | par time in frames, for the rank |
| 4 | s16 | points for the rank for each 1000 frames under the par time |
| 6 | u8 | number of the mission |
| 7 | u8 | type of the goal |
| 8 | u8 | course |
| 9 | u8 | engine class: 0 is 50cc, 1 is 100cc, 2 is 150cc; mission 46 has 3 |
| 10 | u8 x2 | character and kart of the player |
| 12 | u8 | message in `mission.bmg` |
| 14 | u8 | row of the camera distance table; 1 is further away, mission 24 only |
| 15 | u8 | goal, how many of something |
| 16 | s16 | frames between the success and the result, 0 to 120 |
| 20 | u16 x4 | numbers of the objects that count |
| 28 | u16 | flags |
| 30 | u8 x2 | character and kart of the opponent, 255 for none |
| 32 | text | name, `mrNN` |

Bytes 13 and 18 are 0 in every record. An opponent always drives as the strongest
computer driver.

| Flag | Effect | Missions |
|---|---|---|
| 0x01 | the kart can only go backwards | 14, 28, 47, 64, 69 |
| 0x02 | fails when the kart is hit | 16, 27, 28, 69 |
| 0x04 | fails when the kart touches a wall | none |
| 0x08 | fails when the kart falls off | 18, 22, 30, 32, 64 |
| 0x10 | mirrored course | 46 |
| 0x20 | camera in front of the kart | 14, 28, 47, 64, 69 |

No mission uses flag 0x04, but it works. Set in memory for mission 46 in the emulator, it ends
the mission at the first touch of a wall, with reason 3 and "MISSION FAILED!". Without
it the same drive goes on.

## Types of goal

| Type | What counts | When it is decided |
|---:|---|---|
| 0 | gates in their order, end areas | at once |
| 1 | coins | at once |
| 2 | nothing, finish the laps | at the finish line |
| 3 | objects hit or destroyed | at once |
| 4 | power slides | at the finish line |
| 5 | coins, the same code as type 1 | at once; no mission uses it |
| 6 | nothing, be first | at the finish line |
| 7 | hits on the boss | at once |

"At once" means that the mission ends when the count reaches the goal
(`Mission_AddCount`, `ov1 02181a80`). A goal of 0 is taken as 1. For type 3 an
object counts if its number is among the four in the record; with none given, all
from 401 to 499 count. A mission of type 4 fails if the finish line is crossed
with too few slides, and one of type 6 if somebody else is first.

The count and the rest of the state are in a small object at `ov1 021a9b70`.
`Mission_Update` (`ov1 02181840`) runs each frame and adds one waiting coin every
eighth frame. A hit costs up to five coins; they lie on the road for a while.

## The end

`RaceMission_UpdateEnd` (`0203cd14`) looks for a reason to fail in each frame:

| Reason | Meaning |
|---:|---|
| 0 | success |
| 1 | time is up |
| 2 | the kart was hit or fell, flags 0x02 and 0x08 |
| 3 | the kart touched a wall, flag 0x04 |
| 4 | goal not reached at the finish line, too many objects in a counted area, or the last balloon lost against a boss |
| 6 | wrong end area |

The result comes after the time in the record, or after 60 frames for a failure.

The rank is worked out from points (`RaceGrade_Compute`, `020408f0`). They are the
frames left of the par time, times the third number of the record, divided by
1000. Taken off are 5 for each time an item hits the kart, 5 for each hard bump
into a wall, 10 for each hit by an enemy or another object of the course and 20 for
each fall.

| Points | Rank |
|---:|---|
| 100 and more | three stars |
| 90 | two stars |
| 70 | one star |
| 50 | A |
| 0 | B |
| less | C |

The target of three stars is therefore 1000 frames under the par time for most missions,
whose third number is 100.

## Opening the levels

The boss of a level can be chosen when its eight other missions are done
(`MissionStagePage_CheckAllCleared`, `ov1 021a0e14`). A level opens when all nine of the one
before are done; for level 7 all 54 missions of the levels 1 to 6 also need one star or more
(`MissionLevelPage_CountOpenLevels`, `ov1 0219f384`).

## Bosses

Every boss is a set of map objects with one shared library (`Boss_...`, from
`ov1 02185ee4` to `02188f58`) and its own functions. The numbers of a boss, such as
hits, sizes, speeds and times, are in a `.prm` file in its archive. A state has a
function to enter it and mostly one that runs each frame; a priority decides
whether another state may interrupt it (`Boss_CanEnter`). Whether the player has
won is kept by the same code that runs battles.

| Mission | Course | Object | Boss | Goal |
|---:|---|---:|---|---|
| 9 | `mr_stage1` | 501 | Big Bully | 1 fall |
| 10 | `mr_stage1` | 502 | Chief Chilly | 3 falls |
| 17 | `mr_stage2` | 504 | Big Bob-omb | 3 hits |
| 50 | `mr_stage2` | 507, 512 | Eyerok | 3 hits |
| 51 | `mr_stage3` | 509 | King Boo | 50 coins |
| 21 | `old_baby_gc` | 503 | Goomboss | win the race |
| 49 | `old_kinoko_gc` | 508, 510 | Wiggler | win the race |

### Big Bully and Chief Chilly

The same code (`BossDonketu_`). It walks around, and charges when a player is
near. After a charge it slows down and turns. Karts and boss push each other; a
kart that is boosting pushes much further. Each fall off the platform is a hit.
Unless it was the last one, the boss swims back and jumps up again.
Chief Chilly also has a spin, which it uses after the second fall against a kart that
comes at it under a mushroom. The words from `+138` on in the `.prm` file control it; `+148` is
the number of falls. For Big Bully they are all 0, so it never spins.

### Big Bob-omb

Walks along a route, spitting out bombs and an item box on the way. Now and then
it walks up to the player instead and throws a bomb. If an item lies near, it
goes there, picks it up and throws it. Any item that hits it, bombs above all,
counts, and makes it lose what it holds. After two hits it also takes a run and
jumps, hangs in the air dropping three bombs and a box, and comes down hard; a
kart below is flattened.

### Eyerok

Two hands, led by an invisible object (512). They circle around the player, one of
them opens and shows its eye, the other attacks: it stamps, drops from above, or
sweeps sideways over the ground. Only an item that comes from the front into the
open eye counts; from anywhere else it is ignored. After a hit both hands are
thrown back and lie still for a while. After the second hit they stamp five times
in a row and hop about by turns.

### King Boo

It is not hit at all. The player has to collect coins while the boss, unseen,
comes closer from behind and takes ten of them at a time. As long as it holds the
coins they circle around it and it flees along a route. Each time it vanishes and
comes back with them it is slower, in three steps (3.7, 3.0, 2.0). It turns solid when the player
comes near and looks at it. Driving into it then gives the ten coins back. A timer
that grows with each coin decides when it hides the coins, shows them, or attacks.

### Goomboss

A race. The boss follows the route of the course, and what it does depends on the
first setting of the route points: from 200 on it grows by one level, from 100 on
it takes a run and jumps, and a number below that is the number of goombas it
throws at the player. In one throw out of three, an item takes the place of one of them. A
Goomboss that has grown once walks faster (9.5 instead of 8.5), and one that has grown
twice slower (6.0). It pushes karts equally far at every size. It cannot be beaten by
hits.

### Wiggler

A race as well. It is a chain of parts: 508 is the head, and each of four 510
follows the part before it. Its speed comes from the second setting of the route
points. Two factors in the `.prm` file lower it for a player who has lost balloons:
by 4 percent with two left, by 10 percent with one. The map of every boss mission has
object 105 with three balloons and no spare ones; a hit or a fall takes one, and the
last one ends the mission with reason 4. At points whose first
setting is 1 or more its mood moves on: calm, steaming, angry, calm again, one
part after the other. It turns its head to a kart close beside it and is slower for
that moment. It cannot be beaten by hits either.

## Missions that are not in the menu

None of these has a map in the final game, but the records are complete, so the
goals are known.

Their records can be put in place of another mission in memory. In the emulator the game then
crashes while loading, with black screens, because `CourseMap_Load` does not notice
that the map is missing (tried with 5 and 18). If the ordinary map of the course is loaded
instead, the mission starts: 5 shows "00/50" and counts down from 60 seconds, but there
are no coins on the course; 46 is mirrored.

| Mission | Course | Goal | Limit |
|---:|---|---|---:|
| 1 | `old_yoshi_gc` | reach one gate or area | 25 s |
| 5 | `old_mario_sfc` | 50 coins | 60 s |
| 16 | `garden_course` | 30 coins, without being hit | 55 s |
| 18 | `rainbow_course` | finish, without a fall | 60 s |
| 19 | `cross_course` | 5 moving item boxes | 60 s |
| 22 | `old_noko_sfc` | 20 coins, without a fall | 60 s |
| 23 | `mario_course` | 10 Goombas | 60 s |
| 24 | `mr_stage1` | boss, goal 0, 100cc, far camera | 300 s |
| 30 | `old_hyudoro_64` | finish, without a fall | 70 s |
| 31 | `old_peach_agb` | 8 power slides | 40 s |
| 32 | `town_course` | 15 coins, without a fall | 15 s |
| 36 | `beach_course` | 5 crabs | 55 s |
| 42 | `old_luigi_agb` | 10 gates | 60 s |
| 45 | `cross_course` | finish | 90 s |
| 46 | `old_mario_sfc` | finish, mirrored | 60 s |
| 52 | `mr_stage4` | type 1 with a goal of 1 and no object number | 300 s |
| 56 | `old_choco_64` | 8 moving item boxes | 60 s |
| 57 | `bank_course` | 10 gates | 50 s |
| 58 | `koopa_course` | 15 item boxes | 60 s |
| 59 | `old_kinoko_gc` | 12 coins | 60 s |
| 63 | `stadium_course` | 10 item boxes | 70 s |
| 65 | `mario_course` | 10 power slides | 65 s |
| 67 | `snow_course` | hit 4 falling rocks | 80 s |
| 68 | `mansion_course` | race against one opponent | 120 s |
| 71 | `airship_course` | 20 wooden boxes | 70 s |
| 73 | `clock_course` | 10 moving item boxes | 60 s |
| 74 | `old_frappe_64` | 15 snowmen | 60 s |
| 87 | `town_course` | 10 item boxes | 120 s |

Mission 52 would have been a boss on `mr_stage4`. No map names it, but the archive
still holds a map for mission 49 with the Wiggler. In the same way
`mini_block_course` holds a map for mission 10 with a single Big Bully, although
that mission runs on `mr_stage1`.

Both were tried in the emulator by changing the course in the record. The map on `mr_stage4`
still works: a race of three laps against the Wiggler, on a stage that looks like
`old_kinoko_gc`, with a lower map of lava that does not fit. The one on
`mini_block_course` crashes while loading, but not because of the map: `0206331C` asks for
`course_model.nsbtx`, and this course has its textures inside the model instead. When
the loader is given the model in place of the missing file, the mission runs: one Big
Bully, a counter "0/3" and 5 minutes, above the lower map of another course.
