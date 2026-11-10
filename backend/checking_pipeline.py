"""Run checking stages after one Parsing pass and build a report. / 一次 Parsing 后依序检查并生成报告。

This module does not depend on Flask or MySQL; Crossref is opt-in. / 本模块不依赖 Flask 或 MySQL；Crossref 由调用方启用。
"""

from datetime import datetime

from .checking_report import build_checking_report
from .citation_style_validation import validate_citation_style
from .citation_reference_consistency import check_consistency
from .citation_reference_matching import match_citations
from .crossref_verification import verify_references
from .document_processing import process_document
from .parsing.enums import CitationStyle
from .textual_rule_checking import check_textual_rules


def check_document(data: bytes, filename: str, citation_style: CitationStyle,
                   document_id: str, *, verify_crossref: bool = False,
                   contact_email: str | None = None, http_get=None, sleep=None,
                   max_crossref_requests: int | None = None,
                   checked_at: datetime | None = None) -> dict:
    """Return a JSON-compatible report without saving document bytes. / 返回 JSON 报告，不储存原文件。

    Crossref is off by default for offline inspection; Flask enables eligible lookups.
    / Inspector 默认离线；Flask 明确启用符合条件的 Crossref 查询。
    An optional caller budget does not block local O1/O3 checking. / 可选请求预算不影响本地 O1/O3 检查。
    """

    parsed = process_document(data, filename, citation_style, document_id)
    validate_citation_style(parsed)
    matching = match_citations(parsed)
    consistency = check_consistency(parsed, matching)
    textual = check_textual_rules(parsed, matching)
    verification = (verify_references(
        parsed, contact_email=contact_email, http_get=http_get, sleep=sleep,
        max_api_requests=max_crossref_requests)
        if verify_crossref else None)
    return build_checking_report(parsed, matching, consistency, verification, textual,
                                 checked_at=checked_at)
