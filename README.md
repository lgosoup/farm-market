# 농산물 직거래 관리 시스템

TiDB Cloud(`farm_market` 데이터베이스)와 Python Flask + PyMySQL을 기반으로 구축한 **농산물 직거래 관리용 CRUD 웹 응용시스템**입니다.  
농가·상품·회원·주문 4개 테이블의 검색, 등록, 수정, 삭제와 트랜잭션 기반 주문 재고 차감, 조인 조회, 대시보드 요약 및 모바일 접속 QR 코드 기능을 제공합니다.

---

## 주요 기능

1. **대시보드 (`/`)**
   - `farms`, `products`, `members`, `orders` 테이블별 건수 및 누적 유효 매출(취소 주문 제외) 요약
   - 상품 분류별 판매 금액 통계 및 비중 막대 표시
   - 최근 주문 내역(회원명·상품명·농가명·주문금액 조인 표시) 및 품절/재고 주의 상품 목록
   - 현재 요청 URL(`request.url_root`) 기준 모바일 접속 **QR 코드** 자동 생성 표시

2. **4개 테이블 전체 CRUD 및 검색/필터/페이지네이션**
   - **농가 (`/farms`)**: 키워드·검색 기준(`전체`, `농가명`, `대표자명`, `연락처`, `주소`, `사업자번호`), 지역(시/도)·인증 여부 필터, 통계 카드, 상세 화면에서 등록 상품 목록 조회
   - **상품 (`/products`)**: 키워드·검색 기준(`전체`, `상품명`, `원산지`, `농가명`), 분류·판매상태·가격 범위(`min_price` ~ `max_price`) 필터, 상세 화면에서 소속 농가 및 해당 상품 주문 내역 조회
   - **회원 (`/members`)**: 키워드·검색 기준(`전체`, `회원명`, `이메일`, `연락처`, `배송지 주소`), 등급(`VIP`, `일반`, `휴면`) 필터, 상세 화면에서 회원의 주문 내역 및 유효 누적 주문액 조회
   - **주문 (`/orders`)**: `orders` + `members` + `products` + `farms` 조인 조회(주문금액 `order_qty * unit_price` 계산), 주문상태·기간(`date_from` ~ `date_to`) 필터, 상세 화면에서 주문/회원/상품/농가 정보 통합 표시
   - **공통 목록 UI**: 검색 결과 건수(`총 n건`), 상태별 색깔 배지, 페이지 이동(이전/다음) 및 페이지당 개수 선택(`5/10/20/50`), 행 클릭 시 상세 페이지 이동, 빠른 작업 버튼(등록·수정·삭제)

3. **데이터 무결성 및 트랜잭션 처리**
   - **서버측 유효성 검증**: 필수값, 가격(`> 0`), 재고(`>= 0`), 적립금(`>= 0`), 주문 수량(`>= 1`), 전화번호·이메일·사업자번호 형식, 중복값(`phone`, `business_no`, `email`)을 Flask 서버에서 검증하고 오류 메시지를 폼에 표시
   - **주문 등록 트랜잭션**: `SELECT ... FOR UPDATE`로 상품 행을 잠그고 판매 상태(`ON_SALE`)와 재고 충분 여부(`order_qty <= stock_qty`)를 확인한 뒤, 주문 시점 단가(`unit_price = products.price`)를 기록하고 재고를 차감(재고 `0` 도달 시 `SOLD_OUT` 전환)
   - **FK `ON DELETE RESTRICT` 안내**: 자식 데이터가 있는 농가/상품/회원은 삭제 확인 화면에서 차단 사유와 대안(상품 상태 변경, 회원 휴면 전환 등)을 안내

4. **반응형 웹 디자인**
   - PC와 스마트폰 화면을 모두 지원하는 반응형 레이아웃 및 모바일 내비게이션 메뉴 제공

---

## 테이블 구조 (`farm_market`)

| 테이블 | 설명 | 주요 컬럼 | 제약조건 |
| :--- | :--- | :--- | :--- |
| `farms` | 농가 정보 | `farm_id` (PK), `farm_name`, `owner_name`, `phone` (UK), `region`, `address`, `business_no` (UK), `is_certified` | `is_certified IN (0, 1)` |
| `products` | 직거래 상품 | `product_id` (PK), `farm_id` (FK), `product_name`, `category`, `origin`, `price`, `unit`, `stock_qty`, `status`, `harvest_date` | `price > 0`, `stock_qty >= 0`, `FK -> farms (RESTRICT)` |
| `members` | 소비자 회원 | `member_id` (PK), `member_name`, `email` (UK), `phone` (UK), `address`, `member_grade`, `points` | `points >= 0`, `member_grade IN ('GENERAL', 'VIP', 'DORMANT')` |
| `orders` | 주문 내역 | `order_id` (PK), `member_id` (FK), `product_id` (FK), `order_qty`, `unit_price`, `order_status`, `receiver_name`, `receiver_phone`, `shipping_address`, `ordered_at` | `order_qty > 0`, `unit_price > 0`, `FK -> members, products (RESTRICT)` |

---

## 프로젝트 구조

```text
.
├── app.py                  # Flask 웹 애플리케이션 및 라우트
├── db.py                   # TiDB Cloud TLS 연결 및 페이지네이션 헬퍼
├── validators.py           # 도메인 상수, 배지 매핑, 서버측 유효성 검증
├── requirements.txt        # Python 패키지 목록 (gunicorn 포함)
├── Procfile                # Render Cloud 실행 설정 (web: gunicorn app:app)
├── run.bat                 # Windows 로컬 실행 스크립트
├── .env.example            # 환경변수 설정 예시
├── .gitignore              # .env 및 캐시 파일 Git 제외 설정
├── sql/
│   ├── farm_market.sql     # DDL + 샘플 데이터
│   └── run_sql.py          # DB 구축 실행 스크립트
├── static/
│   ├── css/style.css       # 반응형 UI 스타일시트
│   └── js/main.js          # 모바일 메뉴, 행 클릭, 주문 실시간 미리보기
├── templates/              # Jinja2 HTML 템플릿
└── docs/                   # 설계·구축·테스트 문서
```

---

## 로컬 실행 방법 (Windows / macOS / Linux)

1. **환경변수 파일 생성**
   프로젝트 루트에 `.env` 파일을 만들고 TiDB Cloud 접속 정보를 입력합니다. (`.env.example` 참고)
   ```env
   TIDB_HOST=<TiDB Cloud Host>
   TIDB_PORT=4000
   TIDB_USER=<TiDB Cloud User>
   TIDB_PASSWORD=<TiDB Cloud Password>
   TIDB_DATABASE=farm_market
   FLASK_SECRET_KEY=<임의의 비밀키>
   ```
   > 보안상 호스트·계정·비밀번호의 기본값은 코드에 포함되어 있지 않으며 환경변수가 없으면 실행되지 않습니다.

2. **패키지 설치 및 실행**
   - **Windows 간편 실행**: `run.bat` 더블클릭 또는 터미널에서 `run.bat` 실행
   - **직접 실행**:
     ```bash
     pip install -r requirements.txt
     python app.py
     ```
   - 브라우저에서 `http://127.0.0.1:5000` 접속

3. **통합 기능 테스트** (앱이 실행 중일 때)
   ```bash
   python tests/test_live_app.py                                          # 로컬 (http://127.0.0.1:5000)
   BASE_URL=https://farm-market-gezt.onrender.com python tests/test_live_app.py   # 배포 사이트
   ```
   테스트 데이터는 끝나면 자동으로 삭제되어 샘플 건수(12/15/12/16)로 돌아갑니다.

---

## Render Cloud 배포 방법

1. 이 저장소를 GitHub에 업로드합니다. (`.env` 파일은 `.gitignore`에 의해 제외됩니다.)
2. [Render](https://render.com/) 대시보드에서 **New + → Web Service**를 선택하고 GitHub 저장소를 연결합니다.
3. 서비스 설정을 아래와 같이 지정합니다.
   - **Runtime**: `Python 3`
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `gunicorn app:app` (`Procfile`과 동일)
4. **Environment Variables** 탭에 다음 환경변수를 등록합니다.
   - `TIDB_HOST`
   - `TIDB_PORT` (`4000`)
   - `TIDB_USER`
   - `TIDB_PASSWORD`
   - `TIDB_DATABASE` (`farm_market`)
   - `FLASK_SECRET_KEY` (임의의 긴 랜덤 문자열)
5. **Create Web Service**를 눌러 배포를 완료한 뒤, 발급된 `https://<서비스명>.onrender.com` URL로 접속하면 대시보드에 해당 공개 URL의 QR 코드가 자동 표시됩니다.
