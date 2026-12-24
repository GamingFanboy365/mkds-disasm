"""Write an analysed program as GNU assembler source.

Each module becomes a folder of source files cut at function boundaries, and
one linker script places them.  Everything that refers to an address does so
through a label, so names given in the annotations show up at every use.
"""
import os
import struct

from . import hardware
from .analyze import (ARM, CONT, POOL, TAB16, TAB32, THUMB, UNKNOWN)

FILE_SPAN = 0x8000              # aim for source files covering about 32 KB


class Emitter:
    def __init__(self, program, symbols, cpu):
        self.p, self.symbols, self.cpu = program, symbols, cpu
        self.labels = {u: {} for u in program.units}    # address -> name
        self.absolute = {}                              # name -> address
        self.local = {u: set() for u in program.units}
        self.xrefs = {u: {} for u in program.units}     # who calls a function

    # -- names -------------------------------------------------------------
    def default_name(self, unit, addr, what):
        prefix = '' if not unit.name.startswith('ov') else unit.name + '_'
        return '%s%s_%08x' % (prefix, what, addr)

    def label(self, unit, addr):
        """Name for an address in a module, creating a plain one if needed."""
        names = self.labels[unit]
        name = names.get(addr)
        if name is None:
            if addr in unit.funcs:
                what = 'sub'
            elif addr >= unit.end:
                what = 'bss'
            elif unit.kind[addr - unit.base] in (ARM, THUMB):
                what = 'loc'
            else:
                what = 'data'
            name = names[addr] = self.symbols.get((unit.name, addr)) or \
                self.default_name(unit, addr, what)
        return name

    def ref(self, addr, origin, exact=False):
        """Text for an address used in `origin`, or None if it is no label."""
        unit = self.p.resolve(addr, origin)
        if unit is None:
            return None
        if unit.is_raw(addr):
            return None if exact else self.outside(addr)
        if addr < unit.end and unit.kind[addr - unit.base] == CONT:
            at = addr
            while unit.kind[at - unit.base] == CONT:
                at -= 1
            return '%s + %d' % (self.label(unit, at), addr - at)
        return self.label(unit, addr)

    def is_thumb(self, addr, origin):
        unit = self.p.resolve(addr, origin)
        return unit is not None and unit.holds(addr) and \
            unit.kind[addr - unit.base] == THUMB

    def outside(self, addr):
        name = 'abs_%08x' % addr
        self.absolute[name] = addr
        return name

    # -- collecting labels -------------------------------------------------
    def collect(self):
        for unit in self.p.units:
            for addr in unit.funcs:
                self.label(unit, addr)
        for (name, addr), text in self.symbols.items():
            unit = self.p.by_name.get(name)
            if unit is not None and unit.spans(addr):
                self.labels[unit][addr] = text
        self.words = {}
        for unit in self.p.units:
            numbers = self.numbers(unit)
            func = None
            for addr, insn in self.p.instructions(unit):
                if addr in unit.funcs:
                    func = addr
                if insn.target is None:
                    continue
                if insn.kind == 'adr':
                    if unit.holds(insn.target):
                        self.ref(insn.target, unit)
                    continue
                dest = self.p.resolve(insn.target, unit)
                if dest is None:
                    self.outside(insn.target)
                else:
                    self.ref(insn.target, unit)
                    if insn.target in dest.funcs and func is not None:
                        self.xrefs[dest].setdefault(insn.target, set()).add(
                            (unit.name, func))
            for at in range(0, unit.size - 3, 4):
                k = unit.kind[at]
                if k in (ARM, THUMB, CONT, TAB16) or \
                        unit.is_raw(unit.base + at):
                    continue
                value = struct.unpack_from('<I', unit.data, at)[0]
                if any(a <= unit.base + at < b and low <= value <= high
                       for a, b, low, high in numbers):
                    continue
                text = self.pointer(value, unit, k)
                if text:
                    self.words[unit, unit.base + at] = text
            for at in range(0, unit.size, 2):
                if unit.kind[at] == TAB16 and unit.kind[at - 1] != TAB16:
                    self._table16(unit, unit.base + at)

    def numbers(self, unit):
        """(start, end, lowest, highest) of the blocks with plain numbers:
        each goes on to the next function or name in the annotations."""
        out = []
        for (module, addr), name in self.symbols.items():
            if module == unit.name and name in self.symbols.numbers:
                end = min((a for a in [*unit.funcs, *(
                    a for m, a in self.symbols if m == module)] if a > addr),
                    default=unit.end)
                out.append((addr, end, *self.symbols.numbers[name]))
        return out

    def pointer(self, value, unit, kind):
        """Symbolic text for a stored word if it is clearly an address."""
        dest = self.p.resolve(value, unit)
        if dest is None or dest.is_raw(value & ~1):
            return None
        if value >= dest.end:
            return self.label(dest, value)
        k = dest.kind[value - dest.base]
        if k in (ARM, THUMB, CONT):
            func = value & ~1
            if func not in dest.funcs or dest.funcs[func] != bool(value & 1):
                if kind == TAB32 and k == ARM:
                    return self.label(dest, value)
                return None
            return self.label(dest, func)   # the linker adds the state bit
        if kind == UNKNOWN and value & 3 and value & 0xFF == value >> 8 & 0xFF:
            return None                     # byte patterns, not addresses
        return self.label(dest, value)

    def _table16(self, unit, addr):
        """Entries are distances from the table (or just past its start)."""
        base = addr
        while unit.holds(addr) and unit.kind[addr - unit.base] == TAB16:
            if addr in unit.tables:
                base = addr
            bias = unit.tables[base]
            off = unit.half(addr)
            off -= (off & 0x8000) << 1
            self.words[unit, addr] = '%s - %s%s' % (
                self.label(unit, base + bias + off), self.label(unit, base),
                ' - 2' if bias == 2 else ' + 1')
            addr += 2

    # -- text --------------------------------------------------------------
    def cuts(self, unit):
        """Addresses where a new source file may begin."""
        far = []
        for addr, insn in self.p.instructions(unit):
            if insn.target is not None and unit.holds(insn.target) and (
                    insn.kind in ('load', 'adr', 'jump') or
                    insn.kind == 'branch' and insn.target not in unit.funcs):
                far.append((min(addr, insn.target), max(addr, insn.target)))
        for addr, bias in unit.tables.items():
            at = addr
            while unit.holds(at) and unit.kind[at - unit.base] == TAB16 and \
                    (at == addr or at not in unit.tables):
                off = unit.half(at)
                target = addr + bias + off - ((off & 0x8000) << 1)
                far.append((min(at, target), max(at, target)))
                at += 2
        far.sort()
        out, last, reach, i = [unit.base], unit.base, 0, 0
        for addr in sorted(unit.funcs):
            while i < len(far) and far[i][0] < addr:
                reach = max(reach, far[i][1])
                i += 1
            if addr - last >= FILE_SPAN and reach < addr and not addr & 3:
                out.append(addr)
                last = addr
        return out

    def write(self, folder):
        self.collect()
        files = []
        for unit in self.p.units:
            cuts = self.cuts(unit) + [unit.end]
            os.makedirs(os.path.join(folder, unit.name), exist_ok=True)
            for a, b in zip(cuts, cuts[1:]):
                path = os.path.join(unit.name, '%08x.s' % a)
                with open(os.path.join(folder, path), 'w') as f:
                    f.write('\n'.join(self.source(unit, a, b)) + '\n')
                files.append((unit, path))
        with open(os.path.join(folder, 'link.ld'), 'w') as f:
            f.write(self.linker_script(files))
        return files

    def source(self, unit, start, end):
        out = ['    .syntax unified', '    .cpu %s' % self.cpu,
               '    .section .%s, "ax", %%progbits' % unit.name, '    .arm']
        labels, kind, base = self.labels[unit], unit.kind, unit.base
        notes = self.symbols.notes
        addr, state = start, False

        def fmt(target):
            return self.ref(target, unit) or self.outside(target)

        while addr < end:
            k = kind[addr - base]
            name = labels.get(addr)
            if name is not None:
                is_func = addr in unit.funcs
                thumb = is_func and unit.funcs[addr]
                if is_func:
                    out.append('')
                    for line in notes.get(name, ()):
                        out.append('@ ' + line)
                    if thumb != state:
                        out.append('    .thumb' if thumb else '    .arm')
                        state = thumb
                    out.append('    .global ' + name)
                    out.append('    .thumb_func' if thumb else
                               '    .type %s, %%function' % name)
                else:
                    if k not in (ARM, THUMB):
                        for line in notes.get(name, ()):
                            out.append('@ ' + line)
                    if k not in (ARM, THUMB):
                        out.append('    .global ' + name)
                out.append(name + ':')
            if k in (ARM, THUMB):
                if state != (k == THUMB):
                    state = k == THUMB
                    out.append('    .thumb' if state else '    .arm')
                insn = unit.decode(addr, state, self.p.v5)
                if insn.kind == 'call' and insn.thumb_target and \
                        not self.is_thumb(insn.target, unit):
                    # The linker would take the target for ARM code: it is not
                    # in the source, or it is not certain which one is meant.
                    if state:
                        out.append('    .inst.n 0x%04x, 0x%04x @ bl 0x%08x' % (
                            unit.half(addr), unit.half(addr + 2), insn.target))
                    else:
                        out.append('    .inst 0x%08x @ blx 0x%08x' % (
                            unit.word(addr), insn.target))
                else:
                    out.append('    ' + insn.text(fmt))
                addr += insn.size
                continue
            mark = len(out)
            after = self.data(unit, addr, end, out)
            # labels that point into the middle of the item just written
            out[mark:mark] = [
                line for at in range(addr + 1, after) if at in labels
                for line in ('    .global ' + labels[at],
                             '    .set %s, . + %d' % (labels[at], at - addr))]
            addr = after
        return out

    def data(self, unit, addr, end, out):
        """Emit data up to the next label, one item per line where possible."""
        labels, base = self.labels[unit], unit.base
        k = unit.kind[addr - base]
        if k == UNKNOWN and not addr & 1 and addr + 2 <= end and \
                unit.half(addr) == 0x46C0 and \
                addr & 2 and unit.lo < addr < unit.hi:
            out.append('    .short 0x46c0 @ nop, fills up to a word')
            return addr + 2
        if k == TAB16:
            text = self.words.get((unit, addr))
            out.append('    .short ' + (text or '0x%04x' % unit.half(addr)))
            return addr + 2
        if not addr & 3 and addr + 4 <= end:
            text = self.words.get((unit, addr))
            if text:
                out.append('    .word ' + text)
                return addr + 4
        # a plain run: same class, no label, no pointer inside
        stop = addr + 1
        while stop < end and stop not in labels and \
                unit.kind[stop - base] == k and \
                not (not stop & 3 and (unit, stop) in self.words):
            stop += 1
        if k == POOL and not addr & 3 and stop - addr >= 4:
            value = unit.word(addr)
            note = hardware.describe(value, self.p.v5)
            out.append('    .word 0x%08x%s' % (
                value, ' @ ' + note if note else ''))
            return addr + 4
        blob = unit.data[addr - base:stop - base]
        n = text_length(blob)
        if n:
            out.append('    .asciz "%s"' % quote(blob[:n - 1]))
            return addr + n
        if not any(blob):
            out.append('    .space 0x%x' % len(blob))
            return stop
        # stop early where a string begins
        at = 4 - (addr & 3)
        while at < len(blob):
            if blob[at - 1] == 0 and text_length(blob[at:]) >= 6:
                stop = addr + at
                break
            at += 4
        while addr < stop:
            if not addr & 3 and stop - addr >= 4:
                words = []
                while stop - addr >= 4 and len(words) < 4:
                    words.append('0x%08x' % unit.word(addr))
                    addr += 4
                out.append('    .word ' + ', '.join(words))
            else:
                n = min(stop - addr, 4 - (addr & 3))
                out.append('    .byte ' + ', '.join(
                    '0x%02x' % b for b in
                    unit.data[addr - base:addr - base + n]))
                addr += n
        return addr

    def linker_script(self, files):
        out = ['OUTPUT_ARCH(arm)', 'SECTIONS', '{']
        for unit in self.p.units:
            out.append('    .%s 0x%08x : SUBALIGN(1)' % (unit.name, unit.base))
            out.append('    {')
            for u, path in files:
                if u is unit:
                    out.append('        %s(.%s)' % (
                        path[:-2].replace(os.sep, '_') + '.o', unit.name))
            out.append('    }')
        out.append('    /DISCARD/ : { *(.ARM.attributes) *(.text) *(.data) '
                   '*(.bss) }')
        out.append('}')
        for unit in self.p.units:
            for addr, name in sorted(self.labels[unit].items()):
                if addr >= unit.end:
                    out.append('%s = 0x%08x;' % (name, addr))
        for name, addr in sorted(self.absolute.items()):
            out.append('%s = 0x%08x;' % (name, addr))
        return '\n'.join(out) + '\n'


PRINTABLE = set(range(0x20, 0x7F)) | {9, 10, 13}


def text_length(blob):
    """Length including the final zero if the blob starts with a C string."""
    n = blob.find(b'\0')
    if n < 4 or not all(c in PRINTABLE for c in blob[:n]):
        return 0
    if n < 6 and sum(chr(c).isalpha() for c in blob[:n]) < 3:
        return 0
    return n + 1


def quote(blob):
    out = []
    for c in blob:
        ch = chr(c)
        if ch in '"\\':
            out.append('\\' + ch)
        elif c in (9, 10, 13):
            out.append({9: '\\t', 10: '\\n', 13: '\\r'}[c])
        else:
            out.append(ch)
    return ''.join(out)
