#!/usr/bin/env python3
"""Unpack the data files of a Mario Kart DS cartridge image.

    python3 tools/extract_data.py ROM... [-o OUT] [--only PATTERN] [--list]

The result mirrors the directories of the cartridge; an archive becomes a
directory of the same name.  Next to the original files there is a readable
version of the ones whose layout is known:

    *.bmg.json      messages with their numbers
    *.nkm.json      course maps, one list per section
    *.nkm.svg       the same map seen from above
    *.json          mission file, menu order and parameter tables

Without -o the files go to build/<release>/assets.  With several images OUT
gets one directory per release.  PATTERN is a shell pattern, or part of a
path, where files inside archives are written 'archive:member'.
"""
import argparse
import fnmatch
import hashlib
import json
import math
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mkds import files, nds, versions                          # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# tables that are plain rows of numbers: {name: {size of the file: row form}}
ROWS = {
    'kartphysicalparam.bin': {7600: '38i', 7400: '37i', 5328: '36i'},
    'kartAIparam.bin': {5760: '36i'},
    'kartmenuparam.bin': {600: '6H'},
    'charphysicalparam.bin': {104: '2i', 26: 'h'},
    'charmenuparam.bin': {26: 'h'},
}


# -- course maps -------------------------------------------------------------
def map_lists(data):
    """The sections of a course map as {tag: [record, ...]}."""
    m = files.CourseMap(data)
    return m.version, {s.tag: [files.read_fields(files.MAP_FIELDS[s.tag], r)
                               for r in s.records] for s in m.sections}


def route_lines(points, parts, by_point=False):
    """Pairs of points joined by a route.

    Links of races name route parts; those of battle maps name points.
    """
    xy = [(p['position'][0], p['position'][2]) for p in points]
    for part in parts:
        first, last = part['start'], part['start'] + part['count'] - 1
        for i in range(first, last):
            yield xy[i], xy[i + 1]
        for link in part['next']:
            if link >= 0:
                yield xy[last], xy[link if by_point else parts[link]['start']]
        if by_point:
            for link in part['previous']:
                if link >= 0:
                    yield xy[first], xy[link]


def area_corners(area):
    """Ground corners: the box is 100 units wide per unit of size."""
    x, _, z = area['position']
    w, d = 50 * area['size'][0], 50 * area['size'][2]
    ax, az = area['axis_x'], area['axis_z']
    return [(x + a * w * ax[0] + b * d * az[0],
             z + a * w * ax[2] + b * d * az[2])
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


LAYERS = (          # name, colour, text of the legend
    ('areas', '#c9b458', 'camera areas'),
    ('checkpoints', '#2a9d3a', 'checkpoints (key ones thick)'),
    ('enemy-route', '#d1495b', 'computer drivers'),
    ('item-route', '#e8833a', 'item route'),
    ('paths', '#3a6ea5', 'object paths'),
    ('respawns', '#8d5bb5', 'respawns'),
    ('starts', '#111111', 'start'),
    ('objects', '#0b7285', 'objects, with ids'),
)


def draw_map(title, lists):
    """A course map from above as SVG: x to the right, z downwards."""
    seen = []
    shapes = {name: [] for name, _, _ in LAYERS}

    def at(x, z):
        seen.append((x, z))
        return '%.1f %.1f' % (x, z)

    def line(layer, a, b, width=1.0):
        shapes[layer].append('<path d="M%s L%s" stroke-width="%g"/>' % (
            at(*a), at(*b), width * unit))

    points = [(r['position'][0], r['position'][2])
              for rs in lists.values() for r in rs if 'position' in r]
    points += [(r['x%d' % e], r['z%d' % e])
               for r in lists.get('CPOI', []) for e in (1, 2)]
    span = max([max(p[i] for p in points) - min(p[i] for p in points)
                for i in (0, 1)] or [0]) if points else 0
    unit = max(span, 100) / 700         # one pixel at the size we aim for

    for rec in lists.get('AREA', []):
        shapes['areas'].append('<path d="M%s Z" stroke-width="%g"/>' % (
            ' L'.join(at(*c) for c in area_corners(rec)), 0.6 * unit))
    for rec in lists.get('CPOI', []):
        line('checkpoints', (rec['x1'], rec['z1']), (rec['x2'], rec['z2']),
             2.5 if rec['key'] >= 0 else 0.8)
    for layer, tag, parts, loose in (
            ('item-route', 'IPOI', 'IPAT', False),
            ('enemy-route', 'EPOI', 'EPAT', False),
            ('enemy-route', 'MEPO', 'MEPA', True)):
        if lists.get(tag):
            for a, b in route_lines(lists[tag], lists[parts], loose):
                line(layer, a, b, 1.2)
    first = 0
    for path in lists.get('PATH', []):
        run = [(p['position'][0], p['position'][2]) for p in
               lists['POIT'][first:first + path['points']]]
        first += path['points']
        for a, b in zip(run, run[1:] + (run[:1] if path['loop'] else [])):
            line('paths', a, b, 1.2)
    for layer, tags in (('respawns', ('KTPJ',)), ('starts', ('KTPS',))):
        for tag in tags:
            for rec in lists.get(tag, []):
                x, _, z = rec['position']
                turn = math.radians(rec['rotation'][1])
                line(layer, (x, z), (x + 14 * unit * math.sin(turn),
                                     z + 14 * unit * math.cos(turn)), 1.5)
                shapes[layer].append(
                    '<circle cx="%.1f" cy="%.1f" r="%g"/>'
                    % (x, z, 3 * unit))
    for rec in lists.get('OBJI', []):
        x, _, z = rec['position']
        at(x, z)
        shapes['objects'].append(
            '<circle cx="%.1f" cy="%.1f" r="%g"><title>object %d%s</title>'
            '</circle><text x="%.1f" y="%.1f">%d</text>' % (
                x, z, 2.2 * unit, rec['object'],
                ', route %d' % rec['route'] if rec['route'] >= 0 else '',
                x + 3 * unit, z - 2 * unit, rec['object']))

    seen = seen or [(0, 0)]
    x0, z0 = min(p[0] for p in seen), min(p[1] for p in seen)
    x1, z1 = max(p[0] for p in seen), max(p[1] for p in seen)
    pad, head = 20 * unit, 14 * unit * (len(LAYERS) + 2)
    box = (x0 - pad, z0 - pad - head, max(x1 - x0, 260 * unit) + 2 * pad,
           z1 - z0 + 2 * pad + head)
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="%s" '
           'width="900" font-family="sans-serif" font-size="%g">' % (
               ' '.join('%.1f' % v for v in box), 9 * unit),
           '<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" '
           'fill="#fff"/>' % box,
           '<text x="%.1f" y="%.1f" font-size="%g">%s</text>' % (
               x0, box[1] + 16 * unit, 12 * unit, title)]
    y = box[1] + 32 * unit
    for name, colour, text in LAYERS:
        if shapes[name]:
            solid = name == 'objects'
            out.append('<text x="%.1f" y="%.1f" fill="%s">%s (%d)</text>' % (
                x0, y, colour, text,
                sum('<path' in s or solid for s in shapes[name])))
            y += 14 * unit
    for name, colour, _ in LAYERS:
        if shapes[name]:
            fill = colour if name in ('objects', 'respawns', 'starts') \
                else 'none'
            out.append('<g id="%s" fill="%s" stroke="%s">' % (
                name, fill, colour if name != 'objects' else 'none'))
            out += shapes[name]
            out.append('</g>')
    out.append('</svg>')
    return '\n'.join(out) + '\n'


# -- one file -----------------------------------------------------------------
def readable(path, data, courses):
    """{ending: text} of readable versions of a file; empty when unknown."""
    leaf = path.split('/')[-1].split(':')[-1]

    def name(number):
        return courses.get(number, (None,))[0]

    if data[:8] == b'MESGbmg1':
        value = [dict(id=i, text=t)
                 for i, t in enumerate(files.read_messages(data))]
    elif leaf.endswith('.nkm'):
        version, lists = map_lists(data)
        title = path.replace('data/Course/', '').replace('&', '&amp;')
        return {'.json': dump(dict(version=version, sections=lists)),
                '.svg': draw_map(title, lists)}
    elif leaf.endswith('.mr'):
        value = files.read_missions(data)
        for row in value:
            row['course_name'] = name(row['course'])
    elif leaf.endswith('.mtbl'):
        levels, wide, order = files.mission_levels(data)
        value = [list(order[i * wide:(i + 1) * wide]) for i in range(levels)]
    elif leaf == 'ItemSlotList.dat':
        value = files.item_odds(data)
    elif leaf.endswith('.rpt'):
        value = files.rank_points(data)
    elif leaf.endswith('.rtt'):
        general, rows = files.rank_times(data)
        for row in rows:
            row['course_name'] = name(row['course'])
        value = dict(general=general, courses=rows)
    elif leaf == 'staff_ghost_time.bin':
        value = [dict(course=i, course_name=name(i), seconds=s)
                 for i, s in files.staff_times(data).items()]
    elif leaf.endswith('.ktbl'):
        value = files.kart_stages(data)
    elif leaf == 'grpconf.tbl':
        value = [dict(object=k, values=list(v))
                 for k, v in files.object_groups(data).items()]
    elif len(data) in ROWS.get(leaf, ()):
        value = [list(r) for r in
                 struct.iter_unpack('<' + ROWS[leaf][len(data)], data)]
    else:
        return {}
    return {'.json': dump(value)}


def dump(value):
    """JSON with one innermost list or record per line."""
    text = json.dumps(value, ensure_ascii=False, indent=1)
    return re.sub(r'\[([^\[\]{}"]*)\]', lambda m: '[' + re.sub(
        r'\s+', ' ', m[1]).strip() + ']', text) + '\n'


def matches(path, pattern):
    if not pattern:
        return True
    if any(c in pattern for c in '*?['):
        return fnmatch.fnmatchcase(path, pattern)
    return pattern in path


def target(out, path):
    """Where a file goes; refuses names that would leave the directory."""
    parts = [p for p in re.split(r'[/:]', path) if p]
    if not parts or any(p in ('.', '..') or '\\' in p or '\0' in p
                        for p in parts):
        raise ValueError('unusable name')
    return os.path.join(out, *parts)


def write(place, data):
    os.makedirs(os.path.dirname(place), exist_ok=True)
    with open(place, 'wb') as f:
        f.write(data)


def extract(rom, out, only=None, dry=False):
    """Unpack one parsed image; returns counts and a list of failures."""
    courses = files.course_names(rom)
    counts = dict(files=0, readable=0)
    failed = []

    def visit(path, data):
        if files.is_packed(data) or files.is_archive(data):
            try:
                members = files.read_archive(data)
            except (ValueError, struct.error, IndexError, KeyError) as e:
                failed.append((path, repr(e)))
            else:
                for leaf, body in members:
                    visit(path + ':' + leaf, body)
                return
        if not matches(path, only):
            return
        if dry:
            print('%8d %s' % (len(data), path))
            counts['files'] += 1
            return
        try:
            place = target(out, path)
        except ValueError as e:
            failed.append((path, repr(e)))
            return
        write(place, data)
        counts['files'] += 1
        try:
            extra = readable(path, data, courses)
        except (ValueError, struct.error, IndexError, KeyError) as e:
            failed.append((path, repr(e)))
            return
        for ending, text in extra.items():
            write(place + ending, text.encode())
        counts['readable'] += bool(extra)

    for path, data in sorted(files.rom_files(rom).items()):
        visit(path, data)
    return counts, failed


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument('rom', nargs='+')
    parser.add_argument('-o', '--out')
    parser.add_argument('--only', metavar='PATTERN')
    parser.add_argument('--list', action='store_true')
    args = parser.parse_args()
    bad = 0
    for path in args.rom:
        with open(path, 'rb') as f:
            image = f.read()
        name = versions.identify(hashlib.sha1(image).hexdigest())
        if name is None:
            sys.exit('%s: not a known release' % path)
        out = args.out or os.path.join(ROOT, 'build', name, 'assets')
        if args.out and len(args.rom) > 1:
            out = os.path.join(args.out, name)
        counts, failed = extract(nds.Rom.parse(image), out, args.only,
                                 args.list)
        print('%s: %d files, %d with a readable version, %d failed%s' % (
            name, counts['files'], counts['readable'], len(failed),
            '' if args.list else ' -> ' + out))
        for item in failed:
            print('  failed: %s: %s' % item)
        bad += len(failed)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
