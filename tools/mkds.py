#!/usr/bin/env python3
"""Disassemble and rebuild a Mario Kart DS cartridge image.

    python3 tools/mkds.py split ROM...      write build/<release>/asm
    python3 tools/mkds.py build ROM...      assemble it and rebuild the image
    python3 tools/mkds.py verify ROM...     both, and compare with the input
"""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from multiprocessing.pool import ThreadPool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mkds import analyze, emit, nds, symbols, versions          # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = 'arm-none-eabi-'


def read_rom(path):
    with open(path, 'rb') as f:
        image = f.read()
    name = versions.identify(hashlib.sha1(image).hexdigest())
    if name is None:
        sys.exit('%s: not a known release (see tools/mkds/versions.py)' % path)
    return name, image


def split(name, image, out):
    rom = nds.Rom.parse(image)
    table = symbols.load(os.path.join(ROOT, 'annotations'), name)
    shutil.rmtree(os.path.join(out, 'asm'), ignore_errors=True)
    stats = []
    for prog, cpu, sub in zip(analyze.programs(rom),
                              ('arm946e-s', 'arm7tdmi'), ('arm9', 'arm7')):
        folder = os.path.join(out, 'asm', sub)
        os.makedirs(folder)
        files = emit.Emitter(prog, table, cpu).write(folder)
        with open(os.path.join(folder, 'files.txt'), 'w') as f:
            f.write(''.join('%s\n' % p for _u, p in files))
        stats.append(prog)
    return rom, stats


def run(*args, cwd=None):
    done = subprocess.run(args, cwd=cwd, stderr=subprocess.PIPE, text=True)
    if done.returncode:
        sys.exit('%s failed:\n%s' % (args[0], done.stderr[-3000:]))


def assemble(job):
    folder, src, obj, cpu = job
    done = subprocess.run([TOOLS + 'as', '-mcpu=' + cpu, '-mthumb-interwork',
                           '-o', os.path.join('..', '..', 'obj', obj), src],
                          cwd=folder, stderr=subprocess.PIPE, text=True)
    return done.stderr if done.returncode else ''


def build(rom, out, jobs):
    """Assemble and link the source, then rebuild the image from the result."""
    obj = os.path.join(out, 'obj')
    shutil.rmtree(obj, ignore_errors=True)
    work = []
    for sub, cpu in (('arm9', 'arm946e-s'), ('arm7', 'arm7tdmi')):
        os.makedirs(os.path.join(obj, sub))
        folder = os.path.join(out, 'asm', sub)
        with open(os.path.join(folder, 'files.txt')) as f:
            for src in f.read().split():
                work.append((folder, src, os.path.join(
                    sub, src[:-2].replace(os.sep, '_') + '.o'), cpu))
    with ThreadPool(jobs) as pool:
        errors = [e for e in pool.imap_unordered(assemble, work) if e]
    if errors:
        sys.exit('assembly failed:\n' + '\n'.join(errors)[:3000])
    for sub, mods in (('arm9', rom.modules9 + rom.overlays),
                      ('arm7', rom.modules7)):
        folder = os.path.join(obj, sub)
        script = os.path.abspath(os.path.join(out, 'asm', sub, 'link.ld'))
        objs = sorted(f for f in os.listdir(folder) if f.endswith('.o'))
        # only the ARM9 can change state with blx
        blx = ['--use-blx'] if sub == 'arm9' else []
        run(TOOLS + 'ld', *blx, '--no-check-sections', '--no-warn-rwx-segments',
            '-T', script, '-o', 'program.elf', *objs, cwd=folder)
        for m in mods:
            run(TOOLS + 'objcopy', '-O', 'binary', '-j', '.' + m.name,
                'program.elf', m.name + '.bin', cwd=folder)
            with open(os.path.join(folder, m.name + '.bin'), 'rb') as f:
                new = f.read()
            if new != m.data:
                at = next((i for i in range(min(len(new), len(m.data)))
                           if new[i] != m.data[i]), min(len(new), len(m.data)))
                print('  %s differs at %08x (sizes %x, %x)' % (
                    m.name, m.base + at, len(new), len(m.data)))
            m.data = new
    return rom.build()


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument('action', choices=('split', 'build', 'verify'))
    ap.add_argument('rom', nargs='+')
    ap.add_argument('-o', '--out', default=os.path.join(ROOT, 'build'))
    ap.add_argument('-j', '--jobs', type=int, default=os.cpu_count())
    args = ap.parse_args()
    bad = 0
    for path in args.rom:
        name, image = read_rom(path)
        out = os.path.join(args.out, name)
        os.makedirs(out, exist_ok=True)
        if args.action == 'build':
            rom = nds.Rom.parse(image)
        else:
            rom, _ = split(name, image, out)
        if args.action == 'split':
            print('%s: source written to %s' % (name, os.path.join(out, 'asm')))
            continue
        result = build(rom, out, args.jobs)
        with open(os.path.join(out, name + '.nds'), 'wb') as f:
            f.write(result)
        same = result == image
        bad += not same
        print('%s: %s' % (name, 'identical to the input' if same
                          else 'DIFFERS from the input'))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
