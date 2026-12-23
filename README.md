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

## State

The cartridge container is done: an image is split into its programs,
overlays, file system and tables, and put back together byte for byte,
including the compression of the ARM9 program and the overlays. The
disassembler proper is next.

## Self-test

    python3 -m unittest discover -s tests

The tests use made-up data and never need a game image.
