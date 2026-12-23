"""ROM-free tests: every file read here is made up on the spot."""
import json
import math
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
from mkds import collision, model3d, render3d           # noqa: E402

ONE = 4096


def table(entries, size):
    """A name table; `entries` is [(name, record bytes)]."""
    n = len(entries)
    recs = 8 + 4 * (n + 1)
    body = struct.pack('<2H', size, 4 + size * n)
    body += b''.join(r for _n, r in entries)
    body += b''.join(name.encode().ljust(16, b'\0') for name, _r in entries)
    return struct.pack('<2BHHH', 0, n, recs + len(body), 8, recs) + \
        bytes(4 * (n + 1)) + body


def offsets(names, blobs, start):
    """A table of offsets, with the blobs right behind; `start` = its place."""
    head = len(table([(n, bytes(4)) for n in names], 4))
    out, at = [], start + head
    for name, blob in zip(names, blobs):
        out.append((name, struct.pack('<I', at)))
        at += len(blob)
    return table(out, 4) + b''.join(blobs)


def container(magic, parts, version=2):
    at = 16 + 4 * len(parts)
    spots = []
    for part in parts:
        spots.append(at)
        at += len(part)
    return magic + struct.pack('<2HI2H', 0xFEFF, version, at, 16, len(parts)) \
        + struct.pack('<%dI' % len(spots), *spots) + b''.join(parts)


def section(tag, body):
    return tag + struct.pack('<I', len(body) + 8) + body


def tex0(textures, palettes):
    """[(name, param without offset, data)], [(name, data)], no 4x4 blocks"""
    pool, recs = b'', []
    for name, param, data in textures:
        recs.append((name, struct.pack('<2I', param | len(pool) >> 3, 0)))
        pool += data
    t1 = table(recs, 8)
    pals, recs = b'', []
    for name, data in palettes:
        recs.append((name, struct.pack('<2H', len(pals) >> 3, 0)))
        pals += data
    t2 = table(recs, 4)
    a = 0x3C + len(t1)
    b = a + len(t2)
    c = b + len(pool)
    head = struct.pack('<I2H2I', 0, len(pool) >> 3, 0x3C, 0, b)
    head += struct.pack('<I2H3I', 0, 0, 0x3C, 0, c, c)
    head += struct.pack('<I2H2HI', 0, len(pals) >> 3, 0, a, 0, c)
    return section(b'TEX0', head + t1 + t2 + pool + pals)


def gx(*items):
    """Pack geometry commands: (op, words...) four at a time."""
    out = b''
    items = list(items) + [(0,)] * (-len(items) % 4)
    for i in range(0, len(items), 4):
        four = items[i:i + 4]
        out += bytes(x[0] for x in four)
        for x in four:
            out += struct.pack('<%dI' % len(x[1:]), *x[1:])
    return out


def xy(a, b):
    return (a & 0xFFFF) | (b & 0xFFFF) << 16


def simple_model(render, nodes, commands, poly=0x1F0080, wrap=0x3):
    """One material, one mesh; the picture is 8x8 with 16 colours."""
    names = ['node%d' % i for i in range(len(nodes))]
    body = offsets(names, nodes, 0)
    base = 0x40
    cmds_at = base + len(body)
    body += render + bytes(-len(render) % 4)
    mats_at = base + len(body)
    param = 3 << 26 | wrap << 16 | 1 << 30
    mat = struct.pack('<2H6I4H4i', 0, 0x2C, 0x7FFF | 0x7FFF << 16, 0, poly, 0,
                      param, 0, 0, 0x1FCE, 8, 8, ONE, ONE, 0, 0)[:0x2C]
    mats = offsets(['stone'], [mat], 4)
    lists = 4 + len(mats)
    one = len(table([('', bytes(4))], 4))
    tie = struct.pack('<HBB', lists + 2 * one, 1, 0)
    mats = struct.pack('<2H', lists, lists + one) + mats + \
        table([('brick', tie)], 4) + table([('brick_pl', tie)], 4) + \
        bytes(4)
    body += mats
    shapes_at = base + len(body)
    shape = struct.pack('<2H3I', 0, 16, 0, 16, len(commands)) + commands
    body += offsets(['mesh'], [shape], 0)
    head = struct.pack('<5I8B2i4H6h2i', base + len(body), cmds_at, mats_at,
                       shapes_at, 0, 0, 0, 0, len(nodes), 1, 1, 0, 0,
                       2 * ONE, ONE // 2, 4, 1, 0, 1, 0, 0, 0, 0, 0, 0,
                       ONE, ONE)
    return head + body


STILL = struct.pack('<2H', 7, 0)
SQUARE = gx((0x40, 1), (0x20, 0x7FFF),
            (0x22, xy(0, 128)), (0x23, xy(0, 0), 0),
            (0x22, xy(128, 128)), (0x25, xy(ONE, 0)),
            (0x22, xy(128, 0)), (0x25, xy(ONE, ONE)),
            (0x22, xy(0, 0)), (0x25, xy(0, ONE)), (0x41,))
RENDER = bytes([6, 0, 0, 0, 2, 0, 1, 11, 4, 0, 5, 0, 0x2B, 1])
PICTURE = bytes([0x11, 0x11, 0x22, 0x22]) * 8      # red and green columns
COLOURS = struct.pack('<4H', 0, 0x1F, 0x3E0, 0x7C00)


def model_file(render=RENDER, nodes=(STILL,), commands=SQUARE, **more):
    model = simple_model(render, list(nodes), commands, **more)
    mdl = offsets(['thing'], [model], 8)
    return container(b'BMD0', [section(b'MDL0', mdl), tex0(
        [('brick', 3 << 26, PICTURE)], [('brick_pl', COLOURS)])])


class Textures(unittest.TestCase):
    def make(self, fmt, data, extra=b'', clear=0):
        return model3d.Texture('t', fmt << 26 | clear << 29, data, extra)

    def test_plain_formats(self):
        for fmt, data in ((2, bytes([0b11100100] * 16)),
                          (3, bytes([0x10, 0x32] * 16)),
                          (4, bytes([0, 1, 2, 3] * 16))):
            out = self.make(fmt, data).decode(COLOURS)
            self.assertEqual(len(out), 256)
            self.assertEqual(out[:16].hex(' ', 4),
                             '000000ff ff0000ff 00ff00ff 0000ffff')
            out = self.make(fmt, data, clear=1).decode(COLOURS)
            self.assertEqual(out[:8].hex(), '00000000ff0000ff')

    def test_translucent_formats(self):
        out = self.make(1, bytes([1 | 7 << 5, 2] * 32)).decode(COLOURS)
        self.assertEqual(out[:8].hex(), 'ff0000ff00ff0000')
        out = self.make(6, bytes([1 | 31 << 3, 2] * 32)).decode(COLOURS)
        self.assertEqual(out[:8].hex(), 'ff0000ff00ff0000')

    def test_direct(self):
        out = self.make(7, struct.pack('<2H', 0x801F, 0x001F) * 32).decode()
        self.assertEqual(out[:8].hex(), 'ff0000ffff000000')

    def test_blocks(self):
        row = struct.pack('<I', 0b11100100)
        info = struct.pack('<4H', 0, 1 << 14, 2 << 14, 3 << 14)
        colours = struct.pack('<4H', 0, 0x7FFF, 0x1F, 0x3E0)
        out = self.make(5, row * 4, info).decode(colours)
        blocks = [out[a:a + 16].hex(' ', 4) for a in (0, 16, 128, 144)]
        self.assertEqual(blocks, [
            '000000ff ffffffff ff0000ff 00000000',
            '000000ff ffffffff 7f7f7fff 00000000',
            '000000ff ffffffff ff0000ff 00ff00ff',
            '000000ff ffffffff 5f5f5fff 9f9f9fff'])


class Models(unittest.TestCase):
    def test_square(self):
        (model,), textures = model3d.read_models(model_file())
        self.assertEqual(model.name, 'thing')
        self.assertEqual(model.materials[0].texture, 'brick')
        self.assertEqual(model.materials[0].palette, 'brick_pl')
        batch, = model.build()
        self.assertEqual(batch.tris, [(0, 1, 2), (0, 2, 3)])
        # the render list doubles everything (scale 2)
        self.assertEqual([v[:5] for v in batch.verts], [
            (0, 0, 0, 0, 8), (2, 0, 0, 8, 8), (2, 2, 0, 8, 0),
            (0, 2, 0, 0, 0)])
        self.assertEqual(textures.palettes['brick_pl'][:8], COLOURS)

    def test_bones_and_restore(self):
        moved = struct.pack('<2H3i', 6, 0, ONE, 0, 0)
        turned = struct.pack('<2H3i2h', 4 | 8 | 4 << 4, 0, 0, ONE, 0, 0, ONE)
        render = bytes([0x26, 0, 0, 0, 1, 0x26, 1, 0, 0, 2, 2, 1, 1,
                        4, 0, 5, 0, 1])
        points = gx((0x40, 0), (0x14, 1), (0x23, xy(0, 0), 0), (0x14, 2),
                    (0x23, xy(ONE, 0), 0), (0x24, 0), (0x41,))
        (model,), _t = model3d.read_models(model_file(
            render, (moved, turned), points))
        batch, = model.build()
        self.assertEqual(batch.verts[0][:3], (1, 0, 0))
        # the second bone sits one up and turns x into z about the y axis
        self.assertEqual(batch.verts[1][:3], (1, 1, 1))
        self.assertEqual(batch.verts[2][:3], (1, 1, 0))
        posed, = model.build(pose={0: ([5, 0, 0], None, None)})
        self.assertEqual(posed.verts[0][:3], (5, 0, 0))

    def test_strips(self):
        for kind, want in ((0, [(0, 1, 2), (3, 4, 5)]),
                           (2, [(0, 1, 2), (2, 1, 3), (2, 3, 4), (4, 3, 5)]),
                           (3, [(0, 1, 3), (0, 3, 2), (2, 3, 5), (2, 5, 4)])):
            cmds = gx((0x40, kind), *[(0x24, i) for i in range(6)], (0x41,))
            (model,), _t = model3d.read_models(model_file(commands=cmds))
            self.assertEqual(model.build()[0].tris, want)

    def test_texture_placement(self):
        (model,), _t = model3d.read_models(model_file())
        mat = model.materials[0]
        still = mat.tex_matrix(8, 8, ((1, 1), (0, 1), (0, 0)))
        for a, b in zip(still, (1, 0, 0, 1, 0, 0)):
            self.assertAlmostEqual(a, b)
        # twice as often, counted from the bottom edge
        m = mat.tex_matrix(8, 8, ((2, 2), (0, 1), (0, 0)))
        self.assertAlmostEqual(8 * m[3] + m[5], 8)
        self.assertAlmostEqual(m[5], -8)

    def test_export(self):
        (model,), textures = model3d.read_models(model_file(wrap=0x7))
        rgba = textures.textures['brick'].decode(COLOURS)
        wide = model3d.unfold(8, 8, rgba, True, False)
        self.assertEqual(wide[:2], (16, 8))
        self.assertEqual(wide[2][:4], wide[2][60:64])
        with tempfile.TemporaryDirectory() as tmp:
            from mkds.png import write_png
            png = os.path.join(tmp, 'brick.png')
            write_png(png, 8, 8, rgba)
            skins = {'stone': model3d.Skin(8, 8, png, png, [2, 1], False,
                                           False)}
            base = os.path.join(tmp, 'thing')
            batches = model.build()
            model3d.write_obj(base, batches, skins)
            model3d.write_gltf(base + '.gltf', batches, skins)
            text, mtl, doc = [Path(base + ext).read_text() for ext in
                              ('.obj', '.mtl', '.gltf')]
            self.assertIn('vt 0.5 0\n', text)
            self.assertIn('f 1/1 2/2 3/3', text)
            self.assertIn('map_Kd brick.png', mtl)
            doc = json.loads(doc)
        self.assertEqual(doc['samplers'][0]['wrapS'], 33648)
        prim = doc['meshes'][0]['primitives'][0]
        self.assertEqual(doc['accessors'][prim['indices']]['count'], 6)
        self.assertEqual(doc['accessors'][prim['attributes'][
            'POSITION']]['max'], [2, 2, 0])

    def test_render(self):
        (model,), textures = model3d.read_models(model_file())
        rgba = textures.textures['brick'].decode(COLOURS)
        look = {'stone': render3d.Picture(8, 8, rgba)}
        kept = render3d.np
        try:
            for lib in {None, kept}:
                render3d.np = lib
                w, h, px = render3d.render(model.build(), look, 64,
                                           render3d.rotation(0, 0), True)
                self.assertEqual((w, h, len(px)), (64, 64, 64 * 64 * 4))

                def at(x, y):
                    return px[(y * 64 + x) * 4:(y * 64 + x) * 4 + 3]
                self.assertEqual(at(6, 32), b'\xff\0\0')
                self.assertEqual(at(58, 32), b'\0\xff\0')
                self.assertEqual(at(0, 0), bytes(render3d.BACKGROUND))
                # seen from behind there is nothing
                _w, _h, px = render3d.render(model.build(), look, 64,
                                             render3d.rotation(math.pi, 0))
                self.assertEqual(at(32, 32), bytes(render3d.BACKGROUND))
        finally:
            render3d.np = kept

    def test_errors(self):
        with self.assertRaises(ValueError):
            model3d.read_models(b'nothing at all, really')
        with self.assertRaises(ValueError):
            list(model3d.commands(b'\x77\0\0\0'))


class Animations(unittest.TestCase):
    def test_track(self):
        track = model3d.Track([0, 4, 8, 9, 10], 4, 8)
        self.assertEqual([track.at(f) for f in (0, 1, 4, 6, 8, 9, 10)],
                         [0, 1, 4, 6, 8, 9, 10])

    def test_pattern(self):
        rec = struct.pack('<4H', 2, 0, 0, 0)
        head = 12 + len(table([('face', rec)], 8))
        body = table([('face', struct.pack('<4H', 2, 0, 0, head))], 8)
        body += struct.pack('<H2BH2B', 0, 0, 0, 5, 1, 0)
        body = b'M\0PT' + struct.pack('<H2B2H', 10, 2, 1, 12 + len(body),
                                      12 + len(body) + 32) + body
        body += b''.join(n.ljust(16, b'\0') for n in (b'open', b'shut',
                                                      b'skin'))
        anim, = model3d.read_animations(container(b'BTP0', [section(
            b'PAT0', offsets(['blink'], [body], 8))], 1))
        self.assertEqual((anim.name, anim.frames), ('blink', 10))
        self.assertEqual(anim.pattern(4), {'face': ('open', 'skin')})
        self.assertEqual(anim.pattern(5), {'face': ('shut', 'skin')})

    def test_joints(self):
        # one node: moves along x, turns once (packed), keeps its scale
        flags = 0x10 | 0x20 | 0x100 | 0x400
        node = struct.pack('<I2I2i2H', flags, 0, 60, ONE, 2 * ONE, 0, 0)
        packed = [0, ONE, 0, -ONE, 0]           # a quarter turn about z
        rows = struct.pack('<5h', *[max(-32768, min(32767, v * 8)) & ~7
                                    for v in packed])
        body = b'J\0AC' + struct.pack('<2H3I2H', 3, 1, 0, 0, 48, 24, 0)
        body += node
        body = body.ljust(48, b'\0') + rows
        body = body.ljust(60, b'\0') + struct.pack('<3i', 0, ONE, 2 * ONE)
        anim, = model3d.read_animations(container(b'BCA0', [section(
            b'JNT0', offsets(['go'], [body], 8))], 1))
        trans, rot, scale = anim.pose(1)[0]
        self.assertEqual(trans, [1, 1, 2])
        self.assertIsNone(scale)
        for a, b in zip(rot, (0, 1, 0, -1, 0, 0, 0, 0, 1)):
            self.assertAlmostEqual(a, b, 2)


class Collisions(unittest.TestCase):
    def test_triangle(self):
        # a right angle at (16, 32, 48) with legs of 160 along x and z
        normals = [(0, 1, 0), (0, 0, -1), (-1, 0, 0),
                   (math.sqrt(.5), 0, math.sqrt(.5))]
        points = struct.pack('<3i', 16 * ONE, 32 * ONE, 48 * ONE)
        dirs = b''.join(struct.pack('<3h', *[round(c * ONE) for c in n])
                        for n in normals)
        height = round(160 * math.sqrt(.5) * ONE)
        face = struct.pack('<i6H', height, 0, 0, 1, 2, 3, 0x8300)
        tree = struct.pack('<I3H', 0x80000004, 0, 1, 0)
        a = 0x3C + len(points)
        b = a + len(dirs)
        head = struct.pack('<4I4i3I3Ii', 0x3C, a, b - 16, b + 16, 30 * ONE,
                           0, 0, 0, *[0xFFFFFF00] * 3, 8, 0, 0, 25 * ONE)
        col = collision.Collision(head + points + dirs + face + tree)
        tri, = col.triangles
        want = {(16, 32, 48), (176, 32, 48), (16, 32, 208)}
        got = {tuple(round(v) for v in p) for p in tri[:3]}
        self.assertEqual(got, want)
        self.assertEqual(collision.kind(tri[3]), 3)
        self.assertEqual(col.near(50, 33, 60), [0])
        self.assertEqual(col.near(5000, 33, 60), [])
        mesh, = collision.to_meshes(col)
        self.assertEqual(mesh.verts[0][:3], (1, 2, 3))


class ParticleFiles(unittest.TestCase):
    def test_textures(self):
        emitter = bytearray(0x58 + 12)
        emitter[1] = 1                          # one optional block
        texture = struct.pack('<4s7I', b' TPS', 3 | 1 << 16, 32, 64, 8, 0, 0,
                              72) + bytes([0x10] * 32) + COLOURS
        data = struct.pack('<4s4s2H5I', b' APS', b'12_1', 1, 1, 0,
                           len(emitter), 72, 32 + len(emitter), 0)
        spa = model3d.Particles(data + bytes(emitter) + texture)
        self.assertEqual(len(spa.emitters), 1)
        (tex, pal), = spa.textures
        self.assertEqual(tex.decode(pal)[:8].hex(), '00000000ff0000ff')


if __name__ == '__main__':
    unittest.main()
