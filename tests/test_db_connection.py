"""Read-only connection check for the current required CiteGuard tables."""

from contextlib import closing

import mysql.connector

from db import get_connection


# 核对当前必需表；Windows MySQL 可能显示小写名称。
EXPECTED_TABLES = {
    "StudentAccount",
    "PasswordResetToken",
    "CheckingRecord",
    "CheckingReport",
    "ExternalIdentity",
}


def main():
    """Read table names and report whether the expected schema is available."""
    try:
        with closing(get_connection()) as connection:
            with closing(connection.cursor()) as cursor:
                # Read table names without changing data or schema. / 只读取表名，不修改资料或结构。
                cursor.execute("SHOW TABLES")
                tables = {row[0] for row in cursor.fetchall()}
    except ValueError as error:
        print(f"Configuration incomplete: {error}")
        return 1
    except mysql.connector.Error:
        print("Database connection failed. Check MySQL service and .env credentials.")
        return 1

    print("Tables found: " + ", ".join(sorted(tables)))
    # Ignore table-name case on Windows MySQL. / 比对时忽略 Windows MySQL 表名的大小写。
    if not {name.casefold() for name in EXPECTED_TABLES}.issubset(
            {name.casefold() for name in tables}):
        print("Database table check failed: one or more required CiteGuard tables are missing.")
        return 1

    print("Database connection and table check passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
