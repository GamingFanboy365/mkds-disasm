"""Container and compression checks on made-up data; no game image needed."""
import os
import random
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
from mkds import blz, nds                                       # noqa: E402


def noise(rng, size):
    """Bytes with enough repetition to be worth packing."""
    out = bytearray()
    while len(out) < size:
        if out and rng.random() < 0.6:
            n, back = rng.randint(3, 40), rng.randint(1, min(len(out), 5000))
            for _ in range(n):
                out.append(out[-back])
        else:
            out += bytes(rng.randrange(256) for _ in range(rng.randint(1, 9)))
    return bytes(out[:size])


def make_image(rng, overlays):
    """A small cartridge image with the same structure as the real ones."""
    rom = nds.Rom()
    base = 0x02000000
    main = bytearray(noise(rng, 0x9000))
    params = 0xB00
    rom.params_at, rom.packed9 = params, True
    itcm, dtcm = noise(rng, 0x200), noise(rng, 0x40)
    lst = base + len(main) + len(itcm) + len(dtcm)
    struct.pack_into('<9I', main, params, lst, lst + 24, base + len(main),
                     base + len(main), base + len(main) + 0x100, 0, 0x3000000,
                     nds.PARAMS_MAGIC, 0x2106C0DE)
    tail = struct.pack('<6I', 0x01FF8000, len(itcm), 0,
                       0x027E0000, len(dtcm), 0)
    rom.modules9 = [
        nds.Module('arm9', base, main, 0x100, {'tail': tail}),
        nds.Module('itcm', 0x01FF8000, itcm),
        nds.Module('dtcm', 0x027E0000, dtcm)]
    rom.modules7 = [nds.Module('arm7', 0x02380000, b'\x01' * 0x400)]
    rom.footer = struct.pack('<3I', nds.PARAMS_MAGIC, params, 0)
    rom.overlays = [nds.Module(
        'ov%d' % i, 0x02010000, noise(rng, 0x1000 + 0x20 * i), 0x40,
        dict(num=i, init=0, init_end=0, file_id=i, packed=True))
        for i in range(overlays)]
    rom.dirs = ['', 'data/', 'data/Sub/']
    names = ['a.bin', 'data/B.bin', 'data/c.bin', 'data/Sub/d.bin']
    rom.paths = {overlays + i: n for i, n in enumerate(names)}
    rom.files = [noise(rng, rng.randint(1, 0x700)) for _ in names]
    rom.file_order = list(range(overlays + len(names)))
    rom.header = bytes(0x4000)
    rom.banner = struct.pack('<H', 1) + bytes(0x83E)
    rom.entry9, rom.entry7 = base + 0x800, 0x02380000
    rom.signature, rom.fill, rom.program_fill = b'', b'\xFF', b'\0'
    rom.size = 0x20000
    return rom.build()


class Compression(unittest.TestCase):
    def test_round_trip(self):
        rng = random.Random(1)
        for size in (0x40, 0x333, 0x1000, 0x5001):
            data = noise(rng, size)
            packed = blz.compress(data)
            self.assertLess(len(packed), size)
            self.assertEqual(blz.decompress(packed), data)

    def test_kept_prefix_is_stored(self):
        data = noise(random.Random(2), 0x3000)
        self.assertEqual(blz.compress(data, 0x1000)[:0x1000], data[:0x1000])

    def test_no_overlapping_copies(self):
        """A run of zeros grows by doubling, never by a self-copy."""
        packed = blz.compress(bytes(32))
        self.assertEqual(blz.decompress(packed), bytes(32))
        self.assertEqual(len(packed), 0x14)


class Container(unittest.TestCase):
    def test_rebuild_is_identical(self):
        for overlays in (0, 3):
            image = make_image(random.Random(3 + overlays), overlays)
            rom = nds.Rom.parse(image)
            self.assertEqual(len(rom.overlays), overlays)
            self.assertEqual(rom.paths[overlays + 3], 'data/Sub/d.bin')
            self.assertEqual([m.name for m in rom.modules9],
                             ['arm9', 'itcm', 'dtcm'])
            self.assertEqual(rom.build(), image)


if __name__ == '__main__':
    unittest.main()
