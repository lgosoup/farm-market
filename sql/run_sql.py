"""TiDB Cloud에 TLS로 접속해 sql/farm_market.sql을 실행하고 구축 결과를 확인하는 스크립트."""

from pathlib import Path
import os
import sys

import certifi
from dotenv import load_dotenv
import pymysql


BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"
SQL_PATH = Path(__file__).resolve().parent / "farm_market.sql"


def split_sql_statements(sql_text: str) -> list[str]:
    """주석(-- , /* */)과 문자열 리터럴을 고려하여 SQL 문을 세미콜론 기준으로 분리한다."""
    statements: list[str] = []
    buf: list[str] = []
    i = 0
    n = len(sql_text)
    in_single_quote = False
    in_double_quote = False
    in_line_comment = False
    in_block_comment = False

    while i < n:
        ch = sql_text[i]
        nxt = sql_text[i + 1] if i + 1 < n else ""

        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
                buf.append(ch)
            i += 1
            continue

        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
            else:
                i += 1
            continue

        if in_single_quote:
            buf.append(ch)
            if ch == "\\" and nxt:
                buf.append(nxt)
                i += 2
                continue
            if ch == "'" and nxt == "'":
                buf.append(nxt)
                i += 2
                continue
            if ch == "'":
                in_single_quote = False
            i += 1
            continue

        if in_double_quote:
            buf.append(ch)
            if ch == "\\" and nxt:
                buf.append(nxt)
                i += 2
                continue
            if ch == '"':
                in_double_quote = False
            i += 1
            continue

        if ch == "-" and nxt == "-":
            in_line_comment = True
            i += 2
            continue

        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue

        if ch == "'":
            in_single_quote = True
            buf.append(ch)
            i += 1
            continue

        if ch == '"':
            in_double_quote = True
            buf.append(ch)
            i += 1
            continue

        if ch == ";":
            stmt = "".join(buf).strip()
            if stmt:
                statements.append(stmt)
            buf.clear()
            i += 1
            continue

        buf.append(ch)
        i += 1

    tail = "".join(buf).strip()
    if tail:
        statements.append(tail)

    return statements


def get_connection(use_database: bool = False) -> pymysql.connections.Connection:
    """환경변수(.env)에서 접속 정보를 읽어 TiDB Cloud에 TLS로 연결한다."""
    load_dotenv(ENV_PATH)

    host = os.getenv("TIDB_HOST")
    port = int(os.getenv("TIDB_PORT", "4000"))
    user = os.getenv("TIDB_USER")
    password = os.getenv("TIDB_PASSWORD")
    database = os.getenv("TIDB_DATABASE")

    missing = [
        key
        for key, val in [
            ("TIDB_HOST", host),
            ("TIDB_USER", user),
            ("TIDB_PASSWORD", password),
            ("TIDB_DATABASE", database),
        ]
        if not val
    ]
    if missing:
        raise RuntimeError(f".env 파일에 필수 접속 정보가 누락되었습니다: {', '.join(missing)}")

    connect_kwargs = {
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "charset": "utf8mb4",
        "ssl": {"ca": certifi.where()},
        "autocommit": False,
    }
    if use_database:
        connect_kwargs["database"] = database

    return pymysql.connect(**connect_kwargs)


def execute_sql_file(sql_path: Path) -> None:
    """SQL 파일을 읽어 문장 단위로 실행하고 기본 구축 상태를 출력한다."""
    sql_text = sql_path.read_text(encoding="utf-8")
    statements = split_sql_statements(sql_text)

    conn = get_connection(use_database=False)
    try:
        with conn.cursor() as cursor:
            print(f"[INFO] TiDB Cloud TLS 접속 성공 (실행할 SQL 문: {len(statements)}개)")
            for idx, stmt in enumerate(statements, start=1):
                first_line = stmt.splitlines()[0].strip()
                cursor.execute(stmt)
                print(f"  [{idx:02d}/{len(statements):02d}] OK: {first_line[:70]}")
            conn.commit()
            print("[INFO] 모든 SQL 실행 및 커밋 완료")

            target_db = os.getenv("TIDB_DATABASE")
            cursor.execute(f"USE `{target_db}`")
            cursor.execute("SHOW TABLES")
            tables = [row[0] for row in cursor.fetchall()]
            print(f"\n[VERIFY] Database `{target_db}` 테이블 목록 ({len(tables)}개): {tables}")
            for table in tables:
                cursor.execute(f"SELECT COUNT(*) FROM `{table}`")
                cnt = cursor.fetchone()[0]
                print(f"  - {table}: {cnt}건")
    finally:
        conn.close()


def main() -> int:
    if not SQL_PATH.exists():
        print(f"[ERROR] SQL 파일을 찾을 수 없습니다: {SQL_PATH}", file=sys.stderr)
        return 1

    try:
        execute_sql_file(SQL_PATH)
        return 0
    except Exception as exc:
        print(f"[ERROR] 실행 실패: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
