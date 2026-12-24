"""Take a made-up program apart and put it together again.

The program is written here, so no game image is needed.  It has what usually
goes wrong: literal pools, jump tables in both instruction sets, calls that
change state, strings, and two overlays at one address."""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest

TOOLS = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), 'tools')
sys.path.insert(0, TOOLS)
from mkds import analyze, emit, match, nds, symbols             # noqa: E402

spec = importlib.util.spec_from_file_location(
    'mkds_cli', os.path.join(TOOLS, 'mkds.py'))
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)

MAIN = '''
    .syntax unified
    .cpu arm946e-s
    .arm
entry:
    push {r4, lr}
    ldr r0, =table
    cmp r0, #3
    addls pc, pc, r0, lsl #2
    b done
    b case0
    b case1
    b case0
    b case1
case0:
    bl leaf
    b done
case1:
    blx small
done:
    ldr r1, =0x02180000
    mov lr, pc
    bx r1
    cmp r0, #2                  @ upper end first, then the lower one
    bgt 5f
    cmp r0, #0
    addge pc, pc, r0, lsl #2
    b 6f
    b 7f
    b 6f
    b 7f
5:  cmp r0, #9
    beq 7f
    bgt 8f
6:  mov r0, #0
7:  pop {r4, lr}
    bx lr
8:  b 8b                        @ what follows is never reached
    pop {r4, lr}
    bx lr
    .ltorg
leaf:                           @ a table whose entries return by themselves
    cmp r0, #9
    bgt 2f
    subs r1, r0, #4
    addpl pc, pc, r1, lsl #2
    bx lr
    b 1f
    bx lr
    b 1f
    bx lr
1:  mov r0, #1
2:  bx lr
    .thumb
    .thumb_func
small:
    push {r4, lr}
    adds r4, r0, #0
    cmp r4, #2
    bhi 9f
    adds r0, r4, r4
    add r0, pc
    ldrh r0, [r0, #6]
    lsls r0, r0, #16
    asrs r0, r0, #16
    add pc, r0
1:  .short 2f - 1b - 2
    .short 3f - 1b - 2
    .short 2f - 1b - 2
2:  movs r0, #5
    b 8f
3:  movs r0, #6
8:  bl other
9:  pop {r4}
    pop {r3}
    bx r3
    .thumb_func
other:
    push {lr}
    cmp r0, #1
    bls 4f
    b 7f
4:  adds r1, r0, r0             @ the table's branch goes by way of r1
    add r1, pc
    ldrh r1, [r1, #8]
    lsls r1, r1, #16
    asrs r1, r1, #16
    add r1, pc
    bx r1
5:  .short 6f - 5b + 1
    .short 7f - 5b + 1
6:  movs r0, #3
7:
    ldr r0, =text
    ldrb r0, [r0]
    pop {pc}
    .balign 4
    .ltorg
table:
    .word entry, small, text, 7
text:
    .asciz "a made-up string"
    .balign 4
'''
OVERLAY = '''
    .syntax unified
    .cpu arm946e-s
    .thumb
    push {r4, lr}
    movs r0, #%d
    bl 1f
    pop {r4, pc}
    .thumb_func
1:  push {lr}
    adds r0, r0, #1
    pop {pc}
    .balign 4
'''


def machine_code(source, base):
    with tempfile.TemporaryDirectory() as tmp:
        def path(n):
            return os.path.join(tmp, n)
        with open(path('a.s'), 'w') as f:
            f.write(source)
        for args in (['as', '-o', path('a.o'), path('a.s')],
                     ['ld', '-Ttext', hex(base), '-e', '0', '-o',
                      path('a.elf'), path('a.o')],
                     ['objcopy', '-O', 'binary', path('a.elf'),
                      path('a.bin')]):
            subprocess.run(['arm-none-eabi-' + args[0], *args[1:]],
                           check=True, stderr=subprocess.DEVNULL)
        with open(path('a.bin'), 'rb') as f:
            return f.read()


@unittest.skipUnless(shutil.which('arm-none-eabi-as'), 'no ARM assembler')
class Rebuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = 0x02004000
        main = nds.Module('arm9', base, machine_code(MAIN, base), 0x20, {})
        overlays = [nds.Module('ov%d' % n, 0x02180000,
                               machine_code(OVERLAY % (n + 1), 0x02180000),
                               0, {'num': n}) for n in range(2)]
        code7 = machine_code('.arm\nmov r0, #1\nbx lr\n', 0x02380000)
        arm7 = nds.Module('arm7', 0x02380000, code7, 0, {})
        cls.rom = types.SimpleNamespace(
            modules9=[main], overlays=overlays, modules7=[arm7],
            build=lambda: b'')
        p9 = analyze.Program([main] + overlays, True,
                             [('arm9', base, False, 'entry')], []).run()
        p7 = analyze.Program([arm7], False,
                             [('arm7', 0x02380000, False, 'entry')], []).run()
        cls.programs = p9, p7

    def test_functions(self):
        unit = self.programs[0].by_name['arm9']
        self.assertEqual(sorted(unit.funcs.values()),
                         [False, False, True, True])
        self.assertEqual(len(unit.tables), 2)
        self.assertEqual(len(unit.ends), 1)
        for name in ('ov0', 'ov1'):
            self.assertEqual(len(self.programs[0].by_name[name].funcs), 2)

    def test_match_moved_program(self):
        """The same source at another address, with one function added."""
        base = 0x02005000
        extra = '.thumb_func\nextra: movs r0, #9\n lsls r0, r0, #4\n bx lr\n'
        moved = MAIN.replace('    .thumb_func\nother:',
                             extra + '    .thumb_func\nother:')
        main = nds.Module('arm9', base, machine_code(moved, base), 0x20, {})
        prog = analyze.Program([main], True, [('arm9', base, False, 'entry')],
                               []).run()
        m = match.Match(self.programs[0], prog)
        mine = [k for k in m.a if k[0] == 'arm9']
        self.assertTrue(all(k in m.pair for k in mine))
        self.assertEqual(m.changed(), {})
        self.assertEqual(len([k for k in m.b if k not in m.back]), 1)

    def test_plain_numbers(self):
        """Words that only look like addresses get no label."""
        unit = self.programs[0].by_name['arm9']
        base, text = unit.base, unit.data.index(b'a made-up string')
        table = symbols.Symbols()
        table['arm9', base + text - 16] = 'table'
        words = [text - 16 + 4 * i for i in range(4)]

        def labelled(numbers):
            table.numbers = numbers
            e = emit.Emitter(self.programs[0], table, 'arm946e-s')
            e.collect()
            return [w - words[0] for w in words if (unit, base + w) in e.words]
        self.assertEqual(labelled({}), [0, 4, 8])
        self.assertEqual(labelled({'table': (0, 0xffffffff)}), [])
        self.assertEqual(labelled({'table': (base, base)}), [4, 8])

    def test_same_bytes(self):
        before = [m.data for m in self.rom.modules9 + self.rom.overlays +
                  self.rom.modules7]
        with tempfile.TemporaryDirectory() as out:
            table = symbols.load(os.path.join(out, 'none'), 'none')
            for prog, cpu, sub in zip(self.programs,
                                      ('arm946e-s', 'arm7tdmi'),
                                      ('arm9', 'arm7')):
                folder = os.path.join(out, 'asm', sub)
                os.makedirs(folder)
                files = emit.Emitter(prog, table, cpu).write(folder)
                with open(os.path.join(folder, 'files.txt'), 'w') as f:
                    f.write(''.join('%s\n' % p for _u, p in files))
            cli.build(self.rom, out, 1)
        after = [m.data for m in self.rom.modules9 + self.rom.overlays +
                 self.rom.modules7]
        self.assertEqual(before, after)


if __name__ == '__main__':
    unittest.main()
