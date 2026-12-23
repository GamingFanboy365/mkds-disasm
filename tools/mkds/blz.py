"""Backwards LZ, the compression used for the ARM9 program and its overlays.

The stream is decoded from its end towards its start so that a module can be
expanded in place: the console loads the packed bytes at the module's address
and the unpacker grows them upwards.  Layout of a packed block:

    [stored prefix][packed stream][0xFF padding][u24 span|u8 tail][u32 growth]

* growth - unpacked size minus packed size (0 means "not packed")
* tail   - bytes occupied by padding + the two footer words (8..11)
* span   - bytes from the start of the packed stream to the end of the block

Walking backwards, a flag byte announces eight items, high bit first.  A clear
bit is one literal byte, a set bit is a 16-bit pair: length-3 in the top four
bits and distance-3 in the low twelve.
"""
import struct

MIN_LEN, MAX_LEN = 3, 18
MIN_DIST, MAX_DIST = 3, 0x1002


def decompress(block):
    """Return the unpacked bytes of a packed block (or a copy if stored)."""
    growth, = struct.unpack_from('<I', block, len(block) - 4)
    if growth == 0:
        return bytes(block)
    word, = struct.unpack_from('<I', block, len(block) - 8)
    tail, span = word >> 24, word & 0xFFFFFF
    out = bytearray(block) + bytearray(growth)
    src, dst, stop = len(block) - tail, len(out), len(block) - span
    while src > stop:
        src -= 1
        flags = out[src]
        for _ in range(8):
            if src <= stop:
                break
            if flags & 0x80:
                src -= 2
                pair = out[src] | out[src + 1] << 8
                dist = (pair & 0xFFF) + MIN_DIST
                for _ in range((pair >> 12) + MIN_LEN):
                    dst -= 1
                    out[dst] = out[dst + dist]
            else:
                src -= 1
                dst -= 1
                out[dst] = out[src]
            flags = flags << 1 & 0xFF
    return bytes(out)


def _longest_match(data, pos):
    """Longest earlier copy of data[pos:]; the nearest one wins ties.

    The original packer never lets a copy overlap the bytes it is producing,
    so a match is at most as long as its distance.
    """
    limit = min(MAX_LEN, len(data) - pos, pos)
    start = max(0, pos - MAX_DIST)
    best_len = best_at = 0
    n = MIN_LEN
    while n <= limit:
        at = data.rfind(data[pos:pos + n], start, pos)
        if at < 0:
            break
        best_at = at
        # extend the hit as far as it goes before asking for a longer one
        while n < limit and at + n < pos and data[at + n] == data[pos + n]:
            n += 1
        best_len = n
        n += 1
    return best_len, pos - best_at


def compress(data, keep=0):
    """Pack `data`, leaving at least the first `keep` bytes stored.

    The original packer is greedy.  It then plays the in-place expansion
    through and cuts the stream at the first item whose output would run into
    packed bytes that have not been read yet; whatever is left stays stored.
    """
    rev = bytes(data[keep:][::-1])
    end = len(rev)
    out = bytearray()
    steps = []                      # (bytes consumed, bytes produced)
    pos = 0
    while pos < end:
        flag_at = len(out)
        out.append(0)
        for bit in range(8):
            if pos >= end:
                break
            length, dist = _longest_match(rev, pos)
            if length >= MIN_LEN:
                pair = (length - MIN_LEN) << 12 | (dist - MIN_DIST)
                out += bytes((pair >> 8, pair & 0xFF))
                out[flag_at] |= 0x80 >> bit
                pos += length
            else:
                out.append(rev[pos])
                pos += 1
            steps.append((pos, len(out)))
    if pos <= len(out):
        return bytes(data)
    gain = pos - len(out)
    cut, size = next(((p, o) for p, o in steps if p - o > gain),
                     (pos, len(out)))
    stored = bytes(data[:len(data) - cut])
    packed = bytes(out[:size][::-1])
    pad = -(len(stored) + size) % 4
    total = len(stored) + size + pad + 8
    return (stored + packed + b'\xFF' * pad +
            struct.pack('<II', (pad + 8) << 24 | (size + pad + 8),
                        len(data) - total))
