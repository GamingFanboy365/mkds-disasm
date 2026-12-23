"""Find the same functions and variables in two releases.

A function is reduced to its instructions with every address masked, and a
list of the addresses it uses in order.  Functions whose masked text occurs
once in both releases are paired first.  Pairs then vouch for others: what two
paired functions call or load at the same place is the same thing, and what
lies between two paired neighbours is compared directly.
"""
import bisect
import collections
import difflib

from .analyze import ARM, THUMB


class Function:
    __slots__ = ('unit', 'addr', 'end', 'exact', 'loose', 'refs', 'thumb')


def functions(program):
    """All functions of a program, by (module name, address)."""
    out = collections.OrderedDict()
    for unit in program.units:
        starts = sorted(unit.funcs)
        for n, addr in enumerate(starts):
            end = starts[n + 1] if n + 1 < len(starts) else unit.hi
            f = Function()
            f.unit, f.addr, f.end = unit, addr, end
            f.thumb = unit.funcs[addr]
            f.exact, f.loose, f.refs = _reduce(program, unit, addr, end)
            out[unit.name, addr] = f
    return out


def _reduce(program, unit, start, end):
    """Masked instructions, bare mnemonics and references of one function."""
    exact, loose, refs, jumps, where = [], [], [], [], {}
    at, prev = start, None
    while at < end:
        k = unit.kind[at - unit.base]
        if k != ARM and k != THUMB:
            at += 1
            continue
        insn = unit.decode(at, k == THUMB, program.v5)
        where[at] = len(exact)
        at += insn.size
        if k == THUMB and insn.mnem == 'bx' and exact:
            # the same in Thumb: by way of r3, or a switch
            reg = insn.ops
            if exact[-1] == 'pop {%s}' % reg:
                exact.pop()
                loose.pop()
                if exact and exact[-1].startswith('pop {') and \
                        not exact[-1].endswith('pc}'):
                    exact[-1] = exact[-1][:-1] + ', pc}'
                else:
                    exact.append('pop {pc}')
                    loose.append('pop')
                continue
            if exact[-1] == 'add %s, pc' % reg:
                exact[-1] = 'add pc, ' + reg
                for i in range(len(exact) - 2, max(len(exact) - 7, -1), -1):
                    if exact[i].startswith('ldrh') and '#8]' in exact[i]:
                        exact[i] = exact[i].replace('#8]', '#6]')
                        break
                continue
        if insn.mnem.startswith('bx') and insn.ops == 'lr' and prev and \
                prev.cond == insn.cond and prev.ops.endswith('lr}'):
            # returning through lr or straight to pc: a compiler setting
            exact[-1] = exact[-1][:-3] + 'pc}'
            prev = None
            continue
        prev = insn
        text = insn.mnem + ' ' + insn.ops
        if insn.target is not None:
            target, word = insn.target, None
            if insn.kind == 'load' and unit.holds(target) and \
                    not target & 3 and target + 4 <= unit.end:
                target = word = unit.word(target)
            if start <= target < end:
                if word is None:
                    jumps.append((len(exact), target))
            else:
                exact_at = target & ~1
                owner = program.resolve(
                    exact_at if word is not None else target, unit)
                if owner is not None and not owner.is_raw(target):
                    if exact_at in owner.funcs:
                        target = exact_at
                    refs.append((len(exact), (owner.name, target)))
                elif word is None:
                    pass
                elif 0x01FF8000 <= word < 0x02400000:
                    text += ' memory'       # moves with the program's size
                else:
                    text += ' =%x' % word
        exact.append(text)
        loose.append(insn.mnem)
    for i, target in jumps:
        if target in where:
            exact[i] += ' %+d' % (where[target] - i)
    return tuple(exact), tuple(loose), refs


class Match:
    """Pairs between release `a` and release `b`."""

    def __init__(self, prog_a, prog_b):
        self.a, self.b = functions(prog_a), functions(prog_b)
        self.pa, self.pb = prog_a, prog_b
        self.pair, self.back = {}, {}
        self.data = collections.defaultdict(collections.Counter)
        self.queue = []
        self.unique('exact')
        self.settle()
        self.unique('loose', 12)
        self.settle()

    # -- pairing -----------------------------------------------------------
    def link(self, ka, kb):
        if ka in self.pair or kb in self.back or \
                self.a[ka].thumb != self.b[kb].thumb:
            return False
        self.pair[ka], self.back[kb] = kb, ka
        self.queue.append(ka)
        return True

    def unique(self, field, least=6):
        tables = []
        for funcs, taken in ((self.a, self.pair), (self.b, self.back)):
            table = collections.defaultdict(list)
            for key, f in funcs.items():
                if key not in taken and len(getattr(f, field)) >= least:
                    table[key[0], getattr(f, field)].append(key)
            tables.append(table)
        for sig, keys in tables[0].items():
            other = tables[1].get(sig, ())
            if len(keys) == 1 == len(other):
                self.link(keys[0], other[0])

    def alignment(self, fa, fb):
        """Pairs of references at corresponding places."""
        if fa.exact == fb.exact or len(fa.loose) == len(fb.loose) and \
                fa.loose == fb.loose:
            rb = dict(fb.refs)
            return [(ka, rb[i]) for i, ka in fa.refs if i in rb]
        rb, out = dict(fb.refs), []
        ra = dict(fa.refs)
        m = difflib.SequenceMatcher(None, fa.exact, fb.exact, autojunk=False)
        for i, j, n in m.get_matching_blocks():
            if n < 3:
                continue
            for d in range(n):
                if i + d in ra and j + d in rb:
                    out.append((ra[i + d], rb[j + d]))
        return out

    def alike(self, fa, fb):
        if fa.exact == fb.exact:
            return 1.0
        la, lb = len(fa.loose), len(fb.loose)
        if min(la, lb) * 2 < max(la, lb):
            return 0.0
        return difflib.SequenceMatcher(None, fa.exact, fb.exact,
                                       autojunk=False).ratio()

    def spread(self):
        while self.queue:
            ka = self.queue.pop()
            fa, fb = self.a[ka], self.b[self.pair[ka]]
            for ra, rb in self.alignment(fa, fb):
                if ra in self.a and rb in self.b:
                    if ra not in self.pair and rb not in self.back and \
                            self.alike(self.a[ra], self.b[rb]) >= 0.5:
                        self.link(ra, rb)
                elif ra not in self.a and rb not in self.b and \
                        ra[0] == rb[0]:
                    self.data[ra][rb] += 1

    def neighbours(self):
        """Compare what lies between two pairs that are next to each other."""
        found = 0
        for name in self.pa.by_name:
            la = [k for k in self.a if k[0] == name]
            lb = [k for k in self.b if k[0] == name]
            where = {k: i for i, k in enumerate(lb)}
            fixed = [(i, where[self.pair[k]]) for i, k in enumerate(la)
                     if k in self.pair and self.pair[k] in where]
            fixed = [(-1, -1)] + _rising(fixed) + [(len(la), len(lb))]
            for (i0, j0), (i1, j1) in zip(fixed, fixed[1:]):
                left = [k for k in la[i0 + 1:i1] if k not in self.pair]
                right = [k for k in lb[j0 + 1:j1] if k not in self.back]
                if not left or not right:
                    continue
                if len(left) == len(right):
                    for x, y in zip(left, right):
                        if self.alike(self.a[x], self.b[y]) >= 0.6:
                            found += self.link(x, y)
                    continue
                if len(left) * len(right) > 40000:
                    continue
                m = difflib.SequenceMatcher(
                    None, [self.a[k].exact for k in left],
                    [self.b[k].exact for k in right], autojunk=False)
                for i, j, n in m.get_matching_blocks():
                    for d in range(n):
                        found += self.link(left[i + d], right[j + d])
        return found

    def settle(self):
        while True:
            self.spread()
            if not self.neighbours():
                return

    # -- results -----------------------------------------------------------
    def changed(self):
        """Pairs whose code is not the same, with how alike they are."""
        return {ka: self.alike(self.a[ka], self.b[kb])
                for ka, kb in self.pair.items()
                if self.a[ka].exact != self.b[kb].exact}

    def translate(self, key):
        """Where something named in `a` is in `b`, or None if not certain."""
        if key in self.pair:
            return self.pair[key]
        votes = self.data.get(key)
        if not votes:
            return None
        (best, n), = votes.most_common(1)
        return best if n * 4 >= sum(votes.values()) * 3 else None


def _rising(pairs):
    """Longest run of pairs that is in order on both sides."""
    tails, last, prev = [], [], {}
    for n, (_i, j) in enumerate(pairs):
        at = bisect.bisect_left(tails, j)
        if at == len(tails):
            tails.append(j)
            last.append(n)
        else:
            tails[at], last[at] = j, n
        prev[n] = last[at - 1] if at else None
    out, n = [], last[-1] if last else None
    while n is not None:
        out.append(pairs[n])
        n = prev[n]
    return out[::-1]
