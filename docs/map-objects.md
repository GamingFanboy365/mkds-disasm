# Map objects

What the program does with the objects of a course map, and with the other
sections of the map while a race runs. The file layout is in
[formats-data.md](formats-data.md), numbers that are never used in
[unused-files.md](unused-files.md). All addresses are of the `us` release; an
address marked `ov1` lies in overlay 1, which holds the code that only missions
need. Structure offsets are in `annotations/notes/mapobj.txt`.

`python3 tools/survey.py objects ROM` lists the numbers that the maps use.

## From number to code

The table at `0216b268` has 124 used rows of three words: object number,
definition, and an argument for the init function. `MapObj_InitAll` (`020d2e6c`)
goes through the `OBJI` section of the map and calls `MapObj_Create`
(`020d34e4`) for each object whose number has a row. A number without a row is
skipped without an error, and so is one whose definition lies in an overlay that
is not loaded. That is why a mission map can hold coins and bosses that do
nothing in a normal race.

A definition (52 bytes) says how large an instance is, which function sets it
up, and gives five getters: one for the hit rules, up to three for the ways to
draw, one for the logic. Each getter makes a copy of a template the first time
the type is met. All instances of a type then share it. Several numbers may
share getters: car, truck and bus differ only in their hit rules and argument.

Two styles of code are found side by side. Objects of the new courses carry
their templates as data; objects of the retro courses, the shines and the bosses
build them in code from a few function pointers. The names follow one pattern
for both:

| Name | Called |
|---|---|
| `Obj..._Init` | once per instance |
| `Obj..._InitLogic` | once per type, after all instances exist |
| `Obj..._Update`, `_BeginUpdate` | every frame, per instance and per type |
| `Obj..._Load` | once per type, loads the models |
| `Obj..._BeginDraw`, `_Draw` | per view, per type and per instance |
| `Obj..._HitKart`, `_HitItem` | when a kart or an item touches it |
| `Obj..._TestHit` | own shape test, for types that are no sphere, cylinder or box |

### Hits

A row of `grpconf.tbl` gives an object its size: number, near-only switch,
radius for the view test, greatest distance at which it is drawn, shape, and
three sizes. A type may bring its own shape instead.

What a hit does is not in the object's code but in four tables, indexed by
object number and by the state of the kart or the class of the item (14 classes,
listed in [race.md](race.md)): what the kart does when it meets the object
(`0216b94c`), what the object does then (`0216b9ac`), what an item does
(`0216ba0c`) and what the object does to it (`0216bb5c`). The hit functions
receive the two results and may change them.

### Hiding

The last of the eight settings is the same for every object. Its last four
decimal digits name up to four groups, each from 1 to 7. While the local kart is
inside an area of type 3, the group that the area names is hidden; this takes
parts of a course out of the picture that cannot be seen from there. Bit 0 of the word after
the settings decides whether the object exists in time trials.

A value of 10000 or more puts the object to sleep around the start: from 115 frames
before the start signal (`MapObj_DisableTimed`, `020d3b74`) until 360 frames after it
(`MapObj_EnableTimed`, `020d3b10`) it is drawn but neither updated nor hit. In a time
trial on `old_frappe_64` in the emulator the 17 snowmen slept from frame -114 to 360.

## Objects

`s1` to `s7` are the settings in the order of the file, `r` is the route.
*Placed* counts the objects of the course maps and of the mission maps. The last
column is the update function, or the init function if there is none.

| Number | What it is | Settings | Placed | Definition | Code |
|---:|---|---|---:|---|---|
| 1 | water, `beach` models | s1 not read | 3 + 2 | 021580a4 | 020da384 |
| 2 | centre of a pull: on the matching ground of `bank_course` karts are dragged towards it; invisible | s1 number that the ground refers to, s2 to s4 strongest pull in 50cc, 100cc and 150cc | 3 + 6 | 02159314 | 020e72cc |
| 3 | water, `yoshi` models | - | 1 + 2 | 021580a4 | 020da384 |
| 5 | water level: a height without a surface of its own | not read by its own code | 9 + 13 | 021580d8 | 020d98a4 |
| 6 | water, `town` models | - | 1 + 1 | 021580a4 | 020da384 |
| 8 | fixed course sounds: one per course, acts on courses 20, 22 and 25 and removes itself elsewhere | - | 40 + 33 | 02167940 | 020a826c |
| 9 | water, `hyudoro` models | - | 1 + 1 | 021580a4 | 020da384 |
| 10 | ambient sound that fades with the distance to the local kart | s1 set but not read | 4 + 4 | 02167690 | 020a0318 |
| 11 | invisible solid box, sized by the scale; missions only | - | 0 + 92 | 0215a034 | 020ff97c |
| 12 | water, `mini_stage3` models | - | 1 + 1 | 021580a4 | 020da384 |
| 13 | puddle | - | 14 + 14 | 02167428 | - |
| 14 | water level, second kind | - | 2 + 4 | 021580d8 | 020d98a4 |
| 15 | water level, third kind | - | 1 + 1 | 021580d8 | 020d98a4 |
| 16 | background particles of the mission stages | s1 which set: 0, 1 (none), 2 | 0 + 5 | ov1 021a9664 | ov1 021a2028 |
| 101 | item box | s2 item set for players, s3 item set for computer drivers, s4 shadow: 0 laid on the ground, 1 a flat one, 2 none, s6 = 1: gone for good once taken, s7 handed to the item roulette; s5 not read | 639 + 213 | 02158570 | 020debec |
| 102 | invisible solid object of the size in `grpconf.tbl`, with a chosen hit sound | s1 kind of sound: 16, 17, 18 (gate post, made by code), others through a table | 21 + 23 | 02167618 | 0209fc78 |
| 103 | wooden box | s1 item set (0 = never an item), s2 chance in percent that breaking it drops an item, not in online play (game mode 5); s3 = 1: does not come back (otherwise after 900 frames) | 9 + 92 | 021594a0 | 020ec1ec |
| 104 | mission coin | r route to follow, s1 speed in percent, s2 distance in units at which it appears (0 = there from the start), s3 = 1: once lost it goes to the pool of loose coins, otherwise back to its place | 0 + 300 | ov1 021a785c | ov1 02181c1c |
| 105 | balloon battle manager, invisible | s1 balloons on each kart at the start, s2 spare balloons, s3 balloon colour (0 = by team) | 7 + 7 | 02156760 | 020a3fa8 |
| 106 | shine | - | never | 02167898 | 020a5958 |
| 107 | place of a shine; the first one runs the game mode | s1 = 1: shine there at the start | 60 + 0 | 021567b0 | 020a6d8c |
| 108 | battle balloon | - | never | 02167844 | 020a3154 |
| 109 | no code; missions only | s1 2, 3 or 7, s6 0 or 1 | 0 + 103 | - | - |
| 110 | mission gate; makes its two posts from 102 | s1 order number, opens when the count has reached s1 - 1 | 0 + 90 | ov1 021a79c4 | ov1 02185b98 |
| 111 | item box without a life of its own: the box shown for a fake item box and for one dropped by a driver who is out; made by `CarriedBox_CreateAll` (`02105214`) for every race | - | never | 0215a64c | 02105464 |
| 112 | balloon above the head of a kart that holds shines | - | never | 02167de0 | 020ac6a8 |
| 201 | moving item box | r route, s1 speed in percent, s2 to s4, s6, s7 as 101, s5 start point | 34 + 52 | 021586a0 | 020df48c |
| 202 | moving block of `koopa_block` | r route, s1 speed in percent | 7 + 4 | 02158820 | 020e01f0 |
| 203 | cog wheel (black; white if s6 is not 0) | rotator, see below; s6 colour | 5 + 8 | 02158dcc | 020e44e4 |
| 204 | drawbridge | s1 highest angle in degrees, s2 frames of one swing, s3 and s4 waiting times; in online play (game mode 5) it does not move and stands at the angle s5 | 3 + 4 | 02158c8c | 020e3bc0 |
| 205 | hand of a clock | s1 speed, s2 run time, s3 slow-down time, s4 rest time, s5 = 1: other direction | 3 + 6 | 021590b4 | 020e595c |
| 206 | turning drum, `test_cylinder` | rotator, see below | 3 + 4 | 02158e00 | 020e44e4 |
| 207 | pendulum | s1 length of a swing (2.4 frames per unit), s2 width in percent of 24 degrees | 1 + 4 | 02159248 | 020e61a8 |
| 208 | turning room, `rotary_room` | rotator, see below | 1 + 2 | 02158e34 | 020e44e4 |
| 209 | turning bridge, `rotary_bridge` | rotator, see below | 1 + 2 | 02158e68 | 020e44e4 |
| 210 | turning drum, `dram` | s1 and s5 the highest and lowest speed in percent; at each start the drums share these and their mean in random order; s2 run time, s3 slow-down time, s4 rest time | 9 + 6 | 0215a0cc | 020ffdc4 |
| 303 | pipe | - | 24 + 24 | 021584a0 | 020de4d4 |
| 308 | cow | s1 first picture of the animation | 6 + 6 | 021665c4 | - |
| 313 | no code; one in `old_yoshi_gc`. In `demo_us` the number was a hedge, plain scenery (`GrassMario`) | has a route and s1 = 100, as a moving object would | 1 + 0 | - | - |
| 315 | ghost | - | never | 021667c0 | 02094768 |
| 316 | large jumping fish, `bakubaku` | r is set but not read | 1 + 1 | 02166848 | 02095544 |
| 317 | place where ghosts come from, invisible | s1 radius in units, s2 number of ghosts | 4 + 3 | 02166814 | 02094e8c |
| 320 | chandelier | - | 6 + 6 | 02167568 | 0209f338 |
| 324 | no code; in `donkey_course` and `luigi_course`. In `demo_us` a fixed pin of a pinball table (`pin1`) that karts bounce off | - | 56 + 0 | - | - |
| 337 | picture on a wall that changes, first model | - | 8 + 8 | 021674a0 | 0209ec80 |
| 338 | picture on a wall that changes, second model | - | 4 + 4 | 0216746c | 0209ec80 |
| 340 | turning star | - | 3 + 3 | 02167514 | 0209f178 |
| 343 | spectator of the town | s1 how many frames after each change in the music it calls out (0 = silent) | 11 + 22 | 021675c4 | 0209f6d8 |
| 344 | airship in the sky | r route, s1 speed in percent, s2 = 1: comes up to its route once a driver is in the second lap (0 = flies from the start) | 2 + 2 | 0216764c | 0209fdb4 |
| 345 | stop sign of the missions | - | 0 + 263 | ov1 021a7e90 | ov1 02192df0 |
| 401 | Goomba | r route, s1 speed, s2 = 1: does not come back after it was hit (otherwise after 300 frames), s3 = 1: drops no item, s4 start point | 4 + 40 | 0215810c | 020daf20 |
| 402 | falling rock | r route, s1 frames between two falls, s2 speed in percent, s3 bounce in percent, s4 growth per second and s5 greatest growth, in thousandths of the size, s6 frames before the first fall | 4 + 24 | 02156970 | 020d5fb4 |
| 403 | Thwomp | r route, s1 = 1: the slow kind with a running sound, s2 route point it starts from | 8 + 24 | 02158204 | 020db760 |
| 405 | bus | r route, s1 speed in percent, s2 start point, s3 colour, s4 = 1: turns the test round that hides vehicles by direction of view | 9 + 15 | 02158974 | 020e2630 |
| 406 | Chain Chomp on a post | s1 length of the chain, s2 distance at which it goes for a driver, both in units | 2 + 2 | 021582cc | 020dd27c |
| 407 | chain and post of 406 | - | never | 021583d8 | 020de214 |
| 408 | lava bubble | s1 wait between jumps, frames | 5 + 5 | 02158744 | 020dfa50 |
| 409 | Monty Mole | s1 period, s2 first delay, frames; s3 not read | 28 + 22 | 02158b80 | 020e35e4 |
| 410 | car | as 405; s3 picks one of the colours | 16 + 25 | 0215890c | 020e2630 |
| 411 | Cheep Cheep | s1 = 1: does not come back after it was hit (otherwise after 300 frames) | 14 + 9 | 02158fb0 | 020e4df8 |
| 412 | truck | as 405 | 9 + 14 | 02158940 | 020e2630 |
| 413 | snowman | s1 above 0: does not grow back once knocked over | 23 + 67 | 0216656c | 020912a0 |
| 414 | coffin, lets out ten bats | - | 1 + 1 | 02166610 | 020919e8 |
| 415 | bat | - | never | 02166664 | 020924d8 |
| 416 | place where eight bats come from | - | 1 + 1 | 021666b8 | 02092b5c |
| 417 | cannon that shoots, with twenty bullets | r route of the bullets | 1 + 0 | 0216677c | 02093cf4 |
| 418 | bullet of 417 | - | never | 02156474 | 02093910 |
| 419 | walking tree | r route, s1 speed in percent | 8 + 0 | 021668a0 | 02095a3c |
| 420 | flame jet | s1 on time, s2 off time, s3 delay, frames; all 0: always on; with a route: s4 speed in percent | 4 + 7 | 021666ec | 02093270 |
| 421 | walking Chain Chomp | r route, s1 speed, s2 = 1: keeps to the ground of the course, 0: to the height of its route | 4 + 8 | 02158300 | 020dd27c |
| 422 | plant in a pipe | - | 25 + 41 | 02159180 | 020e5bd4 |
| 423 | Rocky Wrench, in a hole with a lid | s1 wait before it comes out, in frames, each time changed at random by up to half a second | 6 + 21 | 021668f4 | 02095fec |
| 424 | round bumper | r may move it, at a fixed speed | 39 + 25 | 02167260 | 0209c220 |
| 425 | flipper of the pinball table | s1 side: 0 left, 1 right | 7 + 4 | 02166958 | 020975ec |
| 426 | large plant that spits fire | r route, s1 to s7 routes of the fire balls, -1 none | 2 + 4 | 021669bc | 020983c4 |
| 427 | fire ball of 426 | - | never | 02166a40 | 0209905c |
| 428 | crab | r route with speeds of its points; s1 set but not read | 8 + 30 | 021671f4 | 0209a7dc |
| 429 | sun that drops fire | r route, s1 delay used in time trial, s2 delay used in net play | 1 + 2 | 02167354 | 0209cf34 |
| 430 | fire dropped by 429 | - | never | 021673b0 | 0209d84c |
| 431 | fire bar ring | s1 number of balls, s2 radius, s3 speed, s4 number of arms less one | 4 + 6 | 021673e4 | 0209df84 |
| 432 | rolling iron ball | r route, s1 speed in percent, s2 delay before the first start, counted down by two per frame, s3 delay before it starts again (0 = only once), s4 frames from the start until it appears, s7 hide groups. Outside time trials and net play it starts by the lap of the first driver instead | 3 + 1 | 02167980 | 020a9268 |
| 433 | falling rock, second kind | as 402 | 3 + 7 | 021569a4 | 020d5fb4 |
| 434 | Pokey | r route, s1 speed in percent, s2 = 1: does not walk | 4 + 9 | 021678ec | 020a73b0 |
| 435 | iron ball that stands still | - | 4 + 0 | 021679b4 | 020a9e04 |
| 436 | cream bumper | may take a route | 3 + 3 | 02167294 | 0209c220 |
| 437 | berry bumper | may take a route | 3 + 3 | 021672c8 | 0209c220 |
| 438 | puff of smoke at random moments, missions | - | 0 + 8 | ov1 021a9698 | ov1 021a2264 |
| 501 | boss: Big Bully, `donketu` | - | 0 + 2 | ov1 021a78b8 | ov1 021832ac |
| 502 | boss: Chief Chilly, `icedonketu` | - | 0 + 1 | ov1 021a78ec | ov1 021832ac |
| 503 | boss: Goomboss, `kuriking` | - | 0 + 1 | ov1 021a7b34 | ov1 0218b3e4 |
| 504 | boss: Big Bob-omb, `bombking`; makes ten moving item boxes | - | 0 + 1 | ov1 021a7ab0 | ov1 0218a054 |
| 507 | boss: Eyerok, one hand, `iwante` | r route, s1 set but not read | 0 + 2 | ov1 021a7dc8 | ov1 0218fb04 |
| 508 | boss: Wiggler, `hanachan`; makes four of 510 | - | 0 + 2 | ov1 021a7be8 | ov1 0218cebc |
| 509 | boss: King Boo, `kingteresa` | - | 0 + 1 | ov1 021a7d3c | ov1 0218df00 |
| 510 | body part of 508 | - | never | ov1 021a7c1c | ov1 0218ce10 |
| 511 | place where a boss is put when the player has won, invisible | s1 set but not read | 0 + 9 | ov1 021a7a4c | - |
| 512 | invisible leader of the two hands 507 | - | 0 + 1 | ov1 021a7dfc | ov1 0218fc2c |
Rotators (203, 206, 208, 209) share their code and settings: s1 speed in
percent, s2 frames at full speed (0 = without end), s3 frames to speed up and to slow
down, s4 frames of rest, s5 = 1 starts the other way round. After each rest they turn
the other way.

### Scenery

Flat pictures that always face the camera. They have a round hit shape, a hit
sound, and no settings. Named after the model file.

| Number | Model | Placed | Definition |
|---:|---|---:|---|
| 301 | Beach Tree1 | 13 + 0 | 02166b78 |
| 302 | Beach Tree1 | 32 + 32 | 02166eec |
| 304 | Opa Tree1 | 17 + 17 | 02166eb8 |
| 305 | Olg Pipe1 | 2 + 2 | 02166c48 |
| 306 | Olg Mush1 | 10 + 10 | 02166c14 |
| 307 | Of6 Yoshi1 | 1 + 1 | 02166e1c |
| 309 | Ns Cannon1 | 4 + 8 | 02166cb0 |
| 310 | Mini Dokan | 4 + 4 | 02166c7c |
| 312 | Garden Tree1 | 10 + 20 | 02166d80 |
| 314 | Cross Tree1 | 66 + 44 | 02166ce4 |
| 318 | Bank Tree1 | 14 + 28 | 02166d18 |
| 319 | Garden Tree1 | 13 + 26 | 02166d4c |
| 321 | Town Tree1 | never | 02166db4 |
| 322 | Mario Tree3 | 17 + 34 | 02166e50 |
| 323 | Snow Tree1 | never | 02166e84 |
| 325 | Town Tree1 | 10 + 20 | 02166de8 |
| 326 | Snow Tree1 | 17 + 34 | 02166f20 |
| 327 | De Tree1 | never | 02166f54 |
| 328 | De Tree1 | 9 + 18 | 02166f88 |
| 329 | Bank Egg1 | 1 + 2 | 02166be0 |
| 331 | Kino House1 | 2 + 3 | 02167024 |
| 332 | Kino House2 | 8 + 12 | 02166a74 |
| 333 | Kino Mount1 | 4 + 6 | 02166aa8 |
| 334 | Kino Mount2 | 6 + 9 | 02166adc |
| 335 | Ola Tree1c | 22 + 22 | 02166fbc |
| 336 | Osa Tree1c | 22 + 22 | 02166ff0 |
| 339 | Om6 Tree1 | 22 + 22 | 02166b10 |
| 341 | Of6 Tree1 | 3 + 3 | 02166b44 |
| 342 | Of6 Tree1 | 19 + 19 | 02166bac |
Two numbers with the same model differ only in the row of `grpconf.tbl`.

### Never placed

- 4, 7, 311, 330, 505 and 506 have neither a row nor code. 404 has a row without
  a definition. Its bytes in the reaction tables are used, though: `ObjThwomp_HitKart`
  (`020db548`) asks for 404 instead of its own 403 when a Thwomp comes down on a kart,
  and the answer is to be squashed.
- 106, 108, 112, 315, 407, 415, 418, 427, 430 and 510 are made by other objects
  while the race loads, with `MapObj_CreateCopy` (`020d34d4`) or
  `MapObj_CreateMany` (`020ac588`).
- 111 is made by the program too: 3 of them in a race, 11 in a battle, 32 in a mission
  and 6 in net play, with `MapObj_CreateFromRecord`.
- 321, 323 and 327 have working code and are used by nothing. They are second versions of
  trees that other numbers show.

### Placed without code

109, 313 and 324 are in the maps but have no row in the table, so they do
nothing. 324 stands 56 times in `donkey_course` and `luigi_course`, 109 in 103
places of mission maps.

### Settings that no map uses

- A coin (104) can follow a route at a given speed and can stay hidden until a
  kart comes near. The 300 coins of the missions have no route and zeros there.
- A snowman (413) with s1 above 0 stays gone after it was hit. All 90 have 0 and
  grow back after 299 frames.
- An item box that stands still (101) can be told to have a flat shadow or none. Only
  moving ones (201) make use of it.

## Routes

`PathCursor` (`020d7db4` and following) moves an object along a route of the
`PATH` and `POIT` sections. A route can be read as straight lines or as a smooth
curve; each object chooses the function it calls. For the curves,
`RouteData_Build` (`020d7e44`) works out two control points for each piece from
the neighbouring points, and the length of the piece, once per route and only
when an object asks for it. At the end of an open route the cursor turns round
or stops, on a closed one it starts again. A second set of functions blends
between speeds that are stored with the points.

## The map at run time

`CourseMap_Load` (`02042064`) loads `course_map.nkm`, or in a mission the map
named by the mission, and hands each section to a function from a table of 17
(`0215407c`), in the order of the file. The object at `g_courseMap` (`02175600`)
keeps a pointer and a count for each. Additions made while loading:

- respawn and cannon points get an index by their number, and in battle the
  respawn points are shuffled;
- the item, enemy and battle points are linked to graphs with next and previous
  points;
- the key checkpoints are counted, and the length of the course is measured
  along the checkpoints.

### Areas

| Type | Use | Read by |
|---:|---|---|
| 0 | none | |
| 1 | the course camera changes to the camera named by the area | `02075a94` |
| 2 | reaching it can end a mission | `0203c1a8` |
| 3 | hides a group of objects while the kart is inside, up to eight groups | `0207a790` |
| 4 | a computer driver looks again for the nearest point of its route | `02042320` |
| 5 | counts how many objects of one number are inside; for missions | `0205e1c4` |

An area is a box or a cylinder.

## Cameras

Four camera objects can exist: the one behind the kart, two for the flight over
the course before the start (one per screen), and one for the course, used after
the goal, in replays and for spectators. The records come from the `CAME`
section.

| Type | What the camera does |
|---:|---|
| 0 | stands and looks at the kart |
| 1 | moves on a route and looks at the kart |
| 2 | stands, the point it looks at moves |
| 3 | moves on a route, the point it looks at moves too |
| 4 | as 3, over both screens in the opening |
| 5, 6 | fixed to the kart at an angle; the first of type 6 is the goal camera |
| 7 | battle |
| 8 | end of a mission |

The opening starts with the record marked 1, on the second screen with the one
marked 2, and follows the number of the next record until there is none
(`OpeningCamera_Step`, `02075424`). Each record has a duration in frames, two
fields of view with a speed between them, and a switch for a light shaking.

The camera behind the kart is `KartCamera_Update` (`02076528`). Its distance,
height and the height it looks at come from a table of two rows (`02154fa0`).
Byte 14 of a mission record picks the row. Of the 91 missions only number 24
takes the second one, which stands about two thirds further away.

Two bits of the mission flags (offset 28 of the record) belong here:

- `0x20` puts the camera in front of the kart. Missions 14, 28, 47, 64 and 69
  use it.
- `0x10` runs the course mirrored: map, picture and control pad. Only mission 46
  has it, and that one is not in the menu.

## Collision

`CourseCollision_Load` (`020d5b8c`) loads `course_collision.kcl`, copies its
header and turns the four offsets into addresses. The lookup itself runs from
fast memory (`01ffdee4`). It takes a sphere, and fills a list of the surfaces
found. `020d59f8` picks the one that counts when there are several.

Moving solid parts (11, 202, 203, 204, 206, 208, 209) are not in that file. Each
kind has its own test, and the manager remembers which kinds a course has.

## Mission progress

Missions count in a small object at `ov1 021a9b70`. Every event of the race
calls one function here: coin taken, end area reached, drift done, kart hit,
object destroyed, boss hit. Coins go through queues, so that the count rises by
one every eight frames; a kart that is hit loses up to five, which are scattered
over the road again. An object counts if its number is one of the four in the
mission record, or, if there are none, if it is from 401 to 499.
