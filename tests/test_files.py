"""Checks of the data file readers on made-up files; no game image needed."""
import json
import os
import random
import struct
import sys
import tempfile
import types
import unittest
import xml.dom.minidom

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
import extract_data                                            # noqa: E402
from mkds import files                                         # noqa: E402


def pack(data):
    """A plain greedy packer, only good enough to test the unpacker."""
    out = bytearray(b'\x10' + len(data).to_bytes(3, 'little'))
    at = 0
    while at < len(data):
        flags, body = 0, bytearray()
        for bit in range(8):
            if at >= len(data):
                break
            best, back = 0, 0
            for d in range(1, min(at, 64) + 1):
                n = 0
                while n < 18 and at + n < len(data) \
                        and data[at + n] == data[at + n - d]:
                    n += 1
                if n > best:
                    best, back = n, d
            if best >= 3:
                flags |= 0x80 >> bit
                body += bytes([best - 3 << 4 | back - 1 >> 8, back - 1 & 255])
                at += best
            else:
                body.append(data[at])
                at += 1
        out.append(flags)
        out += body
    return bytes(out)


def archive(tree):
    """Build an archive from {name: bytes, or a dict for a directory}."""
    order, tables = [], []

    def place(node, parent):
        number = len(tables)
        tables.append(None)
        own = len(order)
        order.extend(v for v in node.values() if not isinstance(v, dict))
        text = b''
        for name, value in node.items():
            if not isinstance(value, dict):
                text += bytes([len(name)]) + name.encode()
        for name, value in node.items():
            if isinstance(value, dict):
                child = place(value, number)
                text += bytes([0x80 | len(name)]) + name.encode() \
                    + struct.pack('<H', 0xF000 | child)
        tables[number] = (text + b'\0', own, parent)
        return number
    place(tree, 0)
    head, names = b'', b''
    for text, first, parent in tables:
        head += struct.pack('<IHH', 8 * len(tables) + len(names), first,
                            0xF000 | parent if head else len(tables))
        names += text
    spots, body = b'', b''
    for item in order:
        spots += struct.pack('<2I', len(body), len(body) + len(item))
        body += item + bytes(-len(item) % 4)
    parts = b''
    for tag, data in ((b'BTAF', struct.pack('<I', len(order)) + spots),
                      (b'BTNF', head + names), (b'GMIF', body)):
        data += bytes(-len(data) % 4)
        parts += tag + struct.pack('<I', len(data) + 8) + data
    return b'NARC' + struct.pack('<2HI2H', 0xFFFE, 0x100, 16 + len(parts),
                                 16, 3) + parts


def messages(texts, wide=True):
    info, body = b'', b'\0\0'
    for t in texts:
        info += struct.pack('<I', 0 if t is None else len(body))
        if t is not None:
            body += t if isinstance(t, bytes) else (
                (t + '\0').encode('utf-16-le' if wide else 'shift_jis'))
    parts = b'INF1' + struct.pack('<I2HI', len(info) + 16, len(texts), 4, 0) \
        + info + b'DAT1' + struct.pack('<I', len(body) + 8) + body
    return b'MESGbmg1' + struct.pack('<2IB15x', len(parts) + 32, 2,
                                     2 if wide else 1) + parts


def fixed(*values):
    return struct.pack('<%di' % len(values), *(int(v * 4096) for v in values))


def course_map(sections, version=0x25):
    offsets, body = b'', b''
    for tag, records in sections:
        offsets += struct.pack('<I', len(body))
        body += tag
        if tag != b'STAG':
            body += struct.pack('<2H', len(records), 0)
        body += b''.join(records)
    return b'NKMD' + struct.pack('<2H', version, 8 + len(offsets)) \
        + offsets + body


def small_map():
    thing = fixed(10, 0, 20, 0, 90, 0, 1, 1, 1) + struct.pack(
        '<Hh5I', 101, 0, 1, 2, 3, 4, 1)
    start = fixed(0, 0, 0, 0, 90, 0) + struct.pack('<2h', -1, -1)
    gate = fixed(-5, 0, 5, 0, 0, 1, 30) + struct.pack('<3hBB', 0, 0, 0, 0, 0)
    link = struct.pack('<2H6b2B', 0, 2, 0, -1, -1, 0, -1, -1, 0, 0)
    point = [fixed(x, 0, x * 2, 10) + bytes(4) for x in (1, 50)]
    path = [fixed(x, 0, 5) + struct.pack('<H3h', x, 0, 0, 0)
            for x in range(3)]
    return course_map([
        (b'OBJI', [thing]), (b'PATH', [bytes([0, 1, 3, 0])]),
        (b'POIT', path), (b'STAG', [struct.pack('<2H36x', 7, 3)]),
        (b'KTPS', [start]), (b'CPOI', [gate]), (b'IPOI', point),
        (b'IPAT', [link]), (b'CAME', [])])


class Packed(unittest.TestCase):
    def test_round_trip(self):
        rng = random.Random(5)
        for size in (1, 7, 8, 9, 200, 1500):
            data = bytes(rng.choice(b'ab\0\x10') for _ in range(size))
            self.assertEqual(files.unlz(pack(data)), data)
        self.assertEqual(files.unlz(pack(b'x' * 300)), b'x' * 300)

    def test_bad_input(self):
        with self.assertRaises(ValueError):
            files.unlz(b'\x11\0\0\0\0')
        with self.assertRaises(ValueError):
            files.unlz(b'\x10\x08\0\0\x80\x00\x05')


class Archives(unittest.TestCase):
    tree = {'a.bin': b'first', 'sub': {'b.bin': b'second!',
                                       'deep': {'c.bin': b''}}, 'z': b'last'}

    def test_names_and_contents(self):
        want = {'a.bin': b'first', 'z': b'last', 'sub/b.bin': b'second!',
                'sub/deep/c.bin': b''}
        raw = archive(self.tree)
        self.assertEqual(dict(files.read_archive(raw)), want)
        self.assertTrue(files.is_packed(pack(raw)))
        self.assertEqual(dict(files.read_archive(pack(raw))), want)

    def test_nested(self):
        outer = archive({'in.carc': pack(archive(self.tree)), 'x': b'1'})
        flat = dict(files.walk({'d/o.carc': pack(outer), 'y': b'2'}))
        self.assertEqual(flat['d/o.carc:in.carc:sub/b.bin'], b'second!')
        self.assertEqual(flat['y'], b'2')
        self.assertEqual(len(flat), 6)


class Messages(unittest.TestCase):
    def test_wide(self):
        control = 'A'.encode('utf-16-le') + struct.pack('<H', 0x1A) \
            + bytes([6, 1, 2, 3]) + 'B\0'.encode('utf-16-le')
        self.assertEqual(files.read_messages(messages(
            ['one', None, 'zwei\n\u30ab', control])),
            ['one', None, 'zwei\n\u30ab', 'A{06010203}B'])

    def test_bytes(self):
        self.assertEqual(files.read_messages(messages(['abc'], False)),
                         ['abc'])


class Maps(unittest.TestCase):
    def test_sections(self):
        m = files.CourseMap(small_map())
        self.assertEqual(m.version, 0x25)
        self.assertEqual((m['OBJI'].count, m['OBJI'].size), (1, 60))
        self.assertEqual((m['STAG'].count, m['STAG'].size), (1, 40))
        self.assertIn('CAME', m)
        self.assertNotIn('AREA', m)
        rec = files.read_fields(files.MAP_FIELDS['OBJI'],
                                m['OBJI'].records[0])
        self.assertEqual(rec['position'], [10, 0, 20])
        self.assertEqual((rec['object'], rec['route']), (101, 0))
        self.assertEqual(rec['settings'], [1, 0, 2, 0, 3, 0, 4])
        self.assertEqual((rec['groups'], rec['time_trials']), (0, 1))

    def test_layout_sizes(self):
        want = dict(OBJI=60, PATH=4, POIT=20, STAG=40, KTPS=28, KTP2=28,
                    KTPC=28, KTPM=28, KTPJ=32, CPOI=36, CPAT=12, IPAT=12,
                    EPAT=12, IPOI=20, EPOI=24, MEPO=24, MEPA=20, AREA=72,
                    CAME=76)
        self.assertEqual(set(want), set(files.MAP_FIELDS))
        for tag, size in want.items():
            rec = files.read_fields(files.MAP_FIELDS[tag], bytes(size))
            self.assertNotIn('rest', rec, tag)
            self.assertIn('rest', files.read_fields(
                files.MAP_FIELDS[tag], bytes(size + 1)), tag)
            self.assertEqual(len(rec), len(files.MAP_FIELDS[tag].split()))

    def test_drawing(self):
        text = extract_data.readable('data/Course/x.carc:course_map.nkm',
                                     small_map(), {})
        doc = xml.dom.minidom.parseString(text['.svg'])
        ids = {g.getAttribute('id') for g in doc.getElementsByTagName('g')}
        self.assertEqual(ids, {'checkpoints', 'item-route', 'paths',
                               'starts', 'objects'})
        self.assertEqual(json.loads(text['.json'])['sections']['STAG'][0]
                         ['laps_or_seconds'], 3)

    def test_empty_map(self):
        text = extract_data.draw_map('none', {'OBJI': []})
        xml.dom.minidom.parseString(text)


class Tables(unittest.TestCase):
    def test_item_odds(self):
        data = bytes([2, 2, 3, 1, 2, 3, 4, 5, 6, 1, 1, 9])
        self.assertEqual(files.item_odds(data),
                         [[[1, 2], [3, 4], [5, 6]], [[9]]])

    def test_points_and_times(self):
        data = b'NKPT' + struct.pack('<I8B', 16, 9, 7, 5, 3, 2, 1, 0, 0)
        self.assertEqual(files.rank_points(data), [[9, 7, 5, 3, 2, 1, 0, 0]])
        with self.assertRaises(ValueError):
            files.rank_points(data + b'\0')
        data = b'NKTT' + struct.pack('<I14H', 36, *range(10), 4, 60, 30, 15)
        self.assertEqual(files.rank_times(data), (
            list(range(10)), [dict(course=4, seconds=[1.0, 0.5, 0.25])]))
        self.assertEqual(files.staff_times(struct.pack('<3I', 0, 1500, 0)),
                         {2: 1.5})

    def test_missions(self):
        rec = struct.pack('<3H10B7H2B12s', 600, 300, 1, 5, 1, 9, 0, 2, 3, 4, 0,
                          0, 8, 60, 0, 104, 0, 0, 0, 0x21, 255, 255, b'mr05')
        row, = files.read_missions(b'NKMR' + struct.pack('<I', 1) + rec)
        self.assertEqual((row['time'], row['time2'], row['number'],
                          row['goal'], row['objects'], row['name']),
                         (10.0, 5.0, 5, 8, [104, 0, 0, 0], 'mr05'))

    def test_course_names(self):
        base, words = 0x2000000, b'\0old_yoshi_gc\0old_mario_gc\0abc_course\0'
        words += bytes(-len(words) % 4)
        spots = [base + words.index(n) for n in
                 (b'old_yoshi', b'old_mario', b'abc')]
        table = b''.join(struct.pack('<2I', s, i)
                         for i, s in enumerate(spots))
        rom = types.SimpleNamespace(modules9=[types.SimpleNamespace(
            base=base, data=words + table + bytes(8))])
        self.assertEqual(files.course_names(rom), {
            1: ('old_yoshi_gc', 0), 2: ('old_mario_gc', 1),
            3: ('abc_course', 2)})


class Extraction(unittest.TestCase):
    def rom(self):
        """Just enough of a parsed image: two files, one an archive."""
        inner = {'m.bmg': messages(['hi']), 'course_map.nkm': small_map(),
                 'broken.nkm': b'NKMX'}
        return types.SimpleNamespace(
            overlays=[None], paths={1: 'data/a.carc', 2: 'data/b.bin'},
            files=[pack(archive(inner)), b'raw'], modules9=[
                types.SimpleNamespace(base=0, data=bytes(16))])

    def test_tree(self):
        with tempfile.TemporaryDirectory() as out:
            counts, failed = extract_data.extract(self.rom(), out)
            found = {os.path.relpath(os.path.join(d, n), out)
                     for d, _, names in os.walk(out) for n in names}
        self.assertEqual(counts, dict(files=4, readable=2))
        self.assertEqual([p for p, _ in failed], ['data/a.carc:broken.nkm'])
        self.assertEqual(found, {
            os.path.join('data', 'a.carc', n) for n in (
                'm.bmg', 'm.bmg.json', 'course_map.nkm', 'broken.nkm',
                'course_map.nkm.json', 'course_map.nkm.svg')}
            | {os.path.join('data', 'b.bin')})

    def test_only(self):
        with tempfile.TemporaryDirectory() as out:
            counts, failed = extract_data.extract(self.rom(), out, '*.bmg')
        self.assertEqual((counts['files'], failed), (1, []))

    def test_unsafe_names(self):
        for path in ('data/../x', 'a.carc:../x', '..', ''):
            with self.assertRaises(ValueError):
                extract_data.target('out', path)
        self.assertEqual(extract_data.target('out', '/a:b'),
                         os.path.join('out', 'a', 'b'))


if __name__ == '__main__':
    unittest.main()
