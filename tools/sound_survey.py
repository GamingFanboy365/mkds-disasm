#!/usr/bin/env python3
"""Survey the sound archive of one or more Mario Kart DS ROMs.

  sound_survey.py ROM...               counts, and which releases share them
  sound_survey.py ROM... --compare     where two different archives agree
  sound_survey.py ROM --dead           data nothing in the archive can reach
  sound_survey.py ROM --code           tables in the program that pick music
  sound_survey.py ROM --surfaces       sounds chosen by the course surface
  sound_survey.py ROM --names          names, when the archive carries them

The tables behind --code and --surfaces are found by the shape of the code
that uses them, not by address; only the retail releases and the Japanese
trial version have them in this form.
"""
import argparse
import hashlib
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mkds import files, nds, sdat, versions  # noqa: E402


class Release:
    def __init__(self, path):
        with open(path, 'rb') as f:
            image = f.read()
        self.name = versions.identify(hashlib.sha1(image).hexdigest()) \
            or os.path.basename(path)
        self.rom = nds.Rom.parse(image)
        first = len(self.rom.overlays)
        self.path, data = next(
            (self.rom.paths[n], self.rom.files[n - first])
            for n in sorted(self.rom.paths)
            if self.rom.files[n - first][:4] == b'SDAT')
        self.size, self.hash = len(data), hashlib.sha1(data).hexdigest()
        self.archive = sdat.Archive(data)


def spans(numbers):
    """1 2 3 7 -> '1-3, 7'."""
    out = []
    for n in sorted(numbers):
        if out and out[-1][1] == n - 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ', '.join('%d' % a if a == b else '%d-%d' % (a, b)
                     for a, b in out) or 'none'


def title(archive, kind, index):
    names = archive.names[kind]
    name = names[index] if index < len(names) else None
    return '%d %s' % (index, name) if name else str(index)


# -- counts ------------------------------------------------------------------
def overview(releases):
    groups = {}
    for r in releases:
        groups.setdefault(r.hash, []).append(r)
    for shared in groups.values():
        r = shared[0]
        a = r.archive
        print('%s: %s, %d bytes, %s' % (
            ' = '.join(x.name for x in shared), r.path, r.size,
            'with names' if a.symb[0] else 'no names'))
        print('  ' + ', '.join('%d %s' % (len(getattr(a, k)), k)
                               for k in sdat.KINDS))
        for i in range(len(a.seqarc)):
            print('  sequence archive %s: %d entries' % (
                title(a, 'seqarc', i), len(a.sequence_archive(i).entries)))
        waves = [w for i in range(len(a.wavearc)) for w in a.waves(i)]
        print('  %d waves, %d different; formats: %s' % (
            len(waves), len(set(waves)),
            ', '.join(sorted({w.format for w in waves}))))
    return [g[0] for g in groups.values()]


def names(release):
    a = release.archive
    for kind in sdat.KINDS:
        for i, name in enumerate(a.names[kind]):
            print('%s %d %s' % (kind, i, name))
    for n, entries in enumerate(a.arc_names):
        for i, name in enumerate(entries):
            print('seqarc %d entry %d %s' % (n, i, name))


# -- comparison --------------------------------------------------------------
def melody(walk, size=8):
    """The set of runs of `size` pitch steps, in stored order."""
    keys = [c.op for _, c in sorted(walk.commands.items()) if c.op < 0x80]
    steps = [b - a for a, b in zip(keys, keys[1:])]
    runs = (tuple(steps[i:i + size]) for i in range(len(steps) - size + 1))
    return {r for r in runs if any(r)}


SETUP = (sdat.PROGRAM, sdat.JUMP, sdat.CALL, sdat.TRACK, 0xC1, sdat.END)


def commands_of(walk):
    """A short sequence without its instrument, volume and addresses."""
    return tuple((c.op, c.args) for _, c in sorted(walk.commands.items())
                 if c.op not in SETUP)


def compare(old, new):
    a, b = old.archive, new.archive
    print('\n%s against %s' % (old.name, new.name))
    for kind in ('seq', 'seqarc', 'bank', 'wavearc'):
        have = {bytes(b.file_of(kind, i)) for i in range(len(getattr(b, kind)))}
        same = [i for i in range(len(getattr(a, kind)))
                if bytes(a.file_of(kind, i)) in have]
        print('  identical %s files: %s' % (kind, ', '.join(
            title(a, kind, i) for i in same) or 'none'))
    sounds = [{w.data for i in range(len(x.wavearc)) for w in x.waves(i)}
              for x in (a, b)]
    print('  waves with the same samples: %d of %d and %d' % (
        len(sounds[0] & sounds[1]), len(sounds[0]), len(sounds[1])))
    tunes = [melody(b.sequence(i).walk()) for i in range(len(b.seq))]
    met = set()
    print('  music by melody (share of matching runs):')
    for i in range(len(a.seq)):
        runs = melody(a.sequence(i).walk())
        score, best = max((len(runs & t) / max(1, min(len(runs), len(t))), j)
                          for j, t in enumerate(tunes))
        if score >= .1:
            met.add(best)
        print('    %-32s %s' % (title(a, 'seq', i), '%-28s %3d%%' % (
            title(b, 'seq', best), 100 * score) if score >= .1 else 'none'))
    print('    %s sequences without a match in %s: %s' % (
        new.name, old.name, spans(set(range(len(b.seq))) - met)))
    big = max(range(len(b.seqarc)),
              key=lambda n: len(b.sequence_archive(n).entries))
    index = {}
    for i, w in b.sequence_archive(big).walks().items():
        index.setdefault(commands_of(w), []).append(i)
    for n in range(len(a.seqarc)):
        hits = []
        for i, w in a.sequence_archive(n).walks().items():
            key = commands_of(w)
            if len(key) > 1 and key in index:
                hits.append((a.arc_names[n][i] if a.arc_names else str(i),
                             index[key]))
        print('  sequence archive %s: %d entries reappear in %s archive %d'
              % (title(a, 'seqarc', n), len(hits), new.name, big))
        for name, found in hits:
            print('    %-28s %s' % (name, spans(found)))


# -- dead content ------------------------------------------------------------
def padding(data):
    """True for a lone end command and alignment."""
    return not data.strip(b'\0').strip(b'\xFF')


def tone_users(archive):
    """{(wave archive, wave)} of all tones in all banks."""
    return {(info.wavearcs[slot], wave)
            for i, info in enumerate(archive.bank) if info
            for slot, wave in archive.bank_file(i).waves()}


def note_faults(archive, bank, walk):
    """(programs the bank lacks, {(program, key)} outside a drum set)."""
    if bank >= len(archive.bank) or archive.bank[bank] is None:
        return sorted(p for p in walk.programs if p is not None), []
    b = archive.bank_file(bank)
    lost = {p for p in walk.programs if p is not None and p not in b.programs}
    keys = {(p, k) for p, k in walk.notes
            if p in b.programs and k is not None and b.tone(p, k) is None}
    return sorted(lost), sorted(keys)


def dead(release):
    a = release.archive
    print('%s: what the archive itself never reaches' % release.name)
    print('files no entry names: %s' % spans(
        i for i, users in a.file_users().items() if not users))
    used = {s.bank for s in a.seq if s}
    for n in range(len(a.seqarc)):
        used |= {e.bank for e in a.sequence_archive(n).entries if e}
    print('banks no sequence names: %s' % spans(
        set(range(len(a.bank))) - used))
    linked = {w for b in a.bank if b for w in b.wavearcs}
    print('wave archives no bank names: %s' % ', '.join(
        '%s (%d waves)' % (title(a, 'wavearc', i), len(a.waves(i)))
        for i in range(len(a.wavearc)) if i not in linked))
    tones = tone_users(a)
    for i in sorted(linked - {sdat.NONE16}):
        idle = [w for w in range(len(a.waves(i))) if (i, w) not in tones]
        if idle:
            print('waves no instrument uses: archive %s: %s' % (
                title(a, 'wavearc', i), spans(idle)))
    for i in range(len(a.seq)):
        s, walk = a.sequence(i), a.sequence(i).walk()
        report('sequence ' + title(a, 'seq', i), a, a.seq[i].bank, walk)
        for at, end in sdat.gaps(s.code, [walk]):
            if not padding(s.code[at:end]):
                print('sequence %s: %d bytes unreachable at %#x' % (
                    title(a, 'seq', i), end - at, at))
    for n in range(len(a.seqarc)):
        arc, walks = a.sequence_archive(n), a.sequence_archive(n).walks()
        head = 'sequence archive %d ' % n
        for i, walk in walks.items():
            name = a.arc_names[n][i] if a.arc_names else ''
            who = '%sentry %d%s' % (head, i, name and ' ' + name)
            report(who, a, arc.entries[i].bank, walk)
            if not walk.notes:
                print('%s: plays no note' % who)
            if walk.unopened:
                print('%s: starts tracks it never reserved: %s' % (
                    who, spans(walk.unopened)))
        for at, end in sdat.gaps(arc.code, walks.values()):
            if padding(arc.code[at:end]):
                continue
            before = [i for i, w in walks.items() if at in {
                c.end for c in w.commands.values()}]
            print('%s%d bytes unreachable at %#x, after entry %s' % (
                head, end - at, at, spans(before)))


def report(who, archive, bank, walk):
    lost, keys = note_faults(archive, bank, walk)
    if lost:
        print('%s: bank %d has no program %s' % (who, bank, spans(lost)))
    if keys:
        print('%s: keys outside drum set %s: %s' % (
            who, spans({p for p, _ in keys}), spans({k for _, k in keys})))


# -- tables in the program ---------------------------------------------------
class Program:
    def __init__(self, module):
        self.base, self.data = module.base, module.data

    def words(self, at, count):
        return struct.unpack_from('<%dI' % count, self.data, at - self.base)

    def find_words(self, *words):
        """Addresses where these words stand in a row; None matches any."""
        first = struct.pack('<I', words[0])
        at = self.data.find(first)
        while at >= 0:
            if not at % 4 and at + 4 * len(words) <= len(self.data):
                got = self.words(self.base + at, len(words))
                if all(w is None or w == g for w, g in zip(words, got)):
                    yield self.base + at
            at = self.data.find(first, at + 1)

    def string(self, at):
        at -= self.base
        if 0 <= at < len(self.data):
            raw = self.data[at:self.data.find(b'\0', at)]
            if raw and all(0x20 < c < 0x7F for c in raw):
                return raw.decode()
        return None

    def branch(self, at):
        word, = self.words(at, 1)
        return at + 8 + 4 * ((word & 0xFFFFFF ^ 0x800000) - 0x800000)


def course_music(program):
    """(function, record table, {course number: record number}).

    The function is a switch on 0x36 courses: compare, load the default
    record number, jump into a list of branches, each to a one-line case.
    """
    for at in program.find_words(0xE3500035, 0xE3A0C036, 0x908FF100):
        cases = {}
        for course in range(0x36):
            word, = program.words(program.branch(at + 16 + 4 * course), 1)
            if word & 0xFFFFF000 == 0xE3A0C000:         # mov ip, #record
                cases[course] = word & 0xFF
        for here in range(at + 0x100, at + 0x300, 4):
            word, = program.words(here, 1)
            if word & 0xFFFFF000 == 0xE59F0000:         # ldr r0, =table
                table, = program.words(here + 8 + (word & 0xFFF), 1)
                return at, table, cases
    return None


def course_names(program, count):
    """(table, names): eight bytes per course, the name pointer first."""
    at = program.data.find(b'\0old_yoshi_gc\0') + 1
    for ref in program.find_words(program.base + at):
        table = ref - 8                 # this course is number 1
        return table, [program.string(program.words(table + 8 * i, 1)[0]) or ''
                       for i in range(count)]
    return None, [''] * count


def jingles(program):
    """The race-mode table, found from the code that loads its six words."""
    for at in program.find_words(0xE3A00018, 0xE0251097):   # 24 * mode + table
        word, = program.words(at - 4, 1)
        return program.words(at + 4 + (word & 0xFFF), 1)[0]
    return None


def code(release):
    program = Program(release.rom.modules9[0])
    found = course_music(program)
    if not found:
        print('%s: no course switch of the known shape' % release.name)
        return
    function, table, cases = found
    label, course = course_names(program, 0x36)
    print('%s: course number to music record: function %08x' % (
        release.name, function))
    print('music records (4 bytes: ?, sequence, bank, bank): %08x' % table)
    print('course names: %08x' % label if label else 'course names: not found')
    show = lambda v: '-' if v == 0xFF else str(v)       # noqa: E731
    for number in range(0x36):
        if number in cases:
            r = program.data[table - program.base + 4 * cases[number]:][:4]
            print('  course %2d %-18s record %2d  sequence %2s  banks %s %s'
                  % (number, course[number], cases[number], *map(show, r[1:])))
        else:
            print('  course %2d %-18s no record' % (number, course[number]))
    at = jingles(program)
    if at:
        print('race jingles by mode (24 bytes each): %08x' % at)
        for mode in range(-1, 6):
            print('  mode %2d: %s' % (mode, ' '.join(
                map(show, program.words(at + 24 * mode, 6)))))


ROWS, WIDTH = ('driving', 'slipping', 'landing', 'braking'), 19


def surface_tables(program):
    """(index table, sound table) used by the surface sound function."""
    for at in program.find_words(0x159F201C, 0x13A01026):   # 38 bytes a row
        return (program.words(at + 0x20, 1)[0], program.words(at + 0x24, 1)[0])
    return None


def surfaces(release):
    program = Program(release.rom.modules9[0])
    found = surface_tables(program)
    if not found:
        print('%s: no surface table of the known shape' % release.name)
        return
    index_at, sound_at = found
    half = lambda at, n: struct.unpack_from(            # noqa: E731
        '<%dH' % n, program.data, at - program.base)
    print('%s: surface type and variant to column: %08x; sounds: %08x' % (
        release.name, index_at, sound_at))
    rows = [half(sound_at + 2 * WIDTH * i, WIDTH) for i in range(len(ROWS))]
    text = {0xFFFF: '-', 0xFFD0: 'steps A', 0xFFD1: 'steps B'}
    for name, row in zip(ROWS, rows):
        print('  %-9s %s' % (name, ' '.join(
            text.get(v, str(v)).replace(' ', '') for v in row)))
    print('surfaces in the course files with no slipping sound, or a column '
          'past the end of the rows:')
    for path, data in files.walk(files.rom_files(release.rom)):
        if not path.endswith('.kcl'):
            continue
        # sixteen-byte triangles sit between the third and fourth blocks; the
        # last half-word holds the type (bits 8-12) and variant (bits 5-7)
        start, end = struct.unpack_from('<2I', data, 8)
        count = {}
        for at in range(start + 16, end, 16):
            word, = struct.unpack_from('<H', data, at + 14)
            pair = word >> 8 & 31, word >> 5 & 7
            count[pair] = count.get(pair, 0) + 1
        for (kind, variant), n in sorted(count.items()):
            column, = half(index_at + 16 * kind + 2 * variant, 1)
            if column == WIDTH + 1 or \
                    column < WIDTH and rows[1][column] != 0xFFFF:
                continue            # 20 marks surfaces without any sound
            print('  %-52s type %2d variant %d column %2d: %d triangles' % (
                path, kind, variant, column, n))


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument('roms', nargs='+', metavar='ROM')
    for flag in ('compare', 'dead', 'code', 'surfaces', 'names'):
        p.add_argument('--' + flag, action='store_true')
    args = p.parse_args()
    releases = [Release(path) for path in args.roms]
    if not (args.dead or args.code or args.surfaces or args.names):
        distinct = overview(releases)
        if args.compare:
            if len(distinct) < 2:
                sys.exit('nothing to compare: all archives are the same')
            distinct.sort(key=lambda r: r.size)
            compare(distinct[0], distinct[1])
        return
    for r in releases:
        for flag, run in (('names', names), ('dead', dead), ('code', code),
                          ('surfaces', surfaces)):
            if getattr(args, flag):
                run(r)


if __name__ == '__main__':
    main()
