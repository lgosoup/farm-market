"""로컬 실행 중인 Flask 웹 앱에 대한 종합 기능/유효성/트랜잭션/FK RESTRICT 라이브 테스트."""

import re
import sys
import requests

import os
BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:5000")
s = requests.Session()


def assert_in(needle: str, haystack: str, label: str) -> None:
    if needle not in haystack:
        raise AssertionError(f"[{label}] 응답에서 '{needle}'을(를) 찾지 못했습니다.")


def extract_id_from_url(url: str) -> int:
    m = re.search(r"/(\d+)$", url.rstrip("/"))
    if not m:
        raise AssertionError(f"URL에서 ID를 추출하지 못했습니다: {url}")
    return int(m.group(1))


def run_tests() -> None:
    results: list[str] = []
    created_orders: list[int] = []
    created_products: list[int] = []
    created_members: list[int] = []
    created_farms: list[int] = []

    try:
        # 1. 헬스체크 & 대시보드 & QR
        r = s.get(f"{BASE_URL}/health", timeout=15)
        assert r.status_code == 200 and r.json()["status"] == "ok", f"/health 실패: {r.text}"
        results.append("PASS: /health TiDB Cloud TLS 연결 확인")

        r = s.get(f"{BASE_URL}/", timeout=15)
        assert r.status_code == 200
        assert_in("12건", r.text, "대시보드 농가 건수")
        assert_in("15건", r.text, "대시보드 상품 건수")
        assert_in("12건", r.text, "대시보드 회원 건수")
        assert_in("16건", r.text, "대시보드 주문 건수")
        assert_in("분류별 판매 금액", r.text, "대시보드 분류별 판매")
        assert_in("data:image/png;base64,", r.text, "대시보드 QR코드 이미지")
        assert_in(BASE_URL.rstrip("/") + "/", r.text, "대시보드 요청 URL")
        results.append("PASS: 대시보드(/) 테이블 건수, 분류별 매출, 최근 주문, QR코드 확인")

        # ProxyFix 기반 공개 URL QR 테스트
        r_proxy = s.get(
            f"{BASE_URL}/",
            headers={"X-Forwarded-Proto": "https", "X-Forwarded-Host": "farm-market.onrender.com"},
            timeout=15,
        )
        assert r_proxy.status_code == 200
        assert_in("https://farm-market.onrender.com/", r_proxy.text, "프록시 헤더 기반 QR URL")
        r_qr = s.get(f"{BASE_URL}/qr.png", timeout=15)
        assert r_qr.status_code == 200 and r_qr.content.startswith(b"\x89PNG"), "/qr.png PNG 응답 오류"
        results.append("PASS: /qr.png PNG 생성 및 ProxyFix HTTPS URL 반영 확인")

        # 2. 농가 검색 / 필터 / 페이지네이션 / 상세 / CRUD / FK RESTRICT
        r = s.get(f"{BASE_URL}/farms?per_page=5&page=2", timeout=15)
        assert r.status_code == 200
        assert_in("총 12건", r.text, "농가 총 건수")
        assert_in("페이지 <strong>2</strong> / 3", r.text, "농가 2페이지")

        r = s.get(f"{BASE_URL}/farms?keyword=안동&search_by=farm_name&region=경상북도&is_certified=1", timeout=15)
        assert r.status_code == 200
        assert_in("안동햇살과수원", r.text, "농가 조건 검색")
        assert_in("총 1건", r.text, "농가 조건 검색 건수")

        r = s.get(f"{BASE_URL}/farms/1", timeout=15)
        assert r.status_code == 200
        assert_in("안동 꿀 부사 사과 가정용", r.text, "농가 상세 등록 상품 표시")

        # 농가 유효성 검증 실패 (빈 값, 잘못된 전화/사업자번호, 중복)
        r = s.post(
            f"{BASE_URL}/farms/new",
            data={
                "farm_name": "",
                "owner_name": "테스터",
                "phone": "0101234",
                "region": "경기도",
                "address": "테스트시",
                "business_no": "12345",
                "is_certified": "1",
            },
            timeout=15,
        )
        assert r.status_code == 200
        assert_in("필수 입력 항목입니다", r.text, "농가 필수값 검증")
        assert_in("연락처 형식이 올바르지 않습니다", r.text, "농가 연락처 형식 검증")
        assert_in("사업자/농업경영체 번호 형식이 올바르지 않습니다", r.text, "농가 사업자번호 형식 검증")

        r = s.post(
            f"{BASE_URL}/farms/new",
            data={
                "farm_name": "중복테스트농가",
                "owner_name": "테스터",
                "phone": "010-2101-1001",
                "region": "경기도",
                "address": "테스트시 123",
                "business_no": "508-91-12041",
                "is_certified": "1",
            },
            timeout=15,
        )
        assert r.status_code == 200
        assert_in("이미 등록된 농가 연락처입니다", r.text, "농가 연락처 중복 검증")
        assert_in("이미 등록된 사업자/농업경영체 번호입니다", r.text, "농가 사업자번호 중복 검증")

        # 농가 등록 -> 수정
        r = s.post(
            f"{BASE_URL}/farms/new",
            data={
                "farm_name": "테스트청정농장",
                "owner_name": "홍길동",
                "phone": "010-9999-8888",
                "region": "경기도",
                "address": "여주시 세종로 100",
                "business_no": "999-99-99999",
                "description": "테스트 등록 농가",
                "is_certified": "1",
            },
            timeout=15,
        )
        assert r.status_code == 200
        test_farm_id = extract_id_from_url(r.url)
        created_farms.append(test_farm_id)
        assert_in("테스트청정농장", r.text, "농가 등록 후 상세")

        r = s.post(
            f"{BASE_URL}/farms/{test_farm_id}/edit",
            data={
                "farm_name": "테스트청정농장_수정",
                "owner_name": "홍길동",
                "phone": "010-9999-8888",
                "region": "경기도",
                "address": "여주시 세종로 200",
                "business_no": "999-99-99999",
                "description": "수정된 설명",
                "is_certified": "0",
            },
            timeout=15,
        )
        assert r.status_code == 200
        assert_in("테스트청정농장_수정", r.text, "농가 수정 반영")

        # 기존 농가(#1) 삭제 시도 -> FK RESTRICT 안내 확인
        r = s.post(f"{BASE_URL}/farms/1/delete", timeout=15)
        assert r.status_code == 200
        assert_in("ON DELETE RESTRICT", r.text, "농가 FK RESTRICT 차단 안내")
        results.append("PASS: 농가 검색/필터/페이지/유효성/중복/CRUD/FK RESTRICT 확인")

        # 3. 상품 검색 / 필터 / 상세 / CRUD / FK RESTRICT
        r = s.get(
            f"{BASE_URL}/products?category=과일&status=ON_SALE&min_price=20000&max_price=40000&per_page=5",
            timeout=15,
        )
        assert r.status_code == 200
        assert_in("안동 꿀 부사 사과 가정용", r.text, "상품 가격/분류/상태 조건 검색")

        # 잘못된 가격 필터 입력 시 500 오류 없이 안내
        r = s.get(f"{BASE_URL}/products?min_price=abc", timeout=15)
        assert r.status_code == 200
        assert_in("최소 가격은 숫자로 입력해 주세요", r.text, "상품 가격 필터 비숫자 방어")

        r = s.get(f"{BASE_URL}/products/1", timeout=15)
        assert r.status_code == 200
        assert_in("안동햇살과수원", r.text, "상품 상세 소속 농가")
        assert_in("정하은", r.text, "상품 상세 주문 내역")

        # 상품 유효성 검증 실패 (가격<=0, 재고<0)
        r = s.post(
            f"{BASE_URL}/products/new",
            data={
                "farm_id": str(test_farm_id),
                "product_name": "오류상품",
                "category": "과일",
                "origin": "경기 여주시",
                "price": "0",
                "unit": "1kg",
                "stock_qty": "-5",
                "status": "ON_SALE",
            },
            timeout=15,
        )
        assert r.status_code == 200
        assert_in("0보다 큰 정수여야 합니다", r.text, "상품 가격>0 검증")
        assert_in("0 이상이어야 합니다", r.text, "상품 재고>=0 검증")

        # 상품 등록 -> 수정
        r = s.post(
            f"{BASE_URL}/products/new",
            data={
                "farm_id": str(test_farm_id),
                "product_name": "테스트여주참외",
                "category": "과일",
                "origin": "경기 여주시",
                "price": "10000",
                "unit": "2kg",
                "stock_qty": "5",
                "status": "ON_SALE",
                "harvest_date": "2026-12-10",
                "description": "테스트용 참외",
            },
            timeout=15,
        )
        assert r.status_code == 200
        test_product_id = extract_id_from_url(r.url)
        created_products.append(test_product_id)
        assert_in("테스트여주참외", r.text, "상품 등록 후 상세")

        r = s.post(
            f"{BASE_URL}/products/{test_product_id}/edit",
            data={
                "farm_id": str(test_farm_id),
                "product_name": "테스트여주참외_특",
                "category": "과일",
                "origin": "경기 여주시",
                "price": "12000",
                "unit": "2kg",
                "stock_qty": "5",
                "status": "ON_SALE",
                "harvest_date": "2026-12-10",
                "description": "수정된 테스트 참외",
            },
            timeout=15,
        )
        assert r.status_code == 200
        assert_in("테스트여주참외_특", r.text, "상품 수정 반영")

        # 기존 상품(#1) 삭제 시도 -> FK RESTRICT 안내
        r = s.post(f"{BASE_URL}/products/1/delete", timeout=15)
        assert r.status_code == 200
        assert_in("ON DELETE RESTRICT", r.text, "상품 FK RESTRICT 차단 안내")

        # 자식 상품이 생긴 test_farm_id 삭제 시도도 FK RESTRICT 차단되는지 확인
        r = s.post(f"{BASE_URL}/farms/{test_farm_id}/delete", timeout=15)
        assert r.status_code == 200
        assert_in("등록된 상품이 1건 있어 삭제할 수 없습니다", r.text, "신규 농가 FK RESTRICT 확인")
        results.append("PASS: 상품 검색/필터/유효성/CRUD/FK RESTRICT 확인")

        # 4. 회원 검색 / 등급 필터 / 상세 / CRUD / FK RESTRICT
        r = s.get(f"{BASE_URL}/members?member_grade=VIP&search_by=email&keyword=minjun", timeout=15)
        assert r.status_code == 200
        assert_in("김민준", r.text, "회원 등급/이메일 검색")
        assert_in("총 1건", r.text, "회원 검색 건수")

        r = s.get(f"{BASE_URL}/members/1", timeout=15)
        assert r.status_code == 200
        assert_in("제주 고당도 황금 한라봉", r.text, "회원 상세 주문 내역")

        # 회원 유효성 + 중복 검증
        r = s.post(
            f"{BASE_URL}/members/new",
            data={
                "member_name": "테스트회원",
                "email": "invalid-email",
                "phone": "010-3301-1101",
                "address": "서울시 테스트구",
                "member_grade": "GENERAL",
                "points": "-100",
            },
            timeout=15,
        )
        assert r.status_code == 200
        assert_in("올바른 이메일 주소 형식을 입력해 주세요", r.text, "회원 이메일 형식 검증")
        assert_in("이미 등록된 휴대전화 번호입니다", r.text, "회원 연락처 중복 검증")
        assert_in("0 이상이어야 합니다", r.text, "회원 적립금>=0 검증")

        # 회원 등록 -> 수정
        r = s.post(
            f"{BASE_URL}/members/new",
            data={
                "member_name": "테스트구매자",
                "email": "test.buyer.2026@example.kr",
                "phone": "010-8888-7777",
                "address": "서울특별시 종로구 세종대로 1",
                "member_grade": "GENERAL",
                "points": "1000",
            },
            timeout=15,
        )
        assert r.status_code == 200
        test_member_id = extract_id_from_url(r.url)
        created_members.append(test_member_id)
        assert_in("테스트구매자", r.text, "회원 등록 후 상세")

        r = s.post(
            f"{BASE_URL}/members/{test_member_id}/edit",
            data={
                "member_name": "테스트구매자_VIP",
                "email": "test.buyer.2026@example.kr",
                "phone": "010-8888-7777",
                "address": "서울특별시 종로구 세종대로 2",
                "member_grade": "VIP",
                "points": "2000",
            },
            timeout=15,
        )
        assert r.status_code == 200
        assert_in("테스트구매자_VIP", r.text, "회원 수정 반영")

        # 기존 회원(#1) 삭제 시도 -> FK RESTRICT 안내
        r = s.post(f"{BASE_URL}/members/1/delete", timeout=15)
        assert r.status_code == 200
        assert_in("ON DELETE RESTRICT", r.text, "회원 FK RESTRICT 차단 안내")
        results.append("PASS: 회원 검색/필터/유효성/중복/CRUD/FK RESTRICT 확인")

        # 5. 주문 조인 조회 / 검색 / 트랜잭션 재고 검증 & 차감 & 단가 스냅샷
        r = s.get(
            f"{BASE_URL}/orders?order_status=DELIVERED&date_from=2026-11-01&date_to=2026-12-05",
            timeout=15,
        )
        assert r.status_code == 200
        assert_in("정하은", r.text, "주문 조인 회원명")
        assert_in("안동 꿀 부사 사과 가정용", r.text, "주문 조인 상품명")
        assert_in("안동햇살과수원", r.text, "주문 조인 농가명")
        assert_in("76,000원", r.text, "주문 조인 주문금액(수량x단가)")
        assert_in("총 5건", r.text, "주문 상태/기간 필터 건수")

        # 재고 초과 주문 차단 (test_product_id 재고 = 5, 주문 = 10)
        r = s.post(
            f"{BASE_URL}/orders/new",
            data={
                "member_id": str(test_member_id),
                "product_id": str(test_product_id),
                "order_qty": "10",
                "receiver_name": "테스트수령인",
                "receiver_phone": "010-7777-6666",
                "shipping_address": "서울특별시 종로구 세종대로 2",
                "delivery_memo": "재고 초과 테스트",
            },
            timeout=15,
        )
        assert r.status_code == 200
        assert_in("재고 수량(5개)보다 많이 주문할 수 없습니다", r.text, "재고 초과 주문 차단")

        # 품절(#8), 판매중지(#11) 상품 주문 차단
        r = s.post(
            f"{BASE_URL}/orders/new",
            data={
                "member_id": str(test_member_id),
                "product_id": "8",
                "order_qty": "1",
                "receiver_name": "테스트수령인",
                "receiver_phone": "010-7777-6666",
                "shipping_address": "서울특별시 종로구 세종대로 2",
            },
            timeout=15,
        )
        assert r.status_code == 200
        assert_in("품절된 상품은 주문할 수 없습니다", r.text, "품절 상품 주문 차단")

        r = s.post(
            f"{BASE_URL}/orders/new",
            data={
                "member_id": str(test_member_id),
                "product_id": "11",
                "order_qty": "1",
                "receiver_name": "테스트수령인",
                "receiver_phone": "010-7777-6666",
                "shipping_address": "서울특별시 종로구 세종대로 2",
            },
            timeout=15,
        )
        assert r.status_code == 200
        assert_in("판매중지된 상품은 주문할 수 없습니다", r.text, "판매중지 상품 주문 차단")

        # 정상 주문 등록 (수량 5 -> 재고 5 -> 0 & 자동 품절 전환, 단가 12,000원, 주문금액 60,000원)
        r = s.post(
            f"{BASE_URL}/orders/new",
            data={
                "member_id": str(test_member_id),
                "product_id": str(test_product_id),
                "order_qty": "5",
                "receiver_name": "테스트수령인",
                "receiver_phone": "010-7777-6666",
                "shipping_address": "서울특별시 종로구 세종대로 2",
                "delivery_memo": "전량 주문 테스트",
            },
            timeout=15,
        )
        assert r.status_code == 200
        test_order_id = extract_id_from_url(r.url)
        created_orders.append(test_order_id)
        assert_in("12,000원", r.text, "주문 단가 자동 기록")
        assert_in("60,000원", r.text, "주문 금액 계산")

        # 재고가 0이 되어 품절(SOLD_OUT)으로 전환되었는지 확인
        r = s.get(f"{BASE_URL}/products/{test_product_id}", timeout=15)
        assert_in("0개", r.text, "전량 주문 후 재고 0개")
        assert_in("품절", r.text, "재고 0 도달 시 품절 자동 전환")

        # 주문 수정 -> 취소 상태로 변경 시 재고 5개 복원 및 판매중(ON_SALE) 복귀 확인
        r = s.post(
            f"{BASE_URL}/orders/{test_order_id}/edit",
            data={
                "order_qty": "5",
                "order_status": "CANCELLED",
                "receiver_name": "테스트수령인",
                "receiver_phone": "010-7777-6666",
                "shipping_address": "서울특별시 종로구 세종대로 2",
                "delivery_memo": "취소 테스트",
            },
            timeout=15,
        )
        assert r.status_code == 200
        assert_in("주문취소", r.text, "주문 취소 상태 변경")

        r = s.get(f"{BASE_URL}/products/{test_product_id}", timeout=15)
        assert_in("5개", r.text, "주문 취소 시 재고 복원 확인")
        assert_in("판매중", r.text, "재고 복원 시 판매중 자동 복귀 확인")
        results.append("PASS: 주문 조인조회/재고초과차단/품절·판매중지차단/단가스냅샷/재고차감·자동품절/취소복원 확인")

        # 6. 404 처리 확인
        r = s.get(f"{BASE_URL}/farms/999999", timeout=15)
        assert r.status_code == 404
        assert_in("오류 404", r.text, "존재하지 않는 리소스 404 페이지")
        results.append("PASS: 404 오류 페이지 처리 확인")

    finally:
        # 테스트 데이터 정리 (자식 -> 부모 역순 삭제)
        for oid in reversed(created_orders):
            s.post(f"{BASE_URL}/orders/{oid}/delete", timeout=15)
        for pid in reversed(created_products):
            s.post(f"{BASE_URL}/products/{pid}/delete", timeout=15)
        for mid in reversed(created_members):
            s.post(f"{BASE_URL}/members/{mid}/delete", timeout=15)
        for fid in reversed(created_farms):
            s.post(f"{BASE_URL}/farms/{fid}/delete", timeout=15)

    # 원래 샘플 데이터 건수 복구 최종 확인
    r = s.get(f"{BASE_URL}/", timeout=15)
    assert_in("12건", r.text, "정리 후 농가 건수")
    assert_in("15건", r.text, "정리 후 상품 건수")
    assert_in("12건", r.text, "정리 후 회원 건수")
    assert_in("16건", r.text, "정리 후 주문 건수")
    results.append("PASS: 테스트 데이터 정리 및 원래 샘플 데이터(12/15/12/16건) 복원 확인")

    for line in results:
        print(line)


if __name__ == "__main__":
    try:
        run_tests()
    except Exception as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        sys.exit(1)
