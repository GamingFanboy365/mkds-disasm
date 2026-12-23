#!/usr/bin/env python3
"""Record what a running game does, as evidence for the disassembly.

    trace.py cover ROM SCRIPT OUT.json [--arm7] [--no-reads]
    trace.py calls ROM SCRIPT OUT.json --addresses FILE
    trace.py watch ROM SCRIPT OUT.json ADDRESS[:SIZE]... [--reads]
    trace.py memory ROM SCRIPT OUTDIR

`cover` watches every instruction of every program module.  It needs a C
compiler (`cc`) for the callbacks.  The result tells which addresses were run
as ARM or Thumb code, which were read as data, and which were called, from
where, how often and with what r0-r3 the first time.

`calls` does the same for a list of function addresses (hexadecimal, one per
line, bit 0 ignored) without a compiler.

`watch` logs every instruction that writes (or reads) a few bytes of memory.

`memory` saves main memory at every mark of the script, for comparing.

A mark in the script starts a new phase, and results are kept per phase; the
part before the first mark is called "boot".
"""
import argparse
import ctypes
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from emu.session import CPU_REGS, Session                       # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ARM, THUMB, READ = 1, 2, 4
MAIN, MAIN_SIZE = 0x02000000, 0x400000


class Range(ctypes.Structure):
    _fields_ = [('base', ctypes.c_uint32), ('end', ctypes.c_uint32),
                ('cpu', ctypes.c_uint32), ('map', ctypes.c_void_p)]


class Edge(ctypes.Structure):
    _fields_ = [('site', ctypes.c_uint32), ('target', ctypes.c_uint32),
                ('count', ctypes.c_uint32), ('frame', ctypes.c_uint32),
                ('seq', ctypes.c_uint32), ('args', ctypes.c_uint32 * 4)]


def hx(v):
    return '%08x' % v


def runs(flags, base, bit):
    """[start, end) address pairs of the halfwords that have a flag set."""
    out, start = [], None
    # one byte per halfword, 0 or 1, so that whole stretches can be searched
    line = flags.translate(bytes(1 if v & bit else 0 for v in range(256)))
    at = line.find(1)
    while at >= 0:
        end = line.find(0, at)
        if end < 0:
            end = len(line)
        out.append((base + at * 2, base + end * 2))
        at = line.find(1, end)
    return out


SETTLE = 120            # frames to wait for an overlay to finish loading


class Coverage:
    def __init__(self, session, arm7=False, reads=True):
        self.s = s = session
        if not s.cpu:
            raise SystemExit('cover: cannot see the registers in this build '
                             'of the emulator; use calls instead')
        self.lib = self._compile(s)
        self.modules = {m.name: m for m in s.rom.overlays + s.rom.modules9
                        + (s.rom.modules7 if arm7 else [])
                        if m.name != 'dtcm'}
        # main memory as one range up to the end of the last overlay, then
        # the blocks that live elsewhere
        cpu7 = {m.name for m in s.rom.modules7}
        spans = [[m.base, m.end + 1 & ~1, int(m.name in cpu7)]
                 for m in self.modules.values()]
        spans.sort()
        merged = [spans[0]]
        for base, end, cpu in spans[1:]:
            last = merged[-1]
            if base <= last[1] + 0x40000 and cpu == last[2]:
                last[1] = max(last[1], end)
            else:
                merged.append([base, end, cpu])
        self.maps = []
        table = (Range * 16).in_dll(self.lib, 'ranges')
        for i, (base, end, cpu) in enumerate(merged):
            buf = ctypes.create_string_buffer((end - base) // 2 + 2)
            table[i] = Range(base, end, cpu, ctypes.addressof(buf))
            self.maps.append((base, end, buf))
        ctypes.c_int.in_dll(self.lib, 'range_count').value = len(merged)
        self.edges = (Edge * (1 << 17)).in_dll(self.lib, 'edges')
        self.frame = ctypes.c_uint32.in_dll(self.lib, 'frame')
        self.quiet = ctypes.c_int.in_dll(self.lib, 'quiet')
        ctypes.c_uint32.in_dll(self.lib, 'entry').value = s.rom.entry9
        regs = (ctypes.c_void_p * 2).in_dll(self.lib, 'regs')
        for i, name in enumerate(('NDS_ARM9', 'NDS_ARM7')):
            regs[i] = 4 * CPU_REGS + ctypes.addressof(
                ctypes.c_uint32.in_dll(s.lib, name))
        self.phase, self.stale = 'boot', 0
        self.now = s.loaded()
        self.modes = {}                 # phase -> module -> bytes of flags
        self.functions = {}             # (module, address) -> facts
        self.calls = {}                 # (module, site, module, target) -> n
        self.loads = [(s.frame, self.now)]
        for base, end, cpu in merged:
            s.lib.desmume_memory_register_exec(base, end - base,
                                               self.lib.on_exec)
            if reads:
                s.lib.desmume_memory_register_read(base, end - base,
                                                   self.lib.on_read)
        # overlays replace each other: put aside what was seen so far as soon
        # as the first word of one is overwritten
        for base in {m.base for m in s.rom.overlays}:
            s.on_write(base, self._overwritten, 4)
        s.on_frame.append(self._frame)
        s.on_mark.append(self._mark)

    @staticmethod
    def _compile(s):
        lib = os.path.join(s._tmp, 'cover.so')
        try:
            subprocess.run([os.environ.get('CC', 'cc'), '-O2', '-shared',
                            '-fPIC', '-o', lib, os.path.join(HERE, 'cover.c')],
                           check=True)
        except (OSError, subprocess.CalledProcessError) as e:
            raise SystemExit('cover: needs a C compiler (%s)' % e)
        return ctypes.CDLL(lib)

    def _overwritten(self, address, size):
        if self.stale != SETTLE:        # once a frame
            self.flush()
            self.stale = SETTLE

    def _frame(self, frame):
        self.frame.value = frame
        if self.stale:
            self.quiet.value = 1
            now = self.s.loaded()
            self.quiet.value = 0
            if now != self.now:
                self.now = now
                self.loads.append((frame, now))
            self.stale -= 1

    def _mark(self, name):
        self.flush()
        self.phase = name

    def owner(self, address):
        for m in self.modules.values():
            if m.base <= address < m.end and (
                    m.name[:2] != 'ov' or m.name in self.now):
                return m.name
        return None

    def flush(self):
        mode = self.modes.setdefault(self.phase, {})
        for m in self.modules.values():
            if m.name[:2] == 'ov' and m.name not in self.now:
                continue
            for base, end, buf in self.maps:
                if base <= m.base < end:
                    at = (m.base - base) // 2
                    seen = buf.raw[at:at + (len(m.data) + 1) // 2]
                    old = mode.get(m.name)
                    if old:
                        n = len(seen)
                        seen = (int.from_bytes(seen, 'little') | int.
                                from_bytes(old, 'little')).to_bytes(n,
                                                                    'little')
                    mode[m.name] = seen
        for e in sorted((e for e in self.edges if e.count),
                        key=lambda e: e.seq):
            target = e.target & ~1
            to, frm = self.owner(target), self.owner(e.site)
            if to is None:
                continue
            f = self.functions.setdefault((to, target), dict(
                thumb=e.target & 1, count=0, frame=e.frame,
                caller=hx(e.site), args=[hx(v) for v in e.args], phases=[]))
            f['count'] += e.count
            if self.phase not in f['phases']:
                f['phases'].append(self.phase)
            key = frm or '?', e.site, to, target
            self.calls[key] = self.calls.get(key, 0) + e.count
        self.lib.clear()

    def report(self):
        self.flush()
        total = {}
        phases = {}
        for phase, mods in self.modes.items():
            phases[phase] = {}
            for name, flags in mods.items():
                phases[phase][name] = [
                    (hx(a), hx(b)) for a, b in
                    runs(flags, self.modules[name].base, ARM | THUMB)]
                old = total.get(name, bytes(len(flags)))
                total[name] = bytes(a | b for a, b in zip(flags, old))
        modules = {}
        for name, flags in total.items():
            base = self.modules[name].base
            modules[name] = dict(
                base=hx(base), size=len(self.modules[name].data),
                arm=[(hx(a), hx(b)) for a, b in runs(flags, base, ARM)],
                thumb=[(hx(a), hx(b)) for a, b in runs(flags, base, THUMB)],
                read=[(hx(a), hx(b)) for a, b in runs(flags, base, READ)],
                functions={hx(a): f for (m, a), f in
                           sorted(self.functions.items()) if m == name})
        return dict(
            version=self.s.version, frames=self.s.frame, marks=self.s.marks,
            overlays=self.loads, modules=modules, phases=phases,
            lost=ctypes.c_uint32.in_dll(self.lib, 'lost').value,
            calls=[(a, hx(s), b, hx(t), n) for (a, s, b, t), n in
                   sorted(self.calls.items())])


def trace_calls(session, addresses):
    """Count calls of the given functions, with the first caller and r0-r3."""
    found, phase = {}, ['boot']

    def hit(address, size):
        f = found.get(address)
        if f is None:
            r = session.regs()
            f = found[address] = dict(
                thumb=int(size == 2), count=0, frame=session.frame,
                caller_lr=hx(r[14]), args=[hx(v) for v in r[:4]], phases=[])
        f['count'] += 1
        if phase[0] not in f['phases']:
            f['phases'].append(phase[0])

    for a in addresses:
        session.on_exec(a & ~1, hit)
    session.on_mark.append(lambda name: phase.__setitem__(0, name))
    return lambda: dict(
        version=session.version, frames=session.frame, marks=session.marks,
        functions={hx(a): f for a, f in sorted(found.items())},
        never=[hx(a & ~1) for a in addresses if a & ~1 not in found])


def trace_watch(session, spots, reads=False):
    """Log accesses, grouped by instruction."""
    log, phase = {}, ['boot']

    def hit(kind):
        def call(address, size):
            regs = session.regs()
            key = kind, session.pc(), address
            e = log.get(key)
            if e is None:
                e = log[key] = dict(
                    kind=kind, pc=hx(key[1]), address=hx(address), size=size,
                    count=0, first_frame=session.frame, lr=hx(regs[14]),
                    regs=[hx(v) for v in regs[:13]], phases=[])
            e['count'] += 1
            e['last_frame'] = session.frame
            if phase[0] not in e['phases']:
                e['phases'].append(phase[0])
        return call

    for address, size in spots:
        session.on_write(address, hit('write'), size)
        if reads:
            session.on_read(address, hit('read'), size)
    session.on_mark.append(lambda name: phase.__setitem__(0, name))
    return lambda: dict(
        version=session.version, frames=session.frame, marks=session.marks,
        accesses=sorted(log.values(), key=lambda e: e['first_frame']),
        values={hx(a): session.read(a, n).hex() for a, n in spots})


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest='what', required=True)
    for what in ('cover', 'calls', 'watch', 'memory'):
        p = sub.add_parser(what)
        p.add_argument('rom')
        p.add_argument('script')
        p.add_argument('out')
        if what == 'cover':
            p.add_argument('--arm7', action='store_true',
                           help='also watch the ARM7 program')
            p.add_argument('--no-reads', action='store_true',
                           help='do not note which addresses are read')
        elif what == 'calls':
            p.add_argument('--addresses', required=True, metavar='FILE')
        elif what == 'watch':
            p.add_argument('spots', nargs='+', metavar='ADDRESS[:SIZE]')
            p.add_argument('--reads', action='store_true')
    args = ap.parse_args()

    out = args.out if args.what == 'memory' else \
        os.path.dirname(args.out) or '.'
    s = Session(args.rom, out)
    if args.what == 'memory':
        def dump(name):
            os.makedirs(out, exist_ok=True)
            with open(os.path.join(out, name + '.bin'), 'wb') as f:
                f.write(s.read(MAIN, MAIN_SIZE))
        s.on_mark.append(dump)
        s.play(args.script)
        return
    if args.what == 'cover':
        report = Coverage(s, args.arm7, not args.no_reads).report
    elif args.what == 'calls':
        with open(args.addresses) as f:
            report = trace_calls(s, [int(w, 16) for w in f.read().split()])
    else:
        report = trace_watch(s, [
            (int(a, 16), int(n or '4', 0)) for a, _, n in
            (t.partition(':') for t in args.spots)], args.reads)
    s.play(args.script)
    with open(args.out, 'w') as f:
        json.dump(report(), f, separators=(',', ':'))


if __name__ == '__main__':
    main()
