#!/usr/bin/env python3
"""Carry names from one release over to others, or show what differs.

    python3 tools/port.py names FROM.nds TO.nds...
        write annotations/<to>/ported.txt for every name in
        annotations/<from>/ whose place in the other release is certain.
        demo_eu also gets the names demo_us has in its own files, if the ROM
        of demo_us is among those given.

    python3 tools/port.py diff FROM.nds TO.nds...
        write build/diff/<from>-<to>.txt: functions only one of the two has,
        and functions whose instructions differ.  Addresses, the way a
        function returns and other compiler settings do not count.
"""
import argparse
import difflib
import hashlib
import os
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mkds import analyze, match, nds, symbols, versions         # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOTES = os.path.join(ROOT, 'annotations')
PORTED = 'ported.txt'
NEARER = {'demo_eu': 'demo_us'}     # a release much closer than the first one


def identify(path, image=None):
    if image is None:
        with open(path, 'rb') as f:
            image = f.read()
    release = versions.identify(hashlib.sha1(image).hexdigest())
    if release is None:
        raise SystemExit('%s: not a known release' % path)
    return release


def load(path):
    with open(path, 'rb') as f:
        image = f.read()
    return identify(path, image), analyze.programs(nds.Rom.parse(image))


def places(matches, table, own, taken):
    """Where the names of `table` belong, and those without a certain place.
    Places in `own` and names in `taken` are left alone."""
    out, lost = {}, []
    order = [u.name for m in matches for u in m.pa.units]
    claims = {}                 # place -> [(votes, name)]
    for key, name in sorted(table.items(),
                            key=lambda i: (order.index(i[0][0]), i[0][1])):
        place = None
        for m in matches:
            if key[0] in m.pa.by_name:
                place = m.translate(key)
        if place is None:
            lost.append(name)
        elif place not in own and (place[0].startswith('arm7'), name) \
                not in taken:
            votes = max(m.data[key][place] if key in m.data else 0
                        for m in matches)
            claims.setdefault(place, []).append((votes, name))
    for place, found in claims.items():
        # two variables may have become one, or one of them is misjudged
        found.sort(reverse=True)
        if len(found) > 1 and found[0][0] < 2 * found[1][0] + 1:
            lost += [name for _v, name in found]
            continue
        lost += [name for _v, name in found[1:]]
        out[place] = found[0][1]
    return out, lost


def names(source, target, matches, table, nearer=None):
    own = symbols.load(NOTES, target, skip=(PORTED,))
    taken = {(k[0].startswith('arm7'), n) for k, n in own.items()}
    text = ['# Written by tools/port.py from annotations/%s; do not edit.'
            % source]
    ways = [(matches, table)]
    if nearer:
        ways.append(nearer[1:])
    count, clash = 0, []
    for way in ways:
        found, lost = places(*way, own, taken)
        if way[0] is matches:
            missing = len(lost)
        else:
            # a name given by hand there against the one from the first release
            for key, name in sorted(way[1].items()):
                place = next((m.translate(key) for m in way[0]
                              if key[0] in m.pa.by_name), None)
                if own.get(place, name) != name:
                    clash.append('%s %08x %s, there %s'
                                 % (*place, own[place], name))
        if len(ways) > 1:
            text.append('# from ' + (source if way[0] is matches
                                     else nearer[0]))
        text += ['%s %08x %s' % (*place, name)
                 for place, name in found.items()]
        count += len(found)
        own.update(found)
        taken |= {(k[0].startswith('arm7'), n) for k, n in found.items()}
    folder = os.path.join(NOTES, target)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, PORTED), 'w') as f:
        f.write('\n'.join(text) + '\n')
    return '\n'.join(['%s: %d names carried over, %d without a certain place'
                      % (target, count, missing)]
                     + ['    differs from %s: %s' % (nearer[0], c)
                        for c in clash])


def differences(source, target, matches, table):
    other = symbols.load(NOTES, target)
    out = []

    def show(key, t):
        return '%s %08x%s' % (key[0], key[1],
                              ' ' + t[key] if key in t else '')
    for m in matches:
        for title, funcs, paired, t in (
                ('only in ' + source, m.a, m.pair, table),
                ('only in ' + target, m.b, m.back, other)):
            for key, f in funcs.items():
                if key not in paired:
                    out.append('%s: %s (%d instructions)' % (
                        title, show(key, t), len(f.exact)))
    count = 0
    for m in matches:
        for key, alike in sorted(m.changed().items()):
            fa, fb = m.a[key], m.b[m.pair[key]]
            count += 1
            out.append('')
            out.append('changed: %s -> %s, %d%% alike' % (
                show(key, table), show(m.pair[key], other), alike * 100))
            for line in difflib.unified_diff(fa.exact, fb.exact, lineterm='',
                                             n=2):
                if line[:3] not in ('---', '+++'):
                    out.append('    ' + line)
    folder = os.path.join(ROOT, 'build', 'diff')
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, '%s-%s.txt' % (source, target))
    with open(path, 'w') as f:
        f.write('\n'.join(out) + '\n')
    return '%s: %d changed functions, see %s' % (
        target, count, os.path.relpath(path, ROOT))


def work(job):
    action, first, path, near = job
    (source, a), (target, b) = load(first), load(path)
    if source == target:
        return '%s: that is the release to start from' % path
    table = symbols.load(NOTES, source)
    matches = [match.Match(x, y) for x, y in zip(a, b)]
    if action != 'names':
        return differences(source, target, matches, table)
    if near:
        release, c = load(near)
        near = (release, [match.Match(x, y) for x, y in zip(c, b)],
                symbols.load(NOTES, release, skip=(PORTED,)))
    return names(source, target, matches, table, near)


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument('action', choices=('names', 'diff'))
    ap.add_argument('source')
    ap.add_argument('target', nargs='+')
    args = ap.parse_args()
    given = {identify(path): path for path in args.target}
    jobs = []
    for release, path in given.items():
        near = NEARER.get(release)
        if near and near not in given and args.action == 'names':
            print('%s: without the ROM of %s, whose names are left out'
                  % (release, near))
        jobs.append((args.action, args.source, path, given.get(near)))
    with Pool(min(len(jobs), os.cpu_count())) as pool:
        for line in pool.imap(work, jobs):
            print(line, flush=True)


if __name__ == '__main__':
    main()
