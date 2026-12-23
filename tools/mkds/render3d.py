"""A small software renderer for previews of models and collision meshes.

Takes `Batch` objects (see model3d) and pictures for their materials.  Uses
numpy when it is installed; otherwise plain Python draws a smaller image.
"""
import math

try:
    import numpy as np
except ImportError:
    np = None

BACKGROUND = (92, 100, 112)


class Picture:
    """A decoded texture ready for sampling."""

    def __init__(self, width, height, rgba, translucent=False):
        self.width, self.height, self.rgba = width, height, rgba
        self.translucent = translucent
        self._grid = None

    @property
    def grid(self):
        if self._grid is None:
            self._grid = np.frombuffer(self.rgba, np.uint8).reshape(
                self.height, self.width, 4).astype(np.float32) / 255
        return self._grid


def rotation(yaw, pitch):
    """A view: the viewer's right, up and backward directions."""
    cy, sy = math.cos(yaw), math.sin(yaw)
    cp, sp = math.cos(pitch), math.sin(pitch)
    return (cy, 0.0, -sy, -sy * sp, cp, -cy * sp, sy * cp, sp, cy * cp)


QUARTER = rotation(math.radians(32), math.radians(22))
TOP = (1.0, 0.0, 0.0, 0.0, 0.0, -1.0, 0.0, 1.0, 0.0)


class PlainMaterial:
    """What the renderer needs to know when there is no model material."""
    name, alpha, mode, show_front, show_back = 'plain', 31, 0, True, True
    keeps_depth = True

    @staticmethod
    def wrap(_axis):
        return 'clamp'


class Mesh:
    """Coloured triangles in the shape of a `Batch`."""

    def __init__(self, material=PlainMaterial):
        self.material, self.verts, self.tris = material, [], []


def _wrapped(v, size, how):
    """Texel number for texture coordinate v (a float)."""
    i = math.floor(v)
    if how == 'clamp':
        return min(max(i, 0), size - 1)
    if how == 'mirror' and i // size & 1:
        return size - 1 - i % size
    return i % size


def _wrap_array(v, size, how):
    i = np.floor(v).astype(np.int64)
    if how == 'clamp':
        return np.clip(i, 0, size - 1)
    j = i % size
    return np.where(i // size & 1, size - 1 - j, j) if how == 'mirror' else j


def _project(batches, view, size, flat, frame):
    """Per batch, vertices as (x, y, 1/depth, s, t, r, g, b)."""
    r, u, b = view[0:3], view[3:6], view[6:9]
    seen = [[(v[0] * r[0] + v[1] * r[1] + v[2] * r[2],
              v[0] * u[0] + v[1] * u[1] + v[2] * u[2],
              v[0] * b[0] + v[1] * b[1] + v[2] * b[2])
             for v in batch.verts] for batch in batches]
    points = []
    for batch in frame or batches:
        for i in {i for t in batch.tris for i in t}:
            v = batch.verts[i]
            points.append(tuple(v[0] * a[0] + v[1] * a[1] + v[2] * a[2]
                                for a in (r, u, b)))
    if not points:
        return None
    low = [min(p[i] for p in points) for i in range(3)]
    high = [max(p[i] for p in points) for i in range(3)]
    mid = [(a + c) / 2 for a, c in zip(low, high)]
    reach = max(math.dist(low, high) / 2, 1e-6)
    # the viewer stands a few radii away; a flat view is just very far off
    dist = reach * (4000 if flat else 4)
    x0 = y0 = math.inf
    x1 = y1 = -math.inf
    for p in points:
        k = 1 / (dist - (p[2] - mid[2]))
        x, y = (p[0] - mid[0]) * k, (p[1] - mid[1]) * k
        x0, x1, y0, y1 = min(x0, x), max(x1, x), min(y0, y), max(y1, y)
    zoom = size * 0.94 / max(x1 - x0, y1 - y0, 1e-9)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    out = []
    for part, batch in zip(seen, batches):
        rows = []
        for p, v in zip(part, batch.verts):
            k = 1 / (dist - (p[2] - mid[2]))
            rows.append((size / 2 + ((p[0] - mid[0]) * k - cx) * zoom,
                         size / 2 - ((p[1] - mid[1]) * k - cy) * zoom,
                         k * dist) + tuple(v[3:8]))
        out.append(rows)
    return out


def render(batches, pictures=None, size=512, view=QUARTER, flat=False,
           background=BACKGROUND, frame=None):
    """Draw and return (width, height, RGBA bytes).

    `pictures` maps material names to Picture objects.  The view is fitted to
    the batches in `frame`, or else to what is drawn.
    """
    pictures = pictures or {}
    batches = [b for b in batches if b.tris]
    fine = 2 if np is not None else 1
    if np is None:
        size = min(size, 256)
    full = size * fine
    placed = _project(batches, view, full, flat, frame)
    if placed is None:
        return size, size, bytes(background + (255,)) * (size * size)
    if np is not None:
        colour = np.empty((full, full, 3), np.float32)
        colour[:] = [c / 255 for c in background]
        depth = np.zeros((full, full), np.float32)
        draw = _triangle_np
    else:
        colour = [[c / 255 for c in background]
                  for _ in range(full * full)]
        depth = [0.0] * (full * full)
        draw = _triangle

    def is_clear(batch):
        pic = pictures.get(batch.material.name)
        return batch.material.mode == 3 or 0 < batch.material.alpha < 31 or \
            bool(pic and pic.translucent)
    # like the hardware: solid polygons first, see-through ones over them
    order = sorted(range(len(batches)), key=lambda i: is_clear(batches[i]))
    for i in order:
        batch, rows = batches[i], placed[i]
        mat = batch.material
        pic = pictures.get(mat.name)
        clear = is_clear(batch)
        for tri in batch.tris:
            a, b, c = (rows[k] for k in tri)
            area = (b[0] - a[0]) * (c[1] - a[1]) - \
                (c[0] - a[0]) * (b[1] - a[1])
            if abs(area) < 1e-9:
                continue
            front = area < 0                # screen y runs down
            if not (mat.show_front if front else mat.show_back):
                continue
            draw(colour, depth, full, (a, b, c), area, mat, pic, clear)
    if np is not None:
        colour = colour.reshape(size, fine, size, fine, 3).mean((1, 3))
        out = np.full((size, size, 4), 255, np.uint8)
        out[..., :3] = (np.clip(colour, 0, 1) * 255 + 0.5).astype(np.uint8)
        return size, size, out.tobytes()
    return size, size, b''.join(
        bytes([min(255, int(v * 255 + 0.5)) for v in p]) + b'\xff'
        for p in colour)


def _triangle_np(colour, depth, size, corners, area, mat, pic, clear):
    a, b, c = corners
    xs, ys = [p[0] for p in corners], [p[1] for p in corners]
    x0, x1 = max(0, int(min(xs))), min(size - 1, int(max(xs)) + 1)
    y0, y1 = max(0, int(min(ys))), min(size - 1, int(max(ys)) + 1)
    if x0 > x1 or y0 > y1:
        return
    px = np.arange(x0, x1 + 1, dtype=np.float32) + 0.5
    py = (np.arange(y0, y1 + 1, dtype=np.float32) + 0.5)[:, None]
    wb = ((px - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (py - a[1])) / area
    wc = ((b[0] - a[0]) * (py - a[1]) - (px - a[0]) * (b[1] - a[1])) / area
    wa = 1 - wb - wc
    near = wa * a[2] + wb * b[2] + wc * c[2]
    old = depth[y0:y1 + 1, x0:x1 + 1]
    hit = (wa >= 0) & (wb >= 0) & (wc >= 0) & (near > old)
    rows, cols = np.nonzero(hit)
    if not len(rows):
        return
    k = near[rows, cols]
    wa, wb, wc = (w[rows, cols] * p[2] / k
                  for w, p in ((wa, a), (wb, b), (wc, c)))
    paint = np.stack([wa * a[i] + wb * b[i] + wc * c[i]
                      for i in (5, 6, 7)], 1)
    alpha = np.full(len(rows), mat.alpha / 31 if mat.alpha else 1.0,
                    np.float32)
    if pic:
        s = _wrap_array(wa * a[3] + wb * b[3] + wc * c[3], pic.width,
                        mat.wrap(0))
        t = _wrap_array(wa * a[4] + wb * b[4] + wc * c[4], pic.height,
                        mat.wrap(1))
        texel = pic.grid[t, s]
        if mat.mode == 1:                       # laid over the plain colour
            cover = texel[:, 3:]
            paint = paint * (1 - cover) + texel[:, :3] * cover
        else:
            paint = paint * texel[:, :3]
            alpha = alpha * texel[:, 3]
        keep = alpha > 0.01
        rows, cols, k = rows[keep], cols[keep], k[keep]
        paint, alpha = paint[keep], alpha[keep]
    rows, cols = rows + y0, cols + x0
    if clear:
        alpha = alpha[:, None]
        paint = paint * alpha + colour[rows, cols] * (1 - alpha)
    colour[rows, cols] = paint
    if not clear or mat.keeps_depth:
        depth[rows, cols] = k


def _triangle(colour, depth, size, corners, area, mat, pic, clear):
    a, b, c = corners
    xs, ys = [p[0] for p in corners], [p[1] for p in corners]
    base = mat.alpha / 31 if mat.alpha else 1.0
    wrap_s, wrap_t = mat.wrap(0), mat.wrap(1)
    for y in range(max(0, int(min(ys))), min(size - 1, int(max(ys)) + 1) + 1):
        py = y + 0.5 - a[1]
        for x in range(max(0, int(min(xs))),
                       min(size - 1, int(max(xs)) + 1) + 1):
            px = x + 0.5 - a[0]
            wb = (px * (c[1] - a[1]) - (c[0] - a[0]) * py) / area
            wc = ((b[0] - a[0]) * py - px * (b[1] - a[1])) / area
            wa = 1 - wb - wc
            if wa < 0 or wb < 0 or wc < 0:
                continue
            k = wa * a[2] + wb * b[2] + wc * c[2]
            at = y * size + x
            if k <= depth[at]:
                continue
            wa, wb, wc = wa * a[2] / k, wb * b[2] / k, wc * c[2] / k
            paint = [wa * a[i] + wb * b[i] + wc * c[i] for i in (5, 6, 7)]
            alpha = base
            if pic:
                s = _wrapped(wa * a[3] + wb * b[3] + wc * c[3], pic.width,
                             wrap_s)
                t = _wrapped(wa * a[4] + wb * b[4] + wc * c[4], pic.height,
                             wrap_t)
                i = (t * pic.width + s) * 4
                texel = [v / 255 for v in pic.rgba[i:i + 4]]
                if mat.mode == 1:
                    paint = [p * (1 - texel[3]) + q * texel[3]
                             for p, q in zip(paint, texel)]
                else:
                    paint = [p * q for p, q in zip(paint, texel)]
                    alpha *= texel[3]
                if alpha <= 0.01:
                    continue
            if clear:
                paint = [p * alpha + q * (1 - alpha)
                         for p, q in zip(paint, colour[at])]
            colour[at] = paint
            if not clear or mat.keeps_depth:
                depth[at] = k


def strip(images, columns=8):
    """Put (width, height, RGBA) pictures of one size on a sheet."""
    w, h = images[0][:2]
    blank = bytes(BACKGROUND + (255,)) * w
    rows = []
    for i in range(0, len(images), columns):
        line = images[i:i + columns]
        for y in range(h):
            rows += [im[2][y * w * 4:(y + 1) * w * 4] for im in line]
            if len(images) > columns:
                rows += [blank] * (columns - len(line))
    return w * min(columns, len(images)), h * -(-len(images) // columns), \
        b''.join(rows)
