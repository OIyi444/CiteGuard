"""Compare eligible journal references with Crossref metadata outside Schema 1.0. / 独立核对符合条件的期刊文献，不更改 Schema 1.0。

Requests use parsed bibliographic fields; results retain reference IDs,
SourceSpans and API failure states. / 请求只使用已解析字段；结果保留 ID、原文位置与 API 失败状态。
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from enum import Enum
import re
import time
import unicodedata
from urllib.parse import quote

import requests

from .parsing.enums import FieldStatus, SegmentationStatus, SourceType, SourceTypeStatus
from .parsing.locations import SourceSpan
from .parsing.models import ParsedField, ParsingResult, ReferenceEntry
from .parsing.validation import validate_parsing_result


_BASE_URL = "https://api.crossref.org/works"
_TIMEOUT = (3.05, 8.0)  # Separate connection and read limits.
_ATTEMPTS = 3
_MAX_SYNC_WAIT = 3.0
_DOI = re.compile(r"10\.\d{4,9}/\S+", re.I)
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_RATE_INTERVAL = re.compile(r"(\d+(?:\.\d+)?)s", re.I)


class VerificationStatus(str, Enum):
    CONSISTENT = "CONSISTENT"
    POSSIBLE_MISMATCH = "POSSIBLE_MISMATCH"
    AMBIGUOUS = "AMBIGUOUS"
    NOT_FOUND = "NOT_FOUND"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    INELIGIBLE = "INELIGIBLE"
    API_UNAVAILABLE = "API_UNAVAILABLE"


class VerificationPath(str, Enum):
    NONE = "NONE"
    DOI = "DOI"
    SEARCH = "SEARCH"


class ComparisonStatus(str, Enum):
    MATCH = "MATCH"
    DIFFERENT = "DIFFERENT"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class FieldComparison:
    """Compare a local field to Crossref with local source evidence. / 比较本地字段与 Crossref 值，并保留原文证据。"""

    field: str
    local_value: str
    crossref_value: str | None
    status: ComparisonStatus
    source_spans: tuple[SourceSpan, ...]


@dataclass(frozen=True)
class ReferenceVerification:
    """Store one reference comparison or the reason it was skipped. / 保存一条文献的比对结果或跳过原因。"""

    reference_id: str
    status: VerificationStatus
    path: VerificationPath
    attempted: bool
    candidate_dois: tuple[str, ...]
    comparisons: tuple[FieldComparison, ...]
    source_spans: tuple[SourceSpan, ...]
    reason: str
    http_status: int | None = None


@dataclass(frozen=True)
class CrossrefVerificationResult:
    """Keep verification output separate from parsing and matching. / 将核对结果与解析、匹配结果分开。"""

    document_id: str
    references: tuple[ReferenceVerification, ...]


class _RequestBudgetExceeded(Exception):
    """Signal an explicitly configured HTTP budget was exhausted. / 表示本轮明确设置的 HTTP 请求预算已用完。"""


def _present(field: ParsedField | None) -> str | None:
    return field.value if field and field.field_status is FieldStatus.PRESENT and field.value else None


def _normalised(value: str) -> str:
    value = unicodedata.normalize("NFKC", re.sub(r"<[^>]*>", "", value)).casefold()
    return " ".join(re.findall(r"[^\W_]+", value, re.UNICODE))


def _doi(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", value.strip(), flags=re.I)
    cleaned = cleaned.rstrip(".,; ")
    return cleaned.casefold() if len(cleaned) <= 512 and _DOI.fullmatch(cleaned) else None


def _first(value):
    return value[0] if isinstance(value, list) and value and isinstance(value[0], str) else None


def _family(field: str) -> str:
    """Compare a personal surname or organisation name without punctuation. / 比较个人姓氏或无标点的机构名称。"""
    if "," in field:
        return _normalised(field.split(",", 1)[0])
    if not re.search(r"\b\w\.", field):
        return _normalised(field)
    words = field.split()
    return _normalised(words[-1]) if words else ""


def _remote_family(record: dict) -> str | None:
    authors = record.get("author")
    if not isinstance(authors, list) or not authors or not isinstance(authors[0], dict):
        return None
    value = authors[0].get("family") or authors[0].get("name")
    return _normalised(value) if isinstance(value, str) and value.strip() else None


def _remote_years(record: dict) -> tuple[str, ...]:
    years = []
    for name in ("published", "published-print", "published-online", "issued"):
        date = record.get(name)
        parts = date.get("date-parts") if isinstance(date, dict) else None
        if isinstance(parts, list):
            for part in parts:
                if isinstance(part, list) and part and type(part[0]) is int and 1000 <= part[0] <= 9999:
                    year = str(part[0])
                    if year not in years:
                        years.append(year)
    return tuple(years)


def _journal_matches(local: str, remote: str) -> bool:
    if _normalised(local) == _normalised(remote):
        return True
    # IEEE journal abbreviations contain periods; compare aligned word prefixes, not arbitrary fuzzy text. / IEEE 期刊缩写常含句点；比较对应词前缀，避免任意模糊匹配。
    if "." not in local:
        return False
    words = lambda value: [word for word in _normalised(value).split() if word not in {"of", "on", "the"}]
    left, right = words(local), words(remote)
    return bool(left) and len(left) == len(right) and all(
        first == second or len(first) >= 3 and second.startswith(first)
        for first, second in zip(left, right, strict=True))


def _compare(entry: ReferenceEntry, record: dict) -> tuple[FieldComparison, ...]:
    parsed = entry.parsed_reference
    assert parsed is not None
    comparisons = []

    def add(name, field, remote, *, matched=None):
        local = _present(field) if isinstance(field, ParsedField) else field
        if not local:
            return
        value = remote if isinstance(remote, str) and remote.strip() else None
        if value is None:
            status = ComparisonStatus.UNAVAILABLE
        else:
            same = matched(local, value) if matched else _normalised(local) == _normalised(value)
            status = ComparisonStatus.MATCH if same else ComparisonStatus.DIFFERENT
        spans = field.source_spans if isinstance(field, ParsedField) else entry.source_spans
        comparisons.append(FieldComparison(name, local, value, status, spans))

    add("source_type", "journal-article", record.get("type"))
    add("doi", parsed.doi, record.get("DOI"), matched=lambda a, b: _doi(a) == _doi(b))
    add("title", parsed.work_title, _first(record.get("title")))
    if parsed.authors:
        first = parsed.authors[0]
        add("authors", first, _remote_family(record),
            matched=lambda a, b: _family(a) == _normalised(b))
    years = _remote_years(record)
    add("publication_year", parsed.publication_year, ", ".join(years) if years else None,
        matched=lambda a, b: a in b.split(", "))
    add("journal_title", parsed.journal_title, _first(record.get("container-title")),
        matched=_journal_matches)
    for name, local, remote in (
        ("volume", parsed.volume, record.get("volume")),
        ("issue", parsed.issue, record.get("issue")),
        ("page_range", parsed.page_range, record.get("page")),
        ("article_number", parsed.article_number, record.get("article-number")),
    ):
        add(name, local, remote)
    return tuple(comparisons)


def _status(comparisons: tuple[FieldComparison, ...], path: VerificationPath) -> VerificationStatus:
    by_name = {item.field: item.status for item in comparisons}
    if any(item.status is ComparisonStatus.DIFFERENT for item in comparisons):
        return VerificationStatus.POSSIBLE_MISMATCH
    required = ("title", "authors", "publication_year", "journal_title")
    matches = sum(by_name.get(name) is ComparisonStatus.MATCH for name in required)
    if (by_name.get("source_type") is ComparisonStatus.MATCH
            and matches == len(required)
            and (path is not VerificationPath.DOI or by_name.get("doi") is ComparisonStatus.MATCH)):
        return VerificationStatus.CONSISTENT
    return VerificationStatus.INSUFFICIENT_EVIDENCE


def _retry_after_seconds(value):
    """Convert valid Retry-After seconds or HTTP dates to delay; invalid values return None. / 将有效秒数或 HTTP 日期转成等待时间；无效值返回 None。"""
    if not isinstance(value, str):
        return None
    value = value.strip()
    if value.isascii() and value.isdigit():
        try:
            return int(value)
        except ValueError:
            # Very long Retry-After seconds exceed the synchronous wait budget too. / 极长的 Retry-After 秒数也超出同步等待预算。
            return _MAX_SYNC_WAIT + 1
    try:
        date = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if date.tzinfo is None:
        return None
    return max(0.0, (date - datetime.now(timezone.utc)).total_seconds())


def _request(url, params, headers, http_get, sleep):
    """Retry within the synchronous wait budget; otherwise return API_UNAVAILABLE. / 仅在同步等待预算内重试，否则返回 API_UNAVAILABLE。"""
    backoff = 1.0 if "query.bibliographic" in params else 0.25
    waited = 0.0
    for attempt in range(_ATTEMPTS):
        try:
            response = http_get(url, params=params, headers=headers, timeout=_TIMEOUT)
        except requests.RequestException:
            if attempt + 1 == _ATTEMPTS:
                return None, "unavailable", None
            delay = min(backoff * (2 ** attempt), 2.0)
            if waited + delay > _MAX_SYNC_WAIT:
                return None, "unavailable", None
            sleep(delay)
            waited += delay
            continue
        status = response.status_code
        if status == 404:
            return None, "not_found", status
        if status == 429 or 500 <= status <= 599:
            if attempt + 1 == _ATTEMPTS:
                return None, "unavailable", status
            retry_after = _retry_after_seconds(response.headers.get("Retry-After"))
            fallback = min(backoff * (2 ** attempt), 2.0)
            delay = max(retry_after, fallback) if retry_after is not None else fallback
            if waited + delay > _MAX_SYNC_WAIT:
                return None, "unavailable", status
            sleep(delay)
            waited += delay
            continue
        if status != 200:
            return None, "unavailable", status
        try:
            payload = response.json()
        except ValueError:
            return None, "invalid_response", status
        if not isinstance(payload, dict) or payload.get("status") != "ok" or not isinstance(payload.get("message"), dict):
            return None, "invalid_response", status
        return payload["message"], "ok", status
    raise AssertionError("bounded request loop did not return")


def verify_references(result: ParsingResult, *, contact_email: str | None = None,
                      http_get=None, sleep=None,
                      max_api_requests: int | None = None) -> CrossrefVerificationResult:
    """Verify source-backed journal entries by DOI first, then a limited search. / 仅核对有充分证据的期刊条目，优先 DOI，否则有限搜索。

    The caller explicitly starts network verification. Injected HTTP and sleep
    callables make tests deterministic; no original document text is sent.
    """
    validate_parsing_result(result)
    if max_api_requests is not None and (type(max_api_requests) is not int or max_api_requests < 0):
        raise ValueError("max_api_requests must be a nonnegative integer")
    http_get = http_get or requests.get
    sleep = sleep or time.sleep
    api_requests = 0
    budget_exhausted = False
    pacing = {VerificationPath.DOI: 0.2, VerificationPath.SEARCH: 1.0}

    def bounded_get(*args, **kwargs):
        nonlocal api_requests
        if max_api_requests is not None and api_requests >= max_api_requests:
            raise _RequestBudgetExceeded
        api_requests += 1
        response = http_get(*args, **kwargs)
        # Respect a slower Crossref response rate and keep requests serial within this run. / 响应要求更慢时遵守该速率，同一轮请求保持串行。
        limit = response.headers.get("x-rate-limit-limit")
        interval = response.headers.get("x-rate-limit-interval")
        matched = _RATE_INTERVAL.fullmatch(str(interval).strip())
        if matched and str(limit).strip().isdigit() and int(limit) > 0:
            pacing[path] = max(pacing[path], float(matched.group(1)) / int(limit))
        return response
    email = contact_email if contact_email and _EMAIL.fullmatch(contact_email) else None
    headers = {"User-Agent": "CiteGuardFYP/Step6" + (f" (mailto:{email})" if email else "")}
    cache = {}
    rate_limited = False
    searches_started = 0
    dois_started = 0
    outcomes = []

    for entry in result.reference_entries:
        parsed = entry.parsed_reference

        def outcome(status, path=VerificationPath.NONE, attempted=False, dois=(),
                    comparisons=(), reason="", http_status=None):
            outcomes.append(ReferenceVerification(
                entry.reference_id, status, path, attempted, tuple(dois),
                tuple(comparisons), entry.source_spans, reason, http_status))

        if entry.segmentation_status is not SegmentationStatus.CONFIDENT:
            outcome(VerificationStatus.INSUFFICIENT_EVIDENCE, reason="uncertain_reference_boundary")
            continue
        if (parsed is None or parsed.source_type is SourceType.UNRESOLVED
                or parsed.source_type_status is SourceTypeStatus.UNRESOLVED):
            outcome(VerificationStatus.INSUFFICIENT_EVIDENCE,
                    reason="reference_source_type_unresolved")
            continue
        if parsed.source_type is not SourceType.JOURNAL_ARTICLE:
            outcome(VerificationStatus.INELIGIBLE, reason="not_a_supported_journal_article")
            continue
        if parsed.source_type_status is not SourceTypeStatus.SUPPORTED:
            outcome(VerificationStatus.INSUFFICIENT_EVIDENCE,
                    reason="journal_source_type_uncertain")
            continue
        doi = _doi(_present(parsed.doi))
        if doi:
            path = VerificationPath.DOI
            key = ("doi", doi)
            url = f"{_BASE_URL}/{quote(doi, safe='')}"
            params = {"mailto": email} if email else {}
        else:
            path = VerificationPath.SEARCH
            title = _present(parsed.work_title)
            journal = _present(parsed.journal_title)
            year = _present(parsed.publication_year)
            author = _present(parsed.authors[0]) if parsed.authors else None
            if not all((title, journal, year, author)):
                outcome(VerificationStatus.INSUFFICIENT_EVIDENCE,
                        reason="search_requires_title_author_year_and_journal")
                continue
            query = " ".join((title[:200], author[:80], year, journal[:120]))
            key = ("search", query)
            url = _BASE_URL
            params = {"query.bibliographic": query, "rows": 3}
            if email:
                params["mailto"] = email

        # A terminal 429 stops new requests during this verification run. / 同一轮收到终止性的 429 后不再发送新请求。
        if key not in cache and rate_limited:
            outcome(VerificationStatus.API_UNAVAILABLE, path, False,
                    reason="crossref_rate_limited", http_status=429)
            continue
        if key not in cache and (budget_exhausted or
                                 max_api_requests is not None and api_requests >= max_api_requests):
            budget_exhausted = True
            outcome(VerificationStatus.API_UNAVAILABLE, path, False,
                    reason="crossref_request_budget_exhausted")
            continue
        if key not in cache:
            if path is VerificationPath.SEARCH:
                # Space search requests by at least one second to reduce public API rate-limit pressure. / Search 请求至少间隔一秒，降低触发限速的风险。
                if searches_started:
                    sleep(pacing[path])
                searches_started += 1
            elif path is VerificationPath.DOI:
                if dois_started:
                    sleep(pacing[path])
                dois_started += 1
            try:
                cache[key] = _request(url, params, headers, bounded_get, sleep)
            except _RequestBudgetExceeded:
                budget_exhausted = True
                outcome(VerificationStatus.API_UNAVAILABLE, path, True,
                        reason="crossref_request_budget_exhausted")
                continue
        message, code, http_status = cache[key]
        if code == "unavailable" and http_status == 429:
            rate_limited = True
        if code == "not_found":
            outcome(VerificationStatus.NOT_FOUND, path, True,
                    reason="crossref_record_not_found", http_status=http_status)
            continue
        if code != "ok":
            outcome(VerificationStatus.API_UNAVAILABLE, path, True,
                    reason="crossref_" + code, http_status=http_status)
            continue

        if path is VerificationPath.DOI:
            record = message
            comparisons = _compare(entry, record)
            record_doi = _doi(record.get("DOI") if isinstance(record.get("DOI"), str) else None)
            status = _status(comparisons, path)
            outcome(status, path, True, (record_doi,) if record_doi else (), comparisons,
                    "doi_record_compared" if status is not VerificationStatus.INSUFFICIENT_EVIDENCE
                    else "doi_record_lacks_comparable_metadata", http_status)
            continue

        items = message.get("items")
        if not isinstance(items, list):
            outcome(VerificationStatus.API_UNAVAILABLE, path, True,
                    reason="crossref_invalid_response", http_status=http_status)
            continue
        if not items:
            outcome(VerificationStatus.NOT_FOUND, path, True,
                    reason="crossref_search_returned_no_records", http_status=http_status)
            continue
        plausible = []
        incomplete_candidates = False
        incomplete_dois = []
        seen_dois = set()
        for record in items:
            if not isinstance(record, dict):
                incomplete_candidates = True
                continue
            record_doi = _doi(record.get("DOI") if isinstance(record.get("DOI"), str) else None)
            if not record_doi:
                incomplete_candidates = True
                continue
            if record_doi in seen_dois:
                continue
            comparisons = _compare(entry, record)
            by_name = {item.field: item.status for item in comparisons}
            if any(by_name.get(name) is ComparisonStatus.UNAVAILABLE for name in
                   ("source_type", "title", "authors", "publication_year", "journal_title")):
                incomplete_candidates = True
                incomplete_dois.append(record_doi)
            # A candidate needs title, journal and author/year evidence; API rank alone is insufficient. / 候选需要标题、期刊及作者或年份证据，API 排名不能单独证明身份。
            if (by_name.get("source_type") is ComparisonStatus.MATCH
                    and by_name.get("title") is ComparisonStatus.MATCH
                    and by_name.get("journal_title") is ComparisonStatus.MATCH
                    and (by_name.get("authors") is ComparisonStatus.MATCH
                         or by_name.get("publication_year") is ComparisonStatus.MATCH)):
                plausible.append((record, comparisons))
                seen_dois.add(record_doi)
        if len(plausible) > 1:
            outcome(VerificationStatus.AMBIGUOUS, path, True,
                    tuple(_doi(record["DOI"]) for record, _ in plausible),
                    reason="multiple_plausible_crossref_records", http_status=http_status)
        elif len(plausible) == 1:
            record, comparisons = plausible[0]
            status = _status(comparisons, path)
            outcome(status, path, True, (_doi(record["DOI"]),), comparisons,
                    "search_candidate_compared", http_status=http_status)
        elif incomplete_candidates:
            outcome(VerificationStatus.INSUFFICIENT_EVIDENCE, path, True,
                    tuple(dict.fromkeys(incomplete_dois)),
                    reason="search_records_lack_identifying_metadata", http_status=http_status)
        else:
            outcome(VerificationStatus.NOT_FOUND, path, True,
                    reason="no_supported_search_candidate", http_status=http_status)

    return CrossrefVerificationResult(result.document.document_id, tuple(outcomes))
