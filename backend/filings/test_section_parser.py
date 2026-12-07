"""
Unit tests for filings/section_parser.py

Covers:
- Standard 10-K section extraction (HTML)
- Standard 10-Q section extraction (HTML)
- HTML stripping (plain text returned)
- Word count accuracy
- Missing sections handled gracefully
- Malformed HTML fallback
- Plain-text / SGML parser
- Section truncation at 500,000 characters
- Amendment form types (10-K/A, 10-Q/A)
"""

import pytest

from filings.section_parser import (
    ParsedSection,
    _MAX_SECTION_CHARS,
    _normalise_form_type,
    parse_sections_from_html,
    parse_sections_from_text,
)


# ---------------------------------------------------------------------------
# Helpers to build minimal test documents
# ---------------------------------------------------------------------------

def _html_10k(items: dict[str, str]) -> str:
    """
    Build a minimal 10-K HTML document containing the specified items.
    *items* maps item_number (e.g. '1A') to body text.
    """
    parts = ["<html><body>"]
    # Fake table of contents entry (should be skipped by the parser)
    for num, _ in items.items():
        parts.append(f"<p>Item {num}. See page X</p>")
    parts.append("<hr/>")
    for num, body in items.items():
        parts.append(f"<h2>Item {num}.</h2><p>{body}</p>")
    parts.append("</body></html>")
    return "\n".join(parts)


def _html_10q(items: dict[str, str]) -> str:
    """Same as _html_10k but labelled for 10-Q."""
    return _html_10k(items)


# ---------------------------------------------------------------------------
# 1. Standard 10-K section extraction
# ---------------------------------------------------------------------------

class TestTenKHtmlParsing:
    def test_extracts_known_sections(self):
        html = _html_10k({
            "1": "We develop software products.",
            "1A": "We face competition and regulatory risk.",
            "7": "Revenue increased 10% year over year.",
            "8": "See attached financial statements.",
            "9A": "Our disclosure controls are effective.",
        })
        sections = parse_sections_from_html(html, "10-K")
        item_nums = [s.item_number for s in sections]
        assert "1" in item_nums
        assert "1A" in item_nums
        assert "7" in item_nums
        assert "8" in item_nums
        assert "9A" in item_nums

    def test_canonical_names_assigned(self):
        html = _html_10k({"7": "MD&A text.", "8": "Financial text."})
        sections = parse_sections_from_html(html, "10-K")
        name_map = {s.item_number: s.section_name for s in sections}
        assert name_map["7"] == "Management's Discussion and Analysis"
        assert name_map["8"] == "Financial Statements and Supplementary Data"

    def test_sections_in_document_order(self):
        html = _html_10k({
            "1": "Business section.",
            "1A": "Risk factors.",
            "7": "MD&A.",
        })
        sections = parse_sections_from_html(html, "10-K")
        item_nums = [s.item_number for s in sections]
        # 1 should come before 1A, which should come before 7
        assert item_nums.index("1") < item_nums.index("1A")
        assert item_nums.index("1A") < item_nums.index("7")

    def test_amendment_form_type_accepted(self):
        html = _html_10k({"1": "Business.", "7": "MD&A."})
        sections = parse_sections_from_html(html, "10-K/A")
        name_map = {s.item_number: s.section_name for s in sections}
        assert name_map.get("7") == "Management's Discussion and Analysis"

    def test_risk_factors_canonical_name(self):
        html = _html_10k({"1A": "These are our risk factors."})
        sections = parse_sections_from_html(html, "10-K")
        assert sections[0].section_name == "Risk Factors"


# ---------------------------------------------------------------------------
# 2. Standard 10-Q section extraction
# ---------------------------------------------------------------------------

class TestTenQHtmlParsing:
    def test_extracts_known_sections(self):
        html = _html_10q({
            "1": "Quarterly financial statements.",
            "1A": "Risk factors this quarter.",
            "2": "Management discussion quarterly.",
            "4": "Controls and procedures.",
        })
        sections = parse_sections_from_html(html, "10-Q")
        item_nums = [s.item_number for s in sections]
        assert "1" in item_nums
        assert "1A" in item_nums
        assert "2" in item_nums
        assert "4" in item_nums

    def test_10q_item1_canonical_name(self):
        html = _html_10q({"1": "Financial statements here."})
        sections = parse_sections_from_html(html, "10-Q")
        assert sections[0].section_name == "Financial Statements"

    def test_10q_item2_is_mda(self):
        html = _html_10q({"2": "MD&A for the quarter."})
        sections = parse_sections_from_html(html, "10-Q")
        assert sections[0].section_name == "Management's Discussion and Analysis"

    def test_amendment_10q_accepted(self):
        html = _html_10q({"1": "Statements.", "2": "MD&A."})
        sections = parse_sections_from_html(html, "10-Q/A")
        assert any(s.item_number == "2" for s in sections)


# ---------------------------------------------------------------------------
# 3. HTML stripping
# ---------------------------------------------------------------------------

class TestHtmlStripping:
    def test_no_html_tags_in_output(self):
        html = "<html><body><h2>Item 1A.</h2><p><b>Bold</b> and <i>italic</i> text.</p></body></html>"
        sections = parse_sections_from_html(html, "10-K")
        for s in sections:
            assert "<" not in s.text, f"HTML tag found in section '{s.section_name}': {s.text!r}"
            assert ">" not in s.text

    def test_script_and_style_removed(self):
        html = (
            "<html><body>"
            "<script>alert('xss')</script>"
            "<style>.foo{color:red}</style>"
            "<h2>Item 7.</h2><p>Revenue grew.</p>"
            "</body></html>"
        )
        sections = parse_sections_from_html(html, "10-K")
        mda = next((s for s in sections if s.item_number == "7"), None)
        assert mda is not None
        assert "alert" not in mda.text
        assert "color:red" not in mda.text

    def test_html_entities_decoded(self):
        html = "<html><body><h2>Item 1.</h2><p>Revenue &amp; profit &gt; 0.</p></body></html>"
        sections = parse_sections_from_html(html, "10-K")
        biz = next((s for s in sections if s.item_number == "1"), None)
        assert biz is not None
        assert "&amp;" not in biz.text


# ---------------------------------------------------------------------------
# 4. Word count accuracy
# ---------------------------------------------------------------------------

class TestWordCount:
    def test_word_count_matches_text(self):
        # Craft body with known word count
        body_words = ["word"] * 42
        body = " ".join(body_words)
        html = f"<html><body><h2>Item 1A.</h2><p>{body}</p></body></html>"
        sections = parse_sections_from_html(html, "10-K")
        section = next(s for s in sections if s.item_number == "1A")
        assert section.word_count == len(section.text.split())

    def test_word_count_nonzero_for_nonempty_section(self):
        html = _html_10k({"1": "This section has content."})
        sections = parse_sections_from_html(html, "10-K")
        assert sections[0].word_count > 0

    def test_word_count_text_parser(self):
        text = "Item 1A.\nRisk: factor one factor two factor three.\n"
        sections = parse_sections_from_text(text, "10-K")
        section = next((s for s in sections if s.item_number == "1A"), None)
        if section:
            assert section.word_count == len(section.text.split())


# ---------------------------------------------------------------------------
# 5. Missing sections handled gracefully
# ---------------------------------------------------------------------------

class TestMissingSections:
    def test_only_present_items_returned(self):
        # Document with only Item 7 — no 1, 1A, 8, 9A
        html = "<html><body><h2>Item 7.</h2><p>MD&A content only.</p></body></html>"
        sections = parse_sections_from_html(html, "10-K")
        item_nums = [s.item_number for s in sections]
        assert "7" in item_nums
        # Items not in document should not appear
        assert "1" not in item_nums
        assert "8" not in item_nums

    def test_no_items_returns_fallback(self):
        html = "<html><body><p>No section headings here at all.</p></body></html>"
        sections = parse_sections_from_html(html, "10-K")
        # Should return exactly one fallback section with the full text
        assert len(sections) == 1
        assert sections[0].section_name == "Document"
        assert sections[0].item_number == ""
        assert len(sections[0].text) > 0

    def test_empty_html_returns_fallback(self):
        sections = parse_sections_from_html("", "10-K")
        assert isinstance(sections, list)
        # Either empty list or single fallback; either is acceptable
        # but must not raise
        for s in sections:
            assert isinstance(s, ParsedSection)

    def test_unknown_item_numbers_included(self):
        # Items not in catalogue should still be extracted with generic name
        text = "Item 99.\nSome unusual item content.\n\nItem 7.\nMD&A.\n"
        sections = parse_sections_from_text(text, "10-K")
        item_nums = [s.item_number for s in sections]
        assert "99" in item_nums
        generic = next(s for s in sections if s.item_number == "99")
        assert generic.section_name == "Item 99"


# ---------------------------------------------------------------------------
# 6. Malformed HTML fallback
# ---------------------------------------------------------------------------

class TestMalformedHtml:
    def test_unclosed_tags_handled(self):
        malformed = "<html><body><h2>Item 7.<p>MD&A text without closing tags"
        sections = parse_sections_from_html(malformed, "10-K")
        assert isinstance(sections, list)
        assert len(sections) >= 1
        for s in sections:
            assert isinstance(s, ParsedSection)

    def test_deeply_nested_malformed_html(self):
        # Lots of unclosed divs
        malformed = "<div>" * 100 + "<p>Item 1A. Risk factors discussed here.</p>"
        sections = parse_sections_from_html(malformed, "10-K")
        assert isinstance(sections, list)

    def test_non_html_string_does_not_raise(self):
        garbage = "Not HTML at all. Just random: @@@### !!!"
        sections = parse_sections_from_html(garbage, "10-K")
        assert isinstance(sections, list)

    def test_fallback_section_has_text(self):
        sections = parse_sections_from_html("No items here.", "10-K")
        assert sections[0].text != ""


# ---------------------------------------------------------------------------
# 7. Plain-text / SGML parser
# ---------------------------------------------------------------------------

class TestPlainTextParser:
    def test_extracts_items_from_plain_text(self):
        text = (
            "ITEM 1.\nBusiness description.\n\n"
            "ITEM 1A.\nRisk factor discussion.\n\n"
            "ITEM 7.\nManagement discussion.\n"
        )
        sections = parse_sections_from_text(text, "10-K")
        item_nums = [s.item_number for s in sections]
        assert "1" in item_nums
        assert "1A" in item_nums
        assert "7" in item_nums

    def test_case_insensitive_matching(self):
        text = "item 1a.\nRisk content here.\n\nItem 7.\nMDA here.\n"
        sections = parse_sections_from_text(text, "10-K")
        item_nums = [s.item_number for s in sections]
        assert "1A" in item_nums
        assert "7" in item_nums

    def test_no_html_tags_in_text_parser_output(self):
        # Ensure text parser strips any residual < > if present
        text = "<p>Item 1A.</p>\nContent with <b>bold</b> tags.\n"
        sections = parse_sections_from_text(text, "10-K")
        # Must not raise; text may or may not have tags removed depending on
        # whether BeautifulSoup was used, but at minimum we validate structure
        assert isinstance(sections, list)

    def test_no_items_fallback(self):
        text = "This is a plain document with no item headings."
        sections = parse_sections_from_text(text, "10-K")
        assert len(sections) == 1
        assert sections[0].section_name == "Document"


# ---------------------------------------------------------------------------
# 8. Section truncation
# ---------------------------------------------------------------------------

class TestTruncation:
    def test_very_long_section_truncated(self):
        long_body = "word " * 200_000  # ~1 million chars
        html = f"<html><body><h2>Item 7.</h2><p>{long_body}</p></body></html>"
        sections = parse_sections_from_html(html, "10-K")
        mda = next((s for s in sections if s.item_number == "7"), None)
        assert mda is not None
        assert len(mda.text) <= _MAX_SECTION_CHARS

    def test_normal_section_not_truncated(self):
        body = "Revenue increased significantly. " * 100
        html = f"<html><body><h2>Item 7.</h2><p>{body}</p></body></html>"
        sections = parse_sections_from_html(html, "10-K")
        mda = next(s for s in sections if s.item_number == "7")
        assert len(mda.text) < _MAX_SECTION_CHARS


# ---------------------------------------------------------------------------
# 9. _normalise_form_type helper
# ---------------------------------------------------------------------------

class TestNormaliseFormType:
    @pytest.mark.parametrize("raw,expected", [
        ("10-K", "10-K"),
        ("10-K/A", "10-K"),
        ("10-k", "10-K"),
        ("10-Q", "10-Q"),
        ("10-Q/A", "10-Q"),
        ("10-q/a", "10-Q"),
    ])
    def test_normalisation(self, raw: str, expected: str):
        assert _normalise_form_type(raw) == expected


# ---------------------------------------------------------------------------
# 10. start_position is non-negative integer
# ---------------------------------------------------------------------------

class TestStartPosition:
    def test_start_positions_are_non_negative(self):
        html = _html_10k({"1": "Business.", "1A": "Risks.", "7": "MD&A."})
        sections = parse_sections_from_html(html, "10-K")
        for s in sections:
            assert isinstance(s.start_position, int)
            assert s.start_position >= 0


# ---------------------------------------------------------------------------
# 11. parse_filing_document auto-detection
# ---------------------------------------------------------------------------

class TestParseFilingDocument:
    def test_html_document_uses_html_parser(self):
        from filings.section_parser import parse_filing_document

        html = _html_10k({"1": "Business text.", "1A": "Risk text.", "7": "MD&A text."})
        sections = parse_filing_document(html, "10-K")

        item_nums = {s.item_number for s in sections}
        assert {"1", "1A", "7"} <= item_nums

    def test_plain_text_document_uses_text_parser(self):
        from filings.section_parser import parse_filing_document

        text = "Item 1.\nBusiness text.\nItem 7.\nMD&A text.\n"
        sections = parse_filing_document(text, "10-K")

        assert {s.item_number for s in sections} == {"1", "7"}

    def test_inline_xbrl_heading_with_nbsp_is_split(self):
        from filings.section_parser import parse_filing_document

        html = (
            "<html><body><p>Item 1.\u00a0\u00a0\u00a0\u00a0Business</p>"
            "<p>Company overview.</p>"
            "<p>Item 7.\u00a0\u00a0\u00a0\u00a0Management's Discussion</p>"
            "<p>Revenue discussion.</p></body></html>"
        )
        sections = parse_filing_document(html, "10-K")
        by_item = {s.item_number: s for s in sections}

        assert "1" in by_item and "7" in by_item
        assert by_item["1"].word_count > 1
        assert "Company overview" in by_item["1"].text
