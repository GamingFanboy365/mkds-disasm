#!/usr/bin/env python3
"""Measure how much of the disassembly is named and update the README.

    python3 tools/progress.py ROM...            print the table
    python3 tools/progress.py --write ROM...    also put it into README.md

Everything is counted from the source as it would be written now:

* functions: subroutines found in the code, named if they have a real name
* code: share of the instruction bytes that lies in named functions
* data: labelled data blocks (literal pools are not counted)
* RAM: labelled variables outside the stored program
* rebuild: whether build/<release>/<release>.nds, made by `mkds.py build`,
  equals the image given here
"""
import argparse
import collections
import hashlib
import os
import re
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mkds import analyze, emit, nds, symbols, versions          # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLAIN = re.compile(r'(ov\d+_)?(sub|loc|data|bss)_[0-9a-f]{8}$')
START, END = '<!-- progress start -->', '<!-- progress end -->'
FIELDS = ('functions', 'code', 'data', 'RAM')


def count(program, table, cpu):
    """Counter of (module, field, 'all' or 'named')."""
    em = emit.Emitter(program, table, cpu)
    em.collect()
    out = collections.Counter()
    for unit in program.units:
        def add(field, name, n=1):
            out[unit.name, field, 'all'] += n
            if not PLAIN.match(name):
                out[unit.name, field, 'named'] += n
        labels = em.labels[unit]
        starts = sorted(unit.funcs)
        for a, b in zip(starts, starts[1:] + [unit.hi]):
            add('functions', labels[a])
            kinds = unit.kind[a - unit.base:b - unit.base]
            size = sum(k in (analyze.ARM, analyze.THUMB, analyze.CONT)
                       for k in kinds)
            add('code', labels[a], size)
        for addr, name in labels.items():
            if addr >= unit.end:
                add('RAM', name)
            elif unit.kind[addr - unit.base] == analyze.UNKNOWN:
                add('data', name)
    return out


def measure(path):
    with open(path, 'rb') as f:
        image = f.read()
    release = versions.identify(hashlib.sha1(image).hexdigest())
    if release is None:
        raise SystemExit('%s: not a known release' % path)
    table = symbols.load(os.path.join(ROOT, 'annotations'), release)
    total = collections.Counter()
    for prog, cpu in zip(analyze.programs(nds.Rom.parse(image)),
                         ('arm946e-s', 'arm7tdmi')):
        total += count(prog, table, cpu)
    built = os.path.join(ROOT, 'build', release, release + '.nds')
    same = None
    if os.path.exists(built):
        with open(built, 'rb') as f:
            same = f.read() == image
    return release, total, same


def percent(named, total):
    """Rounded down, so that 100% always means all of it."""
    return '%d.%d%%' % divmod(named * 1000 // total, 10) if total else '-'


def bar(named, total, width=30):
    n = named * width // total if total else 0
    return '█' * n + '░' * (width - n)


def share(total, field, module=None):
    pick = [sum(n for (m, f, k), n in total.items()
                if f == field and k == kind and module in (None, m))
            for kind in ('named', 'all')]
    return pick


def report(results):
    order = list(versions.VERSIONS)
    results.sort(key=lambda r: order.index(r[0]))
    out = []
    main = next((r for r in results if r[0] == 'us'), results[0])
    sums = [share(main[1], f) for f in ('functions', 'data', 'RAM')]
    named, total = (sum(s[i] for s in sums) for i in (0, 1))
    done = sum(r[2] is True for r in results)
    out += ['```',
            'Rebuilt byte for byte  %s  %d of %d releases' % (
                bar(done, len(order)), done, len(order)),
            'Named (%s release)     %s  %s' % (
                main[0], bar(named, total), percent(named, total)),
            '```', '']
    out += ['| Release | Rebuild | Functions | Code | Data | RAM |',
            '|---|---|---|---|---|---|']
    for release, total, same in results:
        cells = [percent(*share(total, f)) for f in FIELDS]
        out.append('| `%s` | %s | %s |' % (
            release, {True: 'identical', False: 'differs',
                      None: 'not checked'}[same], ' | '.join(cells)))
    out += ['', 'By module, `%s` release:' % main[0], '',
            '| Module | Functions named | Code | Data | RAM |',
            '|---|---|---|---|---|']
    modules = dict.fromkeys(m for m, _f, _k in main[1])
    for m in modules:
        a, b = share(main[1], 'functions', m)
        out.append('| `%s` | %d of %d (%s) | %s |' % (
            m, a, b, percent(a, b), ' | '.join(
                percent(*share(main[1], f, m)) for f in FIELDS[1:])))
    return '\n'.join(out)


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument('--write', action='store_true')
    ap.add_argument('rom', nargs='+')
    args = ap.parse_args()
    with Pool(min(len(args.rom), os.cpu_count())) as pool:
        text = report(pool.map(measure, args.rom, chunksize=1))
    print(text)
    if args.write:
        path = os.path.join(ROOT, 'README.md')
        with open(path, encoding='utf-8') as f:
            page = f.read()
        a, b = page.index(START) + len(START), page.index(END)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(page[:a] + '\n' + text + '\n' + page[b:])


if __name__ == '__main__':
    main()
