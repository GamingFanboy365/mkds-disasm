# Running the game under the tools

`tools/emu/` plays your own cartridge image in a headless emulator and records
what the program does: which addresses are code, which are data, who calls
whom, what writes a given word. That is evidence for the annotations.

It is optional. Nothing here is needed to disassemble or to build.

## Installing

    pip install py-desmume

The package brings the emulator with it and needs no display. `trace.py cover`
also needs a C compiler; it uses `cc`, or `$CC` if that is set.

Every run starts with an empty battery save and leaves none behind. Keep the
output (screenshots, savestates, memory dumps) out of the repository: it holds
the game's data.

## Playing a script

    python3 tools/emu/session.py game.nds tools/emu/scripts/us/battle.txt \
        -o /tmp/out --every 60

This writes the screenshots the script asks for, plus one every 60 frames, and
prints each mark with the overlays that are loaded at that point. The script
commands are listed at the top of `session.py`.

Scripts are timed in frames, so each belongs to one release:

| folder | scripts |
|---|---|
| `us` | `title`, `first_start`, `modes`, `grand_prix`, `time_trial`, `versus`, `battle`, `mission`, `mission_goomboss`, `mission_bobomb`, `items`, `items_held`, `battle_items`, `records`, `options`, `emblem`, `multiplayer`, `wfc`, `wfc_settings`, `attract` |
| `demo_us` | `title`, `grand_prix`, `attract` |
| `demo_jp` | `title`, `modes`, `grand_prix`, `mission` |

`demo_eu` has no script. It is for two consoles and one alone never gets past
the copyright screen, whatever is pressed. Its program keeps alternating between two
states there, probably looking for a partner and offering itself as one.

`--scene N`, or the script command `scene N`, jumps to a scene by its number in
`docs/scenes.md`, even one the menus never lead to:

    printf 'wait 570\n' > title.txt
    python3 tools/emu/session.py game.nds title.txt -o /tmp/out --scene 8

It works by writing to `g_sceneRequest`. Checked in all seven releases. `demo_us` and
`demo_eu` number their scenes differently; their table is at the end of
`docs/scenes.md`. In `demo_eu` this is the only way past the copyright screen: 0, 3
and 5 show their pictures, while 1, 2, 4 and 7 stayed black. A scene that expects something from the one before it can hang or stay
black.

`item N` puts an item into the slot of the first driver, whatever the item boxes would
give. The numbers are those of the item table in `docs/race.md`.

`mission LEVEL STAGE`, before the menu, starts that mission whichever is chosen there,
also one that is still closed. Stage 9 is the boss of the level.

Two runs of a script reach the same screens, but they are not identical to the
last bit: the console asks the computer for the time of day, and it goes into the
random numbers, so opponents and items can change. With the helper `tools/emu/clock.c`
the time stands still, and two runs of the time trial script were equal in all of main
memory:

    cc -shared -fPIC -o clock.so tools/emu/clock.c
    LD_PRELOAD=./clock.so python3 tools/emu/session.py game.nds SCRIPT -o /tmp/out

## Recording

    trace.py cover  game.nds SCRIPT out.json
    trace.py calls  game.nds SCRIPT out.json --addresses list.txt
    trace.py watch  game.nds SCRIPT out.json 021653b8:6 --reads
    trace.py memory game.nds SCRIPT folder

`cover` is the one to start with. It watches every instruction, which makes
the emulator two to four times slower: a script takes one to three minutes.
For each module it lists

- `arm`, `thumb`: address ranges that ran, by instruction set;
- `read`: address ranges read as data. Instruction fetches are left out, and so
  are reads by the start-up code, because it unpacks the whole program;
- `functions`: every address that was called, with the number of calls, the
  first caller, r0-r3 at the first call, and the phases it was called in.

`calls` lists each calling instruction with its target, which resolves calls
through pointers. `phases` has the ranges that ran in each part of the script;
every mark starts a new part.

Limits worth knowing:

- An address missing from the output was not reached. That does not make it
  data.
- Instructions skipped by their condition are not counted as run.
- A tail call (a plain branch to another function) is not counted as a call.
- An overlay with nothing but zeros in it cannot be told apart from cleared
  memory, so ov2 is never reported as loaded.

`calls` gives the function facts for a list of addresses and needs no compiler.
`watch` names the instructions that touch a few bytes; the address in `pc` is
the instruction itself; with `--reads` on an address that holds code, the
fetches of that code are listed too. `memory` saves main memory at each mark, for comparing
two scenes.

## Checking the disassembly

    python3 tools/check_trace.py game.nds out.json

compares a `cover` file with the split into code and data: what ran must be code
of the same instruction set, what was called must begin a function, and code should
not have been read as data. Result for all scripts of a release together:

| release | instructions that ran | disagree | functions called | unknown |
|---|---:|---:|---:|---:|
| `us` | 165476 | 0 | 4205 | 0 |
| `demo_us` | 74512 | 0 | 1934 | 0 |
| `demo_jp` | 109912 | 0 | 3044 | 0 |

These are different instructions, not repetitions. The ARM7 was not compared.

From Python, `emu.session.Session` offers the same controls plus reading
memory and registers and setting hooks:

    from emu.session import Session
    s = Session('game.nds', '/tmp/out')
    s.on_exec(0x0205DD94, lambda address, size: print(s.frame, s.regs()[:4]))
    s.play('tools/emu/scripts/us/modes.txt')
