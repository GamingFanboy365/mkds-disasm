"""Round-trip test: decoded text must assemble back to the same bytes."""
import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                '..', 'tools'))

from mkds.armdis import decode_arm, decode_thumb  # noqa: E402

AS, OBJCOPY = 'arm-none-eabi-as', 'arm-none-eabi-objcopy'
BASE = 0x02000000
# remarks about style, or about user-bank transfers with write-back
REMARKS = ('Assembler messages:', 'is deprecated', 'is not really useful',
           'writeback of base register is UNPREDICTABLE',
           'writeback of base register when in register list is',
           'should be different in mul', 'should be different in mla')
ALWAYS = 0xE0000000

# (fixed bits, mask of the fixed bits) for every ARM instruction class
ARM_CLASSES = [
    (0x00000000, 0x0E000010),       # data processing, shift by constant
    (0x01A00000, 0x0FEF0010),       # mov, shift by constant
    (0x00000010, 0x0E000090),       # data processing, shift by register
    (0x01A00010, 0x0FEF0090),       # mov, shift by register
    (0x01100000, 0x0D90F010),       # compares
    (0x02000000, 0x0E000000),       # data processing, constant
    (0x03A00000, 0x0FAF0000),       # mov, mvn, constant
    (0x024F0000, 0x0F6F0000),       # sub from pc
    (0x028F0000, 0x0FEF0000),       # add to pc
    (0x00000090, 0x0FC000F0),       # mul, mla
    (0x00000090, 0x0FE0F0F0),       # mul
    (0x00800090, 0x0F8000F0),       # long multiplies
    (0x01000090, 0x0FB00FF0),       # swp
    (0x01000080, 0x0F900090),       # 16-bit multiplies
    (0x01200080, 0x0FB0F090),       # smulw, smul
    (0x01000050, 0x0F900FF0),       # saturating arithmetic
    (0x016F0F10, 0x0FFF0FF0),       # clz
    (0x010F0000, 0x0FBF0FFF),       # mrs
    (0x0120F000, 0x0FB0FFF0),       # msr, register
    (0x0320F000, 0x0FB0F000),       # msr, constant
    (0x012FFF10, 0x0FFFFFD0),       # bx, blx
    (0xE1200070, 0xFFF000F0),       # bkpt
    (0x04000000, 0x0E000000),       # ldr, str, constant offset
    (0x051F0000, 0x0F3F0000),       # ldr, pc-relative
    (0x06000000, 0x0E000010),       # ldr, str, register offset
    (0x00400090, 0x0E400090),       # halfword and double, constant offset
    (0x014F0090, 0x0F6F0090),       # the same, pc-relative
    (0x00000090, 0x0E400F90),       # halfword and double, register offset
    (0x08000000, 0x0E000000),       # ldm, stm
    (0x08BD0000, 0x0FBF0000),       # ldm from sp
    (0x092D0000, 0x0FBF0000),       # stm to sp
    (0x0A000000, 0x0E000000),       # b, bl
    (0xFA000000, 0xFE000000),       # blx
    (0x0C000000, 0x0E000000),       # ldc, stc, mcrr, mrrc
    (0x0C400000, 0x0FE00000),       # mcrr, mrrc
    (0x0E000000, 0x0F000000),       # cdp, mcr, mrc
    (0x0E000F10, 0x0F000F10),       # mcr, mrc on p15
    (0xFC000000, 0xFE000000),       # unconditional coprocessor transfers
    (0xFE000000, 0xFF000000),       # unconditional coprocessor operations
    (0x0F000000, 0x0F000000),       # svc
    (0xF550F000, 0xFF70F000),       # pld, constant offset
    (0xF750F000, 0xFF70F010),       # pld, register offset
    (0xF0000000, 0xF0000000),       # everything unconditional
    (0x00000000, 0x00000000),       # anything
]
PER_CLASS = 6000

# encodings that must decode, with their text
ARM_KNOWN = [
    (0xE1A00000, 'mov r0, r0'), (0xE3A00001, 'mov r0, #1'),
    (0xE3A00101, 'mov r0, #0x40000000'), (0xE3A00F01, 'mov r0, #1, 30'),
    (0xE3A00010, 'mov r0, #0x10'), (0xE3A00B02, 'mov r0, #0x800'),
    (0xE3A00104, 'mov r0, #4, 2'), (0xE3E00000, 'mvn r0, #0'),
    (0xE0810002, 'add r0, r1, r2'), (0x00910102, 'addseq r0, r1, r2, lsl #2'),
    (0xE1A00121, 'lsr r0, r1, #2'), (0xE1A00211, 'lsl r0, r1, r2'),
    (0xE1A00061, 'rrx r0, r1'), (0xE2400A01, 'sub r0, r0, #0x1000'),
    (0xE3500000, 'cmp r0, #0'), (0xE1100001, 'tst r0, r1'),
    (0xE28F0004, 'add r0, pc, #4'), (0xE08FF100, 'add pc, pc, r0, lsl #2'),
    (0x908FF100, 'addls pc, pc, r0, lsl #2'), (0xE1A0F00E, 'mov pc, lr'),
    (0xE12FFF1E, 'bx lr'), (0x012FFF1E, 'bxeq lr'), (0xE12FFF31, 'blx r1'),
    (0xE5910000, 'ldr r0, [r1]'), (0xE5910010, 'ldr r0, [r1, #0x10]'),
    (0xE5110010, 'ldr r0, [r1, #-0x10]'), (0xE4910004, 'ldr r0, [r1], #4'),
    (0xE5B10004, 'ldr r0, [r1, #4]!'),
    (0xE7910102, 'ldr r0, [r1, r2, lsl #2]'),
    (0xE5110000, 'ldr r0, [r1, #-0]'), (0x05D10000, 'ldrbeq r0, [r1]'),
    (0xE59F0008, 'ldr r0, 0x2000010'), (0xE51F0008, 'ldr r0, 0x2000000'),
    (0xE51FF004, 'ldr pc, 0x2000004'),
    (0xE79FF100, 'ldr pc, [pc, r0, lsl #2]'),
    (0xE1D100B2, 'ldrh r0, [r1, #2]'), (0xE19100F2, 'ldrsh r0, [r1, r2]'),
    (0xE1D100D1, 'ldrsb r0, [r1, #1]'), (0xE1C100B0, 'strh r0, [r1]'),
    (0xE1C100D8, 'ldrd r0, r1, [r1, #8]'), (0xE1C200F0, 'strd r0, r1, [r2]'),
    (0xE92D4070, 'push {r4-r6, lr}'), (0xE8BD8030, 'pop {r4, r5, pc}'),
    (0xE92D4000, 'stmdb sp!, {lr}'), (0xE8BD8000, 'ldmia sp!, {pc}'),
    (0x189D0003, 'ldmiane sp, {r0, r1}'),
    (0xE8C07FFF, 'stmia r0, {r0-r12, sp, lr}^'),
    (0xE9E07FFC, 'stmib r0!, {r2-r12, sp, lr}^'),
    (0xE9F17FFF, 'ldmib r1!, {r0-r12, sp, lr}^'), (0xE8B10002, None),
    (0xE0000291, 'mul r0, r1, r2'), (0xE0203291, 'mla r0, r1, r2, r3'),
    (0xE0810392, 'umull r0, r1, r2, r3'), (0xE0C10392, 'smull r0, r1, r2, r3'),
    (0xE1600281, 'smulbb r0, r1, r2'), (0xE10032C1, 'smlabt r0, r1, r2, r3'),
    (0xE12002A1, 'smulwb r0, r1, r2'), (0xE1020051, 'qadd r0, r1, r2'),
    (0xE16F0F11, 'clz r0, r1'), (0xE1010092, 'swp r0, r2, [r1]'),
    (0xE10F0000, 'mrs r0, cpsr'), (0xE121F000, 'msr cpsr_c, r0'),
    (0xE321F01F, 'msr cpsr_c, #0x1f'),
    (0xEE070F9A, 'mcr p15, 0, r0, c7, c10, 4'),
    (0xEE110F10, 'mrc p15, 0, r0, c1, c0, 0'), (0xEF000006, 'svc #6'),
    (0xE1200071, 'bkpt #1'), (0xF5D0F020, 'pld [r0, #0x20]'),
    (0xEAFFFFFE, 'b 0x2000000'), (0x1A000000, 'bne 0x2000008'),
    (0xEB000001, 'bl 0x200000c'), (0xFB000000, 'blx 0x200000a'),
]
THUMB_KNOWN = [
    (0x2001, 'movs r0, #1'), (0x0008, 'movs r0, r1'),
    (0x0088, 'lsls r0, r1, #2'), (0x0808, 'lsrs r0, r1, #32'),
    (0x1888, 'adds r0, r1, r2'), (0x1C40, '.inst.n 0x1c40  @ adds r0, r0, #1'),
    (0x1C48, 'adds r0, r1, #1'), (0x1C08, 'adds r0, r1, #0'),
    (0x3010, 'adds r0, r0, #0x10'), (0x3801, 'subs r0, r0, #1'),
    (0x2800, 'cmp r0, #0'), (0x4288, 'cmp r0, r1'),
    (0x4008, 'ands r0, r0, r1'), (0x4248, 'rsbs r0, r1, #0'),
    (0x4348, 'muls r0, r1, r0'), (0x4680, 'mov r8, r0'),
    (0x46C0, 'mov r8, r8'), (0x4478, 'add r0, pc'), (0x4469, 'add r1, sp'),
    (0x4687, 'mov pc, r0'), (0x4770, 'bx lr'), (0x4778, 'bx pc'),
    (0x4788, 'blx r1'), (0x4801, 'ldr r0, 0x2000008'),
    (0x5888, 'ldr r0, [r1, r2]'), (0x6848, 'ldr r0, [r1, #4]'),
    (0x7808, 'ldrb r0, [r1]'), (0x8848, 'ldrh r0, [r1, #2]'),
    (0x9801, 'ldr r0, [sp, #4]'), (0xA001, 'add r0, pc, #4'),
    (0xA801, 'add r0, sp, #4'), (0xB002, 'add sp, sp, #8'),
    (0xB082, 'sub sp, sp, #8'), (0xB510, 'push {r4, lr}'),
    (0xBD10, 'pop {r4, pc}'), (0xC103, None), (0xC003, 'stmia r0!, {r0, r1}'),
    (0xC803, 'ldmia r0, {r0, r1}'), (0xC903, 'ldmia r1, {r0, r1}'),
    (0xC806, 'ldmia r0!, {r1, r2}'), (0xD0FE, 'beq 0x2000000'),
    (0xDF01, 'svc #1'), (0xE7FE, 'b 0x2000000'), (0xBE01, 'bkpt #1'),
]


def assemble(lines, cpu, mode):
    """Assemble the lines and return the bytes of the text section."""
    with tempfile.TemporaryDirectory() as tmp:
        src, obj, out = (os.path.join(tmp, n) for n in ('t.s', 't.o', 't.bin'))
        with open(src, 'w') as f:
            f.write('.syntax unified\n.text\n.balign 4\n.%s\n' % mode)
            f.write('\n'.join(lines))
            f.write('\n')
        run = subprocess.run([AS, '-mcpu=' + cpu, '-o', obj, src],
                             capture_output=True, text=True)
        messages = [m for m in run.stderr.splitlines()
                    if not any(r in m for r in REMARKS)]
        if run.returncode or messages:
            raise AssertionError('\n'.join(messages[:40]))
        subprocess.run([OBJCOPY, '-O', 'binary', '-j', '.text', obj, out],
                       check=True)
        with open(out, 'rb') as f:
            return f.read()


def spell(insn):
    """Text with the target written relative to the instruction itself."""
    return insn.text(lambda t: '. + %d' % (t - insn.addr))


def random_arm(rng):
    words = []
    for value, mask in ARM_CLASSES:
        for i in range(PER_CLASS):
            word = rng.getrandbits(32) & ~mask | value
            if i & 1 and not mask >> 28:
                word = word & 0x0FFFFFFF | ALWAYS
            words.append(word)
    return words


def random_thumb(rng):
    """Every halfword kept apart from its neighbours, then random pairs."""
    halves = []
    for half in range(0x10000):
        halves += (half, 0x46C0)
    for _ in range(20000):
        halves += (0xF000 | rng.getrandbits(11),
                   rng.choice((0xE800, 0xF800)) | rng.getrandbits(11))
    return halves


@unittest.skipUnless(shutil.which(AS) and shutil.which(OBJCOPY),
                     AS + ' is not installed')
class RoundTrip(unittest.TestCase):
    def compare(self, items, lines, cpu, mode):
        """`items` holds the expected bytes and text, one per line."""
        got = assemble(lines, cpu, mode)
        want = b''.join(items)
        if got == want:
            return
        at, bad = 0, []
        for raw, line in zip(items, lines):
            if got[at:at + len(raw)] != raw:
                bad.append('%s -> %s (%s)' % (
                    raw.hex(), got[at:at + len(raw)].hex(), line))
            at += len(raw)
        self.fail('%d differ, sizes %d/%d:\n%s' % (
            len(bad), len(want), len(got), '\n'.join(bad[:30])))

    def check_arm(self, v5, cpu):
        items, lines, decoded = [], [], 0
        for i, word in enumerate(random_arm(random.Random(1))):
            insn = decode_arm(word, BASE + i * 4, v5)
            items.append(word.to_bytes(4, 'little'))
            lines.append(spell(insn) if insn else '.word 0x%08x' % word)
            decoded += insn is not None
        self.assertGreater(decoded, len(items) // 3)
        self.compare(items, lines, cpu, 'arm')

    def check_thumb(self, v5, cpu):
        halves = random_thumb(random.Random(2))
        items, lines, at = [], [], 0
        while at < len(halves):
            nxt = halves[at + 1] if at + 1 < len(halves) else None
            insn = decode_thumb(halves[at], BASE + at * 2, nxt, v5)
            count = insn.size // 2 if insn else 1
            items.append(b''.join(h.to_bytes(2, 'little')
                                  for h in halves[at:at + count]))
            lines.append(spell(insn) if insn else '.short 0x%04x' % halves[at])
            at += count
        self.compare(items, lines, cpu, 'thumb')

    def test_arm_v5(self):
        self.check_arm(True, 'arm946e-s')

    def test_arm_v4(self):
        self.check_arm(False, 'arm7tdmi')

    def test_thumb_v5(self):
        self.check_thumb(True, 'arm946e-s')

    def test_thumb_v4(self):
        self.check_thumb(False, 'arm7tdmi')


class Decode(unittest.TestCase):
    def test_arm_text(self):
        for word, text in ARM_KNOWN:
            insn = decode_arm(word, BASE)
            self.assertEqual(insn and insn.text(), text, '%08x' % word)

    def test_thumb_text(self):
        for half, text in THUMB_KNOWN:
            insn = decode_thumb(half, BASE, None)
            self.assertEqual(insn and insn.text(), text, '%04x' % half)

    def test_architecture(self):
        for word in (0xE12FFF31, 0xE16F0F11, 0xE1C200F0, 0xE1020051,
                     0xE1600281, 0xFB000000, 0xF5D0F020, 0xE1200071):
            self.assertIsNotNone(decode_arm(word, BASE))
            self.assertIsNone(decode_arm(word, BASE, False))
        for half in (0x4788, 0xBE01):
            self.assertIsNone(decode_thumb(half, BASE, None, False))
        self.assertIsNone(decode_thumb(0xF000, BASE, 0xE800, False))

    def test_flow(self):
        def fields(insn):
            return (insn.kind, insn.cond, insn.ends, insn.target,
                    insn.thumb_target, insn.reads_pc)
        for word, want in (
                (0xEAFFFFFE, ('branch', 14, True, BASE, False, False)),
                (0x0AFFFFFE, ('branch', 0, False, BASE, False, False)),
                (0xEBFFFFFE, ('call', 14, False, BASE, False, False)),
                (0xFAFFFFFE, ('call', 14, False, BASE, True, False)),
                (0xE12FFF31, ('icall', 14, False, None, None, False)),
                (0xE12FFF1E, ('jump', 14, True, None, None, False)),
                (0x08BD8010, ('jump', 0, False, None, None, False)),
                (0x908FF100, ('jump', 9, False, None, None, True)),
                (0xE1A0E00F, ('op', 14, False, None, None, True)),
                (0xE59F0000, ('load', 14, False, BASE + 8, None, False)),
                (0xE24F0008, ('adr', 14, False, BASE, None, True)),
                (0xE0810002, ('op', 14, False, None, None, False))):
            self.assertEqual(fields(decode_arm(word, BASE)), want,
                             '%08x' % word)
        for half, nxt, want in (
                (0xE7FE, None, ('branch', 14, True, BASE, True, False)),
                (0xD1FE, None, ('branch', 1, False, BASE, True, False)),
                (0xF000, 0xF800, ('call', 14, False, BASE + 4, True, False)),
                (0xF000, 0xE800, ('call', 14, False, BASE + 4, False, False)),
                (0xBD00, None, ('jump', 14, True, None, None, False)),
                (0x4800, None, ('load', 14, False, BASE + 4, None, False)),
                (0xA000, None, ('adr', 14, False, BASE + 4, None, True))):
            self.assertEqual(fields(decode_thumb(half, BASE, nxt)), want,
                             '%04x' % half)

    def test_lone_halves(self):
        self.assertIsNone(decode_thumb(0xF000, BASE, None))
        self.assertIsNone(decode_thumb(0xF000, BASE, 0x46C0))
        self.assertIsNone(decode_thumb(0xF800, BASE, 0x46C0))
        self.assertIsNone(decode_thumb(0xE800, BASE, 0x46C0))
        self.assertEqual(decode_thumb(0xF7FF, BASE, 0xFFFE).target, BASE)


if __name__ == '__main__':
    unittest.main()
