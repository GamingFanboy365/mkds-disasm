"""ARMv5TE and ARMv4T instruction decoder, ARM and Thumb state.

`decode_arm` and `decode_thumb` turn an encoding into an `Insn` whose text, in
unified syntax, assembles back to the same bytes with GNU as (-mcpu=arm946e-s,
or -mcpu=arm7tdmi with v5=False).  Encodings that are undefined, unpredictable
or impossible to spell exactly give None; the caller emits those as data.
The one exception is Thumb `adds/subs rN, rN, #imm3`, common in compiled code,
which has no spelling of its own and comes out as `.inst.n` with a comment.

Operands hold the literal text '{t}' where an address belongs; `Insn.text`
fills it in.  All other pc-relative operands stay numeric.
"""

REGS = ('r0', 'r1', 'r2', 'r3', 'r4', 'r5', 'r6', 'r7', 'r8', 'r9', 'r10',
        'r11', 'r12', 'sp', 'lr', 'pc')
CONDS = ('eq', 'ne', 'cs', 'cc', 'mi', 'pl', 'vs', 'vc', 'hi', 'ls', 'ge',
         'lt', 'gt', 'le', '')
AL = 14
SP, LR, PC = 13, 14, 15
M32 = 0xFFFFFFFF


class Insn:
    """One decoded instruction.

    addr, size    position and length in bytes (2 or 4)
    mnem, ops     mnemonic with its suffixes, operand text
    target        absolute address of a branch, call, pc-relative load or
                  pc-relative add, else None.  For `ldr pc, {t}` this is the
                  address of the word loaded, not the destination.
    kind          op, branch, call, icall, load, jump or adr
    cond          0-14, 14 meaning always
    ends          control never reaches the next instruction
    thumb_target  branch and call only: the destination is Thumb code
    reads_pc      r15 is a source or base register, literal loads excepted
    """
    __slots__ = ('addr', 'size', 'mnem', 'ops', 'target', 'kind', 'cond',
                 'ends', 'thumb_target', 'reads_pc')

    def __init__(self, addr, size, mnem, ops, kind='op', cond=AL, target=None,
                 ends=False, thumb_target=None, reads_pc=False):
        self.addr = addr
        self.size = size
        self.mnem = mnem
        self.ops = ops
        self.target = target
        self.kind = kind
        self.cond = cond
        self.ends = ends
        self.thumb_target = thumb_target
        self.reads_pc = reads_pc

    def text(self, fmt=None):
        """Full instruction text; `fmt` turns an address into its spelling."""
        ops = self.ops
        if self.target is not None and '{t}' in ops:
            ops = ops.replace(
                '{t}', fmt(self.target) if fmt else '0x%x' % self.target)
        return self.mnem + ' ' + ops if ops else self.mnem

    def __repr__(self):
        return '<%08x %s>' % (self.addr, self.text())


# -- operand text tables ---------------------------------------------------
def _num(value):
    return '#%d' % value if -10 < value < 10 else \
        '#0x%x' % value if value > 0 else '#-0x%x' % -value


def _conds(stem):
    """The mnemonic for each condition."""
    return tuple(stem + c for c in CONDS)


def _build_imm12():
    """Rotated immediates: the value, or `#imm8, rot` if a smaller rotation
    would give the same value."""
    values, texts, seen = [], [], set()
    for field in range(4096):
        rot, imm = field >> 7 & 30, field & 255
        value = (imm >> rot | imm << 32 - rot) & M32
        values.append(value)
        texts.append('%s, %d' % (_num(imm), rot) if value in seen
                     else _num(value))
        seen.add(value)
    return values, texts


def _build_op2():
    """Register operands with their shift, by the low 12 bits.  Forms with
    bits 4 and 7 both set belong to other instructions."""
    out = []
    for field in range(4096):
        rm, kind, n = REGS[field & 15], field >> 5 & 3, field >> 7
        name = ('lsl', 'lsr', 'asr', 'ror')[kind]
        if not field & 16:
            if n or kind in (1, 2):
                text = '%s, %s #%d' % (rm, name, n or 32)
            else:
                text = rm + ', rrx' if kind else rm
        elif field & 128 or field & 15 == PC or field >> 8 == PC:
            text = None
        else:
            text = '%s, %s %s' % (rm, name, REGS[field >> 8])
        out.append(text)
    return out


IMM12, IMM12_TEXT = _build_imm12()
OP2 = _build_op2()
# load/store offsets, indexed by up << 12 | offset; OFF is the part after the
# base register and is empty for a plain +0
NUM = ['#-0'] + [_num(-i) for i in range(1, 4096)] + \
      [_num(i) for i in range(4096)]
OFF = [', ' + t for t in NUM]
OFF[0x1000] = ''
PSR = [('cpsr_', 'spsr_')[i >> 4] + ''.join(
    c for bit, c in ((8, 'f'), (4, 's'), (2, 'x'), (1, 'c')) if i & bit)
    for i in range(32)]


class _RegLists(dict):
    """Register list text by bit mask, made on first use."""

    def __missing__(self, mask):
        parts, i = [], 0
        while i < 13:
            if not mask >> i & 1:
                i += 1
                continue
            j = i
            while j < 12 and mask >> j + 1 & 1:
                j += 1
            if j - i >= 2:
                parts.append('%s-%s' % (REGS[i], REGS[j]))
            else:
                parts.extend(REGS[i:j + 1])
            i = j + 1
        parts.extend(REGS[i] for i in (SP, LR, PC) if mask >> i & 1)
        self[mask] = text = '{%s}' % ', '.join(parts)
        return text


REGLIST = _RegLists()


# -- ARM state -------------------------------------------------------------
# Each builder returns a handler (word, addr) -> Insn or None for one group of
# encodings; _build_arm files them by bits 27-20 and 7-4.
DP = ('and', 'eor', 'sub', 'rsb', 'add', 'adc', 'sbc', 'rsc',
      'tst', 'teq', 'cmp', 'cmn', 'orr', 'mov', 'bic', 'mvn')


def _dp_result(names, w, addr, rd, ops, reads_pc):
    cond = w >> 28
    if rd == PC:
        return Insn(addr, 4, names[cond], ops, 'jump', cond, None,
                    cond == AL, None, reads_pc)
    return Insn(addr, 4, names[cond], ops, 'op', cond, None, False, None,
                reads_pc)


def _dp_compare(op, imm):
    names = _conds(DP[op])
    table = IMM12_TEXT if imm else OP2

    def handler(w, addr):
        rn, op2 = w >> 16 & 15, table[w & 0xFFF]
        if op2 is None or w & 0xF000 or rn == PC and not imm and w & 16:
            return None
        cond = w >> 28
        return Insn(addr, 4, names[cond],
                    f'{REGS[rn]}, {op2}', 'op', cond, None, False, None,
                    rn == PC or not imm and w & 15 == PC)
    return handler


def _dp_move(op, s, imm):
    names = _conds(DP[op] + s)
    table = IMM12_TEXT if imm else OP2
    # a shifted mov is spelled as the shift itself
    shifts = None if imm or DP[op] != 'mov' else \
        [_conds(n + s) for n in ('lsl', 'lsr', 'asr', 'ror')]
    rrx = _conds('rrx' + s)

    def handler(w, addr):
        rd, op2 = w >> 12 & 15, table[w & 0xFFF]
        if w & 0xF0000 or op2 is None:
            return None
        reads_pc = not imm and w & 15 == PC
        if not imm and w & 16 and rd == PC:
            return None
        if shifts and w & 0xFF0:
            kind = w >> 5 & 3
            if w & 0xFF0 == 0x60:
                return _dp_result(rrx, w, addr, rd,
                                  f'{REGS[rd]}, {REGS[w & 15]}', reads_pc)
            amount = REGS[w >> 8 & 15] if w & 16 else \
                '#%d' % (w >> 7 & 31 or 32)
            return _dp_result(shifts[kind], w, addr, rd,
                              f'{REGS[rd]}, {REGS[w & 15]}, {amount}',
                              reads_pc)
        return _dp_result(names, w, addr, rd, f'{REGS[rd]}, {op2}', reads_pc)
    return handler


def _dp_imm(op, s):
    names = _conds(DP[op] + s)
    sign = {'add': 1, 'sub': -1}.get(DP[op])

    def handler(w, addr):
        rd, rn, imm = w >> 12 & 15, w >> 16 & 15, w & 0xFFF
        ops = f'{REGS[rd]}, {REGS[rn]}, {IMM12_TEXT[imm]}'
        cond = w >> 28
        if rn == PC and sign:
            target = addr + 8 + sign * IMM12[imm] & M32
            if sign > 0 and IMM12[imm] >> 31:
                # the assembler mistakes these for negative offsets
                ops = (f'{REGS[rd]}, pc, {_num(imm & 0xFF)}, '
                       f'{imm >> 7 & 30}')
            return Insn(addr, 4, names[cond], ops,
                        'jump' if rd == PC else 'adr', cond, target,
                        rd == PC and cond == AL, None, True)
        return _dp_result(names, w, addr, rd, ops, rn == PC)
    return handler


def _dp_reg(op, s):
    names = _conds(DP[op] + s)

    def handler(w, addr):
        rd, rn, op2 = w >> 12 & 15, w >> 16 & 15, OP2[w & 0xFFF]
        if op2 is None or w & 16 and (rd == PC or rn == PC):
            return None
        return _dp_result(names, w, addr, rd, f'{REGS[rd]}, {REGS[rn]}, {op2}',
                          rn == PC or w & 15 == PC)
    return handler


def _op(names, w, addr, ops, reads_pc=False):
    cond = w >> 28
    return Insn(addr, 4, names[cond], ops, 'op', cond, None, False, None,
                reads_pc)


_MRS, _MSR = _conds('mrs'), _conds('msr')
_BX, _BLX, _CLZ = _conds('bx'), _conds('blx'), _conds('clz')
_SVC = _conds('svc')


def _mrs(w, addr):
    if w & 0xF0FFF != 0xF0000 or w >> 12 & 15 == PC:
        return None
    return _op(_MRS, w, addr, '%s, %s' % (
        REGS[w >> 12 & 15], 'spsr' if w >> 22 & 1 else 'cpsr'))


def _msr_reg(w, addr):
    if w & 0xFFF0 != 0xF000 or not w & 0xF0000 or w & 15 == PC:
        return None
    return _op(_MSR, w, addr, '%s, %s' % (
        PSR[w >> 18 & 16 | w >> 16 & 15], REGS[w & 15]))


def _msr_imm(w, addr):
    text = IMM12_TEXT[w & 0xFFF]
    # this instruction has no spelling for a chosen rotation
    if w & 0xF000 != 0xF000 or not w & 0xF0000 or ',' in text:
        return None
    return _op(_MSR, w, addr, '%s, %s' % (
        PSR[w >> 18 & 16 | w >> 16 & 15], text))


def _bx(w, addr):
    if w & 0xFFFF0 != 0xFFF10:
        return None
    cond, rm = w >> 28, w & 15
    return Insn(addr, 4, _BX[cond], REGS[rm], 'jump', cond, None, cond == AL,
                None, rm == PC)


def _blx_reg(w, addr):
    if w & 0xFFFF0 != 0xFFF30 or w & 15 == PC:
        return None
    return Insn(addr, 4, _BLX[w >> 28], REGS[w & 15], 'icall', w >> 28)


def _clz(w, addr):
    rd, rm = w >> 12 & 15, w & 15
    if w & 0xF0F00 != 0xF0F00 or rd == PC or rm == PC:
        return None
    return _op(_CLZ, w, addr, f'{REGS[rd]}, {REGS[rm]}')


def _bkpt(w, addr):
    if w >> 28 != AL:
        return None
    return Insn(addr, 4, 'bkpt', _num(w >> 4 & 0xFFF0 | w & 15))


def _saturating(stem):
    names = _conds(stem)

    def handler(w, addr):
        rn, rd, rm = w >> 16 & 15, w >> 12 & 15, w & 15
        if w & 0xF00 or PC in (rn, rd, rm):
            return None
        return _op(names, w, addr, f'{REGS[rd]}, {REGS[rm]}, {REGS[rn]}')
    return handler


def _dsp_multiply(op, lo):
    """16-bit multiplies: smla, smlaw/smulw, smlal, smul."""
    x, y = 'bt'[lo >> 1 & 1], 'bt'[lo >> 2 & 1]
    if op == 1:
        three, stem = x == 't', ('smlaw', 'smulw')[x == 't'] + y
    else:
        three, stem = op == 3, ('smla', '', 'smlal', 'smul')[op] + x + y
    names = _conds(stem)

    def handler(w, addr):
        hi, ra, rs, rm = w >> 16 & 15, w >> 12 & 15, w >> 8 & 15, w & 15
        if PC in (hi, rs, rm):
            return None
        if three:
            if ra:
                return None
            ops = f'{REGS[hi]}, {REGS[rm]}, {REGS[rs]}'
        elif ra == PC:
            return None
        elif op == 2:
            if hi == ra:
                return None
            ops = f'{REGS[ra]}, {REGS[hi]}, {REGS[rm]}, {REGS[rs]}'
        else:
            ops = f'{REGS[hi]}, {REGS[rm]}, {REGS[rs]}, {REGS[ra]}'
        return _op(names, w, addr, ops)
    return handler


def _multiply(op, s):
    names = _conds(('mul', 'mla', '', '', 'umull', 'umlal', 'smull',
                    'smlal')[op] + s)

    def handler(w, addr):
        rd, rn, rs, rm = w >> 16 & 15, w >> 12 & 15, w >> 8 & 15, w & 15
        if rd == PC or rn == PC or rs == PC or rm == PC or \
                (rd == rm and op > 1):
            return None
        if op == 0:
            if rn:
                return None
            ops = f'{REGS[rd]}, {REGS[rm]}, {REGS[rs]}'
        elif op == 1:
            ops = f'{REGS[rd]}, {REGS[rm]}, {REGS[rs]}, {REGS[rn]}'
        else:
            if rn == rd or rn == rm:
                return None
            ops = f'{REGS[rn]}, {REGS[rd]}, {REGS[rm]}, {REGS[rs]}'
        return _op(names, w, addr, ops)
    return handler


def _swap(byte):
    names = _conds('swpb' if byte else 'swp')

    def handler(w, addr):
        rn, rd, rm = w >> 16 & 15, w >> 12 & 15, w & 15
        if w & 0xF00 or PC in (rn, rd, rm) or rn in (rd, rm):
            return None
        return _op(names, w, addr, f'{REGS[rd]}, {REGS[rm]}, [{REGS[rn]}]')
    return handler


def _literal(names, w, addr, dest, rd, off):
    """A load from pc plus or minus a constant."""
    cond, up = w >> 28, w >> 23 & 1
    target = addr + 8 + (off if up else -off) & M32
    # a label can only give +0, so -0 stays numeric
    ops = dest + (', {t}' if off or up else ', [pc, #-0]')
    if rd == PC:
        return Insn(addr, 4, names[cond], ops, 'jump', cond, target,
                    cond == AL)
    return Insn(addr, 4, names[cond], ops, 'load', cond, target)


def _transfer(up_bits, by_reg):
    """Word and byte loads and stores; `up_bits` is bits 24-20."""
    pre, byte = up_bits >> 4 & 1, up_bits >> 2 & 1
    wback, load = up_bits >> 1 & 1, up_bits & 1
    up = up_bits >> 3 & 1
    names = _conds(('str', 'ldr')[load] + 'b' * byte +
                   't' * (not pre and wback))
    changes = not pre or wback
    user = not pre and wback
    sign, up12 = '' if up else '-', up << 12
    bang = '!' if wback else ''

    def handler(w, addr):
        rn, rd = w >> 16 & 15, w >> 12 & 15
        if changes and (rn == PC or rn == rd) or \
                rd == PC and (byte or user or not by_reg and rn == PC
                              and w & 3):
            return None
        if by_reg:
            rm = w & 15
            if rm == PC or changes and rm == rn:
                return None
            off = sign + OP2[w & 0xFFF]
            ops = f'{REGS[rd]}, [{REGS[rn]}, {off}]{bang}' if pre else \
                f'{REGS[rd]}, [{REGS[rn]}], {off}'
        elif changes:
            off = NUM[up12 | w & 0xFFF]
            ops = f'{REGS[rd]}, [{REGS[rn]}, {off}]!' if pre else \
                f'{REGS[rd]}, [{REGS[rn]}], {off}'
        elif rn == PC and load:
            return _literal(names, w, addr, REGS[rd], rd, w & 0xFFF)
        else:
            ops = f'{REGS[rd]}, [{REGS[rn]}{OFF[up12 | w & 0xFFF]}]'
        cond = w >> 28
        if load and rd == PC:
            return Insn(addr, 4, names[cond], ops, 'jump', cond, None,
                        cond == AL, None, rn == PC)
        return Insn(addr, 4, names[cond], ops, 'op', cond, None, False, None,
                    rn == PC or not load and rd == PC)
    return handler


def _transfer_extra(up_bits, sh):
    """Halfword, signed and doubleword loads and stores."""
    pre, up, by_imm = up_bits >> 4 & 1, up_bits >> 3 & 1, up_bits >> 2 & 1
    wback, load = up_bits >> 1 & 1, up_bits & 1
    double = not load and sh > 1
    stem = ('ldrh', 'ldrsb', 'ldrsh')[sh - 1] if load else \
        ('strh', 'ldrd', 'strd')[sh - 1]
    names = _conds(stem)
    loads = load or sh == 2
    changes = not pre or wback
    sign, up12 = '' if up else '-', up << 12
    bang = '!' if wback else ''

    def handler(w, addr):
        rn, rd, rm = w >> 16 & 15, w >> 12 & 15, w & 15
        if rd == PC or changes and (rn == PC or rn == rd):
            return None
        dest = REGS[rd]
        if double:
            if rd & 1 or rd == LR or changes and rn == rd + 1:
                return None
            dest = f'{dest}, {REGS[rd + 1]}'
        if not by_imm:
            if w & 0xF00 or rm == PC or changes and rm == rn or \
                    double and loads and rm & 14 == rd:
                return None
            ops = f'{dest}, [{REGS[rn]}, {sign}{REGS[rm]}]{bang}' if pre \
                else f'{dest}, [{REGS[rn]}], {sign}{REGS[rm]}'
        else:
            off = w >> 4 & 0xF0 | rm
            if changes:
                ops = f'{dest}, [{REGS[rn]}, {NUM[up12 | off]}]!' if pre \
                    else f'{dest}, [{REGS[rn]}], {NUM[up12 | off]}'
            elif rn == PC and loads:
                return _literal(names, w, addr, dest, rd, off)
            else:
                ops = f'{dest}, [{REGS[rn]}{OFF[up12 | off]}]'
        return _op(names, w, addr, ops, rn == PC)
    return handler


def _block(up_bits):
    """Block transfers, with push and pop where they encode the same."""
    mode = ('da', 'ia', 'db', 'ib')[up_bits >> 3]
    user, wback, load = up_bits >> 2 & 1, up_bits >> 1 & 1, up_bits & 1
    names = _conds(('stm', 'ldm')[load] + mode)
    # with one register, push and pop mean str and ldr
    stack = None
    if wback and not user:
        stack = {'stmdb': _conds('push'),
                 'ldmia': _conds('pop')}.get(names[AL])
    tail = '^' if user else ''
    bang = '!' if wback else ''

    def handler(w, addr):
        rn, mask = w >> 16 & 15, w & 0xFFFF
        if not mask or rn == PC:
            return None
        to_pc = load and mask >> PC
        if wback:
            # The base may only be stored, and only as the first register.
            # User-bank loads and stores with write-back are let through:
            # formally unpredictable, but context switches use them, the base
            # in the list included.
            if mask >> rn & 1 and (load and (not user or to_pc)
                                   or not load and mask & (1 << rn) - 1):
                return None
        cond = w >> 28
        if stack and rn == SP and mask & mask - 1:
            mnem, ops = stack[cond], REGLIST[mask]
        else:
            mnem = names[cond]
            ops = f'{REGS[rn]}{bang}, {REGLIST[mask]}{tail}'
        if to_pc:
            return Insn(addr, 4, mnem, ops, 'jump', cond, None, cond == AL)
        return Insn(addr, 4, mnem, ops, 'op', cond, None, False, None,
                    mask >> PC == 1)
    return handler


def _branch(link):
    names = _conds('bl' if link else 'b')
    kind = 'call' if link else 'branch'

    def handler(w, addr):
        off = (w & 0xFFFFFF ^ 0x800000) - 0x800000
        cond = w >> 28
        return Insn(addr, 4, names[cond], '{t}', kind, cond,
                    addr + 8 + off * 4 & M32, not link and cond == AL, False)
    return handler


def _svc(w, addr):
    return _op(_SVC, w, addr, _num(w & 0xFFFFFF))


# Coprocessor builders take the names for all 16 condition values, so that the
# unconditional "2" forms can use the same handlers.
def _coproc_move(names, load):
    def handler(w, addr):
        rd = w >> 12 & 15
        if rd == PC:
            if not load:
                return None
            dest = 'APSR_nzcv' if w >> 28 < 15 else 'pc'
        else:
            dest = REGS[rd]
        return _copro(names, w, addr, f'p{w >> 8 & 15}, {w >> 21 & 7}, {dest},'
                      f' c{w >> 16 & 15}, c{w & 15}, {w >> 5 & 7}')
    return handler


def _coproc_op(names):
    def handler(w, addr):
        return _copro(names, w, addr, f'p{w >> 8 & 15}, {w >> 20 & 15}, '
                      f'c{w >> 12 & 15}, c{w >> 16 & 15}, c{w & 15}, '
                      f'{w >> 5 & 7}')
    return handler


def _coproc_pair(names, load):
    def handler(w, addr):
        rn, rd = w >> 16 & 15, w >> 12 & 15
        if rn == PC or rd == PC or load and rn == rd:
            return None
        return _copro(names, w, addr, f'p{w >> 8 & 15}, {w >> 4 & 15}, '
                      f'{REGS[rd]}, {REGS[rn]}, c{w & 15}')
    return handler


def _coproc_memory(names, names_long, up_bits):
    pre, up12, wback = up_bits >> 4, (up_bits & 8) << 9, up_bits >> 1 & 1
    names = names_long if up_bits & 4 else names

    def handler(w, addr):
        rn, off = w >> 16 & 15, w & 0xFF
        # the assembler scales offsets for coprocessor 9 by 2 instead of 4
        if wback and rn == PC or \
                off and w & 0xF00 == 0x900 and (pre or wback):
            return None
        head = f'p{w >> 8 & 15}, c{w >> 12 & 15}, [{REGS[rn]}'
        if pre:
            ops = f'{head}, {NUM[up12 | off * 4]}]!' if wback else \
                f'{head}{OFF[up12 | off * 4]}]'
        elif wback:
            ops = f'{head}], {NUM[up12 | off * 4]}'
        else:
            ops = f'{head}], {{{off}}}'
        return _copro(names, w, addr, ops, rn == PC)
    return handler


def _copro(names, w, addr, ops, reads_pc=False):
    cond = w >> 28
    return Insn(addr, 4, names[cond], ops, 'op', AL if cond == 15 else cond,
                None, False, None, reads_pc)


def _coprocessor(hi, lo, v5, names):
    """Handler for bits 27-20 = `hi`, 7-4 = `lo`; None if undefined.
    `names` turns a stem into its names by condition."""
    if hi < 0xE0:
        up_bits = hi & 31
        if up_bits & 0x1A == 0:
            if up_bits & 4 and v5:
                stem = 'mrrc' if hi & 1 else 'mcrr'
                return _coproc_pair(names(stem), hi & 1)
            return None
        stem = 'ldc' if hi & 1 else 'stc'
        return _coproc_memory(names(stem), names(stem, 'l'), up_bits)
    if not lo & 1:
        return _coproc_op(names('cdp'))
    return _coproc_move(names('mrc' if hi & 1 else 'mcr'), hi & 1)


def _arm_handler(hi, lo, v5):
    """Pick the handler for bits 27-20 = `hi` and bits 7-4 = `lo`."""
    group = hi >> 5
    op, s = hi >> 1 & 15, 's' * (hi & 1)
    if group == 0:
        if lo & 9 == 9:
            sh = lo >> 1 & 3
            if sh:
                if not hi & 0x10 and hi & 2:
                    return None
                if not hi & 1 and sh > 1 and not v5:
                    return None
                return _transfer_extra(hi, sh)
            if hi < 16:
                return None if op in (2, 3) else _multiply(op, s)
            return _swap(hi >> 2 & 1) if hi in (0x10, 0x14) else None
        if 8 <= op < 12:
            if s:
                return _dp_compare(op, False)
            if lo == 0:
                return _msr_reg if hi & 2 else _mrs
            if lo == 1 and hi == 0x12:
                return _bx
            if not v5:
                return None
            if lo & 8:
                return _dsp_multiply(op & 3, lo)
            if lo == 5:
                return _saturating(('qadd', 'qsub', 'qdadd', 'qdsub')[op & 3])
            return {(0x12, 3): _blx_reg, (0x16, 1): _clz,
                    (0x12, 7): _bkpt}.get((hi, lo))
        if op in (13, 15):
            return _dp_move(op, s, False)
        return _dp_reg(op, s)
    if group == 1:
        if 8 <= op < 12:
            if s:
                return _dp_compare(op, True)
            return _msr_imm if hi & 2 else None
        return _dp_move(op, s, True) if op in (13, 15) else _dp_imm(op, s)
    if group == 2:
        return _transfer(hi & 31, False)
    if group == 3:
        return None if lo & 1 else _transfer(hi & 31, True)
    if group == 4:
        return _block(hi & 31)
    if group == 5:
        return _branch(hi >> 4 & 1)
    if hi >= 0xF0:
        return _svc
    return _coprocessor(hi, lo, v5, lambda stem, tail='': _conds(stem + tail))


def _build_arm(v5):
    return [_arm_handler(i >> 4, i & 15, v5) for i in range(4096)]


ARM_V5, ARM_V4 = _build_arm(True), _build_arm(False)
# bits 27-20 and 7-4 of the coprocessor instructions with condition field 15
ARM_ALWAYS = [None] * 0xC00 + [
    None if i >> 4 in (0xC4, 0xC5) or i >= 0xF00 else
    _coprocessor(i >> 4, i & 15, True,
                 lambda stem, tail='': (None,) * 15 + (stem + '2' + tail,))
    for i in range(0xC00, 0x1000)]


def _always(w, addr):
    """Condition field 15: blx, pld and the second coprocessor space."""
    hi = w >> 20 & 0xFF
    if hi >> 5 == 5:
        off = (w & 0xFFFFFF ^ 0x800000) - 0x800000
        return Insn(addr, 4, 'blx', '{t}', 'call', AL,
                    addr + 8 + off * 4 + (hi >> 3 & 2) & M32, False, True)
    if hi & 0xD7 == 0x55 and w >> 12 & 15 == PC:
        rn, up = w >> 16 & 15, w >> 23 & 1
        if not hi & 0x20:
            off = OFF[up << 12 | w & 0xFFF]
        elif w & 16 or w & 15 == PC:
            return None
        else:
            off = (', ' if up else ', -') + OP2[w & 0xFFF]
        return Insn(addr, 4, 'pld', f'[{REGS[rn]}{off}]', reads_pc=rn == PC)
    handler = ARM_ALWAYS[hi << 4 | w >> 4 & 15]
    return handler(w, addr) if handler else None


def decode_arm(word, addr, v5=True):
    """Decode one ARM word, or return None if it has to stay data."""
    if word >= 0xF0000000:
        return _always(word, addr) if v5 else None
    handler = (ARM_V5 if v5 else ARM_V4)[word >> 16 & 0xFF0 | word >> 4 & 15]
    return handler(word, addr) if handler else None


# -- Thumb state -----------------------------------------------------------
T_ALU = ('ands', 'eors', 'lsls', 'lsrs', 'asrs', 'adcs', 'sbcs', 'rors',
         'tst', 'rsbs', 'cmp', 'cmn', 'orrs', 'muls', 'bics', 'mvns')
T_BCC = _conds('b')


def _t_fixed(h, v5):
    """Thumb instructions whose text does not depend on their address, as
    (mnem, ops, kind, ends, reads_pc)."""
    top = h >> 11
    lo, mid = REGS[h & 7], REGS[h >> 3 & 7]
    if top < 3:
        n = h >> 6 & 31
        if not h >> 6:
            return 'movs', f'{lo}, {mid}', 'op', False, False
        return (('lsls', 'lsrs', 'asrs')[top], f'{lo}, {mid}, #{n or 32}',
                'op', False, False)
    if top == 3:
        n = h >> 6 & 7
        name = 'subs' if h & 0x200 else 'adds'
        ops = f'{lo}, {mid}, ' + ('#%d' % n if h & 0x400 else REGS[n])
        if h & 0x400 and lo == mid:
            # Compilers use this form, but the assembler always turns the
            # text into the 8-bit one: give the encoding, text as a comment.
            name, ops = '.inst.n', f'0x{h:04x}  @ {name} {ops}'
        return name, ops, 'op', False, False
    if top < 8:
        rd, imm = REGS[h >> 8 & 7], _num(h & 0xFF)
        name = ('movs', 'cmp', 'adds', 'subs')[top & 3]
        ops = f'{rd}, {imm}' if top < 6 else f'{rd}, {rd}, {imm}'
        return name, ops, 'op', False, False
    if h < 0x4400:
        op = h >> 6 & 15
        ops = f'{lo}, {mid}'
        if op == 9:
            ops += ', #0'
        elif op == 13:
            if h & 7 == h >> 3 & 7:
                return None
            ops += ', ' + lo
        elif op in (2, 3, 4, 5, 6, 7, 0, 1, 12, 14):
            ops = f'{lo}, {ops}'
        return T_ALU[op], ops, 'op', False, False
    if h < 0x4800:
        op, rd, rm = h >> 8 & 3, h >> 4 & 8 | h & 7, h >> 3 & 15
        if op == 3:
            if h & 7 or h & 0x80 and (not v5 or rm == PC):
                return None
            if h & 0x80:
                return 'blx', REGS[rm], 'icall', False, False
            return 'bx', REGS[rm], 'jump', True, rm == PC
        if rd < 8 and rm < 8:
            return None
        ops = f'{REGS[rd]}, {REGS[rm]}'
        if op == 1:
            if rd == PC or rm == PC:
                return None
            return 'cmp', ops, 'op', False, False
        jump = rd == PC
        return (('add', '', 'mov')[op], ops, 'jump' if jump else 'op', jump,
                rm == PC or jump and op == 0)
    if h < 0x6000:
        name = ('str', 'strh', 'strb', 'ldrsb', 'ldr', 'ldrh', 'ldrb',
                'ldrsh')[h >> 9 & 7]
        return (name, f'{lo}, [{mid}, {REGS[h >> 6 & 7]}]', 'op', False,
                False)
    if h < 0x9000:
        name, scale = (('str', 4), ('ldr', 4), ('strb', 1), ('ldrb', 1),
                       ('strh', 2), ('ldrh', 2))[top - 12]
        off = OFF[0x1000 | (h >> 6 & 31) * scale]
        return name, f'{lo}, [{mid}{off}]', 'op', False, False
    rd, off = REGS[h >> 8 & 7], (h & 0xFF) * 4
    if h < 0xA000:
        return ('ldr' if top & 1 else 'str',
                f'{rd}, [sp{OFF[0x1000 | off]}]', 'op', False, False)
    if h < 0xB000:                                  # add rd, sp, #imm
        return 'add', f'{rd}, sp, {_num(off)}', 'op', False, False
    if h < 0xC000:
        if h < 0xB100:
            return ('sub' if h & 0x80 else 'add',
                    f'sp, sp, {_num((h & 0x7F) * 4)}', 'op', False, False)
        if h & 0x0600 == 0x0400:
            mask, load, extra = h & 0xFF, h & 0x800, h >> 8 & 1
            if extra:
                mask |= 1 << (PC if load else LR)
            if not mask:
                return None
            jump = bool(load and extra)
            return ('pop' if load else 'push', REGLIST[mask],
                    'jump' if jump else 'op', jump, False)
        if h >> 8 == 0xBE and v5:
            return 'bkpt', _num(h & 0xFF), 'op', False, False
        return None
    rn, mask = h >> 8 & 7, h & 0xFF
    listed = mask >> rn & 1
    if not mask:
        return None
    if h < 0xC800:
        if listed and mask & (1 << rn) - 1:
            return None
        return 'stmia', f'{rd}!, {REGLIST[mask]}', 'op', False, False
    return ('ldmia', f"{rd}{'' if listed else '!'}, {REGLIST[mask]}", 'op',
            False, False)


THUMB_V5, THUMB_V4 = [False] * 0x10000, [False] * 0x10000   # filled as used


def decode_thumb(half, addr, next_half, v5=True):
    """Decode one Thumb halfword, or a bl/blx pair together with `next_half`
    (None at the end of the data).  A lone half of a pair gives None."""
    if half < 0xD000:
        top = half >> 11
        if top == 9:
            return Insn(addr, 2, 'ldr', REGS[half >> 8 & 7] + ', {t}', 'load',
                        AL, (addr & ~3) + 4 + (half & 0xFF) * 4 & M32)
        if top == 20:
            off = (half & 0xFF) * 4
            return Insn(addr, 2, 'add',
                        f'{REGS[half >> 8 & 7]}, pc, {_num(off)}', 'adr', AL,
                        (addr & ~3) + 4 + off & M32, False, None, True)
        cache = THUMB_V5 if v5 else THUMB_V4
        entry = cache[half]
        if entry is False:
            entry = cache[half] = _t_fixed(half, v5)
        if entry is None:
            return None
        mnem, ops, kind, ends, reads_pc = entry
        return Insn(addr, 2, mnem, ops, kind, AL, None, ends, None, reads_pc)
    if half < 0xE000:
        cond = half >> 8 & 15
        if cond == 15:
            return Insn(addr, 2, 'svc', _num(half & 0xFF))
        if cond == AL:
            return None
        off = (half & 0xFF ^ 0x80) - 0x80
        return Insn(addr, 2, T_BCC[cond], '{t}', 'branch', cond,
                    addr + 4 + off * 2 & M32, False, True)
    if half < 0xE800:
        off = (half & 0x7FF ^ 0x400) - 0x400
        return Insn(addr, 2, 'b', '{t}', 'branch', AL,
                    addr + 4 + off * 2 & M32, True, True)
    if half >> 11 != 30 or next_half is None:
        return None
    target = addr + 4 + ((half & 0x7FF ^ 0x400) - 0x400 << 12) + \
        ((next_half & 0x7FF) << 1)
    if next_half >= 0xF800:
        return Insn(addr, 4, 'bl', '{t}', 'call', AL, target & M32, False,
                    True)
    if next_half >> 11 == 29 and v5 and not next_half & 1:
        return Insn(addr, 4, 'blx', '{t}', 'call', AL, target & M32 & ~3,
                    False, False)
    return None
