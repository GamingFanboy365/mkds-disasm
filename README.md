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

## Self-test

    python3 -m unittest discover -s tests

The tests use made-up data and never need a game image.
