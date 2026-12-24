"""The checker of the wiki articles on made-up pages, and the articles."""
import os
import sys
import unittest
import xml.dom.minidom

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import wiki                                                    # noqa: E402

GOOD = """'''Test''' is a page. See [[Test (technical)]] and [[#Second part]].

== Second part ==
{| class="wikitable"
! A !! B
|-
| 1 || 2
|}

[[Category:Mario Kart DS]]
"""
TECH = """'''Test''' of the program; for players: [[Test#Second part|this]].
<code>Kart_Test</code> (<code>02001234</code>) reads <code>g_kartTest</code>.

[[Category:Mario Kart DS (technical)]]
"""
NAMES = {'Kart_Test', 'g_kartTest'}, {('Kart_Test', 0x02001234)}


def problems(general, technical=TECH):
    pages = {'Test': ('general', general),
             'Test (technical)': ('technical', technical)}
    return [p for title, (tier, text) in pages.items()
            for p in wiki.check_page(title, tier, text, pages, *NAMES)]


class Checker(unittest.TestCase):
    def test_good(self):
        self.assertEqual(problems(GOOD), [])

    def test_faults(self):
        for old, new, expected in (
                ('#Second part', '#Third part', 'missing section'),
                ('[[Test (technical)]]', '[[Nothing]]', 'missing page'),
                ('|}', '', 'not closed'),
                ("'''Test'''", "'''Test''", 'not closed'),
                ('is a page', '{{stub}}', 'template'),
                ('is a page', '[[File:a.png]]', 'picture'),
                ('is a page', 'at 02001234', 'an address'),
                ('[[Category:Mario Kart DS]]', '', 'no category')):
            found = problems(GOOD.replace(old, new, 1))
            self.assertTrue(any(expected in p for p in found), (new, found))

    def test_names(self):
        for old, new, expected in (
                ('Kart_Test', 'Kart_Other', 'unknown name'),
                ('g_kartTest', 'g_other', 'unknown name'),
                ('02001234', '02001238', 'is not at')):
            found = problems(GOOD, TECH.replace(old, new, 1))
            self.assertTrue(any(expected in p for p in found), (new, found))

    def test_export(self):
        text = wiki.to_xml({'A & B': ('general', "'''<code>x</code>''' & y")})
        doc = xml.dom.minidom.parseString(text)
        pages = {p.getElementsByTagName('title')[0].firstChild.data:
                 p.getElementsByTagName('text')[0].firstChild.data
                 for p in doc.getElementsByTagName('page')}
        self.assertEqual(pages['A & B'], "'''<code>x</code>''' & y")
        self.assertEqual(len(pages), 3)


class Articles(unittest.TestCase):
    def test_articles(self):
        self.assertEqual(wiki.check(os.path.join(ROOT, 'wiki'))[1], [])


if __name__ == '__main__':
    unittest.main()
