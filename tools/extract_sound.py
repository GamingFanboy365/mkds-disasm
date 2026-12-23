#!/usr/bin/env python3
"""Turn the sound archive of a ROM into files other programs can open.

  extract_sound.py ROM [-o OUT] [--only PATTERN] [--list] [--render]

Waves become WAV (with their loop), sequences become MIDI plus a readable
listing, banks become JSON and SoundFont 2.  `--render` also mixes each chosen
sequence with its bank to WAV; that is slow, so give it a pattern:

  extract_sound.py game.nds --only 'seq/*42*' --render

PATTERN is matched against the output path without its extension; a pattern
without wildcards matches anywhere in it.  Everything written is derived from
the ROM you supply, so keep it out of the repository (`build/` is ignored).
"""
import argparse
import fnmatch
import hashlib
import json
import math
import os
import random
import struct
import sys
from array import array

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mkds import nds, sdat, versions  # noqa: E402


# -- WAV ---------------------------------------------------------------------
def pcm_bytes(samples):
    if sys.byteorder == 'big':
        samples = array('h', samples)
        samples.byteswap()
    return samples.tobytes()


def wav(samples, rate, channels=1, loop=None):
    """A 16-bit WAV file; `loop` is (first, last) in sample frames."""
    def chunk(tag, body):
        return tag + struct.pack('<I', len(body)) + body + b'\0' * (
            len(body) & 1)
    out = b'WAVE' + chunk(b'fmt ', struct.pack(
        '<2H2I2H', 1, channels, rate, rate * 2 * channels, 2 * channels, 16))
    if loop:
        out += chunk(b'smpl', struct.pack(
            '<9I6I', 0, 0, 1000000000 // max(1, rate), 60, 0, 0, 0, 1, 0,
            0, 0, loop[0], loop[1], 0, 0))
    out += chunk(b'data', pcm_bytes(samples))
    return b'RIFF' + struct.pack('<I', len(out)) + out


def wave_to_wav(wave):
    samples = sdat.decode_wave(wave)
    loop = (wave.loop_start, wave.samples - 1) if wave.loops else None
    return wav(samples, wave.rate, loop=loop)


# -- MIDI --------------------------------------------------------------------
CONTROLS = {'volume': 7, 'pan': 10, 'expression': 11, 'mod_depth': 1,
            'glide_time': 5, 'glide_from': 84}


def varlen(value):
    out = bytes([value & 0x7F])
    while value > 0x7F:
        value >>= 7
        out = bytes([value & 0x7F | 0x80]) + out
    return out


def midi(perf, name=''):
    """A format 1 MIDI file; sequence track N is MIDI channel N."""
    lanes = {}

    def put(track, tick, order, body):
        lane = lanes.setdefault(track, [])
        lane.append((tick, order, len(lane), body))

    put(-1, 0, 0, b'\xFF\x03' + varlen(len(name.encode())) + name.encode())
    programs = {}
    for e in perf.events:
        ch, value = e.track & 15, e.args[0]
        if e.kind == 'note':
            key, velocity, length, program = e.args
            if programs.get(ch) != program:
                programs[ch] = program
                put(ch, e.tick, 1, bytes([0xB0 | ch, 0, program >> 7 & 0x7F]))
                put(ch, e.tick, 1, bytes([0xC0 | ch, program & 0x7F]))
            stop = e.tick + (length or perf.open_note)
            if velocity:
                put(ch, e.tick, 2, bytes([0x90 | ch, key, velocity & 0x7F]))
                put(ch, stop, 0, bytes([0x80 | ch, key, 0]))
        elif e.kind == 'tempo':
            if value > 0:
                put(-1, e.tick, 1, b'\xFF\x51\x03' + min(
                    0xFFFFFF, 60000000 // value).to_bytes(3, 'big'))
        elif e.kind in CONTROLS:
            put(ch, e.tick, 1, bytes([0xB0 | ch, CONTROLS[e.kind],
                                      value & 0x7F]))
        elif e.kind == 'glide':
            put(ch, e.tick, 1, bytes([0xB0 | ch, 65, 127 * (value & 1)]))
        elif e.kind == 'bend':
            bend = min(16383, 8192 + value * 64)
            put(ch, e.tick, 1, bytes([0xE0 | ch, bend & 0x7F, bend >> 7]))
        elif e.kind == 'bend_range':
            for control, number in ((101, 0), (100, 0), (6, value & 0x7F)):
                put(ch, e.tick, 1, bytes([0xB0 | ch, control, number]))
    chunks = []
    for track in sorted(lanes):
        blob, last = bytearray(), 0
        for tick, _, _, body in sorted(lanes[track]):
            blob += varlen(tick - last) + body
            last = tick
        blob += varlen(max(0, perf.tick - last)) + b'\xFF\x2F\0'
        chunks.append(b'MTrk' + struct.pack('>I', len(blob)) + bytes(blob))
    return b'MThd' + struct.pack('>I3H', 6, 1, len(chunks),
                                 sdat.TICKS_PER_BEAT) + b''.join(chunks)


# -- listings ----------------------------------------------------------------
def listing(code, walk, title, whole=False):
    """The reachable commands of a sequence as text.

    With `whole`, stretches nothing reaches are decoded too and marked `?`.
    """
    commands = {at: (c, ' ') for at, c in walk.commands.items()}
    if whole:
        for at, end in sdat.gaps(code, [walk]):
            while at < end:
                try:
                    c = sdat.decode(code, at)
                except sdat.BadCommand:
                    break
                commands[at], at = (c, '?'), c.end
    names = {at: 'track %d' % n for n, at in walk.tracks.items()}
    targets = {c.args[-1] for c, _ in commands.values()
               if c.op in (sdat.TRACK, sdat.JUMP, sdat.CALL) and not c.source}
    lines, depth = ['; ' + title], 0
    for at in sorted(commands):
        c, mark = commands[at]
        if at in targets or at in names:
            lines.append('L%05x:%s' % (at, '  ; ' + names[at]
                                       if at in names else ''))
        if c.op == sdat.LOOP_END:
            depth = max(0, depth - 1)
        lines.append('%s %05x  %s%s' % (mark, at, '  ' * depth,
                                        sdat.describe(c)))
        if c.op == sdat.LOOP:
            depth += 1
    return '\n'.join(lines) + '\n'


# -- banks -------------------------------------------------------------------
def bank_json(archive, index):
    info, bank = archive.bank[index], archive.bank_file(index)
    programs = {}
    for number, regions in bank.programs.items():
        out = []
        for low, high, tone in regions:
            item = dict(low=low, high=high, **tone._asdict())
            if tone.type == 'wave':
                item['wave_archive'] = info.wavearcs[tone.slot]
            else:
                del item['slot']
            out.append(item)
        programs[number] = dict(kind=bank.kinds[number], regions=out)
    return json.dumps(dict(
        bank=index, wave_archives=[w for w in info.wavearcs
                                   if w != sdat.NONE16],
        programs=programs), indent=1) + '\n'


def timecents(seconds):
    return max(-12000, min(8000, round(1200 * math.log2(max(1e-3, seconds)))))


def envelope(tone):
    """(attack, decay, release) in seconds, the last two for 100 dB."""
    factor, left, updates = sdat.attack_factor(tone.attack), 1.0, 0
    while left > .06 and updates < 4000:        # until about 40 dB below full
        left, updates = left * factor / 256, updates + 1
    fall = [1000 * 128 / sdat.fall_rate(v) / sdat.UPDATES_PER_SECOND
            for v in (tone.decay, tone.release)]
    return [updates / sdat.UPDATES_PER_SECOND] + fall


def pulse_wave(duty, level=16000):
    """A looping square wave at A4: 1/8 to 7/8 of each period is high."""
    period = 64
    high = period * (min(duty, 6) + 1) // 8
    one = [-level] * (period - high) + [level] * high
    return array('h', one * 8), 440 * period


def noise_wave(rate=32768, level=12000):
    rng = random.Random(1)
    return array('h', (rng.choice((-level, level)) for _ in range(rate // 2)))


class SampleSource:
    """Decoded samples by (wave archive, number), kept between banks."""

    def __init__(self, archive):
        self.archive, self.lists, self.done = archive, {}, {}

    def get(self, info, tone):
        """(name, samples, rate, loop start or None, root key) or None."""
        if tone.type == 'pulse':
            samples, rate = pulse_wave(tone.wave & 7)
            return 'pulse%d' % (tone.wave & 7), samples, rate, 0, 69
        if tone.type == 'noise':
            return 'noise', noise_wave(), 32768, 0, 60
        if tone.type != 'wave' or info.wavearcs[tone.slot] == sdat.NONE16:
            return None
        at = info.wavearcs[tone.slot], tone.wave
        if at[0] not in self.lists:
            self.lists[at[0]] = self.archive.waves(at[0])
        waves = self.lists[at[0]]
        if at[1] >= len(waves) or not waves[at[1]]:
            return None
        if at not in self.done:
            self.done[at] = sdat.decode_wave(waves[at[1]])
        w = waves[at[1]]
        return ('wa%d_%d' % at, self.done[at], w.rate,
                w.loop_start if w.loops else None, None)


def soundfont(archive, index, source, title):
    """A SoundFont 2 file holding the bank's programs as presets."""
    info, bank = archive.bank[index], archive.bank_file(index)
    pool, heads, at = [], {}, 0
    phdr = pbag = pgen = inst = ibag = igen = shdr = b''
    zones = gens = 0

    def text(s, size=20):
        return s.encode('ascii', 'replace')[:size - 1].ljust(size, b'\0')

    def gen(op, value):
        return struct.pack('<Hh', op, max(-32768, min(32767, value)))

    presets = 0
    for number in sorted(bank.programs):
        parts = []
        for low, high, tone in bank.programs[number]:
            got = source.get(info, tone)
            if not got:
                continue
            name, samples, rate, loop, root = got
            if name not in heads:
                heads[name] = len(heads)
                end = at + len(samples)
                shdr += text(name) + struct.pack(
                    '<5I2B2H', at, end, at + (loop or 0),
                    end if loop is not None else at, rate, 60, 0, 0, 1)
                pool.append(pcm_bytes(samples) + bytes(92))
                at = end + 46
            attack, decay, release = envelope(tone)
            parts.append(
                gen(43, 0)[:2] + bytes([low, high])
                + gen(17, round((tone.pan - 64) * 500 / 64))
                + gen(34, timecents(attack)) + gen(36, timecents(decay))
                + gen(37, min(1440, -sdat.loudness(tone.sustain)))
                + gen(38, timecents(release))
                + gen(54, 1 if loop is not None else 0)
                + gen(58, tone.key if root is None else root
                      + (tone.key - 60)) + gen(53, heads[name]))
        if not parts:
            continue
        phdr += text('program %d' % number) + struct.pack(
            '<3H3I', number & 127, number >> 7, presets, 0, 0, 0)
        pbag += struct.pack('<2H', presets, 0)
        pgen += gen(41, presets)
        inst += text('program %d' % number) + struct.pack('<H', zones)
        for part in parts:
            ibag += struct.pack('<2H', gens, 0)
            igen += part
            gens += len(part) // 4
            zones += 1
        presets += 1
    if not presets:
        return None
    phdr += text('EOP') + struct.pack('<3H3I', 0, 0, presets, 0, 0, 0)
    pbag += struct.pack('<2H', presets, 0)
    inst += text('EOI') + struct.pack('<H', zones)
    ibag += struct.pack('<2H', gens, 0)
    shdr += text('EOS') + bytes(26)
    mod = bytes(10)

    def chunk(tag, body):
        body += b'\0' * (len(body) & 1)
        return tag + struct.pack('<I', len(body)) + body

    def group(kind, *chunks):
        return chunk(b'LIST', kind + b''.join(chunks))

    data = b'sfbk' + group(
        b'INFO', chunk(b'ifil', struct.pack('<2H', 2, 1)),
        chunk(b'isng', b'EMU8000\0'),
        chunk(b'INAM', title.encode('ascii', 'replace') + b'\0')) + group(
        b'sdta', chunk(b'smpl', b''.join(pool))) + group(
        b'pdta', chunk(b'phdr', phdr), chunk(b'pbag', pbag),
        chunk(b'pmod', mod), chunk(b'pgen', pgen + bytes(4)),
        chunk(b'inst', inst), chunk(b'ibag', ibag), chunk(b'imod', mod),
        chunk(b'igen', igen + bytes(4)), chunk(b'shdr', shdr))
    return chunk(b'RIFF', data)


# -- preview mix -------------------------------------------------------------
class Voice:
    """One sounding note, advanced one driver update at a time."""

    def __init__(self, tone, sound, track, key, velocity, stop):
        self.tone, self.track, self.key = tone, track, key
        _, self.samples, self.rate, self.loop, self.root = sound
        if self.root is None:
            self.root = tone.key
        else:
            self.root += tone.key - 60
        self.velocity, self.stop = velocity, stop
        self.at, self.level = 0.0, sdat.SILENCE * 128
        self.stage, self.age, self.slide, self.slide_left = 'attack', 0, 0, 0

    def update(self):
        t = self.tone
        if self.stage == 'attack':
            self.level = -(-self.level * sdat.attack_factor(t.attack) >> 8)
            if self.level >= 0:
                self.stage = 'decay'
        elif self.stage == 'decay':
            floor = sdat.loudness(t.sustain) * 128
            self.level = max(floor, self.level - sdat.fall_rate(t.decay))
        else:
            self.level -= sdat.fall_rate(t.release)
        self.age += 1
        return self.level > sdat.SILENCE * 128 or self.stage == 'attack'

    def mix(self, left, right, start, count, out_rate, gains, pitch):
        """Add `count` frames; False once the sound has run out."""
        step = self.rate * 2 ** ((self.key - self.root + pitch) / 12) \
            / out_rate
        samples, size, at = self.samples, len(self.samples), self.at
        gain_l, gain_r = gains
        i, end = start, start + count
        while i < end:
            n = min(end - i, int((size - at) / step) + 1)
            for j in range(i, i + n):
                k = int(at)
                if k >= size:
                    break
                s = samples[k]
                left[j] += s * gain_l
                right[j] += s * gain_r
                at += step
            i += n
            if at >= size:
                if self.loop is None:
                    return False
                at = self.loop + (at - size) % max(1, size - self.loop)
        self.at = at
        return True


DEFAULTS = dict(volume=127, expression=127, pan=64, bend=0, bend_range=2,
                mod_depth=0, mod_speed=16, mod_type=0, mod_range=1,
                mod_delay=0, tie=0, glide=0, glide_time=0, glide_from=60,
                sweep=0)


def render(archive, info, perf, source, out_rate=22050, limit=60.0):
    """Mix a performance to stereo.  A preview, not a cycle-exact copy.

    Left out: limits on the number of voices, and volume or pan vibrato.
    """
    bank = archive.bank_file(info.bank)
    bank_info = archive.bank[info.bank]
    tempos = perf.tempo_map()
    seconds = min(limit, perf.seconds)
    ups = sdat.UPDATES_PER_SECOND
    updates = int((seconds + 1.5) * ups)
    frames = int((seconds + 1.5) * out_rate) + 2
    left, right = array('f', bytes(4 * frames)), array('f', bytes(4 * frames))
    tracks, voices, main, at = {}, [], 127, 0
    events = [(perf.time_of(e.tick, tempos), e) for e in perf.events]
    for u in range(updates):
        now = u / ups
        while at < len(events) and events[at][0] <= now:
            when, e = events[at]
            at += 1
            state = tracks.setdefault(e.track, dict(DEFAULTS))
            if e.kind != 'note':
                state[e.kind] = e.args[0]
                if e.kind == 'main_volume':
                    main = e.args[0]
                elif e.kind == 'glide_from':
                    state['glide'] = 1
                continue
            if when > seconds:
                continue
            key, velocity, length, program = e.args
            stop = perf.time_of(e.tick + length, tempos) if length else None
            old = [v for v in voices if v.track == e.track]
            if state['tie'] and old:
                old[-1].key, old[-1].velocity = key, velocity
                old[-1].stop = stop
                continue
            tone = bank.tone(program, key)
            sound = tone and source.get(bank_info, tone)
            if sound:
                v = Voice(tone, sound, e.track, key, velocity, stop)
                for name in ('attack', 'decay', 'sustain', 'release'):
                    if name in state:
                        v.tone = v.tone._replace(**{name: state[name] & 127})
                v.slide = state['sweep'] / 64
                if state['glide']:
                    v.slide += state['glide_from'] - key
                time = state['glide_time'] ** 2 * abs(v.slide * 64) / 2048
                v.total = v.slide_left = max(1, time or (
                    ((stop or now + 1) - now) * ups))
                voices.append(v)
            state['glide_from'] = key
        start = int(u * out_rate / ups)
        count = int((u + 1) * out_rate / ups) - start
        alive = []
        for v in voices:
            state = tracks[v.track]
            if v.stage != 'release' and (
                    v.stop is not None and v.stop <= now
                    and not state['tie'] or now > seconds):
                v.stage = 'release'
            if not v.update():
                continue
            db = sum(map(sdat.loudness, (
                v.velocity, state['volume'] & 127, state['expression'] & 127,
                main & 127, info.volume))) + v.level / 128
            pitch = state['bend'] * state['bend_range'] / 128
            if v.slide_left > 0:
                pitch += v.slide * v.slide_left / v.total
                v.slide_left -= 1
            if state['mod_depth'] and not state['mod_type'] \
                    and v.age > state['mod_delay']:
                turn = (v.age - state['mod_delay']) * state['mod_speed'] / 512
                pitch += math.sin(2 * math.pi * turn) * state['mod_depth'] \
                    * state['mod_range'] / 128
            gain = 10 ** (db / 200) if db > sdat.SILENCE else 0
            pan = min(127, max(0, state['pan'] + v.tone.pan - 64)) / 127
            if v.mix(left, right, start, count, out_rate,
                     (gain * (1 - pan), gain * pan), pitch):
                alive.append(v)
        voices = alive
        if at >= len(events) and not voices or now > seconds and not voices:
            frames = min(frames, start + count)
            break
    peak = max(max(map(abs, left)), max(map(abs, right)), 1.0)
    scale = min(1.0, 32000 / peak)
    out = array('h', bytes(4 * frames))
    out[0::2] = array('h', (int(x * scale) for x in left[:frames]))
    out[1::2] = array('h', (int(x * scale) for x in right[:frames]))
    return wav(out, out_rate, 2)


# -- the whole archive -------------------------------------------------------
def find_archive(rom):
    first = len(rom.overlays)
    for number in sorted(rom.paths):
        data = rom.files[number - first]
        if data[:4] == b'SDAT':
            return rom.paths[number], sdat.Archive(data)
    raise SystemExit('no sound archive in this ROM')


def label(archive, kind, index):
    names = archive.names[kind]
    if index < len(names) and names[index]:
        return '%03d_%s' % (index, names[index])
    return '%03d' % index


class Job:
    """One thing to extract: `path` has no extension."""

    def __init__(self, path, kind, make):
        self.path, self.kind, self.make = path, kind, make


def jobs(archive, args):
    source = SampleSource(archive)

    def song(code, start, info, title, whole=False):
        walk = sdat.Walk(code, start)
        yield '.txt', listing(code, walk, title, whole).encode()
        perf = sdat.Performance(code, start, args.rounds)
        yield '.mid', midi(perf, title)
        if args.render:
            yield '.wav', render(archive, info, perf, source, args.rate,
                                 args.seconds)

    def seq(i):
        info = archive.seq[i]
        return song(archive.sequence(i).code, 0, info, 'sequence %d, bank %d'
                    % (i, info.bank), True)

    def entry(arc, n, i):
        info = arc.entries[i]
        return song(arc.code, info.start, info,
                    'sequence archive %d entry %d, bank %d'
                    % (n, i, info.bank))

    def bank(i, title):
        yield '.json', bank_json(archive, i).encode()
        font = soundfont(archive, i, source, title)
        if font:
            yield '.sf2', font

    def wave(w):
        yield '.wav', wave_to_wav(w)

    for i, info in enumerate(archive.seq):
        if info:
            yield Job('seq/' + label(archive, 'seq', i), 'sequence',
                      lambda i=i: seq(i))
    for n, info in enumerate(archive.seqarc):
        if info is None:
            continue
        arc, folder = archive.sequence_archive(n), label(archive, 'seqarc', n)
        names = archive.arc_names[n] if n < len(archive.arc_names) else []
        for i, item in enumerate(arc.entries):
            if item:
                name = '_' + names[i] if i < len(names) and names[i] else ''
                yield Job('seqarc/%s/%03d%s' % (folder, i, name),
                          'archive entry', lambda a=arc, n=n, i=i:
                          entry(a, n, i))
    for i, info in enumerate(archive.bank):
        if info:
            name = label(archive, 'bank', i)
            yield Job('bank/' + name, 'bank', lambda i=i, t=name: bank(i, t))
    for i, info in enumerate(archive.wavearc):
        if info is None:
            continue
        for j, w in enumerate(archive.waves(i)):
            if w:
                yield Job('wave/%s/%03d' % (label(archive, 'wavearc', i), j),
                          'wave', lambda w=w: wave(w))
    for i, info in enumerate(archive.strm):
        if info:                    # none of the known releases has one
            yield Job('strm/' + label(archive, 'strm', i), 'stream',
                      lambda: unsupported())


def unsupported():
    raise ValueError('streams are not supported')


def wanted(path, pattern):
    if not pattern:
        return True
    if any(c in pattern for c in '*?['):
        return fnmatch.fnmatch(path, pattern)
    return pattern in path


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('rom')
    p.add_argument('-o', '--out', help='default build/<release>/assets/sound')
    p.add_argument('--only', metavar='PATTERN')
    p.add_argument('--list', action='store_true',
                   help='name what would be extracted, write nothing')
    p.add_argument('--rounds', type=int, default=2,
                   help='times to go round an endless loop (default 2)')
    p.add_argument('--render', action='store_true',
                   help='also mix sequences to WAV')
    p.add_argument('--rate', type=int, default=22050)
    p.add_argument('--seconds', type=float, default=60,
                   help='longest preview (default 60)')
    args = p.parse_args(argv)
    with open(args.rom, 'rb') as f:
        image = f.read()
    release = versions.identify(hashlib.sha1(image).hexdigest())
    _, archive = find_archive(nds.Rom.parse(image))
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = args.out or os.path.join(root, 'build', release or 'unknown',
                                   'assets', 'sound')
    done, failed, files = {}, [], 0
    for job in jobs(archive, args):
        if not wanted(job.path, args.only):
            continue
        if args.list:
            print(job.path)
            continue
        try:
            made = list(job.make())
        except (ValueError, LookupError, struct.error, OverflowError) as why:
            failed.append(job.path)
            print('failed: %s: %s' % (job.path, why), file=sys.stderr)
            continue
        base = os.path.join(out, *job.path.split('/'))
        os.makedirs(os.path.dirname(base), exist_ok=True)
        for ext, data in made:
            with open(base + ext, 'wb') as f:
                f.write(data)
        files += len(made)
        done[job.kind] = done.get(job.kind, 0) + 1
    if not args.list:
        print('%s: %s; %d files in %s; %d failed' % (
            release or 'unknown release', ', '.join(
                '%d %s' % (n, plural(k, n)) for k, n in done.items())
            or 'nothing', files, out, len(failed)))
    return 1 if failed else 0


def plural(word, n):
    if n == 1:
        return word
    return word[:-1] + 'ies' if word.endswith('y') else word + 's'


if __name__ == '__main__':
    sys.exit(main())
