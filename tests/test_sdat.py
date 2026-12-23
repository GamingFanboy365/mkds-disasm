"""Tests for the sound archive reader and extractor, on made-up data."""
import json
import os
import struct
import sys
import tempfile
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
import extract_sound  # noqa: E402
from mkds import sdat  # noqa: E402

TONE = (0, 0, 60, 127, 127, 127, 127, 64)       # wave, slot, key, ADSR, pan


def u16(*v):
    return struct.pack('<%dH' % len(v), *v)


def u32(*v):
    return struct.pack('<%dI' % len(v), *v)


def packed(magic, body, lead=b''):
    """A sound file with one DATA block; `lead` is counted in the block."""
    head = magic + u16(0xFEFF, 0x100) + u32(0x18 + len(body)) + u16(16, 1)
    return head + b'DATA' + u32(8 + len(body)) + body


def sseq(code):
    return packed(b'SSEQ', u32(0x1C) + code)


def ssar(entries, code):
    table = b''.join(struct.pack('<IH4B2x', *e) for e in entries)
    return packed(b'SSAR', u32(0x20 + len(table), len(entries)) + table + code)


def sbnk(slots):
    """slots: list of None or (kind, body)."""
    at, table, bodies = 0x3C + 4 * len(slots), b'', b''
    for slot in slots:
        if slot is None:
            table += u32(0)
            continue
        kind, body = slot
        table += u32(kind | at + len(bodies) << 8)
        bodies += body
    return packed(b'SBNK', bytes(32) + u32(len(slots)) + table + bodies)


def wave_block(kind, loops, rate, first, rest, data):
    return struct.pack('<2B3HI', kind, loops, rate, 0, first, rest) + data


def swar(blocks):
    at, table = 0x3C + 4 * len(blocks), b''
    for b in blocks:
        table += u32(at)
        at += len(b)
    return packed(b'SWAR', bytes(32) + u32(len(blocks)) + table
                  + b''.join(blocks))


def tone(**change):
    names = ('wave', 'slot', 'key', 'attack', 'decay', 'sustain', 'release',
             'pan')
    return struct.pack('<2H6B', *(change.get(n, v)
                                  for n, v in zip(names, TONE)))


def archive(names=True):
    song = bytes([0xFE, 3, 0, 0x93, 1, 14, 0, 0,        # two tracks
                  0x81, 0, 60, 100, 48, 0xFF,
                  0x81, 5, 0x40, 90, 24, 0xFF, 0x3C, 1, 1, 0xFF])
    effects = bytes([62, 127, 12, 0xFF, 0x94, 4, 0, 0])
    waves = swar([wave_block(1, 1, 8000, 1, 1, struct.pack('<4h', 0, 100,
                                                           -100, 50))])
    bank = sbnk([(1, tone())])
    files = [sseq(song), ssar([(0, 0, 127, 64, 64, 0), (4, 0, 9, 64, 64, 0)],
                              effects), bank, waves]
    tables = [
        [struct.pack('<IH4B2x', 0, 0, 127, 64, 64, 0)], [u32(1)],
        [u32(2) + u16(0, 0xFFFF, 0xFFFF, 0xFFFF)], [u32(3)],
        [struct.pack('<BxHI', 1, 0, 0)],
        [u32(2) + struct.pack('<2B2xI', 0, 7, 0) + struct.pack(
            '<2B2xI', 3, 8, 0)], [], []]
    info, heads = b'', []
    for rows in tables:
        at = 0x40 + len(info)
        heads.append(at)
        offs, body = [], b''
        for row in rows:
            offs.append(at + 4 + 4 * len(rows) + len(body))
            body += row
        info += u32(len(rows), *offs) + body
    info = b'INFO' + u32(0x40 + len(info)) + u32(*heads) + bytes(24) + info
    symb = b''
    if names:
        # lists first, then the strings
        lists = [['SONG'], None, ['BANK'], ['WAVES'], [], [], [], []]
        body, heads, base = b'', [], 0x40
        text = b'SONG\0FX\0ONE\0TWO\0BANK\0WAVES\0'
        where = {w: text.index(w.encode() + b'\0') for w in
                 ('SONG', 'FX', 'ONE', 'TWO', 'BANK', 'WAVES')}
        size = 4 * 8 + 4 * 3 + 8 + 12
        start = base + size
        for i, group in enumerate(lists):
            heads.append(base + len(body))
            if i == 1:
                sub = base + len(body) + 12
                body += u32(1, start + where['FX'], sub)
                body += u32(2, start + where['ONE'], start + where['TWO'])
            else:
                body += u32(len(group), *(start + where[g] for g in group))
        body = body.ljust(size, b'\0')
        assert len(body) == size
        symb = b'SYMB' + u32(0x40 + size + len(text)) + u32(*heads) \
            + bytes(24) + body + text
    at_symb = 0x40
    at_info = at_symb + len(symb)
    at_fat = at_info + len(info)
    at_file = at_fat + 12 + 16 * len(files)
    fat, body, at = b'', b'', at_file + 16
    for f in files:
        fat += u32(at, len(f), 0, 0)
        body += f
        at += len(f)
    fat = b'FAT ' + u32(12 + len(fat), len(files)) + fat
    head = b'SDAT' + u16(0xFEFF, 0x100) + u32(at) + u16(0x40, 4)
    head += u32(at_symb if names else 0, len(symb), at_info, len(info),
                at_fat, len(fat), at_file, 16 + len(body))
    return head.ljust(0x40, b'\0') + symb + info + fat \
        + b'FILE' + u32(16 + len(body), len(files), 0) + body


class ArchiveTest(unittest.TestCase):
    def test_tables_and_names(self):
        a = sdat.Archive(archive())
        self.assertEqual(a.seq[0].bank, 0)
        self.assertEqual(a.names['seq'], ['SONG'])
        self.assertEqual(a.names['wavearc'], ['WAVES'])
        self.assertEqual(a.arc_names, [['ONE', 'TWO']])
        self.assertEqual([(g.kind, g.index) for g in a.group[0]],
                         [('seq', 0), ('seqarc', 0)])
        self.assertEqual(a.bank[0].wavearcs, (0, 65535, 65535, 65535))
        self.assertTrue(all(a.file_users().values()))

    def test_without_names(self):
        a = sdat.Archive(archive(names=False))
        self.assertEqual(a.names['seq'], [])
        self.assertEqual(len(a.seq), 1)


class WaveTest(unittest.TestCase):
    def test_pcm(self):
        waves = sdat.read_waves(swar([
            wave_block(0, 0, 8000, 0, 1, bytes([0, 1, 0x80, 0xFF])),
            wave_block(1, 1, 8000, 1, 1, struct.pack('<4h', 1, 2, 3, -4))]))
        self.assertEqual(list(sdat.decode_wave(waves[0])),
                         [0, 256, -32768, -256])
        self.assertEqual(list(sdat.decode_wave(waves[1])), [1, 2, 3, -4])
        self.assertEqual((waves[1].loop_start, waves[1].samples), (2, 4))

    def test_adpcm(self):
        data = struct.pack('<hBx', 1000, 0) + bytes([0x74, 0x0F, 0, 0])
        w, = sdat.read_waves(swar([wave_block(2, 1, 8000, 1, 1, data)]))
        out = list(sdat.decode_wave(w))
        self.assertEqual((w.loop_start, w.samples, len(out)), (0, 8, 8))
        # step 7: nibble 4 adds 0 + 7, and the index moves up by 2 to step 9
        self.assertEqual(out[0], 1007)
        # nibble 7 adds 1 + 2 + 4 + 9; the index moves by 8 to step 19
        self.assertEqual(out[1], 1023)
        # nibble 15 subtracts 2 + 4 + 9 + 19
        self.assertEqual(out[2], 989)

    def test_adpcm_limits(self):
        data = struct.pack('<hBx', 32000, 88) + b'\x77' * 4
        self.assertEqual(max(sdat.decode_adpcm(data)), 32767)
        data = struct.pack('<hBx', -32000, 88) + b'\xFF' * 4
        self.assertEqual(min(sdat.decode_adpcm(data)), -32767)


class BankTest(unittest.TestCase):
    def test_kinds(self):
        drums = bytes([40, 41]) + b''.join(
            u16(k) + tone(wave=k) for k in (1, 5))
        split = bytes([50, 127, 0, 0, 0, 0, 0, 0]) + b''.join(
            u16(1) + tone(wave=w) for w in (8, 9))
        b = sdat.Bank(sbnk([(1, tone(wave=3)), None, (16, drums),
                            (17, split), (2, tone(wave=2))]))
        self.assertEqual(sorted(b.programs), [0, 2, 3, 4])
        self.assertEqual(b.tone(0, 99).wave, 3)
        self.assertIsNone(b.tone(1, 60))
        self.assertEqual(b.tone(2, 40).wave, 1)
        self.assertIsNone(b.tone(2, 41))        # a null tone
        self.assertIsNone(b.tone(2, 39))
        self.assertEqual((b.tone(3, 50).wave, b.tone(3, 51).wave), (8, 9))
        self.assertEqual(b.tone(4, 60).type, 'pulse')
        self.assertEqual(b.waves(), {(0, 3), (0, 1), (0, 8), (0, 9)})


class CommandTest(unittest.TestCase):
    def test_decode(self):
        c = sdat.decode(bytes([60, 100, 0x81, 0x00]), 0)
        self.assertEqual((c.args, c.end), ((100, 128), 4))
        c = sdat.decode(bytes([0xA2, 0xA0, 0x81, 1, 0, 5, 0]), 0)
        self.assertEqual((c.op, c.args, c.conditional, c.source),
                         (0x81, ((1, 5),), True, 'random'))
        c = sdat.decode(bytes([0xB0, 3, 0xFE, 0xFF]), 0)
        self.assertEqual(sdat.describe(c), 'set var3 -2')
        c = sdat.decode(bytes([0xA1, 60, 90, 7]), 0)
        self.assertEqual(sdat.describe(c), 'note C4 vel=90 len=var7')
        for bad in (b'\x82', b'\x3C', b'\x94\x00'):
            with self.assertRaises(sdat.BadCommand):
                sdat.decode(bad, 0)

    def test_walk(self):
        code = bytes([0x81, 2, 0xC3, 0xFF, 0x95, 14, 0, 0,      # call 14
                      0x81, 4, 60, 1, 1, 0xFF,
                      64, 1, 1, 0xFD,
                      70, 1, 1, 0xFF])
        w = sdat.Walk(code, 0)
        self.assertEqual(w.notes, {(2, 63), (4, 59)})
        self.assertEqual(w.bad, [])
        self.assertEqual(sdat.gaps(code, [w]), [(18, 22)])

    def test_walk_needs_reserved_tracks(self):
        code = bytes([0x93, 1, 6, 0, 0, 0xFF, 60, 1, 1, 0xFF])
        w = sdat.Walk(code, 0)
        self.assertEqual((w.unopened, w.notes), ({1}, set()))
        w = sdat.Walk(bytes([0xFE, 2, 0, 0x93, 1, 9, 0, 0, 0xFF])
                      + code[6:], 0)
        self.assertEqual((w.unopened, w.notes), (set(), {(0, 60)}))


class PerformanceTest(unittest.TestCase):
    def notes(self, code, **options):
        p = sdat.Performance(bytes(code), **options)
        return p, [(e.tick, e.args[0]) for e in p.events if e.kind == 'note']

    def test_loops(self):
        p, notes = self.notes([0xD4, 3, 60, 1, 10, 0xFC, 62, 1, 5, 0xFF])
        self.assertEqual(notes, [(0, 60), (10, 60), (20, 60), (30, 62)])
        self.assertEqual((p.tick, p.looped), (35, False))
        p, notes = self.notes([60, 1, 10, 0x94, 0, 0, 0], rounds=2)
        self.assertTrue(p.looped)
        self.assertGreaterEqual(len(notes), 2)

    def test_variables(self):
        code = [0xB0, 0, 2, 0, 0xB1, 0, 3, 0, 0xB8, 0, 5, 0,
                0xA2, 60, 1, 1, 0xB8, 0, 9, 0, 0xA2, 61, 1, 1, 0xFF]
        self.assertEqual(self.notes(code)[1], [(0, 60)])
        code = [0xA1, 0x81, 7, 60, 1, 1, 0xFF]
        p, _ = self.notes(code, variables={7: 33})
        self.assertEqual(p.events[-1].args[3], 33)

    def test_endless_without_rest(self):
        with self.assertRaises(sdat.BadCommand):
            sdat.Performance(bytes([0x94, 0, 0, 0]), rounds=10 ** 9)

    def test_time(self):
        p, _ = self.notes([0xE1, 60, 0, 0x80, 48, 0xE1, 120, 0, 0x80, 48,
                           0xFF])
        self.assertAlmostEqual(p.seconds, 1.5)

    def test_levels(self):
        self.assertEqual([sdat.loudness(v) for v in (0, 127)], [-723, 0])
        self.assertEqual(sdat.fall_rate(127), 0xFFFF)
        self.assertLess(sdat.fall_rate(10), sdat.fall_rate(100))


def chunks(data, at, end):
    while at < end:
        tag, size = struct.unpack_from('<4sI', data, at)
        yield tag, data[at + 8:at + 8 + size]
        at += 8 + size + (size & 1)


class OutputTest(unittest.TestCase):
    def setUp(self):
        self.archive = sdat.Archive(archive())

    def test_wav(self):
        data = extract_sound.wave_to_wav(self.archive.waves(0)[0])
        parts = dict(chunks(data, 12, len(data)))
        self.assertEqual(struct.unpack('<4h', parts[b'data']),
                         (0, 100, -100, 50))
        self.assertEqual(struct.unpack_from('<2I', parts[b'smpl'], 44), (2, 3))
        self.assertEqual(struct.unpack_from('<I', data, 4)[0], len(data) - 8)

    def test_midi(self):
        p = sdat.Performance(self.archive.sequence(0).code)
        data = extract_sound.midi(p, 'x')
        self.assertEqual(data[:14], b'MThd' + struct.pack('>I3H', 6, 1, 3, 48))
        self.assertIn(bytes([0x90, 60, 100]), data)
        self.assertIn(bytes([0xC1, 5]), data)
        self.assertIn(bytes([48, 0x80, 60, 0]), data)       # 48 ticks later
        self.assertEqual(extract_sound.varlen(0x4000), b'\x81\x80\x00')

    def test_soundfont(self):
        source = extract_sound.SampleSource(self.archive)
        data = extract_sound.soundfont(self.archive, 0, source, 'bank')
        lists = [body for tag, body in chunks(data, 12, len(data))]
        self.assertEqual([b[:4] for b in lists], [b'INFO', b'sdta', b'pdta'])
        parts = dict(chunks(lists[2], 4, len(lists[2])))
        sizes = {b'phdr': 38, b'pbag': 4, b'pmod': 10, b'pgen': 4,
                 b'inst': 22, b'ibag': 4, b'imod': 10, b'igen': 4,
                 b'shdr': 46}
        for tag, size in sizes.items():
            self.assertEqual(len(parts[tag]) % size, 0, tag)
        self.assertEqual(len(parts[b'phdr']), 2 * 38)

    def test_render(self):
        a = self.archive
        p = sdat.Performance(a.sequence(0).code)
        data = extract_sound.render(a, a.seq[0], p,
                                    extract_sound.SampleSource(a), 4000, 1)
        parts = dict(chunks(data, 12, len(data)))
        self.assertTrue(any(parts[b'data']))

    def test_jobs(self):
        args = types.SimpleNamespace(rounds=1, render=False)
        made = {j.path: list(j.make())
                for j in extract_sound.jobs(self.archive, args)}
        self.assertEqual(sorted(made), [
            'bank/000_BANK', 'seq/000_SONG', 'seqarc/000_FX/000_ONE',
            'seqarc/000_FX/001_TWO', 'wave/000_WAVES/000'])
        text = dict(made['seq/000_SONG'])['.txt'].decode()
        self.assertIn('note C4 vel=100 len=48', text)
        self.assertIn('?', text)                # the unreachable last note
        bank = json.loads(dict(made['bank/000_BANK'])['.json'])
        self.assertEqual(bank['programs']['0']['regions'][0]['wave_archive'],
                         0)

    def test_patterns(self):
        self.assertTrue(extract_sound.wanted('seq/000_A', 'seq/*'))
        self.assertTrue(extract_sound.wanted('seq/000_A', '000'))
        self.assertFalse(extract_sound.wanted('seq/000_A', 'bank/*'))

    def test_bad_input(self):
        with tempfile.NamedTemporaryFile(suffix='.nds', delete=False) as f:
            f.write(bytes(0x4000))
        try:
            with self.assertRaises((SystemExit, struct.error, IndexError,
                                    ValueError)):
                extract_sound.main([f.name, '--list'])
        finally:
            os.unlink(f.name)


if __name__ == '__main__':
    unittest.main()
