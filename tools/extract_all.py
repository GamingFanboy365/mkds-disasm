#!/usr/bin/env python3
"""Run all the extraction scripts on cartridge images you own.

    python3 tools/extract_all.py ROM... [-o OUT] [--previews] [--zip DIR]

Each image gets the files of extract_data.py, extract_2d.py, extract_sound.py
and extract_3d.py in one directory: build/<release>/assets, or OUT/<release>.
--previews also draws the 3D models.  --zip packs each directory into
DIR/<release>.zip.  All of it is the game's own content: keep it to yourself
and out of the repository (`build/` is ignored).
"""

import argparse
import hashlib
import os
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from mkds import versions                                       # noqa: E402

STEPS = ('data', '2d', 'sound', '3d')


def commands(rom, out, previews):
    for step in STEPS:
        yield [sys.executable, os.path.join(HERE, 'extract_%s.py' % step),
               rom, '-o', out] + ['--previews'] * (
                   previews and step == '3d')


def pack(folder, target):
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    top = os.path.basename(target)[:-4]
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as out:
        for home, folders, names in os.walk(folder):
            folders.sort()
            for name in sorted(names):
                path = os.path.join(home, name)
                out.write(path, os.path.join(
                    top, os.path.relpath(path, folder)))


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument('rom', nargs='+')
    parser.add_argument('-o', '--out')
    parser.add_argument('--previews', action='store_true')
    parser.add_argument('--zip', metavar='DIR')
    args = parser.parse_args()
    bad = 0
    for rom in args.rom:
        with open(rom, 'rb') as handle:
            name = versions.identify(hashlib.sha1(handle.read()).hexdigest())
        if name is None:
            sys.exit('%s: not a known release' % rom)
        out = os.path.join(args.out, name) if args.out else os.path.join(
            os.path.dirname(HERE), 'build', name, 'assets')
        for command in commands(rom, out, args.previews):
            print('== %s %s' % (name, os.path.basename(command[1])),
                  flush=True)
            if subprocess.run(command).returncode:
                bad += 1
                print('== %s failed' % os.path.basename(command[1]))
        if args.zip:
            target = os.path.join(args.zip, name + '.zip')
            pack(out, target)
            print('== %s, %d MB' % (target, os.path.getsize(target) >> 20))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
