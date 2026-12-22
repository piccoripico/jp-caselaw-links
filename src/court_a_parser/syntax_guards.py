"""Shared S8 source, S5/S7 evidence, and physical-target guards."""

from __future__ import annotations

import hashlib

import re

CLASS_LABEL = r'[甲乙丙丁戊己庚辛壬癸]'

def source_raw_ast_valid(raw, parsed):
    return isinstance(raw, str) and isinstance(parsed, dict)


def sha256_text(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()

def provision_suffix_matches(provision, raw, law):
    return (isinstance(provision, dict) and isinstance(raw, str)
            and isinstance(law, str) and raw.startswith(law)
            and provision.get('raw') == raw[len(law):])

def single_mention(raw, mentions):
    if len(mentions) != 1 or mentions[0].segment.raw != raw:
        return None
    return mentions[0]


def title_has_one_article(title):
    return len(re.findall(r'[0-9０-９]+条', title)) == 1
