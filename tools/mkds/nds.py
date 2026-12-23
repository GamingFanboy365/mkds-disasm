"""Nintendo DS cartridge image: take it apart and put it back together.

`Rom.parse` splits an image into its parts and expands packed code;
`Rom.build` lays the parts out again from scratch - offsets, sizes, the file
tables, the file name table and the checksums are all recomputed, so an
identical result shows that every one of them is understood.
"""
import struct

from . import blz

PARAMS_MAGIC = 0xDEC00621           # precedes its own byte-swapped copy
SECURE_START, SECURE_END = 0x4000, 0x8000


def crc16(data, crc=0xFFFF):
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = crc >> 1 ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def u32(data, at):
    return struct.unpack_from('<I', data, at)[0]


class Module:
    """One separately loaded piece of a program."""

    def __init__(self, name, base, data, bss=0, info=None):
        self.name, self.base, self.data = name, base, bytes(data)
        self.bss, self.info = bss, info or {}

    @property
    def end(self):
        return self.base + len(self.data)

    def __repr__(self):
        return '<%s %08x-%08x +%x>' % (self.name, self.base, self.end,
                                       self.bss)


class Rom:
    @classmethod
    def parse(cls, image):
        rom = cls()
        rom.size = len(image)
        rom.header = bytes(image[:0x4000])
        h = rom.header
        rom.fill = image[-1:]                       # filler after the last file
        used = u32(h, 0x80)
        # retail images end with a signature block for wireless download
        rom.signature = b''
        if image[used:used + 4] == b'ac\x01\0':
            rom.signature = bytes(image[used:used + 0x88])
        off9, rom.entry9, base9, size9 = struct.unpack_from('<4I', h, 0x20)
        off7, rom.entry7, base7, size7 = struct.unpack_from('<4I', h, 0x30)
        fnt, fnt_size, fat, fat_size = struct.unpack_from('<4I', h, 0x40)
        ovt, ovt_size = struct.unpack_from('<2I', h, 0x50)
        banner = u32(h, 0x68)
        rom.autoload_done9, rom.autoload_done7 = struct.unpack_from('<2I', h, 0x70)

        # the ARM9 program is followed by a 12-byte note giving the position of
        # its start-up parameters
        rom.params_at = None
        if u32(image, off9 + size9) == PARAMS_MAGIC:
            rom.params_at = u32(image, off9 + size9 + 4)
            rom.footer = bytes(image[off9 + size9:off9 + size9 + 12])
        else:
            rom.footer = b''
        # the gaps between program parts are filled differently per release
        gap = off9 + size9 + len(rom.footer)
        rom.program_fill = bytes(image[gap:gap + 1]) if gap % 0x200 else b'\xFF'
        packed9 = image[off9:off9 + size9]
        rom.packed9 = rom.params_at is not None and \
            u32(packed9, rom.params_at + 0x14) != 0
        main9 = blz.decompress(packed9) if rom.packed9 else bytes(packed9)

        rom.modules9 = cls._split_autoload(
            main9, base9, rom.params_at, 'arm9', ('itcm', 'dtcm'))
        rom.modules7 = cls._split_autoload(
            image[off7:off7 + size7], base7, None, 'arm7',
            ('arm7_a', 'arm7_b', 'arm7_c', 'arm7_d'))

        entries = [struct.unpack_from('<2I', image, fat + i)
                   for i in range(0, fat_size, 8)]
        rom.overlays = []
        for i in range(ovt_size // 32):
            vals = struct.unpack_from('<8I', image, ovt + i * 32)
            num, base, size, bss, init, init_end, file_id, flags = vals
            start, end = entries[file_id]
            data = image[start:end]
            packed = bool(flags >> 24 & 1)
            if packed:
                data = blz.decompress(data)
            assert len(data) == size
            rom.overlays.append(Module(
                'ov%d' % num, base, data, bss,
                dict(num=num, init=init, init_end=init_end, file_id=file_id,
                     packed=packed)))
        # banner versions 2 and 3 each add one more 0x100-byte title
        rom.banner = bytes(image[banner:banner + 0x740 +
                                 0x100 * min(image[banner], 3)])
        rom.paths = cls._read_names(image[fnt:fnt + fnt_size])
        first = len(rom.overlays)
        rom.dirs = rom.paths.pop('dirs')
        rom.files = [bytes(image[a:b]) for a, b in entries[first:]]
        rom.file_order = sorted(range(len(entries)), key=lambda i: entries[i])
        return rom

    # -- program pieces ----------------------------------------------------
    @staticmethod
    def _split_autoload(data, base, params_at, name, block_names):
        """Separate the blocks the start-up code copies elsewhere."""
        if params_at is None:
            params = Rom._find_params7(data, base)
        else:
            params = params_at
        if params is None:
            return [Module(name, base, data)]
        lst, lst_end, src = struct.unpack_from('<3I', data, params)
        bss, bss_end = struct.unpack_from('<2I', data, params + 12)
        mods = [Module(name, base, data[:src - base], bss_end - bss,
                       dict(params=params + base))]
        at = src - base
        for i, p in enumerate(range(lst - base, lst_end - base, 12)):
            dest, size, zero = struct.unpack_from('<3I', data, p)
            mods.append(Module(block_names[i], dest, data[at:at + size], zero))
            at += size
        assert at == lst - base
        mods[0].info['tail'] = data[at:]        # the block list itself
        return mods

    @staticmethod
    def _find_params7(data, base):
        """The ARM7 start-up keeps the same five words, without the magic."""
        for at in range(0, min(0x400, len(data) - 20), 4):
            lst, end, src, bss, bss_end = struct.unpack_from('<5I', data, at)
            if (base < src <= lst < end <= base + len(data)
                    and (end - lst) % 12 == 0 and bss <= bss_end
                    and end == base + len(data)):
                return at
        return None

    # -- file names --------------------------------------------------------
    @staticmethod
    def _read_names(fnt):
        count = struct.unpack_from('<H', fnt, 6)[0]
        out, dirs = {}, {0xF000: ''}
        for d in range(count):
            sub, first, _parent = struct.unpack_from('<IHH', fnt, d * 8)
            here = dirs[0xF000 + d]
            at, fid = sub, first
            while fnt[at]:
                n = fnt[at]
                name = fnt[at + 1:at + 1 + (n & 0x7F)].decode('shift_jis')
                at += 1 + (n & 0x7F)
                if n & 0x80:
                    child = struct.unpack_from('<H', fnt, at)[0]
                    at += 2
                    dirs[child] = here + name + '/'
                else:
                    out[fid] = here + name
                    fid += 1
        out['dirs'] = [dirs[k] for k in sorted(dirs)]
        return out

    def _write_names(self):
        """Rebuild the name table: directories are numbered in list order."""
        ids = {p: i for i, p in enumerate(self.dirs)}
        subs, heads = [], []
        by_dir = {i: [] for i in range(len(self.dirs))}
        for fid in sorted(self.paths):
            path = self.paths[fid]
            head, _, leaf = path.rpartition('/')
            by_dir[ids[head + '/' if head else '']].append((leaf, None, fid))
        parent = {0: len(self.dirs)}
        for path, i in ids.items():
            if i:
                head, _, leaf = path[:-1].rpartition('/')
                up = ids[head + '/' if head else '']
                parent[i] = 0xF000 + up
                by_dir[up].append((leaf, i, None))
        nxt = len(self.overlays)
        at = 8 * len(self.dirs)
        for i in range(len(self.dirs)):
            blob = bytearray()
            # files come first, then directories, each in a fixed order
            items = sorted(by_dir[i], key=lambda t: (t[1] is not None,
                                                     t[1] if t[2] is None
                                                     else t[2]))
            files = [t[2] for t in items if t[2] is not None]
            first = files[0] if files else nxt
            for leaf, child, _fid in items:
                raw = leaf.encode('shift_jis')
                if child is None:
                    blob += bytes([len(raw)]) + raw
                else:
                    blob += bytes([len(raw) | 0x80]) + raw
                    blob += struct.pack('<H', 0xF000 + child)
            blob += b'\0'
            nxt = first + len(files)
            heads.append(struct.pack('<IHH', at, first, parent[i]))
            subs.append(bytes(blob))
            at += len(blob)
        return b''.join(heads + subs)

    # -- putting it back ---------------------------------------------------
    def _join(self, mods):
        return b''.join(m.data for m in mods) + mods[0].info.get('tail', b'')

    def build(self):
        out = bytearray(self.header)

        def align(fill=b'\xFF'):
            out.extend(fill * (-len(out) % 0x200))

        main9 = bytearray(self._join(self.modules9))
        if self.packed9:
            end_at = self.params_at + 0x14
            packed = bytearray(blz.compress(main9, 0x4000))
            base = self.modules9[0].base
            struct.pack_into('<I', packed, end_at, base + len(packed))
            main9 = packed
        off9 = len(out)
        out += main9 + self.footer
        align(self.program_fill)

        fat = [None] * (len(self.overlays) + len(self.files))
        ovt = 0
        blobs = {}
        if self.overlays:
            ovt = len(out)
            table = bytearray()
            for m in self.overlays:
                i = m.info
                blob = blz.compress(m.data) if i['packed'] else m.data
                blobs[i['file_id']] = blob
                table += struct.pack(
                    '<8I', i['num'], m.base, len(m.data), m.bss, i['init'],
                    i['init_end'], i['file_id'],
                    len(blob) | (3 if i['packed'] else 2) << 24)
            out += table
            align(self.program_fill)
            for fid in [f for f in self.file_order if f in blobs]:
                align(self.program_fill)
                fat[fid] = (len(out), len(out) + len(blobs[fid]))
                out += blobs[fid]
            align()
        off7 = len(out)
        main7 = self._join(self.modules7)
        out += main7
        align()
        fnt_at, fnt = len(out), self._write_names()
        out += fnt
        align()
        fat_at = len(out)
        out += bytes(8 * len(fat))
        align()
        banner_at = len(out)
        out += self.banner
        align()
        first = len(self.overlays)
        for fid in self.file_order:
            if fid < first:
                continue
            align()
            fat[fid] = (len(out), len(out) + len(self.files[fid - first]))
            out += self.files[fid - first]
        used = len(out)
        struct.pack_into('<%dI' % (2 * len(fat)), out, fat_at,
                         *[v for pair in fat for v in pair])
        struct.pack_into('<4I', out, 0x20, off9, self.entry9,
                         self.modules9[0].base, len(main9))
        struct.pack_into('<4I', out, 0x30, off7, self.entry7,
                         self.modules7[0].base, len(main7))
        struct.pack_into('<4I', out, 0x40, fnt_at, len(fnt), fat_at,
                         8 * len(fat))
        struct.pack_into('<2I', out, 0x50, ovt, 32 * len(self.overlays))
        struct.pack_into('<I', out, 0x68, banner_at)
        struct.pack_into('<I', out, 0x80, used)
        struct.pack_into('<H', out, 0x15E, crc16(out[:0x15E]))
        out += self.signature
        out += self.fill * (self.size - len(out))
        return bytes(out)
