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
Named (us release)     ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░  0.0%
```

| Release | Rebuild | Functions | Code | Data | RAM |
|---|---|---|---|---|---|
| `us` | identical | 0.0% | 0.0% | 0.0% | 0.0% |
| `eu` | identical | 0.0% | 0.0% | 0.0% | 0.0% |
| `jp` | identical | 0.0% | 0.0% | 0.0% | 0.0% |
| `kr` | identical | 0.0% | 0.0% | 0.0% | 0.0% |
| `demo_jp` | identical | 0.0% | 0.0% | 0.0% | 0.0% |
| `demo_us` | identical | 0.0% | 0.0% | 0.0% | 0.0% |
| `demo_eu` | identical | 0.0% | 0.0% | 0.0% | 0.0% |

By module, `us` release:

| Module | Functions named | Code | Data | RAM |
|---|---|---|---|---|
| `arm9` | 0 of 7997 (0.0%) | 0.0% | 0.0% | 0.0% |
| `itcm` | 0 of 101 (0.0%) | 0.0% | 0.0% | - |
| `dtcm` | 0 of 0 (-) | - | 0.0% | - |
| `ov0` | 0 of 1443 (0.0%) | 0.0% | 0.0% | 0.0% |
| `ov1` | 0 of 1156 (0.0%) | 0.0% | 0.0% | 0.0% |
| `ov3` | 0 of 1116 (0.0%) | 0.0% | 0.0% | 0.0% |
| `arm7` | 0 of 4 (0.0%) | 0.0% | 0.0% | - |
| `arm7_a` | 0 of 1 (0.0%) | 0.0% | - | - |
| `arm7_b` | 0 of 516 (0.0%) | 0.0% | 0.0% | 0.0% |
| `arm7_c` | 0 of 599 (0.0%) | 0.0% | 0.0% | 0.0% |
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
points, through calls, jump tables and stored function addresses. Most of it
still has generated names (`sub_` plus the address).

The first 2 KB of the ARM9 program are encrypted in retail images. They are
kept as they are, so the few routines in there are not disassembled.

## Tools

| Command | What it does |
|---|---|
| `tools/mkds.py` | disassemble, assemble, compare (see above) |
| `tools/look.py` | show a function with its callers, find uses of a name |
| `tools/progress.py` | the progress table |
| `tools/port.py` | carry names to other releases, list code differences |
| `tools/survey.py` | look at files, courses, missions, texts and tables, and compare releases |
| `tools/sound_survey.py` | look at the sound archive |
| `tools/extract_data.py` | unpack every file; messages, course maps and tables as JSON, a drawing of each course map |
| `tools/extract_sound.py` | sequences as MIDI, waves as WAV, instruments as SF2 |
| `tools/extract_2d.py` | palettes, tiles, screens, metasprites, their animations (animated PNG), fonts and layouts as pictures |
| `tools/extract_3d.py` | models as glTF and OBJ, textures, animations, collision and particles; `--previews` draws them |

## Documentation

- [docs/unused-files.md](docs/unused-files.md): files and data the game leaves unused
- [docs/version-code-differences.md](docs/version-code-differences.md): what differs in the program between releases
- [docs/regional-data.md](docs/regional-data.md): differences between regions and trial versions
- [docs/scenes.md](docs/scenes.md): scenes, menus, unlocking, hidden code
- [docs/save-data.md](docs/save-data.md): layout of the save file
- [docs/system.md](docs/system.md): memory map, start-up, overlays, threads, the ARM7 side
- [docs/map-objects.md](docs/map-objects.md): map objects, their settings and code
- [docs/network.md](docs/network.md): local wireless, download play and Wi-Fi
- [docs/files.md](docs/files.md): what is where in the file system
- [docs/sound.md](docs/sound.md): music and effects
- Formats: [data](docs/formats-data.md), [2D](docs/formats-2d.md), [3D](docs/formats-3d.md), [sound](docs/formats-sound.md)

## Self-test

    python3 -m unittest discover -s tests

The tests use made-up data and never need a game image.
