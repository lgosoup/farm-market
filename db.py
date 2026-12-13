"""TiDB Cloud 데이터베이스 연결 및 페이지네이션 유틸리티 모듈."""

from contextlib import contextmanager
import math
import os
from pathlib import Path
from typing import Iterator

import certifi
from dotenv import load_dotenv
import pymysql
from pymysql.cursors import DictCursor


BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"

REQUIRED_ENV_VARS = (
    "TIDB_HOST",
    "TIDB_PORT",
    "TIDB_USER",
    "TIDB_PASSWORD",
    "TIDB_DATABASE",
)


def _load_db_config() -> dict:
    """환경변수(.env 포함)에서 TiDB Cloud 접속 정보를 읽는다. 기본값은 두지 않는다."""
    if ENV_PATH.exists():
        load_dotenv(ENV_PATH)

    config: dict[str, str] = {}
    missing: list[str] = []
    for key in REQUIRED_ENV_VARS:
        val = os.getenv(key)
        if val is None or val.strip() == "":
            missing.append(key)
        else:
            config[key] = val.strip()

    if missing:
        raise RuntimeError(
            f"필수 데이터베이스 환경변수가 설정되지 않았습니다: {', '.join(missing)}"
        )

    try:
        port = int(config["TIDB_PORT"])
        if port <= 0 or port > 65535:
            raise ValueError
    except ValueError as exc:
        raise RuntimeError("TIDB_PORT 환경변수는 1~65535 범위의 정수여야 합니다.") from exc

    return {
        "host": config["TIDB_HOST"],
        "port": port,
        "user": config["TIDB_USER"],
        "password": config["TIDB_PASSWORD"],
        "database": config["TIDB_DATABASE"],
    }


def get_connection() -> pymysql.connections.Connection:
    """TiDB Cloud에 TLS 암호화 연결을 생성하여 반환한다."""
    cfg = _load_db_config()
    return pymysql.connect(
        host=cfg["host"],
        port=cfg["port"],
        user=cfg["user"],
        password=cfg["password"],
        database=cfg["database"],
        charset="utf8mb4",
        ssl={"ca": certifi.where()},
        init_command="SET time_zone = '+09:00'",  # 등록일시·주문일시를 한국 시간(KST)으로 기록
        cursorclass=DictCursor,
        autocommit=False,
        connect_timeout=10,
        read_timeout=30,
        write_timeout=30,
    )


@contextmanager
def db_cursor(commit: bool = False) -> Iterator[DictCursor]:
    """DB 커서를 컨텍스트 매니저로 제공하고 종료 시 안전하게 커밋/롤백/해제한다."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        yield cursor
        if commit:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


def paginate(total_count: int, page: int, per_page: int) -> dict:
    """목록 페이지네이션 메타데이터를 계산한다."""
    allowed_per_page = (5, 10, 20, 50)
    if per_page not in allowed_per_page:
        per_page = 10

    total_pages = max(1, math.ceil(total_count / per_page)) if total_count > 0 else 1
    current_page = max(1, min(page, total_pages))
    offset = (current_page - 1) * per_page

    start_page = max(1, current_page - 2)
    end_page = min(total_pages, start_page + 4)
    start_page = max(1, end_page - 4)

    return {
        "total_count": total_count,
        "page": current_page,
        "per_page": per_page,
        "total_pages": total_pages,
        "offset": offset,
        "has_prev": current_page > 1,
        "has_next": current_page < total_pages,
        "prev_page": current_page - 1,
        "next_page": current_page + 1,
        "pages": list(range(start_page, end_page + 1)),
        "allowed_per_page": allowed_per_page,
    }
