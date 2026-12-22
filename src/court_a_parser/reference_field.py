from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable


# This resolver is deliberately syntactic/name-only.  It does not claim an
# e-Gov law ID and does not collapse historical versions onto current law text.
from .law_name_resolver import EXTRA_LAW_ALIASES as LAW_ALIASES

_SCOPE_RE = re.compile(r"[（(]([^）)]{0,80}?(?:につき|について))[）)]")
_NUM = r"[0-9０-９]+"
_KANJI_NUM = r"[〇零一二三四五六七八九十百千萬万]+"
_ANY_NUM = rf"(?:{_NUM}|{_KANJI_NUM})"

# Provision starts are found only at parenthesis depth zero.  This prevents
# law/amendment numbers inside qualifiers from being mistaken for articles.
_PROVISION_TOKEN_RE = re.compile(
    rf"(?:"
    rf"同(?:条|項|号)|"
    rf"条項(?:第)?{_ANY_NUM}|"
    rf"第?{_ANY_NUM}(?:編|篇|章|節|款|目|条|條|項|号|號)|"
    rf"附則|別表|前文|総則|本文|ただし書|但書|柱書き|柱書"
    rf")"
)

_ERA = r"(?:明治|大正|昭和|平成|令和)"
_ERA_YEAR = rf"{_ERA}(?:元年|{_ANY_NUM}年?)"
_DATED_YEAR = rf"{_ERA}(?:元|{_ANY_NUM})年"
_LAW_NUMBER_RE = re.compile(
    rf"{_ERA_YEAR}"
    rf"(?:法律|政令|勅令|府令|省令|規則|条例|告示|布告|訓令|条約|法令)(?:第)?{_ANY_NUM}(?:号|號)"
)
# Legacy Courts citations often omit `第` (and occasionally `年`) in the
# source law-number expression.  This broader span matcher is used only to
# prevent a law-number `...号` token from being mistaken for the cited item.
_SOURCE_LAW_NUMBER_RE = re.compile(
    rf"(?:{_ERA_YEAR}"
    rf"[^，、,;；（）()]{{0,32}}?"
    rf"(?:法律|政令|勅令|府令|県令|省令|規則|条例|告示|布告|訓令|条約|法令)"
    rf"|^同{_ANY_NUM}年[一-龯々]+告示"
    rf"|^[一-龯々]+(?:省令|[都道府県市区町村]条例)"
    rf"|^(?:{_DATED_YEAR}{_ANY_NUM}月{_ANY_NUM}日|同日)(?:連合国最高司令官指令|SCAPIN)"
    rf")第?{_ANY_NUM}[号號]"
)
# A bounded enumeration of issuing ministries in a dated joint ordinance is
# part of its promulgation number, never the cited Item.
JOINT_ORDINANCE_NUMBER_RE = re.compile(
    rf"{_DATED_YEAR}"
    rf"(?:{_ANY_NUM}月{_ANY_NUM}日)?"
    rf"(?:[一-龯々ヶヵ]{{1,12}}[、，,]){{2,12}}"
    rf"[一-龯々ヶヵ]{{1,12}}(?:省令|府令)(?:第)?{_ANY_NUM}(?:号|號)"
)
_ARTICLE_RE = re.compile(rf"(?:第)?(?P<n>{_ANY_NUM})(?:条|條)(?P<branches>(?:(?:の|ノ){_ANY_NUM})*)")
_UNLABELLED_ARTICLE_RE = re.compile(
    rf"(?P<n>{_NUM})(?P<branches>(?:[のノ]{_NUM})*)(?=第{_NUM}項$)"
)
_ARTICLE_RANGE_RE = re.compile(
    rf"(?:第)?(?P<a>{_ANY_NUM})(?:条|條)(?P<abranches>(?:(?:の|ノ){_ANY_NUM})*)"
    rf"\s*(?:から|ないし|乃至|～|〜|－|-)\s*"
    rf"(?:第)?(?P<b>{_ANY_NUM})(?:条|條)(?P<bbranches>(?:(?:の|ノ){_ANY_NUM})*)(?:まで)?"
)
_ARTICLE_RANGE_SUFFIX_RE = re.compile(
    rf"(?:第)?(?P<a>{_ANY_NUM})\s*(?:ないし|乃至|から|～|〜|－|-)\s*"
    rf"(?:第)?(?P<b>{_ANY_NUM})(?:条|條)(?P<bbranches>(?:(?:の|ノ){_ANY_NUM})*)(?:まで)?"
)
_ITEM_RANGE_RE = re.compile(
    rf"(?:第)?(?P<a>{_ANY_NUM})(?:号|號)\s*(?:ないし|乃至|から|～|〜|－|-)\s*"
    rf"(?:第)?(?P<b>{_ANY_NUM})(?:号|號)(?:まで)?"
)
_PARAGRAPH_RE = re.compile(rf"(?:第)?(?P<n>{_ANY_NUM})項")
_PARAGRAPH_RANGE_RE = re.compile(
    rf"(?:第)?(?P<a>{_ANY_NUM})(?:項)?\s*(?:ないし|乃至|から|～|〜|－|-)\s*(?:第)?(?P<b>{_ANY_NUM})項"
)
_ITEM_RE = re.compile(rf"(?:第)?(?P<n>{_ANY_NUM})(?:号|號)(?P<branches>(?:(?:の|ノ){_ANY_NUM})*)(?P<subitem>[イロハニホヘトチリヌルヲワカヨタレソツネナラムウヰノオクヤマケフコエテアサキユメミシヱヒモセスA-Za-z]?)")
_HIERARCHY_RE = re.compile(rf"(?:第)?(?P<n>{_ANY_NUM})(?P<kind>編|篇|章|節|款|目)")
_TABLE_RE = re.compile(rf"別表(?:第)?(?P<n>{_ANY_NUM})?(?P<branches>(?:(?:の|ノ){_ANY_NUM})*)")
_SUPPLEMENTARY_RE = re.compile(r"附則")
_SENTENCE_PARTS = (
    ("ただし書", "proviso"),
    ("但書", "proviso"),
    ("但し書", "proviso"),
    ("本文", "main"),
    ("前段", "first"),
    ("後段", "second"),
    ("柱書き", "chapeau"),
    ("柱書", "chapeau"),
)

# Japanese legal citations also contain old/OCR number forms.  We parse common
# kanji digits conservatively; complex forms become strings rather than guessed
# integers so the source is never lost.
_FULLWIDTH_TRANS = str.maketrans("０１２３４５６７８９", "0123456789")
_SIMPLE_KANJI_DIGITS = {
    "〇": "0", "零": "0", "一": "1", "二": "2", "三": "3", "四": "4",
    "五": "5", "六": "6", "七": "7", "八": "8", "九": "9",
}


@dataclass(frozen=True)
class Segment:
    start: int
    end: int
    raw: str
    scope_marker: str = ""


@dataclass
class ParseContext:
    law_expression: str = ""
    law_designation_raw: str = ""
    candidate_law_designation: str = ""
    article: str = ""
    article_branch: str = ""
    paragraph: str = ""
    item: str = ""


@dataclass
class ParsedMention:
    segment: Segment
    parsed: dict
    parse_status: str
    warnings: list[str] = field(default_factory=list)
    error: str = ""

    @property
    def law_designation_raw(self) -> str:
        return str(self.parsed.get("law_designation_raw") or "")

    @property
    def candidate_law_designation(self) -> str:
        resolver = self.parsed.get("resolver") or {}
        return str(resolver.get("candidate_law_designation") or "")


def _normal_num(value: str | None) -> str:
    if not value:
        return ""
    value = value.translate(_FULLWIDTH_TRANS)
    if value.isdigit():
        return str(int(value))
    # Straight kanji digit sequences such as 二二 are safe to transliterate.
    if value and all(ch in _SIMPLE_KANJI_DIGITS for ch in value):
        return "".join(_SIMPLE_KANJI_DIGITS[ch] for ch in value)
    return value


def _paren_depths(text: str) -> list[int]:
    """Return structural nesting depth for parentheses and matched Japanese quotes.

    Citation separators inside parenthetical qualifiers or quoted instrument titles
    are not top-level separators.  Unmatched quote openers are deliberately ignored
    because legacy Courts text contains malformed fragments such as
    `...件「昭和20年勅令542号）`; treating such an opener as structural would
    swallow every later citation in the field.
    """
    matched_open: set[int] = set()
    matched_close: set[int] = set()
    stacks = {"「": [], "『": []}
    closer_for = {"」": "「", "』": "『"}
    for i, ch in enumerate(text):
        if ch in stacks:
            stacks[ch].append(i)
        elif ch in closer_for:
            op = closer_for[ch]
            if stacks[op]:
                oi = stacks[op].pop()
                matched_open.add(oi)
                matched_close.add(i)

    # The source occasionally omits a closing parenthesis. Ignore only those
    # unmatched openers as nesting controls; keep all source bytes intact.
    balanced_open = set()
    paren_stack = []
    close_pairs = {"）": "（", ")": "("}
    for i, ch in enumerate(text):
        if ch in "（(":
            paren_stack.append((i, ch))
        elif ch in "）)":
            for k in range(len(paren_stack)-1, -1, -1):
                if paren_stack[k][1] == close_pairs[ch]:
                    balanced_open.add(paren_stack[k][0])
                    paren_stack = paren_stack[:k]
                    break
    depths = [0] * (len(text) + 1)
    paren_depth = 0
    quote_depth = 0
    for i, ch in enumerate(text):
        depths[i] = paren_depth + quote_depth
        if ch in "（(" and i in balanced_open:
            paren_depth += 1
        elif ch in "）)" and paren_depth > 0:
            paren_depth -= 1
        if i in matched_open:
            quote_depth += 1
        elif i in matched_close and quote_depth > 0:
            quote_depth -= 1
    depths[len(text)] = paren_depth + quote_depth
    return depths


def find_provision_start(text: str) -> int | None:
    """Segmentation signal compatible with the accepted build-014 corpus.

    Source-law numbers are intentionally still visible here because a standalone
    `昭和23年政令201号` is a valid top-level reference and must terminate at a
    comma.  Parsing uses _find_parse_provision_start() below to avoid treating
    that `201号` as the cited provision within the segment.
    """
    depths = _paren_depths(text)
    for m in _PROVISION_TOKEN_RE.finditer(text):
        if depths[m.start()] == 0:
            return m.start()
    return None


def _find_parse_provision_start(text: str) -> int | None:
    depths = _paren_depths(text)
    law_number_spans = [
        (m.start(), m.end())
        for pattern in (_SOURCE_LAW_NUMBER_RE, JOINT_ORDINANCE_NUMBER_RE)
        for m in pattern.finditer(text)
    ]
    suffix_ranges = [x for x in _ARTICLE_RANGE_SUFFIX_RE.finditer(text)
                     if depths[x.start()] == 0 and not any(a <= x.start() and x.end() <= b for a, b in law_number_spans)]
    for m in _PROVISION_TOKEN_RE.finditer(text):
        if depths[m.start()] != 0:
            continue
        if any(a <= m.start() and m.end() <= b for a, b in law_number_spans):
            continue
        for r in suffix_ranges:
            if r.start() <= m.start() and m.end() <= r.end():
                return r.start()
        # A legal title can itself cite the treaty article giving the
        # instrument its basis ("...条に基く...協定17条"). In that narrow
        # construction only, take the later article after a full instrument
        # designator as the actual citation rather than cutting the title.
        basis = re.match(r"に基(?:く|づく)", text[m.end():])
        if basis and _ARTICLE_RE.fullmatch(m.group(0)):
            for later in _ARTICLE_RE.finditer(text, m.end() + basis.end()):
                if (depths[later.start()] == 0
                        and re.search(r"(?:協定|法律|政令|規則|条例|法|令)",
                                      text[m.end():later.start()])):
                    break
            else:
                # Some instrument titles end with a supplementary provision
                # rather than a later article ("...条に基づく...法律附則2項").
                if not any(
                    depths[later.start()] == 0
                    and re.search(r"(?:協定|法律|政令|規則|条例|法|令)",
                                  text[m.end():later.start()])
                    for later in _SUPPLEMENTARY_RE.finditer(text, m.end() + basis.end())
                ):
                    return m.start()
            continue
        # An explicit numbered form is a locator, not part of the law title.
        start=m.start()
        if m.group().startswith("第") and m.group().endswith("項"):
            # Require a named law followed by a distinct paragraph marker.
            title = re.match(r"[一-龯々ぁ-んァ-ヶー]+(?:法律|法|令)", text)
            if title and _UNLABELLED_ARTICLE_RE.match(text, title.end()):
                return title.end()
        if start>=2 and text[start-2:start]=='別記' and re.fullmatch(r'第?[0-9０-９]+[号號]様式',text[start:]):
            return start-2
        return start
    return None

def _has_provision_signal(text: str) -> bool:
    return find_provision_start(text) is not None


def _trim_span(text: str, start: int, end: int) -> tuple[int, int, str]:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end, text[start:end]


_TERMINAL_NONPROVISION_REFERENCE_RE = re.compile(
    r"[（(](?:通達|通知|告示|訓令|覚書|協定|書簡|基準|要綱|規程)[）)]\s*$"
)
# Generic source-designation detection, independent of issuing agency.
_NUMBERED_INSTRUMENT_REFERENCE_RE = re.compile(
    rf"(?:法律|政令|勅令|府令|省令|規則|条例|規程|訓令|告示|布告|通達|条約)"
    rf"(?:第)?{_ANY_NUM}[―−－-]{_ANY_NUM}"
)
# Standalone sub-item of a rule/standard named without an article suffix.
# Matches only at the end of the visible title (e.g. `...規程2` or `...規程ハ`).
_UNMARKED_INSTRUMENT_CLAUSE_RE = re.compile(
    rf"(?:規程|規則|基準|告示|条例)(?:第?{_ANY_NUM}(?:の{_ANY_NUM})?|[イロハニホヘトチリヌルヲ])$"
    rf"|(?:法|令)(?:第?[0-9０-９]{{4,}}(?:の{_ANY_NUM})?)$"
)
# Former Court citation style: a branch number written without the word 条,
# e.g. 不動産登記法11ノ2. This is a *boundary* signal, not an ID claim.
_LEGACY_NO_ARTICLE_BRANCH_RE = re.compile(
    rf"(?:法律|法|令|規則|条例|規程){_ANY_NUM}(?:ノ|の){_ANY_NUM}$"
)
# A quoted complete instrument ending in an explicit document-type designator.
_QUOTED_DOCUMENT_REFERENCE_RE = re.compile(
    r"[「『][^」』]{1,160}(?:覚書|協定|通達|通知|訓令|規程)[」』]$"
)


def _next_top_level_chunk(text: str, pos: int, depths: list[int]) -> str:
    """Return the next reference, retaining a comma-coordinated title prefix.

    A title may start with two comma-delimited nouns before its collective
    `...及び...要領` instrument name.  A bare noun is not an independent law;
    look one separator ahead when that continuation has clear source-number
    and provision evidence.  Never split the internal title comma.
    """
    end = len(text)
    for j in range(pos + 1, len(text)):
        if depths[j] == 0 and text[j] in "，、,;；":
            end = j
            break
    first = text[pos + 1:end].strip()
    if end < len(text) and first and not (
        _looks_like_standalone_nonprovision_reference(first)
        or _looks_like_explicit_law_provision(first)
    ):
        next_end = len(text)
        for j in range(end + 1, len(text)):
            if depths[j] == 0 and text[j] in "，、,;；":
                next_end = j
                break
        second = text[end + 1:next_end].strip()
        if re.search(
            r"(?:及び|並びに|及)[^，、,;；]*(?:要領|基準|規程|法律|法|規則|条例|告示)",
            second,
        ):
            combined = text[pos + 1:next_end].strip()
            if _looks_like_explicit_law_provision(combined):
                return combined
    return first


def _looks_like_explicit_law_provision(text: str) -> bool:
    """Conservative right-hand signal for splitting a non-provision instrument.

    This is intentionally narrow.  It exists to prevent a standalone source
    such as `...（通達），民訴法223条` from swallowing the following statutory
    citation.  Ordinary commas inside long law titles remain protected.
    """
    pstart = _find_parse_provision_start(text)
    if pstart is None or pstart <= 0:
        return False
    law_expr = text[:pstart].strip(" ，、,;；")
    if not law_expr:
        return False
    law_designation, _, _, _ = _law_parts(law_expr)
    # A citation to a provision of an explicitly numbered notice remains an
    # independent citation even when its full title does not end in "告示".
    if _SOURCE_LAW_NUMBER_RE.search(law_expr):
        return True
    if law_designation in LAW_ALIASES.get():
        return True
    # Full/raw names are accepted only when they visibly end in an instrument
    # designator.  This is a segmentation signal, not canonical resolution.
    return bool(re.search(r"(?:法律|法|令|規則|条例|規程|条約)$", law_designation or "")
                or (_DOCUMENT_DATE_RE.search(law_expr) and re.search(rf"{_DOCUMENT_KIND}$", law_designation)))


# Article-marker omission is a boundary signal only. A source number ending
# in 号 and a bare numeric continuation are not independent named citations.
_UNMARKED_ADDRESS_RE = re.compile(
    rf"[^，、,;；\s]+(?:法律|法|令|規則|条例|規程){_ANY_NUM}"
    rf"(?:(?:ノ|の){_ANY_NUM})?(?:第?{_ANY_NUM}(?:項|号|號))?$"
)
_DOCUMENT_DATE_RE = re.compile(
    rf"(?:(?:明治|大正|昭和|平成|令和)?{_ANY_NUM}年{_ANY_NUM}月{_ANY_NUM}日|"
    rf"(?:明治|大正|昭和|平成|令和)?{_ANY_NUM}[・.．]{_ANY_NUM}[・.．]{_ANY_NUM})"
)
_DOCUMENT_KIND = r"(?:覚書|覺書|書簡|談話|文書|指摘)"
_DATED_QUOTED_MEMO_RE = re.compile(
    rf"(?:覚書|覺書)[「『][^」』]+[」』](?:[（(][^）)]+[）)])?$"
    rf"|[「『][^」』]*(?:覚書|覺書)[」』](?:[（(][^）)]+[）)])?$"
)
_COMPLETE_DOCUMENT_TITLE_RE = re.compile(r"(?:の件|ニ關スル件|に関する件|施行手続|要綱|要領|通達|通知|書簡|談話)$")


def _dated_document(text: str) -> bool:
    return bool(_DOCUMENT_DATE_RE.search(text) and (
        _DATED_QUOTED_MEMO_RE.search(text)
        or re.search(rf"{_DOCUMENT_KIND}(?:[（(][^）)]+[）)])?$", text)
    ))


def _looks_like_standalone_nonprovision_reference(left: str) -> bool:
    left = left.strip()
    # A complete enacted-law number is one source reference, not an Item.
    if (_SOURCE_LAW_NUMBER_RE.fullmatch(left)
            and re.search(r'年[0-9０-９]+月[0-9０-９]+日', left)):
        return True
    if (_UNMARKED_ADDRESS_RE.fullmatch(left) and not _SOURCE_LAW_NUMBER_RE.fullmatch(left)) or _dated_document(left):
        return True
    if not left or _find_parse_provision_start(left) is not None:
        return False
    if _TERMINAL_NONPROVISION_REFERENCE_RE.search(left):
        return True
    law_designation, qualifiers, law_numbers, prefix_notes = _law_parts(left)
    if law_numbers or _SOURCE_LAW_NUMBER_RE.search(left):
        return True
    if _COMPLETE_DOCUMENT_TITLE_RE.search(law_designation):
        return True
    if _NUMBERED_INSTRUMENT_REFERENCE_RE.search(law_designation):
        return True
    if _UNMARKED_INSTRUMENT_CLAUSE_RE.search(law_designation):
        return True
    if _LEGACY_NO_ARTICLE_BRANCH_RE.search(law_designation):
        return True
    if _QUOTED_DOCUMENT_REFERENCE_RE.search(law_designation):
        return True
    if law_designation in LAW_ALIASES.get():
        return True
    # A complete legal/instrument title normally ends in a designator; a mere
    # comma-separated fragment of a long title usually does not.  This protects
    # titles such as `療養の給付，老人医療...に関する省令1条` while allowing
    # `旧利息制限法（...），有限会社法2条` to split.
    return bool(re.search(
        r"(?:法律|法|令|規則|条例|規程|条約|基準|告示|勅令|覚書|協定|規約|通達|通知|書簡|罰則)$",
        law_designation or "",
    ))


def _should_split_after_standalone_nonprovision_reference(left: str, right: str) -> bool:
    return _looks_like_standalone_nonprovision_reference(left) and (
        _looks_like_explicit_law_provision(right)
        or _looks_like_standalone_nonprovision_reference(right)
    )


def _unfinished_numbered_title(text: str, start: int, sep: int, depths: list[int]) -> bool:
    """Keep a comma inside an unfinished numbered decree title ending in `...件`.

    A decree number is not an address. The next reference delimiter must occur
    after the instrument-title terminator, never inside its coordinated nouns.
    No title normalization or Layer3 inference is performed here.
    """
    prefix = text[start:sep].strip()
    number = _SOURCE_LAW_NUMBER_RE.match(prefix)
    if not number or '勅令' not in number.group() or not prefix[number.end():]:
        return False
    if _find_parse_provision_start(prefix) is not None:
        return False
    # A completed title can be followed by a separate cited instrument.
    if re.search(r'(?:に|ニ)(?:関|關)(?:する|スル)件[）)]?$', prefix):
        return False
    end = len(text)
    for pos in range(sep + 1, len(text)):
        if depths[pos] == 0 and text[pos] in '，,;；':
            end = pos
            break
    continuation = text[sep + 1:end]
    return bool(re.search(r'(?:に|ニ)(?:関|關)(?:する|スル)件', continuation))


def segment_reference_text(text: str) -> list[Segment]:
    """Split the raw field at top-level citation boundaries while preserving spans.

    A comma separates a cited provision or two independently identifiable
    instruments, not fragments of a compound title such as
    `療養の給付，老人医療...に関する省令1条`.
    Scope markers such as `（１につき）` start a new logical group even when the
    Courts source omits a comma before them.
    """
    if not text:
        return []
    depths = _paren_depths(text)
    segments: list[Segment] = []
    start = 0
    active_scope = ""
    i = 0

    def emit(a: int, b: int, scope: str) -> None:
        a, b, raw = _trim_span(text, a, b)
        raw = raw.strip("，、,;； ")
        # Adjust span after punctuation trim for provenance approximately/exactly.
        if not raw:
            return
        raw_pos = text.find(raw, a, b + 1)
        if raw_pos >= 0:
            a, b = raw_pos, raw_pos + len(raw)
        segments.append(Segment(a, b, raw, scope))

    while i < len(text):
        if depths[i] == 0 and text[i] in "（(":
            m = _SCOPE_RE.match(text, i)
            if m:
                before = text[start:i]
                if before.strip() and _has_provision_signal(before):
                    emit(start, i, active_scope)
                    start = i
                # Scope marker applies from here until another marker.
                active_scope = m.group(1).strip()
                i = m.end()
                continue
        # Distinct law references may be separated by a line break rather than
        # punctuation. A scope label, a soft-wrapped title and a bare article
        # continuation are never sufficient evidence for a new source unit.
        if depths[i] == 0 and text[i] == "\n":
            before = text[start:i].strip()
            right_line = text[i + 1:].split("\n", 1)[0].strip()
            if (re.search(r"[条項号]$", before)
                    and right_line
                    and not right_line.startswith(("（", "(", "[", "［"))
                    and _looks_like_explicit_law_provision(right_line)):
                emit(start, i, active_scope)
                start = i + 1
        # A middle dot or space is a citation boundary only when the left
        # citation ends at a complete numbered provision AND the right side
        # starts with its own explicit instrument name and provision.  In
        # particular, do not split dotted titles, intra-law item lists or
        # whitespace between a law name and the provision it qualifies.
        if depths[i] == 0 and text[i] in "・ \t　":
            left = text[start:i].strip()
            first_start = i + 1
            while first_start < len(text) and text[first_start] in "・ \t　":
                first_start += 1
            first_end = len(text)
            for j in range(first_start, len(text)):
                if depths[j] == 0 and text[j] in "・，、,;；":
                    first_end = j
                    break
            right = text[first_start:first_end].strip()
            right_start = _find_parse_provision_start(right)
            # An instrument number ending in 号 is not a cited ARTICLE;
            # a bare 同法 without its own locator is also not enough.
            right_locator = right[right_start:] if right_start is not None else ""
            # A hierarchy heading may end in a non-address label (e.g.,
            # "第4章第2節　権利侵害").  The label stays in raw provenance, but
            # it must not swallow the next, fully specified law citation.
            hierarchy_with_label = bool(re.search(
                rf"(?:第)?{_ANY_NUM}(?:編|篇|章|節|款|目)[ \t　]+[^・，、,;；\s]{{1,50}}$", left
            ))
            left_complete = bool(re.search(
                rf"(?:第)?{_ANY_NUM}(?:条|條|項|号|號)$", left
            )) or hierarchy_with_label
            if (left_complete
                    and _looks_like_explicit_law_provision(left)
                    and _looks_like_explicit_law_provision(right)
                    and re.match(rf"(?:第?{_ANY_NUM}(?:条|條|項)|第?{_ANY_NUM}(?:編|篇|章|節|款|目)|附則|別表)", right_locator)):
                emit(start, i, active_scope)
                start = i + 1
        if depths[i] == 0 and text[i] in "，、,;；":
            if _unfinished_numbered_title(text, start, i, depths):
                i += 1
                continue
            before = text[start:i]
            right = _next_top_level_chunk(text, i, depths)
            # A source-enactment number in an unfinished amendment-time prefix
            # is not a standalone citation.  Keep it attached to the law/provision
            # that follows, e.g. "...改正後で、...改正前の関税法76条".
            if (re.search(r"(?:改正|施行|廃止)(?:前|後)で\s*$", before)
                    and _find_parse_provision_start(before) is None
                    and re.search(r"(?:改正|施行|廃止)(?:前|後)の", right)
                    and _looks_like_explicit_law_provision(right)):
                i += 1
                continue
            if (_find_parse_provision_start(before) is None
                    and _looks_like_standalone_nonprovision_reference(before)
                    and _find_parse_provision_start(right) == 0):
                i += 1
                continue
            # A treaty annex citation can contain a comma before its named
            # article/paragraph clause. Keep annex + clause as one citation.
            if re.search(r"附属書$", before.strip()) and re.match(
                rf"[^，、,;；]{{1,50}}?条項(?:第)?{_ANY_NUM}", right
            ):
                i += 1
                continue
            # A hierarchy citation may include its source heading text, e.g.
            # `...第3章　墓地，納骨堂及び火葬場`.  Once heading text follows
            # the hierarchy token, a comma inside that heading is not itself a
            # citation boundary unless the right side begins another citation.
            hierarchy_heading = False
            hm = re.search(rf"(?:第)?{_ANY_NUM}(?:編|篇|章|節|款|目)", before)
            if hm is not None:
                heading_tail = before[hm.end():].strip()
                hierarchy_heading = bool(heading_tail) and not (
                    _has_provision_signal(right) or _looks_like_standalone_nonprovision_reference(right)
                )
            # A legal instrument's full title can coordinate earlier law names:
            # `A法、B法及びC法...を定める政令` is ONE title, not two citations.
            # The connective must join *legal-instrument names*, not merely
            # ordinary nouns within a separate law title (e.g. 管理及び処分).
            coordinated_title = bool(
                re.search(
                    r"(?:法律|法|政令|勅令|省令|府令|規則|条例|規程)"
                    r"(?:及び|並びに|及)[^，、,;；]*"
                    r"(?:法律|法|政令|勅令|省令|府令|規則|条例|規程)",
                    right,
                )
                and re.search(
                    r"(?:を定める|に関する|ヲ廃止スル|を廃止する|を改正する)",
                    right,
                )
            )
            whole_law = (not coordinated_title and before.rstrip().endswith("全文")
                         and _looks_like_explicit_law_provision(right))
            if (whole_law or (_has_provision_signal(before) and not hierarchy_heading)
                    or (not coordinated_title and
                        _should_split_after_standalone_nonprovision_reference(before, right))):
                emit(start, i, active_scope)
                start = i + 1
        i += 1
    emit(start, len(text), active_scope)

    # Strip a leading scope marker from each raw segment while preserving the
    # source start/end on the full logical segment.
    out: list[Segment] = []
    for seg in segments:
        raw = seg.raw
        scope = seg.scope_marker
        while True:
            m = _SCOPE_RE.match(raw.lstrip())
            if not m:
                break
            scope = m.group(1).strip()
            raw = raw.lstrip()[m.end():].lstrip(" ，、,;；")
        if raw:
            raw_pos = text.find(raw, seg.start, seg.end)
            if raw_pos >= 0:
                out.append(Segment(raw_pos, raw_pos + len(raw), raw, scope))
            else:
                # Defensive fallback: keep the enclosing source span rather
                # than inventing an offset if malformed legacy text defeats
                # exact substring recovery.
                out.append(Segment(seg.start, seg.end, raw, scope))
    return out


def _top_level_parenthetical_spans(text: str) -> list[tuple[int, int, str]]:
    out: list[tuple[int, int, str]] = []
    stack: list[int] = []
    for i, ch in enumerate(text):
        if ch in "（(":
            stack.append(i)
        elif ch in "）)" and stack:
            start = stack.pop()
            if not stack:
                out.append((start, i + 1, text[start:i + 1]))
    return out


def _top_level_parentheticals(text: str) -> list[str]:
    return [x[2] for x in _top_level_parenthetical_spans(text)]


def _law_parts(law_expression: str) -> tuple[str, list[str], list[str], list[str]]:
    spans = _top_level_parenthetical_spans(law_expression)
    prefix_notes: list[str] = []
    working = law_expression.strip()
    # Parenthetical abbreviations/notes sometimes precede the actual law name:
    # `（自賠法）自動車損害賠償保障法3条`, `（旧）...`.
    while True:
        spans_work = _top_level_parenthetical_spans(working)
        if not spans_work or spans_work[0][0] != 0:
            break
        a, b, q = spans_work[0]
        content = q[1:-1]
        is_version = bool(_LAW_NUMBER_RE.search(q) or re.search(r"改正|施行|法律第|政令第|省令第|条例第|告示第", content))
        if is_version:
            break
        prefix_notes.append(q)
        working = working[b:].lstrip()

    qualifiers = _top_level_parentheticals(working)
    name = working
    if qualifiers:
        first = working.find(qualifiers[0])
        if first >= 0:
            name = working[:first]
    name = name.strip(" ，、,;；")
    law_numbers: list[str] = []
    for source in [working, *qualifiers]:
        for pattern in (_LAW_NUMBER_RE, JOINT_ORDINANCE_NUMBER_RE):
            for m in pattern.finditer(source):
                value = m.group(0)
                if value not in law_numbers:
                    law_numbers.append(value)
    return name, qualifiers, law_numbers, prefix_notes


def _resolver(law_designation_raw: str, *, inherited: bool) -> dict:
    if not law_designation_raw:
        return {"status": "unresolved", "candidate_law_designation": "", "egov_law_id": None}
    if law_designation_raw in LAW_ALIASES.get():
        status = "inherited_alias" if inherited else "alias_exact"
        return {"status": status, "candidate_law_designation": LAW_ALIASES.get()[law_designation_raw], "egov_law_id": None}
    status = "inherited_raw_name" if inherited else "raw_name"
    return {"status": status, "candidate_law_designation": law_designation_raw, "egov_law_id": None}


def _first_match_at_depth_zero(regex: re.Pattern[str], text: str):
    depths = _paren_depths(text)
    for m in regex.finditer(text):
        if depths[m.start()] == 0:
            return m
    return None


def _all_matches_at_depth_zero(regex: re.Pattern[str], text: str):
    depths = _paren_depths(text)
    return [m for m in regex.finditer(text) if depths[m.start()] == 0]


def _branch_values(value: str | None) -> list[str]:
    if not value:
        return []
    return [_normal_num(x) for x in re.findall(rf"(?:の|ノ)({_ANY_NUM})", value)]


def _provision_ast(provision_text: str, context: ParseContext, warnings: list[str]) -> tuple[dict, set[tuple[int, int]]]:
    text = provision_text.strip()
    ast: dict[str, object] = {"kind": "other", "raw": text}
    consumed: set[tuple[int, int]] = set()

    def consume(m) -> None:
        if m:
            consumed.add((m.start(), m.end()))

    inherited = {"law": False, "article": False, "paragraph": False, "item": False}
    if text.startswith("同法"):
        inherited["law"] = True; consumed.add((0, 2))
    same_article = _first_match_at_depth_zero(re.compile(r"同条"), text)
    if same_article:
        inherited["article"] = True; consume(same_article)
    same_paragraph = _first_match_at_depth_zero(re.compile(r"同項"), text)
    if same_paragraph:
        inherited["paragraph"] = True; consume(same_paragraph)
    same_item = _first_match_at_depth_zero(re.compile(r"同号"), text)
    if same_item:
        inherited["item"] = True; consume(same_item)

    range_m = _first_match_at_depth_zero(_ARTICLE_RANGE_RE, text) or _first_match_at_depth_zero(_ARTICLE_RANGE_SUFFIX_RE, text)
    article_m = _first_match_at_depth_zero(_ARTICLE_RE, text) or _UNLABELLED_ARTICLE_RE.match(text)
    hierarchy_ms = _all_matches_at_depth_zero(_HIERARCHY_RE, text)
    table_m = _first_match_at_depth_zero(_TABLE_RE, text)
    supp_m = _first_match_at_depth_zero(_SUPPLEMENTARY_RE, text)
    paragraph_range_m = _first_match_at_depth_zero(_PARAGRAPH_RANGE_RE, text)
    paragraph_ms = _all_matches_at_depth_zero(_PARAGRAPH_RE, text)
    paragraph_m = paragraph_ms[0] if paragraph_ms else None
    item_ms = _all_matches_at_depth_zero(_ITEM_RE, text)
    item_range_m = _first_match_at_depth_zero(_ITEM_RANGE_RE, text)
    item_m = item_ms[0] if item_ms else None

    # The earliest structural marker controls the primary provision kind.
    structural = [(m.start(), name) for name, m in (
        ("supplementary", supp_m), ("table", table_m), ("article", range_m or article_m),
        ("hierarchy", hierarchy_ms[0] if hierarchy_ms else None),
        ("paragraph", paragraph_m), ("item", item_m),
    ) if m is not None]
    primary = min(structural)[1] if structural else "other"

    if primary == "supplementary":
        ast["kind"] = "supplementary"; consume(supp_m)
    elif primary == "table":
        ast.update({
            "kind": "table",
            "table": _normal_num(table_m.group("n")),
            "table_branches": _branch_values(table_m.group("branches")),
        }); consume(table_m)
    elif primary == "hierarchy":
        hierarchy = []
        for m in hierarchy_ms:
            node = {"kind": m.group("kind"), "number": _normal_num(m.group("n"))}
            branch = re.match(rf"(?:の|ノ)(?P<n>{_ANY_NUM})", text[m.end():])
            if branch:
                node["branch"] = _normal_num(branch.group("n"))
                consumed.add((m.end(), m.end() + branch.end()))
            hierarchy.append(node)
        ast.update({"kind": "hierarchy", "hierarchy": hierarchy})
        for m in hierarchy_ms: consume(m)
    elif primary == "article":
        ast["kind"] = "article"
    elif primary == "paragraph":
        if context.article:
            ast.update({"kind": "article", "article": context.article, "article_branch": context.article_branch})
            warnings.append("inherited_article_from_paragraph_only")
        else:
            ast["kind"] = "paragraph"
    elif primary == "item":
        if context.article:
            ast.update({"kind": "article", "article": context.article, "article_branch": context.article_branch})
            warnings.append("inherited_article_from_item_only")
        else:
            ast["kind"] = "item"

    if range_m:
        ast.update({
            "article": _normal_num(range_m.group("a")),
            "article_branches": _branch_values(range_m.groupdict().get("abranches")),
            "article_branch": ".".join(_branch_values(range_m.groupdict().get("abranches"))),
            "article_end": _normal_num(range_m.group("b")),
            "article_end_branches": _branch_values(range_m.group("bbranches")),
        }); consume(range_m)
    elif article_m:
        branches = _branch_values(article_m.group("branches"))
        # A joined branch and paragraph such as 条ノ21項 shares its token.
        # Split only a two-digit positive pair. Single digits require review.
        if (branches and paragraph_m and not paragraph_range_m
                and article_m.end() == paragraph_m.end('n')
                and re.fullmatch('[1-9１-９]{2}', paragraph_m.group('n'))):
            branches[-1] = _normal_num(paragraph_m.group('n')[0])
            paragraph_ms[0] = _PARAGRAPH_RE.match(text, paragraph_m.start('n') + 1)
        ast.update({"article": _normal_num(article_m.group("n")), "article_branches": branches, "article_branch": ".".join(branches)})
        consume(article_m)
    elif inherited["article"] and context.article:
        ast.update({"article": context.article, "article_branch": context.article_branch})
        warnings.append("inherited_article")

    if paragraph_range_m:
        ast["paragraph"] = _normal_num(paragraph_range_m.group("a"))
        ast["paragraph_end"] = _normal_num(paragraph_range_m.group("b"))
        ast["paragraph_range_raw"] = paragraph_range_m.group(0)
        consume(paragraph_range_m)
        # Consume any paragraph tokens nested in the range text so they do not
        # become an artificial residual.
        for m in paragraph_ms:
            if paragraph_range_m.start() <= m.start() and m.end() <= paragraph_range_m.end():
                consume(m)
    elif paragraph_m:
        paragraphs = [_normal_num(m.group("n")) for m in paragraph_ms]
        ast["paragraph"] = paragraphs[0]
        if len(paragraphs) > 1:
            ast["paragraphs"] = paragraphs
            warnings.append("multiple_paragraphs")
        for m in paragraph_ms:
            consume(m)
    elif inherited["paragraph"] and context.paragraph:
        ast["paragraph"] = context.paragraph; warnings.append("inherited_paragraph")

    if item_range_m:
        ast["item"] = _normal_num(item_range_m.group("a"))
        ast["item_end"] = _normal_num(item_range_m.group("b"))
        ast["item_range_raw"] = item_range_m.group(0)
        consume(item_range_m)
    elif item_m:
        items = [_normal_num(m.group("n")) for m in item_ms]
        item_branches = _branch_values(item_m.group("branches"))
        ast["item"] = items[0]
        if len(items) > 1:
            ast["items"] = items
            warnings.append("multiple_items")
        for m in item_ms:
            consume(m)
        if item_branches:
            ast["item_branches"] = item_branches
        if item_m.group("subitem"):
            ast["subitem"] = item_m.group("subitem")
    elif inherited["item"] and context.item:
        ast["item"] = context.item; warnings.append("inherited_item")

    # A class marker *between* an article/paragraph and a numbered item is
    # part of the item address (e.g. article 9, group 乙類, item 4).
    # Require an explicit item immediately after it: tax-table `2種乙類8`
    # is a different hierarchy and must remain unresolved.
    group_m = _first_match_at_depth_zero(
        re.compile(rf"(?<=[条條項])(?P<group>[甲乙])類(?=(?:第)?{_ANY_NUM}(?:号|號))"), text)
    if group_m and item_m and group_m.end() == item_m.start():
        ast["item_group"] = group_m.group("group") + "類"
        consume(group_m)

    # Common parenthesized item notation in treaties, e.g. 3条1(a).
    alpha = _first_match_at_depth_zero(re.compile(r"[（(](?P<x>[A-Za-z])[）)]"), text)
    if alpha:
        ast["subitem"] = alpha.group("x"); consume(alpha)

    for token, normalized in _SENTENCE_PARTS:
        pos = text.find(token)
        if pos >= 0 and _paren_depths(text)[pos] == 0:
            ast["sentence_part"] = normalized
            ast["sentence_part_raw"] = token
            consumed.add((pos, pos + len(token)))
            break

    if hierarchy_ms and ast.get("kind") != "hierarchy":
        hierarchy = []
        for m in hierarchy_ms:
            node = {"kind": m.group("kind"), "number": _normal_num(m.group("n"))}
            branch = re.match(rf"(?:の|ノ)(?P<n>{_ANY_NUM})", text[m.end():])
            if branch:
                node["branch"] = _normal_num(branch.group("n"))
                consumed.add((m.end(), m.end() + branch.end()))
            hierarchy.append(node)
        ast["hierarchy"] = hierarchy
        for m in hierarchy_ms: consume(m)

    if ast.get("kind") == "other":
        if "前文" in text:
            ast["kind"] = "preamble"; p = text.find("前文"); consumed.add((p, p + 2))
        elif "総則" in text:
            ast["kind"] = "general"; p = text.find("総則"); consumed.add((p, p + 2))

    if table_m:
        suffix = re.match(r"(?:の)?(?:表|項)", text[table_m.end():])
        if suffix:
            ast["table_suffix_raw"] = suffix.group(0)
            consumed.add((table_m.end(), table_m.end() + suffix.end()))
            warnings.append("table_suffix")

    # Court A occasionally abbreviates 前段／後段／但書／本文 to one character.
    # Only a terminal shorthand directly after an article/paragraph/item is
    # unambiguous; preserve the source token instead of expanding the raw text.
    short_part = re.search(r"(?<=[条條項号號])([前後但本])$", text)
    if short_part and not ast.get("sentence_part"):
        ast["sentence_part"] = {"前": "first", "後": "second", "但": "proviso", "本": "main"}[short_part.group(1)]
        ast["sentence_part_raw"] = short_part.group(1)
        consume(short_part)

    # Retain parenthetical locators/annotations after a provision.  They are
    # intentionally opaque in this dry run rather than guessed.
    annotations = _top_level_parentheticals(text)
    if annotations:
        ast["annotations_raw"] = annotations
        for a, b, _ in _top_level_parenthetical_spans(text):
            consumed.add((a, b))
        warnings.append("provision_annotation")

    ast["inherited_context"] = inherited
    return ast, consumed


def _unparsed_tail(text: str, consumed: Iterable[tuple[int, int]]) -> str:
    mask = [True] * len(text)
    # Qualifier parentheticals are law/version syntax and are not part of the
    # provision residual.  They should not force partial status.
    for q in _top_level_parentheticals(text):
        p = text.find(q)
        if p >= 0:
            for i in range(p, p + len(q)):
                mask[i] = False
    for a, b in consumed:
        for i in range(max(0, a), min(len(text), b)):
            mask[i] = False
    residual = "".join(ch if mask[i] else " " for i, ch in enumerate(text))
    residual = re.sub(r"[\s，、,;；・。．.第のノ〜～\-－]+", "", residual)
    residual = residual.replace("同法", "").replace("同条", "").replace("同項", "").replace("同号", "")
    if residual and set(residual) <= {"「", "『", "」", "』"}:
        return ""
    # Only a terminal 等 / 各号 is an open-ended modifier of an already parsed
    # locator.  Do not infer an enumeration, and preserve the original AST raw.
    return "" if residual in ("等", "各号") else residual


def parse_segment(segment: Segment, context: ParseContext) -> tuple[ParsedMention, ParseContext]:
    warnings: list[str] = []
    raw = segment.raw.strip()
    try:
        pstart = _find_parse_provision_start(raw)
        if pstart is None:
            law_expression = raw.strip(" ，、,;；")
            provision_text = ""
        else:
            law_expression = raw[:pstart].strip(" ，、,;；")
            provision_text = raw[pstart:].strip()

        explicit_inherited_law = law_expression == "同法"
        if explicit_inherited_law:
            law_expression = context.law_expression
            warnings.append("inherited_law_same_law_token")
            inherited_law = True
        elif not law_expression:
            law_expression = context.law_expression
            inherited_law = bool(law_expression)
            if inherited_law:
                warnings.append("inherited_law")
        else:
            inherited_law = False

        law_designation_raw, qualifiers, law_numbers, prefix_notes = _law_parts(law_expression)
        # Recognize two consecutively written temporal clauses before one law.
        # Preserve the full law_expression; expose both clauses as source qualifiers
        # rather than misidentifying a date expression as the name of the law.
        inline_clauses = list(re.finditer(
            rf"(?:明治|大正|昭和|平成|令和){_ANY_NUM}(?:年)?"
            rf"(?:[0-9０-９]+月[0-9０-９]+日)?"
            rf"(?:法律|政令|勅令|省令|府令)(?:第)?{_ANY_NUM}(?:号|號)"
            rf"による(?:改正|施行|廃止)(?:前|後)", law_expression))
        if (len(inline_clauses) >= 2 and inline_clauses[0].start()==0
                and re.fullmatch(r"(?:で[，、,]\s*|の)", law_expression[inline_clauses[0].end():inline_clauses[1].start()])
                and re.fullmatch(r"の[^，、,;；]{1,80}(?:法|令|規則|条例)", law_expression[inline_clauses[1].end():])):
            law_designation_raw=law_expression[inline_clauses[1].end()+1:]
            qualifiers=[m.group(0) for m in inline_clauses]
            warnings.append("inline_temporal_qualifiers")
        if inherited_law and not law_designation_raw:
            law_designation_raw = context.law_designation_raw
        # If law expression was inherited verbatim, the parsed name is inherited too.
        if inherited_law and context.law_designation_raw:
            law_designation_raw = context.law_designation_raw

        if prefix_notes:
            warnings.append("law_prefix_note")
        if qualifiers:
            warnings.append("law_qualifier")
        if any("改正前" in q for q in qualifiers):
            warnings.append("historical_version_qualifier")
        if law_numbers:
            warnings.append("law_number_expression")

        # An explicit law/instrument expression followed only by a paragraph or
        # item does not, by itself, authorize inheriting the previous mention's
        # article.  Preserve it as an instrument-level paragraph/item unless the
        # source explicitly says `同条` (or `同法` is itself inherited).
        provision_context = context
        explicit_law_text = bool(raw[:pstart].strip(" ，、,;；") if pstart is not None else "")
        if explicit_law_text and not explicit_inherited_law and not provision_text.startswith("同条"):
            provision_context = ParseContext(
                law_expression=context.law_expression,
                law_designation_raw=context.law_designation_raw,
                candidate_law_designation=context.candidate_law_designation,
            )
        provision, consumed = _provision_ast(provision_text, provision_context, warnings) if provision_text else ({"kind": "none", "raw": ""}, set())
        if segment.scope_marker:
            warnings.append("scope_marker")

        resolver = _resolver(law_designation_raw, inherited=inherited_law)
        parsed = {
            "scope_marker": segment.scope_marker or None,
            "law_expression": law_expression or None,
            "law_designation_raw": law_designation_raw or None,
            "law_number_raw": law_numbers[0] if law_numbers else None,
            "law_number_expressions": law_numbers,
            "version_qualifier_raw": " ".join(qualifiers) if qualifiers else None,
            "law_prefix_notes": prefix_notes,
            "provision": provision,
            "resolver": resolver,
        }

        # Some Courts rows place the historical/amendment qualifier after the
        # provision rather than after the law name.  Preserve source placement
        # in the provision AST, but also expose the qualifier to the future
        # historical-version resolver.
        post_version_qualifiers = [
            q for q in (provision.get("annotations_raw") or [])
            if any(token in q for token in ("改正前", "改正後", "施行前", "施行後", "廃止前"))
        ]
        if post_version_qualifiers:
            parsed["post_provision_version_qualifiers"] = post_version_qualifiers
            combined = list(qualifiers) + post_version_qualifiers
            parsed["version_qualifier_raw"] = " ".join(combined)
            warnings.append("post_provision_version_qualifier")
            if any("改正前" in q for q in post_version_qualifiers):
                warnings.append("historical_version_qualifier")

        # Multiple complete instrument names before one provision often mean
        # that legacy source text contains several non-article references in a
        # single field chunk.  Preserve them but do not overstate certainty.
        instrument_hits = re.findall(r"(?:法律|法|令|規則|条例|規程|条約|基準|告示|勅令|覚書|協定|規約)", law_designation_raw or "")
        compound_law_expression = len(instrument_hits) >= 3 and any(ch in (law_designation_raw or "") for ch in "，、,;；")
        if compound_law_expression:
            warnings.append("compound_law_expression")

        residual = _unparsed_tail(provision_text, consumed) if provision_text else ""
        if residual:
            # Human-readable hierarchy titles (e.g. `第10章 保険`) are retained
            # as labels rather than treated as parse failure.
            if provision.get("kind") == "hierarchy" and not re.search(r"[0-9０-９条項号]", residual):
                # A contiguous hierarchy prefix has a literal source heading.
                # Residual normalization is only a recognition aid, not label text.
                end = max((b for _, b in consumed), default=0)
                cursor = 0
                contiguous = True
                for a, b in sorted(consumed):
                    if a > cursor and provision_text[cursor:a].strip():
                        contiguous = False
                    cursor = max(cursor, b)
                label = provision_text[end:].strip()
                provision["label_raw"] = label if contiguous and label else residual
                warnings.append("provision_label")
                residual = ""
            else:
                provision["unparsed_tail"] = residual
                warnings.append("unparsed_tail")

        if not law_designation_raw and not inherited_law:
            status = "unresolved"
            warnings.append("law_context_unresolved")
        elif not provision_text:
            # A source-law number is itself a complete instrument reference,
            # even when no article/paragraph follows it.  Preserve that
            # distinction instead of pretending the trailing `号` is an item.
            if _SOURCE_LAW_NUMBER_RE.search(law_expression or ""):
                status = "parsed"
                warnings.append("instrument_only_reference")
            else:
                status = "partial"
                warnings.append("law_only_no_provision")
        elif provision.get("kind") == "other":
            status = "partial"
            warnings.append("provision_unrecognized")
        elif residual or compound_law_expression:
            status = "partial"
        else:
            status = "parsed"

        # Multiple item tokens without an explicit or explicitly inherited
        # article are structurally unsafe (`酒税法64号1号` is a real legacy
        # example).  Keep the tokens but require review rather than inventing
        # an article/item hierarchy.
        if (
            provision.get("kind") == "item"
            and "multiple_items" in warnings
            and not provision.get("article")
        ):
            status = "partial"
            warnings.append("multiple_item_without_article")

        # A segment containing multiple apparent instruments is never promoted
        # to syntactically complete merely because one of them has a recognizable
        # source-law number.  Keep the source but require review/segmentation.
        if compound_law_expression and status == "parsed":
            status = "partial"

        # `同条` without a prior article is semantically ambiguous even if a law
        # name is present.
        inh = provision.get("inherited_context") or {}
        if inh.get("article") and not context.article:
            status = "ambiguous"
            warnings.append("same_article_without_context")
        if inherited_law and not context.law_designation_raw:
            status = "ambiguous"
            warnings.append("inherited_law_without_context")

        new_context = ParseContext(
            law_expression=law_expression or context.law_expression,
            law_designation_raw=law_designation_raw or context.law_designation_raw,
            candidate_law_designation=str(resolver.get("candidate_law_designation") or context.candidate_law_designation),
            article=str(provision.get("article") or (context.article if inherited_law else "")),
            article_branch=str(provision.get("article_branch") or (context.article_branch if inherited_law else "")),
            paragraph=str(provision.get("paragraph") or ""),
            item=str(provision.get("item") or ""),
        )
        return ParsedMention(segment, parsed, status, sorted(set(warnings))), new_context
    except Exception as exc:  # staging must preserve the source even on parser bugs
        parsed = {
            "scope_marker": segment.scope_marker or None,
            "law_expression": None,
            "law_designation_raw": None,
            "provision": {"kind": "other", "raw": raw},
            "resolver": {"status": "unresolved", "candidate_law_designation": "", "egov_law_id": None},
        }
        return ParsedMention(segment, parsed, "error", ["parser_exception"], f"{type(exc).__name__}: {exc}"), context


def parse_reference_field(raw: str) -> list[ParsedMention]:
    context = ParseContext()
    out: list[ParsedMention] = []
    for segment in segment_reference_text(raw):
        parsed, context = parse_segment(segment, context)
        out.append(parsed)
    return out
