"""Separate code from data in one processor's program.

Code is followed from places that are certainly code (the entry point, the
overlay initialisers, every call found on the way).  What remains between the
functions found is then tried as code too: compiled functions sit back to back,
so a gap that decodes cleanly from its first instruction to a proper end is a
function nothing calls directly.  Pointers stored in data supply further
starting points.  Every byte ends up in exactly one class.
"""
import struct

from . import armdis

# byte classes
UNKNOWN, ARM, THUMB, CONT, POOL, TAB16, TAB32 = range(7)

PUSH_MASK, PUSH = 0xFFFF0000, 0xE92D0000        # stmdb sp!, {...}
BX_LR = 0xE12FFF1E


class Unit:
    """A module together with what is known about each of its bytes."""

    def __init__(self, module):
        self.mod = module
        self.name, self.base, self.data = module.name, module.base, module.data
        self.size = len(module.data)
        self.end = self.base + self.size
        self.bss_end = self.end + module.bss
        self.kind = bytearray(self.size)
        self.funcs = {}             # address -> Thumb state?
        self.raw = []               # ranges that must not be interpreted
        self.why = {}               # function address -> how it was found
        self.jumps = set()          # places reached by `bl` used as a jump
        self.ends = set()           # unreached ends of functions
        self.tables = {}            # Thumb jump table -> offset bias
        self.lo, self.hi = self.end, self.base      # extent of known code

    def __repr__(self):
        return self.name

    def word(self, addr):
        return struct.unpack_from('<I', self.data, addr - self.base)[0]

    def half(self, addr):
        return struct.unpack_from('<H', self.data, addr - self.base)[0]

    def holds(self, addr):
        return self.base <= addr < self.end

    def spans(self, addr):
        return self.base <= addr < self.bss_end

    def is_raw(self, addr):
        return any(a <= addr < b for a, b in self.raw)

    def decode(self, addr, thumb, v5):
        if thumb:
            nxt = self.half(addr + 2) if addr + 4 <= self.end else None
            return armdis.decode_thumb(self.half(addr), addr, nxt, v5)
        return armdis.decode_arm(self.word(addr), addr, v5)


class Trial:
    """The result of following one function without recording it yet."""
    __slots__ = ('insns', 'pools', 'tables', 'calls', 'tails', 'bad', 'end',
                 'thumb')

    def __init__(self):
        self.insns, self.pools, self.tables = {}, {}, {}
        self.calls, self.tails = [], []
        self.bad = None
        self.end = 0
        self.thumb = False


class Program:
    def __init__(self, modules, v5, seeds=(), raw=(), hints=()):
        self.units = [Unit(m) for m in modules]
        self.v5 = v5
        self.by_name = {u.name: u for u in self.units}
        for name, a, b in raw:
            self.by_name[name].raw.append((a, b))
        self.exclusive = {}
        for u in self.units:
            self.exclusive[u] = {
                o for o in self.units if o is not u and u.mod.info.get('num')
                is not None and o.mod.info.get('num') is not None
                and o.base < u.bss_end and u.base < o.bss_end}
        self.notes = []
        self.queue = []
        for name, addr, thumb, why in seeds:
            self.seed(self.by_name[name], addr, thumb, why)
        self.hints = list(hints)

    # -- addresses ---------------------------------------------------------
    def resolve(self, addr, origin):
        """The unit an address refers to when it is used inside `origin`."""
        if origin.spans(addr):
            return origin
        found = [u for u in self.units
                 if u.spans(addr) and u not in self.exclusive[origin]]
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            # overlays sharing the address: only a function start can decide
            exact = [u for u in found if addr & ~1 in u.funcs]
            if len(exact) == 1:
                return exact[0]
        return None

    def candidates(self, addr, origin):
        if origin.spans(addr):
            return [origin]
        return [u for u in self.units
                if u.spans(addr) and u not in self.exclusive[origin]]

    # -- following code ----------------------------------------------------
    def seed(self, unit, addr, thumb, why):
        if unit.holds(addr) and not unit.is_raw(addr) and addr not in unit.funcs:
            unit.funcs[addr] = thumb
            unit.why[addr] = why
            self.queue.append((unit, addr, thumb))

    def follow(self, unit, start, thumb):
        trial = Trial()
        trial.thumb = thumb
        insns, kind, base = trial.insns, unit.kind, unit.base
        want = THUMB if thumb else ARM
        step = 2 if thumb else 4
        todo = [start]
        while todo:
            addr = todo.pop()
            prev = None
            while addr not in insns:
                if addr & (step - 1) or not unit.holds(addr) or \
                        unit.is_raw(addr) or addr + step > unit.end:
                    trial.bad = trial.bad or (addr, 'leaves the module')
                    break
                k = kind[addr - base]
                if k == want:
                    break               # joins code already recorded
                if k != UNKNOWN:
                    trial.bad = trial.bad or (addr, 'runs into other data')
                    break
                insn = unit.decode(addr, thumb, self.v5)
                if insn is None:
                    trial.bad = trial.bad or (addr, 'not an instruction')
                    break
                insns[addr] = insn
                nxt = addr + insn.size
                if insn.kind == 'load' or insn.kind == 'jump' and \
                        insn.mnem.startswith('ldr') and insn.target:
                    trial.pools[insn.target] = max(
                        trial.pools.get(insn.target, 0), _load_size(insn.mnem))
                elif insn.kind == 'call':
                    trial.calls.append((insn.target, insn.thumb_target))
                elif insn.kind == 'branch':
                    t = insn.target
                    if t in unit.funcs or not unit.holds(t) or \
                            (t < start and t not in insns):
                        trial.tails.append((t, insn.thumb_target))
                    else:
                        todo.append(t)
                elif insn.kind == 'jump':
                    table = self._switch(unit, insn, insns, prev, thumb)
                    if table:
                        size, width, targets = table
                        if width:
                            trial.tables[nxt if thumb else addr + 8] = \
                                (size, width)
                        todo.extend(targets)
                if nxt > trial.end:
                    trial.end = nxt
                if insn.ends and not (prev is not None and prev.mnem == 'mov'
                                      and prev.ops == 'lr, pc'):
                    break
                prev = insn
                addr = nxt
        return trial

    def _switch(self, unit, insn, insns, prev, thumb):
        """Recognise the compiler's jump tables; returns (size, width, targets)."""
        if thumb and insn.mnem == 'bx' and prev is not None and \
                prev.mnem == 'add' and prev.ops == insn.ops + ', pc':
            bias = -1               # add rN, pc / bx rN / table, state bit set
        elif insn.mnem.startswith(('add', 'ldr')) and \
                insn.ops.startswith('pc,'):
            bias = 2                # add pc, rN / table
        else:
            return None
        if not thumb and insn.cond in (5, 10) and insn.ops.startswith('pc, pc,') \
                and insn.ops.endswith('lsl #2'):
            # Only the lower end is checked here (addpl, addge); values past
            # the upper end were sorted out before.  The branches run up to
            # the first place that they or a branch just before lead to.
            at = insn.addr + 8
            first = min([p.target for a, p in insns.items()
                         if insn.addr - 24 <= a < insn.addr
                         and p.kind == 'branch' and p.target >= at],
                        default=unit.end)
            word = unit.word(insn.addr + 4)
            while at < first and at + 4 <= unit.end and \
                    (word >> 24 == 0xEA or word == BX_LR):
                target = unit.decode(at - 4, False, self.v5).target
                if target is not None and target >= at:
                    first = min(first, target)
                if at < first:
                    word = unit.word(at)
                    at += 4
            limit = (at - insn.addr - 8) // 4
            return 4 * limit, 0, [insn.addr + 8 + 4 * i for i in range(limit)]
        limit = None
        back = insn.addr
        bounded = not thumb         # Thumb: the compare before the branch
        for _ in range(16):
            back -= 2 if thumb else 4
            p = insns.get(back)
            if p is None:
                if thumb:
                    continue
                break
            if p.mnem in ('bhi', 'bls', 'bgt', 'ble'):
                bounded = True
            elif bounded and p.mnem == 'cmp' and '#' in p.ops:
                limit = int(p.ops.rsplit('#', 1)[1], 0)
                break
        if limit is None and thumb:
            # no single bound: the table ends where its first case begins
            at, limit = insn.addr + 2, -1
            first = min([p.target for p in insns.values()
                         if p.kind == 'branch' and p.target >= at],
                        default=unit.end)
            while at + 2 * (limit + 1) < first and limit < 0x400:
                limit += 1
                off = unit.half(at + 2 * limit)
                off -= (off & 0x8000) << 1
                target = at + bias + off
                if not unit.holds(target) or target & 1:
                    return None
                if target > at:
                    first = min(first, target)
        if limit is None or limit > 0x400:
            return None
        if not thumb:
            if insn.cond == 9:
                limit += 1
            elif insn.cond != 3:
                return None
            at = insn.addr + 8
            if insn.mnem.startswith('add') and insn.ops.endswith('lsl #2') \
                    and insn.ops.startswith('pc, pc,'):
                return 4 * limit, 0, [at + 4 * i for i in range(limit)]
            if insn.mnem.startswith('ldr') and '[pc, r' in insn.ops:
                words = [unit.word(at + 4 * i) for i in range(limit)]
                if all(unit.holds(w) and not w & 3 for w in words):
                    return 4 * limit, 4, words
            return None
        if insn.mnem in ('add', 'bx'):
            at = insn.addr + 2
            limit += 1
            if at + 2 * limit > unit.end:
                return None
            offs = [unit.half(at + 2 * i) for i in range(limit)]
            offs = [o - 0x10000 if o & 0x8000 else o for o in offs]
            targets = [at + bias + o for o in offs]
            if all(unit.holds(t) and not t & 1 for t in targets):
                unit.tables[at] = bias
                return 2 * limit, 2, targets
        return None

    def record(self, unit, start, trial, why):
        kind, base = unit.kind, unit.base
        if trial.insns:
            unit.lo = min(unit.lo, min(trial.insns))
            unit.hi = max(unit.hi, trial.end)
        for addr, insn in trial.insns.items():
            at = addr - base
            kind[at] = THUMB if trial.thumb else ARM
            for i in range(1, insn.size):
                kind[at + i] = CONT
        for addr, size in trial.pools.items():
            for i in range(size):
                at = addr + i - base
                if 0 <= at < unit.size and kind[at] == UNKNOWN:
                    kind[at] = POOL
                    if addr + i >= unit.hi and addr - unit.hi < 0x1000:
                        unit.hi = addr + i + 1
        for addr, (size, width) in trial.tables.items():
            for i in range(size):
                at = addr + i - base
                if kind[at] == UNKNOWN:
                    kind[at] = TAB16 if width == 2 else TAB32
        for target, thumb in trial.calls + trial.tails:
            hits = self.candidates(target, unit)
            hits = [u for u in hits if u.holds(target)]
            if len(hits) == 1:
                self.seed(hits[0], target, thumb, 'call')
            elif len(hits) > 1:
                self.notes.append(
                    ('ambiguous', unit.name, start, target, thumb))

    def drain(self):
        while self.queue:
            unit, addr, thumb = self.queue.pop()
            k = unit.kind[addr - unit.base]
            if k == (THUMB if thumb else ARM):
                continue
            trial = self.follow(unit, addr, thumb)
            if trial.bad:
                self.notes.append(('stopped', unit.name, addr) + trial.bad)
            self.record(unit, addr, trial, unit.why.get(addr))

    # -- filling in --------------------------------------------------------
    def try_function(self, unit, addr, why, thumb_first=False):
        """Accept addr as a function if it decodes cleanly to its end."""
        modes = []
        if not addr & 3 and addr + 4 <= unit.end and \
                unit.word(addr) >> 28 == 0xE:
            modes.append(False)
        modes.append(True)
        if thumb_first and not (
                modes[0] is False and addr + 8 <= unit.end
                and unit.word(addr + 4) >> 28 == 0xE):
            modes.sort(reverse=True)
        for thumb in modes:
            trial = self.follow(unit, addr, thumb)
            if trial.bad or not trial.insns:
                continue
            if any(not self.candidates(t, unit)
                   for t, _thumb in trial.calls + trial.tails):
                continue                # no code goes to nowhere
            if thumb and not self._plausible(unit, addr, trial):
                continue
            unit.funcs[addr] = thumb
            unit.why[addr] = why
            self.record(unit, addr, trial, why)
            self.drain()
            return True
        return False

    @staticmethod
    def _plausible(unit, addr, trial):
        """Zero and small numbers also read as Thumb: ask for more evidence."""
        first = unit.half(addr)
        if first in (0, 0xFFFF):
            return False
        if first >> 8 == 0xBE:
            return False        # a breakpoint: in fact a table of bytes
        text = [i.kind for i in trial.insns.values()]
        return first >> 9 == 0x5A or first & 0xFF80 == 0xB080 or \
            len(text) <= 12 and 'jump' in text or 'call' in text or \
            len(text) >= 4 and 'jump' in text

    def fill(self, unit, limit=None, grow=True):
        """Try every gap between known functions, then beyond the last one."""
        found = 0
        addr = unit.lo
        last_thumb = False
        while addr < unit.end:
            at = unit.kind.find(UNKNOWN, addr - unit.base)
            if at < 0:
                break
            addr = unit.base + at
            hi = unit.hi
            if addr >= hi and not grow:
                break
            back = at - 1
            while back >= 0 and unit.kind[back] not in (ARM, THUMB):
                back -= 1
                if at - back > 0x400:
                    break
            else:
                last_thumb = back >= 0 and unit.kind[back] == THUMB
            start = addr + (addr & 1)
            if start >= unit.end:
                break
            if not start & 2 and start + 4 <= unit.end and \
                    unit.word(start) == 0:
                addr = start + 4
                continue
            if (start & 2 or last_thumb) and start + 2 <= unit.end and \
                    unit.half(start) == 0:
                addr = start + 2
                continue
            if not unit.is_raw(start) and \
                    self.try_function(unit, start, 'gap', last_thumb):
                found += 1
                continue
            if addr >= hi:
                break                   # data begins here
            addr = start + (2 if last_thumb or start & 2 else 4)
        return found

    def pointers(self):
        """Function starting points stored in data and literal pools."""
        found = 0
        for origin in self.units:
            for at in range(0, origin.size - 3, 4):
                if origin.kind[at] in (ARM, THUMB, CONT):
                    continue
                if origin.is_raw(origin.base + at):
                    continue
                value = struct.unpack_from('<I', origin.data, at)[0]
                hits = [u for u in self.candidates(value & ~1, origin)
                        if u.holds(value & ~1)]
                if len(hits) != 1:
                    continue
                unit, addr, thumb = hits[0], value & ~1, bool(value & 1)
                if addr in unit.funcs or unit.is_raw(addr):
                    continue
                if not thumb and addr & 3:
                    continue
                k = unit.kind[addr - unit.base]
                inside = unit.lo <= addr < unit.hi
                if k == (THUMB if thumb else ARM):
                    if self._follows_end(unit, addr, thumb):
                        unit.funcs[addr] = thumb
                        unit.why[addr] = 'pointer'
                        found += 1
                    continue
                if k != UNKNOWN:
                    continue
                if thumb:
                    if not inside or unit.half(addr) >> 9 != 0x5A:
                        continue
                elif addr + 4 > unit.end or unit.word(addr) >> 28 != 0xE or \
                        not inside and unit.word(addr) & PUSH_MASK != PUSH:
                    continue
                trial = self.follow(unit, addr, thumb)
                if trial.bad:
                    continue
                unit.funcs[addr] = thumb
                unit.why[addr] = 'pointer'
                self.record(unit, addr, trial, 'pointer')
                self.drain()
                found += 1
        return found

    def shared_calls(self):
        """Calls to an address that several overlays occupy.

        Only one of them can be meant.  If a single candidate has, or can
        have, a function starting there, that is the one."""
        found, rest = 0, []
        for note in self.notes:
            if note[0] != 'ambiguous':
                rest.append(note)
                continue
            _tag, name, _at, target, thumb = note
            hits = [u for u in self.candidates(target, self.by_name[name])
                    if u.holds(target)]
            known = [u for u in hits if u.funcs.get(target) == thumb]
            if known:
                continue
            fits = [u for u in hits
                    if u.kind[target - u.base] == UNKNOWN
                    and not self.follow(u, target, thumb).bad]
            if len(fits) == 1:
                self.seed(fits[0], target, thumb, 'call')
                self.drain()
                found += 1
            else:
                rest.append(note)
        self.notes = rest
        return found

    def _follows_end(self, unit, addr, thumb):
        """Whether the instruction before addr can never run into it."""
        at = addr - unit.base - 1
        while at >= 0 and unit.kind[at] == CONT:
            at -= 1
        if at < 0 or unit.kind[at] in (POOL, TAB16, TAB32, UNKNOWN):
            return True
        insn = unit.decode(unit.base + at, unit.kind[at] == THUMB, self.v5)
        return insn is None or insn.ends

    def run(self):
        self.drain()
        for name, addr, thumb in self.hints:
            self.seed(self.by_name[name], addr, thumb, 'hint')
        self.drain()
        for unit in self.units:
            # an overlay's code starts at its first byte
            if unit.mod.info.get('num') is not None:
                self.try_function(unit, unit.base, 'start of overlay')
        for _ in range(8):
            n = self.shared_calls()
            n += sum(self.fill(u) for u in self.units)
            n += self.pointers()
            if not n:
                break
        self.long_jumps()
        self.unreached_ends()
        return self

    def unreached_ends(self):
        """Take back functions that are only the end of the one before.

        Behind an endless loop the compiler still writes the function's exit,
        and hand-written routines share their ends or jump into the middle of
        an unrolled loop.  Nothing refers to such a piece.  It shows by being
        run into, or by releasing stack that it never reserved."""
        used = {}
        for unit in self.units:
            for _addr, insn in self.instructions(unit):
                if insn.kind in ('call', 'branch'):
                    used.setdefault(insn.target, set()).add(unit)
            for at in range(0, unit.size - 3, 4):
                if unit.kind[at] not in (ARM, THUMB, CONT):
                    word = struct.unpack_from('<I', unit.data, at)[0]
                    used.setdefault(word & ~1, set()).add(unit)
        for unit in self.units:
            for addr in sorted(unit.funcs):
                why = unit.why.get(addr)
                if why == 'pointer':
                    # a number that only looks like an address of the program
                    if not self._after_branch(unit, addr):
                        continue
                elif why != 'gap' or \
                        any(unit in self.candidates(addr, origin)
                            for origin in used.get(addr, ())):
                    continue
                if not self._same_code_before(unit, addr):
                    continue
                if self._runs_into(unit, addr) or \
                        self._frees_foreign_stack(unit, addr):
                    thumb = unit.funcs.pop(addr)
                    if unit.kind[addr - unit.base - 1] == UNKNOWN:
                        self._forget(unit, addr, thumb)     # it was data
                    else:
                        unit.ends.add(addr)

    def _forget(self, unit, addr, thumb):
        while unit.holds(addr) and \
                unit.kind[addr - unit.base] == (THUMB if thumb else ARM):
            insn = unit.decode(addr, thumb, self.v5)
            for i in range(insn.size):
                unit.kind[addr - unit.base + i] = UNKNOWN
            addr += insn.size
            if insn.ends:
                break

    def _before(self, unit, addr):
        at = addr - unit.base - 1
        while at >= 0 and unit.kind[at] == CONT:
            at -= 1
        return at

    def _same_code_before(self, unit, addr):
        """Whether the last code before addr has its instruction set."""
        at = self._before(unit, addr)
        stop = max(at - 0x400, 0)
        while at > stop and unit.kind[at] in (POOL, TAB16, TAB32, UNKNOWN):
            at -= 1
        if unit.kind[at] == CONT:
            at = self._before(unit, unit.base + at)
        return at >= 0 and \
            unit.kind[at] == (THUMB if unit.funcs[addr] else ARM)

    def _after_branch(self, unit, addr):
        """Whether a plain branch, as in a jump table, comes just before."""
        at = self._before(unit, addr)
        if at < 0 or unit.kind[at] not in (ARM, THUMB):
            return False
        insn = unit.decode(unit.base + at, unit.kind[at] == THUMB, self.v5)
        return insn.kind == 'branch' and insn.ends and \
            self._frees_foreign_stack(unit, addr)

    def _frees_foreign_stack(self, unit, start):
        """Whether some way from start pops what start never pushed."""
        thumb = unit.funcs[start]
        want = THUMB if thumb else ARM
        todo, seen = [start], set()
        while todo and len(seen) < 2000:
            addr = todo.pop()
            while addr not in seen and unit.holds(addr) and \
                    unit.kind[addr - unit.base] == want:
                seen.add(addr)
                insn = unit.decode(addr, thumb, self.v5)
                name, ops = insn.mnem, insn.ops
                if name == 'push' or name.startswith('stm') and \
                        ops.startswith('sp!') or \
                        name.startswith('sub') and ops.startswith('sp, sp'):
                    break               # keeps a frame of its own
                if name.startswith(('pop', 'ldm')) and \
                        (name.startswith('pop') or ops.startswith('sp!')) or \
                        name.startswith('add') and ops.startswith('sp, sp'):
                    return True
                if insn.kind == 'branch' and insn.target is not None and \
                        insn.target not in unit.funcs:
                    todo.append(insn.target)
                if insn.ends:
                    break
                addr += insn.size
        return False

    def _runs_into(self, unit, addr):
        at = self._before(unit, addr)
        if at < 0 or unit.kind[at] not in (ARM, THUMB):
            return False
        insn = unit.decode(unit.base + at, unit.kind[at] == THUMB, self.v5)
        return not insn.ends or insn.kind == 'jump' and \
            insn.mnem == 'add' and insn.ops.startswith('pc, pc')

    def long_jumps(self):
        """Take back functions that are really parts of a bigger one.

        Thumb branches reach 2 KB; in larger functions the compiler uses `bl`
        as a plain jump.  Its target is then also a switch case, or the code
        before it runs straight into it."""
        for unit in self.units:
            inside = set()
            for at, bias in unit.tables.items():
                addr = at
                while unit.holds(addr) and unit.kind[addr - unit.base] == \
                        TAB16 and (addr == at or addr not in unit.tables):
                    off = unit.half(addr)
                    inside.add(at + bias + off - ((off & 0x8000) << 1))
                    addr += 2
            for addr, thumb in sorted(unit.funcs.items()):
                if thumb and (addr in inside or
                              not self._follows_end(unit, addr, True)):
                    del unit.funcs[addr]
                    unit.jumps.add(addr)

    def instructions(self, unit, start=None, end=None):
        kind, base = unit.kind, unit.base
        at = (start or base) - base
        stop = (end or unit.end) - base
        while at < stop:
            k = kind[at]
            if k == ARM or k == THUMB:
                insn = unit.decode(base + at, k == THUMB, self.v5)
                yield base + at, insn
                at += insn.size
            else:
                at += 1


def _load_size(mnem):
    if mnem.startswith('ldrd'):
        return 8
    if mnem.startswith(('ldrh', 'ldrsh')):
        return 2
    if mnem.startswith(('ldrb', 'ldrsb')):
        return 1
    return 4


def programs(rom):
    """Both processors' programs of a parsed cartridge image, analysed."""
    main = rom.modules9[0]
    raw = []
    if main.base & 0x3FFF == 0:
        # the program starts the image's protected area, whose first 2 KB
        # are stored encrypted for the card protocol
        raw.append(('arm9', main.base, main.base + 0x800))
    seeds = [('arm9', rom.entry9, False, 'entry')]
    if rom.autoload_done9:
        seeds.append(('arm9', rom.autoload_done9, False, 'entry'))
    for ov in rom.overlays:
        for p in range(ov.info['init'], ov.info['init_end'], 4):
            f = struct.unpack_from('<I', ov.data, p - ov.base)[0]
            if f:
                seeds.append((ov.name, f & ~1, bool(f & 1), 'overlay init'))
    if rom.params_at is not None:
        # start-up parameters: data in the middle of start-up code
        at = main.base + rom.params_at
        raw.append(('arm9', at, at + 0x24))
    p9 = Program(rom.modules9 + rom.overlays, True, seeds, raw)
    seeds = [('arm7', rom.entry7, False, 'entry')]
    if rom.autoload_done7:
        seeds.append(('arm7', rom.autoload_done7, False, 'entry'))
    p7 = Program(rom.modules7, False, seeds)
    return p9.run(), p7.run()
