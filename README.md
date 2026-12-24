# mkds-disasm

A disassembly of Mario Kart DS, covering every release and demo version we
have a checksum for. Bring your own ROM: this repository holds only tools,
annotations and documentation. The assembly source and all extracted assets
are generated on your machine from your own cartridge image and are never part
of the repository.

Everything here is released under CC0 (see `LICENSE`). That covers the work in
this repository, not the game.

## Releases

| Name | Game code | Release |
|---|---|---|
| `us` | AMCE | USA |
| `eu` | AMCP | Europe |
| `jp` | AMCJ | Japan |
| `kr` | AMCK | Korea |
| `demo_jp` | A39J | Trial version, Japan |
| `demo_us` | A39E | Demo version, USA |
| `demo_eu` | AM3P | Versus demo, Europe |

`tools/mkds/versions.py` lists the accepted SHA-1 values.

## Progress

Measured by `tools/progress.py`, which counts the names in the source; not
estimated by hand.

<!-- progress start -->
```
Rebuilt byte for byte  ██████████████████████████████  7 of 7 releases
Named (us release)     ██████████████████████████████  100.0%
```

| Release | Rebuild | Functions | Code | Data | RAM |
|---|---|---|---|---|---|
| `us` | identical | 100.0% | 100.0% | 100.0% | 100.0% |
| `eu` | identical | 100.0% | 100.0% | 100.0% | 100.0% |
| `jp` | identical | 100.0% | 100.0% | 100.0% | 100.0% |
| `kr` | identical | 100.0% | 100.0% | 100.0% | 100.0% |
| `demo_jp` | identical | 100.0% | 100.0% | 100.0% | 100.0% |
| `demo_us` | identical | 100.0% | 100.0% | 100.0% | 100.0% |
| `demo_eu` | identical | 100.0% | 100.0% | 100.0% | 100.0% |

By module, `us` release:

| Module | Functions named | Code | Data | RAM |
|---|---|---|---|---|
| `arm9` | 7698 of 7698 (100.0%) | 100.0% | 100.0% | 100.0% |
| `itcm` | 101 of 101 (100.0%) | 100.0% | 100.0% | - |
| `dtcm` | 0 of 0 (-) | - | 100.0% | - |
| `ov0` | 1440 of 1440 (100.0%) | 100.0% | 100.0% | 100.0% |
| `ov1` | 1156 of 1156 (100.0%) | 100.0% | 100.0% | 100.0% |
| `ov3` | 1105 of 1105 (100.0%) | 100.0% | 100.0% | 100.0% |
| `arm7` | 4 of 4 (100.0%) | 100.0% | 100.0% | - |
| `arm7_a` | 1 of 1 (100.0%) | 100.0% | - | - |
| `arm7_b` | 512 of 512 (100.0%) | 100.0% | 100.0% | 100.0% |
| `arm7_c` | 589 of 589 (100.0%) | 100.0% | 100.0% | 100.0% |
<!-- progress end -->

"Functions" is the share of subroutines with a real name instead of a
generated one, "Code" the share of instruction bytes inside them. "Data" and
"RAM" count labelled data blocks and variables.

## Building

You need Python 3.10 or newer, the GNU assembler and linker for ARM
(`binutils-arm-none-eabi` on Debian and Ubuntu) and your own cartridge image.

```
python3 tools/mkds.py split game.nds     # write the source to build/<release>/asm
python3 tools/mkds.py build game.nds     # assemble it and rebuild the image
python3 tools/mkds.py verify game.nds    # do both and compare with the input
```

`build/` is ignored by git and should stay that way: the source it holds
contains the game's data.

## State

All seven releases are split into source that assembles back to the exact
input image. Code is told apart from data by following it from the entry
points, through calls, jump tables and stored function addresses. The split was
compared with what an emulator ran in three of the releases and agrees with it
everywhere ([docs/emulator.md](docs/emulator.md)). Every function has a name.

Names were given after reading the code, and carried over to the other releases by
comparing the programs. They are descriptions, not the names the developers used. In
two checks of random samples, 270 names in all, 3 were wrong and 4 said too little;
those and similar ones nearby were corrected, so expect about one wrong name in a
hundred. A name can also be right and still say only what a function does, not why.

The few data blocks and variables without a name keep a generated one (`data_` or `bss_`
plus the address). Most of them are written or cleared and never read, are flags whose
meaning no code shows, or are numbers that only look like an address.

The first 2 KB of the ARM9 program are encrypted in retail images. They are
kept as they are, so the few routines in there are not disassembled.

## Tools

| Command | What it does |
|---|---|
| `tools/mkds.py` | disassemble, assemble, compare (see above) |
| `tools/look.py` | show a function with its callers, find uses of a name |
| `tools/progress.py` | the progress table |
| `tools/port.py` | carry names to other releases, list code differences |
| `tools/emu/session.py`, `tools/emu/trace.py` | play scripted inputs in an emulator, record what runs (optional) |
| `tools/check_trace.py` | compare such a recording with the disassembly |
| `tools/wiki.py` | check the wiki articles, or pack them into one file for a wiki's import page |
| `tools/survey.py` | look at files, courses, missions, texts and tables, and compare releases |
| `tools/sound_survey.py` | look at the sound archive |
| `tools/extract_all.py` | run the four extraction scripts below on your ROMs; `--zip DIR` packs the result of each release |
| `tools/extract_data.py` | unpack every file; messages, course maps and tables as JSON, a drawing of each course map |
| `tools/extract_sound.py` | sequences as MIDI, waves as WAV, instruments as SF2 |
| `tools/extract_2d.py` | palettes, tiles, screens, metasprites, their animations (animated PNG), fonts and layouts as pictures |
| `tools/extract_3d.py` | models as glTF and OBJ, textures, animations, collision and particles; `--previews` draws them |

## Documentation

- [docs/unused-files.md](docs/unused-files.md): files and data the game leaves unused
- [docs/unused-code.md](docs/unused-code.md): features that are switched off or never reached
- [docs/version-code-differences.md](docs/version-code-differences.md): what differs in the program between releases
- [docs/regional-data.md](docs/regional-data.md): differences between regions and trial versions
- [docs/demos.md](docs/demos.md): the two spring demos and what is hidden in them
- [docs/race.md](docs/race.md): karts, items, computer drivers, laps, random numbers
- [docs/scenes.md](docs/scenes.md): scenes, menus, unlocking, hidden code
- [docs/save-data.md](docs/save-data.md): layout of the save file
- [docs/system.md](docs/system.md): memory map, start-up, overlays, threads, the ARM7 side
- [docs/map-objects.md](docs/map-objects.md): map objects, their settings and code
- [docs/missions.md](docs/missions.md): mission records, goals, bosses, missions that were cut
- [docs/network.md](docs/network.md): local wireless, download play and Wi-Fi
- [docs/wifi-setup.md](docs/wifi-setup.md): the Wi-Fi settings program and the wireless driver
- [docs/files.md](docs/files.md): what is where in the file system
- [docs/sound.md](docs/sound.md): music and effects
- [docs/emulator.md](docs/emulator.md): running and tracing the game in an emulator
- Formats: [data](docs/formats-data.md), [2D](docs/formats-2d.md), [3D](docs/formats-3d.md), [sound](docs/formats-sound.md)

## Wiki articles

`wiki/` holds articles in MediaWiki format, written from what this project found.
Most topics have two: one for players in `wiki/general/`, and one about the program,
with addresses, structures and files, in `wiki/technical/`. A file's name is the title
of its page. `python3 tools/wiki.py xml pages.xml` writes them all into one file that a
wiki can import, and `python3 tools/wiki.py check` tests links, tables, names and addresses.

## Self-test

    python3 -m unittest discover -s tests

The tests use made-up data and never need a game image.
