"""Reader for the game's sound archive (a `.sdat` file).

An archive starts with a header giving the position and size of four blocks:

  SYMB  names of everything below; may be absent
  INFO  eight tables of settings, one per kind of entry (KINDS)
  FAT   position and size of every packed file
  FILE  the packed files: SSEQ, SSAR, SBNK, SWAR, STRM

INFO entries refer to files by FAT number and to each other by entry number.
Nothing here writes or converts sound; it answers "what refers to what".
"""
import math
import random
import struct
import sys
from array import array
from collections import namedtuple

KINDS = ('seq', 'seqarc', 'bank', 'wavearc', 'player', 'group', 'player2',
         'strm')
NONE16 = 0xFFFF

SeqInfo = namedtuple('SeqInfo', 'file bank volume chan_prio player_prio player')
BankInfo = namedtuple('BankInfo', 'file wavearcs')
PlayerInfo = namedtuple('PlayerInfo', 'max_seqs channels heap')
GroupItem = namedtuple('GroupItem', 'kind load index')
StrmInfo = namedtuple('StrmInfo', 'file volume prio player')

GROUP_KINDS = {0: 'seq', 1: 'bank', 2: 'wavearc', 3: 'seqarc'}


def u16(d, at):
    return struct.unpack_from('<H', d, at)[0]


def u32(d, at):
    return struct.unpack_from('<I', d, at)[0]


def u24(d, at):
    return d[at] | d[at + 1] << 8 | d[at + 2] << 16


def cstring(d, at):
    return d[at:d.index(b'\0', at)].decode('shift_jis')


# -- the archive -------------------------------------------------------------
class Archive:
    def __init__(self, data):
        assert data[:4] == b'SDAT'
        self.data = data
        blocks = struct.unpack_from('<8I', data, 0x10)
        self.symb, self.info, self.fat, self.file = zip(blocks[::2],
                                                        blocks[1::2])
        at = self.fat[0]
        assert data[at:at + 4] == b'FAT '
        self.files = []
        for i in range(u32(data, at + 8)):
            off, size = struct.unpack_from('<2I', data, at + 12 + 16 * i)
            self.files.append(data[off:off + size])
        for kind in KINDS:
            setattr(self, kind, self._table(kind))
        self.names, self.arc_names = self._names()

    def _table(self, kind):
        """One INFO table; an empty slot is None."""
        d, base = self.data, self.info[0]
        at = base + u32(d, base + 8 + 4 * KINDS.index(kind))
        if at == base:
            return []
        read = getattr(self, '_read_' + kind)
        offs = struct.unpack_from('<%dI' % u32(d, at), d, at + 4)
        return [read(d, base + o) if o else None for o in offs]

    @staticmethod
    def _read_seq(d, at):
        return SeqInfo(*struct.unpack_from('<IH4B', d, at))

    @staticmethod
    def _read_seqarc(d, at):
        return u32(d, at)

    @staticmethod
    def _read_bank(d, at):
        return BankInfo(u32(d, at), struct.unpack_from('<4H', d, at + 4))

    @staticmethod
    def _read_wavearc(d, at):
        return u24(d, at)               # the top byte is a loading flag

    @staticmethod
    def _read_player(d, at):
        return PlayerInfo(d[at], u16(d, at + 2), u32(d, at + 4))

    @staticmethod
    def _read_group(d, at):
        return [GroupItem(GROUP_KINDS.get(d[p], d[p]), d[p + 1], u32(d, p + 4))
                for p in range(at + 4, at + 4 + 8 * u32(d, at), 8)]

    @staticmethod
    def _read_player2(d, at):
        return bytes(d[at + 1:at + 1 + d[at]])

    @staticmethod
    def _read_strm(d, at):
        return StrmInfo(*struct.unpack_from('<I3B', d, at))

    def _names(self):
        """({kind: [name]}, [[entry names] per sequence archive])."""
        names, arcs = {k: [] for k in KINDS}, []
        base, d = self.symb[0], self.data
        if not base:
            return names, arcs

        def strings(at, step=4):
            return [(cstring(d, base + o) if o else None) for o in
                    (u32(d, at + 4 + step * i) for i in range(u32(d, at)))]

        for i, kind in enumerate(KINDS):
            at = u32(d, base + 8 + 4 * i)
            if not at:
                continue
            at += base
            if kind == 'seqarc':
                names[kind] = strings(at, 8)
                for j in range(u32(d, at)):
                    sub = u32(d, at + 8 + 8 * j)
                    arcs.append(strings(base + sub) if sub else [])
            else:
                names[kind] = strings(at)
        return names, arcs

    # -- files by entry number --
    def file_of(self, kind, index):
        entry = getattr(self, kind)[index]
        return self.files[entry if isinstance(entry, int) else entry.file]

    def sequence(self, index):
        return Sequence(self.file_of('seq', index))

    def sequence_archive(self, index):
        return SequenceArchive(self.file_of('seqarc', index))

    def bank_file(self, index):
        return Bank(self.file_of('bank', index))

    def waves(self, index):
        return read_waves(self.file_of('wavearc', index))

    def file_users(self):
        """FAT number -> [(kind, entry number)]."""
        users = {i: [] for i in range(len(self.files))}
        for kind in ('seq', 'seqarc', 'bank', 'wavearc', 'strm'):
            for i, entry in enumerate(getattr(self, kind)):
                if entry is not None:
                    users[entry if isinstance(entry, int) else entry.file] \
                        .append((kind, i))
        return users


# -- waves -------------------------------------------------------------------
Wave = namedtuple('Wave', 'format loops rate loop_start samples data')
WAVE_FORMATS = ('pcm8', 'pcm16', 'adpcm')
PER_WORD = {'pcm8': 4, 'pcm16': 2, 'adpcm': 8}      # samples in 4 bytes


def read_wave(d, at):
    """One wave: a 12-byte header, then the packed samples.

    The header counts in 4-byte words: where the loop starts and how much
    follows that point.  An ADPCM wave begins with one word of decoder state,
    which holds no samples but is included in the loop start.
    """
    kind, loops, rate, _timer, first, rest = struct.unpack_from('<2B3HI', d,
                                                                at)
    form = WAVE_FORMATS[kind]
    lead = 1 if form == 'adpcm' else 0
    return Wave(form, bool(loops), rate, (first - lead) * PER_WORD[form],
                (first + rest - lead) * PER_WORD[form],
                bytes(d[at + 12:at + 12 + 4 * (first + rest)]))


def read_waves(d):
    assert d[:4] == b'SWAR'
    count = u32(d, 0x38)
    return [read_wave(d, o) if o else None
            for o in struct.unpack_from('<%dI' % count, d, 0x3C)]


# The step sizes and index changes of standard IMA ADPCM.
STEPS = (
    7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41,
    45, 50, 55, 60, 66, 73, 80, 88, 97, 107, 118, 130, 143, 157, 173, 190,
    209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796,
    876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066, 2272, 2499,
    2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845,
    8630, 9493, 10442, 11487, 12635, 13899, 15289, 16818, 18500, 20350, 22385,
    24623, 27086, 29794, 32767)
TURNS = (-1, -1, -1, -1, 2, 4, 6, 8)


def _adpcm_moves():
    """(index, nibble) -> (change of value, next index), as one flat list."""
    out = []
    for i, step in enumerate(STEPS):
        for n in range(16):
            size = (step >> 3) + (step >> 2 if n & 1 else 0) + \
                (step >> 1 if n & 2 else 0) + (step if n & 4 else 0)
            out.append((-size if n & 8 else size,
                        min(88, max(0, i + TURNS[n & 7])) << 4))
    return out


_MOVES = []


def decode_adpcm(d):
    """Samples of an ADPCM block; low nibble first, no reset at the loop."""
    if not _MOVES:
        _MOVES.extend(_adpcm_moves())
    value, index = struct.unpack_from('<hB', d, 0)
    index = min(index & 0x7F, 88) << 4
    out, moves = array('h'), _MOVES
    add = out.append
    for byte in d[4:]:
        for nibble in (byte & 15, byte >> 4):
            change, index = moves[index | nibble]
            value += change
            if value > 32767:
                value = 32767
            elif value < -32767:
                value = -32767
            add(value)
    return out


def decode_wave(wave):
    """The samples of a wave as an array of signed 16-bit numbers."""
    if wave.format == 'adpcm':
        return decode_adpcm(wave.data)
    if wave.format == 'pcm8':
        return array('h', (((b ^ 128) - 128) * 256 for b in wave.data))
    out = array('h')
    out.frombytes(wave.data)
    if sys.byteorder == 'big':
        out.byteswap()
    return out


# -- banks -------------------------------------------------------------------
Tone = namedtuple('Tone', 'type wave slot key attack decay sustain release pan')
TONE_TYPES = {1: 'wave', 2: 'pulse', 3: 'noise', 4: 'direct', 5: 'null'}
DRUMS, SPLIT = 16, 17


class Bank:
    """`programs` maps program number -> [(low key, high key, Tone)].

    Program numbers with an empty slot are left out.
    """

    def __init__(self, d):
        assert d[:4] == b'SBNK'
        self.slots = u32(d, 0x38)
        self.programs, self.kinds = {}, {}
        for i in range(self.slots):
            word = u32(d, 0x3C + 4 * i)
            kind, at = word & 0xFF, word >> 8
            if not kind:
                continue
            self.kinds[i] = {DRUMS: 'drums', SPLIT: 'split'}.get(
                kind, TONE_TYPES.get(kind, kind))
            if kind == DRUMS:
                low, high = d[at], d[at + 1]
                self.programs[i] = [
                    (k, k, self._typed(d, at + 2 + 12 * n))
                    for n, k in enumerate(range(low, high + 1))]
            elif kind == SPLIT:
                tops, regions, low = d[at:at + 8], [], 0
                for n, top in enumerate(tops):
                    if not top:
                        break
                    regions.append((low, top, self._typed(d, at + 8 + 12 * n)))
                    low = top + 1
                self.programs[i] = regions
            else:
                self.programs[i] = [(0, 127, self._tone(kind, d, at))]

    @staticmethod
    def _tone(kind, d, at):
        return Tone(TONE_TYPES.get(kind, kind),
                    *struct.unpack_from('<2H6B', d, at))

    @classmethod
    def _typed(cls, d, at):
        return cls._tone(u16(d, at), d, at + 2)

    def tone(self, program, key):
        """The tone a note gets, or None when the bank has nothing for it."""
        for low, high, tone in self.programs.get(program, ()):
            if low <= key <= high:
                return tone if tone.type in ('wave', 'pulse', 'noise',
                                             'direct') else None
        return None

    def waves(self):
        """{(slot, wave number)} of every tone, played or not."""
        return {(t.slot, t.wave) for regions in self.programs.values()
                for _, _, t in regions if t.type == 'wave'}


# -- sequence commands -------------------------------------------------------
REST, PROGRAM, TRACK, JUMP, CALL = 0x80, 0x81, 0x93, 0x94, 0x95
RANDOM, VARIABLE, IF = 0xA0, 0xA1, 0xA2
TRANSPOSE, LOOP, LOOP_END, RETURN, TRACKS, END = \
    0xC3, 0xD4, 0xFC, 0xFD, 0xFE, 0xFF

NAMES = {
    0x80: 'rest', 0x81: 'program', 0x93: 'track', 0x94: 'jump', 0x95: 'call',
    0xB0: 'set', 0xB1: 'add', 0xB2: 'sub', 0xB3: 'mul', 0xB4: 'div',
    0xB5: 'shift', 0xB6: 'random', 0xB8: 'if_eq', 0xB9: 'if_ge',
    0xBA: 'if_gt', 0xBB: 'if_le', 0xBC: 'if_lt', 0xBD: 'if_ne',
    0xC0: 'pan', 0xC1: 'volume', 0xC2: 'main_volume', 0xC3: 'transpose',
    0xC4: 'bend', 0xC5: 'bend_range', 0xC6: 'priority', 0xC7: 'note_wait',
    0xC8: 'tie', 0xC9: 'glide_from', 0xCA: 'mod_depth', 0xCB: 'mod_speed',
    0xCC: 'mod_type', 0xCD: 'mod_range', 0xCE: 'glide', 0xCF: 'glide_time',
    0xD0: 'attack', 0xD1: 'decay', 0xD2: 'sustain', 0xD3: 'release',
    0xD4: 'loop', 0xD5: 'expression', 0xD6: 'print', 0xD7: 'mute',
    0xE0: 'mod_delay', 0xE1: 'tempo', 0xE3: 'sweep', 0xFC: 'loop_end',
    0xFD: 'return', 0xFE: 'tracks', 0xFF: 'end'}
SIGNED = (0xC3, 0xC4)               # one-byte arguments that may be negative

Command = namedtuple('Command', 'at end op args conditional source')


class BadCommand(ValueError):
    pass


def _varlen(d, at):
    value = 0
    while True:
        byte = d[at]
        at += 1
        value = value << 7 | byte & 0x7F
        if not byte & 0x80:
            return value, at


def _shape(op):
    """Argument layout; the last argument is the one a prefix replaces."""
    if op < 0x80:
        return 'bv'
    if op in (REST, PROGRAM):
        return 'v'
    if op == TRACK:
        return 'bt'
    if op in (JUMP, CALL):
        return 't'
    if 0xB0 <= op <= 0xBD and op != 0xB7:
        return 'bh'
    if 0xC0 <= op <= 0xD7:
        return 'b'
    if op in (0xE0, 0xE1, 0xE3):
        return 'h'
    if op == TRACKS:
        return 'h'
    if op in (LOOP_END, RETURN, END):
        return ''
    raise BadCommand('%02x' % op)


def decode(d, at):
    """Decode one command, its prefixes included.

    `source` is None, 'random' or 'variable'; with the last two the final
    argument is a (low, high) pair or a variable number.
    """
    start, conditional, source = at, False, None
    try:
        op = d[at]
        at += 1
        if op == IF:
            conditional, op, at = True, d[at], at + 1
        if op in (RANDOM, VARIABLE):
            source = 'random' if op == RANDOM else 'variable'
            op, at = d[at], at + 1
        shape, args = _shape(op), []
        for i, kind in enumerate(shape):
            if source and i == len(shape) - 1:
                if source == 'random':
                    args.append(struct.unpack_from('<2h', d, at))
                    at += 4
                else:
                    args.append(d[at])
                    at += 1
            elif kind == 'b':
                args.append(d[at])
                at += 1
            elif kind == 'h':
                args.append(struct.unpack_from('<h', d, at)[0])
                at += 2
            elif kind == 't':
                args.append(u24(d, at))
                at += 3
            else:
                value, at = _varlen(d, at)
                args.append(value)
        if at > len(d):
            raise IndexError
    except (IndexError, struct.error):
        raise BadCommand('runs off the end') from None
    return Command(start, at, op, tuple(args), conditional, source)


KEYS = ('C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B')


def key_name(key):
    return '%s%d' % (KEYS[key % 12], key // 12 - 1)


def describe(c):
    """One command as text."""
    args = list(c.args)
    if c.op in SIGNED and not c.source:
        args[0] = (args[0] ^ 0x80) - 0x80
    if c.source == 'random':
        args[-1] = 'random(%d..%d)' % args[-1]
    elif c.source == 'variable':
        args[-1] = 'var%d' % args[-1]
    elif c.op in (TRACK, JUMP, CALL):
        args[-1] = 'L%05x' % args[-1]
    elif c.op == TRACKS:
        args[-1] = '%04x' % (args[-1] & 0xFFFF)
    if c.op < 0x80:
        text = 'note %s vel=%s len=%s' % (key_name(c.op), *args)
    else:
        if 0xB0 <= c.op <= 0xBD:
            args[0] = 'var%d' % args[0]
        text = ' '.join([NAMES[c.op]] + [str(x) for x in args])
    return ('when ' if c.conditional else '') + text


class Walk:
    """Everything one start position can reach.

    commands  position -> Command
    notes     {(program, key)}; program or key is None when it is only known
              while playing.  Keys include the track's transposition.
    unopened  track numbers started without having been reserved
    bad       [(position, reason)]
    """

    def __init__(self, d, start):
        self.commands, self.notes, self.bad = {}, set(), []
        self.unopened = set()
        self.reserved = 1
        self.tracks = {0: start}
        if d[start] == TRACKS:
            self.reserved |= decode(d, start).args[0] & 0xFFFF
        todo = [(start, 0, 0, ())]
        seen = set(todo)

        def go(*state):
            if state not in seen:
                seen.add(state)
                todo.append(state)

        while todo:
            at, program, shift, stack = todo.pop()
            try:
                c = self.commands.get(at) or decode(d, at)
            except BadCommand as why:
                self.bad.append((at, str(why)))
                continue
            self.commands[at] = c
            op, args = c.op, c.args
            onward = True
            if op < 0x80:
                key = None if shift is None else min(127, max(0, op + shift))
                self.notes.add((program, key))
            elif op == PROGRAM:
                if c.conditional:
                    go(c.end, program, shift, stack)
                if c.source == 'random':
                    for p in range(args[0][0], args[0][1] + 1):
                        go(c.end, p, shift, stack)
                    onward = False
                else:
                    program = None if c.source else args[0]
            elif op == TRANSPOSE:
                if c.conditional:
                    go(c.end, program, shift, stack)
                shift = None if c.source else (args[0] ^ 0x80) - 0x80
            elif op == TRACK:
                self.tracks[args[0]] = args[1]
                if not self.reserved >> args[0] & 1:
                    self.unopened.add(args[0])
                else:
                    go(args[1], 0, 0, ())
            elif op == JUMP:
                go(args[0], program, shift, stack)
                onward = c.conditional
            elif op == CALL and len(stack) < 3:
                go(args[0], program, shift, stack + (('call', c.end),))
                onward = c.conditional
            elif op == LOOP and len(stack) < 3:
                go(c.end, program, shift, stack + (('loop', c.end),))
                onward = c.conditional
            elif op == LOOP_END and stack and stack[-1][0] == 'loop':
                go(stack[-1][1], program, shift, stack)
                go(c.end, program, shift, stack[:-1])
                onward = c.conditional
            elif op == RETURN and stack and stack[-1][0] == 'call':
                go(stack[-1][1], program, shift, stack[:-1])
                onward = c.conditional
            elif op == END:
                onward = c.conditional
            if onward:
                go(c.end, program, shift, stack)

    @property
    def programs(self):
        return {p for p, _ in self.notes}


def gaps(d, walks):
    """[(start, end)] of the bytes no walk decodes."""
    used = bytearray(len(d))
    for w in walks:
        for c in w.commands.values():
            used[c.at:c.end] = b'\1' * (c.end - c.at)
    out, at = [], 0
    while at < len(d):
        if used[at]:
            at += 1
            continue
        end = used.find(1, at)
        end = len(d) if end < 0 else end
        out.append((at, end))
        at = end
    return out


class Sequence:
    """An SSEQ file: one sequence starting at the beginning of its data."""

    def __init__(self, d):
        assert d[:4] == b'SSEQ'
        self.code = d[u32(d, 0x18):u32(d, 8)]

    def walk(self):
        return Walk(self.code, 0)


ArcEntry = namedtuple('ArcEntry',
                      'start bank volume chan_prio player_prio player')


class SequenceArchive:
    """An SSAR file: many short sequences sharing one stretch of commands."""

    def __init__(self, d):
        assert d[:4] == b'SSAR'
        self.code = d[u32(d, 0x18):u32(d, 8)]
        self.entries = []
        for i in range(u32(d, 0x1C)):
            e = ArcEntry(*struct.unpack_from('<IH4B', d, 0x20 + 12 * i))
            self.entries.append(None if e.start == 0xFFFFFFFF else e)

    def walk(self, index):
        return Walk(self.code, self.entries[index].start)

    def walks(self):
        return {i: self.walk(i) for i, e in enumerate(self.entries) if e}


# -- playing a sequence on paper ---------------------------------------------
TICKS_PER_BEAT = 48
Event = namedtuple('Event', 'tick track kind args')


class _Track:
    def __init__(self, number, at):
        self.number, self.at = number, at
        self.wait, self.stack = 0, []
        self.program = self.shift = self.rounds = 0
        self.note_wait, self.flag, self.muted = True, True, False
        self.landed = set()


class Performance:
    """The timed events of a sequence, as the sound driver would run it.

    Runs until every track ended or went round its endless loop `rounds`
    times.  `events` holds Event(tick, track, kind, args): 'note' with
    (key, velocity, length, program), or the name of a setting with its value.
    A note length of 0 means "until the sound dies away"; `open_note` ticks
    are allowed for it.
    """

    def __init__(self, code, start=0, rounds=2, variables=None, seed=1,
                 open_note=96, max_ticks=100000):
        self.code, self.rounds, self.open_note = code, rounds, open_note
        self.random = random.Random(seed)
        self.variables = dict(variables or {})
        self.events, self.tick = [], 0
        self.reserved = 1
        if code[start] == TRACKS:
            self.reserved |= decode(code, start).args[0] & 0xFFFF
        self.tracks = {0: _Track(0, start)}
        self.looped = False
        while self.tracks:
            steps = 0
            for number in range(16):
                t = self.tracks.get(number)
                while t and not t.wait and self.tracks.get(number) is t:
                    self._step(t)
                    steps += 1
                    if steps > 20000:
                        raise BadCommand('never waits')
                    if t.rounds >= rounds and all(
                            x.rounds >= rounds for x in self.tracks.values()):
                        self.looped = True
                        return
            if not self.tracks or self.tick > max_ticks:
                return
            pause = min(t.wait for t in self.tracks.values())
            self.tick += pause
            for t in self.tracks.values():
                t.wait -= pause

    def _land(self, t, at):
        """Move to `at`; coming back to a place counts as one round."""
        if at in t.landed:
            t.rounds += 1
        t.landed.add(at)
        t.at = at

    def _emit(self, t, kind, *args):
        self.events.append(Event(self.tick, t.number, kind, args))

    def _step(self, t):
        c = decode(self.code, t.at)
        t.at = c.end
        args = list(c.args)
        if c.source == 'random':
            args[-1] = self.random.randint(*sorted(args[-1]))
        elif c.source == 'variable':
            args[-1] = self.variables.get(args[-1], 0)
        if c.conditional and not t.flag:
            return
        op, value = c.op, args[-1] if args else None
        if op < 0x80:
            key = min(127, max(0, op + t.shift))
            length = max(0, value)
            if not t.muted:
                self._emit(t, 'note', key, args[0], length, t.program)
            if t.note_wait:
                t.wait = length or self.open_note
        elif op == REST:
            t.wait = max(0, value)
        elif op == PROGRAM:
            t.program = value & 0xFFFF
        elif op == TRACK:
            if self.reserved >> args[0] & 1 and args[0] != t.number:
                self.tracks[args[0]] = _Track(args[0], value)
        elif op == JUMP:
            self._land(t, value)
        elif op == CALL and len(t.stack) < 3:
            t.stack.append(['call', c.end])
            t.at = value
        elif op == RETURN and t.stack:
            t.at = t.stack.pop()[1]
        elif op == LOOP and len(t.stack) < 3:
            t.stack.append(['loop', c.end, value & 0xFF])
        elif op == LOOP_END and t.stack:
            top = t.stack[-1]
            if top[2] == 0:
                self._land(t, top[1])
            elif top[2] == 1:
                t.stack.pop()
            else:
                top[2] -= 1
                t.at = top[1]
        elif op == END:
            del self.tracks[t.number]
        elif 0xB0 <= op <= 0xBD:
            self._variable(t, op, args[0], value)
        elif op in NAMES and op != TRACKS:
            if op in SIGNED:
                value = (value & 0xFF ^ 0x80) - 0x80
            if op == TRANSPOSE:
                t.shift = value
            elif op == 0xC7:
                t.note_wait = bool(value & 1)
            elif op == 0xD7:
                t.muted = bool(value)
            self._emit(t, NAMES[op], value)

    def _variable(self, t, op, number, value):
        old = self.variables.get(number, 0)
        if op >= 0xB8:
            t.flag = (old == value, old >= value, old > value, old <= value,
                      old < value, old != value)[op - 0xB8]
            return
        if op == 0xB4 and not value:
            return
        new = {0xB0: lambda: value, 0xB1: lambda: old + value,
               0xB2: lambda: old - value, 0xB3: lambda: old * value,
               0xB4: lambda: int(old / value),
               0xB5: lambda: old << value if value >= 0 else old >> -value,
               0xB6: lambda: self.random.randint(min(0, value),
                                                 max(0, value))}[op]()
        self.variables[number] = (new & 0xFFFF ^ 0x8000) - 0x8000

    @property
    def seconds(self):
        return self.time_of(self.tick)

    def tempo_map(self):
        """[(tick, seconds, tempo)] of every tempo change."""
        out = [(0, 0.0, 120)]
        for e in self.events:
            if e.kind == 'tempo' and e.args[0] > 0:
                tick, sec, tempo = out[-1]
                now = sec + (e.tick - tick) * 60 / tempo / TICKS_PER_BEAT
                if e.tick == tick:
                    out.pop()
                out.append((e.tick, now, e.args[0]))
        return out

    def time_of(self, tick, tempos=None):
        at, sec, tempo = [t for t in tempos or self.tempo_map()
                          if t[0] <= tick][-1]
        return sec + (tick - at) * 60 / tempo / TICKS_PER_BEAT


# -- loudness and envelopes ---------------------------------------------------
UPDATES_PER_SECOND = 33513982 / (64 * 2728)     # the driver's timer
SILENCE = -723                                  # tenths of a decibel


def loudness(value):
    """Tenths of a decibel for a 0-127 setting (velocity, volume, sustain)."""
    if value < 2:
        return SILENCE + value
    return round(400 * math.log10(min(value, 127) / 127))


def fall_rate(value):
    """Loss per update, in 1/128 of the above, for a decay or release."""
    if value >= 127:
        return 0xFFFF
    if value == 126:
        return 0x3C00
    return 2 * value + 1 if value < 50 else 0x1E00 // (126 - value)


def attack_factor(value):
    """What remains of the distance to full level after an update, in 1/256.

    The driver has a table for 109 and up; this straight line stays close.
    """
    return 255 - value if value < 109 else 8 * (127 - value)
