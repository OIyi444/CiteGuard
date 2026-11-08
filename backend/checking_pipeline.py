"""一次 Parsing 后依序运行 O1/O2/O3，并建立统一 Checking Report。

本模块不依赖 Flask 或 MySQL；Crossref 由调用者明确启用并限制 HTTP 请求数。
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
                   max_crossref_requests: int = 6,
                   checked_at: datetime | None = None) -> dict:
    """返回 JSON-compatible report，不持久保存上传 bytes 或报告。

    `verify_crossref=False` 适用于离线 Inspector；Flask 明确开启时，Step 6 的
    `max_api_requests` 限制整次检查的 HTTP 调用数，失败不会阻止本地 O1/O3。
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
