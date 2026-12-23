#!/usr/bin/env python3
"""Extract the 3D content of a cartridge image you own.

    python3 tools/extract_3d.py ROM [-o OUT] [--only PATTERN] [--previews]

Models become OBJ + MTL + PNG and a self-contained glTF, separate texture and
particle files PNG, animations JSON, collision files OBJ.  With --previews
every model, joint and pattern animation and collision file is drawn too.
The output follows the file system of the cartridge; an archive becomes a
directory of the same name.  Default: build/<release>/assets
"""
import argparse
import collections
import fnmatch
import hashlib
import json
import multiprocessing
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mkds import collision, files, model3d, render3d   # noqa: E402
from mkds.nds import Rom                               # noqa: E402
from mkds.png import write_png                         # noqa: E402
from mkds.versions import identify                     # noqa: E402

KINDS = {'.nsbmd': 'model', '.nsbtx': 'textures', '.nsbca': 'joint animation',
         '.nsbta': 'texture placement animation',
         '.nsbtp': 'texture pattern animation', '.nsbma': 'colour animation',
         '.kcl': 'collision', '.spa': 'particles'}

FILES, OPTIONS = {}, None       # set before the workers start


def kind_of(path):
    return KINDS.get(os.path.splitext(path)[1].lower())


def split(path):
    """'data/x.carc:MapObj/a.nsbmd' -> ('data/x.carc', 'MapObj/a.nsbmd')."""
    head, colon, leaf = path.rpartition(':')
    return (head, leaf) if colon else ('', path)


def wanted(path):
    pattern = OPTIONS.only
    if not pattern:
        return True
    return pattern.lower() in path.lower() or \
        fnmatch.fnmatch(path.lower(), pattern.lower())


class Source:
    """One archive (or one loose file) with what belongs to it."""

    def __init__(self, path):
        self.path = path
        self.members = dict(files.walk({path: FILES[path]}))
        # a course keeps the textures of its two large models in a second
        # archive, '<course>Tex.carc'
        stem, ext = os.path.splitext(path)
        self.partner = {}
        for other in (stem + 'Tex' + ext, stem[:-3] + ext
                      if stem.endswith('Tex') else ''):
            if other in FILES:
                self.partner = dict(files.walk({other: FILES[other]}))
        if ':' not in next(iter(self.members), ''):     # a loose file
            folder = os.path.dirname(path) + '/'
            for p in FILES:
                if os.path.dirname(p) + '/' == folder and kind_of(p):
                    self.partner[p] = FILES[p]
        self._sets, self._pairs, self._patterns = {}, None, None

    def everything(self):
        yield from self.members.items()
        yield from self.partner.items()

    def textures_of(self, path):
        """The texture set stored in a file, or None."""
        if path not in self._sets:
            data = self.members.get(path) or self.partner.get(path)
            found = None
            if data and kind_of(path) in ('model', 'textures'):
                try:
                    found = model3d.TextureSet.from_file(data)
                except Exception:       # reported when its own turn comes
                    found = None
            self._sets[path] = found
        return self._sets[path]

    @property
    def patterns(self):
        """{path: [pattern animation]} of the archive and its partner."""
        if self._patterns is None:
            self._patterns = {}
            for path, data in self.everything():
                if kind_of(path) == 'texture pattern animation':
                    try:
                        self._patterns[path] = model3d.read_animations(data)
                    except Exception:
                        pass
        return self._patterns

    @property
    def pairs(self):
        """{texture name: [palette names]} as the models use them."""
        if self._pairs is None:
            self._pairs = collections.defaultdict(list)
            uses = []
            for path, data in self.everything():
                if kind_of(path) == 'model':
                    try:
                        uses += [(m.texture, m.palette)
                                 for model in model3d.read_models(data)[0]
                                 for m in model.materials]
                    except Exception:
                        pass
            for anims in self.patterns.values():
                uses += [key[1:] for a in anims
                         for keys in a.tracks.values() for key in keys]
            for tex, pal in uses:
                if tex and pal not in self._pairs[tex]:
                    self._pairs[tex].append(pal)
        return self._pairs

    def find_textures(self, path, own, names):
        """Everything a model may use: its own, its namesake's, any other."""
        out = model3d.TextureSet()
        if own:
            out.update(own)
        leaf = os.path.splitext(split(path)[1])[0]
        for other, _data in self.everything():
            if os.path.splitext(split(other)[1])[0] == leaf and \
                    kind_of(other) == 'textures':
                out.update(self.textures_of(other) or model3d.TextureSet())
        if any(n and n not in out.textures for n in names):
            for other, _data in self.everything():
                if kind_of(other) in ('model', 'textures'):
                    out.update(self.textures_of(other) or
                               model3d.TextureSet())
        return out


class Pictures:
    """Decodes textures once and writes them next to the model."""

    def __init__(self, textures, folder):
        self.textures, self.folder = textures, folder
        self.done, self.first, self.unfolded = {}, {}, set()

    def picture(self, tex, pal):
        texture = self.textures.textures.get(tex)
        if texture is None:
            return None
        if pal not in self.textures.palettes:
            pal = self.textures.guess_palette(tex) \
                if texture.format != 7 else None
        key = tex, pal
        if key not in self.done:
            rgba = texture.decode(self.textures.palettes.get(pal, b''))
            name = tex if self.first.setdefault(tex, pal) == pal \
                else '%s@%s' % (tex, pal)
            path = os.path.join(self.folder, model3d.safe_name(name))
            os.makedirs(self.folder, exist_ok=True)
            write_png(path + '.png', texture.width, texture.height, rgba)
            self.done[key] = (path, render3d.Picture(
                texture.width, texture.height, rgba, texture.translucent))
        return self.done[key]

    def skin(self, material):
        found = self.picture(material.texture, material.palette)
        if not found:
            return None
        path, pic = found
        folds = [material.wrap(axis) == 'mirror' for axis in (0, 1)]
        unfolded = path + '.png'
        if any(folds):
            unfolded = '%s.mirror%s%s.png' % (path, '_s' * folds[0],
                                              '_t' * folds[1])
            if unfolded not in self.unfolded:
                self.unfolded.add(unfolded)
                write_png(unfolded, *model3d.unfold(
                    pic.width, pic.height, pic.rgba, *folds))
        alphas = pic.rgba[3::4]
        return model3d.Skin(pic.width, pic.height, path + '.png', unfolded,
                            [1 + f for f in folds], pic.translucent,
                            min(alphas) < 128)


# -- one function per kind of file -----------------------------------------
def do_model(src, path, data, out, notes):
    models, own = model3d.read_models(data)
    names = {m.texture for model in models for m in model.materials}
    textures = src.find_textures(path, own, names)
    pictures = Pictures(textures, out + '.textures')
    missing = sorted(n for n in names if n and n not in textures.textures)
    if missing:
        notes.append('no texture called ' + ', '.join(missing))
    # pictures the model shows only while a pattern animation runs
    for anims in src.patterns.values():
        for anim in anims:
            if any(m.name in anim.tracks for model in models
                   for m in model.materials):
                for keys in anim.tracks.values():
                    for _frame, tex, pal in keys:
                        if own is None or tex in own.textures:
                            pictures.picture(tex, pal)
    for model in models:
        base = out if len(models) == 1 else \
            '%s.%s' % (out, model3d.safe_name(model.name))
        batches = model.build()
        skins = {m.name: s for m in model.materials
                 for s in (pictures.skin(m),) if s}
        model3d.write_obj(base, batches, skins)
        model3d.write_gltf(base + '.gltf', batches, skins, model.name)
        if OPTIONS.previews:
            draw_model(src, path, model, pictures, base)


def looks(model, pictures, pattern=None):
    """The renderer's pictures, with a pattern animation's swaps applied."""
    out = {}
    for m in model.materials:
        found = pictures.picture(*(pattern or {}).get(
            m.name, (m.texture, m.palette)))
        if found:
            out[m.name] = found[1]
    return out


def draw_model(src, path, model, pictures, base):
    look = looks(model, pictures)
    turned = model.build(view=render3d.QUARTER)
    write_png(base + '.preview.png', *render3d.render(turned, look))
    leaf = os.path.splitext(split(path)[1])[0]
    if os.path.basename(leaf) == 'course_model':
        write_png(base + '.top.png', *render3d.render(
            model.build(view=render3d.TOP), look, 1024, render3d.TOP, True))
    for other, anims in src.patterns.items():
        if os.path.splitext(split(other)[1])[0] != leaf:
            continue
        for anim in anims:
            frames = sorted({k[0] for keys in anim.tracks.values()
                             for k in keys})[:32]
            write_png('%s.%s.pattern.png' % (
                base, model3d.safe_name(anim.name)),
                      *render3d.strip([render3d.render(
                          turned, looks(model, pictures, anim.pattern(f)),
                          192) for f in frames]))
    # 'P_MR_drive' moves the model 'P_MR', unless it has a model of its own
    models = {os.path.splitext(split(p)[1])[0] for p, _d in src.everything()
              if kind_of(p) == 'model'}
    for other, data in src.everything():
        name = os.path.splitext(split(other)[1])[0]
        if kind_of(other) != 'joint animation' or name != leaf and (
                name in models or not name.startswith(leaf + '_')):
            continue
        moves = model3d.read_animations(data)
        for anim in moves:
            if max(anim.tracks, default=0) >= len(model.nodes):
                continue
            poses = [model.build(anim.pose(round(f * (anim.frames - 1) / 7)),
                                 render3d.QUARTER) for f in range(8)]
            tag = os.path.basename(name)
            if len(moves) > 1:
                tag += '.' + model3d.safe_name(anim.name)
            write_png('%s.preview.png' % os.path.join(
                os.path.dirname(base), tag + '.nsbca'),
                *render3d.strip([render3d.render(
                    p, look, 192, frame=[b for q in poses for b in q])
                    for p in poses]))


def do_textures(src, path, data, out, notes):
    textures = src.textures_of(path)
    if textures is None:
        raise ValueError('no textures inside')
    pictures = Pictures(textures, out + '.textures')
    for name in textures.textures:
        known = [p for p in src.pairs.get(name, ())
                 if p in textures.palettes]
        for pal in known or [None]:
            pictures.picture(name, pal)


def do_animation(src, path, data, out, notes):
    with open(out + os.path.splitext(path)[1] + '.json', 'w') as handle:
        json.dump([a.summary() for a in model3d.read_animations(data)],
                  handle, separators=(',', ':'))


def do_collision(src, path, data, out, notes):
    col = collision.Collision(data)
    if col.skipped:
        notes.append('%d flat triangles left out' % col.skipped)
    collision.write_obj(out, col)
    if OPTIONS.previews:
        write_png(out + '.top.png', *render3d.render(
            collision.to_meshes(col, up_only=True), None, 1024,
            render3d.TOP, True))


def do_particles(src, path, data, out, notes):
    spa = model3d.Particles(data)
    folder = out + '.textures'
    os.makedirs(folder, exist_ok=True)
    for texture, palette in spa.textures:
        write_png(os.path.join(folder, texture.name + '.png'), texture.width,
                  texture.height, texture.decode(palette))
    with open(out + '.spa.json', 'w') as handle:
        json.dump(spa.summary(), handle, indent=1)


HANDLERS = {'model': do_model, 'textures': do_textures,
            'collision': do_collision, 'particles': do_particles}


def work(path):
    """Handle one archive; returns [(member, kind, notes, error)]."""
    report = []
    try:
        src = Source(path)
    except Exception as err:
        return [(path, 'archive', [], repr(err))]
    for member, data in src.members.items():
        kind = kind_of(member)
        if not kind or not wanted(member):
            continue
        out = os.path.join(OPTIONS.out, *os.path.splitext(
            member.replace(':', '/'))[0].split('/'))
        notes, error = [], None
        try:
            os.makedirs(os.path.dirname(out), exist_ok=True)
            HANDLERS.get(kind, do_animation)(src, member, data, out, notes)
        except Exception as err:
            error = repr(err)
            if OPTIONS.debug:
                traceback.print_exc()
        report.append((member, kind, notes, error))
    return report


def main(argv=None):
    global FILES, OPTIONS
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument('rom')
    parser.add_argument('-o', '--out')
    parser.add_argument('--only', metavar='PATTERN',
                        help='part of a path, or a wildcard pattern')
    parser.add_argument('--previews', action='store_true')
    parser.add_argument('--list', action='store_true',
                        help='only show what there is')
    parser.add_argument('-j', '--jobs', type=int, default=2)
    parser.add_argument('--debug', action='store_true',
                        help='show where an error came from')
    OPTIONS = parser.parse_args(argv)
    with open(OPTIONS.rom, 'rb') as handle:
        image = handle.read()
    release = identify(hashlib.sha1(image).hexdigest())
    if release is None:
        release = image[12:16].decode('ascii', 'replace')
        print('warning: not a known release, trying anyway', file=sys.stderr)
    FILES = files.rom_files(Rom.parse(image))
    if OPTIONS.list:
        for path, data in files.walk(FILES):
            if kind_of(path) and wanted(path):
                print('%8d  %-28s %s' % (len(data), kind_of(path), path))
        return 0
    if not OPTIONS.out:
        OPTIONS.out = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            'build', release, 'assets')

    jobs = [p for p, d in FILES.items()
            if kind_of(p) or files.is_packed(d) or files.is_archive(d)]
    if OPTIONS.only:
        jobs = [p for p in jobs if any(
            wanted(m) and kind_of(m) for m, _d in
            files.walk({p: FILES[p]}))]
    # the largest first, so that no worker is left with a long tail
    jobs.sort(key=lambda p: -len(FILES[p]))
    counts, failed = collections.Counter(), collections.Counter()
    # the workers inherit the files that were read above
    context = multiprocessing.get_context('fork') if OPTIONS.jobs > 1 and \
        'fork' in multiprocessing.get_all_start_methods() else None
    pool = context.Pool(OPTIONS.jobs) if context else None
    results = pool.imap_unordered(work, jobs) if pool else map(work, jobs)
    for report in results:
        for path, kind, notes, error in report:
            counts[kind] += 1
            for note in notes:
                print('%s: %s' % (path, note))
            if error:
                failed[kind] += 1
                print('%s: FAILED: %s' % (path, error))
    if pool:
        pool.close()
        pool.join()
    print('%s -> %s' % (release, OPTIONS.out))
    for kind in sorted(counts):
        print('  %-28s %5d done, %d failed' % (
            kind, counts[kind] - failed[kind], failed[kind]))
    if not counts:
        print('nothing matches')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
