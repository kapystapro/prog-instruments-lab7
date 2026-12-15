"""Regression checks against the original text normalization expression."""
import re
import sys
from html import unescape

import pytest

from catalog_parser.parser import clean_text


def original_clean_text(value):
    return re.sub(r'\s+', ' ', unescape(re.sub(r'<[^>]+>', '', value))).strip()


@pytest.mark.parametrize('value', [
    '', 'plain', '  A\t B\n', ' A\u00a0B\u2003 C ',
    '<b>USB</b>&nbsp;&amp; адаптер', '&lt;b&gt; text &lt;/b&gt;',
    'incomplete <tag', 'A &unknown; B', 'A <x> &amp; B',
    'A&#x20;B&#9;C', '<b></b>', 'A\x00B',
])
def test_normalization_matches_original(value):
    assert clean_text(value) == original_clean_text(value)


def test_all_unicode_whitespace():
    spaces = ''.join(chr(i) for i in range(sys.maxunicode + 1) if chr(i).isspace())
    value = spaces + 'A' + spaces + 'B' + spaces
    assert clean_text(value) == original_clean_text(value) == 'A B'
