"""농산물 직거래 관리 시스템 - Flask 웹 애플리케이션."""

import base64
from datetime import datetime
from io import BytesIO
import os

from flask import (
    Flask,
    Response,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
import pymysql
import qrcode
from werkzeug.middleware.proxy_fix import ProxyFix

from db import db_cursor, paginate
from validators import (
    FARM_CERT_STATUSES,
    MEMBER_GRADES,
    ORDER_STATUSES,
    PRODUCT_CATEGORIES,
    PRODUCT_STATUSES,
    REGION_LIST,
    validate_farm_form,
    validate_member_form,
    validate_order_create_form,
    validate_order_edit_form,
    validate_product_form,
)


app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
app.config["SECRET_KEY"] = os.getenv("FLASK_SECRET_KEY") or "farm-market-session-key"


# ---------------------------------------------------------------------------
# 템플릿 필터 & 공통 컨텍스트
# ---------------------------------------------------------------------------

@app.template_filter("won")
def format_won(value) -> str:
    if value is None:
        return "0원"
    return f"{int(value):,}원"


@app.template_filter("comma")
def format_comma(value) -> str:
    if value is None:
        return "0"
    return f"{int(value):,}"


@app.template_filter("dt")
def format_dt(value) -> str:
    if not value:
        return "-"
    if isinstance(value, str):
        return value[:16]
    return value.strftime("%Y-%m-%d %H:%M")


@app.context_processor
def inject_globals() -> dict:
    def page_url(page_num: int) -> str:
        args = request.args.to_dict(flat=True)
        args["page"] = str(page_num)
        return url_for(request.endpoint, **args)

    return {
        "PRODUCT_CATEGORIES": PRODUCT_CATEGORIES,
        "PRODUCT_STATUSES": PRODUCT_STATUSES,
        "FARM_CERT_STATUSES": FARM_CERT_STATUSES,
        "MEMBER_GRADES": MEMBER_GRADES,
        "ORDER_STATUSES": ORDER_STATUSES,
        "REGION_LIST": REGION_LIST,
        "page_url": page_url,
    }


def _generate_qr_png_bytes(target_url: str) -> bytes:
    """대상 URL을 담은 QR 코드 PNG 바이트를 생성한다."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(target_url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#1f5c3a", back_color="#ffffff")
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _parse_optional_int(raw: str | None) -> int | None:
    if not raw or not raw.strip():
        return None
    try:
        return int(raw.strip())
    except ValueError:
        return None


def _parse_optional_date(raw: str | None) -> str | None:
    if not raw or not raw.strip():
        return None
    val = raw.strip()
    try:
        datetime.strptime(val, "%Y-%m-%d")
        return val
    except ValueError:
        return None


def _get_page_params() -> tuple[int, int]:
    page = _parse_optional_int(request.args.get("page")) or 1
    per_page = _parse_optional_int(request.args.get("per_page")) or 10
    return max(1, page), per_page


def _build_like_clause(
    keyword: str,
    search_by: str,
    column_map: dict[str, str],
) -> tuple[str, list]:
    """키워드 및 검색 기준 드롭다운에 따라 안전한 LIKE 조건절을 생성한다."""
    if not keyword:
        return "", []
    # %, _ 를 일반 글자로 검색되도록 LIKE 와일드카드 이스케이프
    escaped = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    like_val = f"%{escaped}%"
    if search_by in column_map:
        col = column_map[search_by]
        return f"{col} LIKE %s", [like_val]

    # 전체 검색
    cols = list(column_map.values())
    or_parts = " OR ".join(f"{col} LIKE %s" for col in cols)
    return f"({or_parts})", [like_val] * len(cols)


# ---------------------------------------------------------------------------
# 헬스체크 & QR 이미지 엔드포인트
# ---------------------------------------------------------------------------

@app.route("/health")
def health():
    try:
        with db_cursor() as cursor:
            cursor.execute("SELECT 1 AS ok")
            cursor.fetchone()
        return jsonify({"status": "ok"}), 200
    except Exception as exc:
        return jsonify({"status": "error", "detail": str(exc)}), 500


@app.route("/qr.png")
def site_qr():
    site_url = request.url_root
    png_bytes = _generate_qr_png_bytes(site_url)
    return Response(
        png_bytes,
        mimetype="image/png",
        headers={"Cache-Control": "no-store"},
    )


# ---------------------------------------------------------------------------
# 대시보드 (첫 화면)
# ---------------------------------------------------------------------------

@app.route("/")
def dashboard():
    site_url = request.url_root
    qr_b64 = base64.b64encode(_generate_qr_png_bytes(site_url)).decode("ascii")

    with db_cursor() as cursor:
        cursor.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM farms) AS farm_count,
                (SELECT COUNT(*) FROM products) AS product_count,
                (SELECT COUNT(*) FROM members) AS member_count,
                (SELECT COUNT(*) FROM orders) AS order_count,
                (SELECT COALESCE(SUM(order_qty * unit_price), 0)
                   FROM orders WHERE order_status != 'CANCELLED') AS total_sales,
                (SELECT COUNT(*) FROM products WHERE status = 'ON_SALE') AS on_sale_count
            """
        )
        summary = cursor.fetchone()

        # 분류별 판매 금액 (취소 주문 제외, 모든 분류 포함)
        cursor.execute(
            """
            SELECT
                p.category,
                COUNT(DISTINCT p.product_id) AS product_cnt,
                COALESCE(SUM(CASE WHEN o.order_status != 'CANCELLED' THEN 1 ELSE 0 END), 0) AS order_cnt,
                COALESCE(SUM(CASE WHEN o.order_status != 'CANCELLED' THEN o.order_qty ELSE 0 END), 0) AS total_qty,
                COALESCE(SUM(CASE WHEN o.order_status != 'CANCELLED' THEN o.order_qty * o.unit_price ELSE 0 END), 0) AS sales_amount
            FROM products p
            LEFT JOIN orders o ON p.product_id = o.product_id
            GROUP BY p.category
            ORDER BY sales_amount DESC, p.category ASC
            """
        )
        category_rows = cursor.fetchall()
        max_cat_sales = max((int(r["sales_amount"]) for r in category_rows), default=0)

        # 최근 주문 내역 8건
        cursor.execute(
            """
            SELECT
                o.order_id,
                o.order_qty,
                o.unit_price,
                (o.order_qty * o.unit_price) AS total_amount,
                o.order_status,
                o.ordered_at,
                m.member_id,
                m.member_name,
                p.product_id,
                p.product_name,
                p.unit,
                f.farm_id,
                f.farm_name
            FROM orders o
            JOIN members m ON o.member_id = m.member_id
            JOIN products p ON o.product_id = p.product_id
            JOIN farms f ON p.farm_id = f.farm_id
            ORDER BY o.ordered_at DESC, o.order_id DESC
            LIMIT 8
            """
        )
        recent_orders = cursor.fetchall()

        # 재고 부족 / 품절 임박 상품
        cursor.execute(
            """
            SELECT p.product_id, p.product_name, p.stock_qty, p.status, p.unit, f.farm_name
            FROM products p
            JOIN farms f ON p.farm_id = f.farm_id
            WHERE p.status = 'SOLD_OUT' OR (p.status = 'ON_SALE' AND p.stock_qty <= 30)
            ORDER BY p.stock_qty ASC, p.product_id ASC
            LIMIT 5
            """
        )
        low_stock_products = cursor.fetchall()

    return render_template(
        "dashboard.html",
        active_nav="dashboard",
        summary=summary,
        category_rows=category_rows,
        max_cat_sales=max_cat_sales,
        recent_orders=recent_orders,
        low_stock_products=low_stock_products,
        site_url=site_url,
        qr_b64=qr_b64,
    )


# ---------------------------------------------------------------------------
# 1. 농가 (farms) CRUD
# ---------------------------------------------------------------------------

FARM_SEARCH_COLUMNS = {
    "farm_name": "f.farm_name",
    "owner_name": "f.owner_name",
    "phone": "f.phone",
    "address": "CONCAT(f.region, ' ', f.address)",
    "business_no": "f.business_no",
}


@app.route("/farms")
def farms_list():
    keyword = (request.args.get("keyword") or "").strip()
    search_by = (request.args.get("search_by") or "all").strip()
    region = (request.args.get("region") or "").strip()
    is_certified = (request.args.get("is_certified") or "").strip()
    page, per_page = _get_page_params()

    conditions: list[str] = []
    params: list = []

    like_sql, like_params = _build_like_clause(keyword, search_by, FARM_SEARCH_COLUMNS)
    if like_sql:
        conditions.append(like_sql)
        params.extend(like_params)

    if region:
        conditions.append("f.region = %s")
        params.append(region)

    if is_certified in ("0", "1"):
        conditions.append("f.is_certified = %s")
        params.append(int(is_certified))

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    with db_cursor() as cursor:
        cursor.execute(
            """
            SELECT
                COUNT(*) AS total,
                COALESCE(SUM(is_certified = 1), 0) AS certified_cnt,
                COALESCE(SUM(is_certified = 0), 0) AS normal_cnt
            FROM farms
            """
        )
        stats = cursor.fetchone()

        cursor.execute("SELECT DISTINCT region FROM farms ORDER BY region")
        db_regions = [row["region"] for row in cursor.fetchall()]

        cursor.execute(f"SELECT COUNT(*) AS cnt FROM farms f {where_sql}", params)
        total_count = int(cursor.fetchone()["cnt"])
        pg = paginate(total_count, page, per_page)

        cursor.execute(
            f"""
            SELECT
                f.*,
                COUNT(p.product_id) AS product_count
            FROM farms f
            LEFT JOIN products p ON f.farm_id = p.farm_id
            {where_sql}
            GROUP BY f.farm_id
            ORDER BY f.farm_id DESC
            LIMIT %s OFFSET %s
            """,
            [*params, pg["per_page"], pg["offset"]],
        )
        farms = cursor.fetchall()

    regions = sorted(set(REGION_LIST) | set(db_regions))
    return render_template(
        "farms/list.html",
        active_nav="farms",
        farms=farms,
        stats=stats,
        pg=pg,
        regions=regions,
        filters={
            "keyword": keyword,
            "search_by": search_by,
            "region": region,
            "is_certified": is_certified,
            "per_page": pg["per_page"],
        },
    )


@app.route("/farms/<int:farm_id>")
def farms_detail(farm_id: int):
    with db_cursor() as cursor:
        cursor.execute("SELECT * FROM farms WHERE farm_id = %s", (farm_id,))
        farm = cursor.fetchone()
        if not farm:
            abort(404)

        cursor.execute(
            """
            SELECT *
            FROM products
            WHERE farm_id = %s
            ORDER BY product_id DESC
            """,
            (farm_id,),
        )
        products = cursor.fetchall()

    return render_template(
        "farms/detail.html",
        active_nav="farms",
        farm=farm,
        products=products,
    )


@app.route("/farms/new", methods=["GET", "POST"])
def farms_new():
    form_data = {"is_certified": "1"}
    errors: dict[str, str] = {}

    if request.method == "POST":
        with db_cursor(commit=True) as cursor:
            cleaned, errors = validate_farm_form(request.form, cursor)
            if not errors:
                try:
                    cursor.execute(
                        """
                        INSERT INTO farms (
                            farm_name, owner_name, phone, region, address,
                            business_no, description, is_certified
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            cleaned["farm_name"],
                            cleaned["owner_name"],
                            cleaned["phone"],
                            cleaned["region"],
                            cleaned["address"],
                            cleaned["business_no"],
                            cleaned["description"],
                            cleaned["is_certified"],
                        ),
                    )
                    new_id = cursor.lastrowid
                    flash("새 농가가 등록되었습니다.", "success")
                    return redirect(url_for("farms_detail", farm_id=new_id))
                except pymysql.err.IntegrityError as exc:
                    if exc.args and exc.args[0] == 1062:
                        errors["form"] = "이미 등록된 연락처 또는 사업자번호입니다."
                    else:
                        errors["form"] = f"데이터베이스 저장 오류: {exc}"
            form_data = request.form.to_dict()

    return render_template(
        "farms/form.html",
        active_nav="farms",
        mode="create",
        farm=form_data,
        errors=errors,
    )


@app.route("/farms/<int:farm_id>/edit", methods=["GET", "POST"])
def farms_edit(farm_id: int):
    with db_cursor(commit=(request.method == "POST")) as cursor:
        cursor.execute("SELECT * FROM farms WHERE farm_id = %s", (farm_id,))
        existing = cursor.fetchone()
        if not existing:
            abort(404)

        errors: dict[str, str] = {}
        if request.method == "POST":
            cleaned, errors = validate_farm_form(request.form, cursor, farm_id=farm_id)
            if not errors:
                try:
                    cursor.execute(
                        """
                        UPDATE farms
                        SET farm_name = %s,
                            owner_name = %s,
                            phone = %s,
                            region = %s,
                            address = %s,
                            business_no = %s,
                            description = %s,
                            is_certified = %s
                        WHERE farm_id = %s
                        """,
                        (
                            cleaned["farm_name"],
                            cleaned["owner_name"],
                            cleaned["phone"],
                            cleaned["region"],
                            cleaned["address"],
                            cleaned["business_no"],
                            cleaned["description"],
                            cleaned["is_certified"],
                            farm_id,
                        ),
                    )
                    flash("농가 정보가 수정되었습니다.", "success")
                    return redirect(url_for("farms_detail", farm_id=farm_id))
                except pymysql.err.IntegrityError as exc:
                    if exc.args and exc.args[0] == 1062:
                        errors["form"] = "이미 등록된 연락처 또는 사업자번호입니다."
                    else:
                        errors["form"] = f"데이터베이스 수정 오류: {exc}"
            form_data = {**existing, **request.form.to_dict()}
        else:
            form_data = {
                **existing,
                "is_certified": str(existing["is_certified"]),
                "description": existing["description"] or "",
            }

    return render_template(
        "farms/form.html",
        active_nav="farms",
        mode="edit",
        farm=form_data,
        farm_id=farm_id,
        errors=errors,
    )


@app.route("/farms/<int:farm_id>/delete", methods=["GET", "POST"])
def farms_delete(farm_id: int):
    block_reason: str | None = None
    with db_cursor(commit=(request.method == "POST")) as cursor:
        cursor.execute("SELECT * FROM farms WHERE farm_id = %s", (farm_id,))
        farm = cursor.fetchone()
        if not farm:
            abort(404)

        cursor.execute(
            "SELECT COUNT(*) AS cnt FROM products WHERE farm_id = %s",
            (farm_id,),
        )
        child_count = int(cursor.fetchone()["cnt"])
        if child_count > 0:
            block_reason = (
                f"이 농가에 등록된 상품이 {child_count}건 있어 삭제할 수 없습니다 "
                "(외래키 ON DELETE RESTRICT 보호). 연결된 상품을 먼저 삭제하거나 상태를 변경해 주세요."
            )

        if request.method == "POST":
            if block_reason:
                return render_template(
                    "farms/delete.html",
                    active_nav="farms",
                    farm=farm,
                    child_count=child_count,
                    block_reason=block_reason,
                )
            try:
                cursor.execute("DELETE FROM farms WHERE farm_id = %s", (farm_id,))
                flash(f"농가 '{farm['farm_name']}'이(가) 삭제되었습니다.", "success")
                return redirect(url_for("farms_list"))
            except pymysql.err.IntegrityError as exc:
                if exc.args and exc.args[0] in (1451, 1217):
                    block_reason = (
                        "연결된 상품 데이터가 존재하여 삭제할 수 없습니다 "
                        "(외래키 ON DELETE RESTRICT 보호)."
                    )
                else:
                    block_reason = f"삭제 중 데이터베이스 오류가 발생했습니다: {exc}"

    return render_template(
        "farms/delete.html",
        active_nav="farms",
        farm=farm,
        child_count=child_count,
        block_reason=block_reason,
    )


# ---------------------------------------------------------------------------
# 2. 상품 (products) CRUD
# ---------------------------------------------------------------------------

PRODUCT_SEARCH_COLUMNS = {
    "product_name": "p.product_name",
    "origin": "p.origin",
    "farm_name": "f.farm_name",
}


@app.route("/products")
def products_list():
    keyword = (request.args.get("keyword") or "").strip()
    search_by = (request.args.get("search_by") or "all").strip()
    category = (request.args.get("category") or "").strip()
    status = (request.args.get("status") or "").strip()
    min_price_raw = (request.args.get("min_price") or "").strip()
    max_price_raw = (request.args.get("max_price") or "").strip()
    min_price = _parse_optional_int(min_price_raw)
    max_price = _parse_optional_int(max_price_raw)
    page, per_page = _get_page_params()

    if min_price_raw and min_price is None:
        flash("최소 가격은 숫자로 입력해 주세요.", "warning")
    if max_price_raw and max_price is None:
        flash("최대 가격은 숫자로 입력해 주세요.", "warning")

    conditions: list[str] = []
    params: list = []

    like_sql, like_params = _build_like_clause(keyword, search_by, PRODUCT_SEARCH_COLUMNS)
    if like_sql:
        conditions.append(like_sql)
        params.extend(like_params)

    if category in PRODUCT_CATEGORIES:
        conditions.append("p.category = %s")
        params.append(category)

    if status in PRODUCT_STATUSES:
        conditions.append("p.status = %s")
        params.append(status)

    if min_price is not None:
        conditions.append("p.price >= %s")
        params.append(min_price)

    if max_price is not None:
        conditions.append("p.price <= %s")
        params.append(max_price)

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    with db_cursor() as cursor:
        cursor.execute(
            """
            SELECT
                COUNT(*) AS total,
                COALESCE(SUM(status = 'ON_SALE'), 0) AS on_sale_cnt,
                COALESCE(SUM(status = 'SOLD_OUT'), 0) AS sold_out_cnt,
                COALESCE(SUM(status = 'HIDDEN'), 0) AS hidden_cnt
            FROM products
            """
        )
        stats = cursor.fetchone()

        cursor.execute(
            f"""
            SELECT COUNT(*) AS cnt
            FROM products p
            JOIN farms f ON p.farm_id = f.farm_id
            {where_sql}
            """,
            params,
        )
        total_count = int(cursor.fetchone()["cnt"])
        pg = paginate(total_count, page, per_page)

        cursor.execute(
            f"""
            SELECT
                p.*,
                f.farm_name,
                f.region AS farm_region
            FROM products p
            JOIN farms f ON p.farm_id = f.farm_id
            {where_sql}
            ORDER BY p.product_id DESC
            LIMIT %s OFFSET %s
            """,
            [*params, pg["per_page"], pg["offset"]],
        )
        products = cursor.fetchall()

    return render_template(
        "products/list.html",
        active_nav="products",
        products=products,
        stats=stats,
        pg=pg,
        filters={
            "keyword": keyword,
            "search_by": search_by,
            "category": category,
            "status": status,
            "min_price": min_price_raw if min_price is not None else "",
            "max_price": max_price_raw if max_price is not None else "",
            "per_page": pg["per_page"],
        },
    )


@app.route("/products/<int:product_id>")
def products_detail(product_id: int):
    with db_cursor() as cursor:
        cursor.execute(
            """
            SELECT
                p.*,
                f.farm_name,
                f.owner_name,
                f.phone AS farm_phone,
                f.region AS farm_region,
                f.address AS farm_address,
                f.is_certified AS farm_certified
            FROM products p
            JOIN farms f ON p.farm_id = f.farm_id
            WHERE p.product_id = %s
            """,
            (product_id,),
        )
        product = cursor.fetchone()
        if not product:
            abort(404)

        cursor.execute(
            """
            SELECT
                o.*,
                (o.order_qty * o.unit_price) AS total_amount,
                m.member_name,
                m.member_grade
            FROM orders o
            JOIN members m ON o.member_id = m.member_id
            WHERE o.product_id = %s
            ORDER BY o.ordered_at DESC, o.order_id DESC
            """,
            (product_id,),
        )
        orders = cursor.fetchall()

    return render_template(
        "products/detail.html",
        active_nav="products",
        product=product,
        orders=orders,
    )


@app.route("/products/new", methods=["GET", "POST"])
def products_new():
    form_data = {
        "farm_id": (request.args.get("farm_id") or "").strip(),
        "unit": "1kg",
        "stock_qty": "0",
        "status": "ON_SALE",
    }
    errors: dict[str, str] = {}

    with db_cursor(commit=(request.method == "POST")) as cursor:
        cursor.execute(
            "SELECT farm_id, farm_name, region FROM farms ORDER BY farm_name ASC"
        )
        farms = cursor.fetchall()

        if request.method == "POST":
            cleaned, errors = validate_product_form(request.form, cursor)
            if not errors:
                cursor.execute(
                    """
                    INSERT INTO products (
                        farm_id, product_name, category, origin, price,
                        unit, stock_qty, status, harvest_date, description
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        cleaned["farm_id"],
                        cleaned["product_name"],
                        cleaned["category"],
                        cleaned["origin"],
                        cleaned["price"],
                        cleaned["unit"],
                        cleaned["stock_qty"],
                        cleaned["status"],
                        cleaned["harvest_date"],
                        cleaned["description"],
                    ),
                )
                new_id = cursor.lastrowid
                flash("새 상품이 등록되었습니다.", "success")
                return redirect(url_for("products_detail", product_id=new_id))
            form_data = request.form.to_dict()

    return render_template(
        "products/form.html",
        active_nav="products",
        mode="create",
        product=form_data,
        farms=farms,
        errors=errors,
    )


@app.route("/products/<int:product_id>/edit", methods=["GET", "POST"])
def products_edit(product_id: int):
    with db_cursor(commit=(request.method == "POST")) as cursor:
        cursor.execute("SELECT * FROM products WHERE product_id = %s", (product_id,))
        existing = cursor.fetchone()
        if not existing:
            abort(404)

        cursor.execute(
            "SELECT farm_id, farm_name, region FROM farms ORDER BY farm_name ASC"
        )
        farms = cursor.fetchall()

        errors: dict[str, str] = {}
        if request.method == "POST":
            cleaned, errors = validate_product_form(request.form, cursor)
            if not errors:
                cursor.execute(
                    """
                    UPDATE products
                    SET farm_id = %s,
                        product_name = %s,
                        category = %s,
                        origin = %s,
                        price = %s,
                        unit = %s,
                        stock_qty = %s,
                        status = %s,
                        harvest_date = %s,
                        description = %s
                    WHERE product_id = %s
                    """,
                    (
                        cleaned["farm_id"],
                        cleaned["product_name"],
                        cleaned["category"],
                        cleaned["origin"],
                        cleaned["price"],
                        cleaned["unit"],
                        cleaned["stock_qty"],
                        cleaned["status"],
                        cleaned["harvest_date"],
                        cleaned["description"],
                        product_id,
                    ),
                )
                flash("상품 정보가 수정되었습니다.", "success")
                return redirect(url_for("products_detail", product_id=product_id))
            form_data = {**existing, **request.form.to_dict()}
        else:
            form_data = {
                **existing,
                "farm_id": str(existing["farm_id"]),
                "harvest_date": (
                    existing["harvest_date"].strftime("%Y-%m-%d")
                    if existing["harvest_date"]
                    else ""
                ),
                "description": existing["description"] or "",
            }

    return render_template(
        "products/form.html",
        active_nav="products",
        mode="edit",
        product=form_data,
        product_id=product_id,
        farms=farms,
        errors=errors,
    )


@app.route("/products/<int:product_id>/delete", methods=["GET", "POST"])
def products_delete(product_id: int):
    block_reason: str | None = None
    with db_cursor(commit=(request.method == "POST")) as cursor:
        cursor.execute(
            """
            SELECT p.*, f.farm_name
            FROM products p
            JOIN farms f ON p.farm_id = f.farm_id
            WHERE p.product_id = %s
            """,
            (product_id,),
        )
        product = cursor.fetchone()
        if not product:
            abort(404)

        cursor.execute(
            "SELECT COUNT(*) AS cnt FROM orders WHERE product_id = %s",
            (product_id,),
        )
        child_count = int(cursor.fetchone()["cnt"])
        if child_count > 0:
            block_reason = (
                f"이 상품에 대한 주문 내역이 {child_count}건 있어 삭제할 수 없습니다 "
                "(외래키 ON DELETE RESTRICT 보호). 대신 판매 상태를 '판매중지(HIDDEN)' 또는 '품절(SOLD_OUT)'로 변경해 주세요."
            )

        if request.method == "POST":
            if block_reason:
                return render_template(
                    "products/delete.html",
                    active_nav="products",
                    product=product,
                    child_count=child_count,
                    block_reason=block_reason,
                )
            try:
                cursor.execute("DELETE FROM products WHERE product_id = %s", (product_id,))
                flash(f"상품 '{product['product_name']}'이(가) 삭제되었습니다.", "success")
                return redirect(url_for("products_list"))
            except pymysql.err.IntegrityError as exc:
                if exc.args and exc.args[0] in (1451, 1217):
                    block_reason = (
                        "연결된 주문 내역이 존재하여 삭제할 수 없습니다 "
                        "(외래키 ON DELETE RESTRICT 보호)."
                    )
                else:
                    block_reason = f"삭제 중 데이터베이스 오류가 발생했습니다: {exc}"

    return render_template(
        "products/delete.html",
        active_nav="products",
        product=product,
        child_count=child_count,
        block_reason=block_reason,
    )


# ---------------------------------------------------------------------------
# 3. 회원 (members) CRUD
# ---------------------------------------------------------------------------

MEMBER_SEARCH_COLUMNS = {
    "member_name": "m.member_name",
    "email": "m.email",
    "phone": "m.phone",
    "address": "m.address",
}


@app.route("/members")
def members_list():
    keyword = (request.args.get("keyword") or "").strip()
    search_by = (request.args.get("search_by") or "all").strip()
    member_grade = (request.args.get("member_grade") or "").strip()
    page, per_page = _get_page_params()

    conditions: list[str] = []
    params: list = []

    like_sql, like_params = _build_like_clause(keyword, search_by, MEMBER_SEARCH_COLUMNS)
    if like_sql:
        conditions.append(like_sql)
        params.extend(like_params)

    if member_grade in MEMBER_GRADES:
        conditions.append("m.member_grade = %s")
        params.append(member_grade)

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    with db_cursor() as cursor:
        cursor.execute(
            """
            SELECT
                COUNT(*) AS total,
                COALESCE(SUM(member_grade = 'VIP'), 0) AS vip_cnt,
                COALESCE(SUM(member_grade = 'GENERAL'), 0) AS general_cnt,
                COALESCE(SUM(member_grade = 'DORMANT'), 0) AS dormant_cnt
            FROM members
            """
        )
        stats = cursor.fetchone()

        cursor.execute(f"SELECT COUNT(*) AS cnt FROM members m {where_sql}", params)
        total_count = int(cursor.fetchone()["cnt"])
        pg = paginate(total_count, page, per_page)

        cursor.execute(
            f"""
            SELECT
                m.*,
                COUNT(o.order_id) AS order_count
            FROM members m
            LEFT JOIN orders o ON m.member_id = o.member_id
            {where_sql}
            GROUP BY m.member_id
            ORDER BY m.member_id DESC
            LIMIT %s OFFSET %s
            """,
            [*params, pg["per_page"], pg["offset"]],
        )
        members = cursor.fetchall()

    return render_template(
        "members/list.html",
        active_nav="members",
        members=members,
        stats=stats,
        pg=pg,
        filters={
            "keyword": keyword,
            "search_by": search_by,
            "member_grade": member_grade,
            "per_page": pg["per_page"],
        },
    )


@app.route("/members/<int:member_id>")
def members_detail(member_id: int):
    with db_cursor() as cursor:
        cursor.execute("SELECT * FROM members WHERE member_id = %s", (member_id,))
        member = cursor.fetchone()
        if not member:
            abort(404)

        cursor.execute(
            """
            SELECT
                o.*,
                (o.order_qty * o.unit_price) AS total_amount,
                p.product_name,
                p.unit,
                f.farm_id,
                f.farm_name
            FROM orders o
            JOIN products p ON o.product_id = p.product_id
            JOIN farms f ON p.farm_id = f.farm_id
            WHERE o.member_id = %s
            ORDER BY o.ordered_at DESC, o.order_id DESC
            """,
            (member_id,),
        )
        orders = cursor.fetchall()

        total_spent = sum(
            int(o["total_amount"])
            for o in orders
            if o["order_status"] != "CANCELLED"
        )

    return render_template(
        "members/detail.html",
        active_nav="members",
        member=member,
        orders=orders,
        total_spent=total_spent,
    )


@app.route("/members/new", methods=["GET", "POST"])
def members_new():
    form_data = {"member_grade": "GENERAL", "points": "0"}
    errors: dict[str, str] = {}

    if request.method == "POST":
        with db_cursor(commit=True) as cursor:
            cleaned, errors = validate_member_form(request.form, cursor)
            if not errors:
                try:
                    cursor.execute(
                        """
                        INSERT INTO members (
                            member_name, email, phone, address, member_grade, points
                        ) VALUES (%s, %s, %s, %s, %s, %s)
                        """,
                        (
                            cleaned["member_name"],
                            cleaned["email"],
                            cleaned["phone"],
                            cleaned["address"],
                            cleaned["member_grade"],
                            cleaned["points"],
                        ),
                    )
                    new_id = cursor.lastrowid
                    flash("새 회원이 등록되었습니다.", "success")
                    return redirect(url_for("members_detail", member_id=new_id))
                except pymysql.err.IntegrityError as exc:
                    if exc.args and exc.args[0] == 1062:
                        errors["form"] = "이미 등록된 이메일 또는 휴대전화 번호입니다."
                    else:
                        errors["form"] = f"데이터베이스 저장 오류: {exc}"
            form_data = request.form.to_dict()

    return render_template(
        "members/form.html",
        active_nav="members",
        mode="create",
        member=form_data,
        errors=errors,
    )


@app.route("/members/<int:member_id>/edit", methods=["GET", "POST"])
def members_edit(member_id: int):
    with db_cursor(commit=(request.method == "POST")) as cursor:
        cursor.execute("SELECT * FROM members WHERE member_id = %s", (member_id,))
        existing = cursor.fetchone()
        if not existing:
            abort(404)

        errors: dict[str, str] = {}
        if request.method == "POST":
            cleaned, errors = validate_member_form(
                request.form, cursor, member_id=member_id
            )
            if not errors:
                try:
                    cursor.execute(
                        """
                        UPDATE members
                        SET member_name = %s,
                            email = %s,
                            phone = %s,
                            address = %s,
                            member_grade = %s,
                            points = %s
                        WHERE member_id = %s
                        """,
                        (
                            cleaned["member_name"],
                            cleaned["email"],
                            cleaned["phone"],
                            cleaned["address"],
                            cleaned["member_grade"],
                            cleaned["points"],
                            member_id,
                        ),
                    )
                    flash("회원 정보가 수정되었습니다.", "success")
                    return redirect(url_for("members_detail", member_id=member_id))
                except pymysql.err.IntegrityError as exc:
                    if exc.args and exc.args[0] == 1062:
                        errors["form"] = "이미 등록된 이메일 또는 휴대전화 번호입니다."
                    else:
                        errors["form"] = f"데이터베이스 수정 오류: {exc}"
            form_data = {**existing, **request.form.to_dict()}
        else:
            form_data = dict(existing)

    return render_template(
        "members/form.html",
        active_nav="members",
        mode="edit",
        member=form_data,
        member_id=member_id,
        errors=errors,
    )


@app.route("/members/<int:member_id>/delete", methods=["GET", "POST"])
def members_delete(member_id: int):
    block_reason: str | None = None
    with db_cursor(commit=(request.method == "POST")) as cursor:
        cursor.execute("SELECT * FROM members WHERE member_id = %s", (member_id,))
        member = cursor.fetchone()
        if not member:
            abort(404)

        cursor.execute(
            "SELECT COUNT(*) AS cnt FROM orders WHERE member_id = %s",
            (member_id,),
        )
        child_count = int(cursor.fetchone()["cnt"])
        if child_count > 0:
            block_reason = (
                f"이 회원의 주문 내역이 {child_count}건 있어 삭제할 수 없습니다 "
                "(외래키 ON DELETE RESTRICT 보호). 대신 회원 등급을 '휴면(DORMANT)'으로 변경해 주세요."
            )

        if request.method == "POST":
            if block_reason:
                return render_template(
                    "members/delete.html",
                    active_nav="members",
                    member=member,
                    child_count=child_count,
                    block_reason=block_reason,
                )
            try:
                cursor.execute("DELETE FROM members WHERE member_id = %s", (member_id,))
                flash(f"회원 '{member['member_name']}'이(가) 삭제되었습니다.", "success")
                return redirect(url_for("members_list"))
            except pymysql.err.IntegrityError as exc:
                if exc.args and exc.args[0] in (1451, 1217):
                    block_reason = (
                        "연결된 주문 내역이 존재하여 삭제할 수 없습니다 "
                        "(외래키 ON DELETE RESTRICT 보호)."
                    )
                else:
                    block_reason = f"삭제 중 데이터베이스 오류가 발생했습니다: {exc}"

    return render_template(
        "members/delete.html",
        active_nav="members",
        member=member,
        child_count=child_count,
        block_reason=block_reason,
    )


# ---------------------------------------------------------------------------
# 4. 주문 (orders) CRUD + 재고 차감 트랜잭션
# ---------------------------------------------------------------------------

ORDER_SEARCH_COLUMNS = {
    "member_name": "m.member_name",
    "product_name": "p.product_name",
    "farm_name": "f.farm_name",
    "receiver_name": "o.receiver_name",
    "shipping_address": "o.shipping_address",
}


@app.route("/orders")
def orders_list():
    keyword = (request.args.get("keyword") or "").strip()
    search_by = (request.args.get("search_by") or "all").strip()
    order_status = (request.args.get("order_status") or "").strip()
    date_from_raw = (request.args.get("date_from") or "").strip()
    date_to_raw = (request.args.get("date_to") or "").strip()
    date_from = _parse_optional_date(date_from_raw)
    date_to = _parse_optional_date(date_to_raw)
    page, per_page = _get_page_params()

    if date_from_raw and date_from is None:
        flash("시작일 형식이 올바르지 않습니다 (YYYY-MM-DD).", "warning")
    if date_to_raw and date_to is None:
        flash("종료일 형식이 올바르지 않습니다 (YYYY-MM-DD).", "warning")

    conditions: list[str] = []
    params: list = []

    like_sql, like_params = _build_like_clause(keyword, search_by, ORDER_SEARCH_COLUMNS)
    if like_sql:
        conditions.append(like_sql)
        params.extend(like_params)

    if order_status in ORDER_STATUSES:
        conditions.append("o.order_status = %s")
        params.append(order_status)

    if date_from:
        conditions.append("o.ordered_at >= %s")
        params.append(f"{date_from} 00:00:00")

    if date_to:
        conditions.append("o.ordered_at <= %s")
        params.append(f"{date_to} 23:59:59")

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    with db_cursor() as cursor:
        cursor.execute(
            """
            SELECT
                COUNT(*) AS total,
                COALESCE(SUM(order_status = 'ORDERED'), 0) AS ordered_cnt,
                COALESCE(SUM(order_status = 'PREPARING'), 0) AS preparing_cnt,
                COALESCE(SUM(order_status = 'SHIPPING'), 0) AS shipping_cnt,
                COALESCE(SUM(order_status = 'DELIVERED'), 0) AS delivered_cnt,
                COALESCE(SUM(order_status = 'CANCELLED'), 0) AS cancelled_cnt
            FROM orders
            """
        )
        stats = cursor.fetchone()

        cursor.execute(
            f"""
            SELECT COUNT(*) AS cnt
            FROM orders o
            JOIN members m ON o.member_id = m.member_id
            JOIN products p ON o.product_id = p.product_id
            JOIN farms f ON p.farm_id = f.farm_id
            {where_sql}
            """,
            params,
        )
        total_count = int(cursor.fetchone()["cnt"])
        pg = paginate(total_count, page, per_page)

        cursor.execute(
            f"""
            SELECT
                o.*,
                (o.order_qty * o.unit_price) AS total_amount,
                m.member_name,
                m.member_grade,
                p.product_name,
                p.unit,
                f.farm_id,
                f.farm_name
            FROM orders o
            JOIN members m ON o.member_id = m.member_id
            JOIN products p ON o.product_id = p.product_id
            JOIN farms f ON p.farm_id = f.farm_id
            {where_sql}
            ORDER BY o.ordered_at DESC, o.order_id DESC
            LIMIT %s OFFSET %s
            """,
            [*params, pg["per_page"], pg["offset"]],
        )
        orders = cursor.fetchall()

    return render_template(
        "orders/list.html",
        active_nav="orders",
        orders=orders,
        stats=stats,
        pg=pg,
        filters={
            "keyword": keyword,
            "search_by": search_by,
            "order_status": order_status,
            "date_from": date_from or "",
            "date_to": date_to or "",
            "per_page": pg["per_page"],
        },
    )


@app.route("/orders/<int:order_id>")
def orders_detail(order_id: int):
    with db_cursor() as cursor:
        cursor.execute(
            """
            SELECT
                o.*,
                (o.order_qty * o.unit_price) AS total_amount,
                m.member_name,
                m.email AS member_email,
                m.phone AS member_phone,
                m.member_grade,
                p.product_name,
                p.category,
                p.origin,
                p.unit,
                p.price AS current_price,
                p.stock_qty AS current_stock,
                f.farm_id,
                f.farm_name,
                f.region AS farm_region,
                f.phone AS farm_phone
            FROM orders o
            JOIN members m ON o.member_id = m.member_id
            JOIN products p ON o.product_id = p.product_id
            JOIN farms f ON p.farm_id = f.farm_id
            WHERE o.order_id = %s
            """,
            (order_id,),
        )
        order = cursor.fetchone()
        if not order:
            abort(404)

    return render_template(
        "orders/detail.html",
        active_nav="orders",
        order=order,
    )


def _fetch_order_form_options(cursor) -> tuple[list[dict], list[dict]]:
    cursor.execute(
        """
        SELECT member_id, member_name, phone, address, member_grade
        FROM members
        ORDER BY member_name ASC, member_id ASC
        """
    )
    members = cursor.fetchall()

    cursor.execute(
        """
        SELECT p.product_id, p.product_name, p.price, p.unit, p.stock_qty, p.status, f.farm_name
        FROM products p
        JOIN farms f ON p.farm_id = f.farm_id
        ORDER BY
            CASE WHEN p.status = 'ON_SALE' THEN 0 ELSE 1 END,
            p.product_name ASC
        """
    )
    products = cursor.fetchall()
    return members, products


@app.route("/orders/new", methods=["GET", "POST"])
def orders_new():
    form_data = {
        "order_qty": "1",
        "member_id": (request.args.get("member_id") or "").strip(),
        "product_id": (request.args.get("product_id") or "").strip(),
    }
    errors: dict[str, str] = {}

    with db_cursor(commit=(request.method == "POST")) as cursor:
        members, products = _fetch_order_form_options(cursor)

        if request.method == "GET" and form_data["member_id"]:
            for m in members:
                if str(m["member_id"]) == form_data["member_id"]:
                    form_data["receiver_name"] = m["member_name"]
                    form_data["receiver_phone"] = m["phone"]
                    form_data["shipping_address"] = m["address"]
                    break

        if request.method == "POST":
            cleaned, errors = validate_order_create_form(request.form)

            if not errors:
                # 트랜잭션 내 회원 검증 + 상품 행 잠금(FOR UPDATE) + 재고/상태 검증 + 단가 스냅샷 + 재고 차감
                cursor.execute(
                    "SELECT member_id FROM members WHERE member_id = %s",
                    (cleaned["member_id"],),
                )
                if not cursor.fetchone():
                    errors["member_id"] = "존재하지 않는 회원입니다."

                cursor.execute(
                    """
                    SELECT product_id, product_name, price, stock_qty, status
                    FROM products
                    WHERE product_id = %s
                    FOR UPDATE
                    """,
                    (cleaned["product_id"],),
                )
                product = cursor.fetchone()
                if not product:
                    errors["product_id"] = "존재하지 않는 상품입니다."
                elif product["status"] == "SOLD_OUT":
                    errors["product_id"] = "품절된 상품은 주문할 수 없습니다."
                elif product["status"] == "HIDDEN":
                    errors["product_id"] = "판매중지된 상품은 주문할 수 없습니다."
                elif int(product["stock_qty"]) < int(cleaned["order_qty"]):
                    errors["order_qty"] = (
                        f"재고 수량({product['stock_qty']}개)보다 많이 주문할 수 없습니다."
                    )

                if not errors:
                    unit_price = int(product["price"])
                    qty = int(cleaned["order_qty"])
                    new_stock = int(product["stock_qty"]) - qty
                    new_status = "SOLD_OUT" if new_stock == 0 else product["status"]

                    cursor.execute(
                        """
                        INSERT INTO orders (
                            member_id, product_id, order_qty, unit_price, order_status,
                            receiver_name, receiver_phone, shipping_address, delivery_memo
                        ) VALUES (%s, %s, %s, %s, 'ORDERED', %s, %s, %s, %s)
                        """,
                        (
                            cleaned["member_id"],
                            cleaned["product_id"],
                            qty,
                            unit_price,
                            cleaned["receiver_name"],
                            cleaned["receiver_phone"],
                            cleaned["shipping_address"],
                            cleaned["delivery_memo"],
                        ),
                    )
                    new_order_id = cursor.lastrowid

                    cursor.execute(
                        """
                        UPDATE products
                        SET stock_qty = %s,
                            status = %s
                        WHERE product_id = %s
                        """,
                        (new_stock, new_status, cleaned["product_id"]),
                    )
                    flash(
                        f"주문(#{new_order_id})이 등록되었으며 상품 재고가 {qty}개 차감되었습니다.",
                        "success",
                    )
                    return redirect(url_for("orders_detail", order_id=new_order_id))

            form_data = request.form.to_dict()

    return render_template(
        "orders/form.html",
        active_nav="orders",
        mode="create",
        order=form_data,
        members=members,
        products=products,
        errors=errors,
    )


@app.route("/orders/<int:order_id>/edit", methods=["GET", "POST"])
def orders_edit(order_id: int):
    with db_cursor(commit=(request.method == "POST")) as cursor:
        cursor.execute(
            """
            SELECT
                o.*,
                m.member_name,
                p.product_name,
                p.unit,
                p.stock_qty AS product_stock,
                p.status AS product_status,
                f.farm_name
            FROM orders o
            JOIN members m ON o.member_id = m.member_id
            JOIN products p ON o.product_id = p.product_id
            JOIN farms f ON p.farm_id = f.farm_id
            WHERE o.order_id = %s
            FOR UPDATE
            """,
            (order_id,),
        )
        existing = cursor.fetchone()
        if not existing:
            abort(404)

        errors: dict[str, str] = {}
        if request.method == "POST":
            cleaned, errors = validate_order_edit_form(request.form)
            if not errors:
                cursor.execute(
                    """
                    SELECT product_id, stock_qty, status
                    FROM products
                    WHERE product_id = %s
                    FOR UPDATE
                    """,
                    (existing["product_id"],),
                )
                product = cursor.fetchone()

                old_qty = int(existing["order_qty"])
                new_qty = int(cleaned["order_qty"])
                old_status = existing["order_status"]
                new_status = cleaned["order_status"]

                # 주문 상태는 정해진 흐름으로만 변경 (배송완료·주문취소는 최종 상태)
                allowed_next = {
                    "ORDERED": {"PREPARING", "SHIPPING", "DELIVERED", "CANCELLED"},
                    "PREPARING": {"SHIPPING", "DELIVERED", "CANCELLED"},
                    "SHIPPING": {"DELIVERED"},
                    "DELIVERED": set(),
                    "CANCELLED": set(),
                }
                if new_status != old_status and new_status not in allowed_next.get(old_status, set()):
                    errors["order_status"] = (
                        f"'{ORDER_STATUSES.get(old_status, {}).get('label', old_status)}' 상태에서 "
                        f"'{ORDER_STATUSES.get(new_status, {}).get('label', new_status)}' 상태로 변경할 수 없습니다."
                    )

                old_effective = 0 if old_status == "CANCELLED" else old_qty
                new_effective = 0 if new_status == "CANCELLED" else new_qty
                stock_delta = new_effective - old_effective

                if stock_delta > 0 and int(product["stock_qty"]) < stock_delta:
                    errors["order_qty"] = (
                        f"상품 재고가 부족합니다. (현재 남은 재고: {product['stock_qty']}개, "
                        f"추가 필요 수량: {stock_delta}개)"
                    )

                if not errors:
                    new_stock = int(product["stock_qty"]) - stock_delta
                    new_prod_status = product["status"]
                    if new_stock == 0 and new_prod_status == "ON_SALE":
                        new_prod_status = "SOLD_OUT"
                    elif new_stock > 0 and new_prod_status == "SOLD_OUT":
                        new_prod_status = "ON_SALE"

                    cursor.execute(
                        """
                        UPDATE products
                        SET stock_qty = %s,
                            status = %s
                        WHERE product_id = %s
                        """,
                        (new_stock, new_prod_status, existing["product_id"]),
                    )
                    cursor.execute(
                        """
                        UPDATE orders
                        SET order_qty = %s,
                            order_status = %s,
                            receiver_name = %s,
                            receiver_phone = %s,
                            shipping_address = %s,
                            delivery_memo = %s
                        WHERE order_id = %s
                        """,
                        (
                            new_qty,
                            new_status,
                            cleaned["receiver_name"],
                            cleaned["receiver_phone"],
                            cleaned["shipping_address"],
                            cleaned["delivery_memo"],
                            order_id,
                        ),
                    )
                    flash("주문 정보가 수정되었습니다.", "success")
                    return redirect(url_for("orders_detail", order_id=order_id))

            form_data = {**existing, **request.form.to_dict()}
        else:
            form_data = {
                **existing,
                "delivery_memo": existing["delivery_memo"] or "",
            }

    return render_template(
        "orders/form.html",
        active_nav="orders",
        mode="edit",
        order=form_data,
        order_id=order_id,
        errors=errors,
    )


@app.route("/orders/<int:order_id>/delete", methods=["GET", "POST"])
def orders_delete(order_id: int):
    with db_cursor(commit=(request.method == "POST")) as cursor:
        cursor.execute(
            """
            SELECT
                o.*,
                (o.order_qty * o.unit_price) AS total_amount,
                m.member_name,
                p.product_name,
                f.farm_name
            FROM orders o
            JOIN members m ON o.member_id = m.member_id
            JOIN products p ON o.product_id = p.product_id
            JOIN farms f ON p.farm_id = f.farm_id
            WHERE o.order_id = %s
            """,
            (order_id,),
        )
        order = cursor.fetchone()
        if not order:
            abort(404)

        if request.method == "POST":
            # 취소 상태가 아닌 주문을 삭제할 때는 차감했던 재고를 원복
            if order["order_status"] != "CANCELLED":
                cursor.execute(
                    "SELECT stock_qty, status FROM products WHERE product_id = %s FOR UPDATE",
                    (order["product_id"],),
                )
                product = cursor.fetchone()
                if product:
                    restored_stock = int(product["stock_qty"]) + int(order["order_qty"])
                    restored_status = (
                        "ON_SALE"
                        if product["status"] == "SOLD_OUT" and restored_stock > 0
                        else product["status"]
                    )
                    cursor.execute(
                        "UPDATE products SET stock_qty = %s, status = %s WHERE product_id = %s",
                        (restored_stock, restored_status, order["product_id"]),
                    )

            cursor.execute("DELETE FROM orders WHERE order_id = %s", (order_id,))
            flash(f"주문(#{order_id})이 삭제되었습니다.", "success")
            return redirect(url_for("orders_list"))

    return render_template(
        "orders/delete.html",
        active_nav="orders",
        order=order,
    )


# ---------------------------------------------------------------------------
# 오류 페이지 핸들러
# ---------------------------------------------------------------------------

@app.errorhandler(404)
def page_not_found(_err):
    return render_template("error.html", code=404, message="요청하신 페이지를 찾을 수 없습니다."), 404


@app.errorhandler(500)
def internal_error(_err):
    return render_template("error.html", code=500, message="서버 처리 중 오류가 발생했습니다."), 500


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=os.getenv("FLASK_DEBUG") == "1")
