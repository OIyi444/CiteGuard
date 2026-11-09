"""Mocked Crossref verification through the real reference parsing pipeline."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from io import BytesIO

import pymupdf
import pytest
import requests
from docx import Document

from backend.citation_reference_consistency import check_consistency
from backend.citation_reference_matching import match_citations
from backend.crossref_verification import (ComparisonStatus, VerificationPath,
                                              VerificationStatus, verify_references)
from backend.document_processing import process_document
from backend.parsing import (CitationStyle, ReferenceParseStatus, SourceType,
                               SourceTypeStatus, SegmentationStatus)


DOI = "10.1234/first"
REFERENCE = ("Lee, A. (2022). First work. Journal of Tests, 8(2), 12-19. "
             f"https://doi.org/{DOI}")
NO_DOI = "Lee, A. (2022). First work. Journal of Tests, 8(2), 12-19."


def _document(references=(REFERENCE,), *, fmt="docx"):
    lines = ["PRIVATE_UNIQUE_MARKER: prior work (Lee, 2022) supports this.",
             "References", *references]
    if fmt == "docx":
        document = Document()
        for line in lines:
            document.add_paragraph(line)
        stream = BytesIO()
        document.save(stream)
        data = stream.getvalue()
    else:
        document = pymupdf.open()
        page = document.new_page(width=1200, height=800)
        for index, line in enumerate(lines):
            page.insert_text((40, 70 + index * 35), line, fontsize=10)
        data = document.tobytes()
        document.close()
    return process_document(data, f"crossref.{fmt}", CitationStyle.APA7,
                            f"step6-{fmt}")


def _ieee_document(fmt):
    lines = ["Prior work [1] supports this.", "References",
             '[1] A. Lee, "First work," IEEE Trans. Comput., vol. 8, no. 2, '
             'pp. 12-19, 2022. doi: 10.1234/first.']
    if fmt == "docx":
        document = Document()
        for line in lines:
            document.add_paragraph(line)
        stream = BytesIO()
        document.save(stream)
        data = stream.getvalue()
    else:
        document = pymupdf.open()
        page = document.new_page(width=1200, height=800)
        for index, line in enumerate(lines):
            page.insert_text((40, 70 + index * 35), line, fontsize=10)
        data = document.tobytes()
        document.close()
    return process_document(data, f"ieee.{fmt}", CitationStyle.IEEE,
                            f"step6-ieee-{fmt}")


def _record(*, doi=DOI, title="First work", family="Lee", year=2022,
            journal="Journal of Tests", record_type="journal-article"):
    return {"DOI": doi, "type": record_type, "title": [title],
            "author": [{"family": family, "given": "A."}],
            "published": {"date-parts": [[year]]},
            "container-title": [journal]}


class FakeResponse:
    def __init__(self, status=200, message=None, *, invalid_json=False, headers=None):
        self.status_code = status
        self.message = message
        self.invalid_json = invalid_json
        self.headers = headers or {}

    def json(self):
        if self.invalid_json:
            raise ValueError("invalid JSON")
        return {"status": "ok", "message": self.message}


class FakeGet:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, url, *, params, headers, timeout):
        self.calls.append((url, params, headers, timeout))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def _verify(parsed, get, **kwargs):
    delay = kwargs.pop("sleep", lambda seconds: None)
    return verify_references(parsed, contact_email="dev@example.test", http_get=get,
                             sleep=delay, **kwargs)


def _comparison(result, field):
    return next(item for item in result.comparisons if item.field == field)


def test_more_than_six_eligible_journals_are_checked_and_duplicate_doi_is_reused():
    references = tuple(
        f"Lee, A. (2022). Work {index}. Journal of Tests, 8(2), 12-19. "
        f"https://doi.org/10.1234/work{index}"
        for index in range(1, 21))
    parsed = _document(references + (references[0],))
    assert len(parsed.reference_entries) == 21
    replies = [FakeResponse(message=_record(doi=f"10.1234/work{index}",
                                           title=f"Work {index}"))
               for index in range(1, 21)]
    get = FakeGet(*replies)
    output = _verify(parsed, get)
    assert len(get.calls) == 20
    assert len(output.references) == 21
    assert all(item.status is VerificationStatus.CONSISTENT for item in output.references)
    assert output.references[0].candidate_dois == output.references[-1].candidate_dois


def test_crossref_rate_headers_increase_serial_request_spacing():
    references = tuple(
        f"Lee, A. (2022). Work {index}. Journal of Tests, 8(2), 12-19. "
        f"https://doi.org/10.1234/work{index}"
        for index in range(1, 4))
    parsed = _document(references)
    get = FakeGet(*(FakeResponse(message=_record(doi=f"10.1234/work{index}",
                                              title=f"Work {index}"),
                                  headers={"x-rate-limit-limit": "2",
                                           "x-rate-limit-interval": "10s"})
                    for index in range(1, 4)))
    waits = []
    output = _verify(parsed, get, sleep=waits.append)
    assert len(get.calls) == 3
    assert waits == [5.0, 5.0]
    assert all(item.status is VerificationStatus.CONSISTENT for item in output.references)


def test_doi_lookup_compares_metadata_and_preserves_original_evidence():
    parsed = _document()
    get = FakeGet(FakeResponse(message=_record()))
    item = _verify(parsed, get).references[0]
    assert (item.status, item.path, item.attempted, item.candidate_dois) == (
        VerificationStatus.CONSISTENT, VerificationPath.DOI, True, (DOI,))
    assert item.reference_id == parsed.reference_entries[0].reference_id
    assert item.source_spans == parsed.reference_entries[0].source_spans
    assert _comparison(item, "title").status is ComparisonStatus.MATCH
    assert _comparison(item, "doi").status is ComparisonStatus.MATCH
    assert _comparison(item, "title").source_spans == (
        parsed.reference_entries[0].parsed_reference.work_title.source_spans)
    url, params, headers, timeout = get.calls[0]
    assert url.startswith("https://api.crossref.org/works/") and DOI.split("/")[0] in url
    assert params == {"mailto": "dev@example.test"}
    assert "CiteGuard" in headers["User-Agent"]
    assert timeout == (3.05, 8.0)
    assert "PRIVATE_UNIQUE_MARKER" not in str(get.calls)


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_ieee_abbreviated_journal_verifies_through_actual_extraction(fmt):
    parsed = _ieee_document(fmt)
    assert len(parsed.reference_entries) == 1
    assert parsed.reference_entries[0].parsed_reference.journal_title.value == "IEEE Trans. Comput."
    get = FakeGet(FakeResponse(message={**_record(journal="IEEE Transactions on Computers"),
                                       "volume": "8", "issue": "2", "page": "12-19"}))
    item = _verify(parsed, get).references[0]
    assert item.status is VerificationStatus.CONSISTENT
    assert _comparison(item, "journal_title").status is ComparisonStatus.MATCH
    assert item.source_spans == parsed.reference_entries[0].source_spans


def test_organisational_first_author_uses_its_full_name():
    reference = ("World Health Organization. (2024). Global health review. "
                 "Journal of Global Health, 8(2), 12-19. "
                 "https://doi.org/10.1234/health")
    parsed = _document((reference,))
    entry = parsed.reference_entries[0]
    if entry.segmentation_status is SegmentationStatus.AMBIGUOUS:
        skipped_get = FakeGet()
        assert _verify(parsed, skipped_get).references[0].status is VerificationStatus.INSUFFICIENT_EVIDENCE
        assert skipped_get.calls == []
    trusted = replace(parsed, reference_entries=(replace(
        entry, segmentation_status=SegmentationStatus.CONFIDENT),))
    get = FakeGet(FakeResponse(message={**_record(
        doi="10.1234/health", title="Global health review", year=2024,
        journal="Journal of Global Health"),
        "author": [{"name": "World Health Organization"}]}))
    item = _verify(trusted, get).references[0]
    assert item.status is VerificationStatus.CONSISTENT
    assert _comparison(item, "authors").status is ComparisonStatus.MATCH


@pytest.mark.parametrize("field,changed", [
    ("authors", {"family": "Tan"}),
    ("publication_year", {"year": 2023}),
    ("title", {"title": "Different work"}),
])
def test_doi_lookup_reports_supported_possible_field_difference(field, changed):
    get = FakeGet(FakeResponse(message=_record(**changed)))
    item = _verify(_document(), get).references[0]
    assert item.status is VerificationStatus.POSSIBLE_MISMATCH
    assert _comparison(item, field).status is ComparisonStatus.DIFFERENT


def test_doi_not_found_is_not_a_bibliographic_error():
    get = FakeGet(FakeResponse(404))
    item = _verify(_document(), get).references[0]
    assert item.status is VerificationStatus.NOT_FOUND
    assert item.attempted and item.candidate_dois == ()
    assert len(get.calls) == 1


def test_doi_resolution_alone_is_insufficient_and_missing_remote_fields_are_visible():
    get = FakeGet(FakeResponse(message={"DOI": DOI, "type": "journal-article"}))
    item = _verify(_document(), get).references[0]
    assert item.status is VerificationStatus.INSUFFICIENT_EVIDENCE
    assert _comparison(item, "title").status is ComparisonStatus.UNAVAILABLE


def test_missing_remote_author_does_not_claim_complete_consistency():
    record = _record()
    del record["author"]
    item = _verify(_document(), FakeGet(FakeResponse(message=record))).references[0]
    assert item.status is VerificationStatus.INSUFFICIENT_EVIDENCE
    assert _comparison(item, "authors").status is ComparisonStatus.UNAVAILABLE


def test_doi_returning_a_book_is_not_a_consistent_journal_record():
    get = FakeGet(FakeResponse(message=_record(record_type="book")))
    item = _verify(_document(), get).references[0]
    assert item.status is VerificationStatus.POSSIBLE_MISMATCH
    assert _comparison(item, "source_type").status is ComparisonStatus.DIFFERENT


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_search_without_doi_uses_only_bibliographic_terms_and_accepts_supported_record(fmt):
    parsed = _document((NO_DOI,), fmt=fmt)
    get = FakeGet(FakeResponse(message={"items": [_record()]}))
    item = _verify(parsed, get).references[0]
    assert item.status is VerificationStatus.CONSISTENT
    assert item.path is VerificationPath.SEARCH
    url, params, _, _ = get.calls[0]
    assert url == "https://api.crossref.org/works"
    assert params["rows"] == 3
    assert "First work" in params["query.bibliographic"]
    assert "PRIVATE_UNIQUE_MARKER" not in str(get.calls)


def test_search_retains_multiple_plausible_records_without_trusting_rank():
    first = _record(doi="10.1234/first")
    second = _record(doi="10.1234/second")
    get = FakeGet(FakeResponse(message={"items": [second, first]}))
    item = _verify(_document((NO_DOI,)), get).references[0]
    assert item.status is VerificationStatus.AMBIGUOUS
    assert item.candidate_dois == ("10.1234/second", "10.1234/first")


def test_search_does_not_accept_ranking_score_without_identifying_evidence():
    get = FakeGet(FakeResponse(message={"items": [
        {**_record(title="Other work", family="Tan"), "score": 1000.0}]}))
    item = _verify(_document((NO_DOI,)), get).references[0]
    assert item.status is VerificationStatus.NOT_FOUND


@pytest.mark.parametrize("changed,field", [
    ({"family": "Tan"}, "authors"), ({"year": 2023}, "publication_year"),
])
def test_search_unique_title_and_journal_candidate_can_show_possible_mismatch(changed, field):
    get = FakeGet(FakeResponse(message={"items": [_record(**changed)]}))
    item = _verify(_document((NO_DOI,)), get).references[0]
    assert item.status is VerificationStatus.POSSIBLE_MISMATCH
    assert _comparison(item, field).status is ComparisonStatus.DIFFERENT


def test_empty_search_is_not_found_without_a_claim_of_reference_error():
    item = _verify(_document((NO_DOI,)), FakeGet(FakeResponse(message={"items": []}))).references[0]
    assert item.status is VerificationStatus.NOT_FOUND


def test_search_records_missing_identity_fields_remain_insufficient():
    get = FakeGet(FakeResponse(message={"items": [
        {"DOI": DOI, "type": "journal-article"}]}))
    item = _verify(_document((NO_DOI,)), get).references[0]
    assert item.status is VerificationStatus.INSUFFICIENT_EVIDENCE
    assert item.candidate_dois == (DOI,)


def test_nonjournal_and_insufficient_journal_data_do_not_make_requests():
    nonjournal = _document(("Lee, A. (2022). Web page. https://example.test/page",))
    parsed = _document((NO_DOI,))
    entry = parsed.reference_entries[0]
    partial = replace(entry.parsed_reference, publication_year=None,
                      parse_status=ReferenceParseStatus.PARTIAL)
    insufficient = replace(parsed, reference_entries=(replace(entry, parsed_reference=partial),))
    get = FakeGet()
    assert _verify(nonjournal, get).references[0].status is VerificationStatus.INELIGIBLE
    assert _verify(insufficient, get).references[0].status is VerificationStatus.INSUFFICIENT_EVIDENCE
    assert get.calls == []


def test_unresolved_source_type_is_insufficient_not_ineligible():
    parsed = _document((NO_DOI,))
    entry = parsed.reference_entries[0]
    unresolved = replace(entry.parsed_reference, source_type=SourceType.UNRESOLVED,
                         source_type_status=SourceTypeStatus.UNRESOLVED,
                         parse_status=ReferenceParseStatus.PARTIAL)
    changed = replace(parsed, reference_entries=(replace(entry, parsed_reference=unresolved),))
    get = FakeGet()
    item = _verify(changed, get).references[0]
    assert item.status is VerificationStatus.INSUFFICIENT_EVIDENCE
    assert get.calls == []


@pytest.mark.parametrize("replies,expected", [
    ((requests.Timeout("private URL"),) * 3, VerificationStatus.API_UNAVAILABLE),
    ((FakeResponse(429, headers={"Retry-After": "0"}),) * 3, VerificationStatus.API_UNAVAILABLE),
    ((FakeResponse(503),) * 3, VerificationStatus.API_UNAVAILABLE),
    ((FakeResponse(message=None, invalid_json=True),), VerificationStatus.API_UNAVAILABLE),
    ((FakeResponse(403),), VerificationStatus.API_UNAVAILABLE),
])
def test_failures_are_safe_bounded_and_do_not_interrupt_local_checks(replies, expected):
    parsed = _document()
    get = FakeGet(*replies)
    item = _verify(parsed, get).references[0]
    assert item.status is expected
    assert item.attempted
    assert len(get.calls) <= 3
    assert "private URL" not in item.reason
    assert check_consistency(parsed, match_citations(parsed)).document_id == parsed.document.document_id


def test_search_rate_limit_waits_at_least_one_second_before_retry():
    get = FakeGet(FakeResponse(429, headers={"Retry-After": "0"}),
                  FakeResponse(429, headers={"Retry-After": "0"}),
                  FakeResponse(message={"items": [_record()]}))
    delays = []
    item = _verify(_document((NO_DOI,)), get, sleep=delays.append).references[0]
    assert item.status is VerificationStatus.CONSISTENT
    assert delays == [1.0, 2.0]


def test_long_retry_after_seconds_stops_without_premature_retry():
    get = FakeGet(*[FakeResponse(429, headers={"Retry-After": "60"})] * 3)
    delays = []
    item = _verify(_document(), get, sleep=delays.append).references[0]
    assert (item.status, item.http_status, item.attempted) == (
        VerificationStatus.API_UNAVAILABLE, 429, True)
    assert item.reason == "crossref_unavailable"
    assert len(get.calls) == 1 and delays == []


def test_extremely_long_retry_after_still_returns_unavailable():
    get = FakeGet(FakeResponse(429, headers={"Retry-After": "9" * 5000}))
    delays = []
    item = _verify(_document(), get, sleep=delays.append).references[0]
    assert item.status is VerificationStatus.API_UNAVAILABLE
    assert len(get.calls) == 1 and delays == []


def test_short_retry_after_seconds_is_observed_before_success():
    get = FakeGet(FakeResponse(429, headers={"Retry-After": "1"}),
                  FakeResponse(message=_record()))
    delays = []
    item = _verify(_document(), get, sleep=delays.append).references[0]
    assert item.status is VerificationStatus.CONSISTENT
    assert len(get.calls) == 2 and delays == [1.0]


@pytest.mark.parametrize("seconds,should_retry", [(60, False), (3, True)])
def test_http_date_retry_after_is_respected(seconds, should_retry, monkeypatch):
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)

    class FixedDatetime:
        @staticmethod
        def now(_timezone):
            return now

    monkeypatch.setattr("backend.crossref_verification.datetime", FixedDatetime)
    future = now + timedelta(seconds=seconds)
    header = format_datetime(future, usegmt=True)
    get = FakeGet(FakeResponse(429, headers={"Retry-After": header}),
                  FakeResponse(message=_record()))
    delays = []
    item = _verify(_document(), get, sleep=delays.append).references[0]
    if should_retry:
        assert item.status is VerificationStatus.CONSISTENT
        assert len(get.calls) == 2 and len(delays) == 1
        assert delays == [3.0]
    else:
        assert item.status is VerificationStatus.API_UNAVAILABLE
        assert len(get.calls) == 1 and delays == []


@pytest.mark.parametrize("headers", [{}, {"Retry-After": "garbage"},
                                    {"Retry-After": "1.5"}])
def test_missing_or_invalid_retry_after_uses_bounded_fallback(headers):
    get = FakeGet(FakeResponse(429, headers=headers), FakeResponse(message=_record()))
    delays = []
    item = _verify(_document(), get, sleep=delays.append).references[0]
    assert item.status is VerificationStatus.CONSISTENT
    assert len(get.calls) == 2 and delays == [0.25]


def test_long_rate_limit_prevents_other_references_from_retrying_same_api_run():
    second = ("Tan, B. (2023). Second work. Journal of Tests, 9(1), 20-29. "
              "https://doi.org/10.1234/second")
    get = FakeGet(*[FakeResponse(429, headers={"Retry-After": "60"})] * 4)
    items = _verify(_document((REFERENCE, second)), get).references
    assert [item.status for item in items] == [VerificationStatus.API_UNAVAILABLE] * 2
    assert [item.attempted for item in items] == [True, False]
    assert len(get.calls) == 1


def test_retry_waits_cannot_exceed_total_synchronous_budget():
    get = FakeGet(FakeResponse(429, headers={"Retry-After": "2"}),
                  FakeResponse(429, headers={"Retry-After": "2"}),
                  FakeResponse(message=_record()))
    delays = []
    item = _verify(_document(), get, sleep=delays.append).references[0]
    assert item.status is VerificationStatus.API_UNAVAILABLE
    assert len(get.calls) == 2 and delays == [2.0]


def test_retry_then_success_and_duplicate_doi_requests_are_cached_per_run():
    parsed = _document((REFERENCE, REFERENCE))
    get = FakeGet(FakeResponse(503), FakeResponse(message=_record()))
    output = _verify(parsed, get)
    assert len(output.references) == 2
    assert all(item.status is VerificationStatus.CONSISTENT for item in output.references)
    assert len(get.calls) == 2


def test_distinct_bibliographic_searches_are_paced_for_public_pool():
    second = "Tan, B. (2023). Second work. Journal of Tests, 9(1), 20-29."
    parsed = _document((NO_DOI, second))
    get = FakeGet(FakeResponse(message={"items": [_record()]}),
                  FakeResponse(message={"items": [_record(
                      doi="10.1234/second", title="Second work", family="Tan", year=2023)]}))
    delays = []
    result = _verify(parsed, get, sleep=delays.append)
    assert len(result.references) == 2
    assert [item.status for item in result.references] == [VerificationStatus.CONSISTENT] * 2
    assert delays == [1.0]


def test_distinct_doi_lookups_are_paced_and_repeated_doi_is_cached():
    second = ("Tan, B. (2023). Second work. Journal of Tests, 9(1), 20-29. "
              "https://doi.org/10.1234/second")
    parsed = _document((REFERENCE, REFERENCE, second))
    get = FakeGet(FakeResponse(message=_record()), FakeResponse(message=_record(
        doi="10.1234/second", title="Second work", family="Tan", year=2023)))
    delays = []
    items = _verify(parsed, get, sleep=delays.append).references
    assert len(items) == 3 and len(get.calls) == 2
    assert [item.status for item in items] == [VerificationStatus.CONSISTENT] * 3
    assert delays == [0.2]


def test_malformed_search_envelope_does_not_crash():
    get = FakeGet(FakeResponse(message={"items": "not a list"}))
    item = _verify(_document((NO_DOI,)), get).references[0]
    assert item.status is VerificationStatus.API_UNAVAILABLE
