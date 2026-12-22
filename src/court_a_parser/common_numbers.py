"""One source of truth for fullwidth-to-ASCII decimal digit transliteration."""

from __future__ import annotations

FULLWIDTH_DIGITS = str.maketrans('０１２３４５６７８９', '0123456789')

KANJI_ONES = ('', '一', '二', '三', '四', '五', '六', '七', '八', '九')
