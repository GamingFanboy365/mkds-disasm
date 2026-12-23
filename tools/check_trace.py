#!/usr/bin/env python3
"""Compare the split into code and data with what an emulator saw running.

    python3 tools/check_trace.py ROM TRACE.json [TRACE.json ...]

The traces come from `tools/emu/trace.py cover`.  Each address that ran must be
code of the same instruction set in the disassembly, each address that was
called must begin a function, and what was only read as data should not be code.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mkds import analyze, nds  # noqa: E402

NAMES = ['unknown', 'arm', 'thumb', 'rest of an instruction', 'pool',
         'table', 'table']


def pairs(ranges):
    return [(int(a, 16), int(b, 16)) for a, b in ranges]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('rom')
    parser.add_argument('trace', nargs='+')
    args = parser.parse_args()
    with open(args.rom, 'rb') as handle:
        rom = nds.Rom.parse(handle.read())
    units = {}
    for program in analyze.programs(rom):
        for unit in program.units:
            units[unit.name] = unit
    bad = 0
    for path in args.trace:
        with open(path) as handle:
            trace = json.load(handle)
        for name, seen in trace['modules'].items():
            unit = units.get(name)
            if unit is None:
                print('%s: not a module of this image' % name)
                continue
            ran = wrong = 0
            for state, want in (('arm', analyze.ARM), ('thumb', analyze.THUMB)):
                for start, end in pairs(seen.get(state, ())):
                    for at in range(start, end, 4 if state == 'arm' else 2):
                        if not unit.holds(at) or unit.is_raw(at):
                            continue
                        ran += 1
                        kind = unit.kind[at - unit.base]
                        if kind != want and not (state == 'thumb' and
                                                 kind == analyze.CONT):
                            wrong += 1
                            if wrong <= 10:
                                print('%s %08x ran as %s, is %s'
                                      % (name, at, state, NAMES[kind]))
            called = missing = 0
            for entry in seen.get('functions', ()):
                at = int(entry if isinstance(entry, str) else entry[0]
                         if isinstance(entry, list) else entry['address'], 16)
                if not unit.holds(at & ~1) or unit.is_raw(at & ~1):
                    continue
                called += 1
                if at & ~1 not in unit.funcs:
                    missing += 1
                    if missing <= 10:
                        print('%s %08x was called, begins no function'
                              % (name, at))
            read = 0
            for start, end in pairs(seen.get('read', ())):
                for at in range(start, end):
                    if unit.holds(at) and not unit.is_raw(at) and \
                            unit.kind[at - unit.base] in (
                                analyze.ARM, analyze.THUMB):
                        read += 1
            print('%s: %d instructions ran, %d disagree; %d functions called, '
                  '%d unknown; %d bytes of code read as data'
                  % (name, ran, wrong, called, missing, read))
            bad += wrong + missing
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
