"""Parse APA/IEEE ReferenceEntry metadata without inventing missing fields. / 解析 APA/IEEE 文献资料，不臆造缺失字段。

Every PRESENT ParsedField maps to source TextBlocks; uncertain source type or
fields remain partial/unresolved. / 每个 PRESENT 字段都对应原文；类型或字段不确定时保留相应状态。
"""

from dataclasses import replace
import re

from .enums import (CitationStyle, DiagnosticSeverity, FieldStatus,
                    ReferenceParseStatus, SourceType, SourceTypeStatus)
from .locations import SourceSpan
from .models import Diagnostic, ParsedField, ParsedReference, ParsingResult, ReferenceEntry
from .reference_entry_segmenter import validate_step3_result


_APA_DATE = re.compile(
    r"\((?P<date>(?P<year>[12]\d{3}|n\.d\.)(?P<suffix>[a-z]|-[a-z])?"
    r"(?:,\s*(?:January|February|March|April|May|June|July|August|September|"
    r"October|November|December)\s+\d{1,2})?)\)", re.I)
_APA_INDIVIDUAL = re.compile(r"(?P<surname>[^,]+),\s*(?P<initials>(?:[^\W\d_]\.\s*)+)", re.UNICODE)
_DOI = re.compile(r"(?:https?://(?:dx\.)?doi\.org/|doi:\s*)(?P<doi>10\.\d{4,9}/[^\s]+)", re.I)
_URL = re.compile(r"https?://[^\s]+", re.I)
_APA_JOURNAL = re.compile(
    r"(?P<journal>[^.]+?),\s*(?P<volume>\d+)(?:\((?P<issue>[^)]+)\))?"
    r"(?:,\s*(?P<locator>Article\s+\w+|\d+[\w\-–—�]*\d+))?", re.I)
_IEEE_TITLE = re.compile(r"[\"“](?P<title>[^\"”]+)[\"”]")
_IEEE_JOURNAL = re.compile(r"\s*,?\s*(?P<journal>[^,]+?),\s*vol\.\s*(?P<volume>\d+)"
                           r"(?:,\s*no\.\s*(?P<issue>\d+))?", re.I)
_IEEE_PAGES = re.compile(r"\bpp?\.\s*(?P<pages>\d+[\w\-–—�]*\d+)", re.I)
_IEEE_ARTICLE = re.compile(r"\b(?:art\.?\s*no\.?|article)\s*(?P<number>\w+)", re.I)
_IEEE_NUMBERED_FIELD = re.compile(r"\b(?:vol|no)\.\s*(?P<number>\d+)", re.I)
_IEEE_ACCESS = re.compile(r"\b(?:Accessed|Retrieved)\b", re.I)
_YEAR = re.compile(r"(?<![\d/])(?:19|20)\d{2}(?!\d)")
_ORG_ENDING = re.compile(r"\b(?:Organization|Organisation|University|Institute|Association|"
                         r"Foundation|Agency|Ministry|Department|Committee|Nations|Press)\b", re.I)


def _ieee_journal_supported(text: str) -> bool:
    if re.search(r"\b(?:Proceedings|Conference|Workshop|Symposium|Proc\.|Conf\.)", text, re.I):
        return False
    if (re.search(r"\.\s+\S", text)
            and not re.search(r"\b(?:IEEE|ACM|Journal)\b|\b(?:Trans|J|Int|Rev|Sci|Technol|Eng)\.",
                              text, re.I)):
        return False
    for match in re.finditer(r"(?P<word>[A-Za-z]+)\.\s+", text):
        word = match.group("word")
        if not word[0].isupper() or len(word) > 6:
            return False
    return True


class _SourceMap:
    """Map reconstructed entry text to original TextBlocks and raw offsets. / 将重建的条目文字映射回原 TextBlock 与 offset。"""

    def __init__(self, entry: ReferenceEntry, blocks: dict):
        self.raw = entry.raw_text
        self.parts = []
        cursor = 0
        for span in entry.source_spans:
            chunk = blocks[span.block_id].raw_text[span.start_offset:span.end_offset]
            self.parts.append((cursor, cursor + len(chunk), span))
            cursor += len(chunk) + 1
        expected = " ".join(blocks[span.block_id].raw_text[span.start_offset:span.end_offset]
                            for span in entry.source_spans)
        if expected != self.raw:
            raise ValueError("ReferenceEntry text cannot be mapped exactly to source blocks")

    def field(self, start: int, end: int, *, value: str | None = None) -> ParsedField | None:
        """Create a PRESENT ParsedField only with a supporting SourceSpan. / 仅字段有来源证据时建立 PRESENT ParsedField。"""

        if start >= end or not self.raw[start:end].strip():
            return None
        spans = tuple(SourceSpan(span.block_id, span.start_offset + max(start, left) - left,
                                 span.start_offset + min(end, right) - left)
                      for left, right, span in self.parts if max(start, left) < min(end, right))
        if not spans:
            return None
        raw = self.raw[start:end]
        return ParsedField(value if value is not None else " ".join(raw.split()), raw,
                           FieldStatus.PRESENT, spans, "source_text_pattern")


def _trimmed(source: _SourceMap, start: int, end: int, chars: str = " \t\r\n") -> ParsedField | None:
    while start < end and source.raw[start] in chars:
        start += 1
    while end > start and source.raw[end - 1] in chars:
        end -= 1
    return source.field(start, end)


def _doi_and_url(source: _SourceMap):
    raw = source.raw
    doi_match = _DOI.search(raw)
    doi = None
    if doi_match:
        end = doi_match.end("doi")
        # PDF may split a DOI after a hyphen; preserve raw text and both SourceSpans. / PDF 可在 DOI 连字符处换 block；保留原文和两段来源。
        # Rebuild the lookup DOI only when a numeric suffix follows immediately. / 仅数字后缀紧接时才重建查询用 DOI。
        wrapped_tail = (re.match(r"\s+(?P<tail>\d[\w./-]+)", raw[end:])
                        if raw[end - 1] == "-" else None)
        if wrapped_tail:
            end += wrapped_tail.end()
        while end > doi_match.start("doi") and raw[end - 1] in ".,;":
            end -= 1
        doi = source.field(doi_match.start("doi"), end,
                           value="".join(raw[doi_match.start("doi"):end].split())
                           if wrapped_tail else None)
    url_match = _URL.search(raw)
    url = None
    if url_match:
        end = url_match.end()
        while end > url_match.start() and raw[end - 1] in ".,;":
            end -= 1
        url = source.field(url_match.start(), end)
    return doi, url


def _apa_authors(source: _SourceMap, end: int):
    """Parse personal or organisation authors without inventing one for title-first entries. / 解析个人或机构作者，不为标题先行条目臆造作者。"""

    prefix = source.raw[:end].rstrip()
    if not prefix:
        return (), None
    found = list(_APA_INDIVIDUAL.finditer(prefix))
    if found:
        authors = []
        cursor = 0
        for match in found:
            gap = prefix[cursor:match.start()]
            if gap.strip(" ,&"):
                return (), None
            start = match.start()
            while start < match.end() and prefix[start] in " ,&":
                start += 1
            author = _trimmed(source, start, match.end(), " \t\r\n,")
            if author:
                authors.append(author)
            cursor = match.end()
        if not prefix[cursor:].strip(" ,&"):
            return tuple(authors), None
    candidate = prefix.rstrip(".").strip()
    if not candidate:
        return (), None
    # A sentence-like opening may be a title-first entry, not an organisation author. / 句子式开头可能是标题先行条目，不能凭首词臆造机构作者。
    words = candidate.split()
    organisation = (len(words) == 1 and candidate[0].isupper()
                    or bool(_ORG_ENDING.search(candidate))
                    or len(words) > 1 and all(word[0].isupper() for word in words))
    if organisation:
        author = source.field(prefix.index(candidate), prefix.index(candidate) + len(candidate))
        return (author,) if author else (), None
    title = source.field(prefix.index(candidate), prefix.index(candidate) + len(candidate))
    return (), title


def _apa(source: _SourceMap):
    """Read APA author, date, title and source fields from one segmented entry. / 从一条已分段文献读取 APA 作者、日期、标题与来源。"""

    raw = source.raw
    date = _APA_DATE.search(raw)
    authors = ()
    title = year = suffix = publication_date = journal = volume = issue = pages = article = None
    if date:
        authors, title_first = _apa_authors(source, date.start())
        publication_date = source.field(date.start("date"), date.end("date"))
        if date.group("year").lower() == "n.d.":
            year = ParsedField(None, None, FieldStatus.ABSENT)
        else:
            year = source.field(date.start("year"), date.end("year"))
        if date.group("suffix"):
            suffix_start = date.start("suffix") + (1 if date.group("suffix").startswith("-") else 0)
            suffix = source.field(suffix_start, date.end("suffix"))
        title = title_first
        after = date.end()
        while after < len(raw) and raw[after] in ". \t\r\n":
            after += 1
        container_start = None
        if title is None and after < len(raw):
            boundary = None
            for candidate in re.finditer(r"[.!?](?=\s|$)", raw[after:]):
                prefix = raw[after:after + candidate.end()]
                following = raw[after + candidate.end():].lstrip()
                if (re.search(r"(?:\b[A-Za-z]{1,3}\.){2,}$", prefix)
                        and not _APA_JOURNAL.match(following)):
                    continue
                boundary = candidate
                break
            if boundary:
                end = after + boundary.start()
                title = _trimmed(source, after, end)
                container_start = after + boundary.end()
            else:
                title = _trimmed(source, after, len(raw), " \t\r\n.")
        elif title is not None:
            container_start = after
        if container_start is not None:
            rest = raw[container_start:]
            match = _APA_JOURNAL.search(rest)
            if (match and not rest[:match.start()].strip(" .")
                    and not re.match(r"\s*Retrieved\b", rest, re.I)
                    and not re.search(r"\b(?:Proceedings|Conference|Workshop)\b",
                                      match.group("journal"), re.I)
                    and not _YEAR.fullmatch(match.group("volume"))):
                offset = container_start
                journal = _trimmed(source, offset + match.start("journal"), offset + match.end("journal"))
                volume = source.field(offset + match.start("volume"), offset + match.end("volume"))
                if match.group("issue"):
                    issue = source.field(offset + match.start("issue"), offset + match.end("issue"))
                if match.group("locator"):
                    start = offset + match.start("locator")
                    end = offset + match.end("locator")
                    if match.group("locator").lower().startswith("article"):
                        number = re.search(r"\w+$", raw[start:end])
                        article = source.field(start + number.start(), start + number.end())
                    else:
                        pages = source.field(start, end)
    return authors, publication_date, year, suffix, title, journal, volume, issue, pages, article


def _ieee(source: _SourceMap):
    """Read IEEE quoted titles and journal fields from original entry text. / 从条目原文读取 IEEE 引号标题与期刊字段。"""

    raw = source.raw
    label = re.match(r"\[\d+\]\s*", raw)
    body_start = label.end() if label else 0
    quoted = _IEEE_TITLE.search(raw, body_start)
    authors = ()
    title = journal = volume = issue = pages = article = year = None
    if quoted:
        prefix = raw[body_start:quoted.start()].rstrip(" ,")
        if prefix and (re.search(r"\b[^\W\d_]\.", prefix) or re.search(r"\bet al\.", prefix, re.I)):
            for item in re.finditer(r"[^,]+", prefix):
                part = prefix[item.start():item.end()]
                for split in re.finditer(r"[^,]+?(?=\s+and\s+|$)", part):
                    start = body_start + item.start() + split.start()
                    end = body_start + item.start() + split.end()
                    while start < end and raw[start].isspace():
                        start += 1
                    if raw[start:end].startswith("and "):
                        start += 4
                    field = _trimmed(source, start, end, " \t\r\n,")
                    if field:
                        authors += (field,)
        title = _trimmed(source, quoted.start("title"), quoted.end("title"), " \t\r\n,")
        rest_start = quoted.end()
        match = _IEEE_JOURNAL.match(raw[rest_start:])
        if match and _ieee_journal_supported(match.group("journal")):
            offset = rest_start
            journal = _trimmed(source, offset + match.start("journal"), offset + match.end("journal"))
            volume = source.field(offset + match.start("volume"), offset + match.end("volume"))
            if match.group("issue"):
                issue = source.field(offset + match.start("issue"), offset + match.end("issue"))
    doi_match = _DOI.search(raw)
    url_match = _URL.search(raw)
    access_match = _IEEE_ACCESS.search(raw, quoted.end() if quoted else body_start)
    # Exclude access dates, URLs and DOIs from publication-year search. / 查找发表年份时排除访问日期、URL 与 DOI。
    year_limit = min((match.start() for match in (doi_match, url_match, access_match) if match),
                     default=len(raw))
    page_match = _IEEE_PAGES.search(raw, body_start, year_limit)
    if page_match:
        pages = source.field(page_match.start("pages"), page_match.end("pages"))
    article_match = _IEEE_ARTICLE.search(raw, body_start, year_limit)
    if article_match:
        article = source.field(article_match.start("number"), article_match.end("number"))
    excluded = [(match.start("number"), match.end("number"))
                for match in _IEEE_NUMBERED_FIELD.finditer(raw, body_start, year_limit)]
    excluded.extend((match.start(group), match.end(group)) for match, group in
                    ((page_match, "pages"), (article_match, "number")) if match)
    years = [match for match in _YEAR.finditer(raw, quoted.end() if quoted else body_start,
                                               year_limit)
             if not any(start <= match.start() and match.end() <= end
                        for start, end in excluded)
             and re.match(r"\s*(?:[.,;)]|$)", raw[match.end():year_limit])]
    if len(years) == 1:
        year = source.field(years[0].start(), years[0].end())
    return authors, None, year, None, title, journal, volume, issue, pages, article


def _parse_entry(entry: ReferenceEntry, blocks: dict):
    source = _SourceMap(entry, blocks)
    fields = _apa(source) if entry.citation_style is CitationStyle.APA7 else _ieee(source)
    authors, date, year, suffix, title, journal, volume, issue, pages, article = fields
    doi, url = _doi_and_url(source)
    # NeurIPS proceedings also use volume numbers, which alone do not prove journal type. / NeurIPS 会议论文集也有卷号，不能仅凭卷号判为期刊。
    conference_series = bool(journal and re.search(
        r"\b(?:NeurIPS|NIPS)\b|Advances in Neural Information Processing Systems",
        journal.value, re.I))
    if conference_series:
        source_type, type_status = SourceType.CONFERENCE_PAPER, SourceTypeStatus.UNCERTAIN
    elif journal and volume:
        source_type, type_status = SourceType.JOURNAL_ARTICLE, SourceTypeStatus.SUPPORTED
    elif title and re.search(r"\b(?:Proceedings|Conference|Workshop)\b", source.raw, re.I):
        source_type, type_status = SourceType.CONFERENCE_PAPER, SourceTypeStatus.UNCERTAIN
    elif title and url and not doi and "books.google" not in url.value.lower():
        source_type, type_status = SourceType.WEBPAGE, SourceTypeStatus.UNCERTAIN
    elif title and re.search(r"\b(?:Press|Publisher)\b", source.raw):
        source_type, type_status = SourceType.BOOK, SourceTypeStatus.UNCERTAIN
    else:
        source_type, type_status = SourceType.UNRESOLVED, SourceTypeStatus.UNRESOLVED
    core = bool(authors) and bool(title) and bool(year or date)
    if core and source_type is SourceType.JOURNAL_ARTICLE and journal and volume and (pages or article):
        status = ReferenceParseStatus.COMPLETE
    elif core and source_type is SourceType.WEBPAGE and url:
        status = ReferenceParseStatus.COMPLETE
    elif any((authors, date, year, title, journal, doi, url)):
        status = ReferenceParseStatus.PARTIAL
    else:
        status = ReferenceParseStatus.UNRESOLVED
    evidence = {name: "source_text_pattern" for name, field in zip(
        ("publication_date", "publication_year", "year_suffix", "work_title", "journal_title",
         "volume", "issue", "page_range", "article_number", "doi", "url"),
        (date, year, suffix, title, journal, volume, issue, pages, article, doi, url))
        if field is not None and field.field_status is FieldStatus.PRESENT}
    if authors:
        evidence["authors"] = "source_text_pattern"
    parsed = ParsedReference(entry.reference_id, entry.citation_style, entry.reference_number,
                             entry.raw_text, entry.analysis_text, source_type, type_status,
                             authors, date, year, suffix, title, journal, volume, issue,
                             pages, article, doi, url, evidence, status)
    return parsed


def parse_reference_metadata(result: ParsingResult) -> ParsingResult:
    """Attach Schema 1.0 metadata without changing entry boundaries or citations. / 附加 Schema 1.0 资料，不修改条目边界或引用。"""
    validate_step3_result(result)
    blocks = {block.block_id: block for block in result.text_blocks}
    entries = []
    diagnostics = []
    for entry in result.reference_entries:
        parsed = _parse_entry(entry, blocks)
        if parsed.parse_status is ReferenceParseStatus.UNRESOLVED:
            diagnostic_id = f"refmeta{entry.entry_index + 1:04d}"
            diagnostics.append(Diagnostic(diagnostic_id, "reference_metadata_parser",
                                          DiagnosticSeverity.WARNING, "REFERENCE_METADATA_UNRESOLVED",
                                          "Bibliographic metadata could not be identified reliably.",
                                          entry.reference_id))
            parsed = replace(parsed, diagnostic_ids=(diagnostic_id,))
        entries.append(replace(entry, parsed_reference=parsed))
    updated = replace(result, reference_entries=tuple(entries),
                      diagnostics=result.diagnostics + tuple(diagnostics))
    validate_step3_result(updated)
    return updated
