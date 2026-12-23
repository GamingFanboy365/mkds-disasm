# Sound formats

Read by `tools/mkds/sdat.py`. All numbers are little-endian. Every file of all
seven known ROMs decodes with these descriptions; the behaviour of commands and
envelopes was read from the sound driver in the ARM7 program (`us`: command
loop at `037FD578`, envelope at `037FCC94`).

## Extracting

    python3 tools/extract_sound.py ROM [-o OUT] [--only PATTERN] [--list] [--render]

Output goes to `build/<release>/assets/sound/`, which git ignores:

| folder | files |
|---|---|
| `wave/<archive>/` | `.wav`, 16 bit, with the loop in a `smpl` chunk |
| `seq/`, `seqarc/<archive>/` | `.mid` and a readable `.txt`; `.wav` with `--render` |
| `bank/` | `.json` (every tone) and `.sf2` (SoundFont 2) |

Files carry their number, followed by their name when the archive has names.

* MIDI: 48 ticks per beat, as in the game. Track N goes to channel N, so track
  9 lands on the channel many players reserve for drums. Endless loops are
  written out twice (`--rounds`). Random values use a fixed seed. Variables,
  which the game sets while playing, start at 0. Vibrato speed, envelope
  changes, sweeps and ties have no plain MIDI form and appear in the listing
  only.
* A note of length 0 lasts until its sound has died away; in MIDI it gets two
  beats.
* In a listing, `?` marks commands nothing reaches.
* `--render` is a preview: it has envelopes, bends, glides and pitch vibrato,
  but no limit on voices and no volume or pan vibrato.
* SoundFont envelopes are converted to the nearest times that format has.
* No known release has a stream, so streams are not supported.

## SDAT, the archive

A 0x40-byte header holds (offset, size) pairs at 0x10 for the four blocks SYMB,
INFO, FAT and FILE. A missing SYMB has offset 0.

* **INFO**: eight offsets at 8, relative to the block, to tables of sequences,
  sequence archives, banks, wave archives, players, groups, second players and
  streams. A table is a count and that many offsets; 0 is an empty slot.
  * sequence: u32 file, u16 bank, u8 volume, channel priority, player priority,
    player
  * sequence archive: u32 file
  * bank: u32 file, four u16 wave archives (0xFFFF: none)
  * wave archive: u24 file, u8 flags
  * player: u8 sequences at once, u16 at 2 channel mask, u32 at 4 heap size
  * group: u32 count, then per item u8 kind (0 sequence, 1 bank, 2 wave
    archive, 3 sequence archive), u8 what to load with it, u16 unused, u32 entry
* **SYMB**: the same eight tables, holding offsets of names. For sequence
  archives each item is a pair: the name, and a table of names of the entries.
* **FAT**: u32 count at 8, then 16 bytes per file: offset, size, two zero words.

Packed files start with a 16-byte header and one `DATA` block at 0x10.

## SSEQ and SSAR, sequences

An SSEQ is a u32 at 0x18 giving the start of the commands, then the commands.
An SSAR also has a u32 count at 0x1C and 12 bytes per entry from 0x20: u32
start, u16 bank, u8 volume, channel priority, player priority, player. Its
entries share one stretch of commands and may overlap.

Commands below 0x80 are notes: the key, then velocity (u8) and length. Lengths
and programs are numbers of seven bits per byte, high part first; bit 7 means
more follows. Jump targets are u24, relative to the start of the commands.

| code | command | argument |
|---|---|---|
| 80 | rest | length |
| 81 | program | number |
| 93 | start a track | u8 track, u24 target |
| 94, 95 | jump, call | u24 target |
| A0, A1 | last argument of the next command is random, or a variable | two s16, or u8 |
| A2 | do the next command only if the last test held | |
| B0-B6 | variable: set, add, subtract, multiply, divide, shift, random | u8, s16 |
| B8-BD | test a variable: = >= > <= < != | u8, s16 |
| C0-C2 | pan, volume, volume of the whole sequence | u8 |
| C3-C5 | transpose, bend, bend range | s8, s8, u8 |
| C6-C8 | priority, notes wait for their length, tie notes | u8 |
| C9, CE, CF | glide from key, glide on or off, glide time | u8 |
| CA-CD, E0 | vibrato depth, speed, kind, range; delay | u8; s16 |
| D0-D3 | replace attack, decay, sustain, release | u8 |
| D4, FC | loop start (0: endless), loop end | u8 |
| D5 | second volume of the track | u8 |
| D6, D7 | print a variable, mute | u8 |
| E1, E3 | tempo, pitch sweep | s16 |
| FD, FF | return, end of track | |
| FE | tracks to reserve; only as the first command | u16 mask |

Calls and loops share a stack of three. A track can only be started when FE
reserved it. Each track starts with program 0.

## SBNK, instruments

A u32 count at 0x38, then one u32 per program: kind in the low byte, offset
above it. Kind 0 is an empty program.

* A tone is 10 bytes: u16 wave, u16 which of the bank's four wave archives, u8
  key at which the wave plays at its own rate, attack, decay, sustain, release,
  pan (64: centre).
* Kinds 1 to 5 point to one tone: wave, square wave, noise, direct wave,
  nothing.
* Kind 16, a drum set: u8 lowest key, u8 highest key, then per key a u16 kind
  and a tone.
* Kind 17, a split: eight u8 upper key limits, then per limit in use a u16 kind
  and a tone.

Levels are in tenths of a decibel, `400 * log10(value / 127)`, and -723 is
silence; this formula gives exactly the table in the driver. The driver updates
33513982 / (64 * 2728), about 192, times a second. Decay and release subtract a
fixed amount per update; attack keeps a fixed fraction of the remaining
distance, which the tool only approximates for the fastest settings.

## SWAR, waves

A u32 count at 0x38 and offsets from 0x3C. Each wave has a 12-byte header: u8
format (0: 8-bit, 1: 16-bit, 2: IMA ADPCM), u8 loops, u16 rate, u16 timer, u16
loop start and u32 remaining length, both in 4-byte words. ADPCM data starts
with a word of decoder state, s16 value and u8 step index, that counts towards
the loop start; the low half of each byte comes first.
