from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup, NavigableString, Tag, UnicodeDammit

PARSER_VERSION = "clean-detail-v1"

CANONICAL_KEYS = {
    "事件番号": "jiken_bangou",
    "事件名": "jiken_mei",
    "裁判年月日": "saiban_nengappi",
    "法廷名": "houtei_mei",
    "裁判所名・部": "saibansho_mei_bu",
    "裁判種別": "saiban_shubetsu",
    "結果": "kekka",
    "判例集等巻・号・頁": "hanreishuu_tou_kan_gou_pe-ji",
    "高裁判例集登載巻・号・頁": "kousai_hanreishuu_tousai_kan_gou_pe-ji",
    "原審裁判所名": "genshin_saibansho_mei",
    "原審事件番号": "genshin_jiken_bangou",
    "原審裁判年月日": "genshin_saiban_nengappi",
    "判示事項": "hanji_jikou",
    "裁判要旨": "saiban_youshi",
    "参照法条": "sanshou_houjou",
    "全文": "zenbun",
}
KNOWN_LABELS = frozenset(CANONICAL_KEYS)

_BLOCK_TAGS = frozenset({
    "address", "article", "aside", "blockquote", "div", "dl", "dt", "dd", "fieldset",
    "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6",
    "header", "hr", "li", "main", "nav", "ol", "p", "pre", "section", "table", "tbody",
    "td", "tfoot", "th", "thead", "tr", "ul",
})
_SKIP_TAGS = frozenset({"script", "style", "noscript", "template", "svg"})
_RUBY_AUX = frozenset({"rt", "rp"})


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def decode_html_bytes(content: bytes) -> tuple[str, dict]:
    if not content:
        return "", {"encoding": "", "replacement_characters": 0, "decode_status": "empty"}
    dammit = UnicodeDammit(content, is_html=True)
    text = dammit.unicode_markup
    encoding = dammit.original_encoding or ""
    if text is None:
        text = content.decode("utf-8", errors="replace")
        encoding = encoding or "utf-8-replace"
    replacements = text.count("\ufffd")
    return text, {
        "encoding": encoding,
        "replacement_characters": replacements,
        "decode_status": "ok" if replacements == 0 else "replacement_characters",
    }


def canonical_url(base_url: str, href: str) -> str:
    absolute = urljoin(base_url, href or "")
    s = urlsplit(absolute.strip())
    return urlunsplit((s.scheme.lower(), s.netloc.lower(), s.path, s.query, ""))


def _is_ascii_indentation(text: str) -> bool:
    # Drop HTML formatting indentation only; full-width spaces and NBSP are visible source characters.
    return bool(text) and all(c in " \t\r\n" for c in text) and any(c in "\r\n\t" for c in text)


def logical_raw_text(node: Tag | BeautifulSoup) -> str:
    """Source-faithful logical plain text.

    HTML bytes remain the ultimate authority. This projection keeps visible characters,
    maps structural breaks to LF, and deliberately avoids whitespace collapse.
    """
    out: list[str] = []

    def newline() -> None:
        if not out or out[-1] != "\n":
            out.append("\n")

    def walk(x) -> None:
        if isinstance(x, NavigableString):
            s = str(x).replace("\r\n", "\n").replace("\r", "\n")
            if _is_ascii_indentation(s):
                return
            out.append(s)
            return
        if not isinstance(x, Tag):
            return
        name = (x.name or "").lower()
        if name in _SKIP_TAGS or name in _RUBY_AUX:
            return
        if name == "br":
            newline(); return
        block = name in _BLOCK_TAGS
        if block and out and out[-1] != "\n":
            newline()
        for child in x.children:
            walk(child)
        if block:
            newline()

    for child in node.children:
        walk(child)
    text = "".join(out).replace("\r\n", "\n").replace("\r", "\n")
    # Generated nested block boundaries are normalized, but source-visible spaces remain untouched.
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip(" \t\n")


def canonical_text(raw: str) -> str:
    s = unicodedata.normalize("NFC", (raw or "").replace("\r\n", "\n").replace("\r", "\n"))
    # ASCII formatting whitespace at line edges is insignificant. Do not strip ideographic spaces.
    lines = [re.sub(r"[ \t]+$", "", re.sub(r"^[ \t]+", "", line)) for line in s.split("\n")]
    s = "\n".join(lines)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip(" \t\n")


def search_text(raw_or_canonical: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", raw_or_canonical or "")).strip()


def normalized_label(node: Tag) -> tuple[str, str]:
    raw = logical_raw_text(node)
    return raw, search_text(canonical_text(raw))


@dataclass
class ParsedLink:
    ordinal: int
    href_raw: str
    href_canonical: str
    anchor_raw_text: str
    anchor_canonical_text: str
    kind: str


@dataclass
class ParsedField:
    source_order: int
    source_label_raw: str
    source_label_normalized: str
    canonical_field_key: str | None
    occurrence_ordinal: int
    presence_state: str
    raw_text: str
    canonical_text: str
    search_text: str
    raw_text_sha256: str
    canonical_text_sha256: str
    extraction_structure: str
    links: list[ParsedLink] = field(default_factory=list)


@dataclass
class ParseResult:
    fields: list[ParsedField]
    receipt: dict


def _link_kind(href: str, label: str, field_key: str | None) -> str:
    path = urlsplit(href).path.lower()
    if path.endswith(".pdf") or ".pdf" in path:
        return "pdf"
    if field_key == "zenbun":
        return "zenbun"
    if "全文" in label:
        return "zenbun"
    return "link"


def _links(value_node: Tag, base_url: str, field_key: str | None) -> list[ParsedLink]:
    out: list[ParsedLink] = []
    for i, a in enumerate(value_node.find_all("a", href=True)):
        href_raw = str(a.get("href") or "")
        href = canonical_url(base_url, href_raw)
        ar = logical_raw_text(a)
        ac = canonical_text(ar)
        out.append(ParsedLink(i, href_raw, href, ar, ac, _link_kind(href, search_text(ac), field_key)))
    return out


def _candidate_scopes(soup: BeautifulSoup) -> list[Tag | BeautifulSoup]:
    preferred = list(soup.select(".module-sub-page-parts-table"))
    if preferred:
        return preferred
    # Fallback only to structural containers that actually contain at least one known metadata label.
    scopes: list[Tag] = []
    for node in soup.find_all(["dl", "table", "section", "div"]):
        labels = [search_text(canonical_text(logical_raw_text(x))) for x in node.find_all(["dt", "th"], recursive=True)]
        if any(x in KNOWN_LABELS for x in labels):
            # Avoid nested duplicate scopes: keep smallest useful containers.
            if not any(node in prior.parents for prior in scopes):
                scopes.append(node)
    return scopes or [soup]


def _pair_nodes(scope: Tag | BeautifulSoup) -> list[tuple[Tag, Tag, str]]:
    pairs: list[tuple[Tag, Tag, str]] = []
    seen_values: set[int] = set()
    for label in scope.find_all("dt"):
        value = label.find_next_sibling()
        if isinstance(value, Tag) and value.name == "dd" and id(value) not in seen_values:
            pairs.append((label, value, "dt/dd")); seen_values.add(id(value))
    for row in scope.find_all("tr"):
        # One row may contain multiple th/td pairs.
        children = [c for c in row.find_all(["th", "td"], recursive=False)]
        i = 0
        while i < len(children):
            if children[i].name == "th" and i + 1 < len(children) and children[i+1].name == "td":
                value = children[i+1]
                if id(value) not in seen_values:
                    pairs.append((children[i], value, "th/td")); seen_values.add(id(value))
                i += 2
            else:
                i += 1
    return pairs


def parse_detail_fields(html: str, base_url: str) -> ParseResult:
    soup = BeautifulSoup(html, "html.parser")
    scopes = _candidate_scopes(soup)
    pair_records: list[tuple[Tag, Tag, str]] = []
    seen_pair: set[tuple[int, int]] = set()
    for scope in scopes:
        for p in _pair_nodes(scope):
            ident=(id(p[0]), id(p[1]))
            if ident not in seen_pair:
                pair_records.append(p); seen_pair.add(ident)

    fields: list[ParsedField] = []
    occurrence: dict[str, int] = {}
    unknown: list[str] = []
    repeated: dict[str, int] = {}
    structures: dict[str, int] = {}
    for order, (label_node, value_node, structure) in enumerate(pair_records):
        label_raw, label_norm = normalized_label(label_node)
        if not label_norm:
            continue
        key = CANONICAL_KEYS.get(label_norm)
        ord_key = key or f"label:{label_norm}"
        occ = occurrence.get(ord_key, 0)
        occurrence[ord_key] = occ + 1
        if occ:
            repeated[ord_key] = occ + 1
        if key is None:
            unknown.append(label_norm)
        raw = logical_raw_text(value_node)
        can = canonical_text(raw)
        sea = search_text(can)
        presence = "present_empty" if raw == "" else "present_nonempty"
        structures[structure] = structures.get(structure, 0) + 1
        fields.append(ParsedField(
            source_order=order, source_label_raw=label_raw, source_label_normalized=label_norm,
            canonical_field_key=key, occurrence_ordinal=occ, presence_state=presence,
            raw_text=raw, canonical_text=can, search_text=sea,
            raw_text_sha256=sha256_text(raw), canonical_text_sha256=sha256_text(can),
            extraction_structure=structure, links=_links(value_node, base_url, key),
        ))

    known_found = sorted({f.canonical_field_key for f in fields if f.canonical_field_key})
    receipt = {
        "parser_version": PARSER_VERSION,
        "field_count": len(fields),
        "known_fields_found": known_found,
        "known_fields_missing": sorted(set(CANONICAL_KEYS.values()) - set(known_found)),
        "present_empty": sum(f.presence_state == "present_empty" for f in fields),
        "unknown_labels": sorted(set(unknown)),
        "repeated_labels": dict(sorted(repeated.items())),
        "link_count": sum(len(f.links) for f in fields),
        "pdf_link_count": sum(1 for f in fields for l in f.links if l.kind == "pdf"),
        "structures": dict(sorted(structures.items())),
        "scope_count": len(scopes),
    }
    return ParseResult(fields, receipt)
