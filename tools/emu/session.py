#!/usr/bin/env python3
"""Drive a cartridge image in a headless emulator, from Python or a script.

    python3 tools/emu/session.py ROM SCRIPT [-o DIR] [--every N]

Needs the optional package `py-desmume`; see docs/emulator.md.  Only one
session can exist per process, because the emulator core is a single global.

Input scripts are plain text, one command per line, `#` starts a comment:

    wait N              run N frames
    press KEYS [N]      hold keys for N frames (default 4), then let go;
                        join several with + (A+R)
    hold KEYS           hold keys until `release`
    release [KEYS]      let go of the keys (all of them if none are named)
    touch X Y [N]       touch the lower screen at X, Y for N frames (default 4)
    shot NAME           write NAME.png to the output folder
    save NAME           write a savestate NAME.dst to the output folder
    load NAME           read it back
    poke ADDRESS VALUE [SIZE]
                        write to memory: hexadecimal address, value in any
                        notation, 1, 2 or 4 bytes (default 4)
    scene N             go to scene N; docs/scenes.md lists the numbers
    item N              put item N in the slot of the first driver
    mission LEVEL STAGE start this mission when any mission is chosen in the
                        menu; stage 9 is the boss
    mark NAME           a named point: tools can act on it (see trace.py)
    include FILE        run another script, relative to this one
    repeat N ... end    run the commands in between N times

Key names: A B X Y L R START SELECT UP DOWN LEFT RIGHT.
"""
import argparse
import atexit
import ctypes
import glob
import hashlib
import os
import shutil
import sys
import tempfile
import time

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)
from mkds.nds import Rom                                        # noqa: E402
from mkds.versions import identify                              # noqa: E402

KEYS = ('A', 'B', 'SELECT', 'START', 'RIGHT', 'LEFT', 'UP', 'DOWN', 'R', 'L',
        'X', 'Y')
KEY_BIT = {name: 1 << i for i, name in enumerate(KEYS)}

# where the core keeps the ARM9 registers: number, opcode, address of the
# opcode, address of the next one, r0-r15, cpsr
CPU_ADDR, CPU_REGS, CPU_CPSR = 2, 4, 20

# three halfwords: the previous, the current and the wanted scene
SCENE_SYMBOL, SCENES = 'g_sceneRequest', 16


class ScriptError(Exception):
    pass


class Session:
    def __init__(self, rom_path, out='.'):
        try:
            from desmume.emulator import DeSmuME
        except ImportError:
            raise SystemExit('this tool needs an emulator: '
                             'pip install py-desmume')
        with open(rom_path, 'rb') as f:
            image = f.read()
        self.version = identify(hashlib.sha1(image).hexdigest())
        self.rom = Rom.parse(image)
        self.out = os.path.abspath(out)
        self.frame = 0
        self.marks = []                 # (frame, name)
        self.on_mark = []               # callbacks taking the mark's name
        self.on_frame = []              # callbacks taking the frame number
        self._keys = 0
        self._tmp = tempfile.mkdtemp(prefix='emu')
        atexit.register(shutil.rmtree, self._tmp, True)
        copy = os.path.join(self._tmp, 'game.nds')
        with open(copy, 'wb') as f:
            f.write(image)
        # battery saves go to the user's configuration folder, under the name
        # of the image; every session starts with an empty one instead
        before = {k: os.environ.get(k) for k in ('XDG_CONFIG_HOME', 'HOME')}
        os.environ.update(dict.fromkeys(before, self._tmp))
        try:
            self.emu = DeSmuME()
            self.emu.open(copy)
        finally:
            for k, v in before.items():
                if v is None:
                    del os.environ[k]
                else:
                    os.environ[k] = v
        self.emu.volume_set(0)
        self.lib = self.emu.lib
        self.mem = self.emu.memory
        self._dump = getattr(self.lib, '_Z16MMU_DumpMemBlockhjjPh', None)
        if self._dump:
            self._dump.argtypes = (ctypes.c_uint8, ctypes.c_uint32,
                                   ctypes.c_uint32, ctypes.c_char_p)
        self.cpu = self._find_cpu()

    def _find_cpu(self):
        """The register file as an array of words, or None if the build of
        the emulator does not show it."""
        try:
            words = (ctypes.c_uint32 * 21).in_dll(self.lib, 'NDS_ARM9')
        except ValueError:
            return None
        regs = self.mem.register_arm9
        same = words[CPU_ADDR] == self.rom.entry9 and all(
            words[CPU_REGS + i] == regs[i] & 0xFFFFFFFF for i in range(15))
        return words if same else None

    # -- time ---------------------------------------------------------------
    def run(self, frames=1):
        for _ in range(frames):
            self.emu.cycle(False)
            self.frame += 1
            for call in self.on_frame:
                call(self.frame)

    # -- input --------------------------------------------------------------
    @staticmethod
    def _mask(names):
        try:
            return sum(KEY_BIT[n] for n in set(names.upper().split('+')))
        except KeyError as e:
            raise ScriptError('no key called %s' % e)

    def hold(self, names):
        self._keys |= self._mask(names)
        self.emu.input.keypad_update(self._keys)

    def release(self, names=None):
        self._keys &= ~self._mask(names) if names else 0
        self.emu.input.keypad_update(self._keys)

    def press(self, names, frames=4):
        self.hold(names)
        self.run(frames)
        self.release(names)

    def touch(self, x, y, frames=4):
        self.emu.input.touch_set_pos(x, y)
        self.run(frames)
        self.emu.input.touch_release()

    # -- files --------------------------------------------------------------
    def _path(self, name, ext):
        os.makedirs(self.out, exist_ok=True)
        return os.path.join(self.out, name + ext)

    def shot(self, name):
        path = self._path(name, '.png')
        self.emu.screenshot().save(path)
        return path

    def save(self, name):
        self.emu.savestate.save_file(self._path(name, '.dst'))

    def load(self, name):
        self.emu.savestate.load_file(self._path(name, '.dst'))

    # -- memory and registers -------------------------------------------------
    def read(self, address, size):
        """Bytes as the ARM9 sees them."""
        if not self._dump:
            return self.mem.unsigned[address:address + size]
        buf = ctypes.create_string_buffer(size)
        self._dump(0, address, size, buf)
        return buf.raw

    def u32(self, address):
        return self.mem.unsigned.read_long(address)

    def u16(self, address):
        return self.mem.unsigned.read_short(address)

    def u8(self, address):
        return self.mem.unsigned.read_byte(address)

    def poke(self, address, value, size=4):
        write = {1: self.mem.write_byte, 2: self.mem.write_short,
                 4: self.mem.write_long}.get(size)
        if not write:
            raise ScriptError('size must be 1, 2 or 4')
        write(address, value)

    def scene(self, number):
        """Ask the game to go to another scene."""
        if not 0 <= number < SCENES:
            raise ScriptError('scenes are numbered 0 to %d' % (SCENES - 1))
        self.poke(self.symbol(SCENE_SYMBOL) + 4, number, 2)

    def item(self, number):
        """Give an item to the first driver, if there is a race."""
        slot = self.u32(self.symbol('g_driverItems')) + 0x30
        kind = self.u32(self.symbol('g_itemKinds')) + number * 0x1C
        if slot > 0x02000000 and kind > 0x02000000:
            self.poke(slot, number)
            self.poke(slot + 8, self.u32(kind + 0xC))

    def mission(self, level, stage):
        """Replace the mission that the menu is about to look up."""
        address = self.symbol('MissionTable_GetMission')

        def hook(_address, _size):
            choices = self.u32(self.symbol('g_menuChoices'))
            self.poke(choices + 0xFC, level, 1)
            self.poke(choices + 0xFD, stage, 1)
            self.cpu[CPU_REGS + 1], self.cpu[CPU_REGS + 2] = level, stage
        self.on_exec(address, hook, 4)

    def symbol(self, name):
        """Address of a name in the annotations of this release."""
        for path in sorted(glob.glob(os.path.join(
                ROOT, 'annotations', str(self.version), '*.txt'))):
            with open(path, encoding='utf-8') as f:
                for line in f:
                    words = line.split()
                    if len(words) > 2 and words[2] == name:
                        return int(words[1], 16)
        raise ScriptError('%s has no address in this release' % name)

    def regs(self):
        """r0-r15 and cpsr of the ARM9."""
        if self.cpu:
            return list(self.cpu[CPU_REGS:CPU_CPSR + 1])
        r = self.mem.register_arm9
        return [r[i] & 0xFFFFFFFF for i in range(16)] + [r.cpsr & 0xFFFFFFFF]

    def pc(self):
        """Address of the instruction being executed (inside a hook)."""
        return self.cpu[CPU_ADDR] if self.cpu else self.mem.register_arm9.pc

    # -- hooks: call(address, size); one hook per address, None removes it ----
    def on_exec(self, address, call, size=2):
        self.mem.register_exec(address, call, size)

    def on_read(self, address, call, size=4):
        self.mem.register_read(address, call, size)

    def on_write(self, address, call, size=4):
        self.mem.register_write(address, call, size)

    # -- overlays -------------------------------------------------------------
    def loaded(self):
        """Names of the overlays that are in memory now.

        Told by comparing a sample of their words, since overlays may share an
        address.  One that holds nothing but zeros cannot be recognised and is
        never listed.
        """
        found = []
        for m in self.rom.overlays:
            step = max(4, len(m.data) // 256 & ~3)
            spots = [i for i in range(0, len(m.data) - 3, step)
                     if any(m.data[i:i + 4])]
            same = sum(self.read(m.base + i, 4) == m.data[i:i + 4]
                       for i in spots)
            if same > len(spots) * 0.7:
                found.append(m.name)
        return found

    # -- scripts --------------------------------------------------------------
    def play(self, path):
        with open(path, encoding='utf-8') as f:
            lines = [(n, line.split('#')[0].split())
                     for n, line in enumerate(f, 1)]
        lines = [(n, words) for n, words in lines if words]
        self._block(lines, path)

    def _block(self, lines, path):
        at = 0
        while at < len(lines):
            n, words = lines[at]
            at += 1
            try:
                if words[0] == 'repeat':
                    depth, end = 1, at
                    while depth:
                        depth += {'repeat': 1, 'end': -1}.get(
                            lines[end][1][0], 0)
                        end += 1
                    for _ in range(int(words[1])):
                        self._block(lines[at:end - 1], path)
                    at = end
                else:
                    self._command(words, path)
            except (ScriptError, ValueError, IndexError, TypeError) as e:
                raise ScriptError('%s:%d: %s: %s' % (
                    path, n, ' '.join(words), e)) from e

    def _command(self, words, path):
        cmd, args = words[0], words[1:]
        if cmd == 'wait':
            self.run(int(args[0]))
        elif cmd == 'press':
            self.press(args[0], *map(int, args[1:]))
        elif cmd == 'hold':
            self.hold(args[0])
        elif cmd == 'release':
            self.release(*args)
        elif cmd == 'touch':
            self.touch(*map(int, args))
        elif cmd == 'shot':
            self.shot(args[0])
        elif cmd == 'save':
            self.save(args[0])
        elif cmd == 'load':
            self.load(args[0])
        elif cmd == 'poke':
            self.poke(int(args[0], 16), int(args[1], 0), *map(int, args[2:]))
        elif cmd == 'scene':
            self.scene(int(args[0]))
        elif cmd == 'item':
            self.item(int(args[0]))
        elif cmd == 'mission':
            self.mission(int(args[0]), int(args[1]))
        elif cmd == 'mark':
            self.marks.append((self.frame, args[0]))
            for call in self.on_mark:
                call(args[0])
        elif cmd == 'include':
            self.play(os.path.join(os.path.dirname(path), args[0]))
        else:
            raise ScriptError('no such command')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('rom')
    ap.add_argument('script')
    ap.add_argument('--scene', type=int, metavar='N',
                    help='after the script, go to scene N and run 300 frames, '
                         'then take a screenshot')
    ap.add_argument('-o', '--out', default='.',
                    help='folder for screenshots and savestates')
    ap.add_argument('--every', type=int, metavar='N',
                    help='also take a screenshot every N frames')
    args = ap.parse_args()
    s = Session(args.rom, args.out)
    if args.every:
        s.on_frame.append(lambda f: f % args.every or s.shot('f%06d' % f))
    s.on_mark.append(lambda name: print('%6d %-20s %s' % (
        s.frame, name, ' '.join(s.loaded()))))
    start = time.time()
    s.play(args.script)
    if args.scene is not None:
        try:
            s.scene(args.scene)
        except ScriptError as e:
            raise SystemExit('scene: %s' % e)
        s.run(300)
        s.shot('scene%d' % args.scene)
    print('%d frames in %.1f s' % (s.frame, time.time() - start))


if __name__ == '__main__':
    main()
