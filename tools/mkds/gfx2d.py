"""Readers and renderers for the 2D graphics files.

Everything decodes to plain Python objects; pictures are `Canvas` objects whose
pixels go straight to `png.write_png`.  docs/formats-2d.md describes the files.

Colours are kept as one integer per pixel, laid out so that its four bytes in
memory order are red, green, blue, alpha.
"""
import struct
import sys
from array import array

from . import png

CLEAR = 0
MISSING = (255, 0, 255)             # shown where a palette has no such colour
OBJ_SIZES = (                       # [shape][size] -> width, height
    ((8, 8), (16, 16), (32, 32), (64, 64)),
    ((16, 8), (32, 8), (32, 16), (64, 32)),
    ((8, 16), (8, 32), (16, 32), (32, 64)))


class FormatError(ValueError):
    """The data is not what the reader expects."""


def u16(data, at):
    return struct.unpack_from('<H', data, at)[0]


def u32(data, at):
    return struct.unpack_from('<I', data, at)[0]


def rgba(r, g, b, a=255):
    return int.from_bytes(bytes((r, g, b, a)), sys.byteorder)


def rgb555(value):
    """Widen a 15-bit colour (red in the low bits) to 8 bits a channel."""
    return tuple(c << 3 | c >> 2
                 for c in (value & 31, value >> 5 & 31, value >> 10 & 31))


# -- pictures --------------------------------------------------------------
class Canvas:
    def __init__(self, width, height, fill=CLEAR):
        self.width, self.height = width, height
        self.pixels = array('I', [fill]) * (width * height)

    def tobytes(self):
        return self.pixels.tobytes()

    def save(self, path):
        png.write_png(path, self.width, self.height, self.tobytes())

    def draw(self, other, x, y, skip_clear=True):
        """Place another canvas; its clear pixels leave this one alone."""
        x0, x1 = max(x, 0), min(x + other.width, self.width)
        if x0 >= x1:
            return
        for row in range(max(0, -y), min(other.height, self.height - y)):
            at = row * other.width - x
            part = other.pixels[at + x0:at + x1]
            to = (y + row) * self.width
            if skip_clear and 0 in part:
                for i, value in enumerate(part, to + x0):
                    if value:
                        self.pixels[i] = value
            else:
                self.pixels[to + x0:to + x1] = part

    def crop(self, x, y, width, height):
        out = Canvas(width, height)
        out.draw(self, -x, -y, False)
        return out


_FONT = {                           # 3x5 digits for contact sheets
    '0': (7, 5, 5, 5, 7), '1': (2, 6, 2, 2, 7), '2': (7, 1, 7, 4, 7),
    '3': (7, 1, 7, 1, 7), '4': (5, 5, 7, 1, 1), '5': (7, 4, 7, 1, 7),
    '6': (7, 4, 7, 5, 7), '7': (7, 1, 1, 1, 1), '8': (7, 5, 7, 5, 7),
    '9': (7, 5, 7, 1, 7)}


def draw_number(canvas, x, y, number, colour=None):
    colour = colour or rgba(90, 90, 90)
    for char in str(number):
        for row, bits in enumerate(_FONT[char]):
            for col in range(3):
                if bits & 4 >> col and x + col < canvas.width \
                        and y + row < canvas.height:
                    canvas.pixels[(y + row) * canvas.width + x + col] = colour
        x += 4


def contact_sheet(pictures, max_width=1024, gap=4):
    """Put numbered pictures on one sheet, row by row.  None is skipped."""
    label = 7
    spots, x, y, tall, wide = [], gap, gap, 0, 0
    for i, pic in enumerate(pictures):
        if pic is None:
            continue
        w = max(pic.width, 4 * len(str(i)))
        if x > gap and x + w + gap > max_width:
            x, y, tall = gap, y + tall + gap, 0
        spots.append((i, pic, x, y))
        x += w + gap
        tall = max(tall, pic.height + label)
        wide = max(wide, x)
    if not spots:
        return None
    sheet = Canvas(wide, y + tall + gap)
    for i, pic, x, y in spots:
        draw_number(sheet, x, y, i)
        sheet.draw(pic, x, y + label)
    return sheet


# -- the shared file frame -------------------------------------------------
def sections(data, magic=None):
    """Split a file into {tag: body}; repeated tags keep the first one.

    Tags read in file order are given the way they are usually written, that
    is, reversed.  Old files count section sizes without the 8-byte section
    head, which shows in the sizes not adding up.
    """
    if len(data) < 16:
        raise FormatError('file too short')
    if magic and data[:4] not in magic:
        raise FormatError('unexpected signature %r' % data[:4])
    start, count = struct.unpack_from('<2H', data, 12)
    for extra in (0, 8):
        found, at = {}, start
        for _ in range(count):
            if at + 8 > len(data):
                break
            tag = data[at:at + 4][::-1]
            size = u32(data, at + 4) + extra
            if size < 8 or at + size > len(data) + 3:
                break
            found.setdefault(tag.decode('latin1'), bytes(
                data[at + 8:at + size]))
            at += size
        else:
            if count == 1 and not extra and at + 8 == len(data):
                continue                            # old single-section file
            return found
    raise FormatError('sections do not add up')


# -- palettes --------------------------------------------------------------
class Palette:
    """Colours by position.  `extended`: 256-colour palettes, one per bank."""

    def __init__(self, colours, eight=False, extended=False):
        self.colours = colours                      # {position: (r, g, b)}
        self.eight, self.extended = eight, extended
        self._luts = {}

    @property
    def banks(self):
        step = 256 if self.eight else 16
        return sorted({pos // step for pos in self.colours})

    def has(self, bank, eight):
        return (bank * 256 if self.extended else 0) in self.colours \
            if eight else bank * 16 + 1 in self.colours

    def lut(self, bank, eight, clear=True):
        """Colour integers for one bank; number 0 is clear by default."""
        key = bank, eight, clear
        if key not in self._luts:
            if eight:
                base, count = (bank * 256 if self.extended else 0), 256
            else:
                base, count = bank * 16, 16
            lut = [rgba(*self.colours.get(base + i, MISSING))
                   for i in range(count)]
            if clear:
                lut[0] = CLEAR
            self._luts[key] = lut
        return self._luts[key]

    def swatches(self, size=8):
        """Sixteen colours a row, in palette order."""
        rows = max(self.colours) // 16 + 1
        out = Canvas(16 * size, rows * size)
        for pos, colour in self.colours.items():
            chip = Canvas(size, size, rgba(*colour))
            out.draw(chip, pos % 16 * size, pos // 16 * size)
        return out


class GreyPalette(Palette):
    """Stands in when nothing is known: brighter means a higher number."""

    def __init__(self):
        super().__init__({i: (0, 0, 0) for i in range(256)})

    def has(self, bank, eight):
        return True

    def lut(self, bank, eight, clear=True):
        n = 255 if eight else 15
        lut = [rgba(*[v * 255 // n] * 3) for v in range(n + 1)]
        if clear:
            lut[0] = CLEAR
        return lut


def colours_from(raw):
    return [rgb555(v) for v in struct.unpack('<%dH' % (len(raw) // 2),
                                             raw[:len(raw) & ~1])]


def read_palette(data):
    """NCLR: depth, an extended flag, colours, and maybe a list of banks."""
    parts = sections(data, (b'RLCN', b'RPCN'))
    body = parts['PLTT']
    depth, extended = struct.unpack_from('<2I', body, 0)
    if depth not in (3, 4):
        raise FormatError('palette depth %d' % depth)
    eight = depth == 4
    colours = colours_from(body[u32(body, 12):])
    step = 256 if eight else 16
    where = None
    if 'PCMP' in parts:
        listing = parts['PCMP']
        count, at = u16(listing, 0), u32(listing, 4)
        where = struct.unpack_from('<%dH' % count, listing, at)
    placed = {}
    for i, colour in enumerate(colours):
        chunk = i // step
        if where and chunk < len(where):
            chunk = where[chunk]
        placed[chunk * step + i % step] = colour
    return Palette(placed, eight, bool(extended))


def raw_palette(data):
    return Palette(dict(enumerate(colours_from(data))))


# -- tiles -----------------------------------------------------------------
class Tiles:
    """8x8 tiles.  `shift` is None for 2D sprite mapping (32 tiles a row),
    else the 1D boundary: a sprite's number counts 32 << shift bytes."""

    def __init__(self, data, eight=False, columns=None, shift=None):
        self.data, self.eight = bytes(data), eight
        self.columns, self.shift = columns, shift
        self.size = 64 if eight else 32
        self.count = len(self.data) // self.size
        self._cache = {}

    def rows(self, number):
        """Eight tuples of eight colour numbers, or None past the end."""
        if number in self._cache:
            return self._cache[number]
        if not 0 <= number < self.count:
            return None
        raw = self.data[number * self.size:(number + 1) * self.size]
        if not self.eight:
            raw = bytes(v for b in raw for v in (b & 15, b >> 4))
        rows = [tuple(raw[i:i + 8]) for i in range(0, 64, 8)]
        self._cache[number] = rows
        return rows

    def picture(self, number, lut, hflip=False, vflip=False):
        rows = self.rows(number)
        if rows is None:
            return None
        out = Canvas(8, 8)
        out.pixels = array('I', [
            lut[v] for row in (rows[::-1] if vflip else rows)
            for v in (row[::-1] if hflip else row)])
        return out

    def sheet(self, palette, columns=None, banks=None, clear=True):
        """All tiles in order; `banks` may name a palette bank per tile."""
        columns = columns or self.columns or 32
        columns = min(columns, max(self.count, 1))
        out = Canvas(8 * columns, 8 * max(1, -(-self.count // columns)))
        banks = banks or {}
        first = palette.banks[0] if not self.eight and palette.banks and \
            not palette.eight else 0
        for n in range(self.count):
            lut = palette.lut(banks.get(n, first), self.eight, clear)
            out.draw(self.picture(n, lut), n % columns * 8, n // columns * 8)
        return out


def read_tiles(data):
    """NCGR: size in tiles, depth, sprite mapping, then the pixels."""
    body = sections(data, (b'RGCN',))['CHAR']
    rows, columns, depth, mapping, linear, size, at = struct.unpack_from(
        '<2H5I', body, 0)
    if depth not in (3, 4):
        raise FormatError('tile depth %d' % depth)
    if linear & 0xFF:
        raise FormatError('pixels stored as a plain bitmap')
    shift = None
    if mapping & 0xFF == 0x10:
        shift = mapping >> 20 & 3
    elif mapping:
        raise FormatError('sprite mapping %#x' % mapping)
    if columns == 0xFFFF:
        columns = None
    return Tiles(body[at:at + size], depth == 4, columns, shift)


# -- screens ---------------------------------------------------------------
class Screen:
    """`entries`: (tile, hflip, vflip, bank), row by row over the screen."""

    def __init__(self, width, height, entries, mode=0, kind=0):
        self.width, self.height, self.entries = width, height, entries
        self.mode, self.kind = mode, kind

    @property
    def eight(self):
        return self.mode != 0

    def misses(self, tiles):
        """How many entries point past the end of a tile file."""
        return sum(e[0] >= tiles.count for e in self.entries)

    def banks(self):
        return {e[3] for e in self.entries}

    def render(self, tiles, palette):
        out = Canvas(self.width, self.height)
        cache, across = {}, self.width // 8
        for i, entry in enumerate(self.entries):
            if entry not in cache:
                tile, hflip, vflip, bank = entry
                cache[entry] = tiles.picture(
                    tile, palette.lut(bank, tiles.eight), hflip, vflip)
            pic = cache[entry]
            if pic is not None:
                out.draw(pic, i % across * 8, i // across * 8, False)
        return out


def read_screen(data):
    """NSCR: size in pixels, colour mode, kind, and the map entries.

    The hardware keeps text maps in blocks of 32x32 entries, and so do the
    files; rotating maps are plain rows.
    """
    body = sections(data, (b'RCSN',))['SCRN']
    width, height, mode, kind, size = struct.unpack_from('<4HI', body, 0)
    raw = body[12:12 + size]
    if width % 8 or height % 8 or not width or not height:
        raise FormatError('screen size %dx%d' % (width, height))
    across, down = width // 8, height // 8
    if kind == 1:                                   # one byte, no flips
        entries = [(v, False, False, 0) for v in raw]
    else:
        entries = [(v & 0x3FF, bool(v & 0x400), bool(v & 0x800), v >> 12)
                   for v in struct.unpack('<%dH' % (len(raw) // 2), raw)]
    if len(entries) != across * down:
        raise FormatError('%d entries for %dx%d tiles'
                          % (len(entries), across, down))
    if kind == 0 and (across > 32 or down > 32):
        entries = unblock(entries, across, down)
    return Screen(width, height, entries, mode, kind)


def unblock(entries, across, down):
    """Turn 32x32 blocks, left to right then down, into plain rows."""
    out = [None] * len(entries)
    at = 0
    for by in range(0, down, 32):
        for bx in range(0, across, 32):
            for y in range(by, min(by + 32, down)):
                n = min(32, across - bx)
                out[y * across + bx:y * across + bx + n] = entries[at:at + n]
                at += n
    return out


# -- cells (metasprites) ---------------------------------------------------
class Obj:
    """One hardware sprite of a cell, decoded from its three attributes."""

    def __init__(self, a0, a1, a2):
        self.y = (a0 & 0xFF) - ((a0 & 0x80) << 1)
        self.x = (a1 & 0x1FF) - ((a1 & 0x100) << 1)
        self.affine = bool(a0 & 0x100)
        self.double = self.affine and bool(a0 & 0x200)
        self.hidden = not self.affine and bool(a0 & 0x200)
        self.mode = a0 >> 10 & 3                    # 1: see-through
        self.mosaic = bool(a0 & 0x1000)
        self.eight = bool(a0 & 0x2000)
        shape = a0 >> 14
        if shape == 3:
            raise FormatError('sprite shape 3')
        self.width, self.height = OBJ_SIZES[shape][a1 >> 14]
        self.matrix = a1 >> 9 & 31 if self.affine else None
        self.hflip = not self.affine and bool(a1 & 0x1000)
        self.vflip = not self.affine and bool(a1 & 0x2000)
        self.tile = a2 & 0x3FF
        self.priority = a2 >> 10 & 3
        self.bank = a2 >> 12

    @property
    def origin(self):
        """Top left of the picture; a double-size box has a wide margin."""
        if self.double:
            return self.x + self.width // 2, self.y + self.height // 2
        return self.x, self.y

    def tile_numbers(self, tiles):
        """The tiles from top left, row by row, by the mapping mode."""
        if self.eight != tiles.eight and tiles.count:
            raise FormatError('sprite and tiles differ in depth')
        across, down = self.width // 8, self.height // 8
        step = 2 if self.eight else 1
        if tiles.shift is None:
            first = self.tile // step
            return [first + y * (32 // step) + x
                    for y in range(down) for x in range(across)]
        first = (self.tile << tiles.shift) // step
        return list(range(first, first + across * down))

    def render(self, tiles, palette):
        out = Canvas(self.width, self.height)
        across, down = self.width // 8, self.height // 8
        lut = palette.lut(self.bank, self.eight)
        for i, n in enumerate(self.tile_numbers(tiles)):
            pic = tiles.picture(n, lut, self.hflip, self.vflip)
            if pic is None:
                continue
            x, y = i % across, i // across
            if self.hflip:
                x = across - 1 - x
            if self.vflip:
                y = down - 1 - y
            out.draw(pic, x * 8, y * 8, False)
        return out

    def as_dict(self):
        keep = ('x', 'y', 'width', 'height', 'tile', 'bank', 'priority')
        out = {k: getattr(self, k) for k in keep}
        for flag in ('hflip', 'vflip', 'eight', 'hidden', 'double', 'mosaic'):
            if getattr(self, flag):
                out[flag] = True
        if self.mode:
            out['mode'] = self.mode
        if self.affine:
            out['matrix'] = self.matrix
        return out


class Cell:
    def __init__(self, objs, attr=0, box=None):
        self.objs, self.attr, self.box = objs, attr, box

    def bounds(self):
        """left, top, right, bottom around every visible sprite, or None."""
        spots = [(o.origin, o) for o in self.objs if not o.hidden]
        if not spots:
            return None
        return (min(p[0] for p, _ in spots), min(p[1] for p, _ in spots),
                max(p[0] + o.width for p, o in spots),
                max(p[1] + o.height for p, o in spots))

    def draw(self, canvas, x, y, tiles, palette):
        """Paint the cell with its origin at x, y.

        A lower priority number is nearer; within one priority the sprite
        listed first is nearer.
        """
        order = sorted(range(len(self.objs)), reverse=True,
                       key=lambda i: (self.objs[i].priority, i))
        for i in order:
            obj = self.objs[i]
            if not obj.hidden:
                ox, oy = obj.origin
                canvas.draw(obj.render(tiles, palette), x + ox, y + oy)

    def render(self, tiles, palette, bounds=None):
        bounds = bounds or self.bounds()
        if not bounds:
            return None
        left, top, right, bottom = bounds
        out = Canvas(right - left, bottom - top)
        self.draw(out, -left, -top, tiles, palette)
        return out


class CellBank:
    def __init__(self, cells, shift, names=()):
        self.cells, self.shift, self.names = cells, shift, list(names)

    def misses(self, tiles):
        """How many sprite tiles lie past the end of a tile file."""
        return sum(n >= tiles.count for c in self.cells for o in c.objs
                   for n in o.tile_numbers(tiles))

    def banks(self):
        return {o.bank for c in self.cells for o in c.objs if not o.eight}

    @property
    def eight(self):
        return any(o.eight for c in self.cells for o in c.objs)


def read_labels(body):
    """LABL: offsets, then zero-ended names.  The count is not stored."""
    if not body:
        return []
    starts = []
    at = 0
    # four characters read as a number are far larger than any offset
    while at + 4 <= len(body) and u32(body, at) < len(body):
        start = u32(body, at)
        if starts and start <= starts[-1]:
            break
        starts.append(start)
        at += 4
    return [body[at + start:].split(b'\0')[0].decode('latin1')
            for start in starts]


def read_cells(data):
    """NCER: a table of cells, then their sprites, six bytes each."""
    parts = sections(data, (b'RECN',))
    body = parts['CEBK']
    count, boxed, table, mapping = struct.unpack_from('<2H2I', body, 0)
    step = 16 if boxed & 1 else 8
    first = table + step * count
    # 0-3: 1D with a growing boundary, 4: 2D.  Old files hold a stray number,
    # so there the tile file has to tell.
    shift = mapping if mapping < 4 else None if mapping == 4 else -1
    cells = []
    for i in range(count):
        at = table + i * step
        n, attr, start = struct.unpack_from('<2HI', body, at)
        box = None
        if boxed & 1:
            right, down, left, top = struct.unpack_from('<4h', body, at + 8)
            box = left, top, right, down
        objs = [Obj(*struct.unpack_from('<3H', body, first + start + 6 * k))
                for k in range(n)]
        cells.append(Cell(objs, attr, box))
    return CellBank(cells, shift, read_labels(parts.get('LABL')))


# -- cell animations -------------------------------------------------------
class Step:
    """One animation frame: a cell, how long it stays, and its transform."""

    def __init__(self, cell, delay, turn=0, scale=(1.0, 1.0), move=(0, 0)):
        self.cell, self.delay, self.turn = cell, delay, turn
        self.scale, self.move = scale, move

    @property
    def plain(self):
        return not self.turn and self.scale == (1.0, 1.0)


class Animation:
    MODES = {1: 'forward', 2: 'forward, loop', 3: 'back and forth',
             4: 'back and forth, loop'}

    def __init__(self, steps, loop, mode, kind, name=None):
        self.steps, self.loop, self.mode = steps, loop, mode
        self.kind, self.name = kind, name


def read_animations(data):
    """NANR: sequences, their frames, and the frame contents they share."""
    parts = sections(data, (b'RNAN',))
    old = data[4:6] == b'\0\0'
    body = parts['ABNK']
    count, _frames, seqs, frames, content = struct.unpack_from('<2H3I', body)
    names = read_labels(parts.get('LABL'))
    out = []
    for i in range(count):
        n, loop, element, kind, mode, at = struct.unpack_from(
            '<4H2I', body, seqs + 16 * i)
        steps = []
        for k in range(n):
            start, delay, _mark = struct.unpack_from(
                '<I2H', body, frames + at + 8 * k)
            start += content
            cell = u16(body, start)
            if element == 1 or old:
                turn, sx, sy, x, y = struct.unpack_from(
                    '<H2i2h', body, start + 2)
                steps.append(Step(cell, delay, turn,
                                  (sx / 4096, sy / 4096), (x, y)))
            elif element == 2:
                steps.append(Step(cell, delay, move=struct.unpack_from(
                    '<2h', body, start + 4)))
            elif element == 0:
                steps.append(Step(cell, delay))
            else:
                raise FormatError('animation element %d' % element)
        out.append(Animation(steps, loop, mode, kind,
                             names[i] if i < len(names) else None))
    return out


def transform(picture, step, bounds):
    """Turn and scale a picture about the cell origin, nearest pixel.

    `bounds` places the picture; returns (new picture, new left, new top).
    """
    from math import cos, floor, ceil, pi, sin
    angle = step.turn * 2 * pi / 65536
    sx, sy = step.scale
    c, s = cos(angle), sin(angle)
    left, top, right, bottom = bounds
    if not sx or not sy:
        return Canvas(1, 1), 0, 0
    corners = [(x * sx * c - y * sy * s, x * sx * s + y * sy * c)
               for x in (left, right) for y in (top, bottom)]
    nl, nt = (floor(min(p[i] for p in corners)) for i in (0, 1))
    nr, nb = (ceil(max(p[i] for p in corners)) for i in (0, 1))
    out = Canvas(max(nr - nl, 1), max(nb - nt, 1))
    for y in range(out.height):
        for x in range(out.width):
            px, py = x + nl + .5, y + nt + .5
            u = floor((px * c + py * s) / sx) - left
            v = floor((py * c - px * s) / sy) - top
            if 0 <= u < picture.width and 0 <= v < picture.height:
                out.pixels[y * out.width + x] = picture.pixels[
                    v * picture.width + u]
    return out, nl, nt


def render_animation(anim, bank, tiles, palette):
    """Canvases of equal size, one a frame, and the origin inside them."""
    pieces = []
    for step in anim.steps:
        if step.cell >= len(bank.cells):
            raise FormatError('no cell %d' % step.cell)
        cell = bank.cells[step.cell]
        bounds = cell.bounds()
        pic = cell.render(tiles, palette)
        if pic is None:
            pieces.append((None, 0, 0))
            continue
        left, top = bounds[:2]
        if not step.plain:
            pic, left, top = transform(pic, step, bounds)
        pieces.append((pic, left + step.move[0], top + step.move[1]))
    drawn = [p for p in pieces if p[0]]
    if not drawn:
        return [], (0, 0)
    left, top = min(p[1] for p in drawn), min(p[2] for p in drawn)
    width = max(p[1] + p[0].width for p in drawn) - left
    height = max(p[2] + p[0].height for p in drawn) - top
    out = []
    for pic, x, y in pieces:
        canvas = Canvas(width, height)
        if pic:
            canvas.draw(pic, x - left, y - top)
        out.append(canvas)
    return out, (-left, -top)


# -- fonts -----------------------------------------------------------------
class Font:
    """Glyph bitmaps, (left, width, advance) per glyph, and a code map."""

    def __init__(self):
        self.width = self.height = self.depth = self.baseline = 0
        self.line = self.fallback = self.encoding = 0
        self.default = (0, 0, 0)
        self.glyphs, self.metrics, self.codes = [], {}, {}

    def lut(self):
        top = (1 << self.depth) - 1
        return [CLEAR] + [rgba(255, 255, 255, 255 * v // top)
                          for v in range(1, top + 1)]

    def glyph(self, number):
        out = Canvas(self.width, self.height)
        lut = self.lut()
        raw, depth = self.glyphs[number], self.depth
        bits = int.from_bytes(raw, 'big')
        total, mask = len(raw) * 8, (1 << depth) - 1
        out.pixels = array('I', [
            lut[bits >> total - (i + 1) * depth & mask]
            for i in range(self.width * self.height)])
        return out

    def sheet(self, columns=16, gap=1, back=rgba(48, 64, 96)):
        rows = -(-len(self.glyphs) // columns)
        w, h = self.width + gap, self.height + gap
        out = Canvas(columns * w + gap, rows * h + gap, back)
        dark = Canvas(self.width, self.height, rgba(0, 0, 0))
        for i in range(len(self.glyphs)):
            x, y = gap + i % columns * w, gap + i // columns * h
            out.draw(dark, x, y)
            pic = self.glyph(i)
            for at, value in enumerate(pic.pixels):     # flatten onto black
                if value:
                    v = value.to_bytes(4, sys.byteorder)[3]
                    pic.pixels[at] = rgba(v, v, v)
            out.draw(pic, x, y)
        return out


def read_font(data):
    """NFTR: general data, glyph bitmaps, widths, and chained code maps.

    The offsets in the file point just behind a section's 8-byte head.
    """
    if data[:4] != b'RTFN':
        raise FormatError('not a font')
    font, at = Font(), u16(data, 12) + 8
    (_kind, font.line, font.fallback, left, width, advance, font.encoding,
     glyphs, widths, codes) = struct.unpack_from('<2BH3bB3I', data, at)
    # Older fonts keep two numbers for a glyph: left edge, and the rest of the
    # way to the next one.
    older = u16(data, 6) < 0x100
    if older:
        advance = left + width
    font.default = left, width, advance
    size = u32(data, glyphs - 4) - 8
    (font.width, font.height, step, font.baseline, _wide, font.depth,
     font.flags) = struct.unpack_from('<2BHbBBB', data, glyphs)
    font.glyphs = [data[p:p + step] for p in range(
        glyphs + 8, glyphs + size - step + 1, step)]
    while widths:
        first, last, following = struct.unpack_from('<2HI', data, widths)
        for i in range(last - first + 1):
            if older:
                left, width = struct.unpack_from(
                    '<bB', data, widths + 8 + 2 * i)
                font.metrics[first + i] = left, width, left + width
            else:
                font.metrics[first + i] = struct.unpack_from(
                    '<bBb', data, widths + 8 + 3 * i)
        widths = following
    while codes:
        first, last, kind, following = struct.unpack_from(
            '<3H2xI', data, codes)
        p = codes + 12
        if kind == 0:                               # a run of glyphs
            start = u16(data, p)
            pairs = [(c, start + c - first) for c in range(first, last + 1)]
        elif kind == 1:                             # a glyph for every code
            pairs = [(c, u16(data, p + 2 * (c - first)))
                     for c in range(first, last + 1)]
        elif kind == 2:                             # a list of pairs
            pairs = [struct.unpack_from('<2H', data, p + 2 + 4 * i)
                     for i in range(u16(data, p))]
        else:
            raise FormatError('code map kind %d' % kind)
        for code, glyph in pairs:
            if glyph != 0xFFFF:
                font.codes[code] = glyph
        codes = following
    return font


def char_of(code, encoding):
    """The character for a font's code: Unicode for encoding 1 and for the
    older fonts, which have 0 there, Shift-JIS for 2."""
    if encoding < 2:
        return None if 0xD800 <= code < 0xE000 else chr(code)
    raw = bytes([code]) if code < 256 else code.to_bytes(2, 'big')
    try:
        return raw.decode('shift_jis')
    except UnicodeDecodeError:
        return None


# -- layouts ---------------------------------------------------------------
ANCHORS = ('start', 'centre', 'end')


def _place(value):
    """12 signed bits of position under 4 bits of anchor."""
    pos = value & 0xFFF
    return pos - 0x1000 if pos & 0x800 else pos, value >> 12


def read_layout(data):
    """The three list files: cells (JNCL), touch boxes (JNBL), texts (JNLL).

    Returns (kind, [record, ...]) with records as dicts.
    """
    kind = {b'JNCL': 'cells', b'JNBL': 'boxes', b'JNLL': 'texts'}.get(
        data[:4])
    if not kind:
        raise FormatError('not a layout list')
    out = []
    for i in range(u16(data, 6)):
        if kind == 'cells':
            x, y, cell = struct.unpack_from('<2HI', data, 8 + 8 * i)
            rec = dict(cell=cell)
        elif kind == 'boxes':
            x, y, w, h = struct.unpack_from('<2H2B', data, 8 + 6 * i)
            rec = dict(width=w, height=h)
        else:
            x, y, first, second, at = struct.unpack_from(
                '<4HI', data, 8 + 12 * i)
            end = at
            while u16(data, end):
                end += 2
            rec = dict(values=[first, second],
                       text=data[at:end].decode('utf-16-le', 'replace'))
        (rec['x'], rec['x_anchor']), (rec['y'], rec['y_anchor']) = \
            _place(x), _place(y)
        out.append(rec)
    return kind, out


def read_emblem_layout(data):
    """.lld: a count, then animation number, x, y and a flag for each item.

    One more record, all zero, ends the list.
    """
    count = u16(data, 0)
    if len(data) != 2 + 8 * (count + 1):
        raise FormatError('size does not fit %d records' % count)
    out = []
    for i in range(count):
        number, x, y, flag = struct.unpack_from('<H3h', data, 2 + 8 * i)
        out.append(dict(animation=number, x=x, y=y, flag=flag))
    return out


def layout_corner(rec, bounds):
    """Where a cell's box goes: its start, middle or end is at x, y."""
    left, top, right, bottom = bounds
    size = right - left, bottom - top
    spot = []
    for pos, anchor, length in ((rec['x'], rec['x_anchor'], size[0]),
                                (rec['y'], rec['y_anchor'], size[1])):
        spot.append(pos - (0, length // 2, length)[anchor & 3 if
                                                   anchor & 3 < 3 else 0])
    return tuple(spot)


# -- particle textures -----------------------------------------------------
class Texture:
    def __init__(self, picture, form, flags):
        self.picture, self.form, self.flags = picture, form, flags


def decode_texture(form, width, height, texels, colours, first_clear):
    """The polygon engine's texture layouts, except the 4x4 block one."""
    def pick(index, alpha=255):
        if first_clear and index == 0:
            return CLEAR
        return rgba(*(colours[index] if index < len(colours) else MISSING),
                    alpha) if alpha else CLEAR
    if form in (1, 6):                              # colour and transparency
        split = 5 if form == 1 else 3
        top = 255 >> split
        lut = [rgba(*(colours[v & (1 << split) - 1]
                      if v & (1 << split) - 1 < len(colours) else MISSING),
                    (v >> split) * 255 // top) if v >> split else CLEAR
               for v in range(256)]
        values = [lut[v] for v in texels]
    elif form in (2, 3, 4):
        bits = {2: 2, 3: 4, 4: 8}[form]
        lut = [pick(i) for i in range(1 << bits)]
        mask = (1 << bits) - 1
        values = [lut[b >> s & mask] for b in texels
                  for s in range(0, 8, bits)]
    elif form == 7:
        values = [rgba(*rgb555(v)) if v & 0x8000 else CLEAR
                  for v in struct.unpack('<%dH' % (len(texels) // 2), texels)]
    else:
        raise FormatError('texture layout %d' % form)
    out = Canvas(width, height)
    if len(values) < width * height:
        raise FormatError('texture data too short')
    out.pixels = array('I', values[:width * height])
    return out


def read_particle_textures(data):
    """SPA: the pictures at the end of a particle file."""
    if data[:4] != b' APS':
        raise FormatError('not a particle file')
    count, at = u16(data, 10), u32(data, 24)
    out = []
    for _ in range(count):
        tag, flags, size, pal_at, pal_size, _next, _zero, total = \
            struct.unpack_from('<4s7I', data, at)
        if tag != b' TPS':
            raise FormatError('texture %d is missing' % len(out))
        form = flags & 15
        width, height = 8 << (flags >> 4 & 15), 8 << (flags >> 8 & 15)
        colours = colours_from(data[at + pal_at:at + pal_at + pal_size])
        out.append(Texture(decode_texture(
            form, width, height, data[at + 32:at + 32 + size], colours,
            bool(flags >> 16 & 1)), form, flags))
        at += total
    return out


# -- raw pictures ----------------------------------------------------------
def tile_picture(tile_data, palette_data, columns=4, clear=True):
    """An icon: 4-bit tiles laid out in rows, with a 16-colour palette."""
    return Tiles(tile_data).sheet(raw_palette(palette_data), columns,
                                  clear=clear)


def bitmap_4bit(data, width, palette):
    """Rows of 4-bit pixels without tiles, low half first."""
    lut = palette.lut(0, False)
    out = Canvas(width, len(data) * 2 // width)
    out.pixels = array('I', [lut[v] for b in data for v in (b & 15, b >> 4)])
    return out


def bitmap_15bit(data, width):
    """Two bytes a pixel; the top bit is not used for anything here."""
    seen = {}
    out = Canvas(width, len(data) // 2 // width)
    values = []
    for v in struct.unpack('<%dH' % (width * out.height),
                           data[:width * out.height * 2]):
        if v not in seen:
            seen[v] = rgba(*rgb555(v))
        values.append(seen[v])
    out.pixels = array('I', values)
    return out


BANNER_TITLES = ('ja', 'en', 'fr', 'de', 'it', 'es', 'zh', 'ko')


def read_banner(banner):
    """The cartridge's icon and its titles by language."""
    icon = tile_picture(banner[0x20:0x220], banner[0x220:0x240])
    titles = {}
    for i, lang in enumerate(BANNER_TITLES):
        raw = banner[0x240 + 0x100 * i:0x340 + 0x100 * i]
        if len(raw) == 0x100 and i < 5 + min(u16(banner, 0), 3):
            titles[lang] = raw.decode('utf-16-le', 'replace').split('\0')[0]
    return icon, titles


# -- which files belong together -------------------------------------------
KIND_WORDS = {'b': 'bg', 'bg': 'bg', 'o': 'obj', 'obj': 'obj'}


def name_words(path):
    """Split 'dir/select_kart_s_b.NCGR' -> (words, 'bg' | 'obj' | None).

    The words that only tell backgrounds and sprites apart are taken out.
    """
    leaf = path.rsplit('/', 1)[-1].rsplit(':', 1)[-1]
    parts = leaf.split('.')
    kind = 'obj' if 'nce' in parts else None
    words = []
    for word in parts[0].lower().split('_'):
        if word in KIND_WORDS:
            kind = kind or KIND_WORDS[word]
        elif word:
            words.append(word)
    return words, kind


def closeness(a, b):
    """0 for unrelated names up to 1.0 for the same words."""
    if a == b:
        return 1.0
    same = 0
    for x, y in zip(a, b):
        if x != y:
            # 'cup' and 'cupa' still have something in common
            short, long_ = sorted((x, y), key=len)
            if long_.startswith(short) and not long_.isdigit():
                same += len(short) / len(long_) * .9
            break
        same += 1
    if not same:
        return 0.0
    # words shared further on, like the m or s that names the screen
    rest = set(a[int(same):]) & set(b[int(same):])
    return min(.99, .97 * 2 * same / (len(a) + len(b)) + .02 * len(rest))


def best_match(name, kind, candidates, fits=lambda path: True, floor=.3):
    """Pick the candidate path named most like `name`.

    `kind` is 'bg' or 'obj'; a file marked as the other kind never counts.
    Returns (path or None, closeness).
    """
    words, _ = name_words(name)
    folder = name.rpartition('/')[0]
    ranked = []
    for order, path in enumerate(candidates):
        other, other_kind = name_words(path)
        near = closeness(words, other)
        if other_kind not in (None, kind) or near < floor or not fits(path):
            continue
        ranked.append((-near, other_kind != kind,
                       path.rpartition('/')[0] != folder, order, path))
    if not ranked:
        return None, 0.0
    best = min(ranked)
    return best[4], -best[0]
