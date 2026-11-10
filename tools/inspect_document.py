"""Inspect local files with the real Parsing, Matching and finding pipeline. / 使用真实处理流程查看本地文件的解析、匹配与 findings。

Only explicit --json or --report-json options write output files. / 仅明确指定导出选项时才写入文件。
"""

import argparse
from collections import Counter
from dataclasses import fields
from hashlib import sha256
import json
import os
from pathlib import Path

from backend.citation_reference_matching import MatchStatus, match_citations
from backend.citation_reference_consistency import FindingState, check_consistency
from backend.checking_report import build_checking_report
from backend.crossref_verification import verify_references
from backend.document_processing import process_document
from backend.parsing import CitationStyle, ParsedField, dumps
from backend.textual_rule_checking import check_textual_rules


def _spans(spans, blocks):
    """Display SourceSpan offsets with DOCX paragraphs or PDF pages. / 显示原文范围及对应的 DOCX 段落或 PDF 页面。"""

    rendered = []
    for span in spans:
        location = blocks[span.block_id].source_location
        place = (f"page {location.page_number}" if location.page_number is not None else
                 f"paragraph {location.paragraph_index}" if location.paragraph_index is not None else
                 "document")
        rendered.append(f"{span.block_id}[{span.start_offset}:{span.end_offset}] ({place})")
    return ", ".join(rendered) if rendered else "none"


def _field(label, value, blocks):
    if value is None:
        return
    print(f"  {label}: {value.value!r} [{value.field_status.value}]")
    if value.source_spans:
        print(f"    SourceSpans: {_spans(value.source_spans, blocks)}")


def _reference(entry, blocks):
    print(f"Reference {entry.reference_id} (index {entry.entry_index}, {entry.segmentation_status.value})")
    print(f"  raw_text: {entry.raw_text}")
    print(f"  reference_number: {entry.reference_number}")
    print(f"  SourceSpans: {_spans(entry.source_spans, blocks)}")
    parsed = entry.parsed_reference
    if parsed is None:
        print("  parsed_reference: unavailable")
        return
    print(f"  parse_status: {parsed.parse_status.value}")
    print(f"  source_type: {parsed.source_type.value} ({parsed.source_type_status.value})")
    for index, author in enumerate(parsed.authors, 1):
        _field(f"author[{index}]", author, blocks)
    for item in fields(parsed):
        if item.name in {"authors", "reference_id", "citation_style", "reference_number",
                         "raw_text", "analysis_text", "source_type", "source_type_status",
                         "parse_status", "field_evidence", "diagnostic_ids"}:
            continue
        value = getattr(parsed, item.name)
        if isinstance(value, ParsedField):
            _field(item.name, value, blocks)
    if parsed.diagnostic_ids:
        print(f"  diagnostic_ids: {', '.join(parsed.diagnostic_ids)}")


def _group(group, blocks):
    print(f"CitationGroup {group.citation_group_id} ({group.detection_status.value})")
    print(f"  raw_text: {group.raw_text}")
    print(f"  group_type: {group.group_type}")
    print(f"  occurrence_ids: {', '.join(group.citation_occurrence_ids)}")
    print(f"  SourceSpans: {_spans(group.source_spans, blocks)}")
    if group.diagnostic_ids:
        print(f"  diagnostic_ids: {', '.join(group.diagnostic_ids)}")


def _occurrence(occurrence, blocks):
    print(f"Occurrence {occurrence.citation_id} ({occurrence.detection_status.value})")
    print(f"  raw_text: {occurrence.raw_text}")
    print(f"  citation_group_id: {occurrence.citation_group_id}")
    print(f"  citation_form: {occurrence.citation_form}")
    print(f"  author_expression: {occurrence.author_expression!r}")
    print(f"  parsed_authors: {occurrence.parsed_authors}")
    print(f"  publication_year: {occurrence.publication_year!r}")
    print(f"  year_suffix: {occurrence.year_suffix!r}")
    print(f"  reference_number: {occurrence.reference_number}")
    print(f"  source_locator: {occurrence.source_locator!r}")
    print(f"  SourceSpans: {_spans(occurrence.source_spans, blocks)}")
    if occurrence.diagnostic_ids:
        print(f"  diagnostic_ids: {', '.join(occurrence.diagnostic_ids)}")


def _date(value):
    if value is None:
        return "unavailable"
    year, suffix = value
    return year + ("-" if year == "n.d." and suffix else "") + suffix


def _match(decision, occurrence, blocks):
    print(f"Match {decision.citation_id} (group {decision.citation_group_id})")
    print(f"  citation: {occurrence.raw_text}")
    print(f"  status: {decision.status.value}")
    print(f"  cited_date: {_date(decision.citation_date)}")
    print(f"  reason: {decision.reason}")
    print(f"  citation SourceSpans: {_spans(decision.citation_source_spans, blocks)}")
    if not decision.candidates:
        print("  candidates: none")
    for candidate in decision.candidates:
        print(f"  candidate: {candidate.reference_id} "
              f"(boundary {candidate.segmentation_status.value}, "
              f"reference date {_date(candidate.reference_date)})")
        print(f"    SourceSpans: {_spans(candidate.source_spans, blocks)}")
        print(f"    evidence SourceSpans: {_spans(candidate.evidence_source_spans, blocks)}")


def _finding(finding, citations, references, blocks):
    """Display source objects linked to a finding, including repeated citation locations. / 显示 finding 关联的原始对象及重复引用位置。"""

    print(f"Finding {finding.finding_id} ({finding.issue_type.value}, {finding.state.value})")
    print(f"  reason: {finding.reason}")
    for citation_id in finding.citation_ids:
        print(f"  citation {citation_id}: {citations[citation_id].raw_text}")
    for reference_id in finding.reference_ids:
        print(f"  reference {reference_id}: {references[reference_id].raw_text}")
    print(f"  evidence: {', '.join(finding.evidence)}")
    print(f"  SourceSpans: {_spans(finding.source_spans, blocks)}")


def main(argv=None):
    """Parse CLI options and run the real pipeline once for selected views. / 读取命令选项，运行一次真实流程并显示指定视图。"""

    parser = argparse.ArgumentParser(description="Inspect CiteGuard Schema 1.0 processing output.")
    parser.add_argument("document", type=Path, help="Local DOCX or selectable-text PDF")
    parser.add_argument("--style", required=True, type=str.upper, choices=("APA7", "IEEE"))
    parser.add_argument("--reference", action="append", default=[], metavar="REF_ID")
    parser.add_argument("--group", action="append", default=[], metavar="GROUP_ID")
    parser.add_argument("--occurrence", action="append", default=[], metavar="CITATION_ID")
    parser.add_argument("--matches", action="store_true", help="Show all matching decisions")
    parser.add_argument("--match", action="append", default=[], metavar="CITATION_ID",
                        help="Show one citation's matching decision; may be repeated")
    parser.add_argument("--findings", action="store_true", help="Show all Step 5C findings")
    parser.add_argument("--finding", action="append", default=[], metavar="FINDING_ID",
                        help="Show one Step 5C finding; may be repeated")
    parser.add_argument("--textual-rules", action="store_true",
                        help="Show Step 7 textual-rule findings with source evidence")
    parser.add_argument("--textual-rule", action="append", default=[], metavar="RULE_FINDING_ID",
                        help="Show one Step 7 finding; may be repeated")
    parser.add_argument("--all-details", action="store_true")
    parser.add_argument("--verify-crossref", action="store_true",
                        help="Explicitly query Crossref for eligible journal references")
    parser.add_argument("--report", action="store_true",
                        help="Show the unified Step 8 Checking Report without saving it")
    parser.add_argument("--report-json", type=Path, metavar="OUTPUT_PATH",
                        help="Explicitly export the Step 8 report to a new JSON file")
    parser.add_argument("--json", type=Path, metavar="OUTPUT_PATH",
                        help="Explicitly export the Schema 1.0 result to a new JSON file")
    args = parser.parse_args(argv)
    if args.document.suffix.lower() not in {".docx", ".pdf"}:
        parser.error("Expected a DOCX or PDF file.")
    try:
        data = args.document.read_bytes()
    except OSError as error:
        parser.error(str(error))
    result = process_document(data, args.document.name, CitationStyle(args.style),
                              f"inspect-{sha256(data).hexdigest()[:16]}")
    matching = match_citations(result)
    consistency = check_consistency(result, matching)
    blocks = {block.block_id: block for block in result.text_blocks}
    print(f"Document: {result.document.filename} ({result.document.citation_style.value})")
    print(f"Extraction: {result.extraction_status.value}")
    print(f"Reference region: {result.reference_region.status.value}")
    print(f"Reference heading: {result.reference_region.heading_text!r}")
    print(f"References: {len(result.reference_entries)}")
    print(f"Citation groups: {len(result.citation_groups)}")
    print(f"Occurrences: {len(result.citation_occurrences)}")
    counts = Counter(decision.status for decision in matching.decisions)
    print("Matching statuses: " + ", ".join(
        f"{status.value}={counts[status]}" for status in MatchStatus))
    finding_counts = Counter(item.state for item in consistency.findings)
    print("Consistency findings: " + ", ".join(
        f"{state.value}={finding_counts[state]}" for state in FindingState))
    print(f"Diagnostics: {len(result.diagnostics)}")
    for diagnostic in result.diagnostics:
        print(f"  {diagnostic.severity.value} {diagnostic.code} [{diagnostic.related_object_id}]: "
              f"{diagnostic.message}")
    verification = None
    if args.verify_crossref:
        verification = verify_references(
            result, contact_email=os.getenv("CROSSREF_CONTACT_EMAIL"), max_api_requests=6)
        print(f"Crossref verification: {len(verification.references)} reference results")
        for item in verification.references:
            print(f"  {item.reference_id}: {item.status.value} ({item.path.value}); "
                  f"attempted={item.attempted}; reason={item.reason}")
            if item.candidate_dois:
                print(f"    candidate DOI(s): {', '.join(item.candidate_dois)}")
            if item.http_status is not None:
                print(f"    HTTP status: {item.http_status}")
            for comparison in item.comparisons:
                print(f"    {comparison.field}: {comparison.status.value}; "
                      f"local={comparison.local_value!r}; Crossref={comparison.crossref_value!r}; "
                      f"SourceSpans: {_spans(comparison.source_spans, blocks)}")
    for collection, selected, label, printer in (
            (result.reference_entries, args.reference, "reference", _reference),
            (result.citation_groups, args.group, "group", _group),
            (result.citation_occurrences, args.occurrence, "occurrence", _occurrence)):
        by_id = {getattr(item, ("reference_id" if label == "reference" else
                                "citation_group_id" if label == "group" else "citation_id")): item
                 for item in collection}
        for identifier in by_id if args.all_details else selected:
            if identifier not in by_id:
                parser.error(f"Unknown {label} ID: {identifier}")
            print()
            printer(by_id[identifier], blocks)
    occurrences = {item.citation_id: item for item in result.citation_occurrences}
    references = {item.reference_id: item for item in result.reference_entries}
    by_citation = {item.citation_id: item for item in matching.decisions}
    for citation_id in by_citation if args.matches or args.all_details else dict.fromkeys(args.match):
        if citation_id not in by_citation:
            parser.error(f"Unknown match citation ID: {citation_id}")
        print()
        _match(by_citation[citation_id], occurrences[citation_id], blocks)
    by_finding = {item.finding_id: item for item in consistency.findings}
    for finding_id in by_finding if args.findings or args.all_details else dict.fromkeys(args.finding):
        if finding_id not in by_finding:
            parser.error(f"Unknown finding ID: {finding_id}")
        print()
        _finding(by_finding[finding_id], occurrences, references, blocks)
    rule_result = None
    if args.textual_rules or args.textual_rule or args.all_details or args.report or args.report_json:
        rule_result = check_textual_rules(result, matching)
        by_rule = {item.finding_id: item for item in rule_result.findings}
        if args.textual_rules or args.textual_rule or args.all_details:
            print(f"Textual rule findings: {len(by_rule)}")
        selected_rules = (by_rule if args.textual_rules or args.all_details
                          else dict.fromkeys(args.textual_rule))
        for finding_id in selected_rules:
            if finding_id not in by_rule:
                parser.error(f"Unknown textual rule finding ID: {finding_id}")
            finding = by_rule[finding_id]
            print(f"  {finding.finding_id}: {finding.rule_id} "
                  f"[{finding.state.value}] {finding.issue_type}")
            print(f"    text: {finding.raw_text}")
            print(f"    citations: {', '.join(finding.citation_ids) or 'none'}; "
                  f"references: {', '.join(finding.reference_ids) or 'none'}")
            print(f"    reason: {finding.reason}")
            print(f"    SourceSpans: {_spans(finding.source_spans, blocks)}")
    if args.report or args.report_json:
        report = build_checking_report(result, matching, consistency, verification, rule_result)
        if args.report:
            summary = report["summary"]
            print("\nChecking Report")
            print(f"Confirmed issues: {summary['confirmed_issues']}")
            print(f"Review required: {summary['review_required_findings']}")
            print(f"Unverified items: {summary['unverified_items']}")
            print(f"Unique missing references: {summary['unique_missing_references']}; "
                  f"affected occurrences: {summary['missing_reference_occurrences']}")
            print(f"Crossref requested: {'yes' if report['crossref_requested'] else 'no'}")
            for finding in report["findings"]:
                print(f"  {finding['finding_id']} {finding['objective']} "
                      f"{finding['issue_type']} [{finding['state']}]")
                print(f"    text: {finding['excerpt']}")
                print(f"    reason: {finding['explanation']}")
                print(f"    SourceSpans: {finding['source_locations']}")
        if args.report_json is not None:
            try:
                with args.report_json.open("x", encoding="utf-8") as target:
                    json.dump(report, target, ensure_ascii=False, indent=2)
                    target.write("\n")
            except OSError as error:
                parser.error(str(error))
            print(f"Report JSON exported: {args.report_json}")
    if args.json is not None:
        try:
            with args.json.open("x", encoding="utf-8") as target:
                target.write(dumps(result) + "\n")
        except OSError as error:
            parser.error(str(error))
        print(f"JSON exported: {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
