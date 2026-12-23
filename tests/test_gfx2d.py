"""Checks for the 2D graphics readers, on small files made up here."""
import pathlib
import struct
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent
                       / 'tools'))

import extract_2d                       # noqa: E402
from mkds import gfx2d, png             # noqa: E402

RED, GREEN, BLUE = 0x001F, 0x03E0, 0x7C00
R, G, B = (gfx2d.rgba(*c) for c in ((255, 0, 0), (0, 255, 0), (0, 0, 255)))


def frame(magic, *parts, old=False):
    """A file from (tag as stored, body) pairs."""
    blob = b''.join(tag + struct.pack('<I', len(body) + (0 if old else 8))
                    + body for tag, body in parts)
    return magic + (b'\0\0\0\1' if old else b'\xff\xfe\0\1') + struct.pack(
        '<I2H', 16 + len(blob), 16, len(parts)) + blob


def palette_file(colours, depth=3, extended=0, banks=None, old=False):
    raw = struct.pack('<%dH' % len(colours), *colours)
    parts = [(b'TTLP', struct.pack('<4I', depth, extended, len(raw), 16)
              + raw)]
    if banks is not None:
        parts.append((b'PMCP', struct.pack(
            '<2HI%dH' % len(banks), len(banks), 0xBEEF, 8, *banks)))
    return frame(b'RPCN' if old else b'RLCN', *parts, old=old)


def tile_file(pixels, depth=3, rows=1, columns=32, mapping=0):
    return frame(b'RGCN', (b'RAHC', struct.pack(
        '<2H6I', rows, columns, depth, mapping, 0, len(pixels), 24, 0)[:24]
        + pixels))


def solid(*numbers):
    """One plain 4-bit tile for each number."""
    return b''.join(bytes([n * 17]) * 32 for n in numbers)


def screen_file(width, height, entries, mode=0, kind=0):
    raw = bytes(entries) if kind == 1 else struct.pack(
        '<%dH' % len(entries), *entries)
    return frame(b'RCSN', (b'NRCS', struct.pack(
        '<4HI', width, height, mode, kind, len(raw)) + raw))


def cell_file(cells, mapping=4, boxed=False, names=()):
    """`cells` holds lists of attribute triples."""
    table, sprites = b'', b''
    for objs in cells:
        table += struct.pack('<2HI', len(objs), 0, len(sprites))
        if boxed:
            table += struct.pack('<4h', 7, 8, -5, -6)
        sprites += b''.join(struct.pack('<3H', *o) for o in objs)
    parts = [(b'KBEC', struct.pack('<2H5I', len(cells), boxed, 24, mapping,
                                   0, 0, 0) + table + sprites)]
    if names:
        parts.append((b'LBAL', label_body(names)))
    return frame(b'RECN', *parts)


def label_body(names):
    at, offsets, text = 0, b'', b''
    for name in names:
        offsets += struct.pack('<I', len(text))
        text += name.encode() + b'\0'
    return offsets + text


def obj(x=0, y=0, tile=0, shape=0, size=0, bank=0, priority=0, hflip=False,
        vflip=False, flags=0):
    return (y & 0xFF | shape << 14 | flags,
            x & 0x1FF | hflip << 12 | vflip << 13 | size << 14,
            tile | priority << 10 | bank << 12)


class PngTest(unittest.TestCase):
    def chunks(self, path):
        data = pathlib.Path(path).read_bytes()
        self.assertEqual(data[:8], b'\x89PNG\r\n\x1a\n')
        at, out = 8, []
        while at < len(data):
            size = struct.unpack_from('>I', data, at)[0]
            kind, body = data[at + 4:at + 8], data[at + 8:at + 8 + size]
            crc = struct.unpack_from('>I', data, at + 8 + size)[0]
            self.assertEqual(crc, zlib.crc32(kind + body))
            out.append((kind, body))
            at += 12 + size
        return out

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = self.dir.name + '/x.png'
        self.addCleanup(self.dir.cleanup)

    def test_rgba(self):
        png.write_png(self.path, 1, 2, bytes(range(8)))
        found = dict(self.chunks(self.path))
        self.assertEqual(struct.unpack('>2I5B', found[b'IHDR']),
                         (1, 2, 8, 6, 0, 0, 0))
        self.assertEqual(zlib.decompress(found[b'IDAT']),
                         b'\0\0\1\2\3\0\4\5\6\7')

    def test_indexed(self):
        png.write_png_indexed(self.path, 2, 1, b'\0\1',
                              [(1, 2, 3, 0), (4, 5, 6, 255)])
        found = dict(self.chunks(self.path))
        self.assertEqual(found[b'PLTE'], b'\1\2\3\4\5\6')
        self.assertEqual(found[b'tRNS'], b'\0\xff')
        with self.assertRaises(ValueError):
            png.write_png_indexed(self.path, 1, 1, b'\2', [(0, 0, 0, 0)] * 2)

    def test_animated(self):
        png.write_apng(self.path, 1, 1, [(b'\1\2\3\4', 4, 60),
                                         (b'\5\6\7\x08', 8, 60)])
        kinds = [k for k, _ in self.chunks(self.path)]
        self.assertEqual(kinds, [b'IHDR', b'acTL', b'fcTL', b'IDAT', b'fcTL',
                                 b'fdAT', b'IEND'])

    def test_wrong_size(self):
        with self.assertRaises(ValueError):
            png.write_png(self.path, 2, 2, bytes(4))


class PaletteTest(unittest.TestCase):
    def test_colours(self):
        pal = gfx2d.read_palette(palette_file([RED, GREEN, BLUE] + [0] * 13))
        self.assertEqual(pal.lut(0, False)[:3], [gfx2d.CLEAR, G, B])
        self.assertEqual(pal.lut(0, False, clear=False)[0], R)

    def test_bank_list(self):
        pal = gfx2d.read_palette(palette_file(
            [0, RED] + [0] * 14 + [0, BLUE] + [0] * 14, banks=[2, 5]))
        self.assertEqual(pal.banks, [2, 5])
        self.assertEqual(pal.lut(5, False)[1], B)
        self.assertFalse(pal.has(0, False))

    def test_extended(self):
        colours = [0] * 512
        colours[257] = GREEN
        pal = gfx2d.read_palette(palette_file(colours, 4, 1))
        self.assertEqual(pal.lut(1, True)[1], G)

    def test_old_sizes(self):
        pal = gfx2d.read_palette(palette_file([0, RED] + [0] * 14, old=True))
        self.assertEqual(pal.lut(0, False)[1], R)


class TileTest(unittest.TestCase):
    def test_depths(self):
        tiles = gfx2d.read_tiles(tile_file(bytes([0x21]) + bytes(31)))
        self.assertEqual(tiles.rows(0)[0][:3], (1, 2, 0))
        self.assertIsNone(tiles.rows(1))
        tiles = gfx2d.read_tiles(tile_file(bytes(range(64)), depth=4))
        self.assertEqual(tiles.rows(0)[1][0], 8)

    def test_mapping(self):
        self.assertIsNone(gfx2d.read_tiles(tile_file(solid(1))).shift)
        tiles = gfx2d.read_tiles(tile_file(
            solid(1), rows=0xFFFF, columns=0xFFFF, mapping=0x200010))
        self.assertEqual((tiles.shift, tiles.columns), (2, None))


class ScreenTest(unittest.TestCase):
    tiles = gfx2d.Tiles(bytes([0x01]) + bytes(31) + solid(2))
    palette = gfx2d.raw_palette(struct.pack(
        '<32H', 0, RED, GREEN, *[0] * 13, 0, BLUE, *[0] * 14))

    def test_flip_and_bank(self):
        screen = gfx2d.read_screen(screen_file(
            16, 8, [0x400, 0x1800]))
        out = screen.render(self.tiles, self.palette)
        self.assertEqual(out.pixels[7], R)              # turned sideways
        self.assertEqual(out.pixels[7 * 16 + 8], B)     # upside down, bank 1
        self.assertEqual(sum(1 for p in out.pixels if p), 2)

    def test_blocks(self):
        entries = [0] * 2048
        entries[1024] = 1                   # first of the right-hand block
        screen = gfx2d.read_screen(screen_file(512, 256, entries))
        self.assertEqual(screen.entries[32][0], 1)

    def test_rows_when_rotating(self):
        entries = [0] * 4096
        entries[63] = 1
        screen = gfx2d.read_screen(screen_file(512, 512, entries, 2, 2))
        self.assertEqual(screen.entries[63][0], 1)
        screen = gfx2d.read_screen(screen_file(16, 8, [0, 200], 1, 1))
        self.assertEqual(screen.entries[1][0], 200)

    def test_past_the_end(self):
        screen = gfx2d.read_screen(screen_file(8, 8, [5]))
        self.assertEqual(screen.misses(self.tiles), 1)
        self.assertFalse(any(screen.render(self.tiles,
                                           self.palette).pixels))

    def test_wrong_count(self):
        with self.assertRaises(gfx2d.FormatError):
            gfx2d.read_screen(screen_file(16, 16, [0]))


class CellTest(unittest.TestCase):
    palette = gfx2d.raw_palette(struct.pack(
        '<16H', 0, RED, GREEN, BLUE, *[0] * 12))

    def test_attributes(self):
        o = gfx2d.Obj(*obj(-3, -4, 9, shape=1, size=2, bank=7, priority=2,
                           hflip=True))
        self.assertEqual((o.x, o.y, o.width, o.height), (-3, -4, 32, 16))
        self.assertEqual((o.tile, o.bank, o.priority), (9, 7, 2))
        self.assertTrue(o.hflip and not o.vflip and not o.affine)

    def test_mapping(self):
        o = gfx2d.Obj(*obj(tile=4, size=1))
        flat = gfx2d.Tiles(b'')
        self.assertEqual(o.tile_numbers(flat), [4, 5, 36, 37])
        row = gfx2d.Tiles(b'', shift=0)
        self.assertEqual(o.tile_numbers(row), [4, 5, 6, 7])
        wide = gfx2d.Tiles(b'', shift=2)
        self.assertEqual(o.tile_numbers(wide)[0], 16)
        o = gfx2d.Obj(*obj(tile=4, size=1, flags=0x2000))   # 256 colours
        self.assertEqual(o.tile_numbers(row), [2, 3, 4, 5])
        self.assertEqual(o.tile_numbers(flat), [2, 3, 18, 19])

    def test_assembly(self):
        bank = gfx2d.read_cells(cell_file(
            [[obj(0, 0, 1), obj(-8, 0, 2)]], boxed=True, names=['one']))
        self.assertEqual(bank.names, ['one'])
        self.assertEqual(bank.cells[0].box, (-5, -6, 7, 8))
        self.assertEqual(bank.cells[0].bounds(), (-8, 0, 8, 8))
        out = bank.cells[0].render(gfx2d.Tiles(solid(0, 1, 2)), self.palette)
        self.assertEqual((out.pixels[0], out.pixels[8]), (G, R))

    def test_flip_moves_tiles(self):
        cell = gfx2d.read_cells(cell_file(
            [[obj(shape=1, hflip=True)]], 0)).cells[0]
        out = cell.render(gfx2d.Tiles(solid(1, 2), shift=0), self.palette)
        self.assertEqual((out.pixels[0], out.pixels[15]), (G, R))

    def test_order(self):
        tiles = gfx2d.Tiles(solid(0, 1, 2, 3))

        def top(*objs):
            return gfx2d.read_cells(cell_file([list(objs)])).cells[0].render(
                tiles, self.palette).pixels[0]
        self.assertEqual(top(obj(tile=1), obj(tile=2)), R)
        self.assertEqual(top(obj(tile=1, priority=1), obj(tile=2)), G)
        # colour 0 lets the one behind through
        self.assertEqual(top(obj(tile=0), obj(tile=3)), B)

    def test_hidden_and_double(self):
        cell = gfx2d.read_cells(cell_file([[obj(flags=0x200)]])).cells[0]
        self.assertIsNone(cell.bounds())
        o = gfx2d.Obj(*obj(flags=0x300))
        self.assertEqual(o.origin, (4, 4))


class AnimationTest(unittest.TestCase):
    def file(self, element, contents, old=False):
        """One sequence; every frame shows for 4 + its number."""
        size = len(contents[0])
        n = len(contents)
        body = struct.pack('<2H5I', 1, n, 24, 40, 40 + 8 * n, 0, 0)
        body += struct.pack('<4H2I', n, 0, element, 1, 2, 0)
        for i in range(n):
            body += struct.pack('<I2H', i * size, 4 + i, 0xBEEF)
        return frame(b'RNAN', (b'KNBA', body + b''.join(contents)),
                     (b'LBAL', label_body(['walk'])),
                     (b'TXEU', struct.pack('<I', 0)), old=old)

    def test_index(self):
        anim, = gfx2d.read_animations(self.file(0, [b'\1\0\0\0', b'\2\0\0\0']))
        self.assertEqual([(s.cell, s.delay) for s in anim.steps],
                         [(1, 4), (2, 5)])
        self.assertEqual(anim.name, 'walk')

    def test_moved(self):
        anim, = gfx2d.read_animations(self.file(
            2, [struct.pack('<2H2h', 0, 0, 0, 0),
                struct.pack('<2H2h', 0, 0, 5, -2)]))
        bank = gfx2d.read_cells(cell_file([[obj(tile=1)]]))
        shots, origin = gfx2d.render_animation(
            anim, bank, gfx2d.Tiles(solid(0, 1)), CellTest.palette)
        self.assertEqual((shots[0].width, shots[0].height), (13, 10))
        self.assertEqual(origin, (0, 2))
        self.assertEqual(shots[1].pixels[5], R)
        self.assertEqual(shots[0].pixels[5], 0)

    def test_scaled(self):
        anim, = gfx2d.read_animations(self.file(
            1, [struct.pack('<2H2i2h', 0, 0, 0x2000, 0x1000, 0, 0)]))
        bank = gfx2d.read_cells(cell_file([[obj(-4, -4, 1)]]))
        shots, _ = gfx2d.render_animation(
            anim, bank, gfx2d.Tiles(solid(0, 1)), CellTest.palette)
        self.assertEqual((shots[0].width, shots[0].height), (16, 8))
        self.assertTrue(all(p == R for p in shots[0].pixels))


class FontTest(unittest.TestCase):
    def test_font(self):
        # 2x2 glyphs of one bit: number 0 empty, number 1 a diagonal
        info = 16 + 8
        plgc = info + 28
        widths = plgc + 12 + 8
        maps = widths + 16 + 8
        data = b'RTFN\xff\xfe\0\1' + struct.pack('<I2H', 0, 16, 6)
        data += b'FNIF' + struct.pack('<I2BH4B3I', 28, 0, 3, 0, 0, 2, 2, 1,
                                      plgc + 0, widths, maps)
        data += b'PLGC' + struct.pack('<I2BHbBBB4B', 20, 2, 2, 2, 1, 2, 1,
                                      0, 0, 0, 0b10010000, 0)
        data += b'HDWC' + struct.pack('<I2HI6b2x', 24, 0, 1, 0, 0, 1, 1, 0, 2,
                                      3)
        second = maps + 16 + 8
        data += b'PAMC' + struct.pack('<I3H2xIHH', 24, 65, 65, 0, second, 1,
                                      0)
        third = second + 12 + 4 + 8
        data += b'PAMC' + struct.pack('<I3H2xI2H', 24, 66, 67, 1, third, 1,
                                      0xFFFF)
        data += b'PAMC' + struct.pack('<I3H2xI3H2x', 28, 0, 0xFFFF, 2, 0, 1,
                                      0x3042, 1)
        font = gfx2d.read_font(data)
        self.assertEqual(font.codes, {65: 1, 66: 1, 0x3042: 1})
        self.assertEqual(font.metrics[1], (0, 2, 3))
        ink = [bool(p) for p in font.glyph(1).pixels]
        self.assertEqual(ink, [True, False, False, True])
        self.assertEqual(len(font.glyphs), 2)
        self.assertEqual(gfx2d.char_of(0x82A0, 2), '\u3042')
        self.assertEqual(gfx2d.char_of(65, 1), 'A')
        self.assertEqual(gfx2d.char_of(0xE9, 0), '\xe9')

    def test_older_widths(self):
        """Two bytes a glyph instead of three."""
        data = b'RTFN\xff\xfe\1\0' + struct.pack('<I2H', 0, 16, 3)
        data += b'FNIF' + struct.pack('<I2BH4B3I', 28, 0, 3, 0, 0, 2, 0, 0,
                                      52, 72, 0)
        data += b'PLGC' + struct.pack('<I2BHbBBB2B2x', 20, 2, 2, 1, 1, 2, 1,
                                      0, 0, 0)
        data += b'HDWC' + struct.pack('<I2HIbBbB', 20, 0, 1, 0, 5, 0, -1, 9)
        font = gfx2d.read_font(data)
        self.assertEqual(font.metrics, {0: (5, 0, 5), 1: (-1, 9, 8)})
        self.assertEqual(font.default, (0, 2, 2))


class LayoutTest(unittest.TestCase):
    def test_cells(self):
        kind, (rec,) = gfx2d.read_layout(b'JNCL' + struct.pack(
            '<4HI', 0, 1, 0x1080, 0x2FF0, 3))
        self.assertEqual(kind, 'cells')
        self.assertEqual((rec['x'], rec['x_anchor'], rec['y'],
                          rec['y_anchor'], rec['cell']), (128, 1, -16, 2, 3))
        self.assertEqual(gfx2d.layout_corner(rec, (-5, -5, 15, 5)),
                         (118, -26))

    def test_boxes(self):
        _, (rec,) = gfx2d.read_layout(b'JNBL' + struct.pack(
            '<4H2B', 0, 1, 10, 20, 30, 40))
        self.assertEqual((rec['width'], rec['height']), (30, 40))

    def test_texts(self):
        _, (rec,) = gfx2d.read_layout(b'JNLL' + struct.pack(
            '<6HI', 0, 1, 1, 2, 3, 4, 20) + 'ab\0'.encode('utf-16-le'))
        self.assertEqual((rec['text'], rec['values']), ('ab', [3, 4]))

    def test_emblem(self):
        data = struct.pack('<5H8x', 1, 7, 10, 20, 1)
        self.assertEqual(gfx2d.read_emblem_layout(data),
                         [dict(animation=7, x=10, y=20, flag=1)])
        with self.assertRaises(gfx2d.FormatError):
            gfx2d.read_emblem_layout(data[:-2])


class ParticleTest(unittest.TestCase):
    def test_file(self):
        texels = bytes([0x21] + [0] * 31)
        pal = struct.pack('<16H', 0, RED, GREEN, *[0] * 13)
        tex = struct.pack('<4s7I', b' TPS', 3 | 1 << 16, 32, 64, 32, 96, 0,
                          96) + texels + pal
        head = struct.pack('<4s4s2H5I', b' APS', b'12_1', 0, 1, 0, 0,
                           len(tex), 32, 0)
        one, = gfx2d.read_particle_textures(head + tex)
        self.assertEqual((one.picture.width, one.form), (8, 3))
        self.assertEqual(list(one.picture.pixels[:3]), [R, G, 0])

    def test_see_through(self):
        colours = [(255, 0, 0)] * 32
        for form, full, half in ((1, 0xE0, 0x60), (6, 0xF8, 0x78)):
            pic = gfx2d.decode_texture(form, 8, 8, bytes([full, half, 0]
                                                         + [0] * 61),
                                       colours, False)
            raw = pic.tobytes()
            self.assertEqual(raw[3], 255)
            self.assertTrue(0 < raw[7] < 255)
            self.assertEqual(raw[11], 0)


class RawTest(unittest.TestCase):
    def test_bitmaps(self):
        pic = gfx2d.bitmap_15bit(struct.pack('<4H', RED, GREEN, BLUE, 0), 2)
        self.assertEqual((pic.width, pic.height), (2, 2))
        self.assertEqual(list(pic.pixels[:3]), [R, G, B])
        pic = gfx2d.bitmap_4bit(bytes([0x21]), 2, CellTest.palette)
        self.assertEqual(list(pic.pixels), [R, G])

    def test_banner(self):
        banner = struct.pack('<H30x', 1) + solid(1) + bytes(0x1E0) \
            + struct.pack('<16H', 0, RED, *[0] * 14) \
            + 'Hi'.encode('utf-16-le').ljust(0x100, b'\0') * 6
        icon, titles = gfx2d.read_banner(banner)
        self.assertEqual((icon.width, icon.height), (32, 32))
        self.assertEqual((icon.pixels[0], icon.pixels[8]), (R, 0))
        self.assertEqual(titles['es'], 'Hi')
        self.assertNotIn('zh', titles)


class PairingTest(unittest.TestCase):
    def test_words(self):
        self.assertEqual(gfx2d.name_words('x/menu_s_b_01.NCGR'),
                         (['menu', 's', '01'], 'bg'))
        self.assertEqual(gfx2d.name_words('menu_s.nce.ncer')[1], 'obj')

    def test_best(self):
        names = ['menu_m_b.NCGR', 'menu_s_o.NCGR', 'menu_s_b.NCGR',
                 'race_s_b.NCGR']
        self.assertEqual(gfx2d.best_match('menu_s_bg.NSCR', 'bg', names),
                         ('menu_s_b.NCGR', 1.0))
        self.assertEqual(gfx2d.best_match('menu_s_light.NSCR', 'bg',
                                          names)[0], 'menu_s_b.NCGR')
        self.assertIsNone(gfx2d.best_match('title.NSCR', 'bg', names)[0])

    def test_archives(self):
        homes = {'d/Race.carc', 'd/Race_ta.carc', 'd/Race_us.carc',
                 'd/Race_ta_us.carc', 'd/Menu.carc'}
        self.assertEqual(
            extract_2d.relatives('d/Race_ta_us.carc', homes),
            ['d/Race_ta_us.carc', 'd/Race_ta.carc', 'd/Race_us.carc',
             'd/Race.carc'])

    def test_job(self):
        """A screen, its tiles and palette, and one broken file."""
        table = {'d/A.carc': {
            'x.NSCR': screen_file(8, 8, [0]), 'x_b.NCGR': tile_file(solid(1)),
            'x_b.NCLR': palette_file([0, RED] + [0] * 14),
            'broken.NSCR': b'RCSN'}}
        with tempfile.TemporaryDirectory() as out:
            done, _, failed = extract_2d.Job(table, out, 'd/A.carc').run()
            self.assertEqual((done['screen'], done['tiles']), (1, 1))
            self.assertEqual([p for p, _ in failed], ['d/A.carc:broken.NSCR'])
            made = {p.name for p in pathlib.Path(out).rglob('*.png')}
            self.assertEqual(made, {'x.NSCR.png', 'x_b.NCGR.png',
                                    'x_b.NCLR.png'})


if __name__ == '__main__':
    unittest.main()
