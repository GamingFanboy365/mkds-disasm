#!/usr/bin/env python3
"""Look around in the file system of Mario Kart DS cartridge images.

    python3 tools/survey.py info ROM...             one line per release
    python3 tools/survey.py files ROM [PATTERN]     paths, sizes, short hashes
    python3 tools/survey.py compare ROM ROM [-v]    what differs, by group
    python3 tools/survey.py courses ROM             archives and map versions
    python3 tools/survey.py map ROM COURSE [NAME]   lists of one course map
    python3 tools/survey.py leftovers ROM [OLDER]   unused routes, checkpoints
    python3 tools/survey.py objects ROM [ID]        where object ids are placed
    python3 tools/survey.py missions ROM            the mission file and menu
    python3 tools/survey.py text ROM [PATTERN]      message files, with ids
    python3 tools/survey.py texts ROM ROM [PATTERN] messages that differ
    python3 tools/survey.py params ROM              point, item and time tables
    python3 tools/survey.py unnamed ROM             files the program never names

Files inside archives are written 'archive:member'.  PATTERN is a shell
pattern, or part of a path.  Nothing is written to disk.
"""
import argparse
import collections
import fnmatch
import hashlib
import os
import re
import signal
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mkds import files, nds, versions                          # noqa: E402

COURSES = 'data/Course/'
BUILD_FILE = 'data/Boot/builddate.bin'
LANGUAGE = re.compile(r'_(es|fr|ge|it|ja|kr|uk|us)\.carc')


class Release:
    def __init__(self, path):
        with open(path, 'rb') as f:
            image = f.read()
        sha1 = hashlib.sha1(image).hexdigest()
        self.name = versions.identify(sha1)
        if self.name is None:
            sys.exit('%s: not a known release' % path)
        self.rom = nds.Rom.parse(image)
        self.loose = files.rom_files(self.rom)
        self.flat = dict(files.walk(self.loose))

    def find(self, pattern):
        for path in sorted(self.flat):
            if matches(path, pattern):
                yield path, self.flat[path]

    def one(self, leaf):
        """Contents of the first file whose path ends in `leaf`."""
        for path, data in self.flat.items():
            if path.endswith(leaf):
                return data
        return None

    def maps(self):
        for path, data in sorted(self.flat.items()):
            if path.endswith('.nkm'):
                yield path, files.CourseMap(data)

    def courses(self):
        return files.course_names(self.rom)


def matches(path, pattern):
    if not pattern:
        return True
    if any(c in pattern for c in '*?['):
        return fnmatch.fnmatchcase(path, pattern)
    return pattern in path


def short(path):
    """'cross_course' or 'cross_course/mr13' for the path of a course map."""
    m = re.match(r'data/Course/(.*?)\.carc:(.*)\.nkm$', path)
    leaf = m[2].replace('MissionRun/', '').replace('_tool', '')
    return m[1] if leaf == 'course_map' else m[1] + '/' + leaf


def banner(rom):
    raw = rom.banner[0x240 + 0x100:0x240 + 0x200]
    return raw.decode('utf-16-le', 'replace').split('\0')[0].split('\n')


# -- commands ---------------------------------------------------------------
def info(roms, args):
    for r in roms:
        head = r.rom.header
        print('%-8s %s  %-12s %4d files, %4d with archives open' % (
            r.name, head[12:16].decode(),
            head[:12].split(b'\0')[0].decode(), len(r.loose), len(r.flat)))
        print('         build file: %s' % r.flat[BUILD_FILE].split(b'\0')[0]
              .decode('ascii', 'replace').strip())
        print('         banner: %s' % ' / '.join(banner(r.rom)))
        langs = sorted({m[1] for p in r.loose for m in
                        [LANGUAGE.search(p)] if m})
        print('         language archives: %s' % ' '.join(langs))


def list_files(roms, args):
    for path, data in roms[0].find(args.pattern):
        print('%8d %s %s' % (len(data), hashlib.sha1(data).hexdigest()[:10],
                             path))


def group(path):
    """A coarse heading for a path."""
    m = LANGUAGE.search(path)
    if m:
        return 'language ' + m[1]
    parts = path.split(':')[0].split('/')
    if path.startswith(COURSES):
        return 'courses'
    if path.startswith('data/Scene/'):
        return 'scene ' + parts[2].split('.')[0]
    if 'KartModel' in path:
        return 'karts and characters'
    if path.startswith('data/Sound'):
        return 'sound'
    return parts[1].split('.')[0] if len(parts) > 2 else parts[-1]


def compare(roms, args):
    a, b = roms
    rows = collections.defaultdict(lambda: ([], [], [], []))
    for path in sorted(set(a.flat) | set(b.flat)):
        if not matches(path, args.only):
            continue
        x, y = a.flat.get(path), b.flat.get(path)
        kind = 2 if y is None else 3 if x is None else int(x != y)
        rows[group(path)][kind].append(path)
    print('%-24s %6s %8s %12s %12s' % (
        '', 'same', 'changed', 'only ' + a.name, 'only ' + b.name))
    total = [0] * 4
    for name in sorted(rows):
        counts = [len(k) for k in rows[name]]
        total = [t + c for t, c in zip(total, counts)]
        if any(counts[1:]):
            print('%-24s %6d %8d %12d %12d' % (name, *counts))
            if args.verbose:
                for mark, paths in zip('*<>', rows[name][1:]):
                    for path in paths:
                        print('    %s %s' % (mark, path))
    print('%-24s %6d %8d %12d %12d' % ('all', *total))


def courses(roms, args):
    r = roms[0]
    numbers = {name.lower(): (i, flag)
               for i, (name, flag) in r.courses().items()}
    maps = collections.defaultdict(list)
    for path, m in r.maps():
        maps[short(path).split('/')[0]].append((short(path), m))
    print('id    archive              version  textures  missions')
    for path in sorted(r.loose):
        m = re.match(r'data/Course/(\w+)\.carc$', path)
        if not m or m[1].endswith('Tex'):
            continue
        name = m[1]
        number, flag = numbers.get(name.lower(), (None, 0))
        tex = '%s%sTex.carc:course_model.nsbtx' % (COURSES, name)
        runs = [n.split('/')[1] for n, _ in maps[name] if '/' in n]
        main = [m for n, m in maps[name] if '/' not in n]
        print('%-5s %-20s %-8s %-9s %s%s' % (
            '-' if number is None else '0x%02X' % number, name,
            '0x%X' % main[0].version if main else 'no map',
            'separate' if tex in r.flat else 'in model', ' '.join(runs),
            '' if not flag else '  (has a D archive)'))


def show_map(roms, args):
    r = roms[0]
    wanted = args.course.lower() + ('/' + args.name if args.name else '')
    for path, m in r.maps():
        if short(path).lower() != wanted:
            continue
        print('%s, version 0x%X' % (short(path), m.version))
        for sec in m.sections:
            print('  %s %4d records of %d bytes' % (sec.tag, sec.count,
                                                   sec.size))
            if args.verbose:
                for i, rec in enumerate(sec.records):
                    print('    %3d %s' % (i, files.read_fields(
                        files.MAP_FIELDS[sec.tag], rec)))
        return
    sys.exit('no such map')


def fields(m, tag):
    if tag not in m:
        return []
    return [files.read_fields(files.MAP_FIELDS[tag], rec)
            for rec in m[tag].records]


def object_routes(rec):
    """Routes an object names.  Object 426 has four more in its settings, as
    16-bit halves of the first two numbers."""
    out = {rec['route']}
    if rec['object'] == 426:
        for word in rec['settings'][:2]:
            out |= {word & 0xFFFF, word >> 16}
    return out


def leftovers(roms, args):
    r = roms[0]
    seen = {short(p): m for p, m in r.maps()}
    older = {}
    for other in roms[1:]:
        older = {short(p).lower(): fields(m, 'CPOI') for p, m in other.maps()}
    print('Routes that no object and no camera of the map uses')
    for name, m in seen.items():
        used = set().union(*map(object_routes, fields(m, 'OBJI')))
        used |= {c['route'] for c in fields(m, 'CAME') if 'route' in c}
        rest = [i for i in range(m['PATH'].count) if i not in used]
        if rest:
            print('  %-26s %s of %d' % (name, ' '.join(map(str, rest)),
                                        m['PATH'].count))
    print('Cameras with a route speed but no route')
    for name, m in seen.items():
        rest = [i for i, c in enumerate(fields(m, 'CAME'))
                if c.get('route', 0) < 0 and c.get('route_speed')]
        if rest:
            print('  %-26s %s' % (name, ' '.join(map(str, rest))))
    print('Checkpoints of mission maps against the race map')
    for name, m in seen.items():
        if '/' not in name or name.split('/')[0] not in seen:
            continue
        a = fields(seen[name.split('/')[0]], 'CPOI')
        b = fields(m, 'CPOI')
        if not a:
            text = 'race map has none, mission %d' % len(b)
        elif len(a) != len(b):
            text = '%d in the race map, %d in the mission' % (len(a), len(b))
        elif a == b:
            text = 'same'
        else:
            ends = ('x1', 'z1', 'x2', 'z2')
            moved = sum(any(p[e] != q[e] for e in ends) for p, q in zip(a, b))
            keys = sum(p['key'] != q['key'] for p, q in zip(a, b))
            home = sum(p['respawn'] != q['respawn'] for p, q in zip(a, b))
            text = '%d moved, %d key numbers and %d respawns changed' % (
                moved, keys, home)
        if a and a != b and b == older.get(name.split('/')[0].lower()):
            text += '; same as the race map of ' + roms[1].name
        print('  %-26s %s' % (name, text))


def objects(roms, args):
    r = roms[0]
    where = collections.defaultdict(collections.Counter)
    for path, m in r.maps():
        for o in fields(m, 'OBJI'):
            where[o['object']][short(path)] += 1
    table = None
    for path, data in r.flat.items():
        if path.endswith('grpconf.tbl') and 'Main/MapObj' not in path:
            table = files.object_groups(data)
    if args.id is not None:
        for name, n in where[int(args.id, 0)].items():
            print('%4d %s' % (n, name))
        return
    for number in sorted(where):
        names = list(where[number])
        print('%4d  %4d placed in %2d maps: %s%s' % (
            number, sum(where[number].values()), len(names),
            ' '.join(names[:4]), ' ...' if len(names) > 4 else ''))
    if table:
        print('in the object table, never placed: %s' % ' '.join(
            str(i) for i in sorted(set(table) - set(where))))


def missions(roms, args):
    r = roms[0]
    names = r.courses()
    order = r.one('missionTable.mtbl')
    rank = {}
    if order:
        _, wide, body = files.mission_levels(order)
        rank = {n: '%d-%d' % (i // wide + 1, i % wide + 1)
                for i, n in enumerate(body) if n}
    maps = {short(p).split('/')[1] for p, _ in r.maps() if '/' in short(p)}
    for path, data in sorted(r.flat.items()):
        if not path.endswith('.mr'):
            continue
        print(path)
        for row in files.read_missions(data):
            name = row.get('name', 'mr%02d' % row['number'])
            print('  %s  menu %-7s type %d  %-18s %5.0f s  map %s' % (
                name, rank.get(row['number'], '-'), row['type'],
                names.get(row['course'], ('course 0x%02X' % row['course'],
                                           ))[0], row['time'],
                'yes' if name in maps else 'no'))


def text(roms, args):
    for path, data in roms[0].find(args.pattern):
        if data[:8] == b'MESGbmg1':
            print(path)
            for i, line in enumerate(files.read_messages(data)):
                if line is not None:
                    print('  %4d %s' % (i, line.replace('\n', ' / ')))


def texts(roms, args):
    a, b = roms
    for path, data in a.find(args.pattern):
        other = b.flat.get(path)
        if data[:8] != b'MESGbmg1' or other is None or other == data:
            continue
        print(path)
        x, y = files.read_messages(data), files.read_messages(other)
        for i in range(max(len(x), len(y))):
            p = x[i] if i < len(x) else None
            q = y[i] if i < len(y) else None
            if p != q:
                print('  %4d %r | %r' % (i, p, q))


def params(roms, args):
    r = roms[0]
    names = r.courses()

    def label(i):
        return names.get(i, ('course %d' % i,))[0]
    data = r.one('rankpoint.rpt')
    if data:
        print('points by place')
        for row in files.rank_points(data):
            print('  ' + ' '.join('%3d' % v for v in row))
    data = r.one('ItemSlotList.dat')
    if data:
        print('item odds')
        for i, table in enumerate(files.item_odds(data)):
            never = [k for k, row in enumerate(table) if not any(row)]
            print('  table %2d: %2d items, %2d places, items with no chance:'
                  ' %s' % (i, len(table), len(table[0]),
                           ' '.join(map(str, never)) or 'none'))
    data = r.one('ranktimeGP.rtt')
    if data:
        print('race times')
        for row in files.rank_times(data)[1]:
            print('  %-18s %s' % (label(row['course']), ' '.join(
                '%7.2f' % s for s in row['seconds'])))
    for path in sorted(r.flat):
        if path.endswith('staff_ghost_time.bin'):
            print(path)
            for i, s in files.staff_times(r.flat[path]).items():
                print('  %-18s %7.3f' % (label(i), s))


def unnamed(roms, args):
    """A file counts as named when its name, or its name without the ending,
    occurs in the program, or fits a pattern such as 'ghost_%03d.bin'."""
    r = roms[0]
    known = files.program_strings(r.rom)
    whole = '\0'.join(known)
    loose = []
    for s in known:
        leaf = s.split('/')[-1]
        if '%' in leaf and len(re.sub(r'%[\d.]*[a-z]|\W', '', leaf)) > 2:
            parts = re.split(r'%[\d.]*[a-z]', leaf)
            loose.append(re.compile('.+'.join(map(re.escape, parts)) + '$'))
    groups = collections.defaultdict(list)
    for path in r.flat:
        box, _, member = path.rpartition(':')
        leaf = member.split('/')[-1]
        if (leaf in whole or leaf.split('.')[0] in whole
                or any(p.match(leaf) for p in loose)):
            continue
        groups[box or os.path.dirname(path)].append(member)
    for box in sorted(groups):
        if matches(box, args.pattern):
            print('%s: %s' % (box, ' '.join(sorted(groups[box]))))


COMMANDS = {
    'info': (info, 0, ''), 'files': (list_files, 1, 'pattern?'),
    'compare': (compare, 2, ''), 'courses': (courses, 1, ''),
    'map': (show_map, 1, 'course name?'), 'leftovers': (leftovers, None, ''),
    'objects': (objects, 1, 'id?'), 'missions': (missions, 1, ''),
    'text': (text, 1, 'pattern?'), 'texts': (texts, 2, 'pattern?'),
    'params': (params, 1, ''), 'unnamed': (unnamed, 1, 'pattern?'),
}


def main():
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    for name, (_, roms, extra) in COMMANDS.items():
        p = sub.add_parser(name)
        p.add_argument('rom', nargs=roms or '+')
        for word in extra.split():
            p.add_argument(word.rstrip('?'),
                           nargs='?' if word.endswith('?') else None)
        if name in ('compare', 'map'):
            p.add_argument('-v', '--verbose', action='store_true')
        if name == 'compare':
            p.add_argument('--only', metavar='PATTERN')
    args = parser.parse_args()
    COMMANDS[args.command][0]([Release(p) for p in args.rom], args)


if __name__ == '__main__':
    main()
