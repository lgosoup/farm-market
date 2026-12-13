"""도메인 상수, 상태 배지 매핑 및 서버측 입력값 유효성 검증 모듈."""

from datetime import datetime
import re
from typing import Any


PRODUCT_CATEGORIES = (
    "과일",
    "채소",
    "곡류",
    "버섯/나물",
    "축산/계란",
    "가공식품",
)

PRODUCT_STATUSES = {
    "ON_SALE": {"label": "판매중", "badge": "badge-success"},
    "SOLD_OUT": {"label": "품절", "badge": "badge-danger"},
    "HIDDEN": {"label": "판매중지", "badge": "badge-muted"},
}

FARM_CERT_STATUSES = {
    1: {"label": "친환경/GAP 인증", "badge": "badge-success"},
    0: {"label": "일반", "badge": "badge-muted"},
}

MEMBER_GRADES = {
    "VIP": {"label": "VIP", "badge": "badge-accent"},
    "GENERAL": {"label": "일반", "badge": "badge-info"},
    "DORMANT": {"label": "휴면", "badge": "badge-muted"},
}

ORDER_STATUSES = {
    "ORDERED": {"label": "주문접수", "badge": "badge-info"},
    "PREPARING": {"label": "상품준비중", "badge": "badge-warning"},
    "SHIPPING": {"label": "배송중", "badge": "badge-accent"},
    "DELIVERED": {"label": "배송완료", "badge": "badge-success"},
    "CANCELLED": {"label": "주문취소", "badge": "badge-danger"},
}

REGION_LIST = (
    "서울특별시",
    "부산광역시",
    "대구광역시",
    "인천광역시",
    "광주광역시",
    "대전광역시",
    "울산광역시",
    "세종특별자치시",
    "경기도",
    "강원특별자치도",
    "충청북도",
    "충청남도",
    "전북특별자치도",
    "전라남도",
    "경상북도",
    "경상남도",
    "제주특별자치도",
)

PHONE_RE = re.compile(r"^0\d{1,2}-\d{3,4}-\d{4}$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
BUSINESS_NO_RE = re.compile(r"^\d{3}-\d{2}-\d{5}$")


def _clean(val: Any) -> str:
    return (val or "").strip() if isinstance(val, str) else str(val or "").strip()


def _check_required_text(
    errors: dict[str, str],
    field: str,
    value: str,
    label: str,
    max_len: int,
) -> None:
    if not value:
        errors[field] = f"{label}은(는) 필수 입력 항목입니다."
    elif len(value) > max_len:
        errors[field] = f"{label}은(는) {max_len}자 이내로 입력해 주세요."


def _parse_int(
    raw: str,
    label: str,
    min_val: int | None = None,
    max_val: int = 2_000_000_000,
) -> tuple[int | None, str | None]:
    if raw == "":
        return None, f"{label}은(는) 필수 입력 항목입니다."
    try:
        num = int(raw)
    except ValueError:
        return None, f"{label}은(는) 정수로 입력해 주세요."
    if min_val is not None and num < min_val:
        if min_val == 1:
            return None, f"{label}은(는) 1 이상이어야 합니다."
        return None, f"{label}은(는) {min_val} 이상이어야 합니다."
    if num > max_val:
        return None, f"{label}은(는) {max_val:,} 이하로 입력해 주세요."
    return num, None


def validate_farm_form(
    form: dict[str, Any],
    cursor,
    farm_id: int | None = None,
) -> tuple[dict[str, Any], dict[str, str]]:
    """농가 등록/수정 폼 데이터를 검증하고 정제된 값과 오류 딕셔너리를 반환한다."""
    errors: dict[str, str] = {}
    data = {
        "farm_name": _clean(form.get("farm_name")),
        "owner_name": _clean(form.get("owner_name")),
        "phone": _clean(form.get("phone")),
        "region": _clean(form.get("region")),
        "address": _clean(form.get("address")),
        "business_no": _clean(form.get("business_no")),
        "description": _clean(form.get("description")),
        "is_certified": _clean(form.get("is_certified")),
    }

    _check_required_text(errors, "farm_name", data["farm_name"], "농가명", 100)
    _check_required_text(errors, "owner_name", data["owner_name"], "대표자명", 50)
    _check_required_text(errors, "region", data["region"], "소재 지역(시/도)", 30)
    _check_required_text(errors, "address", data["address"], "상세 주소", 255)

    if not data["phone"]:
        errors["phone"] = "연락처는 필수 입력 항목입니다."
    elif len(data["phone"]) > 20 or not PHONE_RE.fullmatch(data["phone"]):
        errors["phone"] = "연락처 형식이 올바르지 않습니다. (예: 010-1234-5678)"

    if not data["business_no"]:
        errors["business_no"] = "사업자/농업경영체 번호는 필수 입력 항목입니다."
    elif len(data["business_no"]) > 20 or not BUSINESS_NO_RE.fullmatch(data["business_no"]):
        errors["business_no"] = "사업자/농업경영체 번호 형식이 올바르지 않습니다. (예: 123-45-67890)"

    if data["is_certified"] not in ("0", "1"):
        errors["is_certified"] = "인증 여부를 올바르게 선택해 주세요."
        cert_val = 1
    else:
        cert_val = int(data["is_certified"])

    # 중복 검사 (연락처, 사업자번호)
    if "phone" not in errors:
        if farm_id is None:
            cursor.execute("SELECT farm_id FROM farms WHERE phone = %s", (data["phone"],))
        else:
            cursor.execute(
                "SELECT farm_id FROM farms WHERE phone = %s AND farm_id != %s",
                (data["phone"], farm_id),
            )
        if cursor.fetchone():
            errors["phone"] = "이미 등록된 농가 연락처입니다."

    if "business_no" not in errors:
        if farm_id is None:
            cursor.execute(
                "SELECT farm_id FROM farms WHERE business_no = %s",
                (data["business_no"],),
            )
        else:
            cursor.execute(
                "SELECT farm_id FROM farms WHERE business_no = %s AND farm_id != %s",
                (data["business_no"], farm_id),
            )
        if cursor.fetchone():
            errors["business_no"] = "이미 등록된 사업자/농업경영체 번호입니다."

    cleaned = {
        **data,
        "is_certified": cert_val,
        "description": data["description"] or None,
    }
    return cleaned, errors


def validate_product_form(
    form: dict[str, Any],
    cursor,
) -> tuple[dict[str, Any], dict[str, str]]:
    """상품 등록/수정 폼 데이터를 검증하고 정제된 값과 오류 딕셔너리를 반환한다."""
    errors: dict[str, str] = {}
    data = {
        "farm_id": _clean(form.get("farm_id")),
        "product_name": _clean(form.get("product_name")),
        "category": _clean(form.get("category")),
        "origin": _clean(form.get("origin")),
        "price": _clean(form.get("price")),
        "unit": _clean(form.get("unit")),
        "stock_qty": _clean(form.get("stock_qty")),
        "status": _clean(form.get("status")),
        "harvest_date": _clean(form.get("harvest_date")),
        "description": _clean(form.get("description")),
    }

    farm_id_int, farm_err = _parse_int(data["farm_id"], "등록 농가", min_val=1)
    if farm_err:
        errors["farm_id"] = "등록 농가를 선택해 주세요."
    else:
        cursor.execute("SELECT farm_id FROM farms WHERE farm_id = %s", (farm_id_int,))
        if not cursor.fetchone():
            errors["farm_id"] = "존재하지 않는 농가입니다."

    _check_required_text(errors, "product_name", data["product_name"], "상품명", 120)

    if data["category"] not in PRODUCT_CATEGORIES:
        errors["category"] = "올바른 상품 분류를 선택해 주세요."

    _check_required_text(errors, "origin", data["origin"], "원산지", 60)

    price_int, price_err = _parse_int(data["price"], "판매 단가(원)", min_val=1)
    if price_err:
        errors["price"] = "판매 단가는 0보다 큰 정수여야 합니다." if "1 이상" in price_err else price_err

    _check_required_text(errors, "unit", data["unit"], "판매 단위", 30)

    stock_int, stock_err = _parse_int(data["stock_qty"], "재고 수량", min_val=0)
    if stock_err:
        errors["stock_qty"] = stock_err

    if data["status"] not in PRODUCT_STATUSES:
        errors["status"] = "올바른 판매 상태를 선택해 주세요."

    harvest_date_val = None
    if data["harvest_date"]:
        try:
            datetime.strptime(data["harvest_date"], "%Y-%m-%d")
            harvest_date_val = data["harvest_date"]
        except ValueError:
            errors["harvest_date"] = "수확일자는 YYYY-MM-DD 형식으로 입력해 주세요."

    cleaned = {
        **data,
        "farm_id": farm_id_int if farm_id_int is not None else data["farm_id"],
        "price": price_int if price_int is not None else data["price"],
        "stock_qty": stock_int if stock_int is not None else data["stock_qty"],
        "harvest_date": harvest_date_val,
        "description": data["description"] or None,
    }
    return cleaned, errors


def validate_member_form(
    form: dict[str, Any],
    cursor,
    member_id: int | None = None,
) -> tuple[dict[str, Any], dict[str, str]]:
    """회원 등록/수정 폼 데이터를 검증하고 정제된 값과 오류 딕셔너리를 반환한다."""
    errors: dict[str, str] = {}
    data = {
        "member_name": _clean(form.get("member_name")),
        "email": _clean(form.get("email")),
        "phone": _clean(form.get("phone")),
        "address": _clean(form.get("address")),
        "member_grade": _clean(form.get("member_grade")),
        "points": _clean(form.get("points")) or "0",
    }

    _check_required_text(errors, "member_name", data["member_name"], "회원명", 50)
    _check_required_text(errors, "address", data["address"], "기본 배송지 주소", 255)

    if not data["email"]:
        errors["email"] = "이메일 주소는 필수 입력 항목입니다."
    elif len(data["email"]) > 100 or not EMAIL_RE.fullmatch(data["email"]):
        errors["email"] = "올바른 이메일 주소 형식을 입력해 주세요. (예: user@example.kr)"

    if not data["phone"]:
        errors["phone"] = "휴대전화 번호는 필수 입력 항목입니다."
    elif len(data["phone"]) > 20 or not PHONE_RE.fullmatch(data["phone"]):
        errors["phone"] = "연락처 형식이 올바르지 않습니다. (예: 010-1234-5678)"

    if data["member_grade"] not in MEMBER_GRADES:
        errors["member_grade"] = "올바른 회원 등급을 선택해 주세요."

    points_int, points_err = _parse_int(data["points"], "보유 적립금", min_val=0)
    if points_err:
        errors["points"] = points_err

    # 중복 검사 (이메일, 연락처)
    if "email" not in errors:
        if member_id is None:
            cursor.execute("SELECT member_id FROM members WHERE email = %s", (data["email"],))
        else:
            cursor.execute(
                "SELECT member_id FROM members WHERE email = %s AND member_id != %s",
                (data["email"], member_id),
            )
        if cursor.fetchone():
            errors["email"] = "이미 등록된 이메일 주소입니다."

    if "phone" not in errors:
        if member_id is None:
            cursor.execute("SELECT member_id FROM members WHERE phone = %s", (data["phone"],))
        else:
            cursor.execute(
                "SELECT member_id FROM members WHERE phone = %s AND member_id != %s",
                (data["phone"], member_id),
            )
        if cursor.fetchone():
            errors["phone"] = "이미 등록된 휴대전화 번호입니다."

    cleaned = {
        **data,
        "points": points_int if points_int is not None else data["points"],
    }
    return cleaned, errors


def validate_order_create_form(
    form: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, str]]:
    """주문 신규 등록 폼 데이터를 검증한다. 재고 및 단가는 트랜잭션 내에서 별도 검증한다."""
    errors: dict[str, str] = {}
    data = {
        "member_id": _clean(form.get("member_id")),
        "product_id": _clean(form.get("product_id")),
        "order_qty": _clean(form.get("order_qty")),
        "receiver_name": _clean(form.get("receiver_name")),
        "receiver_phone": _clean(form.get("receiver_phone")),
        "shipping_address": _clean(form.get("shipping_address")),
        "delivery_memo": _clean(form.get("delivery_memo")),
    }

    member_id_int, member_err = _parse_int(data["member_id"], "주문자 회원", min_val=1)
    if member_err:
        errors["member_id"] = "주문자 회원을 선택해 주세요."

    product_id_int, product_err = _parse_int(data["product_id"], "주문 상품", min_val=1)
    if product_err:
        errors["product_id"] = "주문 상품을 선택해 주세요."

    qty_int, qty_err = _parse_int(data["order_qty"], "주문 수량", min_val=1)
    if qty_err:
        errors["order_qty"] = qty_err

    _check_required_text(errors, "receiver_name", data["receiver_name"], "수령인 이름", 50)
    _check_required_text(errors, "shipping_address", data["shipping_address"], "배송지 주소", 255)

    if not data["receiver_phone"]:
        errors["receiver_phone"] = "수령인 연락처는 필수 입력 항목입니다."
    elif len(data["receiver_phone"]) > 20 or not PHONE_RE.fullmatch(data["receiver_phone"]):
        errors["receiver_phone"] = "연락처 형식이 올바르지 않습니다. (예: 010-1234-5678)"

    if len(data["delivery_memo"]) > 200:
        errors["delivery_memo"] = "배송 요청사항은 200자 이내로 입력해 주세요."

    cleaned = {
        **data,
        "member_id": member_id_int if member_id_int is not None else data["member_id"],
        "product_id": product_id_int if product_id_int is not None else data["product_id"],
        "order_qty": qty_int if qty_int is not None else data["order_qty"],
        "delivery_memo": data["delivery_memo"] or None,
    }
    return cleaned, errors


def validate_order_edit_form(
    form: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, str]]:
    """주문 수정 폼 데이터를 검증한다."""
    errors: dict[str, str] = {}
    data = {
        "order_qty": _clean(form.get("order_qty")),
        "order_status": _clean(form.get("order_status")),
        "receiver_name": _clean(form.get("receiver_name")),
        "receiver_phone": _clean(form.get("receiver_phone")),
        "shipping_address": _clean(form.get("shipping_address")),
        "delivery_memo": _clean(form.get("delivery_memo")),
    }

    qty_int, qty_err = _parse_int(data["order_qty"], "주문 수량", min_val=1)
    if qty_err:
        errors["order_qty"] = qty_err

    if data["order_status"] not in ORDER_STATUSES:
        errors["order_status"] = "올바른 주문 상태를 선택해 주세요."

    _check_required_text(errors, "receiver_name", data["receiver_name"], "수령인 이름", 50)
    _check_required_text(errors, "shipping_address", data["shipping_address"], "배송지 주소", 255)

    if not data["receiver_phone"]:
        errors["receiver_phone"] = "수령인 연락처는 필수 입력 항목입니다."
    elif len(data["receiver_phone"]) > 20 or not PHONE_RE.fullmatch(data["receiver_phone"]):
        errors["receiver_phone"] = "연락처 형식이 올바르지 않습니다. (예: 010-1234-5678)"

    if len(data["delivery_memo"]) > 200:
        errors["delivery_memo"] = "배송 요청사항은 200자 이내로 입력해 주세요."

    cleaned = {
        **data,
        "order_qty": qty_int if qty_int is not None else data["order_qty"],
        "delivery_memo": data["delivery_memo"] or None,
    }
    return cleaned, errors
