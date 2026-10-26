"""Read-only connection check for the four existing CiteGuard tables."""

from contextlib import closing

import mysql.connector

from db import get_connection


# Check the four existing tables; Windows MySQL may show lowercase names. / 检查现有四张表；Windows MySQL 可能显示小写名称。
EXPECTED_TABLES = {
    "StudentAccount",
    "PasswordResetToken",
    "CheckingRecord",
    "CheckingReport",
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
    if {name.casefold() for name in tables} != {
        name.casefold() for name in EXPECTED_TABLES
    }:
        print("Database table check failed: expected the four CiteGuard tables.")
        return 1

    print("Database connection and table check passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
