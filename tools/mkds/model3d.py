"""3D models, textures and their animations.

The models are, at heart, command lists for the console's geometry hardware,
wrapped in tables that name the bones, materials and meshes.  `Model.build`
runs those lists and hands back plain triangles; the exporters below write them
as OBJ and glTF.  Formats are described in docs/formats-3d.md.
"""
import base64
import json
import math
import os
import struct

FX = 1 / 4096.0
IDENTITY = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0)


def _u16(d, at):
    return struct.unpack_from('<H', d, at)[0]


def _u32(d, at):
    return struct.unpack_from('<I', d, at)[0]


def _fx32(d, at, n):
    return [v * FX for v in struct.unpack_from('<%di' % n, d, at)]


def _fx16(d, at, n):
    return [v * FX for v in struct.unpack_from('<%dh' % n, d, at)]


# -- containers ------------------------------------------------------------
def sections(data, magic=None):
    """Split a 3D file into {tag: offset}; sizes are stored in each part."""
    if len(data) < 16 or _u16(data, 4) != 0xFEFF:
        raise ValueError('not a 3D resource file')
    if magic and data[:4] != magic:
        raise ValueError('expected %s, found %r' % (magic.decode(), data[:4]))
    count = _u16(data, 14)
    out = {}
    for i in range(count):
        at = _u32(data, 16 + 4 * i)
        out[bytes(data[at:at + 4]).decode('ascii')] = at
    return out


def read_table(data, at):
    """Read a name table: [(name, offset of the entry's record)].

    The search tree in front of the records is only an index and is skipped.
    """
    count = data[at + 1]
    recs = at + _u16(data, at + 6)
    size, names = struct.unpack_from('<2H', data, recs)
    out = []
    for i in range(count):
        raw = bytes(data[recs + names + 16 * i:recs + names + 16 * i + 16])
        out.append((raw.split(b'\0')[0].decode('shift_jis', 'replace'),
                    recs + 4 + size * i))
    return out


# -- matrices: 3x3 rows then a translation row, applied to row vectors ------
def mul(a, b):
    """The matrix that applies `a` first and then `b`."""
    out = []
    for r in range(4):
        x, y, z = a[r * 3:r * 3 + 3]
        for c in range(3):
            v = x * b[c] + y * b[3 + c] + z * b[6 + c]
            out.append(v + b[9 + c] if r == 3 else v)
    return tuple(out)


def move(m, x, y, z):
    return (x * m[0] + y * m[3] + z * m[6] + m[9],
            x * m[1] + y * m[4] + z * m[7] + m[10],
            x * m[2] + y * m[5] + z * m[8] + m[11])


def turn(m, x, y, z):
    return (x * m[0] + y * m[3] + z * m[6],
            x * m[1] + y * m[4] + z * m[7],
            x * m[2] + y * m[5] + z * m[8])


def scaling(x, y, z):
    return (x, 0.0, 0.0, 0.0, y, 0.0, 0.0, 0.0, z, 0.0, 0.0, 0.0)


def pivot_rotation(which, flags, a, b):
    """A rotation about one axis: one entry is +-1, the rest is a 2x2 turn.

    `flags`: 1 = the entry is -1, 2 = c is -b (else b), 4 = d is -a (else a).
    """
    row, col = divmod(which, 3)
    m = [0.0] * 9
    m[which] = -1.0 if flags & 1 else 1.0
    rows = [r for r in range(3) if r != row]
    cols = [c for c in range(3) if c != col]
    m[rows[0] * 3 + cols[0]] = a
    m[rows[0] * 3 + cols[1]] = b
    m[rows[1] * 3 + cols[0]] = -b if flags & 2 else b
    m[rows[1] * 3 + cols[1]] = -a if flags & 4 else a
    return m


# -- textures --------------------------------------------------------------
FORMATS = {1: 'A3I5', 2: '4 colours', 3: '16 colours', 4: '256 colours',
           5: '4x4 blocks', 6: 'A5I3', 7: 'direct'}
BITS = {1: 8, 2: 2, 3: 4, 4: 8, 5: 2, 6: 8, 7: 16}


def rgb(value):
    """Expand a 15-bit colour."""
    r, g, b = value & 31, value >> 5 & 31, value >> 10 & 31
    return (r << 3 | r >> 2, g << 3 | g >> 2, b << 3 | b >> 2)


class Texture:
    def __init__(self, name, param, data, extra=b''):
        self.name, self.param, self.data, self.extra = name, param, data, extra
        self.format = param >> 26 & 7
        self.width = 8 << (param >> 20 & 7)
        self.height = 8 << (param >> 23 & 7)
        self.clear0 = bool(param >> 29 & 1)

    @staticmethod
    def size_of(param):
        return ((8 << (param >> 20 & 7)) * (8 << (param >> 23 & 7)) *
                BITS.get(param >> 26 & 7, 0) // 8)

    @property
    def translucent(self):
        return self.format in (1, 6)

    def decode(self, palette=b''):
        """Return the picture as RGBA bytes."""
        w, h, d, fmt = self.width, self.height, self.data, self.format
        if fmt == 5:
            return self._decode_blocks(palette)
        if fmt == 7:
            out = bytearray()
            for (v,) in struct.iter_unpack('<H', d[:w * h * 2]):
                out += bytes(rgb(v)) + (b'\xff' if v >> 15 else b'\0')
            return bytes(out)
        colours = [bytes(rgb(v[0])) for v in
                   struct.iter_unpack('<H', palette[:len(palette) & ~1][:512])]
        colours += [b'\0\0\0'] * (256 - len(colours))
        if fmt == 1:
            look = [colours[i & 31] + bytes([(i >> 5) * 255 // 7])
                    for i in range(256)]
        elif fmt == 6:
            look = [colours[i & 7] + bytes([(i >> 3) * 255 // 31])
                    for i in range(256)]
        else:
            look = [c + b'\xff' for c in colours]
            if self.clear0:
                look[0] = colours[0] + b'\0'
            if fmt == 2:
                look = [b''.join(look[i >> s & 3] for s in (0, 2, 4, 6))
                        for i in range(256)]
            elif fmt == 3:
                look = [look[i & 15] + look[i >> 4] for i in range(256)]
        out = b''.join([look[i] for i in d])
        return out.ljust(w * h * 4, b'\0')

    def _decode_blocks(self, palette):
        """Blocks of 4x4 texels, each with its own 4-colour mode and base."""
        w, h = self.width, self.height
        out = bytearray(w * h * 4)

        def colour(i):
            return rgb(_u16(palette, i * 2)) if i * 2 + 2 <= len(palette) \
                else (0, 0, 0)
        for n in range(w * h // 16):
            bits, info = _u32(self.data, n * 4), _u16(self.extra, n * 2)
            base, mode = (info & 0x3FFF) * 2, info >> 14
            c = [colour(base + i) for i in range(4 if mode == 2 else 2)]
            if mode == 0:
                c += [colour(base + 2), None]
            elif mode == 1:
                c += [tuple((a + b) // 2 for a, b in zip(*c)), None]
            elif mode == 3:
                c += [tuple((a * 5 + b * 3) // 8 for a, b in zip(*c)),
                      tuple((a * 3 + b * 5) // 8 for a, b in zip(*c))]
            quad = [bytes(v) + b'\xff' if v else b'\0\0\0\0' for v in c]
            x, y = n % (w // 4) * 4, n // (w // 4) * 4
            for row in range(4):
                at = ((y + row) * w + x) * 4
                line = bits >> row * 8
                out[at:at + 16] = b''.join(quad[line >> s & 3]
                                           for s in (0, 2, 4, 6))
        return bytes(out)


class TextureSet:
    """The TEX0 part of a file: named textures and named palettes."""

    def __init__(self, data=None, at=0):
        self.textures, self.palettes = {}, {}
        if data is None:
            return
        tex_table, tex_data = _u16(data, at + 0x0E), _u32(data, at + 0x14)
        blk_data, blk_info = struct.unpack_from('<2I', data, at + 0x24)
        pal_size, pal_table = _u16(data, at + 0x30) << 3, _u16(data, at + 0x34)
        pal_data = _u32(data, at + 0x38)
        for name, rec in read_table(data, at + tex_table):
            param = _u32(data, rec)
            off, size = (param & 0xFFFF) << 3, Texture.size_of(param)
            extra = b''
            if param >> 26 & 7 == 5:
                start = at + blk_data + off
                more = at + blk_info + off // 2
                extra = bytes(data[more:more + size // 2])
            else:
                start = at + tex_data + off
            self.textures[name] = Texture(
                name, param, bytes(data[start:start + size]), extra)
        recs = [(n, _u16(data, r) << 3) for n, r in
                read_table(data, at + pal_table)] if pal_size else []
        # palettes may overlap, so each simply runs on to the end of the pool
        for name, off in recs:
            self.palettes[name] = bytes(
                data[at + pal_data + off:at + pal_data + pal_size])
        self.palette_starts = dict(recs)

    @classmethod
    def from_file(cls, data):
        parts = sections(data)
        return cls(data, parts['TEX0']) if 'TEX0' in parts else None

    def update(self, other):
        """Add what `other` has and this set lacks."""
        for mine, theirs in ((self.textures, other.textures),
                             (self.palettes, other.palettes)):
            for name, value in theirs.items():
                mine.setdefault(name, value)
        return self

    def guess_palette(self, name):
        """Palettes are normally called '<texture>_pl' (cut to 16 letters)."""
        want = (name + '_pl')[:16]
        if want in self.palettes:
            return want
        best = max(self.palettes, default=None, key=lambda p: len(
            os.path.commonprefix([p.lower(), name.lower()])))
        return best


# -- model parts -----------------------------------------------------------
class Node:
    def __init__(self, data, at, name):
        self.name = name
        flags = _u16(data, at)
        first = _fx16(data, at + 2, 1)[0]
        at += 4
        self.trans, self.rot = [0.0] * 3, [1.0, 0, 0, 0, 1.0, 0, 0, 0, 1.0]
        self.scale = [1.0] * 3
        if not flags & 1:
            self.trans = _fx32(data, at, 3)
            at += 12
        if not flags & 2:
            if flags & 8:
                self.rot = pivot_rotation(flags >> 4 & 15, flags >> 8 & 7,
                                          *_fx16(data, at, 2))
                at += 4
            else:
                self.rot = [first] + _fx16(data, at, 8)
                at += 16
        if not flags & 4:
            self.scale = _fx32(data, at, 3)     # followed by the inverses


class Material:
    def __init__(self, data, at, name):
        self.name = name
        (_tag, self.size, diff_amb, spec_emi, self.poly, _pm, self.tex_param,
         _tm, _base, self.flags, self.width, self.height) = \
            struct.unpack_from('<2H6I4H', data, at)
        self.mag = _fx32(data, at + 0x24, 2)
        self.diffuse, self.ambient = rgb(diff_amb), rgb(diff_amb >> 16)
        self.specular, self.emission = rgb(spec_emi), rgb(spec_emi >> 16)
        self.diffuse_is_colour = bool(diff_amb >> 15 & 1)
        self.texture = self.palette = None
        at += 0x2C
        self.tex_scale, self.tex_rot, self.tex_trans = [1, 1], [0, 1], [0, 0]
        if self.flags & 1:
            if not self.flags & 2:
                self.tex_scale = _fx32(data, at, 2)
                at += 8
            if not self.flags & 4:
                self.tex_rot = _fx16(data, at, 2)       # sine, cosine
                at += 4
            if not self.flags & 8:
                self.tex_trans = _fx32(data, at, 2)
                at += 8
        self.effect = _fx32(data, at, 16) if self.flags & 0x2000 else None

    # the packed register values that matter for drawing
    alpha = property(lambda s: s.poly >> 16 & 31)
    lights = property(lambda s: s.poly & 15)
    mode = property(lambda s: s.poly >> 4 & 3)          # 3 = shadow polygon
    show_back = property(lambda s: bool(s.poly >> 6 & 1))
    show_front = property(lambda s: bool(s.poly >> 7 & 1))
    keeps_depth = property(lambda s: bool(s.poly >> 11 & 1))
    coord_mode = property(lambda s: s.tex_param >> 30)

    def wrap(self, axis):
        """'clamp', 'repeat' or 'mirror' for axis 0 (across) or 1 (down)."""
        if not self.tex_param >> 16 + axis & 1:
            return 'clamp'
        return 'mirror' if self.tex_param >> 18 + axis & 1 else 'repeat'

    def tex_matrix(self, width, height, srt=None):
        """(ss, st, ts, tt, s0, t0) in texels, for texels in, texels out.

        Textures were placed with the vertical axis pointing up, so scale and
        offset work from the bottom edge, and turns about the middle.
        """
        (ks, kt), (sin, cos), (ts, tt) = srt or (
            self.tex_scale, self.tex_rot, self.tex_trans)
        w, h = self.width or width, self.height or height
        # u' = ks * turn(u - ts), v' = kt * turn(v - tt), v = 1 - t / h
        cx = 0.5 - 0.5 * cos + 0.5 * sin
        cy = 0.5 - 0.5 * sin - 0.5 * cos
        a, b = ks * cos, -ks * sin              # u' from u, v
        c, d = kt * sin, kt * cos               # v' from u, v
        u0 = ks * cx - a * ts - b * tt
        v0 = kt * cy - c * ts - d * tt
        ms, mt = self.mag[0] or 1, self.mag[1] or 1
        return (a * ms, -c * h / w * mt, -b * w / h * ms, d * mt,
                (u0 + b) * w * ms, (1 - v0 - d) * h * mt)


class Shape:
    """One mesh: a packed list of geometry commands."""

    def __init__(self, data, at, name):
        self.name = name
        self.size, self.flags, start, size = struct.unpack_from(
            '<2x H3I', data, at)
        self.commands = bytes(data[at + start:at + start + size])


# number of parameter words per geometry command
WORDS = {0x00: 0, 0x10: 1, 0x11: 0, 0x12: 1, 0x13: 1, 0x14: 1, 0x15: 0,
         0x16: 16, 0x17: 12, 0x18: 16, 0x19: 12, 0x1A: 9, 0x1B: 3, 0x1C: 3,
         0x20: 1, 0x21: 1, 0x22: 1, 0x23: 2, 0x24: 1, 0x25: 1, 0x26: 1,
         0x27: 1, 0x28: 1, 0x29: 1, 0x2A: 1, 0x2B: 1, 0x30: 1, 0x31: 1,
         0x32: 1, 0x33: 1, 0x34: 32, 0x40: 1, 0x41: 0, 0x50: 1, 0x60: 1,
         0x70: 3, 0x71: 2, 0x72: 1}


def commands(data):
    """Unpack a geometry list: four command bytes, then their parameters."""
    at, end = 0, len(data) & ~3
    while at < end:
        ops = data[at:at + 4]
        at += 4
        for op in ops:
            if op not in WORDS:
                raise ValueError('unknown geometry command %02x' % op)
            n = WORDS[op]
            if op:
                yield op, struct.unpack_from('<%dI' % n, data, at)
            at += 4 * n


def _s(value, bits):
    value &= (1 << bits) - 1
    return value - (1 << bits) if value >> bits - 1 else value


class Batch:
    """Triangles that share a material.

    `verts` holds (x, y, z, s, t, r, g, b, normal); s and t are in texels,
    colours run 0-1, `normal` is None for vertices with a plain colour.
    """

    def __init__(self, material, shape):
        self.material, self.shape = material, shape
        self.verts, self.tris = [], []


class Model:
    def __init__(self, data, at, name, version=2):
        self.name = name
        self.size, cmds, mats, shapes = struct.unpack_from('<4I', data, at)
        # version 1 files lack the offset of the blending matrices and the
        # separate scale for the bounding box
        blend, head = 0, at + 0x10
        if version > 1:
            blend, head = _u32(data, head), head + 4
        (_kind, self.scale_rule, self.tex_mode, n_nodes, n_mats,
         n_shapes) = data[head:head + 6]
        self.pos_scale = _fx32(data, head + 8, 1)[0]
        (self.n_verts, self.n_polys, self.n_tris,
         self.n_quads) = struct.unpack_from('<4H', data, head + 0x10)
        base = head + 0x24
        self.box_scale = self.pos_scale
        if version > 1:
            self.box_scale = _fx32(data, base, 1)[0]
            base += 8
        x, y, z, w, h, d = [v * self.box_scale
                            for v in _fx16(data, head + 0x18, 6)]
        # the corner is given as least x, least y, greatest z
        self.box = ((x, y, z - d), (x + w, y + h, z))
        self.nodes = [Node(data, base + _u32(data, r), n)
                      for n, r in read_table(data, base)]
        self.shapes = [Shape(data, at + shapes + _u32(data, r), n)
                       for n, r in read_table(data, at + shapes)]
        base = at + mats
        self.materials = [Material(data, base + _u32(data, r), n)
                          for n, r in read_table(data, base + 4)]
        for which, field in enumerate(('texture', 'palette')):
            uses = base + _u16(data, base + 2 * which)
            for tex, rec in read_table(data, uses):
                off, count = struct.unpack_from('<HB', data, rec)
                for i in data[base + off:base + off + count]:
                    setattr(self.materials[i], field, tex)
        if (n_nodes, n_mats, n_shapes) != (
                len(self.nodes), len(self.materials), len(self.shapes)):
            raise ValueError('model counts disagree')
        self.blend = [_fx32(data, at + blend + 84 * i, 12)
                      for i in range(n_nodes)] if blend and \
            at + blend + 84 * n_nodes <= len(data) else []
        self.render = list(self._render_list(data, at + cmds))

    # -- the render list ---------------------------------------------------
    @staticmethod
    def _render_list(data, at):
        """Yield (operation, flag bits, parameter bytes)."""
        sizes = {0: 0, 1: 0, 2: 2, 3: 1, 4: 1, 5: 1, 6: 3, 7: 1, 8: 1,
                 10: 8, 11: 0, 12: 2, 13: 2}
        while True:
            op, flags = data[at] & 31, data[at] >> 5
            at += 1
            if op == 9:
                n = 2 + 3 * data[at + 1]
            elif op in sizes:
                n = sizes[op]
                if op in (6, 7, 8):             # optional store / restore slot
                    n += (flags & 1) + (flags >> 1 & 1)
            else:
                raise ValueError('unknown render command %02x' % op)
            yield op, flags, bytes(data[at:at + n])
            at += n
            if op == 1:
                return

    def build(self, pose=None, view=None, light=(0.35, 0.8, 0.5),
              tex_pose=None):
        """Run the render list and return a list of Batch objects.

        `pose` maps a node number to (translation, rotation, scale), with None
        for parts that keep the model's own value.  `view` lists the viewer's
        right, up and backward directions (nine numbers); parts that always
        face the viewer are turned to it.  `tex_pose` maps a material
        name to (scale, (sin, cos), translation) of its texture.
        """
        facing = tuple(view or IDENTITY[:9])
        cur, stack = IDENTITY, [IDENTITY] * 32
        node_scale = {}
        visible, mat, out = True, 0, []
        for op, flags, arg in self.render:
            if op == 2:
                visible = bool(arg[1] & 1)
            elif op == 3:
                cur = stack[arg[0] & 31]
            elif op == 4:
                mat = arg[0]
            elif op == 5:
                if visible:
                    out.append(self._run(arg[0], mat, cur, stack, light,
                                         tex_pose, facing))
            elif op == 6:
                node, parent, how = arg[:3]
                rest = list(arg[3:])
                store = rest.pop(0) if flags & 1 else None
                if flags & 2:
                    cur = stack[rest.pop(0) & 31]
                own = self.nodes[node]
                t, r, s = (p if p is not None else q for p, q in zip(
                    (pose or {}).get(node, (None,) * 3),
                    (own.trans, own.rot, own.scale)))
                node_scale[node] = s
                local = mul(scaling(*s), tuple(r) + (0.0,) * 3)
                if how & 1:                     # undo the parent's scale
                    local = mul(local, scaling(*[
                        1 / v if v else 1 for v in node_scale.get(
                            parent, (1, 1, 1))]))
                cur = mul(local[:9] + tuple(t), cur)
                if store is not None:
                    stack[store & 31] = cur
            elif op in (7, 8):
                rest = list(arg[1:])
                store = rest.pop(0) if flags & 1 else None
                if flags & 2:
                    cur = stack[rest.pop(0) & 31]
                size = [math.sqrt(sum(v * v for v in cur[i:i + 3]))
                        for i in (0, 3, 6)]
                face = facing
                if op == 8:                     # upright: only turns around y
                    n = math.hypot(facing[6], facing[8]) or 1
                    sn, cs = facing[6] / n, facing[8] / n
                    face = (cs, 0, -sn, 0, 1, 0, sn, 0, cs)
                cur = mul(scaling(*size), tuple(face) + cur[9:])
                if store is not None:
                    stack[store & 31] = cur
            elif op == 9:                       # weighted mix of matrices
                total = [0.0] * 12
                for i in range(arg[1]):
                    slot, node, weight = arg[2 + 3 * i:5 + 3 * i]
                    part = mul(self.blend[node], stack[slot & 31])
                    for k in range(12):
                        total[k] += part[k] * weight / 256
                cur = stack[arg[0] & 31] = tuple(total)
            elif op == 11:
                k = 1 / self.pos_scale if flags & 1 else self.pos_scale
                cur = mul(scaling(k, k, k), cur)
        return out

    def _run(self, shape, mat, cur, stack, light, tex_pose, facing):
        material = self.materials[mat]
        batch = Batch(material, self.shapes[shape])
        verts, tris = batch.verts, batch.tris
        n = math.sqrt(sum(v * v for v in light))
        light = [v / n for v in light]
        colour = (1.0, 1.0, 1.0)
        if material.diffuse_is_colour:
            colour = tuple(v / 255 for v in material.diffuse)
        normal = None
        s = t = x = y = z = 0
        kind, start = None, 0
        width = 8 << (material.tex_param >> 20 & 7)
        height = 8 << (material.tex_param >> 23 & 7)
        srt = (tex_pose or {}).get(material.name)
        mode = material.coord_mode
        m = material.tex_matrix(width, height, srt) \
            if material.flags & 1 or srt else (1, 0, 0, 1, 0, 0)
        diff, amb, emi = ([v / 255 for v in c] for c in (
            material.diffuse, material.ambient, material.emission))

        def close():
            count = len(verts) - start
            if kind == 0:
                for i in range(start, start + count - 2, 3):
                    tris.append((i, i + 1, i + 2))
            elif kind == 1:
                for i in range(start, start + count - 3, 4):
                    tris.append((i, i + 1, i + 2))
                    tris.append((i, i + 2, i + 3))
            elif kind == 2:
                for i in range(count - 2):
                    a = start + i
                    tris.append((a, a + 1, a + 2) if not i & 1
                                else (a + 1, a, a + 2))
            elif kind == 3:
                for i in range(0, count - 3, 2):
                    a = start + i
                    tris.append((a, a + 1, a + 3))
                    tris.append((a, a + 3, a + 2))

        for op, arg in commands(batch.shape.commands):
            if 0x23 <= op <= 0x28:
                v = arg[0]
                if op == 0x23:
                    x, y, z = _s(v, 16), _s(v >> 16, 16), _s(arg[1], 16)
                elif op == 0x24:
                    x, y, z = (_s(v >> k, 10) * 64 for k in (0, 10, 20))
                elif op == 0x25:
                    x, y = _s(v, 16), _s(v >> 16, 16)
                elif op == 0x26:
                    x, z = _s(v, 16), _s(v >> 16, 16)
                elif op == 0x27:
                    y, z = _s(v, 16), _s(v >> 16, 16)
                else:
                    x, y, z = (a + _s(v >> k, 10) for a, k in (
                        (x, 0), (y, 10), (z, 20)))
                pos = move(cur, x * FX, y * FX, z * FX)
                if mode == 2 and normal:        # reflection-style mapping
                    seen = [sum(p * q for p, q in zip(
                        normal, facing[i:i + 3])) for i in (0, 3)]
                    ks, kt = (srt or (material.tex_scale,))[0]
                    u = (0.5 + 0.5 * ks * seen[0]) * width
                    w = (0.5 - 0.5 * kt * seen[1]) * height
                else:
                    u = s * m[0] + t * m[2] + m[4]
                    w = s * m[1] + t * m[3] + m[5]
                verts.append(pos + (u, w) + colour + (normal,))
            elif op == 0x20:
                colour, normal = tuple(c / 255 for c in rgb(arg[0])), None
            elif op == 0x21:
                normal = turn(cur, *(_s(arg[0] >> k, 10) / 512
                                     for k in (0, 10, 20)))
                size = math.sqrt(sum(v * v for v in normal)) or 1
                normal = tuple(v / size for v in normal)
                lit = max(0, sum(a * b for a, b in zip(normal, light)))
                colour = tuple(min(1, e + a + d * lit)
                               for e, a, d in zip(emi, amb, diff))
            elif op == 0x22:
                s, t = _s(arg[0], 16) / 16, _s(arg[0] >> 16, 16) / 16
            elif op == 0x40:
                kind, start = arg[0] & 3, len(verts)
            elif op == 0x41:
                close()
                kind = None
            elif op == 0x14:
                cur = stack[arg[0] & 31]
            elif op == 0x1B:
                cur = mul(scaling(*[_s(v, 32) * FX for v in arg]), cur)
            elif op == 0x30:
                diff, amb = ([c / 255 for c in rgb(arg[0] >> k)]
                             for k in (0, 16))
            elif op == 0x31:
                emi = [c / 255 for c in rgb(arg[0] >> 16)]
            elif op not in (0, 0x10):
                raise ValueError('geometry command %02x inside a mesh' % op)
        if kind is not None:
            close()
        return batch


def read_models(data):
    """Return (models, TextureSet or None) of a model file."""
    parts = sections(data, b'BMD0')
    at = parts['MDL0']
    models = [Model(data, at + _u32(data, r), n, data[6])
              for n, r in read_table(data, at + 8)]
    return models, (TextureSet(data, parts['TEX0'])
                    if 'TEX0' in parts else None)


# -- animations ------------------------------------------------------------
class Track:
    """One animated value: a constant, or samples 1, 2 or 4 frames apart."""

    def __init__(self, values, step=1, last=0):
        self.values, self.step, self.last = values, step, last

    def at(self, frame):
        v = self.values
        if len(v) == 1:
            return v[0]
        if self.step == 1 or frame >= self.last:
            # past `last` the remaining samples are one per frame
            i = frame if self.step == 1 else \
                self.last // self.step + frame - self.last
            return v[min(i, len(v) - 1)]
        i, part = divmod(frame, self.step)
        a, b = v[i], v[min(i + 1, len(v) - 1)]
        k = part / self.step
        if isinstance(a, tuple):
            return tuple(p + (q - p) * k for p, q in zip(a, b))
        return a + (b - a) * k


def _samples(frames, info):
    """How many samples a track has, its step and its last stepped frame."""
    step = 1 << (info >> 30)
    last = info >> 16 & 0x1FFF
    if step == 1:
        return frames, 1, frames
    return last // step + frames - last, step, last


class Animation:
    """`kind`: 'joints', 'texture placement', 'texture pattern' or 'colours'.

    `tracks` maps a node number or a material name to its content:
      joints             (translation, rotation, scale); each None (keep the
                         model's value), [Track * 3], or Track for a rotation
      texture placement  [scale s, scale t, (sin, cos), offset s, offset t]
      texture pattern    [(frame, texture name, palette name)]
      colours            {diffuse, ambient, specular, emission, alpha: Track}
    """

    def __init__(self, name, kind, frames):
        self.name, self.kind, self.frames = name, kind, frames
        self.tracks = {}

    def pose(self, frame):
        """The `pose` argument for Model.build."""
        out = {}
        for node, parts in self.tracks.items():
            vals = []
            for p in parts:
                if p is None:
                    vals.append(None)
                elif isinstance(p, Track):
                    vals.append(_orthonormal(p.at(frame)))
                else:
                    vals.append([t.at(frame) for t in p])
            out[node] = vals
        return out

    def tex_pose(self, frame):
        """The `tex_pose` argument for Model.build."""
        out = {}
        for name, (ks, kt, rot, ts, tt) in self.tracks.items():
            out[name] = ((ks.at(frame), kt.at(frame)), rot.at(frame),
                         (ts.at(frame), tt.at(frame)))
        return out

    def pattern(self, frame):
        """{material name: (texture, palette)} for a pattern animation."""
        out = {}
        for name, keys in self.tracks.items():
            now = [k for k in keys if k[0] <= frame] or keys[:1]
            out[name] = now[-1][1:]
        return out

    def summary(self):
        """A JSON-friendly copy of everything."""
        def plain(v):
            if isinstance(v, Track):
                return dict(step=v.step, last=v.last, values=[
                    [round(c, 6) for c in x] if isinstance(x, (tuple, list))
                    else round(x, 6) for x in v.values])
            if isinstance(v, dict):
                return {k: plain(x) for k, x in v.items()}
            if isinstance(v, (list, tuple)):
                return [plain(x) for x in v]
            return v
        return dict(name=self.name, kind=self.kind, frames=self.frames,
                    tracks={str(k): plain(v) for k, v in self.tracks.items()})


def _orthonormal(m):
    """Clean up a rotation blended between two samples."""
    a, b = m[:3], m[3:6]
    n = math.sqrt(sum(v * v for v in a)) or 1
    a = [v / n for v in a]
    k = sum(p * q for p, q in zip(a, b))
    b = [q - k * p for p, q in zip(a, b)]
    n = math.sqrt(sum(v * v for v in b)) or 1
    b = [v / n for v in b]
    return a + b + _cross(a, b)


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0]]


def read_animations(data):
    """Read any animation file; returns a list of Animation."""
    kinds = {b'BCA0': ('JNT0', _joints), b'BTA0': ('SRT0', _placement),
             b'BTP0': ('PAT0', _pattern), b'BMA0': ('MAT0', _colours)}
    magic = bytes(data[:4])
    if magic not in kinds:
        raise ValueError('not an animation file: %r' % magic)
    tag, reader = kinds[magic]
    base = sections(data)[tag]
    return [reader(data, base + _u32(data, r), n)
            for n, r in read_table(data, base + 8)]


def _joints(data, at, name):
    frames, nodes, _flag, pivots, fulls = struct.unpack_from(
        '<2H3I', data, at + 4)
    anim = Animation(name, 'joints', frames)

    def scalar(pos, scale=False):
        """A track of numbers; scales are stored together with 1/scale."""
        info, where = struct.unpack_from('<2I', data, pos)
        n, step, last = _samples(frames, info)
        width = 2 if scale else 1
        read = _fx16 if info >> 29 & 1 else _fx32
        return Track(read(data, at + where, n * width)[::width], step, last)

    def rotation(index):
        if index & 0x8000:
            head, a, b = struct.unpack_from(
                '<H2h', data, at + pivots + 6 * (index & 0x7FFF))
            return tuple(pivot_rotation(head & 15, head >> 4 & 7,
                                        a * FX, b * FX))
        five = struct.unpack_from('<5h', data, at + fulls + 10 * index)
        # the sixth number is spread over the low three bits of the others
        low = five[4] & 7
        for v in five[:4]:
            low = low << 3 | v & 7
        first = [(v >> 3) * FX for v in five[:3]]
        second = [(v >> 3) * FX for v in five[3:]] + [_s(low, 13) * FX]
        return tuple(first + second + _cross(first, second))

    for i in range(nodes):
        pos = at + _u16(data, at + 20 + 2 * i)
        flags = _u32(data, pos)
        node = flags >> 24
        pos += 4
        if flags & 1:
            continue
        trans = rot = scale = None
        if flags & 2:
            trans = [Track([0.0])] * 3
        elif not flags & 4:
            trans = []
            for k in range(3):
                if flags >> 3 + k & 1:
                    trans.append(Track(_fx32(data, pos, 1)))
                    pos += 4
                else:
                    trans.append(scalar(pos))
                    pos += 8
        if flags & 0x40:
            rot = Track([tuple(IDENTITY[:9])])
        elif not flags & 0x80:
            if flags & 0x100:
                rot = Track([rotation(_u16(data, pos))])
                pos += 4
            else:
                info, where = struct.unpack_from('<2I', data, pos)
                n, step, last = _samples(frames, info)
                rot = Track([rotation(v) for v in struct.unpack_from(
                    '<%dH' % n, data, at + where)], step, last)
                pos += 8
        if flags & 0x200:
            scale = [Track([1.0])] * 3
        elif not flags & 0x400:
            scale = []
            for k in range(3):
                if flags >> 11 + k & 1:
                    scale.append(Track(_fx32(data, pos, 1)))
                else:
                    scale.append(scalar(pos, True))
                pos += 8
        anim.tracks[node] = (trans, rot, scale)
    return anim


def _placement(data, at, name):
    anim = Animation(name, 'texture placement', _u16(data, at + 4))
    for mat, rec in read_table(data, at + 8):
        parts = []
        for k in range(5):
            info, value = struct.unpack_from('<2I', data, rec + 8 * k)
            turn_ = k == 2
            if info >> 29 & 1:                  # constant
                parts.append(Track(
                    [tuple(_fx16(struct.pack('<I', value), 0, 2))] if turn_
                    else _fx32(struct.pack('<I', value), 0, 1)))
                continue
            n, step, last = _samples(anim.frames, (info & 0xC0000000) |
                                     (info & 0xFFFF) << 16)
            if turn_:
                vals = _fx16(data, at + value, 2 * n)
                vals = list(zip(vals[::2], vals[1::2]))
            else:
                vals = (_fx16 if info >> 28 & 1 else _fx32)(
                    data, at + value, n)
            parts.append(Track(vals, step, last))
        anim.tracks[mat] = parts
    return anim


def _pattern(data, at, name):
    frames, n_tex, n_pal, tex_at, pal_at = struct.unpack_from(
        '<H2B2H', data, at + 4)

    def names(start, count):
        return [bytes(data[at + start + 16 * i:at + start + 16 * i + 16])
                .split(b'\0')[0].decode('shift_jis', 'replace')
                for i in range(count)]
    textures, palettes = names(tex_at, n_tex), names(pal_at, n_pal)
    anim = Animation(name, 'texture pattern', frames)
    for mat, rec in read_table(data, at + 12):
        count, _flag, _ratio, where = struct.unpack_from('<4H', data, rec)
        keys = []
        for i in range(count):
            frame, tex, pal = struct.unpack_from('<H2B', data,
                                                 at + where + 4 * i)
            keys.append((frame, textures[tex],
                         palettes[pal] if pal < n_pal else None))
        anim.tracks[mat] = keys
    return anim


def _colours(data, at, name):
    anim = Animation(name, 'colours', _u16(data, at + 4))
    for mat, rec in read_table(data, at + 8):
        parts = {}
        for k, part in enumerate(('diffuse', 'ambient', 'specular',
                                  'emission', 'alpha')):
            info = _u32(data, rec + 4 * k)
            where = info & 0xFFFF
            if info >> 29 & 1:
                raw, step, last = [where], 1, 0
            else:
                n, step, last = _samples(anim.frames, info)
                raw = list(data[at + where:at + where + n]) if k == 4 else \
                    list(struct.unpack_from('<%dH' % n, data, at + where))
            parts[part] = Track(raw if k == 4 else [rgb(v) for v in raw],
                                step, last)
        anim.tracks[mat] = parts
    return anim


# -- particles -------------------------------------------------------------
class Particles:
    """A .spa file: emitter settings and the small textures they use.

    `emitters` holds each emitter's settings as plain bytes; they are only
    told apart for file version 12_1.
    """
    # optional blocks, by flag bit, after the first 0x58 bytes
    EXTRA = {8: 12, 9: 12, 10: 8, 11: 12, 16: 20, 24: 8, 25: 8, 26: 16,
             27: 4, 28: 8, 29: 16}

    def __init__(self, data):
        if data[:4] != b' APS':
            raise ValueError('not a particle file')
        self.version = data[4:8].decode('ascii', 'replace')
        self.count, n_tex = struct.unpack_from('<2H', data, 8)
        tex_at = _u32(data, 0x18)
        self.emitters, self.textures = [], []
        at = 0x20
        for _ in range(self.count if self.version == '12_1' else 0):
            flags = _u32(data, at)
            size = 0x58 + sum(n for bit, n in self.EXTRA.items()
                              if flags >> bit & 1)
            self.emitters.append(bytes(data[at:at + size]))
            at += size
        if self.emitters and at != tex_at:
            raise ValueError('emitter sizes do not add up')
        for i in range(n_tex):
            magic, bits, size, pal_at, pal_size, _a, _b, whole = \
                struct.unpack_from('<4s7I', data, tex_at)
            if magic != b' TPS':
                raise ValueError('particle texture %d not found' % i)
            # the same settings as a model texture, packed differently
            param = (bits & 15) << 26 | (bits >> 4 & 7) << 20 | \
                (bits >> 8 & 7) << 23 | (bits >> 16 & 1) << 29 | \
                (bits >> 12 & 15) << 16
            self.textures.append((
                Texture('texture%02d' % i, param,
                        bytes(data[tex_at + 32:tex_at + 32 + size])),
                bytes(data[tex_at + pal_at:tex_at + pal_at + pal_size])))
            tex_at += whole

    def summary(self):
        return dict(version=self.version, emitters=[
            dict(number=i, flags='%08x' % _u32(e, 0), texture=e[0x47],
                 settings=e.hex()) for i, e in enumerate(self.emitters)],
            emitter_count=self.count,
            textures=[dict(number=i, format=FORMATS[t.format],
                           width=t.width, height=t.height)
                      for i, (t, _p) in enumerate(self.textures)])


# -- exporters -------------------------------------------------------------
def safe_name(name):
    return ''.join(c if c.isalnum() or c in '._-@' else '_'
                   for c in name) or '_'


class Skin:
    """What an exporter needs to know about a material's picture.

    `path` is the PNG as wrapped by plain repetition: mirrored axes are
    already unfolded in it, which `unfolded` (1 or 2 per axis) tells.
    `plain` is the PNG of the texture as it is.
    """

    def __init__(self, width, height, plain, path, unfolded, translucent,
                 holes):
        self.width, self.height = width, height
        self.plain, self.path, self.unfolded = plain, path, unfolded
        self.translucent, self.holes = translucent, holes


def unfold(width, height, rgba, across, down):
    """Append the mirror image, for programs that can only repeat."""
    rows = [rgba[y * width * 4:(y + 1) * width * 4] for y in range(height)]
    if across:
        rows = [r + b''.join(r[x * 4:x * 4 + 4]
                             for x in reversed(range(width))) for r in rows]
    if down:
        rows += rows[::-1]
    return len(rows[0]) // 4, len(rows), b''.join(rows)


def _faces(batch):
    """Triangles, turned round when only their back is meant to be seen."""
    mat = batch.material
    turned = mat.show_back and not mat.show_front
    return [(a, c, b) for a, b, c in batch.tris] if turned else batch.tris


def write_obj(path, batches, skins):
    """Write PATH.obj and PATH.mtl; corner colours follow the positions."""
    base = os.path.basename(path)
    lines = ['mtllib %s.mtl' % base]
    n = 1
    used = {}
    for number, batch in enumerate(batches):
        mat = batch.material
        used[mat.name] = mat
        skin = skins.get(mat.name)
        w = skin.width * skin.unfolded[0] if skin else 1
        h = skin.height * skin.unfolded[1] if skin else 1
        lines += ['g %s_%d' % (safe_name(batch.shape.name), number),
                  'usemtl %s' % safe_name(mat.name)]
        lines += ['v %.6g %.6g %.6g %.4g %.4g %.4g' % (v[:3] + v[5:8])
                  for v in batch.verts]
        lines += ['vt %.6g %.6g' % (v[3] / w, 1 - v[4] / h)
                  for v in batch.verts]
        lines += ['f ' + ' '.join('%d/%d' % (n + i, n + i) for i in tri)
                  for tri in _faces(batch)]
        n += len(batch.verts)
    with open(path + '.obj', 'w') as out:
        out.write('\n'.join(lines) + '\n')
    lines = []
    for name, mat in used.items():
        lines += ['newmtl %s' % safe_name(name), 'Kd 1 1 1', 'Ks 0 0 0',
                  'illum 1']
        if 0 < mat.alpha < 31:
            lines.append('d %.4g' % (mat.alpha / 31))
        skin = skins.get(name)
        if skin:
            rel = os.path.relpath(skin.path, os.path.dirname(path) or '.')
            rel = rel.replace(os.sep, '/')
            lines.append('map_Kd %s' % rel)
            if skin.translucent or skin.holes:
                lines.append('map_d -imfchan m %s' % rel)
    with open(path + '.mtl', 'w') as out:
        out.write('\n'.join(lines) + '\n')


def write_gltf(path, batches, skins, name='model'):
    """Write a single self-contained glTF 2.0 file."""
    blob = bytearray()
    views, accessors, materials, mat_ids = [], [], [], {}
    images, samplers, textures = [], [], []

    def store(kind, code, fmt, rows, target, bounds=False, normalized=False):
        while len(blob) % 4:
            blob.append(0)
        views.append(dict(buffer=0, byteOffset=len(blob), byteLength=0,
                          target=target))
        flat = [v for r in rows for v in r]
        blob.extend(struct.pack('<%d%s' % (len(flat), fmt), *flat))
        views[-1]['byteLength'] = len(blob) - views[-1]['byteOffset']
        entry = dict(bufferView=len(views) - 1, componentType=code,
                     count=len(rows), type=kind)
        if normalized:
            entry['normalized'] = True
        if bounds:
            # as 32-bit floats, so that they equal the stored extremes
            columns = list(zip(*rows))
            for key, pick in (('min', min), ('max', max)):
                entry[key] = list(struct.unpack('<%df' % len(columns),
                                                struct.pack(
                    '<%df' % len(columns), *[pick(c) for c in columns])))
        accessors.append(entry)
        return len(accessors) - 1

    def material(mat):
        if mat.name in mat_ids:
            return mat_ids[mat.name]
        pbr = dict(metallicFactor=0, roughnessFactor=1)
        entry = dict(name=mat.name, pbrMetallicRoughness=pbr,
                     extensions={'KHR_materials_unlit': {}},
                     doubleSided=mat.show_back and mat.show_front)
        alpha = mat.alpha / 31 if mat.alpha else 1
        if alpha < 1:
            pbr['baseColorFactor'] = [1, 1, 1, round(alpha, 4)]
        skin = skins.get(mat.name)
        if skin:
            with open(skin.plain, 'rb') as handle:
                uri = 'data:image/png;base64,' + base64.b64encode(
                    handle.read()).decode()
            image = next((i for i, im in enumerate(images)
                          if im['uri'] == uri), None)
            if image is None:
                image = len(images)
                images.append(dict(uri=uri, name=os.path.splitext(
                    os.path.basename(skin.plain))[0]))
            modes = dict(clamp=33071, repeat=10497, mirror=33648)
            sampler = dict(magFilter=9728, minFilter=9728,
                           wrapS=modes[mat.wrap(0)], wrapT=modes[mat.wrap(1)])
            if sampler not in samplers:
                samplers.append(sampler)
            textures.append(dict(source=image,
                                 sampler=samplers.index(sampler)))
            pbr['baseColorTexture'] = dict(index=len(textures) - 1)
        if alpha < 1 or skin and skin.translucent:
            entry['alphaMode'] = 'BLEND'
        elif skin and skin.holes:
            entry['alphaMode'] = 'MASK'
        mat_ids[mat.name] = len(materials)
        materials.append(entry)
        return mat_ids[mat.name]

    prims = []
    for batch in batches:
        if not batch.tris:
            continue
        index, verts, order = {}, [], []
        for tri in _faces(batch):
            for i in tri:
                v = batch.verts[i]
                if v not in index:
                    index[v] = len(verts)
                    verts.append(v)
                order.append(index[v])
        skin = skins.get(batch.material.name)
        w, h = (skin.width, skin.height) if skin else (1, 1)
        attrs = dict(
            POSITION=store('VEC3', 5126, 'f', [v[:3] for v in verts], 34962,
                           True),
            # colours are stored linear, as the format asks
            COLOR_0=store('VEC4', 5123, 'H', [
                [round(min(1, max(0, c)) ** 2.2 * 65535) for c in v[5:8]] +
                [65535] for v in verts], 34962, normalized=True))
        if skin:
            attrs['TEXCOORD_0'] = store('VEC2', 5126, 'f', [
                (v[3] / w, v[4] / h) for v in verts], 34962)
        if all(v[8] for v in verts):
            attrs['NORMAL'] = store('VEC3', 5126, 'f',
                                    [v[8] for v in verts], 34962)
        wide = len(verts) > 0xFFFE
        prims.append(dict(
            attributes=attrs, material=material(batch.material),
            indices=store('SCALAR', 5125 if wide else 5123,
                          'I' if wide else 'H', [(i,) for i in order],
                          34963)))
    doc = dict(asset=dict(version='2.0'), scene=0, scenes=[dict(nodes=[0])],
               nodes=[dict(name=name, mesh=0)],
               meshes=[dict(name=name, primitives=prims)],
               materials=materials, accessors=accessors, bufferViews=views,
               buffers=[dict(byteLength=len(blob), uri=(
                   'data:application/octet-stream;base64,' +
                   base64.b64encode(bytes(blob)).decode()))],
               extensionsUsed=['KHR_materials_unlit'])
    if textures:
        doc.update(images=images, samplers=samplers, textures=textures)
    if not prims:
        doc = dict(asset=dict(version='2.0'), scene=0,
                   scenes=[dict(nodes=[0])], nodes=[dict(name=name)])
    with open(path, 'w') as out:
        json.dump(doc, out, separators=(',', ':'))
