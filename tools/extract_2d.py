#!/usr/bin/env python3
"""Turn the 2D graphics of a cartridge image into PNG and JSON files.

    python3 tools/extract_2d.py ROM [-o OUT] [--only PATTERN] [--list]

The output mirrors the image's directories; an archive becomes a directory.
Without -o it goes to build/<release>/assets/.  PATTERN is matched against
paths such as data/Scene/Race.carc:race_m.NCER, with * and ? as wildcards; a
pattern without them matches any path that contains it.
"""
import argparse
import collections
import fnmatch
import hashlib
import json
import multiprocessing
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from mkds import files, gfx2d, nds, png, versions       # noqa: E402

LANGUAGES = ('en', 'es', 'fr', 'ge', 'it', 'ja', 'kr', 'us')

# extension -> what it is; one entry per kind of file this tool renders
KINDS = {
    'nclr': 'palette', 'ncgr': 'tiles', 'nscr': 'screen', 'ncer': 'cells',
    'nanr': 'animation', 'nftr': 'font', 'bncl': 'layout', 'bnbl': 'layout',
    'bnll': 'layout', 'lld': 'emblem layout', 'spa': 'particles',
    'nbfc': 'icon', 'nbfp': 'palette', 'char': 'icon', 'pltt': 'palette',
    'nbfs': 'bitmap'}

# Three karts a driver, and one palette file for each of the three.
TURNS = {'Kart_icon_o_all': ('Kart_icon_o_A', 'Kart_icon_o_B',
                             'Kart_icon_o_C')}

# Names in the demos that do not lead to their partner: start of the item's
# name -> start of the partner's.  Found by trying which tiles fit.
PARTNERS = {
    'OekakiBgScr': 'OekakiBg', 'Oekaki': 'OekakiBg', 'Screen0': 'C',
    'Character0': 'Color0', 'playerA': 'bros_obj', 'pause': 'over_bg',
    'E3_communication_error': 'over_bg', 'E3_error.': 'over_bg',
    'E3_select_character_gp_m1': 'E3_select_menu_m_b',
    'E3_select_character_gp_m2': 'E3_select_menu_m_b'}
# These have a palette of their own name that the program never asks for; with
# the other one the colours come out right.
PALETTE_NAMES = {'emblem_camera_s': 'emblem_s'}


def kind_of(path):
    leaf = path.rsplit('/', 1)[-1]
    if re.fullmatch(r'ghost_\d+\.bin', leaf):
        return 'ghost'
    return KINDS.get(leaf.rpartition('.')[2].lower())


def split_path(path):
    """'a/b.carc:c/d.NCGR' -> ('a/b.carc', 'c/d.NCGR'); loose files belong
    to their directory."""
    if ':' in path:
        return tuple(path.rsplit(':', 1))
    return path.rpartition('/')[0], path.rpartition('/')[2]


def archive_names(home):
    """An archive's (name without language, language or None)."""
    match = re.fullmatch(r'(.*)_(%s)\.carc' % '|'.join(LANGUAGES), home)
    if match:
        return match[1] + '.carc', match[2]
    return home, None


def relatives(home, homes):
    """Where to look for partners: own archive, the one without a language,
    then the ones with a shorter name (Race_ta -> Race), each also in this
    language."""
    out = [home]
    base, lang = archive_names(home)
    while True:
        for name in ([base[:-5] + '_%s.carc' % lang] if lang else []) + [base]:
            if name in homes and name not in out:
                out.append(name)
        shorter = re.fullmatch(r'(.*/[^/]+)_[^_/]+\.carc', base)
        if not shorter:
            break
        base = shorter[1] + '.carc'
    return out


def matches(path, pattern):
    if not pattern:
        return True
    if re.search(r'[*?\[]', pattern):
        return fnmatch.fnmatch(path, pattern)
    return pattern in path


class Job:
    """Renders everything in one archive, or one directory of loose files."""

    def __init__(self, table, out, home, pattern=None):
        self.out, self.home, self.pattern = pathlib.Path(out), home, pattern
        self.homes = table
        self.cache, self.partners = {}, {}
        self.done = collections.Counter()
        self.notes = collections.Counter()
        self.failed = []

    # -- access ------------------------------------------------------------
    def load(self, path, reader):
        if path not in self.cache:
            home, name = split_path(path)
            self.cache[path] = reader(self.homes[home][name])
        return self.cache[path]

    def try_load(self, path, reader):
        try:
            return self.load(path, reader)
        except (gfx2d.FormatError, ValueError, IndexError, KeyError,
                gfx2d.struct.error):
            return None

    def paths(self, home, kind):
        sep = ':' if home.endswith('.carc') else '/'
        return [home + sep + n for n in self.homes[home]
                if kind_of(n) == kind]

    def target(self, path, home=None):
        """Output path for a source path, without the picture's ending."""
        own, name = split_path(path)
        where = self.out / (home or own) / name
        where.parent.mkdir(parents=True, exist_ok=True)
        return where

    def folder(self, where, what):
        """Directory for the pictures of one file.  Its name differs from
        the file's, which extract_data.py puts in the same place."""
        place = where.with_name('%s.%s' % (where.name, what))
        place.mkdir(exist_ok=True)
        return place

    def note(self, where, **facts):
        with open(str(where) + '.json', 'w', encoding='utf-8') as out:
            json.dump(facts, out, ensure_ascii=False, indent=1)
            out.write('\n')

    # -- pairing -----------------------------------------------------------
    def pick(self, path, kind, what, homes, fits, floor=.4):
        """Closest name of `what` ('tiles', 'palette'); at the same closeness
        the earlier archive wins."""
        best = None, 0.0
        leaf = split_path(path)[1].rpartition('/')[2]
        for start, partner in PARTNERS.items():
            if leaf.startswith(start):
                for p in self.paths(homes[0], what):
                    if split_path(p)[1].startswith(partner) and fits(p):
                        return p, .5
        for home in homes:
            got = gfx2d.best_match(split_path(path)[1], kind,
                                   self.paths(home, what), fits, floor)
            if got[1] > best[1] + .001:
                best = got
        return best

    def tiles_for(self, path, item, homes, kind):
        """(tiles path, closeness) for a screen or a cell file."""
        key = path, tuple(homes)
        if key not in self.partners:
            self.partners[key] = self.find_tiles(path, item, homes, kind)
        return self.partners[key]

    def find_tiles(self, path, item, homes, kind):
        def right_sort(p, strict=True):
            tiles = self.try_load(p, gfx2d.read_tiles)
            if tiles is None or not tiles.count:
                return False
            if kind == 'bg':
                return tiles.eight == item.eight or not strict
            return tiles.eight == item.eight and item.shift in (
                -1, tiles.shift)

        def fits(p):
            return right_sort(p) and self.share_missing(item, p, kind) <= .25
        best = self.pick(path, kind, 'tiles', homes, fits)
        if best[1] < 1:
            # the same name counts even when it holds only part of the tiles
            near = self.pick(path, kind, 'tiles', homes, right_sort, .99) \
                if kind == 'obj' else self.pick(
                    path, kind, 'tiles', homes,
                    lambda p: right_sort(p, False) and
                    not self.share_missing(item, p, kind), .7)
            if near[1] > best[1] + .001:
                best = near
        return best

    def share_missing(self, item, tiles_path, kind):
        tiles = self.load(tiles_path, gfx2d.read_tiles)
        total = len(item.entries) if kind == 'bg' else sum(
            len(o.tile_numbers(tiles)) for c in item.cells for o in c.objs)
        return item.misses(tiles) / max(total, 1)

    def tiles(self, path, item, tiles_path, homes, kind):
        """Load the tiles.  A sprite file that ends too early lies over a
        larger one in video memory: complete it with that."""
        tiles = self.load(tiles_path, gfx2d.read_tiles)
        if kind == 'obj' and self.share_missing(item, tiles_path, kind):
            def larger(p):
                other = self.try_load(p, gfx2d.read_tiles)
                return other and other.count > tiles.count and \
                    other.shift == tiles.shift and not other.eight
            under, _ = self.pick(path, kind, 'tiles', homes, larger, .3)
            if under:
                rest = self.load(under, gfx2d.read_tiles)
                return gfx2d.Tiles(
                    tiles.data + rest.data[len(tiles.data):], tiles.eight,
                    tiles.columns, tiles.shift), under
        return tiles, None

    def palette_for(self, path, other, homes, kind, eight, banks):
        """Look by the item's own name first, then by its tiles' name."""
        def usable(p):
            pal = self.try_load(p, gfx2d.read_palette)
            return pal and any(pal.has(b, eight) for b in banks or {0})

        def score(p):
            pal = self.load(p, gfx2d.read_palette)
            return sum(pal.has(b, eight) for b in banks) / max(len(banks), 1)
        found = []
        for name in (path, other):
            for own, better in PALETTE_NAMES.items():
                name = name and name.replace(own, better)
            if name:
                found.append(self.pick(name, kind, 'palette', homes, usable,
                                       .3))
        found = [f for f in found if f[0]]
        if not found:
            return None, 0.0
        return max(found, key=lambda f: (f[1] >= .99, score(f[0]), f[1]))

    def palettes_in_turn(self, path, homes):
        """The palettes of a file whose cells take turns, or None."""
        leaf = path.replace('/', ':').rpartition(':')[2].partition('.')[0]
        base, _ = archive_names(homes[0])
        siblings = [h for h in self.homes if archive_names(h)[0] == base]
        found = []
        for name in TURNS.get(leaf, ()):
            hits = [p for h in homes + siblings
                    for p in self.paths(h, 'palette')
                    if p.endswith(name + '.NCLR')]
            if not hits:
                return None
            found.append(hits[0])
        return found or None

    def palette(self, path):
        if path is None:
            return gfx2d.GreyPalette()
        return self.load(path, gfx2d.read_palette)

    def sets_for(self, path, item, kind):
        """Yield (output home, tiles path, tiles, palette path, facts, homes).

        Usually one; but when a shared archive's item has its tiles in the
        language archives, one for each language.
        """
        homes = relatives(self.home, self.homes)
        options = [(None, homes, self.tiles_for(path, item, homes, kind))]
        base, lang = archive_names(self.home)
        found, whole = options[0][2], False
        if found[0]:
            whole = not item.misses(self.tiles(
                path, item, found[0], homes, kind)[0])
        if not lang and (found[1] < 1 or not whole):
            more = []
            for code in LANGUAGES:
                child = base[:-5] + '_%s.carc' % code
                if child in self.homes:
                    wider = relatives(child, self.homes)
                    got = self.tiles_for(path, item, wider, kind)
                    if not got[0]:
                        continue
                    more_tiles = self.tiles(path, item, got[0], wider,
                                            kind)[1]
                    places = {split_path(p)[0] for p in (got[0], more_tiles)
                              if p}
                    if got[1] >= found[1] and places - set(homes):
                        more.append((child, wider, got))
            options = more or options
        for home, wider, (tiles_at, near) in options:
            eight = item.eight if kind == 'bg' else False
            facts = dict(source=path, tiles=tiles_at,
                         tiles_name_match=round(near, 2))
            tiles = None
            if tiles_at:
                tiles, under = self.tiles(path, item, tiles_at, wider, kind)
                eight = tiles.eight
                if under:
                    facts['more_tiles'] = under
            pal, near = self.palette_for(
                path, tiles_at, wider, kind, eight, item.banks())
            facts.update(palette=pal or 'greyscale, no palette found',
                         palette_name_match=round(near, 2))
            if pal and item.banks():
                facts['banks_without_colours'] = [
                    b for b in sorted(item.banks())
                    if not self.palette(pal).has(b, eight)]
            yield home, tiles, pal, facts, wider

    # -- one method per kind -------------------------------------------------
    def do_palette(self, path):
        if path.lower().endswith(('.nbfp', '.pltt')):
            home, name = split_path(path)
            pal = gfx2d.raw_palette(self.homes[home][name])
        else:
            pal = self.palette(path)
        where = self.target(path)
        pal.swatches().save(str(where) + '.png')
        self.note(where, source=path, depth=8 if pal.eight else 4,
                  extended=pal.extended, banks=pal.banks,
                  colours=len(pal.colours))

    def do_tiles(self, path):
        tiles = self.load(path, gfx2d.read_tiles)
        if not tiles.count:
            raise gfx2d.FormatError('no tiles')
        homes = relatives(self.home, self.homes)
        _, kind = gfx2d.name_words(path)
        if kind is None:
            kind = 'bg' if tiles.shift is None else 'obj'
        # sprites and screens that use these tiles tell each tile's bank
        banks, users = {}, []
        for home in homes:
            for user in self.paths(home, 'screen'):
                screen = self.try_load(user, gfx2d.read_screen)
                if kind == 'bg' and screen and self.tiles_for(
                        user, screen, homes, 'bg')[0] == path:
                    users.append(user)
                    for tile, _, _, bank in screen.entries:
                        banks.setdefault(tile, bank)
            for user in self.paths(home, 'cells'):
                cells = self.try_load(user, gfx2d.read_cells)
                if kind == 'obj' and cells and self.tiles_for(
                        user, cells, homes, 'obj')[0] == path:
                    users.append(user)
                    for cell in cells.cells:
                        for obj in cell.objs:
                            for n in obj.tile_numbers(tiles):
                                banks.setdefault(n, obj.bank)
        pal, near = self.palette_for(path, None, homes, kind, tiles.eight,
                                     set(banks.values()))
        if pal is None:
            self.notes['tiles in greyscale'] += 1
        where = self.target(path)
        columns = tiles.columns or 16
        tiles.sheet(self.palette(pal), columns, banks).save(
            str(where) + '.png')
        self.note(where, source=path, tiles=tiles.count, columns=columns,
                  depth=8 if tiles.eight else 4,
                  mapping='2D' if tiles.shift is None
                  else '1D, %d-byte steps' % (32 << tiles.shift),
                  palette=pal or 'greyscale, no palette found',
                  palette_name_match=round(near, 2), used_by=users)

    def do_screen(self, path):
        screen = self.load(path, gfx2d.read_screen)
        for home, tiles, pal, facts, _ in self.sets_for(path, screen, 'bg'):
            where = self.target(path, home)
            facts.update(width=screen.width, height=screen.height,
                         depth=8 if screen.eight else 4,
                         banks=sorted(screen.banks()))
            if tiles is None:
                self.notes['screens without tiles'] += 1
                facts['tiles'] = 'none found, no picture'
                self.note(where, **facts)
                continue
            facts['entries_past_the_tiles'] = screen.misses(tiles)
            if pal is None:
                self.notes['screens in greyscale'] += 1
            screen.render(tiles, self.palette(pal)).save(str(where) + '.png')
            self.note(where, **facts)

    def do_cells(self, path):
        bank = self.load(path, gfx2d.read_cells)
        for home, tiles, pal, facts, homes in self.sets_for(
                path, bank, 'obj'):
            where = self.target(path, home)
            if tiles is None:
                self.notes['cell files without tiles'] += 1
                facts['tiles'] = 'none found, no picture'
            else:
                facts['sprite_tiles_past_the_end'] = bank.misses(tiles)
                turns = self.palettes_in_turn(path, homes)
                if turns:
                    facts.update(palette=turns, palette_use='by cell number '
                                 'modulo %d' % len(turns))
                elif pal is None:
                    self.notes['cell files in greyscale'] += 1
                turns = [self.palette(p) for p in turns or [pal]]
                pictures = [c.render(tiles, turns[i % len(turns)])
                            for i, c in enumerate(bank.cells)]
                place = self.folder(where, 'cells')
                for i, picture in enumerate(pictures):
                    if picture:
                        picture.save(str(place / ('cell_%03d.png' % i)))
                        self.done['cells rendered'] += 1
                sheet = gfx2d.contact_sheet(pictures)
                if sheet:
                    sheet.save(str(where) + '.png')
            facts['cells'] = [dict(
                bounds=c.bounds(), sprites=[o.as_dict() for o in c.objs])
                for c in bank.cells]
            self.note(where, **facts)

    def do_animation(self, path):
        anims = self.load(path, gfx2d.read_animations)
        homes = relatives(self.home, self.homes)
        cells = [p for h in homes for p in self.paths(h, 'cells')]
        near, _ = gfx2d.best_match(split_path(path)[1], 'obj', cells)
        if near is None:
            raise gfx2d.FormatError('no cells for this animation')
        bank = self.load(near, gfx2d.read_cells)
        for home, tiles, pal, facts, _ in self.sets_for(near, bank, 'obj'):
            if tiles is None:
                raise gfx2d.FormatError('no tiles for this animation')
            where = self.target(path, home)
            place = self.folder(where, 'animations')
            facts.update(source=path, cells=near, time_unit='1/60 second',
                         animations=[])
            for i, anim in enumerate(anims):
                shots, origin = gfx2d.render_animation(
                    anim, bank, tiles, self.palette(pal))
                name = 'anim_%03d.png' % i
                if shots:
                    png.write_apng(
                        str(place / name), shots[0].width, shots[0].height,
                        [(s.tobytes(), min(65535, st.delay), 60)
                         for s, st in zip(shots, anim.steps)],
                        0 if anim.mode in (2, 4) else 1)
                    self.done['animations rendered'] += 1
                facts['animations'].append(dict(
                    file=name if shots else None, name=anim.name,
                    play=gfx2d.Animation.MODES.get(anim.mode, anim.mode),
                    loop_start=anim.loop, origin=origin,
                    frames=[dict(cell=s.cell, duration=s.delay, turn=s.turn,
                                 scale=s.scale, move=s.move)
                            for s in anim.steps]))
            self.note(where, **facts)

    def do_font(self, path):
        font = self.load(path, gfx2d.read_font)
        where = self.target(path)
        font.sheet().save(str(where) + '.png')
        codes = collections.defaultdict(list)
        for code, glyph in sorted(font.codes.items()):
            codes[glyph].append(code)
        self.note(
            where, source=path, width=font.width, height=font.height,
            depth=font.depth, baseline=font.baseline, line_height=font.line,
            encoding={1: 'UTF-16', 2: 'Shift-JIS'}.get(
                font.encoding, font.encoding),
            fallback_glyph=font.fallback, sheet_columns=16,
            glyphs=[dict(zip(('left', 'width', 'advance'),
                             font.metrics.get(i, font.default)),
                         codes=codes.get(i, []), chars=[
                             gfx2d.char_of(c, font.encoding)
                             for c in codes.get(i, [])])
                    for i in range(len(font.glyphs))])

    def do_layout(self, path):
        home, name = split_path(path)
        kind, records = gfx2d.read_layout(self.homes[home][name])
        where = self.target(path)
        facts = dict(source=path, kind=kind)
        if kind == 'cells' and records:
            homes = relatives(self.home, self.homes)
            cells = [p for h in homes for p in self.paths(h, 'cells')]

            def fits(p):
                bank = self.try_load(p, gfx2d.read_cells)
                return bank and len(bank.cells) > max(
                    r['cell'] for r in records)
            near, how = gfx2d.best_match(name, 'obj', cells, fits)
            if near:
                bank = self.load(near, gfx2d.read_cells)
                _, tiles, pal, more, _ = next(
                    self.sets_for(near, bank, 'obj'))
                facts.update(more, source=path, cells=near,
                             cells_name_match=round(how, 2))
                if tiles:
                    self.draw_layout(where, records, bank, tiles, pal)
            else:
                self.notes['cell layouts without cells'] += 1
        for rec in records:
            for axis in ('x_anchor', 'y_anchor'):
                if rec[axis] < 3:
                    rec[axis] = gfx2d.ANCHORS[rec[axis]]
        facts['records'] = records
        self.note(where, **facts)

    def draw_layout(self, where, records, bank, tiles, pal):
        """Every item of the list at its place on one 256x192 screen, later
        ones on top: the drop shadows come first in the lists."""
        out = gfx2d.Canvas(256, 192)
        for rec in records:
            cell = bank.cells[rec['cell']]
            picture = cell.render(tiles, self.palette(pal))
            if picture:
                out.draw(picture, *gfx2d.layout_corner(rec, cell.bounds()))
        out.save(str(where) + '.png')

    def do_emblem_layout(self, path):
        home, name = split_path(path)
        self.note(self.target(path), source=path,
                  records=gfx2d.read_emblem_layout(self.homes[home][name]))

    def do_particles(self, path):
        home, name = split_path(path)
        textures = gfx2d.read_particle_textures(self.homes[home][name])
        where = self.target(path)
        place = self.folder(where, 'textures')
        for i, texture in enumerate(textures):
            texture.picture.save(str(place / ('texture_%03d.png' % i)))
        self.done['particle textures rendered'] += len(textures)
        sheet = gfx2d.contact_sheet([t.picture for t in textures])
        if sheet:
            sheet.save(str(where) + '.png')
        # next to the pictures: the 3D tool writes a X.spa.json of its own
        self.note(place / 'textures', source=path, textures=[dict(
            width=t.picture.width, height=t.picture.height, layout=t.form,
            flags='%#x' % t.flags) for t in textures])

    def do_icon(self, path):
        home, name = split_path(path)
        stem = name.rpartition('.')[0]
        near = [n for n in self.homes[home]
                if n.rpartition('.')[0] == stem and kind_of(n) == 'palette']
        data = self.homes[home][name]
        where = self.target(path)
        if near:
            pal = gfx2d.raw_palette(self.homes[home][near[0]])
        else:
            pal = gfx2d.GreyPalette()
            self.notes['icons in greyscale'] += 1
        gfx2d.Tiles(data).sheet(pal, 4).save(str(where) + '.png')
        self.note(where, source=path,
                  palette=near[0] if near else 'greyscale, no palette found')

    def do_bitmap(self, path):
        home, name = split_path(path)
        data = self.homes[home][name]
        if len(data) % 512:
            raise gfx2d.FormatError('not 256 pixels wide')
        where = self.target(path)
        gfx2d.bitmap_15bit(data, 256).save(str(where) + '.png')
        self.note(where, source=path, width=256, height=len(data) // 512)

    def do_ghost(self, path):
        """The driver's emblem kept in a recorded run."""
        home, name = split_path(path)
        data = self.homes[home][name]
        if data[:4] != b'NKDG':
            raise gfx2d.FormatError('not a recorded run')
        pal = None
        for h, names in self.homes.items():
            if 'emblem_s_b.NCLR' in names and h.endswith('.carc'):
                pal = h + ':emblem_s_b.NCLR'
                break
        where = self.target(path)
        gfx2d.bitmap_4bit(data[0x30:0x230], 32, self.palette(pal)).save(
            str(where) + '.png')
        self.note(where, source=path,
                  palette=pal or 'greyscale, no palette found')

    # -- running -------------------------------------------------------------
    def run(self):
        sep = ':' if self.home.endswith('.carc') else '/'
        for name in self.homes[self.home]:
            path = self.home + sep + name
            kind = kind_of(name)
            if not kind or not matches(path, self.pattern):
                continue
            try:
                getattr(self, 'do_' + kind.replace(' ', '_'))(path)
                self.done[kind] += 1
            except (ValueError, IndexError, KeyError, StopIteration,
                    gfx2d.struct.error) as error:
                self.failed.append((path, '%s: %s' % (
                    type(error).__name__, error)))
        return self.done, self.notes, self.failed


# -- the whole image -------------------------------------------------------
_shared = {}


def load_table(image):
    """{archive or directory: {name: bytes}} with only what we can use."""
    rom = nds.Rom.parse(image)
    table = {}
    for path, data in files.walk(files.rom_files(rom)):
        if kind_of(path):
            home, name = split_path(path)
            table.setdefault(home, {})[name] = data
    return rom, table


def start_worker(rom_path):
    _shared['table'] = load_table(pathlib.Path(rom_path).read_bytes())[1]


def run_job(args):
    out, home, pattern = args
    return Job(_shared['table'], out, home, pattern).run()


def write_banner(rom, out):
    icon, titles = gfx2d.read_banner(rom.banner)
    out.mkdir(parents=True, exist_ok=True)
    icon.save(str(out / 'banner_icon.png'))
    with open(out / 'banner_icon.json', 'w', encoding='utf-8') as handle:
        json.dump(dict(titles=titles), handle, ensure_ascii=False, indent=1)
        handle.write('\n')


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Extract 2D graphics as PNG and JSON.')
    parser.add_argument('rom')
    parser.add_argument('-o', '--out', help='output directory')
    parser.add_argument('--only', metavar='PATTERN',
                        help='only paths that match')
    parser.add_argument('--list', action='store_true',
                        help='list the files instead of rendering them')
    parser.add_argument('-j', '--jobs', type=int, default=2,
                        help='worker processes (default 2)')
    args = parser.parse_args(argv)
    image = pathlib.Path(args.rom).read_bytes()
    release = versions.identify(hashlib.sha1(image).hexdigest())
    rom, table = load_table(image)
    todo = []
    for home, names in table.items():
        sep = ':' if home.endswith('.carc') else '/'
        chosen = [home + sep + n for n in names
                  if matches(home + sep + n, args.only)]
        if args.list:
            for path in chosen:
                print('%-14s %s' % (kind_of(path), path))
        elif chosen:
            todo.append((sum(len(names[n]) for n in names), home))
    if args.list:
        return 0
    if args.out:
        out = pathlib.Path(args.out)
    else:
        root = pathlib.Path(__file__).resolve().parent.parent
        out = root / 'build' / (release or rom.header[12:16].decode(
            'ascii', 'replace')) / 'assets'
    if matches('banner_icon', args.only):
        write_banner(rom, out)
    done, notes = collections.Counter(), collections.Counter()
    failed = []
    jobs = [(str(out), home, args.only) for _, home in sorted(
        todo, reverse=True)]
    if args.jobs > 1 and len(jobs) > 1:
        with multiprocessing.Pool(args.jobs, start_worker,
                                  (args.rom,)) as pool:
            results = list(pool.imap_unordered(run_job, jobs))
    else:
        _shared['table'] = table
        results = [run_job(job) for job in jobs]
    for part, remarks, bad in results:
        done.update(part)
        notes.update(remarks)
        failed += bad
    print('%s -> %s' % (release or 'unknown release', out))
    for counts in (done, notes):
        for key in sorted(counts):
            print('%7d  %s' % (counts[key], key))
    print('%7d  files not read' % len(failed))
    for path, why in sorted(failed):
        print('         %s  (%s)' % (path, why))
    return 0


if __name__ == '__main__':
    sys.exit(main())
