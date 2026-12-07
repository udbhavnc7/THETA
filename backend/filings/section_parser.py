"""
Filing section parser for SEC 10-K and 10-Q HTML/SGML documents.

Requirements
------------
- 5.3  Filing sections persisted with section name and text.

Sections are identified by Item headings defined in SEC annual and quarterly
report structures.  HTML is stripped to plain text for storage and agent
consumption.  Plain-text / SGML input is supported as a fallback.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Section catalogue
# ---------------------------------------------------------------------------

# Maps (form_type_key, item_number) → canonical section name.
# form_type_key is "10-K" or "10-Q" (we also normalise amendments).
_SECTION_CATALOGUE: dict[tuple[str, str], str] = {
    # 10-K items (annual report)
    ("10-K", "1"):    "Business",
    ("10-K", "1A"):   "Risk Factors",
    ("10-K", "1B"):   "Unresolved Staff Comments",
    ("10-K", "1C"):   "Cybersecurity",
    ("10-K", "2"):    "Properties",
    ("10-K", "3"):    "Legal Proceedings",
    ("10-K", "4"):    "Mine Safety Disclosures",
    ("10-K", "5"):    "Market for Registrant's Common Equity",
    ("10-K", "6"):    "Selected Financial Data",
    ("10-K", "7"):    "Management's Discussion and Analysis",
    ("10-K", "7A"):   "Quantitative and Qualitative Disclosures About Market Risk",
    ("10-K", "8"):    "Financial Statements and Supplementary Data",
    ("10-K", "9"):    "Changes in and Disagreements With Accountants",
    ("10-K", "9A"):   "Controls and Procedures",
    ("10-K", "9B"):   "Other Information",
    ("10-K", "9C"):   "Disclosure Regarding Foreign Jurisdictions",
    ("10-K", "10"):   "Directors, Executive Officers and Corporate Governance",
    ("10-K", "11"):   "Executive Compensation",
    ("10-K", "12"):   "Security Ownership",
    ("10-K", "13"):   "Certain Relationships and Related Transactions",
    ("10-K", "14"):   "Principal Accountant Fees and Services",
    ("10-K", "15"):   "Exhibits and Financial Statement Schedules",
    # 10-Q items (quarterly report)
    ("10-Q", "1"):    "Financial Statements",
    ("10-Q", "1A"):   "Risk Factors",
    ("10-Q", "2"):    "Management's Discussion and Analysis",
    ("10-Q", "3"):    "Quantitative and Qualitative Disclosures About Market Risk",
    ("10-Q", "4"):    "Controls and Procedures",
    ("10-Q", "5"):    "Other Information",
    ("10-Q", "6"):    "Exhibits",
}

# Maximum characters stored per section.  Prevents DB / vector-store bloat.
_MAX_SECTION_CHARS = 500_000

# ---------------------------------------------------------------------------
# Data contract
# ---------------------------------------------------------------------------

@dataclass
class ParsedSection:
    """A single named section extracted from a filing document."""

    section_name: str    # Canonical name, e.g. "Risk Factors"
    item_number: str     # Normalised item key, e.g. "1A"
    text: str            # Plain-text content (HTML stripped)
    word_count: int
    start_position: int  # Character offset in the *original* document

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _normalise_form_type(form_type: str) -> str:
    """Return '10-K' or '10-Q'; strip /A amendment suffixes."""
    upper = form_type.upper().strip()
    if upper.startswith("10-K"):
        return "10-K"
    if upper.startswith("10-Q"):
        return "10-Q"
    return upper


def _canonical_name(form_key: str, item_number: str) -> str:
    """Look up the canonical section name, falling back to a generic label."""
    return _SECTION_CATALOGUE.get(
        (form_key, item_number), f"Item {item_number}"
    )


def _normalise_item_number(raw: str) -> str:
    """
    Convert a raw item number string to the canonical key used in the catalogue.

    '1a' → '1A',  '7a' → '7A',  '9' → '9',  '9a' → '9A'
    """
    return raw.strip().upper()


def _word_count(text: str) -> int:
    return len(text.split())


def _truncate(text: str) -> str:
    if len(text) > _MAX_SECTION_CHARS:
        return text[:_MAX_SECTION_CHARS]
    return text


def _collapse_whitespace(text: str) -> str:
    """Collapse runs of whitespace to a single space and strip edges."""
    text = re.sub(r"\r\n|\r", "\n", text)
    # Collapse multiple blank lines to a single blank line
    text = re.sub(r"\n{3,}", "\n\n", text)
    # Collapse horizontal whitespace
    text = re.sub(r"[^\S\n]+", " ", text)
    return text.strip()


# ---------------------------------------------------------------------------
# Regex for item headings (shared between HTML and text parsers)
# ---------------------------------------------------------------------------

# Matches headings like:
#   "Item 1."  "Item 1A."  "Item 7A"  "ITEM 1A."
# Groups: (item_number_with_letter)
_ITEM_HEADING_RE = re.compile(
    r"""
    (?:^|\n)                      # start of string or line boundary
    [ \t\xa0]*                    # optional leading whitespace
    ITEM                          # literal word ITEM (case-insensitive flag set)
    [ \t\xa0]+                    # one or more spaces/tabs/non-breaking spaces
    (\d{1,2}[A-C]?)               # item number, e.g. 1, 1A, 7A, 9C
    \.?                           # optional trailing dot
    (?:[ \t\xa0]|$|\n)            # space, end-of-string, or newline follows
    """,
    re.IGNORECASE | re.VERBOSE | re.MULTILINE,
)


def _find_item_spans(text: str) -> list[tuple[str, int]]:
    """
    Return a list of (item_number, start_offset) pairs found in *text*.

    Only the first occurrence of each item number is kept to avoid matching
    the table of contents.  We pick matches that appear after the first
    occurrence of a 'TABLE OF CONTENTS' or 'INDEX' heading, if present, by
    preferring the second occurrence when duplicates are detected.
    """
    raw_matches: list[tuple[str, int]] = []
    for m in _ITEM_HEADING_RE.finditer(text):
        item_num = _normalise_item_number(m.group(1))
        raw_matches.append((item_num, m.start()))

    # If we find each item_number more than once the first hits are likely the
    # ToC.  Deduplicate by keeping the *last* occurrence of each item_number
    # that is > 500 chars from the start (heuristic to skip ToC matches).
    seen: dict[str, int] = {}
    for item_num, start in raw_matches:
        if start > 500 or item_num not in seen:
            seen[item_num] = start

    # Sort by document order
    return sorted(seen.items(), key=lambda x: x[1])


def _build_sections(
    plain_text: str,
    spans: list[tuple[str, int]],
    form_key: str,
    original_offsets: dict[str, int] | None = None,
) -> list[ParsedSection]:
    """
    Slice *plain_text* at the boundaries given by *spans* and return
    a list of :class:`ParsedSection` objects.

    *original_offsets* maps item_number → offset in the **original** (pre-strip)
    document.  When absent, the offset in *plain_text* is used.
    """
    sections: list[ParsedSection] = []
    for idx, (item_num, start) in enumerate(spans):
        end = spans[idx + 1][1] if idx + 1 < len(spans) else len(plain_text)
        raw_slice = plain_text[start:end]

        # Strip the heading line itself from the section body
        first_newline = raw_slice.find("\n")
        body = raw_slice[first_newline:].strip() if first_newline != -1 else raw_slice

        body = _collapse_whitespace(body)
        body = _truncate(body)

        orig_offset = (
            original_offsets.get(item_num, start)
            if original_offsets
            else start
        )

        sections.append(
            ParsedSection(
                section_name=_canonical_name(form_key, item_num),
                item_number=item_num,
                text=body,
                word_count=_word_count(body),
                start_position=orig_offset,
            )
        )
    return sections


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def parse_sections_from_html(html_content: str, form_type: str) -> list[ParsedSection]:
    """
    Parse a 10-K or 10-Q HTML document and extract named sections.

    Uses BeautifulSoup to strip HTML tags and find section boundaries.
    Returns sections in document order.

    Falls back to :func:`parse_sections_from_text` if BeautifulSoup is
    unavailable or the HTML cannot be parsed.  If even the fallback yields no
    sections, the full cleaned text is returned as a single un-named section.
    """
    try:
        from bs4 import BeautifulSoup  # type: ignore[import]
    except ImportError:  # pragma: no cover
        # Degrade gracefully if beautifulsoup4 is not installed
        return parse_sections_from_text(html_content, form_type)

    form_key = _normalise_form_type(form_type)

    try:
        soup = BeautifulSoup(html_content, "lxml")

        # Remove script/style/nav/header/footer noise
        for tag in soup(["script", "style", "nav", "header", "footer", "noscript"]):
            tag.decompose()

        # Record char offsets in the HTML string for each matching element so
        # we can fill start_position with an approximate HTML offset.
        # We approximate by scanning the original HTML for the text of each
        # heading using a regex; good enough for downstream traceability.
        plain_text = soup.get_text(separator="\n")

    except Exception:  # noqa: BLE001
        # Malformed HTML — fall back to text parser
        return _fallback_section(html_content, form_key)

    return _parse_plain_text_internal(plain_text, form_key, original_html=html_content)


def parse_sections_from_text(text: str, form_type: str) -> list[ParsedSection]:
    """
    Fallback parser for plain text or SGML documents.

    Uses regex to find Item headings and extract section text.
    If no sections are found, the full text is returned as a single section.
    """
    form_key = _normalise_form_type(form_type)
    return _parse_plain_text_internal(text, form_key, original_html=None)


def parse_filing_document(raw: str, form_type: str) -> list[ParsedSection]:
    """Parse an EDGAR primary document, choosing HTML or plain-text handling.

    Modern filings are inline-XBRL HTML where item headings are separated by
    non-breaking spaces and table cells.  Running the plain-text regex over raw
    markup produces a single 35k-word ``Document`` blob, so detect HTML first
    and use BeautifulSoup to normalise whitespace.
    """
    head = (raw or "")[:4000].lower()
    looks_like_html = (
        "<html" in head
        or "<!doctype html" in head
        or "<ix:" in head
        or head.lstrip().startswith("<")
    )
    if looks_like_html:
        return parse_sections_from_html(raw, form_type)
    return parse_sections_from_text(raw, form_type)


# ---------------------------------------------------------------------------
# Shared internal implementation
# ---------------------------------------------------------------------------

def _parse_plain_text_internal(
    plain_text: str,
    form_key: str,
    original_html: str | None,
) -> list[ParsedSection]:
    """
    Core section extraction logic shared by both public entry points.

    *plain_text* — already-stripped text to scan for headings.
    *original_html* — if provided, used to compute approximate start_position
                      values in the original HTML document.
    """
    spans = _find_item_spans(plain_text)

    if not spans:
        return _fallback_section(original_html or plain_text, form_key)

    # Build mapping: item_number → approximate offset in original HTML
    original_offsets: dict[str, int] | None = None
    if original_html is not None:
        original_offsets = _approximate_html_offsets(original_html, spans)

    return _build_sections(plain_text, spans, form_key, original_offsets)


def _approximate_html_offsets(
    html: str,
    spans: list[tuple[str, int]],
) -> dict[str, int]:
    """
    For each extracted item number, find its approximate byte offset in the
    original HTML string by scanning for the first occurrence of "Item N".
    """
    offsets: dict[str, int] = {}
    for item_num, _ in spans:
        # Build a loose pattern: "Item" followed by the number
        pat = re.compile(
            r"item\s+" + re.escape(item_num) + r"[.\s]",
            re.IGNORECASE,
        )
        m = pat.search(html)
        offsets[item_num] = m.start() if m else 0
    return offsets


def _fallback_section(raw: str, form_key: str) -> list[ParsedSection]:
    """Return the full cleaned document as one section when no headings found."""
    text = _collapse_whitespace(_strip_html_tags(raw))
    text = _truncate(text)
    return [
        ParsedSection(
            section_name="Document",
            item_number="",
            text=text,
            word_count=_word_count(text),
            start_position=0,
        )
    ]


def _strip_html_tags(html: str) -> str:
    """Very simple regex-based HTML tag stripper used only in the fallback path."""
    # Remove <script>...</script> and <style>...</style> blocks first
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", html, flags=re.DOTALL | re.IGNORECASE)
    # Remove all remaining tags
    text = re.sub(r"<[^>]+>", " ", text)
    # Decode common HTML entities
    text = text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    text = text.replace("&nbsp;", " ").replace("&#160;", " ")
    text = text.replace("&quot;", '"').replace("&#34;", '"')
    text = text.replace("&apos;", "'").replace("&#39;", "'")
    return text
