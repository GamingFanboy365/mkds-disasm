#!/usr/bin/env python3
"""Look things up in the source written by `mkds.py split`.

    python3 tools/look.py us sub_02025854 ...    a function with its callers
    python3 tools/look.py us -r data_0215316c    every place that uses a name
    python3 tools/look.py us -l 02025000-02026000 [-u]
        functions in a range: size, number of callers, what they call
        (-u: only those without a real name)
    python3 tools/look.py us --check             read all annotation files

An address may be given instead of a name.  Names in annotations/ that are
newer than the source show up after the next `mkds.py split`.
"""
import argparse
import collections
import glob
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mkds import symbols, versions                              # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORD = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')
PLAIN = re.compile(r'(ov\d+_)?(sub|loc|data|bss)_[0-9a-f]{8}$')


class Source:
    def __init__(self, release):
        self.lines, self.funcs, self.where = [], [], {}
        self.uses = collections.defaultdict(list)
        self.home = {}
        base = os.path.join(ROOT, 'build', release, 'asm')
        paths = sorted(glob.glob(os.path.join(base, '*', '*', '*.s')))
        if not paths:
            sys.exit('no source: run `mkds.py split` first')
        current, func = None, False
        for path in paths:
            for text in open(path, encoding='utf-8'):
                text = text.rstrip('\n')
                n = len(self.lines)
                self.lines.append(text)
                if text.startswith('    .thumb_func') or '%function' in text:
                    func = True
                if text.endswith(':') and WORD.fullmatch(text[:-1]):
                    name = text[:-1]
                    self.where[name] = n
                    self.home[name] = os.path.relpath(path, base)
                    pool = any(who == current
                               for _n, who in self.uses.get(name, ()))
                    inside = self.funcs and self.funcs[-1][3] and \
                        PLAIN.match(name)       # a jump table
                    if func or not (pool or inside or
                                    re.search('(^|_)loc_', name)):
                        if self.funcs:
                            self.funcs[-1][2] = n
                        current = name
                        self.funcs.append([name, n, None, func])
                    func = False
                    continue
                if text.startswith(('@', '    .global', '    .type')):
                    continue
                for word in WORD.findall(text.split('@')[0]):
                    if '_' in word or word in self.where:
                        self.uses[word].append((n, current))
        if self.funcs:
            self.funcs[-1][2] = len(self.lines)
        self.span = {f[0]: f for f in self.funcs}

    def callers(self, name):
        out = []
        for _n, who in self.uses.get(name, ()):
            if who != name and who not in out:
                out.append(who)
        return out


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument('release')
    ap.add_argument('names', nargs='*')
    ap.add_argument('-r', '--references', action='store_true')
    ap.add_argument('-l', '--list', metavar='RANGE')
    ap.add_argument('-u', '--unnamed', action='store_true')
    ap.add_argument('--check', action='store_true')
    args = ap.parse_args()
    table = symbols.load(os.path.join(ROOT, 'annotations'), args.release)
    if args.check:
        missing = set(table.notes) - set(table.values()) \
            if args.release == 'us' else ()     # notes are written for us
        known = set(table.values()).union(*(
            symbols.load(os.path.join(ROOT, 'annotations'), r).values()
            for r in versions.VERSIONS))
        for name in sorted(set(table.numbers) - known):
            print('numbers.txt: no release has', name)
        print('%d names, %d notes' % (len(table), len(table.notes)))
        for name in sorted(missing):
            print('note for a name that is not there:', name)
        return
    src = Source(args.release)
    address = {}                    # name in the source -> address
    for (module, addr), name in table.items():
        address.setdefault(name, addr)
    for name in src.where:
        m = re.search(r'_([0-9a-f]{8})$', name)
        if m:
            address[name] = int(m.group(1), 16)
    if args.list:
        lo, hi = (int(x, 16) for x in args.list.split('-'))
        for name, start, end, func in src.funcs:
            at = address.get(name)
            if not func or at is None or not lo <= at < hi or \
                    args.unnamed and not PLAIN.match(name):
                continue
            calls = []
            for text in src.lines[start:end]:
                m = re.match(r'\s+(?:bl|blx)\w* ([A-Za-z_]\w*)$', text)
                if m and '_' in m[1] and m[1] not in calls:
                    calls.append(m[1])
            print('%08x %-34s %4d lines, %3d callers, calls %s' % (
                at, name, end - start - 1, len(src.callers(name)),
                ' '.join(calls[:6]) + (' ...' if len(calls) > 6 else '')))
        return
    for name in args.names:
        if name not in src.where and name not in src.uses:
            hits = [n for n, a in address.items()
                    if (n in src.where or n in src.uses)
                    and re.fullmatch('(0x)?[0-9a-fA-F]+', name)
                    and a == int(name, 16)]
            if not hits:
                print('%s: not in the source' % name)
                continue
        else:
            hits = [name]
        for name in hits:
            who = src.callers(name)
            print('@ %s, used by %d: %s' % (
                src.home.get(name, 'a variable'), len(who), ' '.join(str(w) for w in who[:12])))
            if args.references or name not in src.where:
                for n, inside in src.uses.get(name, ()):
                    print('  %s: %s' % (inside, src.lines[n].strip()))
            elif name in src.span:
                _name, start, end, _f = src.span[name]
                print('\n'.join(src.lines[start:end]))
            else:
                n = src.where[name]
                print('\n'.join(src.lines[n:n + 40]))


if __name__ == '__main__':
    main()
