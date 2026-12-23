"""Minimal PNG and animated PNG writer (standard library only)."""
import struct
import zlib


def _chunk(kind, data):
    return (struct.pack('>I', len(data)) + kind + data
            + struct.pack('>I', zlib.crc32(data, zlib.crc32(kind))))


def _scanlines(data, stride, height):
    if len(data) != stride * height:
        raise ValueError('pixel data is %d bytes, expected %d'
                         % (len(data), stride * height))
    return b''.join(b'\0' + data[y * stride:(y + 1) * stride]
                    for y in range(height))


def _header(width, height, colour_type):
    if width < 1 or height < 1:
        raise ValueError('empty image')
    return (b'\x89PNG\r\n\x1a\n' + _chunk(b'IHDR', struct.pack(
        '>IIBBBBB', width, height, 8, colour_type, 0, 0, 0)))


def write_png(path, width, height, rgba):
    """Write 8-bit RGBA pixels, four bytes each, rows from the top."""
    raw = _scanlines(bytes(rgba), width * 4, height)
    with open(path, 'wb') as out:
        out.write(_header(width, height, 6)
                  + _chunk(b'IDAT', zlib.compress(raw, 6))
                  + _chunk(b'IEND', b''))


def write_png_indexed(path, width, height, indices, palette_rgba):
    """Write one palette index per pixel.

    `palette_rgba` is either flat bytes (four per colour) or a sequence of
    (r, g, b, a) tuples, at most 256 colours.
    """
    if not isinstance(palette_rgba, (bytes, bytearray)):
        palette_rgba = bytes(v for colour in palette_rgba for v in colour)
    count = len(palette_rgba) // 4
    if not 1 <= count <= 256:
        raise ValueError('a palette holds 1 to 256 colours')
    indices = bytes(indices)
    if indices and max(indices) >= count:
        raise ValueError('pixel index outside the palette')
    raw = _scanlines(indices, width, height)
    rgb = b''.join(palette_rgba[i:i + 3] for i in range(0, count * 4, 4))
    alpha = bytes(palette_rgba[3:count * 4:4])
    with open(path, 'wb') as out:
        out.write(_header(width, height, 3) + _chunk(b'PLTE', rgb))
        if alpha.strip(b'\xff'):
            out.write(_chunk(b'tRNS', alpha))
        out.write(_chunk(b'IDAT', zlib.compress(raw, 6))
                  + _chunk(b'IEND', b''))


def write_apng(path, width, height, frames, loops=0):
    """Write an animated PNG.

    `frames` is a list of (rgba bytes, delay numerator, delay denominator);
    the delay is in seconds.  Every frame covers the whole canvas and replaces
    the one before.  `loops` 0 repeats for ever.
    """
    if not frames:
        raise ValueError('no frames')
    out = [_header(width, height, 6),
           _chunk(b'acTL', struct.pack('>II', len(frames), loops))]
    seq = 0
    for i, (rgba, num, den) in enumerate(frames):
        out.append(_chunk(b'fcTL', struct.pack(
            '>IIIIIHHBB', seq, width, height, 0, 0, num, den, 0, 0)))
        seq += 1
        packed = zlib.compress(_scanlines(bytes(rgba), width * 4, height), 6)
        if i == 0:
            out.append(_chunk(b'IDAT', packed))
        else:
            out.append(_chunk(b'fdAT', struct.pack('>I', seq) + packed))
            seq += 1
    out.append(_chunk(b'IEND', b''))
    with open(path, 'wb') as handle:
        handle.write(b''.join(out))
