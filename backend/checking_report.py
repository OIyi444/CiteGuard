"""Build a JSON-compatible Checking Report from existing O1/O2/O3 results. / 将已有 O1/O2/O3 结果整理成 JSON 报告。

This builder does not parse files, call Crossref or write MySQL. / 本模块不重新解析文件、不请求 Crossref，也不写入 MySQL。
"""

from datetime import datetime, timezone

from .citation_reference_consistency import FindingState, IssueType
from .crossref_verification import VerificationStatus
from .parsing.validation import validate_parsing_result


_EXCERPT_LIMIT = 240
_CONSISTENCY_COPY = {
    IssueType.MISSING_REFERENCE: (
        "This citation has no reliable reference-list entry.",
        "Check the reference list and add or correct the entry if needed."),
    IssueType.UNCITED_REFERENCE: (
        "This reference has no reliable in-text citation.",
        "Check whether the work is cited in the document."),
    IssueType.DUPLICATE_REFERENCE: (
        "These reference entries appear to describe the same work.",
        "Compare the entries before removing or editing either one."),
    IssueType.NUMBERING_CONFLICT: (
        "Different reference entries use the same IEEE number.",
        "Check the numbering and its in-text citations."),
    IssueType.CITATION_REFERENCE_UNCERTAIN: (
        "The citation could not be linked to one reference with reliable evidence.",
        "Review the cited work and the listed candidates manually."),
}


def _excerpt(value: str) -> str:
    """Limit excerpts so the report does not copy the whole document. / 限制原文片段，避免将整份文件复制进报告。"""

    text = " ".join(value.split())
    return text if len(text) <= _EXCERPT_LIMIT else text[:_EXCERPT_LIMIT - 1] + "…"


def build_checking_report(parsing, matching, consistency, verification, textual, *,
                          checked_at: datetime | None = None) -> dict:
    """Combine computed results while retaining each finding ID and SourceSpan. / 合并已有结果，并保留每项 finding 的 ID 与来源。

    输入必须属于同一 document。`verification=None` 表示本轮没有请求 Crossref，
    而不是声称其 metadata 已验证。调用方可注入 UTC 时间以得到确定性输出。
    """

    validate_parsing_result(parsing)
    document_id = parsing.document.document_id
    if (matching.document_id != document_id
            or consistency.document_id != document_id
            or textual.document_id != document_id
            or matching.input_schema_version != parsing.schema_version
            or consistency.input_schema_version != parsing.schema_version
            or textual.input_schema_version != parsing.schema_version
            or verification is not None and verification.document_id != document_id):
        raise ValueError("Checking results must belong to the same parsed document")
    checked_at = checked_at or datetime.now(timezone.utc)
    if checked_at.tzinfo is None:
        raise ValueError("checked_at must include a timezone")
    checked_at = checked_at.astimezone(timezone.utc)

    blocks = {block.block_id: block for block in parsing.text_blocks}
    citations = {item.citation_id: item for item in parsing.citation_occurrences}
    references = {item.reference_id: item for item in parsing.reference_entries}

    def locations(spans):
        output = []
        for span in dict.fromkeys(spans):
            block = blocks.get(span.block_id)
            if block is None:
                raise ValueError(f"Unknown source block: {span.block_id}")
            source = block.source_location
            output.append({
                "block_id": span.block_id,
                "start_offset": span.start_offset,
                "end_offset": span.end_offset,
                "file_type": source.file_type.value,
                "logical_path": source.logical_path,
                "paragraph_index": source.paragraph_index,
                "table_path": list(source.table_path) if source.table_path else None,
                "page_number": source.page_number,
                "source_block_index": source.source_block_index,
                "source_line_index": source.source_line_index,
            })
        return output

    findings = []

    def add(objective, issue_type, state, citation_ids, reference_ids, spans,
            excerpt, explanation, action, *, source_finding_id=None, rule_id=None, evidence=()):
        if any(item not in citations for item in citation_ids):
            raise ValueError("Finding contains an unknown citation ID")
        if any(item not in references for item in reference_ids):
            raise ValueError("Finding contains an unknown reference ID")
        source_locations = locations(spans)
        if state == "CONFIRMED" and not source_locations:
            # Do not present a finding as confirmed without a traceable source location. / 缺少可回查的原文位置时，不展示为已确认问题。
            state = "REVIEW_REQUIRED"
        findings.append({
            "finding_id": f"rf{len(findings) + 1:06d}",
            "source_finding_id": source_finding_id,
            "objective": objective,
            "issue_type": issue_type,
            "state": state,
            "rule_id": rule_id,
            "citation_ids": list(citation_ids),
            "reference_ids": list(reference_ids),
            "source_locations": source_locations,
            "excerpt": _excerpt(excerpt),
            # Keep full related evidence in details while the list uses a short excerpt. / 详情保留相关原文，列表只显示简短预览。
            "citation_evidence": [{"citation_id": item, "text": citations[item].raw_text,
                                   "source_locations": locations(citations[item].source_spans)}
                                  for item in citation_ids],
            "reference_evidence": [{"reference_id": item,
                                    "entry_index": references[item].entry_index,
                                    "text": references[item].raw_text,
                                    "source_locations": locations(references[item].source_spans)}
                                   for item in reference_ids],
            "explanation": explanation,
            "review_action": action,
            "evidence": list(evidence),
        })

    for finding in consistency.findings:
        objective = "O2" if finding.issue_type is IssueType.CITATION_REFERENCE_UNCERTAIN else "O1"
        excerpt = (citations[finding.citation_ids[0]].raw_text if finding.citation_ids else
                   references[finding.reference_ids[0]].raw_text if finding.reference_ids else "")
        explanation, action = _CONSISTENCY_COPY[finding.issue_type]
        add(objective, finding.issue_type.value, finding.state.value,
            finding.citation_ids, finding.reference_ids, finding.source_spans,
            excerpt, explanation, action, source_finding_id=finding.finding_id,
            evidence=finding.evidence)

    verification_items = []
    for item in verification.references if verification is not None else ():
        if item.reference_id not in references:
            raise ValueError("Crossref result contains an unknown reference ID")
        comparisons = [{
            "field": comparison.field,
            "local_value": comparison.local_value,
            "crossref_value": comparison.crossref_value,
            "status": comparison.status.value,
            "source_locations": locations(comparison.source_spans),
        } for comparison in item.comparisons]
        verification_items.append({
            "reference_id": item.reference_id,
            "status": item.status.value,
            "path": item.path.value,
            "attempted": item.attempted,
            "candidate_dois": list(item.candidate_dois),
            "comparisons": comparisons,
            "source_locations": locations(item.source_spans),
            "reason": item.reason,
            "http_status": item.http_status,
        })
        if item.status is VerificationStatus.POSSIBLE_MISMATCH:
            add("O2", "CROSSREF_POSSIBLE_MISMATCH", "REVIEW_REQUIRED", (),
                (item.reference_id,), item.source_spans, references[item.reference_id].raw_text,
                "Crossref metadata differs from this reference in one or more fields.",
                "Compare the listed fields with the publisher record.",
                evidence=(part["field"] for part in comparisons if part["status"] == "DIFFERENT"))
        elif item.status is VerificationStatus.AMBIGUOUS:
            add("O2", "CROSSREF_AMBIGUOUS", "REVIEW_REQUIRED", (),
                (item.reference_id,), item.source_spans, references[item.reference_id].raw_text,
                "More than one Crossref record may describe this reference.",
                "Compare the candidate records manually.")
        elif item.status in (VerificationStatus.NOT_FOUND, VerificationStatus.API_UNAVAILABLE,
                             VerificationStatus.INSUFFICIENT_EVIDENCE):
            explanation = {
                VerificationStatus.NOT_FOUND: "Crossref did not return a matching record.",
                VerificationStatus.API_UNAVAILABLE: "Crossref verification was unavailable in this check.",
                VerificationStatus.INSUFFICIENT_EVIDENCE: "This reference lacks enough reliable data for Crossref verification.",
            }[item.status]
            if item.reason == "uncertain_reference_boundary":
                explanation = "The reference boundary is uncertain, so its details were not sent to Crossref."
            elif item.reason in ("reference_source_type_unresolved", "journal_source_type_uncertain"):
                explanation = "The reference type could not be identified reliably for Crossref verification."
            elif item.reason == "search_requires_title_author_year_and_journal":
                explanation = "A Crossref search needs a reliable title, author, year and journal name."
            elif item.reason in ("doi_record_lacks_comparable_metadata", "search_records_lack_identifying_metadata"):
                explanation = "The Crossref response did not contain enough comparable information."
            if item.reason == "crossref_request_budget_exhausted":
                explanation = "The Crossref request limit for this check was reached; this reference was not verified."
            elif item.reason == "crossref_rate_limited":
                explanation = "Crossref rate limited this check; this reference was not verified."
            issue_type = ("CROSSREF_REFERENCE_UNCERTAIN" if item.reason == "uncertain_reference_boundary"
                          else f"CROSSREF_{item.status.value}")
            add("O2", issue_type, "UNVERIFIED", (),
                (item.reference_id,), item.source_spans, references[item.reference_id].raw_text,
                explanation, "Review the original source if verification is needed.")

    for finding in textual.findings:
        excerpt = finding.raw_text
        add("O3", finding.issue_type, finding.state.value, finding.citation_ids,
            finding.reference_ids, finding.source_spans, excerpt, finding.reason,
            "Review this text against the selected citation style.",
            source_finding_id=finding.finding_id, rule_id=finding.rule_id)

    matching_items = []
    for decision in matching.decisions:
        if decision.citation_id not in citations:
            raise ValueError("Matching result contains an unknown citation ID")
        matching_items.append({
            "citation_id": decision.citation_id,
            "status": decision.status.value,
            "candidate_reference_ids": [item.reference_id for item in decision.candidates],
            "citation_date": list(decision.citation_date) if decision.citation_date else None,
            "candidates": [{
                "reference_id": item.reference_id,
                "reason": item.reason,
                "segmentation_status": item.segmentation_status.value,
                "reference_date": list(item.reference_date) if item.reference_date else None,
                "source_locations": locations(item.source_spans),
                "evidence_locations": locations(item.evidence_source_spans),
            } for item in decision.candidates],
            "source_locations": locations(decision.citation_source_spans),
            "reason": decision.reason,
        })

    objectives = {name: {"confirmed": 0, "review_required": 0, "unverified": 0}
                  for name in ("O1", "O2", "O3")}
    for finding in findings:
        key = {"CONFIRMED": "confirmed", "REVIEW_REQUIRED": "review_required",
               "UNVERIFIED": "unverified"}[finding["state"]]
        objectives[finding["objective"]][key] += 1
    missing = [item for item in findings if item["issue_type"] == "MISSING_REFERENCE"
               and item["state"] == "CONFIRMED"]
    summary = {
        "reference_entries": len(parsing.reference_entries),
        "citation_groups": len(parsing.citation_groups),
        "citation_occurrences": len(parsing.citation_occurrences),
        "confirmed_issues": sum(row["confirmed"] for row in objectives.values()),
        "review_required_findings": sum(row["review_required"] for row in objectives.values()),
        "unverified_items": sum(row["unverified"] for row in objectives.values()),
        "by_objective": objectives,
        "unique_missing_references": len(missing),
        "missing_reference_occurrences": len({citation_id for item in missing
                                              for citation_id in item["citation_ids"]}),
        "affected_citation_occurrences": len({citation_id for item in findings
                                               for citation_id in item["citation_ids"]}),
    }
    return {
        "schema_version": "checking-report-1.0",
        "document": {
            "document_id": document_id,
            "filename": parsing.document.filename,
            "document_type": parsing.document.file_type.value,
            "citation_style": parsing.document.citation_style.value,
            "checked_at": checked_at.isoformat(),
            "processing_status": parsing.extraction_status.value,
            "reference_region_status": parsing.reference_region.status.value,
            "page_count": parsing.document.page_count,
        },
        "diagnostics": [{"severity": item.severity.value, "code": item.code,
                         "message": item.message} for item in parsing.diagnostics],
        "crossref_requested": verification is not None,
        "summary": summary,
        "matching": matching_items,
        "verification": verification_items,
        "findings": findings,
    }
