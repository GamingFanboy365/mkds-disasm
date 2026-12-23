"""Find the same functions and variables in two releases.

A function is reduced to its instructions with every address masked, and a
list of the addresses it uses in order.  Functions whose masked text occurs
once in both releases are paired first.  Pairs then vouch for others: what two
paired functions call or load at the same place is the same thing, and what
lies between two paired neighbours is compared directly.

That is enough for releases that are close to each other.  `Extension` goes on
from there for releases that are far apart: every pair it adds needs at least
two independent signs (see `Extension.signs`).  `Layout` does the same for
data: it follows the pointers stored in paired blocks and compares what lies
between them.
"""
import bisect
import collections
import difflib
import re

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
        self.more = Extension(self)
        self.more.run()
        self.layout = Layout(self)
        self.layout.run()
        if self.more.again(self.layout.found):      # data vouches for code
            self.layout = Layout(self)
            self.layout.run()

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
        return self.layout.known(key) or self.layout.place(key)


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


REGISTER = re.compile(r'\b(r\d+|lr)\b')
REG_LIST = re.compile(r'\{r.*\}')
MEMORY = re.compile(r'\[.*\]!?')


def _shape(f):
    """Instructions without register numbers and structure offsets."""
    out = []
    for text in f.exact:
        if text.startswith(('pop', 'push', 'ldm', 'stm')):
            text = REG_LIST.sub('{}', text)
        text = REGISTER.sub('r', text)
        if '[' in text:
            text = MEMORY.sub(lambda m: '[pc]' if 'pc' in m[0] else
                              '[sp]' if 'sp' in m[0] else '[r]', text)
        out.append(text)
    return out


def _votes():
    return collections.defaultdict(collections.Counter)


def _agreed(there, back, ka, kb):
    """Votes for ka = kb if three quarters say so from either side."""
    n = there[ka][kb] if ka in there else 0
    if n and n * 4 >= 3 * sum(there[ka].values()) and \
            n * 4 >= 3 * sum(back[kb].values()):
        return n
    return 0


class Extension:
    """More pairs for a finished `Match`, each backed by several signs."""

    LEVELS = 3.6, 3.2, 2.8, 2.5     # the surest pairs first; they help others

    def __init__(self, match):
        self.m = match
        self.a, self.b = match.a, match.b
        self.pair, self.back = match.pair, match.back
        self.why = {}               # added pair -> its signs
        self.refused = set()        # pairs of `match` that were taken back
        self.given = {}             # places of data that `Layout` found
        self.shapes, self.likeness = {}, {}
        self.reset()
        self.users = [collections.Counter(), collections.Counter()]
        for users, funcs in zip(self.users, (self.a, self.b)):
            for f in funcs.values():
                users.update({ref for _i, ref in f.refs})

    def reset(self):
        self.calls, self.called = _votes(), _votes()
        self.data, self.data_back = _votes(), _votes()
        self.known = set()

    def run(self):
        if len(self.pair) == min(len(self.a), len(self.b)):
            return
        self.prepare()
        for _ in range(3):
            for ka in list(self.pair):
                self.learn(ka)
            for least in self.LEVELS:
                while self.step(least) > 2:
                    pass
            if not self.doubt():
                break
            self.reset()

    def again(self, found):
        """Another round after more data has been placed."""
        if len(self.pair) == min(len(self.a), len(self.b)) or not self.why:
            return False
        count = len(self.pair)
        self.given = found
        self.reset()
        for ka in list(self.pair):
            self.learn(ka)
        for least in self.LEVELS:
            while self.step(least) > 2:
                pass
        return len(self.pair) > count

    def prepare(self):
        """Constants and texts of each function; labels of each module."""
        self.marks, self.rare, self.labels = [], [], []
        for prog, funcs in ((self.m.pa, self.a), (self.m.pb, self.b)):
            marks, count = {}, collections.Counter()
            labels = {u.name: set(u.funcs) | {u.end} for u in prog.units}
            for key, f in funcs.items():
                found = {t[t.index('='):] for t in f.exact if '=' in t}
                for _i, ref in f.refs:
                    labels[ref[0]].add(ref[1])
                    if ref not in funcs:
                        text = self.text(prog, ref)
                        if text:
                            found.add(text)
                marks[key] = found
                count.update(found)
            self.marks.append(marks)
            self.rare.append(count)
            self.labels.append({n: sorted(v) for n, v in labels.items()})

    @staticmethod
    def text(prog, ref):
        unit, addr = prog.by_name[ref[0]], ref[1]
        if not unit.holds(addr) or unit.kind[addr - unit.base] in (ARM, THUMB):
            return None
        at = addr - unit.base
        text = unit.data[at:unit.data.find(b'\0', at, at + 64)]
        return text if 5 <= len(text) < 64 and \
            all(32 <= c < 127 for c in text) else None

    # -- comparing ---------------------------------------------------------
    def shape(self, f):
        if f not in self.shapes:
            self.shapes[f] = _shape(f)
        return self.shapes[f]

    def alike(self, ka, kb):
        if (ka, kb) not in self.likeness:
            fa, fb = self.a[ka], self.b[kb]
            la, lb = len(fa.exact), len(fb.exact)
            if fa.exact == fb.exact:
                n = 1.0
            elif fa.thumb != fb.thumb or min(la, lb) * 3 < max(la, lb):
                n = 0.0
            else:
                m = difflib.SequenceMatcher(
                    None, self.shape(fa), self.shape(fb), autojunk=False)
                n = m.ratio() if m.quick_ratio() >= 0.3 else 0.0
            self.likeness[ka, kb] = n
        return self.likeness[ka, kb]

    def learn(self, ka):
        """Note what a pair calls and loads at corresponding places."""
        if ka in self.known:
            return
        self.known.add(ka)
        fa, fb = self.a[ka], self.b[self.pair[ka]]
        ra, rb = dict(fa.refs), dict(fb.refs)
        if fa.loose == fb.loose:
            both = {(ra[i], rb[i]) for i in ra if i in rb}
        else:
            both = set()
            for i, j, n in difflib.SequenceMatcher(
                    None, self.shape(fa), self.shape(fb),
                    autojunk=False).get_matching_blocks():
                if n > 2:
                    both |= {(ra[i + d], rb[j + d]) for d in range(n)
                             if i + d in ra and j + d in rb}
        for x, y in both:
            if x in self.a and y in self.b:
                self.calls[x][y] += 1
                self.called[y][x] += 1
            elif x not in self.a and y not in self.b:
                self.data[x][y] += 1
                self.data_back[y][x] += 1

    def place(self, ref):
        """Where a function or variable of `a` is in `b`, if agreed on."""
        if ref in self.pair:
            return self.pair[ref]
        votes = self.data.get(ref)
        if votes:
            (best, _n), = votes.most_common(1)
            if _agreed(self.data, self.data_back, ref, best):
                return best
        return self.given.get(ref)

    def tables(self):
        """Functions at the same index of tables both sides use alike."""
        self.slots, self.slots_back = _votes(), _votes()
        for ra in self.data:
            rb = self.place(ra)
            if rb is None or (ra[1] | rb[1]) & 3:
                continue
            la = self.words(0, self.m.pa, ra)
            lb = self.words(1, self.m.pb, rb)
            both = [(x, y) for x, y in zip(la, lb)
                    if x in self.a and y in self.b]
            if any(self.pair.get(x, y) != y or self.back.get(y, x) != x
                   for x, y in both):
                continue
            if len(la) != len(lb) or \
                    any((x is None) != (y is None) for x, y in zip(la, lb)):
                # not the same table any more: only up to the last known one
                while both and both[-1][0] not in self.pair:
                    both.pop()
            for x, y in both:
                self.slots[x][y] += 1
                self.slots_back[y][x] += 1

    def words(self, side, prog, ref):
        unit, at = prog.by_name[ref[0]], ref[1]
        if not unit.holds(at):
            return ()
        labels = self.labels[side][ref[0]]
        n = bisect.bisect_right(labels, at)
        end = min(labels[n] if n < len(labels) else at, at + 1600, unit.end)
        out = []
        for addr in range(at, end - 3, 4):
            word = unit.word(addr)
            owner = prog.resolve(word & ~1, unit)
            if owner is None:
                out.append(None)
            else:
                out.append((owner.name, word & ~1 if word & ~1 in owner.funcs
                            else word))
        return out

    def gaps(self):
        """Position of unpaired functions between paired neighbours."""
        self.where, self.chain, between = ({}, {}), set(), []
        order = [collections.defaultdict(list), collections.defaultdict(list)]
        for lists, funcs in zip(order, (self.a, self.b)):
            for key in funcs:
                lists[key[0]].append(key)
        for la in order[0].values():
            for lb in order[1].values():
                index = {k: i for i, k in enumerate(lb)}
                fixed = _rising([(i, index[self.pair[k]])
                                 for i, k in enumerate(la)
                                 if self.pair.get(k) in index])
                self.chain.update(la[i] for i, _j in fixed)
                for (i0, j0), (i1, j1) in zip(fixed, fixed[1:]):
                    left = [k for k in la[i0 + 1:i1] if k not in self.pair]
                    right = [k for k in lb[j0 + 1:j1] if k not in self.back]
                    if not left or not right or \
                            len(left) * len(right) > 6000:
                        continue
                    for where, keys in zip(self.where, (left, right)):
                        for n, key in enumerate(keys):
                            where[key] = len(between), n, len(keys) - n
                    between.append((left, right))
        return between

    # -- judging -----------------------------------------------------------
    def signs(self, ka, kb):
        """Independent signs that ka and kb are the same, with their weight,
        and whether what they use speaks against it."""
        out, alike = {}, self.alike(ka, kb)
        size = min(len(self.a[ka].exact), len(self.b[kb].exact))
        n = _agreed(self.calls, self.called, ka, kb)
        if n:
            out['call'] = 1 + min(n, 4) * 0.1       # used at the same place
            if n > 3:
                out['calls'] = 0.6                  # by many functions
        if _agreed(self.slots, self.slots_back, ka, kb):
            out['table'] = 1.1                      # same index of a table
        uses = {r for _i, r in self.a[ka].refs if r != ka}
        other = {r for _i, r in self.b[kb].refs if r != kb}
        known = {r: self.place(r) for r in uses}
        known = {r: p for r, p in known.items() if p is not None}
        same = [r for r, p in known.items() if p in other]
        weight = sum(min(1, 6 / self.users[0][r]) for r in same)
        if len(same) >= 0.6 * len(known) and weight >= 0.4 and \
                len(same) * 2 >= min(len(uses), len(other)):
            out['uses'] = 0.6 + min(weight, 3) * 0.2    # calls, loads alike
        if any(self.rare[0][x] <= 3 and self.rare[1][x] <= 3
               for x in self.marks[0][ka] & self.marks[1][kb]):
            out['mark'] = 1.0                       # rare constant or text
        ga, gb = self.where[0].get(ka), self.where[1].get(kb)
        if ga and gb and ga[0] == gb[0]:
            touch = (ga[1] == gb[1]) + (ga[2] == gb[2])
            out['place'] = (0.4, 0.6, 0.9)[touch]
        if alike >= 0.8 and size >= 8 or alike >= 0.6 and size >= 20:
            out['body'] = alike + (0.2 if alike >= 0.8 and size >= 30 else 0)
        against = (len(known) - len(same)) * 2 > len(known)
        return out, against

    def step(self, least):
        """Add the pairs that are clear now; returns how many."""
        self.tables()
        wanted = collections.defaultdict(set)
        for votes in (self.calls, self.slots):
            for ka, found in votes.items():
                if ka not in self.pair:
                    wanted[ka].update(found)
        for left, right in self.gaps():
            for ka in left:
                wanted[ka].update(right)
        marked = collections.defaultdict(list)
        for kb, marks in self.marks[1].items():
            for x in marks:
                if self.rare[1][x] <= 3:
                    marked[x].append(kb)
        for ka, marks in self.marks[0].items():
            if ka not in self.pair:
                for x in marks:
                    if self.rare[0][x] <= 3:
                        wanted[ka].update(marked[x])
        left, right = _best(), _best()
        for ka in sorted(wanted):
            for kb in sorted(wanted[ka]):
                if kb in self.back or (ka, kb) in self.refused:
                    continue
                signs, against = self.signs(ka, kb)
                score = sum(signs.values()) + self.alike(ka, kb)
                for best, x, y in (left, ka, kb), (right, kb, ka):
                    best[x] = sorted(
                        best[x] + [(score, y, signs, against)],
                        key=lambda i: -i[0])[:2]
        added = []
        for ka, ranks in left.items():
            score, kb, signs, against = ranks[0]
            rivals = right[kb]
            if against or score < least or rivals[0][1] != ka or any(
                    score - r[1][0] < 0.35 for r in (ranks, rivals) if r[1:]):
                continue
            count = len(signs) - (signs.get('place', 1) < 0.5)
            alike = self.alike(ka, kb)
            size = min(len(self.a[ka].exact), len(self.b[kb].exact))
            need = 0.25 if 'calls' in signs else \
                0.7 if set(signs) <= {'mark', 'body', 'place'} and \
                signs.get('place', 0) < 0.5 else \
                0.55 if count < 3 else 0.45
            if count > 1 and alike >= (need if size > 7 else 0.75):
                added.append((ka, kb, signs))
        for ka, kb, signs in added:
            self.pair[ka], self.back[kb] = kb, ka
            self.why[ka] = signs
        for ka, _kb, _signs in added:
            self.learn(ka)
        return len(added)

    def twin(self, ka, kb):
        """Same short text, but calling something else at the same place."""
        fa, fb = self.a[ka], self.b[kb]
        if len(fa.exact) > 20 or fa.exact != fb.exact:
            return False
        there = dict(fb.refs)
        return any(self.pair.get(ra, there.get(i)) != there.get(i) and
                   there[i] in self.back for i, ra in fa.refs if i in there)

    def doubt(self):
        """Take back pairs that contradict the others: those whose callers
        all mean another function that looks the same, those that use other
        things, and those out of order that nothing but their own text
        supports.  Short functions are often equal by chance."""
        self.tables()
        self.gaps()
        out = []
        for votes, back in ((self.calls, self.called),
                            (self.slots, self.slots_back)):
            for ka, found in votes.items():
                (kb, _n), = found.most_common(1)
                now = self.pair.get(ka, kb)
                if now != kb and not found[now] and \
                        _agreed(votes, back, ka, kb) and \
                        self.alike(ka, kb) > self.alike(ka, now) - 0.15:
                    out.append((ka, now))
        for ka, kb in self.pair.items():
            signs, against = self.signs(ka, kb)
            if ka in self.chain:
                bad = against and not {'call', 'table'} & set(signs)
            else:
                bad = against or not set(signs) - {'body'}
            if bad or self.twin(ka, kb):
                out.append((ka, kb))
        for ka, kb in set(out):
            del self.pair[ka], self.back[kb]
            self.why.pop(ka, None)
        self.refused.update(out)
        return len(out)


def _best():
    return collections.defaultdict(list)


class Side:
    """The data of one release: its pointers, and where its blocks begin."""

    def __init__(self, prog, funcs):
        self.prog, self.funcs = prog, funcs
        self.plain = {}             # unit -> its bytes, pointers blanked
        self.pointers = {}          # unit -> {address: what it points to}
        self.at = {}                # unit -> sorted addresses of pointers
        self.marks = {u.name: {u.end} for u in prog.units}
        self.users = collections.defaultdict(set)
        for key, f in funcs.items():
            for _i, ref in f.refs:
                if ref not in funcs:
                    self.marks[ref[0]].add(ref[1])
                    self.users[ref].add(key)
        for unit in prog.units:
            plain, found = bytearray(unit.data), {}
            for addr in range(unit.base, unit.end - 3, 4):
                at = addr - unit.base
                if unit.kind[at] or not 1 <= plain[at + 3] <= 2:
                    continue
                word = unit.word(addr)
                owner = prog.resolve(word & ~1, unit)
                if owner is None:
                    continue
                ref = owner.name, word & ~1
                if ref not in funcs:
                    ref = owner.name, word
                    self.marks[owner.name].add(word)
                found[addr] = ref
                plain[at:at + 4] = bytes(4)
            self.plain[unit.name] = bytes(plain)
            self.pointers[unit.name] = found
            self.at[unit.name] = sorted(found)
        self.sorted = {n: sorted(v) for n, v in self.marks.items()}

    def content(self, ref, size):
        """Bytes without pointers, and the pointers by their offset."""
        unit, addr = self.prog.by_name[ref[0]], ref[1]
        if not unit.holds(addr) or addr + size > unit.end:
            return None
        at = addr - unit.base
        if any(unit.kind[at:at + size]):
            return None             # code
        where, table = self.at[ref[0]], self.pointers[ref[0]]
        out = []
        for n in range(bisect.bisect_left(where, addr), len(where)):
            if where[n] >= addr + size:
                break
            out.append((where[n] - addr, table[where[n]]))
        return self.plain[ref[0]][at:at + size], out

    def between(self, name, lo, hi):
        """The places in use from `lo` up to, but without, `hi`."""
        marks = self.sorted[name]
        return marks[bisect.bisect_left(marks, lo):
                     bisect.bisect_left(marks, hi)]

    def size(self, ref):
        marks = self.sorted[ref[0]]
        n = bisect.bisect_right(marks, ref[1])
        return marks[n] - ref[1] if n < len(marks) else 0


class Layout:
    """Places of data that no pair of functions decides.

    Two signs are needed here too.  A stretch between two known places counts
    as the same if it is as long in both releases and holds the same; where
    that cannot be seen, as for variables, a place in it counts if paired
    functions use it on both sides and no other place there.  A block a paired
    table points to counts if it holds the same as well, or if several tables
    agree.
    """

    def __init__(self, match):
        self.m = match
        self.found = {}             # place in `a` -> place in `b`
        self.taken = {}
        self.solid = {}             # unit -> {start: (end, other unit, start)}
        self.points = {}            # votes of tables
        self.new = []

    def known(self, ref):
        if ref in self.found:
            return self.found[ref]
        if ref in self.m.pair:
            return self.m.pair[ref]
        votes = self.m.data.get(ref)
        if votes:
            (best, n), = votes.most_common(1)
            if n * 4 >= sum(votes.values()) * 3:
                return best
            return None
        return self.m.more.place(ref)

    def place(self, ref):
        if ref in self.found:
            return self.found[ref]
        starts = self.starts.get(ref[0])
        if starts:
            n = bisect.bisect_right(starts, ref[1])
            if n:
                end, name, to = self.solid[ref[0]][starts[n - 1]]
                if ref[1] < end:
                    return name, to + ref[1] - starts[n - 1]
        return None

    def reworded(self):
        """Texts that paired functions seem to have exchanged, but which are
        there under another address: a longer list of files, for example."""
        there = []
        for side in self.a, self.b:
            texts = collections.defaultdict(list)
            for name, marks in side.marks.items():
                for addr in marks:
                    text = Extension.text(side.prog, (name, addr))
                    if text:
                        texts[text].append((name, addr))
            there.append(texts)
        for text, places in there[0].items():
            other = there[1].get(text, ())
            if len(places) == 1 == len(other):
                now = self.known(places[0])
                if now is not None and now != other[0] and \
                        self.is_data(places[0], now):
                    self.found[places[0]] = other[0]

    def run(self):
        self.a = Side(self.m.pa, self.m.a)
        self.b = Side(self.m.pb, self.m.b)
        self.reworded()
        for ref in [k for k in self.m.data] + [k for k in self.m.more.data]:
            to = self.known(ref)
            if to is not None and self.is_data(ref, to):
                self.taken.setdefault(to, ref)
        self.sources = collections.defaultdict(set)
        self.back = collections.defaultdict(set)
        for _ in range(12):
            count = len(self.found) + len(self.m.pair)
            self.stretches()
            self.follow()
            if len(self.found) + len(self.m.pair) == count:
                break
        self.starts = {n: sorted(v) for n, v in self.solid.items()}

    def is_data(self, ra, rb):
        """Neither lies in code."""
        for side, ref in (self.a, ra), (self.b, rb):
            unit = side.prog.by_name[ref[0]]
            if unit.holds(ref[1]) and unit.kind[ref[1] - unit.base]:
                return False
        return ra not in self.m.a and rb not in self.m.b

    def add(self, ra, rb):
        if self.known(ra) is None and rb not in self.taken:
            self.found[ra], self.taken[rb] = rb, ra

    def same(self, ra, rb, size):
        """Whether two stretches hold the same; notes what they point to."""
        ca, cb = self.a.content(ra, size), self.b.content(rb, size)
        if ca is None or cb is None or ca[0] != cb[0] or \
                len(ca[1]) != len(cb[1]):
            return False
        pairs = []
        for (i, x), (j, y) in zip(ca[1], cb[1]):
            if i != j or (x in self.m.a) != (y in self.m.b):
                return False
            to = self.known(x)
            if to is None and y in (self.m.back if y in self.m.b
                                    else self.taken) or \
                    to is not None and to != y:
                if x[1] == y[1]:
                    continue        # a number that looks like an address
                return False
            pairs.append((x, y))
        for x, y in pairs:
            self.sources[x, y].add(ra)
        return True

    @staticmethod
    def telling(content, least=4):
        return len(content[0]) - content[0].count(0) >= least or content[1]

    # -- between known places ----------------------------------------------
    def stretches(self):
        fixed = collections.defaultdict(set)
        for rb, ra in self.taken.items():
            fixed[ra[0], rb[0]].add((ra[1], rb[1]))
        for (name, other), pairs in fixed.items():
            ua, ub = self.a.prog.by_name[name], self.b.prog.by_name[other]
            if name == other:
                pairs.add((ua.end, ub.end))
            chain = _rising(sorted(pairs))
            for (a0, b0), (a1, b1) in zip(chain, chain[1:]):
                if a0 < ua.end < a1 or b0 < ub.end < b1:
                    continue
                if a1 - a0 == b1 - b0:
                    self.equal(name, other, a0, b0, a1 - a0, ua.holds(a0))
                elif ua.holds(a0) and ub.holds(b0):
                    self.blocks(name, other, (a0, a1), (b0, b1))

    def equal(self, name, other, a0, b0, size, held):
        la = {x - a0 for x in self.a.between(name, a0, a0 + size)}
        lb = {x - b0 for x in self.b.between(other, b0, b0 + size)}
        both = (la & lb) - {0}
        if held and self.same((name, a0), (other, b0), size):
            self.solid.setdefault(name, {})[a0] = a0 + size, other, b0
            for i in la | lb:
                self.add((name, a0 + i), (other, b0 + i))
        elif len(both) * 5 >= len((la | lb) - {0}) * 4:
            by_a = collections.Counter(
                frozenset(self.a.users[name, a0 + i]) for i in la)
            by_b = collections.Counter(
                frozenset(self.b.users[other, b0 + i]) for i in lb)
            for i in both:
                ra, rb = (name, a0 + i), (other, b0 + i)
                if by_a[frozenset(self.a.users[ra])] == 1 == \
                        by_b[frozenset(self.b.users[rb])] and \
                        self.used_alike(ra, rb):
                    self.add(ra, rb)

    def used_alike(self, ra, rb):
        """Whether the functions that use the one also use the other."""
        there = self.b.users[rb]
        users = [self.m.pair[k] in there for k in self.a.users[ra]
                 if k in self.m.pair]
        return sum(users) * 4 >= len(users) * 3 > 0

    def blocks(self, name, other, ends_a, ends_b):
        """Blocks that occur once between two known places."""
        lists = []
        for side, unit, (lo, hi) in ((self.a, name, ends_a),
                                     (self.b, other, ends_b)):
            marks = side.between(unit, lo, hi) + [hi]
            row = []
            for x, y in zip(marks, marks[1:]):
                c = side.content((unit, x), y - x)
                row.append(c and (c[0], tuple(i for i, _r in c[1])))
            lists.append((marks, row))
        (ma, left), (mb, right) = lists
        if len(left) * len(right) > 250000:
            return
        count = [collections.Counter(left), collections.Counter(right)]
        for i, j, n in difflib.SequenceMatcher(
                None, left, right, autojunk=False).get_matching_blocks():
            for i, j in zip(range(i, i + n), range(j, j + n)):
                c = left[i]
                if c and self.telling(c) and count[0][c] == 1 == count[1][c]:
                    self.block((name, ma[i]), (other, mb[j]), len(c[0]))

    def block(self, ra, rb, size):
        if self.known(ra) in (None, rb) and self.taken.get(rb, ra) == ra and \
                self.same(ra, rb, size):
            self.add(ra, rb)
            self.solid.setdefault(ra[0], {})[ra[1]] = ra[1] + size, *rb
            return True
        return False

    # -- along pointers ----------------------------------------------------
    def follow(self):
        for rb, ra in list(self.taken.items()):
            size = self.a.size(ra)
            if size and size == self.b.size(rb):
                self.same(ra, rb, size)
        votes, back = _votes(), _votes()
        for (x, y), tables in self.sources.items():
            votes[x][y] = back[y][x] = len(tables)
        for x, found in votes.items():
            (y, _n), = found.most_common(1)
            n = _agreed(votes, back, x, y)
            if not n or self.known(x) is not None:
                continue
            if x in self.m.a:
                if y in self.m.b and y not in self.m.back and \
                        self.m.alike(self.m.a[x], self.m.b[y]) >= 0.6:
                    self.m.link(x, y)
                continue
            if y in self.taken or not self.is_data(x, y):
                continue
            size = self.a.size(x)
            if size and size == self.b.size(y):
                c = self.a.content(x, size)
                if c and self.telling(c, 2) and self.block(x, y, size):
                    continue
            if n > 1:
                self.add(x, y)
