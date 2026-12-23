"""Container formats found in the file system: packed files, archives, message
files and course maps.

Everything here only reads.  The formats were worked out from the data; what
is not understood is handed back as plain bytes.
"""
import re
import struct


# -- packed files ----------------------------------------------------------
def unlz(data):
    """Expand scheme 0x10: a size, then flag bytes each covering 8 items."""
    if data[0] != 0x10:
        raise ValueError('not a scheme 0x10 file')
    size = int.from_bytes(data[1:4], 'little')
    at = 4
    out = bytearray()
    while len(out) < size:
        flags = data[at]
        at += 1
        if not flags:                       # eight plain bytes, the usual case
            out += data[at:at + 8]
            at += 8
            continue
        for _ in range(8):
            if flags & 0x80:
                a, b = data[at], data[at + 1]
                at += 2
                count = (a >> 4) + 3
                back = ((a & 15) << 8 | b) + 1
                src = len(out) - back
                if src < 0:
                    raise ValueError('reference before the start')
                if back >= count:
                    out += out[src:src + count]
                else:                       # source overlaps what it writes
                    part = bytes(out[src:])
                    out += (part * (count // back + 1))[:count]
            else:
                out += data[at:at + 1]
                at += 1
            if len(out) >= size:
                break
            flags = flags << 1 & 0xFF
    del out[size:]
    return bytes(out)


def is_packed(data):
    """True when the bytes look like a scheme 0x10 file of an archive."""
    return len(data) > 9 and data[0] == 0x10 and data[5:9] == b'NARC'


# -- archives --------------------------------------------------------------
def is_archive(data):
    return data[:4] == b'NARC'


def read_archive(data):
    """Return [(name, contents)] in file order; names hold their directory.

    Files the name table does not mention are called '#<number>'.
    """
    if is_packed(data):
        data = unlz(data)
    if not is_archive(data):
        raise ValueError('not an archive')
    parts, at = {}, struct.unpack_from('<H', data, 12)[0]
    for _ in range(struct.unpack_from('<H', data, 14)[0]):
        tag, size = struct.unpack_from('<4sI', data, at)
        parts[tag] = (at + 8, size - 8)
        at += size
    table, names, body = (parts[t][0] for t in (b'BTAF', b'BTNF', b'GMIF'))
    count = struct.unpack_from('<H', data, table)[0]
    found = {}
    dirs = struct.unpack_from('<H', data, names + 6)[0]
    if struct.unpack_from('<I', data, names)[0] >= 8 * dirs:
        where = {0: ''}
        for d in range(dirs):
            sub, fid = struct.unpack_from('<IH', data, names + 8 * d)
            at = names + sub
            while data[at]:
                n = data[at] & 0x7F
                leaf = data[at + 1:at + 1 + n].decode('shift_jis')
                more = data[at] & 0x80
                at += 1 + n
                if more:
                    child = struct.unpack_from('<H', data, at)[0] & 0xFFF
                    at += 2
                    where[child] = where[d] + leaf + '/'
                else:
                    found[fid] = where[d] + leaf
                    fid += 1
    out = []
    for i in range(count):
        a, b = struct.unpack_from('<2I', data, table + 4 + 8 * i)
        out.append((found.get(i, '#%d' % i), bytes(data[body + a:body + b])))
    return out


def walk(files):
    """Flatten {path: bytes}: archive members appear as 'archive:member'."""
    for path, data in files.items():
        if is_packed(data) or is_archive(data):
            yield from walk({path + ':' + n: d for n, d in read_archive(data)})
        else:
            yield path, data


def rom_files(rom):
    """{path: bytes} for a parsed cartridge image."""
    first = len(rom.overlays)
    return {p: rom.files[i - first] for i, p in rom.paths.items()}


# -- message files ---------------------------------------------------------
def read_messages(data):
    """Return the texts of a message file, in order (None for empty slots).

    The file has two parts: INF1 lists where each text starts in DAT1.  Texts
    are UTF-16 (or Shift-JIS, when the byte at 0x10 is not 2) and end in a
    zero; code 0x1A starts a control sequence, whose first byte after the code
    is its length, shown here as {hex bytes}.
    """
    if data[:8] != b'MESGbmg1':
        raise ValueError('not a message file')
    parts, at = {}, 0x20
    for _ in range(struct.unpack_from('<I', data, 12)[0]):
        tag, size = struct.unpack_from('<4sI', data, at)
        parts[tag] = at + 8
        at += size
    info, text = parts[b'INF1'], parts[b'DAT1']
    count, step = struct.unpack_from('<2H', data, info)
    wide = data[0x10] == 2
    out = []
    for i in range(count):
        start = struct.unpack_from('<I', data, info + 8 + i * step)[0]
        if not start:
            out.append(None)
            continue
        if not wide:
            end = data.index(0, text + start)
            out.append(data[text + start:end].decode('shift_jis', 'replace'))
            continue
        at, bits = text + start, []
        while True:
            code = struct.unpack_from('<H', data, at)[0]
            if not code:
                break
            if code == 0x1A:
                size = max(data[at + 2], 4)
                bits.append('{%s}' % data[at + 2:at + size].hex())
                at += size
            else:
                bits.append(chr(code))
                at += 2
        out.append(''.join(bits))
    return out


# -- course maps -----------------------------------------------------------
class Section:
    """One list of a course map: `tag`, and `records` as plain bytes."""

    def __init__(self, tag, count, body):
        self.tag, self.count, self.body = tag, count, body
        self.size = 0

    @property
    def records(self):
        return [self.body[i * self.size:(i + 1) * self.size]
                for i in range(self.count)]


class CourseMap:
    """An .nkm file: a version, then sections that list fixed-size records.

    STAG is a single record without a count.  The header holds one offset per
    section, relative to the end of the header.
    """

    def __init__(self, data):
        if data[:4] != b'NKMD':
            raise ValueError('not a course map')
        self.version, head = struct.unpack_from('<2H', data, 4)
        starts = [head + o for o in
                  struct.unpack_from('<%dI' % ((head - 8) // 4), data, 8)]
        self.sections = []
        for at, end in zip(starts, starts[1:] + [len(data)]):
            tag = data[at:at + 4].decode('ascii')
            if tag == 'STAG':
                sec = Section(tag, 1, data[at + 4:end])
            else:
                sec = Section(tag, struct.unpack_from('<H', data, at + 4)[0],
                              data[at + 8:end])
            sec.size = len(sec.body) // sec.count if sec.count else 0
            self.sections.append(sec)

    def __getitem__(self, tag):
        for sec in self.sections:
            if sec.tag == tag:
                return sec
        raise KeyError(tag)

    def __contains__(self, tag):
        return any(s.tag == tag for s in self.sections)


# Record layouts.  p = three fixed-point numbers (20.12), f = one of them,
# h/H = 16-bit, b/B = 8-bit, I = 32-bit, q = 16-bit fixed point (4.12);
# a digit in front makes a list.  Names starting with 'u' and a number are
# fields at that offset whose meaning is not known.
_LINKS = 'start:H count:H next:3b previous:3b u10:b u11:b'
_START = 'position:p rotation:p u24:h index:h'
MAP_FIELDS = {
    'OBJI': 'position:p rotation:p scale:p object:H route:h settings:7h '
            'groups:h time_trials:I',
    'PATH': 'number:B loop:B points:H',
    'POIT': 'position:p number:H u14:H u16:h u18:h',
    'STAG': 'course:H laps_or_seconds:H u4:4B u8:8B u16:I u20:I colours:4H '
            'u32:2I',
    'KTPS': _START, 'KTP2': _START, 'KTPC': _START, 'KTPM': _START,
    'KTPJ': 'position:p rotation:p enemy_point:h item_point:h index:h u30:h',
    'CPOI': 'x1:f z1:f x2:f z2:f sine:f cosine:f distance:f end_link:h '
            'start_link:h key:h respawn:B u35:B',
    'CPAT': _LINKS, 'IPAT': _LINKS, 'EPAT': _LINKS,
    'IPOI': 'position:p radius:f u16:2h',
    'EPOI': 'position:p radius:f u16:4h',
    'MEPO': 'position:p radius:f u16:4h',
    'MEPA': 'start:H count:H next:8b previous:8b',
    'AREA': 'position:p size:p axis_x:p axis_y:p axis_z:p u60:3h u66:b '
            'camera:b type:B u69:3B',
    'CAME': 'position:p u12:p view_a:p view_b:p angle_a:H angle_a_sine:q '
            'angle_a_cosine:q angle_b:H angle_b_sine:q angle_b_cosine:q '
            'zoom_speed:H type:H route:h route_speed:H view_speed:H '
            'duration:H next:h intro:2B',
}
_SIZES = {'p': '3i', 'f': 'i', 'q': 'h'}


def read_fields(layout, record):
    """Decode one record by a layout string as in MAP_FIELDS.

    Fields past the end of a short (older) record are left out; bytes beyond
    the layout are returned under 'rest' as hexadecimal.
    """
    out, at = {}, 0
    for item in layout.split():
        name, kind = item.split(':')
        fmt = '<' + _SIZES.get(kind, kind)
        size = struct.calcsize(fmt)
        if at + size > len(record):
            break
        value = struct.unpack_from(fmt, record, at)
        if kind in 'pfq':
            value = [round(v / 4096, 4) for v in value]
        out[name] = list(value) if len(value) > 1 else value[0]
        at += size
    if at < len(record):
        out['rest'] = record[at:].hex()
    return out


# -- parameter tables -------------------------------------------------------
def item_odds(data):
    """ItemSlotList.dat: [table][item][place], each place adding up to 200."""
    out, at = [], 1
    for _ in range(data[0]):
        places, items = data[at], data[at + 1]
        at += 2
        out.append([list(data[at + i * places:at + (i + 1) * places])
                    for i in range(items)])
        at += places * items
    return out


def tagged_words(data, magic, form):
    """The values of a table that starts with a 4-letter tag and its size."""
    if data[:4] != magic or struct.unpack_from('<I', data, 4)[0] != len(data):
        raise ValueError('not a %s table' % magic.decode())
    size = struct.calcsize('<' + form)
    return [struct.unpack_from('<' + form, data, at)
            for at in range(8, len(data) - size + 1, size)]


def rank_points(data):
    """rankpoint.rpt: rows of points for first to eighth place."""
    return [list(r) for r in tagged_words(data, b'NKPT', '8B')]


def rank_times(data):
    """ranktimeGP.rtt: ten general values, then per course three times."""
    words = [w for w, in tagged_words(data, b'NKTT', 'H')]
    return words[:10], [dict(course=words[i], seconds=[
        round(w / 60, 3) for w in words[i + 1:i + 4]])
        for i in range(10, len(words) - 3, 4)]


def staff_times(data):
    """staff_ghost_time.bin: {course id: seconds}, zero entries left out."""
    words = struct.unpack('<%dI' % (len(data) // 4), data)
    return {i + 1: w / 1000 for i, w in enumerate(words) if w}


def kart_stages(data):
    """kart_appear.ktbl: [kart][character], a small number each."""
    if data[:4] != b'NKKT':
        raise ValueError('not a kart table')
    karts, people = data[4], data[5]
    return [list(data[6 + i * people:6 + (i + 1) * people])
            for i in range(karts)]


def object_groups(data):
    """grpconf.tbl: {object id: the other seven numbers of its row}.

    They are: switch for the next two, radius for the view test, distance
    at which it vanishes, shape for hits, three sizes.
    """
    return {r[0]: r[1:] for r in struct.iter_unpack('<8H', data)}


def mission_levels(data):
    """missionTable.mtbl: levels, missions per level, numbers in menu order."""
    if data[:4] != b'NKMT':
        raise ValueError('not a mission order table')
    return (*struct.unpack_from('<2H', data, 4), data[8:])


MISSION = ('time:H time2:H rate:h number:B type:B course:B engine_class:B '
           'character:B kart:B text:B u13:B camera:B goal:B end_frames:h '
           'u18:H objects:4H flags:H rival_character:B rival_kart:B')


def read_missions(data):
    """mission.mr: one dict per entry, times in seconds."""
    if data[:4] != b'NKMR':
        raise ValueError('not a mission file')
    count = struct.unpack_from('<I', data, 4)[0]
    size = (len(data) - 8) // count
    out = []
    for i in range(count):
        rec = data[8 + i * size:8 + (i + 1) * size]
        if size == 44:
            row = read_fields(MISSION, rec[:32])
            row['time'] = round(row['time'] / 60, 3)
            row['time2'] = round(row['time2'] / 60, 3)
            row['name'] = rec[32:].split(b'\0')[0].decode('ascii')
        else:                           # the older, shorter kind
            row = dict(number=rec[6], type=rec[7], course=rec[8],
                       raw=rec.hex())
            row['time'] = round(struct.unpack_from('<H', rec)[0] / 60, 3)
        out.append(row)
    return out


# -- names the program knows -------------------------------------------------
def program_strings(rom):
    """Printable runs of four or more characters in the ARM9 program."""
    found = set()
    for mod in rom.modules9 + rom.overlays:
        for m in re.finditer(rb'[\x20-\x7e]{4,}', mod.data):
            found.add(m[0].decode())
    return found


def course_names(rom):
    """{course id: (archive name, flag)} from the program's course table.

    The table is found through its first two names, not at a fixed address.
    Older programs keep plain name pointers (flag None).
    """
    mod = rom.modules9[0]
    data, base = mod.data, mod.base

    def address(name):
        at = data.find(b'\0' + name + b'\0')
        return -1 if at < 0 else at + 1 + base

    first, second = address(b'old_yoshi_gc'), address(b'old_mario_gc')
    if first < 0 or second < 0:
        return {}
    at = data.find(struct.pack('<I', first))
    while at >= 0:
        for step in (4, 8):
            if data[at + step:at + step + 4] == struct.pack('<I', second):
                break
        else:
            at = data.find(struct.pack('<I', first), at + 1)
            continue
        break
    else:
        return {}
    out, number = {}, 1
    while at + step <= len(data):
        where = struct.unpack_from('<I', data, at)[0] - base
        if not 0 < where < len(data):
            break
        name = data[where:data.index(0, where)]
        if not 3 < len(name) < 24 or not name.replace(b'_', b'').isalnum():
            break
        out[number] = (name.decode(), None if step == 4 else
                       struct.unpack_from('<I', data, at + 4)[0])
        number, at = number + 1, at + step
    return out
