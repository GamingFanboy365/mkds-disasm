#!/usr/bin/env python3
"""Check the wiki articles, or pack them for a wiki.

    python3 tools/wiki.py check
    python3 tools/wiki.py xml pages.xml     one file for Special:Import

The articles in wiki/ are MediaWiki text; a file's name is the page's title.
wiki/general is written for players, wiki/technical is about the program.
`check` looks for links to pages or sections that are not there, tables and
markup left open, and names or addresses that annotations/ does not have.
"""
import argparse
import glob
import html
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mkds import symbols                                        # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RELEASES = ('us', 'eu', 'jp', 'kr', 'demo_jp', 'demo_us', 'demo_eu')
TECHNICAL = ' (technical)'
CATEGORY = {'general': 'Mario Kart DS',
            'technical': 'Mario Kart DS (technical)'}
CODE = re.compile(r'<code>(.*?)</code>', re.S)
# a name and its address, in that order: <code>Name</code> (<code>02001234</code>
PAIR = re.compile(r'<code>(\w+)</code>\s*(?:\(|,\s|\|\|\s*)'
                  r'<code>([0-9A-Fa-f]{8})</code>')
FUNCTION = re.compile(r'[A-Z][A-Za-z0-9]*_[A-Z]\w*$')
GLOBAL = re.compile(r'g_[a-z]\w*$')
FORBIDDEN = (
    (r'https?://', 'a link to another site'),
    (r'<ref\b', 'a reference'),
    (r'\[\[\s*(?:File|Image|Media)\s*:', 'a picture'),
    (r'\{\{', 'a template, which another wiki may not have'),
    (r'^##+ \w|^\s*```|\*\*\w|\]\((?!technical)', 'Markdown'),
)


def load_pages(root):
    """{title: (tier, text)} of all articles."""
    pages = {}
    for tier in CATEGORY:
        for path in sorted(glob.glob(os.path.join(root, tier, '*.wiki'))):
            with open(path, encoding='utf-8') as f:
                pages[os.path.basename(path)[:-5]] = tier, f.read()
    return pages


def load_names():
    """All names, and all (name, address) pairs, of all releases."""
    names, places = set(), set()
    for release in RELEASES:
        table = symbols.load(os.path.join(ROOT, 'annotations'), release)
        for (_module, addr), name in table.items():
            names.add(name)
            places.add((name, addr))
    return names, places


def plain(text):
    """Heading text as a reader sees it, which is also its anchor."""
    text = re.sub(r"<[^>]+>|'{2,}", '', text)
    text = re.sub(r'\[\[(?:[^\]|]*\|)?([^\]]*)\]\]', r'\1', text)
    return ' '.join(html.unescape(text).replace('_', ' ').split())


def headings(text):
    return [(len(m[1]), plain(m[2])) for m in
            re.finditer(r'^(=+)\s*(.*?)\s*\1\s*$', text, re.M)]


def first_upper(title):
    title = ' '.join(title.replace('_', ' ').split())
    return title[:1].upper() + title[1:]


def check_links(title, text, pages):
    for m in re.finditer(r'\[\[([^\]|]*)(?:\|[^\]]*)?\]\]', text):
        target, _, section = m[1].partition('#')
        if target.startswith('Category:'):
            continue
        target = target.removeprefix(':')
        if target.startswith('Category:'):
            continue
        page = first_upper(target) if target else title
        if page not in pages:
            yield 'link to a missing page: ' + m[1]
        elif section and plain(section) not in \
                [h for _n, h in headings(pages[page][1])]:
            yield 'link to a missing section: ' + m[1]


def check_markup(text):
    for left, right in (('[[', ']]'), ('<code>', '</code>'),
                        ('<nowiki>', '</nowiki>'), ('<sub>', '</sub>'),
                        ('<sup>', '</sup>')):
        if text.count(left) != text.count(right):
            yield 'not closed: ' + left
    depth = 0
    for number, line in enumerate(text.split('\n'), 1):
        if line.startswith('{|'):
            depth += 1
            if 'class="wikitable' not in line:
                yield 'line %d: a table without class="wikitable"' % number
        elif line.startswith('|}'):
            depth -= 1
        elif depth == 0 and re.match(r'\|[-+ ]|!', line):
            yield 'line %d: a table row outside a table' % number
        if depth not in (0, 1):
            yield 'line %d: tables not closed properly' % number
            return
        if re.sub(r"'''''|'''", '', line).count("''") % 2 or \
                re.sub(r"'''''", "'''", line).count("'''") % 2:
            yield 'line %d: bold or italics not closed' % number
        if line.startswith(' ') and line.strip():
            yield 'line %d: a leading space makes a box' % number
    if depth:
        yield 'a table is not closed'
    level = 1
    for depth, name in headings(text):
        if depth == 1:
            yield 'a first-level heading: ' + name
        if depth > level + 1:
            yield 'a heading level is skipped: ' + name
        level = depth
    seen = set()
    for _depth, name in headings(text):
        if name in seen:
            yield 'two headings are the same: ' + name
        seen.add(name)
    for pattern, what in FORBIDDEN:
        if re.search(pattern, CODE.sub('', text), re.M | re.I):
            yield what


def check_names(text, names, places):
    for code in CODE.findall(text):
        code = html.unescape(code)
        if (FUNCTION.match(code) or GLOBAL.match(code)) and \
                code not in names and \
                not (code.endswith('_') and
                     any(n.startswith(code) for n in names)):
            yield 'unknown name: ' + code
    for name, addr in PAIR.findall(text):
        if name in names and (name, int(addr, 16)) not in places:
            yield '%s is not at %s in any release' % (name, addr)


def check_page(title, tier, text, pages, names, places):
    yield from check_links(title, text, pages)
    yield from check_markup(text)
    yield from check_names(text, names, places)
    if tier == 'technical' and not title.endswith(TECHNICAL) or \
            tier == 'general' and title.endswith(TECHNICAL):
        yield 'the title does not fit the folder'
    other = title.removesuffix(TECHNICAL) if tier == 'technical' \
        else title + TECHNICAL
    if other in pages and '[[%s' % other not in text:
        yield 'no link to ' + other
    if '[[Category:%s]]' % CATEGORY[tier] not in text:
        yield 'no category'
    if not re.search(r"'''[^']", text.split('\n==')[0]):
        yield 'the first section does not name the subject in bold'
    if tier == 'general' and re.search(r'\b0[012][0-9A-Fa-f]{6}\b', text):
        yield 'an address in an article for players'


def linked(pages):
    out = set()
    for title, (_tier, text) in pages.items():
        for target in re.findall(r'\[\[:?([^\]|#]*)', text):
            if first_upper(target) != title:
                out.add(first_upper(target))
    return out


def check(root):
    pages = load_pages(root)
    names, places = load_names()
    problems = ['%s: %s' % (title, p) for title, (tier, text) in pages.items()
                for p in check_page(title, tier, text, pages, names, places)]
    problems += ['%s: no page links here' % t
                 for t in pages if t not in linked(pages)]
    return pages, problems


def to_xml(pages):
    out = ['<mediawiki xmlns="http://www.mediawiki.org/xml/export-0.10/" '
           'version="0.10" xml:lang="en">']
    entries = {title: text for title, (_tier, text) in pages.items()}
    entries['Category:' + CATEGORY['general']] = \
        "Articles about ''Mario Kart DS''."
    entries['Category:' + CATEGORY['technical']] = \
        "Articles about the program and the files of ''Mario Kart DS''.\n\n" \
        '[[Category:%s]]' % CATEGORY['general']
    for title, text in sorted(entries.items()):
        space = 14 if title.startswith('Category:') else 0
        out.append(
            '<page><title>%s</title><ns>%d</ns><revision>'
            '<contributor><username>mkds-disasm</username></contributor>'
            '<model>wikitext</model><format>text/x-wiki</format>'
            '<text xml:space="preserve">%s</text></revision></page>'
            % (html.escape(title), space, html.escape(text, quote=False)))
    return '\n'.join(out + ['</mediawiki>', ''])


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('check')
    p.add_argument('titles', nargs='*', help='only these pages')
    p = sub.add_parser('xml')
    p.add_argument('output')
    for p in sub.choices.values():
        p.add_argument('--root', default=os.path.join(ROOT, 'wiki'))
    args = parser.parse_args()
    if args.command == 'xml':
        pages = load_pages(args.root)
        with open(args.output, 'w', encoding='utf-8') as f:
            f.write(to_xml(pages))
        print('%d pages in %s' % (len(pages), args.output))
        return
    pages, problems = check(args.root)
    if args.titles:
        problems = [p for p in problems
                    if p.split(': ')[0] in args.titles]
    print('\n'.join(problems + ['%d pages, %d problems'
                                % (len(pages), len(problems))]))
    sys.exit(bool(problems))


if __name__ == '__main__':
    main()
