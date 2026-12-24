"""Read the annotation files.

annotations/<release>/*.txt hold one symbol per line:

    <module> <address> <name>

`#` starts a comment.  annotations/notes/*.txt describe names once for all
releases: a line `name:` followed by indented text.

annotations/numbers.txt lists, for all releases, blocks whose words are plain
numbers although some of them look like addresses:

    <name> [<lowest>-<highest>]

`name` is a data block, or a function and then its constants are meant.  With
a range only the words in that range are numbers.
"""
import glob
import os
import re

NAME = re.compile(r'[A-Za-z_][A-Za-z0-9_]*$')


class Symbols(dict):
    """(module, address) -> name, plus `.notes`: name -> lines of text, and
    `.numbers`: name -> range of values that are not addresses."""

    def __init__(self):
        super().__init__()
        self.notes, self.numbers = {}, {}
        self.source = {}


def load(root, release, skip=()):
    table, seen = Symbols(), {}
    for path in sorted(glob.glob(os.path.join(root, release, '*.txt'))):
        if os.path.basename(path) in skip:
            continue
        with open(path, encoding='utf-8') as f:
            for n, line in enumerate(f, 1):
                line = line.split('#', 1)[0].split()
                if not line:
                    continue
                where = '%s:%d' % (path, n)
                if len(line) != 3 or not NAME.match(line[2]):
                    raise ValueError('%s: cannot read this line' % where)
                key = line[0], int(line[1], 16)
                if key in table:
                    raise ValueError('%s: address already named at %s'
                                     % (where, table.source[key]))
                cpu = line[0].startswith('arm7')
                if (cpu, line[2]) in seen:
                    raise ValueError('%s: name already used at %s'
                                     % (where, seen[cpu, line[2]]))
                table[key] = line[2]
                table.source[key] = seen[cpu, line[2]] = where
    for path in sorted(glob.glob(os.path.join(root, 'notes', '*.txt'))):
        name = None
        with open(path, encoding='utf-8') as f:
            for line in f:
                line = line.rstrip()
                if not line or line.startswith('#'):
                    continue
                if line[0] not in ' \t' and line.endswith(':'):
                    name = line[:-1]
                    table.notes.setdefault(name, [])
                elif name:
                    table.notes[name].append(line.strip())
    path = os.path.join(root, 'numbers.txt')
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            for line in f:
                line = line.split('#', 1)[0].split()
                if line:
                    low, high = line[1].split('-') if len(line) > 1 else \
                        ('0', 'ffffffff')
                    table.numbers[line[0]] = int(low, 16), int(high, 16)
    return table
