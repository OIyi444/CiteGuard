"""Store and read Checking Reports in existing MySQL tables without Flask. / 使用现有 MySQL 表保存和读取报告，不依赖 Flask。"""

from datetime import date, datetime, time, timedelta, timezone
import json

from mysql.connector import Error


class AccountNotFound(Exception):
    """Signal that the Session account no longer exists for saving. / 表示 Session 对应账户已不存在，不能保存检查记录。"""


class SavedReportInvalid(Exception):
    """Signal a stored report that cannot be rendered under the current contract. / 表示数据库报告不符合当前安全显示契约。"""


def _close(connection, cursor):
    """Close resources without masking a commit or original database error. / 关闭资源时不掩盖已确定的提交或原始数据库错误。"""

    if cursor is not None:
        try:
            cursor.close()
        except Error:
            pass
    try:
        connection.close()
    except Error:
        pass


def save_report(get_connection, student_id: int, report: dict) -> int:
    """Save CheckingRecord and CheckingReport in one transaction; return check_id. / 在同一事务保存记录与报告，并返回 check_id。

    `student_id` 必须由已验证的 Session 提供。`chcecked_at` 是当前数据库的真实列名；
    JSON 保留完整 UTC 时间及已有 SourceSpan 映射，不存储上传文件 bytes。
    """

    if report.get("schema_version") != "checking-report-1.0":
        raise ValueError("Unsupported checking report version")
    document = report["document"]
    checked_at = datetime.fromisoformat(document["checked_at"])
    if checked_at.tzinfo is None:
        raise ValueError("Report timestamp must include a timezone")
    checked_at = checked_at.astimezone(timezone.utc).replace(tzinfo=None)
    payload = json.dumps(report, ensure_ascii=False, allow_nan=False, separators=(",", ":"))

    connection = get_connection()
    cursor = None
    try:
        connection.start_transaction()
        cursor = connection.cursor()
        # Lock the account while saving so deletion cannot race with the report transaction. / 保存报告时锁定账户，避免与账户删除操作冲突。
        cursor.execute("SELECT student_id FROM StudentAccount "
                       "WHERE student_id = %s LIMIT 1 FOR UPDATE", (student_id,))
        if cursor.fetchone() is None:
            raise AccountNotFound()
        cursor.execute(
            "INSERT INTO CheckingRecord "
            "(student_id, document_name, document_type, citation_style, chcecked_at) "
            "VALUES (%s, %s, %s, %s, %s)",
            (student_id, document["filename"], document["document_type"],
             document["citation_style"], checked_at),
        )
        check_id = cursor.lastrowid
        cursor.execute("INSERT INTO CheckingReport (check_id, report_payload) "
                       "VALUES (%s, %s)", (check_id, payload))
        connection.commit()
        return check_id
    except Exception:
        try:
            connection.rollback()
        except Error:
            pass
        raise
    finally:
        _close(connection, cursor)


def _record_where(student_id: int, citation_style: str | None, checked_on: date | None):
    """Share owner/style/UTC-date conditions between count and paging queries. / 统计与分页共用账户、格式和 UTC 日期条件，避免数量不一致。"""

    clauses = ["r.student_id = %s"]
    values = [student_id]
    if citation_style is not None:
        if citation_style not in ("APA7", "IEEE"):
            raise ValueError("Unsupported citation style filter")
        clauses.append("r.citation_style = %s")
        values.append(citation_style)
    if checked_on is not None:
        if type(checked_on) is not date:
            raise ValueError("checked_on must be a date")
        start = datetime.combine(checked_on, time.min)
        clauses.extend(("r.chcecked_at >= %s", "r.chcecked_at < %s"))
        values.extend((start, start + timedelta(days=1)))
    return " AND ".join(clauses), tuple(values)


def list_records(get_connection, student_id: int, *, limit=None, offset=0,
                 citation_style=None, checked_on=None) -> list[dict]:
    """List this account's saved reports by time and check_id. / 按时间和 check_id 读取此账户有完整报告的记录。"""

    if limit is not None and (type(limit) is not int or limit < 1):
        raise ValueError("limit must be a positive integer")
    if type(offset) is not int or offset < 0:
        raise ValueError("offset must be a nonnegative integer")

    where, values = _record_where(student_id, citation_style, checked_on)
    connection = get_connection()
    cursor = None
    try:
        cursor = connection.cursor()
        sql = (
            "SELECT r.check_id, r.document_name, r.document_type, r.citation_style, "
            "r.chcecked_at FROM CheckingRecord AS r "
            "JOIN CheckingReport AS p ON p.check_id = r.check_id "
            f"WHERE {where} "
            "ORDER BY r.chcecked_at DESC, r.check_id DESC")
        if limit is not None:
            sql += " LIMIT %s OFFSET %s"
            values += (limit, offset)
        cursor.execute(sql, values)
        return [dict(zip(("check_id", "document_name", "document_type",
                          "citation_style", "checked_at"), row))
                for row in cursor.fetchall()]
    finally:
        _close(connection, cursor)


def count_records(get_connection, student_id: int, *, citation_style=None,
                  checked_on=None) -> int:
    """Count this account's complete Record/Report pairs for History paging. / 统计此账户完整记录与报告的数量，供 History 分页。"""

    where, values = _record_where(student_id, citation_style, checked_on)
    connection = get_connection()
    cursor = None
    try:
        cursor = connection.cursor()
        cursor.execute(
            "SELECT COUNT(*) FROM CheckingRecord AS r "
            "JOIN CheckingReport AS p ON p.check_id = r.check_id "
            f"WHERE {where}", values)
        return cursor.fetchone()[0]
    finally:
        _close(connection, cursor)


def delete_record(get_connection, student_id: int, check_id: int) -> bool:
    """Delete one owned record and report; return False if absent. / 仅删除本账户的一份记录及报告；不存在时返回 False。"""

    connection = get_connection()
    cursor = None
    try:
        connection.start_transaction()
        cursor = connection.cursor()
        cursor.execute(
            "SELECT check_id FROM CheckingRecord "
            "WHERE check_id = %s AND student_id = %s FOR UPDATE",
            (check_id, student_id),
        )
        if cursor.fetchone() is None:
            connection.rollback()
            return False
        # The existing foreign key has no cascade; delete the report first within one transaction. / 现有外键不级联删除；同一事务中先删报告。
        cursor.execute("DELETE FROM CheckingReport WHERE check_id = %s", (check_id,))
        cursor.execute(
            "DELETE FROM CheckingRecord WHERE check_id = %s AND student_id = %s",
            (check_id, student_id),
        )
        if cursor.rowcount != 1:
            raise RuntimeError("CheckingRecord changed during deletion")
        connection.commit()
        return True
    except Exception:
        try:
            connection.rollback()
        except Error:
            pass
        raise
    finally:
        _close(connection, cursor)


def _nonnegative(value):
    return type(value) is int and value >= 0


def _strings(value):
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _locations(value):
    """Validate report source locations without inventing missing SourceSpans. / 验证报告原文位置，不猜测缺失的 SourceSpan。"""

    if not isinstance(value, list):
        return False
    for item in value:
        if (not isinstance(item, dict)
                or not isinstance(item.get("block_id"), str)
                or not isinstance(item.get("file_type"), str)
                or not _nonnegative(item.get("start_offset"))
                or not _nonnegative(item.get("end_offset"))
                or item["end_offset"] <= item["start_offset"]
                or item.get("logical_path") is not None
                and not isinstance(item["logical_path"], str)):
            return False
        for key in ("paragraph_index", "page_number", "source_block_index",
                    "source_line_index"):
            if key not in item or item[key] is not None and not _nonnegative(item[key]):
                return False
        table_path = item.get("table_path")
        if table_path is not None and (not isinstance(table_path, list)
                                       or not all(_nonnegative(part) for part in table_path)):
            return False
    return True


def _valid_report_payload(report):
    """Validate required nested report fields before the UI reads stored JSON. / 网页读取前验证必要的嵌套字段，避免损坏 JSON 造成错误。"""

    if not isinstance(report, dict) or report.get("schema_version") != "checking-report-1.0":
        return False
    document, summary = report.get("document"), report.get("summary")
    if not isinstance(document, dict) or not isinstance(summary, dict):
        return False
    for key in ("document_id", "filename", "document_type", "citation_style",
                "checked_at", "processing_status", "reference_region_status"):
        if not isinstance(document.get(key), str):
            return False
    try:
        checked_at = datetime.fromisoformat(document["checked_at"])
    except ValueError:
        return False
    if (checked_at.tzinfo is None
            or document["document_type"] not in {"DOCX", "PDF"}
            or document["citation_style"] not in {"APA7", "IEEE"}
            or document["processing_status"] not in {"SUCCESS", "PARTIAL", "FAILED"}
            or document["reference_region_status"] not in
            {"FOUND", "CONFIRMED_ABSENT", "AMBIGUOUS"}
            or document.get("page_count") is not None
            and not _nonnegative(document["page_count"])):
        return False
    for key in ("reference_entries", "citation_groups", "citation_occurrences",
                "confirmed_issues", "review_required_findings", "unverified_items",
                "unique_missing_references", "missing_reference_occurrences",
                "affected_citation_occurrences"):
        if not _nonnegative(summary.get(key)):
            return False
    objectives = summary.get("by_objective")
    if not isinstance(objectives, dict):
        return False
    for objective in ("O1", "O2", "O3"):
        counts = objectives.get(objective)
        if not isinstance(counts, dict) or not all(
                _nonnegative(counts.get(key)) for key in
                ("confirmed", "review_required", "unverified")):
            return False
    if type(report.get("crossref_requested")) is not bool:
        return False
    for key in ("diagnostics", "findings", "matching", "verification"):
        if not isinstance(report.get(key), list):
            return False
    for item in report["diagnostics"]:
        if not isinstance(item, dict) or not all(
                isinstance(item.get(key), str) for key in ("severity", "code", "message")):
            return False
    for item in report["findings"]:
        if not isinstance(item, dict) or not all(
                isinstance(item.get(key), str) for key in
                ("finding_id", "objective", "issue_type", "state", "excerpt",
                 "explanation", "review_action")):
            return False
        if (item["objective"] not in {"O1", "O2", "O3"}
                or item["state"] not in {"CONFIRMED", "REVIEW_REQUIRED", "UNVERIFIED"}
                or not _strings(item.get("citation_ids"))
                or not _strings(item.get("reference_ids"))
                or not _strings(item.get("evidence"))
                or not _locations(item.get("source_locations"))
                or item.get("rule_id") is not None and not isinstance(item["rule_id"], str)
                or item.get("source_finding_id") is not None
                and not isinstance(item["source_finding_id"], str)):
            return False
    for item in report["matching"]:
        if (not isinstance(item, dict)
                or not all(isinstance(item.get(key), str)
                           for key in ("citation_id", "status", "reason"))
                or not _strings(item.get("candidate_reference_ids"))
                or not _locations(item.get("source_locations"))
                or not isinstance(item.get("candidates"), list)):
            return False
        date = item.get("citation_date")
        if date is not None and not _strings(date):
            return False
        for candidate in item["candidates"]:
            if (not isinstance(candidate, dict)
                    or not all(isinstance(candidate.get(key), str) for key in
                               ("reference_id", "reason", "segmentation_status"))
                    or not _locations(candidate.get("source_locations"))
                    or not _locations(candidate.get("evidence_locations"))):
                return False
            date = candidate.get("reference_date")
            if date is not None and not _strings(date):
                return False
    for item in report["verification"]:
        if (not isinstance(item, dict)
                or not all(isinstance(item.get(key), str) for key in
                           ("reference_id", "status", "path", "reason"))
                or type(item.get("attempted")) is not bool
                or not _strings(item.get("candidate_dois"))
                or not isinstance(item.get("comparisons"), list)
                or not _locations(item.get("source_locations"))
                or item.get("http_status") is not None
                and not _nonnegative(item["http_status"])):
            return False
        for comparison in item["comparisons"]:
            if (not isinstance(comparison, dict)
                    or not all(isinstance(comparison.get(key), str)
                               for key in ("field", "local_value", "status"))
                    or comparison.get("crossref_value") is not None
                    and not isinstance(comparison["crossref_value"], str)
                    or not _locations(comparison.get("source_locations"))):
                return False
    return True


def get_saved_report(get_connection, student_id: int, check_id: int) -> dict | None:
    """Fetch by check_id and Session owner, returning None when absent. / 同时按记录 ID 与 Session 账户查询；缺少时返回 None。"""

    connection = get_connection()
    cursor = None
    try:
        cursor = connection.cursor()
        cursor.execute(
            "SELECT p.report_payload FROM CheckingRecord AS r "
            "JOIN CheckingReport AS p ON p.check_id = r.check_id "
            "WHERE r.check_id = %s AND r.student_id = %s LIMIT 1",
            (check_id, student_id),
        )
        row = cursor.fetchone()
    finally:
        _close(connection, cursor)
    if row is None:
        return None
    try:
        report = row[0] if isinstance(row[0], dict) else json.loads(row[0])
        if not _valid_report_payload(report):
            raise ValueError("Invalid report structure")
    except (TypeError, ValueError, UnicodeDecodeError) as error:
        raise SavedReportInvalid() from error
    return report
