"""Markdown boundaries shared by the memory search and the offline dispatch brief."""

import re

FRONT = re.compile(r'\A---\n(.*?)^---[ \t]*(?:\n|$)', re.M | re.S)
HEADING = re.compile(r'^#{1,6}\s+(.+)')


def sections(lines, offset):
    start, title = 0, ''
    fence = None
    for i, line in enumerate(lines):
        if fence:
            if line.startswith(fence):
                fence = None
        elif line.startswith(('```', '~~~')):
            fence = line[:3]
        elif heading := HEADING.match(line):
            if i > start:
                yield offset + start, title, lines[start:i]
            start, title = i, heading[1]
    yield offset + start, title, lines[start:]
