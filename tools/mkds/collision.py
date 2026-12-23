"""Course collision files (.kcl): triangles stored as planes, plus a tree that
finds the ones near a point.  See docs/formats-3d.md.
"""
import colorsys
import struct

FX = 1 / 4096.0


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


class Collision:
    """`triangles` holds (corner, corner, corner, attribute, normal)."""

    def __init__(self, data):
        head = struct.unpack_from('<4I4i3I4I', data, 0)
        if head[0] != 0x3C:
            raise ValueError('not a collision file')
        self.offsets = head[:4]
        points, normals, faces, tree = head[:4]
        faces += 16                         # the list is numbered from one
        self.thickness = head[4] * FX
        self.origin = tuple(v * FX for v in head[5:8])
        self.masks, self.shifts = head[8:11], head[11:14]
        self.radius = head[14] * FX
        self.points = [tuple(v * FX for v in p) for p in
                       struct.iter_unpack('<3i', data[points:points + (
                           normals - points) // 12 * 12])]
        self.normals = [tuple(v * FX for v in n) for n in
                        struct.iter_unpack('<3h', data[normals:normals + (
                            faces - normals) // 6 * 6])]
        self.faces = list(struct.iter_unpack(
            '<i6H', data[faces:faces + (tree - faces) // 16 * 16]))
        self.tree = bytes(data[tree:])
        self.triangles, self.skipped = [], 0
        for height, at, front, e1, e2, e3, attr in self.faces:
            try:
                n, a, b, c = (self.normals[i] for i in (front, e1, e2, e3))
                p = self.points[at]
                p2, p3 = _cross(b, n), _cross(a, n)
                k2, k3 = height * FX / _dot(p2, c), height * FX / _dot(p3, c)
            except (IndexError, ZeroDivisionError):
                self.skipped += 1
                continue
            self.triangles.append((
                p, tuple(u + v * k2 for u, v in zip(p, p2)),
                tuple(u + v * k3 for u, v in zip(p, p3)), attr, n))

    def cells(self):
        """Size and count of the top-level cells, as (size, (x, y, z))."""
        size = 1 << self.shifts[0]
        return size, tuple(((~m & 0xFFFFFFFF) + 1) // size
                                for m in self.masks)

    def near(self, x, y, z):
        """Numbers (from 0) of the triangles listed for the cell of a point."""
        at = []
        for v, low, mask in zip((x, y, z), self.origin, self.masks):
            v = int(v - low)
            if v < 0 or v & mask:
                return []
            at.append(v)
        x, y, z = at
        shift, sx, sxy = self.shifts
        cell = (z >> shift) << sxy | (y >> shift) << sx | x >> shift
        base = 0
        while True:
            node = struct.unpack_from('<I', self.tree, base + 4 * cell)[0]
            if node >> 31:                      # a list, zero at its end
                at = base + (node & 0x7FFFFFFF) + 2
                out = []
                while True:
                    n = struct.unpack_from('<H', self.tree, at)[0]
                    if not n:
                        return out
                    out.append(n - 1)
                    at += 2
            base += node                        # eight cells of half the size
            shift -= 1
            cell = (z >> shift & 1) << 2 | (y >> shift & 1) << 1 | \
                x >> shift & 1


# -- pictures of it --------------------------------------------------------
# Surface kinds whose use shows in the drawn courses; the colours are ours.
KIND_COLOURS = {
    0: (150, 150, 155), 1: (226, 205, 130), 2: (225, 235, 245),
    3: (92, 158, 72), 5: (60, 112, 50), 6: (112, 80, 48), 7: (255, 150, 30),
    8: (120, 95, 80), 9: (170, 110, 190), 10: (45, 80, 60),
    11: (40, 70, 160), 12: (255, 90, 60), 13: (185, 165, 140),
    16: (150, 90, 160), 17: (70, 170, 200), 18: (255, 220, 40),
    21: (140, 120, 170)}


def kind(attr):
    """The surface kind: five bits of the attribute."""
    return attr >> 8 & 31


def colour_of(attr):
    """A colour per kind, varied a little by the three bits below it."""
    base = KIND_COLOURS.get(kind(attr))
    if base is None:
        base = [int(255 * c) for c in
                colorsys.hsv_to_rgb(kind(attr) * 0.137 % 1, 0.6, 0.85)]
    k = 1 - (attr >> 5 & 7) * 0.05
    return tuple(c / 255 * k for c in base)


def to_meshes(collision, scale=1 / 16, up_only=False):
    """One mesh per attribute; the scale is that of the drawn courses."""
    from .render3d import Mesh
    from types import SimpleNamespace
    meshes = {}
    for *corners, attr, normal in collision.triangles:
        if up_only and normal[1] < 0.05:
            continue
        if attr not in meshes:
            mesh = meshes[attr] = Mesh(SimpleNamespace(
                name='kind%02d_%04x' % (kind(attr), attr), alpha=31, mode=0,
                show_front=True, show_back=True, wrap=lambda axis: 'clamp'))
            mesh.shape = SimpleNamespace(name=mesh.material.name)
        mesh = meshes[attr]
        light = 0.62 + 0.3 * max(0, normal[1]) + 0.08 * normal[0]
        colour = tuple(c * light for c in colour_of(attr))
        n = len(mesh.verts)
        mesh.verts += [tuple(v * scale for v in p) + (0, 0) + colour +
                       (normal,) for p in corners]
        mesh.tris.append((n, n + 1, n + 2))
    return [meshes[a] for a in sorted(meshes)]


def write_obj(path, collision):
    """Write PATH.obj and PATH.mtl, one material per attribute."""
    import os
    meshes = to_meshes(collision)
    out, n = ['mtllib %s.mtl' % os.path.basename(path)], 1
    mtl = []
    for mesh in meshes:
        name = mesh.material.name
        out += ['g ' + name, 'usemtl ' + name]
        out += ['v %.6g %.6g %.6g' % v[:3] for v in mesh.verts]
        out += ['f %d %d %d' % tuple(n + i for i in t) for t in mesh.tris]
        n += len(mesh.verts)
        mtl += ['newmtl ' + name, 'Kd %.4g %.4g %.4g' % colour_of(
            int(name[-4:], 16)), 'Ks 0 0 0', 'illum 1']
    for ext, lines in (('.obj', out), ('.mtl', mtl)):
        with open(path + ext, 'w') as handle:
            handle.write('\n'.join(lines) + '\n')
