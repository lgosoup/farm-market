-- ============================================================================
-- 농산물 직거래 사이트 데이터베이스 구축 스크립트
-- DBMS: TiDB Cloud (MySQL 8.0 호환)
-- Database: farm_market
-- ============================================================================

SET GLOBAL tidb_enable_check_constraint = ON;
SET NAMES utf8mb4;

-- 1. 데이터베이스 생성 및 선택
CREATE DATABASE IF NOT EXISTS farm_market
    DEFAULT CHARACTER SET utf8mb4
    DEFAULT COLLATE utf8mb4_unicode_ci;

USE farm_market;

-- 2. 기존 테이블 초기화 (외래키 참조 역순으로 삭제하여 재실행 가능)
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS members;
DROP TABLE IF EXISTS farms;

-- ============================================================================
-- 3. 테이블 생성 (DDL)
-- ============================================================================

-- 3-1. 농가 테이블 (farms)
CREATE TABLE farms (
    farm_id       BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '농가 고유번호 (PK)',
    farm_name     VARCHAR(100)    NOT NULL                COMMENT '농가명',
    owner_name    VARCHAR(50)     NOT NULL                COMMENT '농가주(대표자) 이름',
    phone         VARCHAR(20)     NOT NULL                COMMENT '농가 연락처',
    region        VARCHAR(30)     NOT NULL                COMMENT '소재 지역 (시/도)',
    address       VARCHAR(255)    NOT NULL                COMMENT '농가 상세 주소 (시/도 제외)',
    business_no   VARCHAR(20)     NOT NULL                COMMENT '사업자등록번호 또는 농업경영체 번호',
    description   TEXT            NULL                    COMMENT '농가 소개 및 재배 방식',
    is_certified  TINYINT(1)      NOT NULL DEFAULT 1      COMMENT '친환경/GAP 인증 여부 (1:인증, 0:일반)',
    created_at    DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '농가 등록일시',

    CONSTRAINT pk_farms PRIMARY KEY (farm_id),
    CONSTRAINT uq_farms_phone UNIQUE (phone),
    CONSTRAINT uq_farms_business_no UNIQUE (business_no),
    CONSTRAINT chk_farms_certified CHECK (is_certified IN (0, 1))
) ENGINE=InnoDB
  AUTO_ID_CACHE=1
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_unicode_ci
  COMMENT='농산물 생산 및 등록 농가 정보';

-- 3-2. 상품 테이블 (products)
CREATE TABLE products (
    product_id    BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '상품 고유번호 (PK)',
    farm_id       BIGINT UNSIGNED NOT NULL                COMMENT '등록 농가 번호 (FK)',
    product_name  VARCHAR(120)    NOT NULL                COMMENT '농산물 상품명',
    category      VARCHAR(30)     NOT NULL                COMMENT '상품 분류 (과일, 채소, 곡류, 버섯/나물, 축산/계란, 가공식품)',
    origin        VARCHAR(60)     NOT NULL                COMMENT '원산지 (시/군/구)',
    price         INT UNSIGNED    NOT NULL                COMMENT '판매 단가 (원)',
    unit          VARCHAR(30)     NOT NULL DEFAULT '1kg'  COMMENT '판매 단위 (예: 5kg, 10kg, 30구)',
    stock_qty     INT UNSIGNED    NOT NULL DEFAULT 0      COMMENT '현재 재고 수량',
    status        VARCHAR(20)     NOT NULL DEFAULT 'ON_SALE' COMMENT '판매 상태 (ON_SALE:판매중, SOLD_OUT:품절, HIDDEN:판매중지)',
    harvest_date  DATE            NULL                    COMMENT '수확(예정) 일자',
    description   TEXT            NULL                    COMMENT '상품 상세 설명',
    created_at    DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '상품 등록일시',

    CONSTRAINT pk_products PRIMARY KEY (product_id),
    CONSTRAINT fk_products_farm FOREIGN KEY (farm_id)
        REFERENCES farms (farm_id)
        ON DELETE RESTRICT
        ON UPDATE CASCADE,
    CONSTRAINT chk_products_price CHECK (price > 0),
    CONSTRAINT chk_products_stock CHECK (stock_qty >= 0),
    CONSTRAINT chk_products_category CHECK (category IN ('과일', '채소', '곡류', '버섯/나물', '축산/계란', '가공식품')),
    CONSTRAINT chk_products_status CHECK (status IN ('ON_SALE', 'SOLD_OUT', 'HIDDEN')),

    INDEX idx_products_farm_id (farm_id),
    INDEX idx_products_category_status (category, status)
) ENGINE=InnoDB
  AUTO_ID_CACHE=1
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_unicode_ci
  COMMENT='농가가 등록한 직거래 농산물 상품 정보';

-- 3-3. 회원 테이블 (members)
CREATE TABLE members (
    member_id     BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '회원 고유번호 (PK)',
    member_name   VARCHAR(50)     NOT NULL                COMMENT '회원 실명',
    email         VARCHAR(100)    NOT NULL                COMMENT '이메일 주소',
    phone         VARCHAR(20)     NOT NULL                COMMENT '휴대전화 번호',
    address       VARCHAR(255)    NOT NULL                COMMENT '기본 배송지 주소',
    member_grade  VARCHAR(20)     NOT NULL DEFAULT 'GENERAL' COMMENT '회원 등급 (GENERAL:일반, VIP:우수, DORMANT:휴면)',
    points        INT UNSIGNED    NOT NULL DEFAULT 0      COMMENT '보유 적립금 (원)',
    created_at    DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '회원 가입일시',

    CONSTRAINT pk_members PRIMARY KEY (member_id),
    CONSTRAINT uq_members_email UNIQUE (email),
    CONSTRAINT uq_members_phone UNIQUE (phone),
    CONSTRAINT chk_members_grade CHECK (member_grade IN ('GENERAL', 'VIP', 'DORMANT')),
    CONSTRAINT chk_members_points CHECK (points >= 0)
) ENGINE=InnoDB
  AUTO_ID_CACHE=1
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_unicode_ci
  COMMENT='농산물을 구매하는 소비자 회원 정보';

-- 3-4. 주문 테이블 (orders)
CREATE TABLE orders (
    order_id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '주문 고유번호 (PK)',
    member_id        BIGINT UNSIGNED NOT NULL                COMMENT '주문자 회원 번호 (FK)',
    product_id       BIGINT UNSIGNED NOT NULL                COMMENT '주문 상품 번호 (FK)',
    order_qty        INT UNSIGNED    NOT NULL                COMMENT '주문 수량',
    unit_price       INT UNSIGNED    NOT NULL                COMMENT '주문 시점 상품 단가 (원)',
    order_status     VARCHAR(20)     NOT NULL DEFAULT 'ORDERED' COMMENT '주문 상태 (ORDERED:주문접수, PREPARING:상품준비중, SHIPPING:배송중, DELIVERED:배송완료, CANCELLED:주문취소)',
    receiver_name    VARCHAR(50)     NOT NULL                COMMENT '수령인 이름',
    receiver_phone   VARCHAR(20)     NOT NULL                COMMENT '수령인 연락처',
    shipping_address VARCHAR(255)    NOT NULL                COMMENT '배송지 주소',
    delivery_memo    VARCHAR(200)    NULL                    COMMENT '배송 요청사항',
    ordered_at       DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '주문 일시',

    CONSTRAINT pk_orders PRIMARY KEY (order_id),
    CONSTRAINT fk_orders_member FOREIGN KEY (member_id)
        REFERENCES members (member_id)
        ON DELETE RESTRICT
        ON UPDATE CASCADE,
    CONSTRAINT fk_orders_product FOREIGN KEY (product_id)
        REFERENCES products (product_id)
        ON DELETE RESTRICT
        ON UPDATE CASCADE,
    CONSTRAINT chk_orders_qty CHECK (order_qty > 0),
    CONSTRAINT chk_orders_unit_price CHECK (unit_price > 0),
    CONSTRAINT chk_orders_status CHECK (order_status IN ('ORDERED', 'PREPARING', 'SHIPPING', 'DELIVERED', 'CANCELLED')),

    INDEX idx_orders_member_id (member_id),
    INDEX idx_orders_product_id (product_id),
    INDEX idx_orders_status_date (order_status, ordered_at)
) ENGINE=InnoDB
  AUTO_ID_CACHE=1
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_unicode_ci
  COMMENT='회원의 농산물 직거래 주문 내역';

-- ============================================================================
-- 4. 샘플 데이터 삽입 (DML - 각 테이블 12건 이상)
-- ============================================================================

-- 4-1. 농가 샘플 데이터 (12건)
INSERT INTO farms (
    farm_id, farm_name, owner_name, phone, region, address, business_no, description, is_certified, created_at
) VALUES
(1,  '안동햇살과수원',   '김철수', '010-2101-1001', '경상북도',       '안동시 풍천면 하회종가길 45',     '508-91-12041', '일교차가 큰 안동 낙동강변에서 GAP 인증 방식으로 꿀사과를 재배합니다.', 1, '2026-01-10 09:30:00'),
(2,  '서귀포돌담감귤농장', '고영희', '010-2101-1002', '제주특별자치도', '서귀포시 남원읍 태위로 312',     '616-92-23108', '제초제를 쓰지 않고 햇볕을 충분히 쬐어 당도 높은 노지 감귤과 한라봉을 수확합니다.', 1, '2026-01-15 10:15:00'),
(3,  '논산금강딸기마을', '박민수', '010-2101-1003', '충청남도',       '논산시 연무읍 안심로 88',         '308-90-34215', '친환경 스마트팜 고설 재배로 새벽에 수확한 설향 딸기를 당일 발송합니다.', 1, '2026-01-22 14:00:00'),
(4,  '평창청정고랭지농원', '최정호', '010-2101-1004', '강원특별자치도', '평창군 대관령면 경강로 5120',   '224-93-45322', '해발 700m 대관령 고랭지의 서늘한 기후에서 단단하고 아삭한 무와 감자를 키웁니다.', 1, '2026-02-03 11:20:00'),
(5,  '산청지리산곶감농원', '정미경', '010-2101-1005', '경상남도',       '산청군 시천면 지리산대로 1405',   '613-91-56439', '지리산 맑은 바람으로 자연 건조한 전통 산청 고종시 곶감을 생산합니다.', 0, '2026-02-14 16:40:00'),
(6,  '나주배꽃향기농원', '이성훈', '010-2101-1006', '전라남도',       '나주시 금천면 영산포로 219',     '410-92-67546', '3대째 이어온 나주 영산강 유역 과수원에서 아삭하고 과즙이 풍부한 신고배를 재배합니다.', 1, '2026-03-01 08:50:00'),
(7,  '이천임금님쌀농장', '한지민', '010-2101-1007', '경기도',         '이천시 백사면 원적로 640',       '126-90-78653', '기름진 복토와 맑은 지하수로 재배하여 윤기와 찰기가 뛰어난 이천 쌀을 도정 직배송합니다.', 1, '2026-03-18 13:10:00'),
(8,  '김제만경들녘농원', '송대현', '010-2101-1008', '전북특별자치도', '김제시 부량면 벽골제로 411',     '403-91-89760', '호남평야 황토밭에서 서해 해풍을 맞고 자란 당도 높은 꿀고구마를 수확합니다.', 0, '2026-04-05 10:05:00'),
(9,  '충주박달재복숭아', '윤서연', '010-2101-1009', '충청북도',       '충주시 산척면 천등박달로 780',   '303-92-90877', '산간 경사지 배수가 잘되는 토양에서 향이 진한 황도 복숭아를 정성껏 키웁니다.', 1, '2026-05-12 15:30:00'),
(10, '보성초록다원',     '강태오', '010-2101-1010', '전라남도',       '보성군 보성읍 녹차로 775',       '416-93-11984', '유기농 인증 차밭에서 이른 봄 채엽한 첫물 녹차 잎으로 깊은 풍미의 차를 만듭니다.', 1, '2026-06-08 09:45:00'),
(11, '청도참나무버섯집', '오현우', '010-2101-1011', '경상북도',       '청도군 화양읍 청화로 184',       '515-91-22091', '청도 청정 계곡수를 이용해 참나무 원목에서 무농약 생표고버섯을 재배합니다.', 1, '2026-07-19 11:55:00'),
(12, '양평맑은뜰농장',   '임수진', '010-2101-1012', '경기도',         '양평군 용문면 용문산로 322',     '132-90-33105', '자연 방사 유정란과 무농약 쌈채소를 매일 아침 수확해 수도권 직배송을 제공합니다.', 1, '2026-08-25 14:25:00');

-- 4-2. 상품 샘플 데이터 (15건)
INSERT INTO products (
    product_id, farm_id, product_name, category, origin, price, unit, stock_qty, status, harvest_date, description, created_at
) VALUES
(1,  1,  '안동 꿀 부사 사과 가정용',       '과일',      '경북 안동시',   38000, '5kg',     45,  'ON_SALE',  '2026-11-05', '껍질째 깎아 먹기 좋은 아삭하고 당도 높은 안동 부사 사과입니다.', '2026-11-06 10:00:00'),
(2,  2,  '서귀포 노지 조생 감귤',         '과일',      '제주 서귀포시', 22000, '5kg',     120, 'ON_SALE',  '2026-11-18', '새콤달콤한 맛이 조화로운 제주 서귀포 노지 첫 수확 감귤입니다.', '2026-11-19 09:20:00'),
(3,  2,  '제주 고당도 황금 한라봉',       '과일',      '제주 서귀포시', 34000, '3kg',     30,  'ON_SALE',  '2026-12-01', '후숙 과정을 거쳐 신맛은 줄이고 진한 과즙을 살린 선물용 한라봉입니다.', '2026-12-02 11:10:00'),
(4,  3,  '논산 새벽수확 설향 딸기',       '과일',      '충남 논산시',   19500, '1kg',     25,  'ON_SALE',  '2026-12-10', '수확 당일 2단 완충 포장으로 신선하게 배송되는 논산 설향 딸기입니다.', '2026-12-10 08:30:00'),
(5,  4,  '평창 고랭지 아삭 알타리무',     '채소',      '강원 평창군',   16000, '5kg',     60,  'ON_SALE',  '2026-10-28', '김장 및 총각김치용으로 최적화된 단단하고 매운맛이 적은 고랭지 알타리무입니다.', '2026-10-29 14:15:00'),
(6,  4,  '대관령 수미 햇감자 특대',       '채소',      '강원 평창군',   24000, '10kg',    40,  'ON_SALE',  '2026-10-15', '포슬포슬한 식감이 살아 있어 찜이나 조림에 어울리는 대관령 수미감자입니다.', '2026-10-16 15:00:00'),
(7,  5,  '산청 지리산 반건시 곶감 선물세트', '가공식품', '경남 산청군',   42000, '1.2kg',   18,  'ON_SALE',  '2026-11-25', '겉은 쫀득하고 속은 촉촉한 지리산 산청 전통 반건시 24과 구성입니다.', '2026-11-26 13:40:00'),
(8,  6,  '나주 영산강 명품 신고배',       '과일',      '전남 나주시',   45000, '7.5kg',   0,   'SOLD_OUT', '2026-09-25', '풍부한 과즙과 아삭한 식감을 자랑하는 나주 특품 신고배입니다.', '2026-09-26 09:00:00'),
(9,  7,  '2026년산 이천 햅쌀 추청',       '곡류',      '경기 이천시',   39000, '10kg',    80,  'ON_SALE',  '2026-10-20', '주문 확인 후 당일 도정하여 밥맛이 살아 있는 이천 햅쌀입니다.', '2026-10-22 10:30:00'),
(10, 8,  '김제 해풍 황토 꿀고구마',       '채소',      '전북 김제시',   18500, '5kg',     55,  'ON_SALE',  '2026-11-02', '큐어링 숙성을 마쳐 군고구마로 구우면 꿀이 흐르는 베니하루카 고구마입니다.', '2026-11-04 16:20:00'),
(11, 9,  '충주 박달재 황도 복숭아',       '과일',      '충북 충주시',   32000, '4kg',     0,   'HIDDEN',   '2026-08-12', '제철 수확 기간이 종료되어 다음 시즌까지 판매가 중지된 황도 복숭아입니다.', '2026-08-10 09:00:00'),
(12, 10, '보성 유기농 첫물 녹차 티백',    '가공식품',  '전남 보성군',   15000, '50티백',  90,  'ON_SALE',  '2026-05-15', '떫은맛 없이 깔끔하고 구수한 향이 우러나는 유기농 녹차 삼각티백입니다.', '2026-06-15 11:00:00'),
(13, 11, '청도 참나무 무농약 생표고버섯', '버섯/나물', '경북 청도군',   28000, '2kg',     35,  'ON_SALE',  '2026-12-08', '갓이 두껍고 향이 진해 구이나 찌개용으로 좋은 정품 생표고버섯입니다.', '2026-12-08 14:50:00'),
(14, 12, '양평 자연방사 유정란 30구',     '축산/계란', '경기 양평군',   14500, '30구',    50,  'ON_SALE',  '2026-12-12', '넓은 초지에서 자란 암탉이 낳은 비린내 없는 신선한 당일 산란 유정란입니다.', '2026-12-12 07:45:00'),
(15, 12, '양평 무농약 쌈채소 모둠',       '채소',      '경기 양평군',   13000, '1.5kg',   42,  'ON_SALE',  '2026-12-11', '상추, 케일, 적근대, 당귀 등 제철 쌈채소 6종을 소포장해 보내드립니다.', '2026-12-11 08:15:00');

-- 4-3. 회원 샘플 데이터 (12건)
INSERT INTO members (
    member_id, member_name, email, phone, address, member_grade, points, created_at
) VALUES
(1,  '김민준', 'minjun.kim@example.kr',   '010-3301-1101', '서울특별시 마포구 월드컵북로 212, 104동 502호',    'VIP',     5400, '2026-01-20 12:10:00'),
(2,  '이서윤', 'seoyun.lee@example.kr',   '010-3301-1102', '경기도 성남시 분당구 판교역로 152, 302동 1104호',   'VIP',     8200, '2026-02-08 18:35:00'),
(3,  '박도현', 'dohyun.park@example.kr',  '010-3301-1103', '부산광역시 해운대구 센텀중앙로 90, 201동 1903호',  'GENERAL', 1200, '2026-03-04 09:50:00'),
(4,  '최지우', 'jiwoo.choi@example.kr',   '010-3301-1104', '대구광역시 수성구 달구벌대로 2436, 108동 801호',   'GENERAL', 2500, '2026-03-29 20:15:00'),
(5,  '정하은', 'haeun.jung@example.kr',   '010-3301-1105', '인천광역시 연수구 컨벤시아대로 165, 503동 1402호', 'VIP',     4100, '2026-04-12 11:40:00'),
(6,  '강준서', 'junseo.kang@example.kr',  '010-3301-1106', '광주광역시 서구 상무중앙로 78, 102동 305호',       'GENERAL',  800, '2026-05-03 15:25:00'),
(7,  '조수빈', 'subin.jo@example.kr',     '010-3301-1107', '대전광역시 유성구 대학로 99, 405동 702호',         'GENERAL', 1900, '2026-06-19 10:05:00'),
(8,  '윤예준', 'yejun.yoon@example.kr',   '010-3301-1108', '경기도 수원시 영통구 광교중앙로 145, 601동 2201호','VIP',     6300, '2026-07-11 17:45:00'),
(9,  '장채원', 'chaewon.jang@example.kr', '010-3301-1109', '서울특별시 송파구 올림픽로 300, 120동 1604호',     'GENERAL', 1500, '2026-08-14 21:00:00'),
(10, '한시우', 'siwoo.han@example.kr',    '010-3301-1110', '울산광역시 남구 삼산로 261, 105동 902호',          'DORMANT',  300, '2026-09-02 13:30:00'),
(11, '서지아', 'jia.seo@example.kr',      '010-3301-1111', '세종특별자치시 한누리대로 2130, 304동 401호',      'GENERAL', 2200, '2026-10-08 16:50:00'),
(12, '권현준', 'hyunjun.kwon@example.kr', '010-3301-1112', '서울특별시 강남구 테헤란로 427, 203동 1301호',     'VIP',     4750, '2026-11-01 09:15:00');

-- 4-4. 주문 샘플 데이터 (16건)
INSERT INTO orders (
    order_id, member_id, product_id, order_qty, unit_price, order_status, receiver_name, receiver_phone, shipping_address, delivery_memo, ordered_at
) VALUES
(1,  1,  8,  2, 45000, 'DELIVERED', '김영수', '010-4100-9001', '충청북도 청주시 상당구 상당로 150, 101동 402호',     '추석 선물용입니다. 파손 주의 부탁드립니다.', '2026-09-28 11:20:00'),
(2,  2,  9,  2, 39000, 'DELIVERED', '이서윤', '010-3301-1102', '경기도 성남시 분당구 판교역로 152, 302동 1104호',    '문 앞에 놓아주세요.',                         '2026-10-25 14:10:00'),
(3,  3,  6,  1, 24000, 'DELIVERED', '박도현', '010-3301-1103', '부산광역시 해운대구 센텀중앙로 90, 201동 1903호',   '경비실에 맡겨주세요.',                       '2026-10-30 16:45:00'),
(4,  4,  5,  3, 16000, 'DELIVERED', '최지우', '010-3301-1104', '대구광역시 수성구 달구벌대로 2436, 108동 801호',    '김장용이라 싱싱한 것으로 부탁드려요.',       '2026-11-03 09:30:00'),
(5,  5,  1,  2, 38000, 'DELIVERED', '정하은', '010-3301-1105', '인천광역시 연수구 컨벤시아대로 165, 503동 1402호',  '배송 전 문자 연락 부탁드립니다.',            '2026-11-10 13:15:00'),
(6,  6,  10, 2, 18500, 'CANCELLED', '강준서', '010-3301-1106', '광주광역시 서구 상무중앙로 78, 102동 305호',        '수령 일정 변경으로 취소합니다.',             '2026-11-14 10:05:00'),
(7,  7,  2,  3, 22000, 'DELIVERED', '조수빈', '010-3301-1107', '대전광역시 유성구 대학로 99, 405동 702호',          '공동현관 비밀번호 #1234',                    '2026-11-22 18:20:00'),
(8,  8,  7,  2, 42000, 'DELIVERED', '윤미라', '010-5200-8812', '서울특별시 서초구 반포대로 58, 112동 603호',        '부모님 댁 선물 배송입니다.',                 '2026-11-29 12:00:00'),
(9,  9,  12, 4, 15000, 'DELIVERED', '장채원', '010-3301-1109', '서울특별시 송파구 올림픽로 300, 120동 1604호',      '사무실 간식용입니다.',                       '2026-12-03 15:40:00'),
(10, 1,  3,  2, 34000, 'SHIPPING',  '김민준', '010-3301-1101', '서울특별시 마포구 월드컵북로 212, 104동 502호',     '부재 시 문 앞 보관 요청',                    '2026-12-09 11:10:00'),
(11, 2,  13, 1, 28000, 'SHIPPING',  '이서윤', '010-3301-1102', '경기도 성남시 분당구 판교역로 152, 302동 1104호',    '신선 유지 포장 부탁드립니다.',               '2026-12-10 09:50:00'),
(12, 11, 4,  3, 19500, 'PREPARING', '서지아', '010-3301-1111', '세종특별자치시 한누리대로 2130, 304동 401호',       '무르지 않게 포장 부탁해요.',                 '2026-12-11 17:25:00'),
(13, 12, 14, 2, 14500, 'PREPARING', '권현준', '010-3301-1112', '서울특별시 강남구 테헤란로 427, 203동 1301호',      '파손 주의 스티커 부착 부탁드립니다.',        '2026-12-12 08:40:00'),
(14, 8,  15, 2, 13000, 'ORDERED',   '윤예준', '010-3301-1108', '경기도 수원시 영통구 광교중앙로 145, 601동 2201호', '금요일 오전 도착 희망',                      '2026-12-12 19:15:00'),
(15, 5,  1,  1, 38000, 'ORDERED',   '정철민', '010-6300-7741', '부산광역시 수영구 광안해변로 219, 103동 1205호',    '지인 선물용입니다.',                         '2026-12-13 10:05:00'),
(16, 12, 9,  1, 39000, 'ORDERED',   '권현준', '010-3301-1112', '서울특별시 강남구 테헤란로 427, 203동 1301호',      NULL,                                         '2026-12-13 14:30:00');
