-- =====================================================================
-- 상가 공간분석 플랫폼 — DB 스키마 v1.0
-- 대상: Supabase (PostgreSQL 15+ / PostGIS)
-- 사용법: Supabase 대시보드 → SQL Editor → 전체 붙여넣기 → Run
--        (또는 `python scripts/dbx.py -f supabase/schema.sql` — .env 의
--         SANGGA_DATABASE_URL 로 직접 실행한다)
-- =====================================================================
--
-- ✅ **라이브와 일치한다 (2026-08-13 기준)**
--   `2026-08-13_search_scope_gate` 까지의 마이그레이션을 이 파일에 모두 반영했다.
--   2026-08-11 의 대조는 문서를 믿는 게 아니라 **라이브에서 직접 떠서 기계로 비교**했다:
--     · 함수 — pg_get_functiondef 본문을 문자 단위로 대조
--     · 인덱스 — pg_indexes 이름 집합을 대조 (죽은 식 인덱스 3개 제거)
--     · 컬럼 — information_schema.columns 로 저장 컬럼 3개 확인
--   ⛔ 앞으로 마이그레이션을 라이브에 적용하면 **이 파일에도 같이 반영할 것.**
--      어긋난 채로 두면 "새 환경 구축"이 조용히 다른 DB 를 만들어 낸다.
--      (실제로 11c 의 `search_key` 가 빠진 걸 아무도 몰랐다 — 이 파일만 보면
--       검색이 통째로 깨지는 DB 가 만들어졌을 것이다.)
--   ℹ️ 이제 사람이 안 세도 된다 — `tests/test_schema_migration_sync.py` 가 마이그레이션을
--      날짜순으로 재생해 이 파일에 빠진 것·죽은 것이 있으면 빨간불을 낸다.
--      개수를 여기 적어 두면 그 숫자가 먼저 낡으므로 일부러 적지 않는다.
--
-- 구조: 필지(parcel) → 건물(building) → 호실(unit) 3층
--   아파트는 2층으로 충분했지만 상가는 호실 단위까지 내려가야 한다.
--
-- 층 표기 규칙 (절대 규칙):
--   지상 n층 = n / 지하 n층 = -n / 옥탑 = 99 / 불명 = NULL
--   0을 쓰지 말 것. 지하와 결측이 섞이면 집계가 오염된다.
-- =====================================================================

create extension if not exists postgis;
-- 상호명 부분검색용. **`extensions` 스키마에 둔다**(2026-09-23a — Supabase 보안 고문 경고
-- "Extension in Public" 해소, 라이브 실측 `pg_trgm | extensions | 1.6`).
-- 아래 색인들이 `gin_trgm_ops` 를 스키마 없이 적어도 되는 것은 postgres 롤의 search_path 가
-- `"$user", public, extensions` 이기 때문이다(라이브 `pg_roles.rolconfig` 실측).
-- ⚠️ **이 파일은 그 롤 설정을 스스로 만들지 않는다** — 그 값이 없는 창고에 이 파일을 돌리면
--    색인 생성이 "연산자 클래스 없음"으로 멈춘다. 이미 만든 색인은 연산자 클래스를 OID 로
--    붙잡고 있어 스키마를 옮겨도 그대로 돈다.
create extension if not exists pg_trgm with schema extensions;

-- =====================================================================
-- 앞으로 만들 **함수**는 PUBLIC 에게 열린 채 태어나지 않는다 (2026-09-01b)
-- =====================================================================
-- ⛔ **이 줄이 여기(첫 `create function` 앞)에 있어야 하는 이유** — 2026-09-01 2차
--    적대검증에서 잡혔다. 원래는 권한 절(파일 2/3 지점)에 있었는데, 기본권한은
--    "**앞으로** 만드는 것"에만 걸리므로 **그 줄 위에서 만들어지는 함수 16개는 여전히
--    PUBLIC 에게 열린 채 태어났다.** 지금 라이브에 PUBLIC EXECUTE 가 남아 있는 9개가
--    정확히 그 16개 안에 있다 — 즉 정본만으로 새 창고를 세우면 **같은 누출이 그대로
--    재현**됐다. 시험(test_api_schema_migration.py)이 이 줄의 **위치**까지 지킨다.
--
-- ⛔ **`in schema` 를 붙이지 말 것.** 붙이면 공식 문서가 말하는 '효과 없음'이 된다:
--      "This command has no effect, unless it is undoing a matching GRANT:
--       ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;"
--    스키마별 기본권한은 전역 기본값에 **더하기만** 할 뿐 빼지 못한다. PostgreSQL 내장
--    기본값이 새 함수에 PUBLIC EXECUTE 를 주므로(공식 문서 §5.8 표 5.2), `anon`·
--    `authenticated` 만 회수해 온 지금까지의 줄들은 **PUBLIC 을 한 번도 못 막았다.**
--
-- ⚠️ 전역이라 **postgres 가 만드는 함수 전부**에 걸린다(public·api 뿐 아니라 어느 스키마든).
--    · 기존 객체는 한 개도 안 바뀐다 — 기본권한은 "앞으로"에만 적용된다.
--    · 다른 롤(supabase_admin 등)이 만드는 것에는 안 걸린다 — 그물이지 대체재가 아니라,
--      **만든 자리 `revoke` 관습은 그대로 유지**한다.
--    · ⚠️ **확장(extension)도 함수다.** 앞으로 postgres 로 `create extension` 이나
--      `alter extension … update` 를 돌리면 그 확장 함수들이 PUBLIC 실행 불가로 태어난다
--      (이 DB 의 pgcrypto·uuid-ossp·pg_stat_statements 49개가 postgres 소유다).
--      그때는 그 확장에 대해 필요한 롤에 개별 `grant execute` 를 준다.
--      ⓘ 현재 실피해 0 — 컬럼 기본값에서 uuid/crypt 를 쓰는 자리가 0행이고, anon 은
--        표에 직접 못 닿는다.
--
-- 되돌리기 한 줄: `alter default privileges grant execute on functions to public;`
alter default privileges revoke execute on functions from public;

-- =====================================================================
-- L0. bjd_code — 법정동코드 (행정표준코드관리시스템, code.go.kr)
-- =====================================================================
-- PNU 조립·시군구코드 조회의 기준 테이블. 존재/폐지 이력을 모두 보관한다.
-- 폐지된 코드도 지우지 않는 이유: 과거 실거래(수십 년 전 계약)가 그 시절 코드로
-- 찍혀 있을 수 있어, 폐지 코드까지 남겨둬야 과거 데이터 조인이 끊기지 않는다.
create table if not exists bjd_code (
  bjd_code      char(10)  primary key,             -- 법정동코드 10자리
  sigungu_code  char(5)   not null,                -- bjd_code 앞 5자리. 실거래가 API 조회 키·parcel.sigungu_code 조인용
  bjd_nm        text      not null,                -- 법정동명 전체 원본 (예: '서울특별시 종로구 청운동')
  sido_nm       text,                              -- 시도명 (법정동코드 자릿수 계층으로 상위 코드 행에서 파생. 세종처럼 시도 전용 코드가 없으면 시군구 레벨 행의 이름을 그대로 사용)
  sigungu_nm    text,                              -- 시군구명 (파생, 그 레벨 행이 없으면 NULL. '용인시 처인구'처럼 시 아래 구가 있으면 합쳐서 보관)
  emd_nm        text,                              -- 읍면동명 (파생, 그 레벨 행이 없으면 NULL)
  ri_nm         text,                              -- 리명 (파생, 리 레벨 행이 아니면 NULL)
  is_active     boolean   not null,                -- true=존재 / false=폐지
  updated_at    timestamptz default now()
);

comment on table bjd_code is '법정동코드 전체자료(code.go.kr /etc/codeFullDown.do). 폐지 코드 포함 전량 적재';
comment on column bjd_code.sigungu_code is 'PNU 19자리 = 법정동코드(10) + 대지구분(1) + 본번(4) + 부번(4) 조립의 1단계 재료';

create index if not exists idx_bjd_sigungu on bjd_code (sigungu_code);
create index if not exists idx_bjd_active  on bjd_code (is_active);

-- =====================================================================
-- L1. parcel — 필지
-- =====================================================================
create table if not exists parcel (
  pnu             char(19)  primary key,            -- 필지고유번호 19자리
  bjd_code        char(10)  not null,               -- 법정동코드
  sigungu_code    char(5)   not null,               -- 실거래가 API 조회 키
  sido_nm         text,
  sigungu_nm      text,
  emd_nm          text,
  jibun           text,                             -- '358-1'
  road_addr       text,
  land_area_m2    numeric(12,2),
  jimok           text,                             -- 지목
  use_zone        text,                             -- 용도지역
  road_contact    text,                             -- 도로접면 ★ 상가 가격 최대 변수
  land_price      integer,                          -- 개별공시지가 원/㎡
  land_price_year smallint,
  lat             double precision,
  lng             double precision,
  geom            geometry(Point, 4326),
  updated_at      timestamptz default now()
);

comment on column parcel.road_contact is '광대로한면/중로각지/세로한면 등. 상가 단가를 배 단위로 가르는 변수';

create index if not exists idx_parcel_sigungu on parcel (sigungu_code);
create index if not exists idx_parcel_geom    on parcel using gist (geom);
-- get_data_freshness 의 `max(t.updated_at) from parcel t` 를 받친다(없으면 111만 행 전수).
-- 2026-09-27 라이브 실측 2.2~3.1초(anon 제한 3초) → 이 색인. 마이그레이션 2026-09-27b
-- (라이브는 concurrently 로 만들었다 — 정본은 새 창고용이라 그냥 만든다).
-- ⓘ 2026-10-12b 부터 그 필지 줄은 updated_at 이 아니라 land_price_year 를 읽는다(바로 아래 색인) —
--   이 색인이 받치는 신선도 줄은 이제 없다 — 10-12b 를 되돌릴 때(옛 updated_at 판정) 쓰는 되돌리기용이다.
--   되돌리기 창이 지나면 지울 후보(지금은 지우지 않는다 · 다른 쓰임은 지울 때 실측).
create index if not exists idx_parcel_updated_at on parcel (updated_at);
-- get_data_freshness 의 `max(t.land_price_year) from parcel t` 를 받친다(2026-10-12b — 필지 줄의
-- 기준을 공시 연도로 · 사장님 결정 2026-10-12). 색인 전 라이브 실측 2,174ms(Parallel Seq Scan ·
-- anon 제한 3초). 라이브는 concurrently 로 만든다 — 정본은 새 창고용이라 그냥 만든다.
create index if not exists idx_parcel_land_price_year on parcel (land_price_year);
-- 주소 검색용 인덱스는 parcel 에 없다 — 검색은 parcel 이 아니라 검색 전용 요약표
-- mv_search_parcel 을 읽고, 그 표의 idx_msp_road_key·idx_msp_jibun_key 가 받친다
-- (아래 §검색 전용 요약표). parcel 위의 같은 색인 둘(idx_parcel_road_key·
-- idx_parcel_jibun_key)은 2026-08-13 요약표 전환 뒤로 안 쓰여 2026-10-01b 로 지웠다.

-- =====================================================================
-- L2. building — 건물
-- =====================================================================
create table if not exists building (
  bld_id          text      primary key,            -- pnu + '_' + 관리건축물대장PK(mgmBldrgstPk).
                                                      -- 동명칭이 아닌 이유: 같은 동명칭인데 서로 다른
                                                      -- 대장(별동·재건축 이력)이 실재하고(강남구 23그룹
                                                      -- 실측), 동명칭 텍스트는 정부 데이터 갱신으로
                                                      -- 바뀔 수 있어 영속 키로 부적합하다.
  pnu             char(19)  not null references parcel(pnu) on delete cascade,
  dong_nm         text,
  bld_nm          text,
  total_area_m2   numeric(12,2),                    -- 연면적
  ground_floors   smallint,
  under_floors    smallint,
  approve_date    date,                             -- 사용승인일
  main_use        text,                             -- 주용도
  -- ⚠️ numeric(6,2)(최대 9,999.99)였다가 2026-08-11 넓혔다. 원본에 건폐율이
  --    79,095% 인 행이 있어(전체 24만 중 7행) 적재가 통째로 멈췄다.
  --    집계에 쓸 때는 반드시 상한을 걸어 거를 것 — 한 행이 평균을 흔든다.
  bcr             numeric(10,2),                    -- 건폐율 (소스 오류값 포함)
  far             numeric(7,2),                     -- 용적률
  parking_cnt     integer,
  is_jiphap       boolean default false,            -- 집합건물 여부
  updated_at      timestamptz default now()
);

comment on column building.is_jiphap is '집합건물만 실거래가에 층이 나온다. 일반건축물(통건물)은 지번도 일부만 공개';

comment on column building.total_area_m2 is
  '연면적 ㎡. 원본에 오기입이 섞여 있다 '
  '(2026-08-24 라이브 실측: 24만 동 중 100만㎡ 초과 6동, 그 급에서만 오기입 확률이 높다). '
  '화면은 100만㎡ 초과를 미상 처리한다(FloorStack MAX_TOTAL_AREA_M2) — 걸리는 수가 눈에 띄게 '
  '늘면 상한이 아니라 원본 적재를 의심할 것. 미기재는 0으로 온다(0 = 미상, 같은 날 실측 1,204동).';

comment on column building.bcr is
  '건폐율 %. 정의상 0~100 이지만 원본에 소스 오류가 섞여 있다 '
  '(2026-08-11 실측: 전체 24만 행 중 7행이 1만%를 넘고 최댓값 79,095%). '
  '⚠️ 평균·분포 등 집계에 쓸 때는 반드시 상한을 걸어 거를 것 — 한 행이 통계를 통째로 흔든다. '
  'numeric(6,2)였을 때 그 7행이 적재를 통째로 멈춰 23,351행이 유실됐다(2026-08-11d로 해소).';

create index if not exists idx_building_pnu on building (pnu);
create index if not exists idx_building_nm  on building using gin (bld_nm gin_trgm_ops);
-- 마이그레이션 2026-09-27b — get_data_freshness 의 `max(t.updated_at) from building t` 를 받치려고 걸었다
-- (2026-09-27 실측 64ms). ⓘ 2026-10-15a 부터 신선도 함수는 이 칸을 안 읽는다(건축물대장 줄 = 판 표지
--   ledger_release.release_ym). 표지 명령(publish_ledger_release.py)도 구로 묶어 building 전체를 훑으므로
--   이 색인을 안 쓴다 — 지금 이 색인을 쓰는 곳은 없다(10-15a 를 되돌리면 다시 쓴다). 지울지는 별건.
create index if not exists idx_building_updated_at on building (updated_at);

-- ── 건축물대장 판 표지 ledger_release (2026-10-15a) ──────────────────────────────
-- 신선도 표 건축물대장 줄의 기준(판 YYYYMM)을 읽는 한 줄 표지. building 표엔 판 칸이 없고
-- max(updated_at) 은 적재가 반쯤 끝난 순간에도 '오늘'이 된다 — 그래서 30개 구를 다 넣은 뒤
-- 사람이 scripts/publish_ledger_release.py --ym <판> 으로 올린다. get_data_freshness 보다 **앞**에 둔다.
create table if not exists ledger_release (
  id          int primary key default 1 check (id = 1),
  release_ym  char(6) not null check (release_ym ~ '^\d{6}$'),
  loaded_at   timestamptz not null default now()
);

comment on table ledger_release is
  '건축물대장 판 표지 — 한 줄뿐(id = 1 · 2026-10-15a). 신선도 표 건축물대장 줄의 기준(판)이 이 칸을 읽는다. '
  '30개 구를 다 넣은 뒤 사람이 python scripts/publish_ledger_release.py --ym <판> 으로 올린다(앞으로만 · '
  '열린 구 전부가 지난 표지 뒤에 적재됐을 때만). 0줄이면 신선도 줄의 기준이 비고 post_load.py --check 가 '
  '[사고]로 잡는다. 공개키 접근 0(RLS 켬 + 정책 0 + 권한 회수)';
comment on column ledger_release.release_ym is
  '지금 다 들어 있는 건축물대장 판(YYYYMM — 건축HUB 일괄 파일의 기준월). N월 판은 (N+1)월 20일 무렵 게시된다';
comment on column ledger_release.loaded_at is
  '표지를 적은 시각. publish_ledger_release.py 가 다음 판을 올릴 때 열린 구마다 max(building.updated_at) 이 '
  '이 시각 뒤인지 본다(대장 적재기가 갱신 행에도 적재 시각을 싣는다 — 2026-10-15)';

alter table ledger_release enable row level security;

-- ⛔ Supabase 는 새 표를 anon 에 자동으로 연다(pg_default_acl) — 만든 자리에서 닫는다.
revoke all on ledger_release from public, anon, authenticated;

-- 처음 한 줄 = 10-14 대장 8월 판 30개 구 적재가 끝난 시각(운영 DB 실측 2026-10-15: 새 건물 99동의 마지막
-- updated_at = 15:46:41 KST · 15:48 은 그 세션 기록). 이미 있으면 건드리지 않는다
-- (정본을 다시 돌려도 지금 표지를 되돌리지 않게).
insert into ledger_release (id, release_ym, loaded_at)
values (1, '202608', '2026-10-14 15:48:00+09')
on conflict (id) do nothing;

-- =====================================================================
-- 건물 표시명 — 동명칭 폴백 + 개인 성명 가리기 (2026-08-08e)
-- =====================================================================
-- 건축물대장에는 이름 칸이 둘이다. bld_nm(건물명)만 보면 **이름이 있는데 못 찾는
-- 건물이 404개** 생긴다 — dong_nm(동명칭)에만 진짜 이름이 든 경우다.
-- 실측(2026-08-08): bld_nm 없음 7,044 중 dong_nm 있음 688, 그 중 '주건축물제1동'
-- 같은 일반 라벨 284를 뺀 404가 진짜 이름(7층 이상 43개). 라이브에서 '노보텔'·
-- 'WeWork Building'·'강남텔레피아빌딩'이 전부 0건이었다.
--
-- 그리고 bld_nm 5,361개 중 93개가 '… 단독주택 (김남연)' 형태로 **개인 성명**을
-- 담고 있다(괄호 안 값 빈도가 거의 전부 1회 = 사람 이름의 특징).
--
-- 검색도 표시도 building_display_nm() 하나만 쓴다 → "보이는 것 = 검색되는 것".
-- 원본 표의 값은 건드리지 않는다(되돌릴 수 있게). 내보낼 때만 가린다.

-- 건물명 끝의 (사람이름)을 지운다. 괄호 안이 건물 지칭어면 그대로 둔다
-- ('썬프라자(태양빌딩)'·'은하빌딩2(신관)'은 보호). 이름만 남으면 NULL 로 돌려
-- 동명칭 폴백이 이어받게 한다. IMMUTABLE — 이 식 위에 인덱스를 걸어야 하기 때문.
-- search_path 고정(2026-09-23a — 보안 고문 경고 "Function Search Path Mutable" 해소).
-- ⚠️ SET 절이 붙은 SQL 함수는 플래너가 인라인하지 못한다. 이 함수는 재 보니 차이가 작아
--    (list_parcel_buildings 20~23ms vs 18~20ms) 고정을 유지한다. 행마다 불려 차이가 컸던
--    search_key 는 일부러 안 박았다(2026-09-23b·c, 그 함수 머리 참조 · 같은 이유의 price_floor_band 는 결정 0041 로 지움).
create or replace function mask_person_name(nm text)
returns text
language sql
immutable
parallel safe
set search_path = public, extensions, pg_temp
as $$
  select case
    when nm is null then null
    when nm ~ '\([가-힣]{2,4}\)\s*$'
     and nm !~ '\([가-힣]*(빌딩|타워|하우스|플라자|프라자|스퀘어|센터|주택|상가|본관|별관|신관|구관|아파트|오피스|사옥|회관|시장)[가-힣]*\)\s*$'
    then nullif(btrim(regexp_replace(nm, '\s*\([가-힣]{2,4}\)\s*$', '')), '')
    else nm
  end
$$;

comment on function mask_person_name(text) is
  '건물명 끝의 (사람이름)을 지운다. 원본 표는 그대로 두고 내보낼 때만 가린다. '
  'IMMUTABLE — 이 식 위에 인덱스를 걸기 위해 필요하다';

-- 화면에 보일 이름: 건물명(성명 가림) → 동명칭(일반 라벨 제외) → NULL
-- 일반 라벨 = 이름이 아니라 "몇 번째 동인지"를 적은 것. 실측 상위 15종
-- (주건축물제1동 190·가동 12·나동 11·1동 8·2동 7·A동 7·B동 6·1 5·주건축물제2동 2·
--  D동 2·근린생활시설 2·다동 1·2 1·C동 1·3동 1)을 아래 한 줄이 전부 덮는다.
--
-- ⛔ 아래 `public.` 을 떼지 말 것 (2026-08-08 실패로 확인).
--    CREATE INDEX 가 도는 동안 Postgres 는 보안을 위해 search_path 를
--    `pg_catalog, pg_temp` 로 **일시적으로 바꾼다**(공식 문서 명시). 그 순간
--    public 이 안 보이므로 이름만 적은 `mask_person_name(...)` 은
--    "함수가 존재하지 않습니다"(42883)로 실패하고 마이그레이션 전체가 되돌아간다.
--    함수가 없어서가 아니라 **그 순간에만 안 보여서** 나는 오류다.
create or replace function building_display_nm(bld_nm text, dong_nm text)
returns text
language sql
immutable
parallel safe
set search_path = public, extensions, pg_temp   -- 2026-09-23a (mask_person_name 머리 참조)
as $$
  select coalesce(
    nullif(btrim(public.mask_person_name(bld_nm)), ''),
    case
      when btrim(coalesce(dong_nm, '')) = '' then null
      when btrim(dong_nm) ~ '^((주|부속)?건축물)?(제)?[0-9]*동$|^[가-힣]동$|^[A-Za-z]동$|^[0-9]+$|^(근린생활시설|본관|별관|신관|구관|관리동|경비실|주차장|창고)$'
        then null
      else btrim(dong_nm)
    end
  )
$$;

comment on function building_display_nm(text, text) is
  '§8.1 화면에 보일 건물 이름. 건물명(성명 가림) → 동명칭(일반 라벨 제외) → NULL. '
  '검색과 표시가 이 함수 하나만 쓰므로 "보이는 것 = 검색되는 것"이 항상 일치한다';

-- ── 표시명 저장 컬럼 (2026-08-13) ───────────────────────────────────────────
-- 뷰가 위 함수를 **직접 부르면 그 함수를 anon 에게 열어 둘 수밖에 없다** — 뷰 안에서
-- 부르는 함수의 실행 권한은 뷰 소유자가 아니라 **접속한 롤**로 검사되기 때문이다.
-- 실제로 2026-08-10 에 함수를 닫자 층별 스택 화면이 401 로 죽어 되돌려야 했다.
-- 그래서 값을 미리 계산해 컬럼에 담고, 뷰는 컬럼만 읽는다 => 함수를 닫아도 화면이 산다.
-- (덤으로 뷰가 행마다 정규식을 두 번씩 돌리지 않는다.)
--
-- 검색 함수(search_buildings)는 security definer 라 소유자 권한으로 돌므로 함수를 그대로
-- 불러도 된다 — 그래서 거기까지 바꾸지는 않았다(고칠 이유가 없는 곳은 안 건드린다).
--
-- ⚠️ 테이블 정의부가 아니라 여기 있는 이유: 이 컬럼이 쓰는 함수가 바로 위에서 정의된다.
-- ⚠️ generated ... stored 는 IMMUTABLE 함수만 쓸 수 있다 — 위 두 함수 다 IMMUTABLE 이다.
alter table building
  add column if not exists display_nm text
  generated always as (building_display_nm(bld_nm, dong_nm)) stored;

comment on column building.display_nm is
  '화면에 보일 건물 이름 = building_display_nm(bld_nm, dong_nm) 을 미리 계산해 둔 값. '
  '뷰가 함수를 직접 부르면 그 함수를 anon 에게 열어야 하므로, 값을 컬럼에 담아 함수를 닫는다(2026-08-13). '
  '라이브 실측: 242,631행 전부에서 함수 결과와 0건 차이.';

-- ── 건물 사양 칸 8개 (2026-10-11c · 물결 2-1 · 결정 0036) ───────────────────────
-- 건축물대장 표제부 원값 그대로 — 0 은 0, 빈 문자열은 NULL(적재기 load_building_ledger.py 의
-- build_building_record · 내진 여부는 '1'→true · '0'→false · 그 밖→NULL). 뜻풀이는 화면 몫이다.
-- ⚠️ 표 정의부가 아니라 여기 있는 이유: 라이브는 저장 컬럼 둘(display_nm · nm_key) **뒤**에 붙였다
--    (마이그레이션 2026-10-11c). 정본에서 nm_key 는 아래 §검색 키 절(그 칸이 쓰는 함수 뒤)에 붙고,
--    이 칸들은 아래 v_floor_stack 이 읽으므로 그 **앞**이어야 한다 — 그래서 새 환경에서는 nm_key 만
--    이 칸들 뒤로 간다. 칸 차례에 기대는 곳은 없다(api.building 의 `select *` 를 쓰는 적재기는 이름으로 쓴다).
alter table building
  add column if not exists elevator_ride   smallint,
  add column if not exists elevator_emgen  smallint,
  add column if not exists ho_cnt          integer,
  add column if not exists strct_nm        text,
  add column if not exists seismic_design  boolean,
  add column if not exists seismic_ability text,
  add column if not exists energy_grade    text,
  add column if not exists green_grade     text;

comment on column building.elevator_ride is
  '승용 승강기 대수(건축물대장 표제부 rideUseElvtCnt 원값 · 빈값 NULL). '
  '0 = 대장 미기재가 섞여 있다(2026-10-11 실측: 강남 지상 11층 이상의 24% 가 승강기 0) — 뜻풀이는 화면 몫(2026-10-11c)';
comment on column building.elevator_emgen is
  '비상용 승강기 대수(표제부 emgenUseElvtCnt 원값 · 빈값 NULL). '
  '0 = 대장 미기재가 섞여 있다(2026-10-11 실측: 강남 지상 11층 이상의 24% 가 승강기 0) — 뜻풀이는 화면 몫(2026-10-11c)';
comment on column building.ho_cnt is
  '호수(표제부 hoCnt 원값 · 빈값 NULL). '
  '0 은 대부분 정상값이다 — 일반건축물은 호 구분이 없어 0 이 정상(2026-10-11 원본 실측: 30개 구 일반건축물 185,540동 중 181,124동 97.6% 가 0)이고, '
  '집합건물 표제부도 57,091동 중 41,254동(72%)이 0 이다 — 뜻풀이는 화면 몫(2026-10-11c)';
comment on column building.strct_nm is
  '구조 이름(표제부 strctCdNm 원값 · 빈값 NULL)(2026-10-11c)';
comment on column building.seismic_design is
  '내진 설계 적용 여부(표제부 rserthqkDsgnApplyYn — ''1''=true · ''0''=false · 빈값·그 밖=NULL). '
  '1988년 전 건물은 거의 다 false — 법이 없던 때이고 미기재와 섞여 있다. 내진 의무 대상이 아닌 작은 건물도 false — '
  '2010년 이후 지은 건물도 강남 19%·대전 중구 28% 가 false(2026-10-11 원본 실측) · 화면은 true 일 때만 적는다(2026-10-11c)';
comment on column building.seismic_ability is
  '내진 능력(표제부 rserthqkAblty 원값 · 빈값 NULL). 채움 0.4~8.5% — 화면에 안 낸다(사장님 결정 2026-10-11 · 2026-10-11c)';
comment on column building.energy_grade is
  '에너지 효율 등급(표제부 engrGrade 원값 · 빈값 NULL). 채움 0.4~8.5% — 화면에 안 낸다(사장님 결정 2026-10-11 · 2026-10-11c)';
comment on column building.green_grade is
  '녹색 건축 등급(표제부 gnBldGrade 원값 · 빈값 NULL). 채움 0.4~8.5% — 화면에 안 낸다(사장님 결정 2026-10-11 · 2026-10-11c)';

-- 도우미 함수는 공개 롤에게 열지 않는다 — 뷰·검색 함수가 소유자 권한으로 대신 부른다.
-- ⚠️ `from public`만으로는 부족하다 — PUBLIC은 실제 롤이 아니라 가상 그룹이라,
--    Supabase가 새 함수 생성 시 anon·authenticated에게 자동으로 거는 **직접
--    GRANT**는 회수되지 않는다(PostgreSQL 공식 sql-revoke.html: "revoking ...
--    from PUBLIC does not necessarily mean that all roles have lost ...
--    privilege: those who have it granted directly ... will still have it").
--    라이브 실측(2026-08-10): 이 줄만 있던 상태에서 anon 공개키로 두 함수를
--    RPC 직접 호출하면 둘 다 HTTP 200이었다 — 반드시 anon·authenticated에서
--    직접 회수해야 한다(2026-08-10_revoke_helper_fns_from_anon.sql 참조).
revoke all on function mask_person_name(text) from public, anon, authenticated;
revoke all on function building_display_nm(text, text) from public, anon, authenticated;

-- 검색용 인덱스는 여기 없다 — 아래 **§검색 키** 절에서 저장 컬럼(building.nm_key)에 건다.
-- 이름이 둘 다 없는 건물은 NULL 이라 색인되지 않는다 = 이름으로는 안 찾힌다(의도).

-- =====================================================================
-- L2-a. building_floor — 층별개요 ★ 층별 스택 뷰(§8.6)의 재료
-- =====================================================================
-- 건축HUB getBrFlrOulnInfo. 호실(unit)과 달리 **모든 건물**에 존재한다.
-- 전유공용면적(=unit)은 집합건물에만 있어 강남 실측 1,083/5,903 = 18.35%에서
-- 막히지만, 층별개요는 5,903/5,903 = 100%다(2026-08-07 raw 63,053행 실측,
-- 건물 귀속 실패 0건). 그래서 스택 뷰는 "호실 쌓기"가 아니라 "층 쌓기"로 만든다.
--
-- 한 행 = "그 층의 한 용도 구획". 원본은 한 층이 용도별로 여러 줄로 쪼개져 온다
-- (실측: 어느 4층 하나가 사무소·일반음식점 5개·예식장 4개·복도·계단 등 19줄).
-- 층 하나로 뭉쳐 담지 않는 이유: 뭉치는 건 뷰로 언제든 되지만 버린 세부는
-- 되살릴 수 없다. 뭉쳐 보려면 v_building_floor_stack을 쓴다.
--
-- ⚠️ 원본에는 행을 1:1로 가리킬 자연키가 없다 — (건물·층·용도·세부용도·
-- 제외여부·부속구분)을 전부 합쳐도 713그룹이 중복이다(같은 층에 같은 이름의
-- 일반음식점 7구획 등). 그래서 unit과 똑같이 **같은 키는 면적을 합산**하고
-- 합쳐진 원본 줄 수를 src_row_cnt에 남긴다. 남은 후보인 rnum(응답 내 순번)은
-- 대장에 행이 하나만 추가·삭제돼도 뒤가 통째로 밀리므로 영속 키가 못 된다.
create table if not exists building_floor (
  floor_id       text     primary key,   -- bld_id + '_' + 층 + '_' + 용도코드 + '_' + 세부용도 + '_' + 플래그
  bld_id         text     not null references building(bld_id) on delete cascade,
  pnu            char(19) not null,                -- 조회 최적화용 비정규화 (unit과 같은 관례)
  floor_no       smallint,                         -- 지상n=n / 지하n=-n / 옥탑=99 / 불명=NULL
  flr_gb_nm      text,                             -- '지상'/'지하'/'옥탑' 원본 이름표
  flr_no_nm      text,                             -- '지3층'·'옥탑1층' 등 원본 표기
  main_purps_cd  text,                             -- 주용도코드
  main_purps_nm  text,                             -- 주용도명 ★ 스택 뷰 '업종' 열의 재료
  etc_purps      text,                             -- 기타용도 — 실제 쓰임새가 여기 있다('예식실'·'계단실')
  strct_nm       text,                             -- 구조
  area_m2        numeric(12,2),                    -- 같은 키 원본 행들의 면적 합
  area_excluded  boolean  not null default false,  -- true = 연면적 산정 제외분
  is_annex       boolean  not null default false,  -- true = 부속건축물
  src_row_cnt    smallint,                         -- 이 행으로 합쳐진 원본 줄 수
  updated_at     timestamptz default now(),
  constraint chk_bf_floor check (floor_no is null or floor_no <> 0)
);

comment on table building_floor is
  '건축HUB 층별개요(getBrFlrOulnInfo). 한 행 = 그 층의 한 용도 구획. §8.6 층별 스택 뷰의 유일한 재료';
comment on column building_floor.area_excluded is
  'areaExctYn=1. 계단실·물탱크실·옥탑 등 연면적 산정에서 빠지는 부분. 데이터 근거(2026-08-07 강남 실측): '
  '층별개요 면적을 전부 더하면 표제부 연면적과 ±1% 일치가 64.1%인데, 이 행들을 빼면 82.6%로 오른다. '
  '부속건축물까지 빼면 81.7%로 도로 떨어지므로 부속은 연면적에 포함된다. 임대 가능 면적에 가까운 값이 '
  '필요하면 area_excluded=false만 합산할 것';
comment on column building_floor.floor_no is
  '옥탑은 층수가 몇이든 99 하나로 합쳐진다(절대 규칙 4). 실측상 옥탑1~옥탑19층이 존재하므로 '
  '원본 층 표기가 필요하면 flr_no_nm를 볼 것';
comment on column building_floor.src_row_cnt is
  '원본에 자연키가 없어 같은 키 행을 합산했다. 2 이상이면 그 층에 같은 용도 구획이 여럿이라는 뜻';

create index if not exists idx_bf_bld   on building_floor (bld_id, floor_no);
create index if not exists idx_bf_pnu   on building_floor (pnu, floor_no);
create index if not exists idx_bf_purps on building_floor (main_purps_cd);

-- =====================================================================
-- L3. unit — 호실 ★ 분석 주력
-- =====================================================================
create table if not exists unit (
  unit_id       text     primary key,               -- bld_id + '_' + floor + '_' + ho
  bld_id        text     not null references building(bld_id) on delete cascade,
  pnu           char(19) not null,                  -- 조회 최적화용 비정규화
  floor_no      smallint,                           -- 지상n=n / 지하n=-n / 옥탑=99 / 불명=NULL
  ho            text,
  excl_area_m2  numeric(10,2),                      -- 전용면적
  floor_use     text,                               -- 층별 주용도 (층별개요)
  lat           double precision,
  lng           double precision,
  geom          geometry(Point, 4326),
  updated_at    timestamptz default now(),
  constraint chk_floor_not_zero check (floor_no is null or floor_no <> 0)
);

create index if not exists idx_unit_bld   on unit (bld_id, floor_no);
create index if not exists idx_unit_pnu   on unit (pnu);
-- ⓘ 옛 idx_unit_geom (gist (geom)) 자리다 — 2026-10-01b 로 지웠다. unit.geom 을 조건으로 쓰는
--    곳이 없어 통계 초기화(2026-07-24) 뒤 한 번도 안 쓰였다(113MB).
create index if not exists idx_unit_floor on unit (floor_no) where floor_no is not null;

-- =====================================================================
-- L3-a. unit_business — 호실별 업종 분기 스냅샷 ★ append only
-- =====================================================================
-- 절대 UPDATE/DELETE 하지 않는다. 분기마다 INSERT만.
-- 공실 이력·점포 생존기간이 전부 여기서 나온다. 소급 수집 불가.
create table if not exists unit_business (
  snapshot_ym   char(6)  not null,                  -- '2026Q3' 또는 '202609'
  biz_no        text     not null,                  -- 상가업소번호
  unit_id       text,                               -- 매칭 실패 시 NULL 허용
  pnu           char(19),
  floor_no      smallint,
  ho            text,
  biz_name      text,                               -- 상호명 ★ 검색 킬러 기능
  branch_nm     text,
  cat_l_cd      char(2),
  cat_l_nm      text,
  cat_m_cd      char(4),
  cat_m_nm      text,
  cat_s_cd      char(6),
  cat_s_nm      text,
  ksic_cd       text,                               -- 표준산업분류
  road_addr     text,
  lat           double precision,
  lng           double precision,
  geom          geometry(Point, 4326),
  created_at    timestamptz default now(),
  primary key (snapshot_ym, biz_no),
  constraint chk_ub_floor check (floor_no is null or floor_no <> 0)
);

comment on table unit_business is '분기 스냅샷. append only. 이전 분기에 있고 이번에 없으면 폐업/이전 = 공실 후보';
comment on column unit_business.biz_no is '상가업소번호. 이웃 분기 사이 95~99% 가 같은 번호로 이어진다(2026-10-31 조사 C · 서울·대전) — 가게 이력(store_history · 결정 0045 PR④)의 주 열쇠. 끊기는 자리 셋: 2017Q3 번호 체계 단절(그 분기는 읽지 않는다) · 2024Q4 대량 재발급(이웃 분기 겹침 대전 0.788·서울 0.761 — 층 모름 줄은 보조 열쇠로 못 이어 같은 가게가 두 줄로 나뉠 수 있다) · 분기당 약 1% 재발급(보조 열쇠 = 같은 땅·층·정규화 상호로 잇는다 · scripts/build_store_history.py). 대전 번호 65% 에 박힌 20220806 은 발급일 도장이지 시계열이 끊기는 자리가 아니다(2015Q4 파일에도 있다). 옛 글 「업종분류 개편 시 번호가 새로 생성되어 연계 불가」는 실측과 어긋나 2026-11-01a 에 고쳤다.';

-- ── 지하인데 층 모름 칸 (2026-10-14a · 물결 2-2c · 결정 0036) ─────────────────────
-- 원본 층정보가 숫자 없이 지하 표시만('지' — 2026-10-13 원본 전수 실측으로 이 꼴뿐)인 가게. floor_no 는 NULL
-- 그대로 두고(절대 규칙 4) 이 칸만 true. 판정 = scripts/normalize_floor.py is_basement_without_number(재구현 금지).
-- ⛔ 👤 D1(2026-10-13) — 이 칸이 생긴 뒤 적재한 분기만 true/false, 그 전 분기는 NULL(append only · 거슬러 채우지 않는다).
-- ⚠️ 표 정의부가 아니라 여기 있는 이유: 라이브는 마이그레이션 2026-10-14a 가 표 **맨 뒤**에 붙였고,
--    정본↔마이그레이션 대조 가드(tests/test_schema_migration_sync.py)는 `add column <이름>` 꼴을 알아본다
--    (building 의 2026-10-11c 칸과 같은 꼴). 칸 차례에 기대는 곳은 없다(api.unit_business 의 `select *`
--    를 쓰는 적재기는 이름으로 쓴다).
alter table unit_business
  add column if not exists floor_basement_unknown boolean;

comment on column unit_business.floor_basement_unknown is
  '지하인데 층 모름 — 원본 층정보가 숫자 없이 지하 표시만(실측 "지") · floor_no 는 NULL 그대로(층 번호를 지어내지 않는다). '
  '이 칸이 생긴 뒤 적재한 분기만 true/false, 그 전 분기는 null(append only — 거슬러 채우지 않는다 · 👤 2026-10-13 D1). '
  '판정 = scripts/normalize_floor.py is_basement_without_number(2026-10-14a)';

-- 칸이 true 면 floor_no 는 NULL — 층을 아는 가게에 '층 모름' 표시가 붙으면 업종 층 줄이 한 가게를 두 번 센다.
-- ⓘ 라이브는 NOT VALID 로 붙인 뒤 VALIDATE 했다(2026-10-14a — 1.5GB 를 ACCESS EXCLUSIVE 안에서 훑지 않으려고).
--    새 환경은 표가 비어 있어 바로 검증된 제약으로 붙인다(결과 상태가 같다 — convalidated = true).
--    drop … if exists 를 앞에 둔 것은 이 파일을 다시 돌려도 멈추지 않게(add constraint 에는 if not exists 가 없다).
alter table unit_business
  drop constraint if exists chk_ub_basement_unknown,
  add constraint chk_ub_basement_unknown
  check (floor_basement_unknown is not true or floor_no is null);

create index if not exists idx_ub_unit     on unit_business (unit_id, snapshot_ym);
-- ⚠️ 옛 `idx_ub_pnu (pnu, snapshot_ym)` 자리다(2026-08-22c 에서 지웠다). 앞 두 칸이 같고
--    업종 네 칸이 include 로 더 붙어 있어 **완전한 대체**다 — 옛것을 되살리면 105MB 를
--    그냥 두 번 쓰게 된다(2026-08-22a 가 idx_ub_snapshot_floor 에 한 정리와 같다).
-- ⛔ include 칸을 지우지 말 것(업종 네 칸 + 2026-10-09c 의 floor_no). 반경 업종·층 집계가 이 칸들 때문에 힙에 안 간다.
--    최악 표본(중구 `1114013400101890026` — 이웃 1,414필지·점포 4,433곳)에서 **찬 캐시**
--    2,383ms → 적용 직후 `list_industry_mix()` 전체 **44.5ms**(반경 집계만 14.7ms ·
--    **Heap Fetches 0** · Index Only Scan, 2026-08-22 라이브 실측).
--    ⚠️ 더운 캐시로는 차이가 안 보인다(옛 인덱스로도 23ms) — 지키는 것은 **첫 방문자**다.
--    지워도 **에러는 안 나고 느려지기만 한다** — 가장 늦게 발견되는 종류의 회귀다.
-- ⓘ 이 파일에서는 문장 순서가 상관없다. 마이그레이션(2026-08-22c)에서는 옛 idx_ub_pnu 를
--    지우는 문장을 **맨 끝**에 둔다 — drop index 의 ACCESS EXCLUSIVE 락이 커밋까지 유지돼
--    앞에 두면 물질화뷰 굽는 27초 내내 unit_business 읽기가 줄을 서기 때문이다.
-- ⛔ 다섯째 include `floor_no` 는 2026-10-09c 에 더했다(물결 2-2 업종별 층 분포) — 반경 층 집계
--    (list_industry_floors 의 rsub)가 층 칸을 꺼내는데 include 에 없어 Index Scan → 힙 방문이었다
--    (강남 1168010600109420015 · 음식 I2 · 찬 캐시 3,292ms · read 4,539쪽 / 더운 12ms — 적용 전 실측).
--    칸 순서는 마이그레이션과 같아야 한다 — post_load --check 의 정본 색인 점검이 INCLUDE 를 순서까지 대조한다.
-- ⛔ 여섯째 include `floor_basement_unknown` 은 2026-10-14c 에 더했다(물결 2-2c) — 반경 층 집계가 층 묶음을
--    (floor_no, floor_basement_unknown) 둘로 정하게 되어(2026-10-14b) 꺼내는 칸이 하나 늘었다. 빠지면 09c 가
--    고친 힙 방문(찬 캐시 3초대)이 돌아온다. 적용 순서 = 14a(칸) → 14c(이 색인) → 14b(함수).
create index if not exists idx_ub_pnu_cat  on unit_business (pnu, snapshot_ym)
  include (cat_l_cd, cat_l_nm, cat_m_cd, cat_m_nm, floor_no, floor_basement_unknown);
-- ⚠️ 옛 `idx_ub_name (biz_name gin_trgm_ops)` 자리다(2026-09-09c 에서 지웠다 — 결정 0028).
--    **쓰는 코드가 0건**이었고, 그럴 수밖에 없었다: '카페' 같은 2글자 검색어는 trigram
--    선별력이 없어 이 색인을 **아예 안 타고** 277만 행을 통째로 훑었다(라이브 실측 7.6초).
--    상호명으로 찾는 일은 이제 필지별 가게 이름 요약표(mv_parcel_store_names)의
--    idx_mpsn_names 가 한다(구 안 1.2만 행, 2글자 10ms). 되살리면 186MB 를 그냥 쓰게 된다
--    — 되살리지 말 것.
-- ⓘ 옛 idx_ub_cat (cat_s_cd, snapshot_ym) · idx_ub_geom (gist (geom)) 자리다 — 2026-10-01b 로
--    지웠다. idx_ub_cat 은 업종 소분류를 조건으로 읽는 곳이 없어 한 번도 안 쓰였다(23MB) —
--    업종 소분류로 거르는 기능(docs/상세계획.md §6.5 업종 프로파일 · §6.6 점포 생존기간)을
--    만들 때 그 쿼리의 계획을 보고 다시 판단한다. idx_ub_geom 은 2026-08-22 07:06 뒤로 안
--    쓰였다(137MB — 상권 안 점포를 세는 mv_district_industry_mix 는 상권 쪽 idx_district_geom
--    으로 조인한다, 2026-10-01 EXPLAIN · 09-27·10-01 갱신 때도 사용 횟수 그대로).
-- 각주 집계(v_coverage_stats) 전용 **커버링** 인덱스 — 뷰가 쓰는 세 컬럼이 다 들어
-- 있어 힙에 안 간다(Index Only Scan). 없으면 pkey(snapshot_ym, biz_no)로 인덱스는
-- 타지만 행마다 힙 페이지를 한 번씩 방문해(최신 스냅샷 63.5만 행 = 버퍼 63.6만 회)
-- **캐시가 식은 첫 요청만 3초 제한을 넘겨 500**이 된다. 따뜻하면 200이라 재현이
-- 어렵다. 실측(2026-08-11f): 버퍼 636,527 → 698, 힙 방문 0, 1,028ms → 131ms, 8.6MB.
-- ⚠️ pnu 가 세 번째로 들어간 이유(2026-08-22a): 집계가 "서비스 지역만" 세게 되면서
--    where 절이 pnu 를 읽는다. 빼면 그 순간 위 500 이 그대로 재발한다.
--    (옛 2-컬럼 인덱스는 이것의 앞부분이라 중복 — 2026-08-22a 에서 지웠다.)
-- ℹ️ 2026-08-22d 부터 이 집계를 미리 계산해 두므로(mv_coverage_stats) 이 인덱스가
--    받쳐 주는 것은 **화면 요청이 아니라 post_load 의 갱신**이다. 여전히 필요하다 —
--    빠지면 갱신이 277만 행의 힙을 되짚어 적재 마무리가 길어진다.
create index if not exists idx_ub_snapshot_floor_pnu on unit_business (snapshot_ym, floor_no, pnu);


-- ── 3) unit_business 의 "절대 UPDATE/DELETE 금지"가 말로만 있었다 ───────────
-- 분기 스냅샷은 포털에서 내려가면 **재수집이 불가능**하다(CLAUDE.md 절대 규칙 6).
-- 그래서 이 표는 append-only 로 쓰기로 했고 적재기도 그렇게 동작한다
-- (load_sangkwon_snapshot.py 는 ignore-duplicates 만 쓴다 — 2026-08-13 grep 확인:
--  UPDATE·DELETE 를 하는 코드가 한 줄도 없다).
-- 그런데 그 약속이 **주석에만** 있었다. 주석은 실수로 돌린 SQL 한 줄을 못 막는다.
--
-- ⚠️ 정당한 정비가 필요하면(예: 잘못 적재된 분기를 걷어내기) 잠깐 끄고 하면 된다:
--      alter table unit_business disable trigger unit_business_append_only;
--      ... 정비 ...
--      alter table unit_business enable trigger unit_business_append_only;
--    끄는 것 자체가 "지금 되돌릴 수 없는 일을 한다"는 신호가 되도록 일부러 한 단계 둔다.
-- ⚠️ 문(statement) 단위 트리거다. 한 가지 함정을 알고 있어야 한다 — PostgreSQL 은
--    `insert ... on conflict do update` 에서 **문 단위 UPDATE 트리거를 (한 행도 안 바뀌어도)
--    발동**시킨다. 지금 적재기는 unit_business 에 `ignore-duplicates`(= do nothing) 만 쓰므로
--    안 걸리지만(2026-08-13 확인: load_sangkwon_snapshot.py 141행 `"unit_business":
--    "ignore-duplicates"`), 누군가 `merge-duplicates` 로 바꾸면 적재가 통째로 막힌다.
--    그건 사고가 아니라 **의도한 경보**다 — append-only 를 깨는 변경이기 때문이다.
create or replace function unit_business_append_only()
returns trigger
language plpgsql
set search_path = public, extensions, pg_temp   -- 2026-09-23a (mask_person_name 머리 참조)
as $$
begin
  raise exception
    'unit_business 는 append-only 입니다 (시도: %). 분기 스냅샷은 포털에서 내려가면 '
    '재수집이 불가능합니다(절대 규칙 6). 정말 필요하면 트리거를 잠깐 끄고 하세요: '
    'alter table unit_business disable trigger unit_business_append_only;', tg_op
    using errcode = 'restrict_violation';
end
$$;

drop trigger if exists unit_business_append_only on unit_business;
create trigger unit_business_append_only
  before update or delete on unit_business
  for each statement
  execute function unit_business_append_only();

comment on function unit_business_append_only() is
  'unit_business 의 append-only 불변식을 DB 에서 강제한다. 주석으로만 있던 약속을 '
  '실제 방어로 바꾼 것(2026-08-13). 적재기는 ignore-duplicates 만 쓰므로 영향이 없다';

-- ── 4) 분기 표지 snapshot_release — 새 분기는 '다 넣은 뒤 한 번에' (결정 0035 · 2026-10-07a) ──
-- 화면이 보는 점포 분기를 `max(snapshot_ym)` 이 아니라 이 한 줄짜리 표지판에서 읽는다.
-- 적재기(load_sangkwon_snapshot.py)는 한 트랜잭션이 아니라 약 2시간 동안 1,000행씩 올리므로,
-- `max()` 를 보면 첫 1,000행이 들어가는 순간부터 손님이 **반쯤 찬 새 분기**를 본다.
--   loaded_ym    = 다 들어온 분기. 적재기가 전국 적재 + 교차검증 통과 뒤 api.mark_snapshot_loaded 로 적는다.
--                  요약표 여섯(mv_parcel_store_names · mv_coverage_stats · mv_district_industry_mix ·
--                  mv_district_industry_floor — 2026-10-09 층 분포 추가 · mv_industry_mix_median — 2026-10-12 가운데값 추가 ·
--                  mv_industry_mix_median_m — 2026-10-13 중분류 가운데값 추가)이 이 칸으로 굽는다.
--   published_ym = 화면이 보는 분기. post_load.py 가 요약표를 loaded_ym 으로 구운 뒤 올린다 —
--                  이 UPDATE 한 줄에 실시간 셋(v_floor_stack · list_district_buildings · get_data_freshness)과
--                  요약표가 **한순간에** 같은 분기를 말한다.
-- ⛔ 0줄이 되면 화면 가게 칸이 **조용히** 빈다(하위질의가 null) — id = 1 한 줄 제약 + 처음 한 줄 +
--    `post_load.py --check` 의 [사고]가 지킨다. 되돌리기·확인은 scripts/publish_snapshot.py.
-- ⛔ 읽는 쪽은 함수가 아니라 **스칼라 하위질의**로 읽는다(뷰 안의 함수는 anon 권한으로 검사된다 —
--    알려진한계 §4). 하위질의는 InitPlan 으로 한 번만 계산돼 예전 max() 와 같은 모양이다.
create table if not exists snapshot_release (
  id            int primary key default 1 check (id = 1),
  loaded_ym     char(6) not null check (loaded_ym ~ '^\d{6}$'),
  loaded_at     timestamptz not null default now(),
  loaded_rows   int,
  published_ym  char(6) not null check (published_ym ~ '^\d{6}$'),
  published_at  timestamptz not null default now()
);

comment on table snapshot_release is
  '결정 0035 분기 표지 — 한 줄뿐(id = 1). loaded_ym = 다 들어온 분기(적재기가 RPC 로 · 요약표가 이 칸으로 굽는다), '
  'published_ym = 화면이 보는 분기(post_load.py 가 요약표를 구운 뒤 올린다). 0줄이면 화면 가게 칸이 조용히 빈다 — '
  'post_load.py --check 가 [사고]로 잡는다. 공개키 접근 0(RLS 켬 + 정책 0 + 권한 회수)';
comment on column snapshot_release.loaded_ym is
  '다 들어온 분기(YYYYMM). 적재기가 전국 적재 + 교차검증 통과 뒤 api.mark_snapshot_loaded 로 적는다 — loaded_ym 이하인 분기는 무시(앞으로만 — 같은 분기 재실행·옛 분기 백필이 표지를 끌어내리지 않게)';
comment on column snapshot_release.loaded_rows is
  '표지를 적을 때 적재기가 센 그 분기 행 수(교차검증 값) — post_load.py --check 가 지금 행 수와 대조해 다르면 [주의]';
comment on column snapshot_release.published_ym is
  '화면이 보는 분기(YYYYMM). post_load.py 가 분기와 무관한 판정을 지난 뒤 분기 요약표 셋 굽기·분기 대조와 같은 트랜잭션에서 loaded_ym 으로 올린다(커밋 순간 넷이 함께 바뀜) — 되돌리기는 publish_snapshot.py --ym';

alter table snapshot_release enable row level security;

-- ⛔ Supabase 는 새 표를 anon 에 자동으로 연다(pg_default_acl) — 만든 자리에서 닫는다.
revoke all on snapshot_release from public, anon, authenticated;

-- 처음 한 줄 = 2026-10-06 라이브 상태(202606 2,772,484행) — 적용 직후 화면은 그대로다.
-- 이미 있으면 건드리지 않는다(정본을 다시 돌려도 지금 표지를 되돌리지 않게).
insert into snapshot_release (id, loaded_ym, loaded_at, loaded_rows, published_ym, published_at)
values (1, '202606', now(), 2772484, '202606', now())
on conflict (id) do nothing;

-- =====================================================================
-- L3-b. transaction — 실거래 (매매만. 상가 임대는 데이터가 없음)
-- =====================================================================
create table if not exists transaction (
  tx_id         text     primary key,               -- 해시 (중복 방지)
  pnu           char(19),                           -- 통건물은 조립 실패 가능 → NULL 허용
  bld_id        text,
  sigungu_code  char(5)  not null,
  emd_nm        text,
  bld_nm        text,
  floor_no      smallint,                           -- 정규화된 정수
  bld_area_m2   numeric(10,2),
  land_area_m2  numeric(12,2),
  price_won     bigint   not null,
  unit_price    numeric(14,2)                       -- 원/㎡ (생성 컬럼)
                generated always as (
                  case when bld_area_m2 > 0 then price_won / bld_area_m2 end
                ) stored,
  contract_ym   char(6)  not null,
  contract_day  smallint,
  build_year    smallint,
  tx_type       text,                               -- '집합' / '일반'
  main_use      text,
  created_at    timestamptz default now(),
  constraint chk_tx_floor check (floor_no is null or floor_no <> 0)
);

-- pnu 가 채워진 행은 7.8%뿐이다(2026-08-13 실측: 22,662행 중 1,757행). 조회는 항상 값이
-- 있는 pnu 를 찾으므로 NULL 을 뺀 부분 인덱스로 충분하다(idx_unit_floor 와 같은 방식).
create index if not exists idx_tx_pnu    on transaction (pnu, contract_ym) where pnu is not null;
-- 사다리 L6(같은 법정동 = PNU 앞 10자리) 전용 **표현식** 인덱스 (2026-08-22b).
-- L6 조건은 `substr(t.pnu,1,10) = …` 라 위 idx_tx_pnu 로는 못 탄다(인덱스는 pnu 원본
-- 순서인데 조건은 자른 값이다). 성적표 §1 기준 채택의 53%가 L6 이고 이 조회는
-- **층 수 × 호출**만큼 도니, 거래가 쌓일수록 그대로 느려진다.
-- 부분 조건을 idx_tx_pnu 와 같게 맞춘 이유: substr(NULL) 은 어차피 `=` 로 안 걸린다
-- (뜻은 같고 인덱스만 작아진다 — 실거래에는 PNU 없는 행이 많다).
create index if not exists idx_tx_pnu10_ym on transaction (substr(pnu, 1, 10), contract_ym) where pnu is not null;
create index if not exists idx_tx_region on transaction (sigungu_code, contract_ym);
create index if not exists idx_tx_floor  on transaction (sigungu_code, floor_no, contract_ym);
-- get_data_freshness 의 `max(t.contract_ym) from transaction t` 를 받친다(위 idx_tx_* 는 앞 칸이
-- pnu·sigungu_code 라 못 받친다 · 2026-09-27 실측 75ms). 마이그레이션 2026-09-27b
create index if not exists idx_tx_contract_ym on transaction (contract_ym);

-- 지분 거래 표시(2026-10-08a · 물결 0-2b). 국토부 원본 `shareDealingType` 이 '지분'이면 true.
-- 건물 일부 몫만 사고판 거래라 ㎡당 단가가 같은 구·같은 층 일반 거래의 약 0.39배로 낮게 나온다
-- (docs/research/share-deals-2026-10.md). 목록(list_parcel_transactions)에는 그대로 나가고,
-- 단가 계산(참고 시세 L2·L4·L5·L6 · mv_sigungu_tx_stats · mv_sigungu_tx_yearly 의 단가·n·면적)
-- 에서만 뺀다. 건수(n_all·floor_missing)는 지분도 센다(👤 결정 2026-10-08).
-- ⓘ tx_id 에는 안 들어간다 — 재적재는 같은 행을 갱신한다(load_transactions.make_tx_id).
alter table transaction
  add column if not exists is_share boolean not null default false;

comment on column transaction.is_share is '지분 거래(국토부 shareDealingType=''지분'') — 건물 일부 몫만 사고판 거래라 ㎡당 단가가 낮게 나온다. 목록에는 그대로 내고 단가 계산(참고 시세·구 층대 단가·동네 단가 흐름의 단가·표본·면적 중앙값)에서만 뺀다. 건수는 센다(2026-10-08a)';

-- =====================================================================
-- L4. district — 상권 (사전계산 대상 ★ 엔진 패턴)
-- =====================================================================
-- 전국 수천 개 규모. 미분양 엔진과 같은 크기라 지표 전부 사전계산 가능.
create table if not exists district (
  district_id     text primary key,
  district_nm     text,
  -- 소스(서울 상권분석서비스)가 쓰는 4종을 **그대로** 넣는다:
  --   골목상권 / 발달상권 / 전통시장 / 관광특구   (2026-08-14 적재 실측 1,650개)
  -- 예전 주석은 '역세권/근린/대학가/오피스/관광' 이었는데, 자료를 보기 전에 적어 둔
  -- 추측이었다. 억지로 매핑하면 '전통시장' 처럼 갈 곳 없는 종류가 생겨 정보가 날아간다.
  district_type   text,
  sigungu_code    char(5),
  geom            geometry(MultiPolygon, 4326),
  center_lat      double precision,
  center_lng      double precision,
  area_m2         numeric(14,2),
  store_cnt       integer,
  franchise_ratio numeric(5,2),                     -- 상권 성숙도 지표
  dna_vector      jsonb,                            -- 8차원 유사도 벡터
  metrics         jsonb,                            -- 정규화 점수 0~100
  raw_metrics     jsonb,                            -- 원본값 (주석 표시용)
  computed_at     timestamptz
);

-- ── 출처 컬럼 (2026-08-14) ──────────────────────────────────────────────────
-- ⚠️ 테이블 정의부 안이 아니라 여기 있는 이유: 마이그레이션과 **같은 문장**이라야
--    정본↔마이그레이션 대조가 눈으로도, 드리프트 가드(tests/test_schema_migration_sync.py)
--    로도 된다. 가드는 `add column <이름>` 형태만 알아본다.
alter table district
  add column if not exists source_nm text;

-- 출처 없는 행이 생기는 순간 화면의 출처 줄이 **소리 없이** 사라진다(공공누리 1유형은
-- 출처표시가 의무다). 에러가 아니라 "한 줄이 안 보일" 뿐이라 아무도 눈치채지 못하므로
-- DB 가 막게 한다. 쓰는 경로는 적재기 둘뿐이고 둘 다 값을 담는다(2026-08-14 실측).
alter table district
  alter column source_nm set not null;

-- ── 이름 칸 저장 방식 = main (2026-09-27, 마이그레이션 2026-09-27d) ─────────────
-- 한 줄에 큰 도형(geom — 이미 main)이 실려 줄이 한 쪽을 넘치면, PostgreSQL 은 저장 방식이
-- extended 인 칸부터 별관(TOAST)으로 내보낸다. 그래서 **작은 이름**(최대 85B·38B)이 쫓겨나
-- 읽을 때마다 별관을 왕복했다(라이브 실측: source_nm 796행·district_nm 167행이 별관 —
-- 상권 밖 건물의 list_building_districts 가 10,648쪽·16ms → 바꾼 복사본 517쪽·2.5ms).
-- main 이면 geom 보다 뒤에야 밀려나므로 이름은 본관에 남는다.
-- ⚠️ 이 문장은 source_nm 을 더하는 `add column` **뒤**에 있어야 한다(없는 칸엔 못 건다) ·
--    저장 방식은 표 성질이라 적재기(upsert)가 새로 쓰는 줄에도 저절로 적용된다.
-- district_id·district_type 은 최대 11B·13B 라 원리상 별관 후보가 아니어서 두지 않는다.
-- 가드: tests/test_district_name_storage.py
alter table district
  alter column district_nm set storage main,
  alter column source_nm set storage main;

comment on column district.metrics is '정규화 점수. 화면 순위용';
comment on column district.raw_metrics is '원본값. 주석에 출처·기준시점과 함께 노출';
comment on column district.source_nm is
  '이 상권 경계를 어디서 받았나 — **화면에 그대로 보여줄 문구**로 넣는다 '
  '(공공누리 1유형은 출처표시가 의무라 화면에서 지울 수 없다). '
  '소스가 둘 이상이 된 순간(서울시 + 소상공인시장진흥공단) 화면에 박아 둔 고정 문구는 '
  '거짓말이 되므로, 문구를 코드가 아니라 자료가 들고 있게 한다.';

create index if not exists idx_district_geom on district using gist (geom);
create index if not exists idx_district_type on district (district_type);

-- ── district_rone_map — 상권 ↔ 부동산원 임대통계 이름 잇기 (2026-08-14) ────────
-- 상가 임대료 실거래는 존재하지 않으므로(절대 규칙 5) 부동산원이 상권마다 조사해 공표한
-- rent_stat 이 유일한 경로인데(결정 0031 — 공표값을 그대로 나른다, 역산하지 않는다),
-- 두 자료가 상권을 부르는 이름이 서로 다르다. 그 대응을 사람이 한 번
-- 정해 두는 표다.
--
-- 왜 region_code 가 아니라 **이름 경로**인가: rent_stat 의 키는
-- (quarter, region_code, bld_type) 인데 **같은 상권 이름이 bld_type 4종마다 다른
-- region_code** 를 갖는다(대전은 이름 12개 vs 코드 28개, 2026-08-14 실측). 코드 하나를
-- 박으면 그 종류의 통계만 읽히고 나머지 3종이 조용히 사라진다.
--
-- 왜 미매핑 상권에는 **행이 아예 없나**: "모른다"를 NULL·빈 값으로 적으면 조인이 조용히
-- 성립해 엉뚱한 상권의 임대료가 붙는다. 행이 없으면 조인이 안 되고 화면은 "부동산원 조사
-- 대상 상권이 아닙니다"로 비운다(상위 근사(권역)로 메우지 않는다 — 결정 0024 결정 2 · 0031).
-- 없는 매핑을 지어내지 않는 것이 안전장치다.
--
-- ★ PK 가 (district_id, rone_region_nm) 복합인 이유 — 한 상권이 경로 **둘**일 수 있다.
-- 부동산원이 통계 종류(bld_type)마다 서울 권역을 다르게 나눈다(라이브 실측 2026-08-14):
--   · 오피스                 → 서울>여의도마포>{공덕역·당산역·여의도} · 서울>기타>홍대/합정
--   · 소규모·중대형·집합상가 → 서울>영등포신촌>{공덕역·당산역·여의도·홍대/합정}
-- 하나만 고르면 나머지 종류의 통계가 통째로 사라진다. 조회가 (이름 경로, bld_type)으로
-- rent_stat 을 찾을 때 존재하는 쪽이 자연히 골라지므로 bld_type 칸은 두지 않는다.
create table if not exists district_rone_map (
  district_id     text not null references district(district_id),
  rone_region_nm  text not null,          -- rent_stat.region_nm 전체 경로 ("대전>둔산")
  match_method    text not null,          -- 'exact' | 'normalized' | 'token' | 'manual'
  note            text,
  created_at      timestamptz default now(),
  primary key (district_id, rone_region_nm)
);

comment on table district_rone_map is
  'district(상권 경계) → rent_stat(부동산원 임대동향) 상권 이름 잇기. '
  'R-ONE 상권 하나에 district 여럿이 붙고, district 하나도 경로를 **둘까지** 가질 수 있다 '
  '(PK 가 복합인 이유). 부동산원이 bld_type 마다 서울 권역 분할을 달리해 같은 상권이 '
  '오피스는 여의도마포·기타, 상가는 영등포신촌으로 갈리기 때문이다 — 라이브 실측 2026-08-14, '
  '이중 경로 잎 = 공덕역·당산역·여의도·홍대/합정. '
  '⚠️ 이 표에 **없는** district 는 "아직 이을 근거가 없다"는 뜻이며, 그 상태가 정상이다 — '
  '없는 매핑을 지어내면 임대료 추정이 통째로 틀어진다(내부용 표, 화면에 직접 안 나간다).';

comment on column district_rone_map.rone_region_nm is
  'rent_stat.region_nm 의 **전체 경로**를 그대로 적는다. region_code 가 아닌 이유: '
  '같은 상권이라도 bld_type(오피스/중대형상가/소규모상가/집합상가)마다 코드가 달라 '
  '코드로 박으면 나머지 종류의 통계가 조용히 안 읽힌다(2026-08-14 실측).';

comment on column district_rone_map.match_method is
  '어떻게 이었나 — exact(이름 그대로) / normalized(꼬리 시설어를 떼고 같음) / '
  'token(앞말 겹침, 기계 판단) / manual(사람이 지리 지식으로 정함). '
  '나중에 "이 매핑을 얼마나 믿을 수 있나"를 되물을 때의 유일한 근거다.';

comment on column district_rone_map.note is
  'manual 이면 **왜 그렇게 판단했는지**를 적는다(예: 동춘당이 송촌동 소재). '
  '근거 없는 manual 은 다음 사람이 검증할 수 없다.';

-- 역방향 조회용: "이 R-ONE 상권에 붙은 district 가 몇 개인가"(1:N 의 N 쪽).
create index if not exists idx_district_rone_map_region
  on district_rone_map (rone_region_nm);

-- ⛔ 만든 자리에서 바로 닫는다. 아래쪽 `revoke ... on all tables` 에만 기대면 방어가
--    한 겹이고, 그 문장은 **돌리는 그 순간의 표만** 닫는 일회성이다(Supabase 는 새로
--    생기는 표를 anon 에 자동으로 연다 — pg_default_acl). 마이그레이션
--    2026-08-14c 와 **같은 문장**을 여기에도 둬 정본↔라이브가 눈으로도 대조되게 한다.
revoke all on district_rone_map from public, anon, authenticated;

-- =====================================================================
-- L5. rent_stat — 한국부동산원 임대동향조사
-- =====================================================================
-- 상가 임대료 실거래는 존재하지 않는다. 이 통계(부동산원 공표 조사값)가 유일한 경로다.
-- 결정 0031: 층별 임대료(floor_rent)까지 공표값 그대로 나르고, 역산·건물별 추정은 하지 않는다.
create table if not exists rent_stat (
  quarter          char(6) not null,                -- '2026Q2'
  region_code      text    not null,
  region_nm        text,
  bld_type         text    not null,                -- 오피스/중대형상가/소규모상가/집합상가
  vacancy_rate     numeric(5,2),                    -- 공실률 %
  rent_per_m2      numeric(10,2),                   -- 임대료 천원/㎡
  yield_rate       numeric(5,2),                    -- 수익률 %
  conversion_rate  numeric(5,2),                    -- 전환률 %
  rent_price_index numeric(8,2),
  floor_util_ratio jsonb,                           -- 층별효용비율 {"1":100,"2":45,...}
  created_at       timestamptz default now(),
  primary key (quarter, region_code, bld_type)
);

-- ── 층별 임대료·소득수익률 (2026-10-04a · 결정 0031) ───────────────────────
-- ⚠️ 표 정의부 안이 아니라 여기 있는 이유: 마이그레이션과 **같은 문장**이라야 정본↔마이그레이션
--    대조가 된다(district.source_nm 과 같은 관례 — 가드는 `add column <이름>` 형태를 알아본다).
-- 부동산원은 층 구간별 ㎡당 임대료를 **공표한다**(floor_util 원본의 '임대료' 줄) — 추정이 아니라
-- 조사값이라 그대로 담는다. 효용비율은 그 값 ÷ 1층 값 × 100 그 자체다(최대 차이 0 검산).
alter table rent_stat
  add column if not exists floor_rent jsonb,
  add column if not exists income_yield_rate numeric(5,2);

comment on column rent_stat.floor_util_ratio is '1층=100 기준 층별효용비율(그 층 임대료 ÷ 1층 임대료 × 100 — 부동산원 공표값). 층별 임대료 자체는 floor_rent 에 공표값 그대로 있다(결정 0031). 함수 밖으로 내보내지 않는다(결정 0024 — 내보내면 화면이 언젠가 곱한다)';
comment on column rent_stat.yield_rate is '투자수익률(%) · 분기 값(4를 곱해 한 해 값으로 바꾸지 않는다). 소득수익률은 income_yield_rate';
comment on column rent_stat.floor_rent is '결정 0031 층 구간별 ㎡당 월 임대료(천원/㎡ — 부동산원 층별 임대료 공표값 그대로). 열쇠 = "-1"·"1"~"5"·"6+"(상가 3종) + "6-10"·"11+"(오피스). 0 이하·빈 값은 조사값 없음이라 열쇠를 만들지 않는다. 건물 값이 아니라 조사 상권의 평균이다';
comment on column rent_stat.income_yield_rate is '결정 0031 소득수익률(%) · 분기 값. 투자수익률(yield_rate)과 다른 항목이다(투자 = 소득 + 자본)';

-- =====================================================================
-- 운영: collect_progress — 이어받기 ★
-- =====================================================================
-- 6만 호출을 한 번에 성공시킬 방법은 없다. 중단돼도 이어서 하는 구조가 답.
create table if not exists collect_progress (
  collector     text not null,                      -- 'rtms_commercial'
  scope_key     text not null,                      -- 시군구코드
  period_key    text not null,                      -- 년월
  status        text not null default 'pending',    -- pending/done/failed/skipped
  row_count     integer,
  error_msg     text,
  attempts      smallint default 0,
  updated_at    timestamptz default now(),
  primary key (collector, scope_key, period_key),
  constraint chk_status check (status in ('pending','done','failed','skipped'))
);

create index if not exists idx_progress_pending
  on collect_progress (collector, status) where status = 'pending';

-- =====================================================================
-- 운영: api_quota_log — 일일 호출량 추적
-- =====================================================================
create table if not exists api_quota_log (
  log_date    date not null default current_date,
  collector   text not null,
  api_name    text not null,
  call_count  integer not null default 0,
  primary key (log_date, collector, api_name)
);

-- =====================================================================
-- 뷰: v_unit_current — 최신 분기 기준 호실 현황
-- =====================================================================
create or replace view v_unit_current as
select
  u.unit_id,
  u.bld_id,
  u.pnu,
  u.floor_no,
  u.ho,
  u.excl_area_m2,
  -- ⚠️ 원본 b.bld_nm 이 아니다. 동명칭 폴백 + 개인 성명 가림을 거친 값이다
  --    (v_floor_stack 과 같은 규칙 — 뷰마다 어긋나게 두지 않는다, 2026-08-13).
  b.display_nm as bld_nm,   -- 함수를 부르지 않는다(위 §표시명 저장 컬럼 참조)
  b.approve_date,
  p.road_addr,
  p.road_contact,
  ub.biz_name,
  ub.cat_s_nm,
  ub.snapshot_ym,
  (ub.biz_no is null) as is_vacant,
  u.lat,
  u.lng
from unit u
join building b on b.bld_id = u.bld_id
join parcel   p on p.pnu    = u.pnu
left join lateral (
  select x.biz_no, x.biz_name, x.cat_s_nm, x.snapshot_ym
  from unit_business x
  where x.unit_id = u.unit_id
  order by x.snapshot_ym desc
  limit 1
) ub on true;

comment on view v_unit_current is
  '최신 스냅샷 기준. is_vacant는 D등급(간접 추론) 지표이므로 화면에서 구분 표시할 것. '
  '⚠️ bld_nm은 원본이 아니라 building_display_nm() 결과다(동명칭 폴백 + 개인 성명 가림, 2026-08-13). '
  '⛔ §8.6 층별 스택 뷰에는 쓰지 말 것 — unit_business.unit_id가 라이브 전 행 NULL(상권정보에 호정보가 '
  '없다)이라 이 뷰는 호실 전부를 공실로 판정한다(2026-08-07 강남 파일럿 63,717행에서 처음 실측 · '
  '2026-10-04 호실 표는 2,950,009행). 스택 뷰는 v_floor_stack을 쓴다. '
  '⛔ 호실 구성표 화면도 이 뷰를 쓰지 않는다 — list_unit_floor_summary·list_floor_units(결정 0032). '
  'ℹ️ 린트 0010(security definer view) 의도적 예외 — 원본 표는 RLS로 닫혀 있고 이 뷰가 대신 읽는다';
-- ↑ 설명 글은 2026-10-04c 마이그레이션과 글자 그대로 같다(옛 63,717 문장 · 08-13b 의 ℹ️ 문장 누락을 함께 고침).

-- =====================================================================
-- 뷰: v_building_floor_stack — 층 단위 집계 (§8.6 스택 뷰 1단)
-- =====================================================================
-- building_floor의 용도별 행을 (건물, 층) 하나로 뭉친다. floor_area_m2는
-- 연면적 산정 제외분(계단실·물탱크실 등)을 뺀 값이라 임대 가능 면적에 가깝고,
-- floor_area_gross_m2는 전부 더한 값이다. 세부 구획은 uses(jsonb)에 면적 큰
-- 순으로 남아 있어, 층을 펼쳤을 때 "사무소 684㎡ / 일반음식점 3곳 424㎡"를
-- 그대로 보여줄 수 있다.
create or replace view v_building_floor_stack as
select
  f.bld_id,
  f.pnu,
  f.floor_no,
  max(f.flr_no_nm)  filter (where not f.area_excluded)          as floor_label,
  sum(f.area_m2)    filter (where not f.area_excluded)          as floor_area_m2,
  sum(f.area_m2)                                                as floor_area_gross_m2,
  count(*)          filter (where not f.area_excluded)          as segment_cnt,
  (array_agg(f.main_purps_nm order by f.area_m2 desc nulls last)
     filter (where not f.area_excluded))[1]                     as main_use,
  jsonb_agg(jsonb_build_object(
              'use', f.main_purps_nm, 'detail', f.etc_purps, 'area_m2', f.area_m2)
            order by f.area_m2 desc nulls last)
     filter (where not f.area_excluded)                         as uses
from building_floor f
where f.floor_no is not null                    -- 층을 못 정한 행은 스택에 쌓을 자리가 없다
group by f.bld_id, f.pnu, f.floor_no;

comment on view v_building_floor_stack is
  '층 단위 집계. main_use는 그 층에서 면적이 가장 큰 용도(첫 행이 아니라 최대 면적 기준)';

-- =====================================================================
-- 뷰: v_floor_stack — 층별 스택 뷰 본체 (§8.6)
-- =====================================================================
-- 층 집계에 건물·필지·점포를 붙인다. Phase 2 시점에 채울 수 있는 열은
-- 층·용도·면적·점포 4개다 — 추정 시세는 Phase 3, 공실 이력은 Phase 5 산출물.
--
-- ⚠️ 점포는 (PNU, 층)으로 붙는다 — 상권정보에 호정보가 전수 결측이라 호 단위로는
-- 붙일 방법이 원천적으로 없다(§8.6). 그래서 한 필지에 건물이 여럿이면 **같은 점포가
-- 각 건물에 중복으로 달린다.** bld_cnt_in_pnu > 1인 행은 그 모호성을 안고 있으므로
-- 화면에서 D등급(간접 추론)으로 구분 표시할 것. 강남 실측 5,903건물/5,375필지라
-- 대부분 1이지만 0은 아니다(직접 재현해 확인함).
--
-- ⏳ 아직은 안 터지지만 조건이 갖춰지면 조용히 틀리는 것 둘 — 지금 라이브는 단일
--    분기(202603)·단일 시군구(강남)라 무해하나, 확장 시 반드시 손볼 것:
--   (1) 점포 분기를 표지 published_ym(select r.published_ym from snapshot_release r)으로
--       고른다(결정 0035 — 예전 max(snapshot_ym) 은 적재 2시간 동안 반쯤 찬 새 분기를
--       보여 줬다). 여전히 **전역 한 분기**라, 여러 분기가 쌓인 뒤 어떤 지역이 그 분기에
--       없으면 그 지역 점포가 통째로 안 붙는다(빈 층으로 보임). 지역별 분기로 바꾸거나
--       조회 파라미터로 빼야 한다. Phase 5(분기 누적) 착수 전 필수.
--   (2) 점포 lateral이 (pnu, floor_no)로 찾는데 unit_business에는 (pnu, snapshot_ym)
--       인덱스만 있다. 강남 6.4만 행에선 무해하지만 전국 수백만 행이면
--       (pnu, floor_no, snapshot_ym) 인덱스가 필요하다.
create or replace view v_floor_stack as
select
  s.bld_id,
  s.pnu,
  s.floor_no,
  s.floor_label,
  s.floor_area_m2,
  s.floor_area_gross_m2,
  s.segment_cnt,
  s.main_use,
  s.uses,
  -- ⚠️ 원본 건물명이 아니라 화면에 보일 이름이다(동명칭 폴백 + 개인 성명 가림).
  --    원본은 building.bld_nm 에 그대로 있고, 이 뷰는 내보낼 때만 가린다.
  b.display_nm as bld_nm,   -- 함수를 부르지 않는다(위 §표시명 저장 컬럼 참조)
  b.approve_date,
  b.is_jiphap,
  p.road_addr,
  p.road_contact,
  pb.bld_cnt_in_pnu,
  st.store_cnt,
  st.stores,
  -- ── 건물 스펙 4칸 (2026-08-24a · 로드맵 Wave 2 PR-B) ──────────────────────
  -- 층이 아니라 **건물 한 채**의 값이라 같은 건물의 모든 층 행에 같은 값이 실린다
  -- (화면은 head 행 하나만 읽는다). 원본을 그대로 낸다 — 0 을 NULL 로 바꾸는 것도
  -- 상한을 거는 것도 여기서 하지 않는다. 서버가 뜻을 지어내면 나중에 그 판단을 누가
  -- 어디서 했는지 못 찾는다(집계·백테스트는 원본이 필요하다).
  -- ⛔ 0 은 "0" 이 아니라 **대장 미기재**다 — 롯데월드타워가 주차 0·건폐율 0 으로
  --    들어와 있어 값으로는 둘을 못 가른다. "NULL 이 0행" 은 현재 적재분(서울·대전
  --    30개 구)의 관찰값이지 구조적 보장이 아니다(적재기는 결측을 NULL 로 쓴다 —
  --    load_building_ledger.py 의 _to_float·sum_parking). [C] 전국 적재 후 다시 셀 것.
  --    뜻풀이(0·NULL 둘 다 "미상")는 화면 한 곳에서만 한다.
  b.total_area_m2,          -- 연면적 ㎡ (0 = 미기재)
  b.far,                    -- 용적률 % (0 = 미기재)
  b.bcr,                    -- 건폐율 % (0 = 미기재, 소스 오류로 100 초과 실재)
  b.parking_cnt,            -- 주차 4종(옥내외 × 자주/기계) 합 (0 = 미기재, 일부만 적힌 대장이면 부분합)
  -- ── 2026-08-25a 가 더한 좌표 2칸 (링크로 들어온 사람의 건물 되살리기) ──────
  -- ⛔ parcel.lat/lng **칸이 아니라** geom 에서 뽑는다. 검색(search_buildings)과 상권
  --    판정(list_building_districts)이 전부 geom 을 보므로 같은 칸을 봐야 한다. 칸을
  --    섞으면 같은 건물인데 **들어온 길에 따라 마커 자리가 갈리고**, 에러가 안 나서
  --    못 찾는다("지도 마커는 상권 밖인데 글자는 상권 안") — 2026-08-14e 가 정한 규칙.
  -- ⓘ 필지 도형의 대표 좌표라 한 땅에 건물이 여럿이면 같은 자리에 찍힌다(검색도 동일).
  --    좌표 없는 필지는 NULL 이고 화면은 마커를 생략한다(0,0 으로 채우지 않는다).
  st_y(p.geom)::double precision as lat,
  st_x(p.geom)::double precision as lng,
  -- ── 2026-10-11c 가 더한 건물 사양 5칸 (물결 2-1 · 결정 0036) ─────────────────
  -- 위 스펙 4칸과 같은 결 — **건물 한 채**의 값이라 층마다 되풀이되고, 원값 그대로 낸다.
  -- ⛔ 승강기의 0 에는 대장 미기재가 섞여 있다(2026-10-11 실측: 강남 지상 11층 이상의
  --    24% 가 승강기 0) — "없음"으로 읽을지는 화면 한 곳이 정한다. 호수 0 은 대부분 정상이다
  --    (일반건축물은 호 구분이 없다 — 30개 구 일반건축물 97.6% 가 0 · 집합 표제부도 72% 가 0).
  -- ⛔ 내진 false 에는 1988년 전 건물(법이 없던 때)·내진 의무 대상이 아닌 작은 건물·미기재가 섞여 있다
  --    (2010년 이후 지은 건물도 강남 19%·대전 중구 28% 가 false) — 화면은 true 일 때만 적는다.
  -- ⛔ 내진 능력·에너지 효율 등급·녹색 건축 등급은 여기서 **내보내지 않는다**(채움 0.4~8.5% —
  --    사장님 결정 2026-10-11). 표(building)에만 있다.
  b.elevator_ride,          -- 승용 승강기 대수 (0 = 미기재 섞임)
  b.elevator_emgen,         -- 비상용 승강기 대수 (0 = 미기재 섞임)
  b.ho_cnt,                 -- 호수 (0 = 대부분 정상 — 일반건축물은 호 구분 없음)
  b.strct_nm,               -- 구조 이름 (빈값 = NULL)
  b.seismic_design,         -- 내진 설계 적용 여부 (false 에 1988년 전·작은 건물·미기재 섞임)
  -- 건물 주용도(2026-10-12 PR② 가 더함) — 위 s.main_use(그 층에서 면적이 가장 큰 용도)와 다른 칸이라
  -- 이름을 갈랐다. 화면이 대장 호수를 주거(공동주택·단독주택) 건물에서 숨기는 데 쓴다.
  b.main_use as bld_main_use -- 건물 주용도 (표제부 mainPurpsCdNm 원값 · 빈값 NULL)
from v_building_floor_stack s
join building b on b.bld_id = s.bld_id
join parcel   p on p.pnu    = s.pnu
join lateral (
  select count(*)::int as bld_cnt_in_pnu
  from building b2
  where b2.pnu = s.pnu
) pb on true
left join lateral (
  select
    count(*)::int as store_cnt,
    jsonb_agg(jsonb_build_object('name', ub.biz_name, 'cat', ub.cat_s_nm)) as stores
  from unit_business ub
  where ub.pnu = s.pnu
    and ub.floor_no = s.floor_no
    and ub.snapshot_ym = (select r.published_ym from snapshot_release r)
) st on true;

comment on view v_floor_stack is
  '§8.6 층별 스택 뷰. store_cnt/stores는 (PNU, 층) 매칭이라 bld_cnt_in_pnu>1이면 건물 간 중복 — D등급 표시 필수. '
  '★ 공개 접근: 이 뷰만 anon/authenticated에게 SELECT 허용된다(아래 "공개 접근 정책" 절). '
  '원본 표는 RLS 켬 + 정책 0개 + 권한 회수로 닫혀 있고, 이 뷰가 소유자 권한으로 대신 읽는다. '
  '⚠️ bld_nm은 원본이 아니라 building_display_nm() 결과다(동명칭 폴백 + 개인 성명 가림, 2026-08-08e). '
  '⚠️ total_area_m2·far·bcr·parking_cnt 는 **건물 한 채**의 값이라 층마다 되풀이된다. '
  '0 은 "0" 이 아니라 "대장 미기재"다(NULL 은 현재 적재분 30개 구에서 0행 — 관찰값이지 보장이 아니다. '
  '적재기는 결측을 NULL 로 쓴다: load_building_ledger.py 의 _to_float·sum_parking. 전국 적재 후 다시 셀 것). '
  'bcr 은 소스 오류로 100 을 넘는 행이 있고, parking_cnt 는 주차 4종(옥내외 × 자주/기계) 합이라 '
  '일부만 적힌 대장이면 부분합이다 — 뜻풀이·상한은 화면이 한 곳에서 한다(2026-08-24a). '
  '⚠️ lat·lng 는 **parcel.geom 에서 뽑은** 필지 대표 좌표다(2026-08-25a). parcel 에 있는 lat/lng '
  '칸과는 다른 칸이며, 그 칸을 쓰면 검색·상권판정과 자리가 갈린다(2026-08-14e 규칙). '
  '한 땅에 건물이 여럿이면 같은 자리에 찍힌다 — 검색도 같은 한계다. 좌표 없는 필지는 NULL(마커 생략). '
  '⚠️ elevator_ride·elevator_emgen·ho_cnt·strct_nm·seismic_design 도 건물 한 채의 원값이다(2026-10-11c). '
  '승강기 0 에는 대장 미기재가 섞여 있고(호수 0 은 일반건축물에서 정상) seismic_design false 에는 1988년 전 건물·'
  '내진 의무 밖 작은 건물·미기재가 섞여 있다 — '
  '뜻풀이는 화면이 한다. 내진 능력·에너지·녹색 등급은 표에만 있고 이 뷰는 내보내지 않는다(채움이 낮다). '
  'bld_main_use 는 building.main_use(건물 주용도) 원값이다 — 층 줄의 main_use(그 층 최대 면적 용도)와 다른 칸(2026-10-12). '
  'ℹ️ 린트 0010(security definer view) 의도적 예외 — security_invoker=true로 되돌리면 원본 표 401 + 상호명·성명 노출 확대. '
  '재검토 방아쇠: 공개 배포일 / 지도·반경 검색(§6.4) 착수일';

-- =====================================================================
-- 함수: list_building_districts — 이 건물이 속한 상권 (§8.6 한 줄)
-- =====================================================================
-- district 표는 2026-08-14 에 서울 1,650개로 찼는데(결정 0008) **읽는 코드가 0줄**이었다.
-- 층별 스택 화면의 "속한 상권" 한 줄이 이 함수 하나만 부른다.
--
-- ## 왜 `covered` 를 표에서 직접 세나
--
-- 화면에 "서울만 상권 자료가 있다"고 적어 두면, 대전·부산 상권을 넣는 날 표만 늘고
-- **화면 문구는 낡은 채 남는다**(코드를 한 줄도 안 고쳤는데 거짓말이 시작되는 결함).
-- 결정 0006/0009 의 list_open_sigungu() 와 같은 결로, "그 건물의 시·도에 상권 자료가
-- 실제로 있는가"를 district 표에 직접 물어본다 — 자료가 늘면 화면이 저절로 따라온다.
--
-- ⚠️ `covered=false`("아직 자료가 없는 지역")와 `districts=[]`("자료는 있는데 어느
--    경계에도 안 들어감")는 **다른 상태**다. 화면이 둘을 다르게 말해야 한다.
--
-- ## 왜 겹치면 전부 나열하나
--
-- 한 건물이 상권 여러 개에 걸치는 일이 실제로 있다(결정 0008 검증 때 3,342동). 하나만
-- 골라 보여주면 그 고르는 규칙이 곧 숨은 판단이 된다 — 사장님 결정은 **전부 나열**이다.
-- 정렬은 면적 오름차순(좁은 상권이 더 구체적인 설명이라 먼저) + district_id 로 안정화.
--
-- ## 왜 st_contains 인가
--
-- 결정 0008 의 실측(68.5% / 31.5%)이 바로 이 술어로 나온 숫자다. 술어를 바꾸면
-- (st_intersects·st_dwithin 등) 화면이 그 실측과 어긋난 말을 하게 된다.
--
-- ## 왜 본문에서 함수명으로 한정하나
--
-- 파라미터 이름 bld_id 가 building.bld_id 컬럼과 겹친다. 그냥 `bld_id` 라고 쓰면
-- PostgreSQL 이 컬럼을 우선 집어 `where b.bld_id = b.bld_id`(항상 참 = 전 건물)가 된다.
create or replace function list_building_districts(bld_id text)
returns jsonb
language sql
stable
security definer
set search_path = public
as $$
  with me as (
    select p.geom, left(b.pnu, 2) as sido
    from building b
    join parcel p on p.pnu = b.pnu
    -- 좌표가 없으면 아예 답하지 않는다(covered=false = "모른다"). 여기를 열어 두면
    -- st_contains 가 NULL→거짓으로 흘러 "어느 경계에도 안 든다"는 **단정**이 되어 버린다.
    where b.bld_id = list_building_districts.bld_id
      and p.geom is not null
  ),
  -- 실제로 이 건물을 담고 있는 상권. districts 와 sources 가 **같은 집합**을 보게
  -- 한 번만 정의한다(따로 쓰면 오늘 고친 이 어긋남이 다시 생긴다).
  hit as (
    select d.district_id, d.district_nm, d.district_type, d.source_nm, d.area_m2
    from district d cross join me
    where st_contains(d.geom, me.geom)
  )
  select jsonb_build_object(
    'covered', exists (select 1 from district d cross join me
                       where left(d.sigungu_code, 2) = me.sido),
    'districts', coalesce((
      select jsonb_agg(jsonb_build_object('name', h.district_nm, 'type', h.district_type)
                       order by h.area_m2 asc, h.district_id)
      from hit h
    ), '[]'::jsonb),
    'sources', coalesce((
      select jsonb_agg(s.source_nm order by s.source_nm)
      from (
        select distinct d.source_nm
        from district d cross join me
        where d.source_nm is not null
          -- ★ 두 상태가 갈리는 유일한 지점 (위 주석 ①·② 참조)
          --   상권이 잡혔으면 → 그 상권들의 출처만 ("이 건물은 여기 있다"의 근거)
          --   하나도 안 잡혔으면 → 시·도 전체의 출처 ("어디에도 없다"는 판정의 근거)
          and case when exists (select 1 from hit)
                   then d.district_id in (select h.district_id from hit h)
                   else left(d.sigungu_code, 2) = me.sido
              end
      ) s
    ), '[]'::jsonb)
  );
$$;

comment on function list_building_districts(text) is
  '§8.6 이 건물이 속한 상권 목록. 겹치면 전부 준다(좁은 상권 먼저). '
  'covered=false 는 "그 시·도에 상권 경계 자료가 아직 없다"는 뜻이라 빈 목록(경계 밖)과 다르다 — '
  '지역명을 화면에 박지 않으려고 표에서 직접 센다(자료가 늘면 화면이 저절로 따라온다). '
  'sources 는 화면이 밝힐 출처(district.source_nm)이며 **두 상태에서 의미가 다르다**: '
  '상권이 나열되면 그 상권들의 출처만(안 쓴 자료를 덧붙이면 지어낸 출처가 된다), '
  '"없음" 판정이면 그 시·도 전체의 출처(그 자료 전부를 뒤져서 내린 판정이라 전부가 근거다). '
  'security definer (district·building·parcel 이 anon 에게 닫혀 있어 소유자 권한으로 대신 읽는다. '
  '나가는 것은 상권 이름·종류·출처뿐)';

-- =====================================================================
-- 함수: search_buildings — 건물 검색 (§8.1 진입점)
-- =====================================================================
-- ⛔ 화면에서 "건물 × 층" 뷰를 표본으로 받아 건물로 접지 말 것. 층이 27개인 건물
--    하나가 27줄을 먹으므로 표본이 건물을 대표하지 못하고, 정렬을 bld_id로 주면
--    앞자리가 법정동 코드라 **검색 결과가 한 동네에 갇힌다**(2026-08-08 실측:
--    '빌딩' 매칭 15,068행인데 화면엔 역삼동 69개 건물뿐, '테헤란로' 10,517행 →
--    역삼동 95개뿐. 다른 동네는 재검색해도 안 나왔다).
--
-- 이 함수는 **건물 1개 = 1행**을 돌려주고 total_cnt로 정확한 전체 건수를 함께 준다.
-- 정렬은 지역이 아니라 이름 관련도이고, 층 수·최저/최고층·옥탑 여부까지 한 번에 준다.
--
-- ⚠️ security definer 인 이유: 원본 표가 anon에게 닫혀 있어(아래 공개 접근 정책)
--    이 함수가 소유자 권한으로 대신 읽는다. search_path를 고정해 가로채기를 막고,
--    입력은 파라미터로만 받아 문자열을 이어 붙이지 않는다(주입 4종 시험 통과).
-- 지번(구주소) 한 줄. 실무에서 "역삼동 823-4"로 찾는 일이 많아 검색 대상에 넣었다.
-- ⛔ concat_ws 는 IMMUTABLE 이 아니라 인덱스 식으로 못 쓴다 — text `||` 로 만든다.
create or replace function parcel_jibun_addr(
  sido text, sigungu text, emd text, jibun text
) returns text
language sql
immutable
parallel safe
set search_path = public, extensions, pg_temp   -- 2026-09-23a (mask_person_name 머리 참조)
as $$
  select nullif(btrim(
           coalesce(sido, '')    || ' ' ||
           coalesce(sigungu, '') || ' ' ||
           coalesce(emd, '')     || ' ' ||
           coalesce(jibun, '')
         ), '')
$$;

comment on function parcel_jibun_addr(text, text, text, text) is
  '지번(구주소) 한 줄. 예: 서울특별시 강남구 역삼동 823-4. '
  'parcel.jibun_addr_key 가 이 값을 search_key() 로 정규화해 저장한다.';

-- =====================================================================
-- 검색 키 — 정규화 함수 + 저장 컬럼 + 인덱스 (2026-08-11c · 11e)
-- =====================================================================
-- ① 왜 정규화하나 — **띄어쓰기 하나에 결과가 사라졌다**(라이브에서 발견).
--      '그랑프리빌딩'  → 1건 (찾힘)
--      '그랑프리 빌딩' → 0건 (못 찾음)   ← 같은 건물인데
--    실무에서 띄어쓰기는 사람마다 다르므로 이건 불편이 아니라 결함이다.
--    그래서 비교 전에 양쪽 모두 **공백을 없애고 소문자로** 바꾼다.
--    ⚠️ 어순을 바꾼 검색('빌딩 그랑프리')은 여전히 안 된다 — 흔한 문제는
--       띄어쓰기이지 어순이 아니라서, 가지를 늘리지 않고 이 방법을 택했다
--       (가지를 늘리면 '빌딩' 같은 흔한 단어가 더 느려진다. 알려진한계 참조).
--
-- ② 왜 식이 아니라 **컬럼에 저장**하나 — 식 인덱스는 흔한 검색어에서 3초 제한에
--    걸려 500을 냈다. EXPLAIN(2026-08-11)이 원인을 짚었다:
--      Bitmap Index Scan  → 후보 197,076건 (parcel 전체)
--      Bitmap Heap Scan   Rows Removed by Index Recheck: 196,680 → 최종 396건
--    2글자 검색어('명동')는 trigram 선별력이 없어 후보가 거의 전체가 되는데,
--    인덱스가 '식'이면 **재확인 때마다 regexp_replace 를 다시 돌린다.**
--    197,076번의 정규식이 진짜 시간 도둑이었다. 계산 결과를 컬럼에 담아 두면
--    재확인이 단순 문자열 비교가 된다 — **결과를 자르지 않고** 빨라진다.
--    ⛔ 그래서 식 인덱스(idx_building_display_nm · idx_parcel_road_addr ·
--       idx_parcel_jibun_addr)는 라이브에서 지웠다. 되살리지 말 것.
--
-- ⚠️ generated ... stored 는 IMMUTABLE 함수만 쓸 수 있다. 아래 셋 다 IMMUTABLE 이다.
--
-- ⛔ **search_path 를 박지 않는다**(2026-09-23b). SET 절이 붙으면 플래너가 인라인하지 못하는데,
--    search_stores 가 땅마다 `unnest → search_key → like` 로 행마다 부르므로 그 비용이 그대로
--    드러난다 — 2026-09-23a 에서 박았더니 search_stores('카페') 276~288ms → 334~428ms 로
--    느려져 이 함수만 되돌렸다. 표를 읽지 않는 SECURITY INVOKER 순수 계산이라 탈취 위험은
--    사실상 없고, 보안 고문 경고 1건은 **일부러 남긴다**.
create or replace function search_key(t text)
returns text
language sql
immutable
parallel safe
as $$
  select nullif(lower(regexp_replace(coalesce(t, ''), '\s+', '', 'g')), '')
$$;

comment on function search_key(text) is
  '검색 비교용 정규화 키 — 공백 제거 + 소문자. 인덱스 식과 WHERE 식이 갈라지지 '
  '않도록 전처리를 이 함수 하나로 묶었다(2026-08-11c).';

-- 도우미 함수는 anon 에게 열지 않는다 — 화면은 search_buildings 하나만 부르고,
-- 그 함수가 security definer 라 소유자 권한으로 이들을 대신 호출한다.
-- ⛔ `from public` 만 쓰면 **아무것도 안 닫힌다** — PUBLIC 은 실제 롤이 아니라
--    가상 그룹이라, anon·authenticated 가 **직접** 받은 GRANT 는 그대로 남는다
--    (PostgreSQL 공식 sql-revoke.html + 2026-08-10 라이브 실측으로 확인).
--    그래서 세 대상을 모두 적는다.
revoke all on function search_key(text) from public, anon, authenticated;
revoke all on function parcel_jibun_addr(text, text, text, text) from public, anon, authenticated;

-- ── 저장 컬럼 ────────────────────────────────────────────────────────────────
-- ⚠️ 테이블 정의부가 아니라 여기서 붙이는 이유: 저장 컬럼이 쓰는 함수
--    (search_key · building_display_nm · parcel_jibun_addr)가 그 위에서 정의되므로,
--    테이블을 만드는 시점에는 아직 함수가 없다.
alter table building
  add column if not exists nm_key text
  generated always as (search_key(building_display_nm(bld_nm, dong_nm))) stored;

comment on column building.nm_key is
  '검색용 정규화 이름(공백 제거+소문자). search_buildings 와 idx_building_nm_key 가 이 컬럼을 쓴다. '
  '식 인덱스였을 때는 후보 8만 건마다 regexp 를 다시 돌려 검색이 3초를 넘겼다(2026-08-11e).';

alter table parcel
  add column if not exists road_addr_key text
  generated always as (search_key(road_addr)) stored;

alter table parcel
  add column if not exists jibun_addr_key text
  generated always as (search_key(parcel_jibun_addr(sido_nm, sigungu_nm, emd_nm, jibun))) stored;

comment on column parcel.jibun_addr_key is
  '검색용 정규화 지번주소(공백 제거+소문자). 예: 서울특별시강남구역삼동823-4';

-- ── 저장 컬럼 위의 인덱스 ────────────────────────────────────────────────────
-- 부분 일치(LIKE '%…%')라 gin_trgm_ops 가 필요하다. 없으면 전수 스캔.
create index if not exists idx_building_nm_key on building using gin (nm_key gin_trgm_ops);
-- ⓘ parcel 의 두 주소 칸 위 색인(idx_parcel_road_key·idx_parcel_jibun_key)은 2026-10-01b 로 지웠다.
--    주소 검색이 2026-08-13d 부터 아래 요약표 mv_search_parcel 을 읽어 그 표의 idx_msp_road_key·
--    idx_msp_jibun_key 가 대신하고, parcel 쪽은 그날(08-13) 뒤로 안 쓰였다(78MB·70MB).
--    칸 자체(road_addr_key·jibun_addr_key)는 요약표가 꺼내 가므로 그대로 둔다.

-- =====================================================================
-- 검색 전용 요약표 — 찾힐 수 있는 필지만 (2026-08-13d)
-- =====================================================================
-- 전국 시드로 parcel 이 1,119,149행이 됐지만 건물은 서울·대전 242,631동뿐이다.
-- 늘어난 93만 필지는 **검색 결과가 될 수 없는데도**(건물이 없어 조인에서 탈락)
-- 검색할 때마다 훑혔다 — 2글자 검색어는 trigram 이 못 걸러 표를 통째로 훑기 때문이다.
-- 실측(2026-08-13): '명동' 1,725ms -> 500. 게다가 범위 판정이 건물 없는 필지까지
-- 세어 '명동'(전국 필지 약 10,036 > 상한 6,000)을 **막아 버렸다.**
--
-- 필터로는 안 고쳐진다(EXISTS 4,620ms / 건물에서 출발 2,401ms / 열린 지역만 1,417ms).
-- 비용이 "무엇을 거르나"가 아니라 **"몇 행을 훑나"로 정해지기 때문**이다.
-- => 훑을 표 자체를 작게 만든다: 188,442행(42MB), 같은 스캔 **109ms**(15.8배).
--    ⚠️ 옛 주석의 '25MB'는 인덱스 없는 임시표를 잰 값이었다 — 실제는 42MB(총 63MB).
--
-- ⚠️ **자료를 새로 넣으면 반드시 갱신할 것** (ANALYZE 와 같은 성격의 적재 후 절차):
--      refresh materialized view concurrently mv_search_parcel;
--    안 하면 새로 넣은 건물이 **조용히 검색에서 빠진다**(에러가 아니다).

create materialized view if not exists mv_search_parcel as
select
  pc.pnu,
  substr(pc.pnu, 1, 5)::char(5) as sigungu_code,   -- 검색 범위를 좁히는 칸
  pc.road_addr,
  pc.road_addr_key,
  pc.jibun_addr_key,
  pc.sido_nm,
  pc.sigungu_nm,
  pc.emd_nm,
  pc.jibun
from parcel pc
where exists (select 1 from building b where b.pnu = pc.pnu);

comment on materialized view mv_search_parcel is
  '§8.1 검색 전용 요약표 — **건물이 있는 필지만** 담는다(2026-08-13). 전국 시드로 parcel 이 '
  '112만 행이 됐지만 건물은 서울·대전 24만 동뿐이라, 나머지 93만 필지는 검색 결과가 될 수 없는데도 '
  '매번 훑혔다(명동 1,725ms → 500). 이 표는 188,442행(42MB, 인덱스 포함 63MB)이라 같은 스캔이 109ms 다. '
  'sigungu_code 는 "고른 구 안에서만 검색"(2026-08-13e)에 쓴다. '
  '⚠️ 자료를 새로 넣으면 `python scripts/post_load.py` 를 반드시 돌릴 것 — '
  '안 하면 새 건물이 조용히 검색에서 빠진다(ANALYZE 와 같은 성격의 적재 후 필수 절차).';

create unique index if not exists idx_msp_pnu        on mv_search_parcel (pnu);
create index if not exists idx_msp_road_key          on mv_search_parcel using gin (road_addr_key gin_trgm_ops);
create index if not exists idx_msp_jibun_key         on mv_search_parcel using gin (jibun_addr_key gin_trgm_ops);
-- 구로 좁히는 것이 이제 기본 경로다 — 이 인덱스가 그 길을 연다.
create index if not exists idx_msp_sigungu           on mv_search_parcel (sigungu_code);

analyze mv_search_parcel;

-- =====================================================================
-- 필지별 가게 이름 — 상호명으로 찾기 전용 (2026-09-09c, 결정 0028)
-- =====================================================================
-- ⛔ **바로 위 mv_search_parcel 에 칸을 더하지 않는다 — 형제 표로 따로 세운다.**
--    물질화뷰는 칸을 나중에 못 붙인다(`alter materialized view … add column` 이 없다).
--    그래서 칸을 더하려면 떨어뜨렸다 다시 만들어야 하는데, 그 표에 기대어 사는 것이 넷이다:
--        mv_search_parcel
--          └ mv_open_sigungu → mv_coverage_stats → v_coverage_stats → api.v_coverage_stats
--    그 넷까지 한 판에서 되세우면 두 가지를 떠안는다 —
--      ① v_coverage_stats 코멘트에 박아 둔 "drop 하고 다시 만들지 말 것"을 정면으로 어긴다
--         (뷰가 사라졌다 돌아오며 anon SELECT 가 같이 날아가는데, `post_load.py --check` 는
--          "열려 있으면 안 되는데 열린 것"만 잡지 "열려 있어야 하는데 닫힌 것"은 못 잡는다
--          — 경보 없이 각주만 사라진다).
--      ② 되세울 본문을 정본에서 베껴 오는 순간, 정본↔라이브가 이미 갈려 있으면 그 드리프트를
--         **라이브에 실어 나른다**(2026-09-01 감사에서 함수 8개가 갈려 있었다).
--    형제 표는 그 위험이 0 이다 — 기존 표와 사슬 넷을 한 글자도 안 건드린다.
-- ⛔ 점포 표(unit_business)를 검색이 직접 훑게 두지 않는다 — '카페'(2글자)는 trigram
--    선별력이 없어 상호 색인을 **아예 안 타고**, 구로 좁혀도 277만 행을 통째로 훑어 7.6초다
--    (라이브 실측. '스타벅스'(4글자)는 0.07초 — 문제는 색인이 아니라 **훑는 표의 크기**다).
--    그래서 땅 한 줄에 그 땅의 가게 이름을 미리 모아 둔다(구 안 1.2만 행 · 2글자 10ms).
-- ⛔ 식(expression) 인덱스로는 못 푼다 — 이 레포가 라이브에서 지우고 "되살리지 말 것"이라
--    못 박은 패턴이다(위 §8.1 ② — 재확인마다 정규식을 다시 돌려 간헐 500).
-- ⚠️ **자료를 새로 넣으면 `python scripts/post_load.py`** — 안 하면 새 가게가 조용히
--    검색에서 빠진다(mv_search_parcel 과 똑같은 방식으로, 에러 0).
create materialized view if not exists mv_parcel_store_names as
with latest as (
  -- ⚠️ **전역** 한 분기다(지역별로 고르지 않는다) — v_floor_stack·mv_coverage_stats
  --    와 같은 기준이라, 한 지역만 분기가 밀리면 그 지역 가게가 통째로 안 나오는 알려진
  --    결함을 그대로 물려받는다(결정 0028 결정 1 · 알려진한계 §4). 여기서 한 번만 구한다.
  -- ⛔ 표지의 **loaded_ym**(다 들어온 분기)이다 — published 가 아니다(결정 0035). post_load 가
  --    새 분기로 먼저 굽고 나서 published 를 올려야 화면이 한순간에 바뀐다.
  select r.loaded_ym as ym from snapshot_release r
)
select
  pc.pnu,
  substr(pc.pnu, 1, 5)::char(5) as sigungu_code,   -- 검색 범위를 좁히는 칸
  -- ⛔ distinct 로 접지 않는다 — **점포마다 한 항목**이어야 "이 이름의 가게 N곳"을
  --    이 표 한 줄 안에서 셀 수 있다. 접으면 그 수를 세러 점포 표를 되짚어야 하는데,
  --    그 2단계가 찬 캐시 3.2초였다(강남 시제품 실측). 접어도 에러는 안 나고 숫자만
  --    조용히 작아진다(같은 이름 가게가 한 곳으로 세어진다).
  s.store_names,
  -- 찾을 때 훑는 칸. 같은 이름이 여럿이면 한 번만 담는다(찾기에는 있으면 되고, 세는 것은
  -- 위 배열이 한다). ⛔ 건물 이름과 **같은 자**(search_key = 공백 제거 + 소문자)로 자른다 —
  -- 같은 검색어에 건물과 상호가 다른 답을 내면 안 된다.
  s.store_names_key,
  -- 그 땅의 가게 수 전부. 화면이 적는 "일치한 가게 수"와는 **다른 값**이다(그건 검색어에
  -- 걸린 것만 센다). ⓘ **지금 이 칸을 읽는 코드는 없다** — 위 lateral 의 별칭 `s` 를 보는
  -- 조인 조건(`s.store_cnt > 0`)은 이 칸이 아니라 그 별칭을 본다. 다음에 쓸 값으로 남겨
  -- 둔다(2026-09-10 검토관 지적 — 예전 주석은 "조인 조건으로 못 박는 데 쓴다"고 적어
  -- 실제와 달랐다).
  s.store_cnt,
  -- 화면이 "2026년 6월 기준 점포 자료" 도장을 찍는 값(전 행 같다 — 화면에 숫자 리터럴 0).
  (select l.ym from latest l)::char(6) as store_snapshot_ym
from parcel pc
join lateral (
  select
    array_agg(ub.biz_name order by ub.biz_name)       as store_names,
    string_agg(distinct search_key(ub.biz_name), '|') as store_names_key,
    count(*)::int                                     as store_cnt
  from unit_business ub
  where ub.pnu = pc.pnu
    -- ⓘ 스칼라 하위질의라 한 번만 계산되고(InitPlan) 상수처럼 쓰인다 —
    --    그래야 idx_ub_pnu_cat (pnu, snapshot_ym) 이 이 조회를 그대로 받친다.
    --    조인 조건(`ub.snapshot_ym = latest.ym`)으로 바꾸면 에러 없이 느려지기만 한다.
    and ub.snapshot_ym = (select l.ym from latest l)
    and ub.biz_name is not null
) s on s.store_cnt > 0
-- ⛔ **건물이 있는 필지만** — 위 mv_search_parcel 과 같은 포함 규칙이다. 갈리면 상호로
--    찾아 들어간 땅이 주소로는 안 나오는(또는 그 반대의) 모순이 난다.
-- ⛔ 그렇다고 mv_search_parcel 을 **참조해서** 쓰지 않는다 — 참조하는 순간 이 표가 그
--    사슬에 하나 더 매달려, 다음에 그 표를 손볼 때 여기까지 함께 딸려 온다(이 표를 형제로
--    세운 이유가 통째로 사라진다).
where exists (select 1 from building b where b.pnu = pc.pnu);

comment on materialized view mv_parcel_store_names is
  '§8.1 상호명으로 찾기 전용 요약표(2026-09-09c · 결정 0028) — 땅 한 줄에 **그 땅의 가게 '
  '이름들**을 미리 모아 둔다. 형제 mv_search_parcel 과 같은 포함 규칙(건물이 있는 필지만)을 '
  '쓰되 **참조하지는 않는다** — 그 표에 칸을 더하면 거기 기대어 사는 넷(mv_open_sigungu → '
  'mv_coverage_stats → v_coverage_stats → api.v_coverage_stats)까지 떨어뜨렸다 되세워야 하고, '
  '그건 "drop 하고 다시 만들지 말 것"이라 못 박아 둔 뷰를 건드리는 일이다. '
  'store_names 는 **점포마다 한 항목**(중복 포함)이라 "이 이름의 가게 N곳"을 한 줄 안에서 '
  '셀 수 있고, store_names_key 는 그 이름들을 건물과 같은 자(search_key)로 잘라 | 로 이은 것 '
  '— 그 위에 idx_mpsn_names(gin_trgm)가 선다. 점포 표(277만 행)를 직접 훑으면 2글자 검색어가 '
  'trigram 을 못 타 7.6초인데 이 표(구 안 1.2만 행)에서는 10ms 다. '
  '⚠️ 자료를 새로 넣으면 `python scripts/post_load.py` 를 반드시 돌릴 것 — '
  '안 하면 새 가게가 조용히 검색에서 빠진다(에러가 아니다).';

-- ⛔ 유니크가 없으면 `refresh materialized view concurrently` 가 아예 안 된다 —
--    post_load.py 가 그 형태로 갱신하므로, 빠지면 갱신이 통째로 멈춘다.
create unique index if not exists idx_mpsn_pnu     on mv_parcel_store_names (pnu);
-- 구로 좁히는 것이 이 검색의 **첫 걸음**이다(구를 안 고르면 아예 0건 — 결정 0007).
create index if not exists idx_mpsn_sigungu        on mv_parcel_store_names (sigungu_code);
-- 상호명 부분 일치. 4글자 이상이면 이 색인이 받치고(0.6ms), 2글자는 못 타지만 구 안
-- 1.2만 행 순차 훑기라 10ms 다 — 277만 행을 훑던 7.6초와 비교할 자리가 아니다.
create index if not exists idx_mpsn_names          on mv_parcel_store_names using gin (store_names_key gin_trgm_ops);

analyze mv_parcel_store_names;

-- ⛔ 이 표는 이 파일 **아래쪽**의 기본권한 회수(alter default privileges)보다 먼저 만들어진다
--    — 새 환경에서 이 줄이 없으면 anon 이 그대로 읽는다(형제 mv_sigungu_tx_yearly 와 같은
--    이유). 열리면 상호 묶음(store_names)이 통째로 긁혀 구 좁히기·상한이 전부 우회된다.
revoke all on mv_parcel_store_names from public, anon, authenticated;

-- ── 2) 고를 수 있는 구 목록 ─────────────────────────────────────────────────
-- ⚠️ **자료가 실제로 있는 구만** 낸다. 목록을 코드에 박아 두면 자료가 없는 구를
--    고를 수 있게 되고, 고르면 아무것도 안 나와 "고장난 것"처럼 보인다.
--    30행짜리라 물질화해 두고 요약표와 함께 갱신한다(매 화면 로드마다 24만 행을
--    집계할 이유가 없다).
create materialized view if not exists mv_open_sigungu as
select
  substr(pc.sigungu_code, 1, 2)::char(2) as sido_code,
  max(pc.sido_nm)                        as sido_nm,
  pc.sigungu_code,
  max(pc.sigungu_nm)                     as sigungu_nm,
  count(*)::int                          as building_cnt
from mv_search_parcel pc
join building b on b.pnu = pc.pnu
group by pc.sigungu_code;

comment on materialized view mv_open_sigungu is
  '§8.1 지금 검색할 수 있는 시군구 목록(자료가 실제로 있는 곳만). 화면의 지역 고르기가 이걸 읽는다. '
  '⚠️ 목록을 프론트에 박지 말 것 — 자료 없는 구를 고르면 "고장난 것"처럼 보인다. '
  '`python scripts/post_load.py` 가 mv_search_parcel 과 함께 갱신한다.';

create unique index if not exists idx_mos_sigungu on mv_open_sigungu (sigungu_code);
analyze mv_open_sigungu;

-- =====================================================================
-- 요약표: mv_coverage_stats — 각주 집계를 **미리 계산해 둔 한 줄** (2026-08-22d)
-- =====================================================================
-- 왜 미리 계산하나: 실시간 집계는 최신 스냅샷 **277만 행마다** substr 을 잘라 열린 구
-- 목록과 대조하느라 순수 실행 **~2,100ms** 였다(2026-08-22 실측, 3회 반복).
-- 커버링 인덱스로 힙에는 안 가는데(Heap Fetches 0) 대조 자체가 남는다. anon 공개 호출의
-- statement timeout 은 3초라 그 문턱에 붙어 있었다 — 넘으면 화면은 각주를 null 로 조용히
-- 강등해 **에러 없이 각주만 사라진다.**
-- 이 값은 **적재할 때만** 바뀐다(점포 표는 분기 append-only, 열린 구 목록은 post_load 에서만
-- 갱신). 그러니 화면을 열 때마다 다시 셀 이유가 없다 — 바뀌는 순간에 한 번 세어 굳힌다.
--
-- ⛔ 화면은 이 표를 **직접 읽지 않는다.** 아래 v_coverage_stats 뷰만 anon 에게 열려 있다
--    (요약표는 공개키에 안 연다 — 2026-08-13f 정책. 회수는 파일 아래 revoke 절에 있다).
-- ⚠️ select 본문은 아래 뷰가 예전에 갖고 있던 것과 동일하다 — 범위(서비스 지역)나 분기
--    기준을 고칠 때는 supabase/migrations 의 해당 파일과 여기를 함께 고칠 것.
create materialized view if not exists mv_coverage_stats as
select
  ub.snapshot_ym,
  count(*)                                                    as store_cnt,
  count(*) filter (where ub.floor_no is null)                 as floor_missing_cnt,
  round(100.0 * count(*) filter (where ub.floor_no is null)
        / count(*), 1)                                        as floor_missing_pct
from unit_business ub
where ub.snapshot_ym = (select r.loaded_ym from snapshot_release r)   -- 표지 loaded_ym(결정 0035)
  -- 서비스 지역(화면에서 고를 수 있는 구)만 센다 — 전국을 세면 화면이 보여주지도 않는
  -- 지역까지 섞여 결측률이 15.3%p 과장된다(2026-08-22 실측 50.3% vs 35.0%).
  -- 목록을 여기 베껴 적지 않고 mv_open_sigungu 를 그대로 읽는 이유: 자료가 늘 때
  -- 각주만 낡는 드리프트를 막으려고(확정설계 9 — 열린 지역의 진실은 서버 한 곳).
  -- ⚠️ `::char(5)` 로 타입을 맞춘다. substr(char) 의 결과는 text 인데 sigungu_code 는
  --    char(5) 라, 안 맞추면 비교마다 캐스트가 낀다(2026-08-16b 와 같은 병).
  -- ℹ️ pnu 가 NULL 인 행(실측 1,819)은 지역 특정 불가라 분모에서 빠진다.
  and substr(ub.pnu, 1, 5)::char(5) in (select sigungu_code from mv_open_sigungu)
group by ub.snapshot_ym;
-- group by 라 행이 있을 때만 결과가 나온다 = 0으로 나누는 경우가 없다.

comment on materialized view mv_coverage_stats is
  '§8.6 스택 뷰 각주 집계를 **미리 계산해 둔 한 줄**(2026-08-22d). 화면은 이 표를 직접 '
  '읽지 않고 v_coverage_stats 뷰를 거친다 — 표 자체는 anon 에게 닫혀 있다. '
  '왜 사전계산인가: 실시간 집계는 최신 스냅샷 277만 행마다 substr 을 잘라 열린 구 목록과 '
  '대조하느라 순수 실행 2.1~4.9초였고(2026-08-22 실측, 부하에 따라 흔들린다), anon 의 '
  '3초 제한을 넘나들었다. 집계값은 **적재 시점에만** 바뀌므로 그때 한 번 세면 된다. '
  '신선도 = python scripts/post_load.py 를 돌린 시점(적재와 한 세트다 — 그 스크립트의 '
  '--check 가 표지 loaded_ym 과 대조해 낡음을 잡는다). 분기 = 표지 loaded_ym(결정 0035). '
  '⚠️ 본문은 2026-08-22a 의 v_coverage_stats select 와 동일하다 — 범위(서비스 지역)나 '
  '분기 기준을 고칠 때는 여기와 supabase/schema.sql 을 함께 고칠 것.';

-- `refresh ... concurrently` 의 필수 조건(post_load 는 전부 concurrently 로 돈다).
-- 행이 한 줄뿐이라 조회 이득은 없다 — 순전히 자격 요건이다.
create unique index if not exists idx_mcs_snapshot_ym on mv_coverage_stats (snapshot_ym);
analyze mv_coverage_stats;

-- =====================================================================
-- 뷰: v_coverage_stats — 스택 뷰 각주용 집계
-- =====================================================================
-- 화면 각주("점포 N곳 중 층이 없는 것이 M%")의 숫자를 담는 뷰. 예전에는 이 숫자가
-- FloorStack.tsx에 문자열로 박혀 있었는데, 점포 데이터는 위 요약표의 where 절대로
-- **최신 분기를 자동으로 따라가므로** 새 분기를 적재하는 순간 코드 변경 0인 채로
-- 각주만 옛 숫자를 말하게 된다.
--
-- ⚠️ **계산은 여기서 안 한다.** 2026-08-22d 부터 미리 계산해 둔 mv_coverage_stats 한 줄을
--    그대로 내보낸다(실시간 집계는 ~2,100ms 로 anon 3초 제한에 붙어 있었다 — 위 요약표
--    주석 참조). 화면이 읽는 이름·컬럼은 그대로라 프론트는 이 변경을 모른다.
-- ⚠️ v_floor_stack과 **똑같은** 분기를 말한다("분기" = snapshot_ym 스냅샷 분기) — 요약표는
--    표지 loaded_ym 으로 굽고, post_load 가 구운 뒤 published_ym(화면 기준)을 같은 분기로
--    올린다(결정 0035). 한쪽만 바꾸면 화면의 점포 목록과 각주가 서로 다른 분기를 말하게
--    되므로 항상 함께 고칠 것.
--    2026-08-22a 에서 **지역** 조건이 붙었지만 그 약속은 그대로다 — 바뀐 것은 "어느 지역을
--    세느냐"뿐이고 "어느 분기를 세느냐"는 손대지 않았다.
-- ⚠️ 내보내는 것은 집계값뿐이다 — 상호명·좌표·주소는 넣지 않는다(노출면 최소 원칙).
-- ⛔ **drop 하고 다시 만들지 말 것.** anon SELECT 가 같이 날아가는데
--    `scripts/post_load.py --check` 는 "열려 있으면 안 되는데 열린 것"만 잡지
--    "열려 있어야 하는데 닫힌 것"은 못 잡는다 → 경보 없이 각주만 조용히 사라진다.
create or replace view v_coverage_stats as
select * from mv_coverage_stats;

comment on view v_coverage_stats is
  '§8.6 스택 뷰 각주용 집계. **미리 계산해 둔 mv_coverage_stats 한 줄을 그대로 내보낸다** '
  '(2026-08-22d — 실시간 집계는 2.1~4.9초로 anon 3초 제한을 넘나들었다). '
  '★ 범위는 **서비스 지역(mv_open_sigungu = 화면에서 고를 수 있는 구)** 뿐이다(2026-08-22a). '
  '전국을 세면 화면이 보여주지도 않는 지역까지 섞여 결측률이 15.3%p 과장된다(50.3% vs 35.0%). '
  '분기 기준은 표지 loaded_ym(화면은 published — post_load 가 구운 뒤 올린다 · 결정 0035) — v_floor_stack 과 둘을 항상 함께 고칠 것. '
  'ℹ️ pnu 가 NULL 인 행(실측 1,819)은 지역 특정 불가라 분모에서 빠진다. '
  'ℹ️ 신선도 = python scripts/post_load.py 시점 — 그 스크립트의 --check 가 낡음을 잡는다. '
  '★ 공개 접근: anon/authenticated에게 SELECT **만** 허용(집계값만, 상호명 없음). '
  '⛔ drop 하지 말 것 — GRANT 가 날아가는데 post_load --check 는 "닫힌 것"을 못 잡는다. '
  'ℹ️ 린트 0010(security definer view) 의도적 예외 — security_invoker=true로 되돌리면 원본 표 401. '
  '재검토 방아쇠: 공개 배포일 / 지도·반경 검색(§6.4) 착수일';

create or replace function list_open_sigungu()
returns table (sido_code char(2), sido_nm text, sigungu_code char(5), sigungu_nm text, building_cnt int)
language sql
stable
security definer
set search_path = public
as $$
  select m.sido_code, m.sido_nm, m.sigungu_code, m.sigungu_nm, m.building_cnt
  from mv_open_sigungu m
  order by m.sido_code, m.sigungu_nm;
$$;

comment on function list_open_sigungu() is
  '§8.1 화면의 지역 고르기가 부르는 목록 — 자료가 실제로 있는 시군구만. security definer '
  '(원본 표가 anon 에게 닫혀 있어 소유자 권한으로 대신 읽는다. 나가는 것은 지역명·건물수뿐)';

-- ── 3) 범위 판정 — 고른 구 안에서만 센다 ────────────────────────────────────

-- ── 상한: 어디까지가 "한 곳을 짚는 검색"인가 ──────────────────────────────────
-- 글자 수로 가르면 안 된다. '명동'은 2글자여도 동이 확정되지만 '강남'은 2글자에
-- 구 조각이다. 그래서 **몇 곳이 걸리는가**로 가른다. 선은 실측으로 정했다:
--
--   가장 큰 법정동   신림동 4,537필지   ← 검색이 실제로 세는 기준(mv_search_parcel)
--   가장 작은 구 검색 '유성구' 7,159필지  ← 같은 기준
--   ⚠️ 옛 주석은 '유성구 11,248'이라 적었는데 그건 parcel×building **조인 행수**였다
--      (한 필지에 건물이 여럿이면 중복 집계). search_scope() 는 조인 없이 필지만 센다.
--
-- 6,000 은 그 사이다 ⇒ **어떤 동 이름도 통과하고, 시·구 이름은 걸린다.**
--   통과: 둔산동 701 · 명동 1,349 · 역삼동 2,819 · 신림동 4,537
--   차단: 유성구 7,159 · 강남 12,961 · 서울·동 등 시도 단위
--   ⛔ **"구 이름은 전부 차단된다"는 말은 사실이 아니다** — 30개 구 중 **13개**는
--      상한 미만이라 통과한다(가장 작은 노원구 3,479 · 금천 3,492 · 도봉 3,710).
--      이 게이트가 확실히 막는 것은 **시·도 단위**이고, 구는 큰 곳만 걸린다.
--      2026-08-13e 부터는 화면이 구를 먼저 고르므로 이 게이트는 **안전망**이다.
--
-- ⚠️ 데이터가 전국으로 늘면 동 하나의 필지 수도 늘 수 있다. 그때는 위 두 수를
--    다시 재고 이 값을 올려라(정본은 여기 한 곳뿐이다).
create or replace function search_scope_limit()
returns int
language sql
immutable
parallel safe
set search_path = public, extensions, pg_temp   -- 2026-09-23a (mask_person_name 머리 참조)
as $$ select 6000 $$;

comment on function search_scope_limit() is
  '검색이 "한 곳을 짚는" 것으로 인정되는 상한(곳). 검색이 실제로 훑는 표(mv_search_parcel) 기준으로 '
  '가장 큰 법정동(신림동 4,537)보다 크고 가장 작은 구 단위 검색(유성구 7,159)보다 작게 잡았다. '
  '⚠️ "구 이름은 전부 차단된다"는 말은 사실이 아니다 — 30개 구 중 13개는 상한 미만이라 통과한다'
  '(노원 3,479·금천 3,492·도봉 3,710). 확실히 막는 것은 시·도 단위이고, 2026-08-13e 부터는 '
  '화면이 구를 먼저 고르므로 이 상한은 안전망이다.';

-- ── 이 검색어가 몇 곳과 맞는가 ───────────────────────────────────────────────
-- 세기만 하는 일이라 싸다(조인·정렬이 없다). 무거운 검색은 이걸로 먼저 걸러낸다.
-- 주소(필지)와 건물이름은 세는 대상이 다르므로 **큰 쪽**으로 판정한다
--   예: '빌딩' 은 주소 매칭 0곳이지만 건물이름 15,068곳 → 큰 쪽인 15,068 로 판정.
create or replace function search_scope(q text, sigungu text default null)
returns table (too_broad boolean, match_cnt int)
language plpgsql
stable
security definer
set search_path = public
set plan_cache_mode = force_custom_plan
as $$
#variable_conflict use_column
begin
  return query
with pat as not materialized (
    select case when search_key(q) is null then null
                else '%' || replace(replace(replace(search_key(q), '\', '\\'),
                                    '%', '\%'), '_', '\_') || '%'
           end as p,
           nullif(btrim(coalesce(sigungu, '')), '') as gu
  ),
  c as (
    select
      (select count(*) from mv_search_parcel pc cross join pat
        where pat.p is not null
          -- ⛔ `::char(5)` 를 지우지 말 것 — 컬럼이 char(5) 인데 text 와 견주면 **컬럼 쪽**이
          --    text 로 캐스트돼 색인이 Index Cond 가 아니라 Filter 로 떨어진다(라이브 실측
          --    2026-09-10: Parallel Seq Scan 188,442행·버퍼 5,312·116ms → Index Scan 12,138행·버퍼 353·8ms).
          --    형제 `search_stores` 가 같은 처방을 쓴다(결정 0028 §백로그).
          -- ⚠️ 5자보다 긴 입력은 bpchar 캐스트가 조용히 자른다 — 구 코드는 서버 목록에서만
          --    오고 화면도 /^\d{5}$/ 로 막으므로(src/lib/urlState.ts) 실사용 0건이다.
          -- ⛔ `pat.gu is null or` 절반은 그대로 둔다 — 이 함수는 구를 안 고른 전국 검색을
          --    일부러 허용한다(구 없이는 답이 안 되는 `search_stores` 와 다른 점이다).
          and (pat.gu is null or pc.sigungu_code = pat.gu::char(5))
          and (pc.road_addr_key  like pat.p escape '\'
            or pc.jibun_addr_key like pat.p escape '\')) as addr_cnt,
      (select count(*) from building b
         join mv_search_parcel pc on pc.pnu = b.pnu
         cross join pat
        where pat.p is not null
          and (pat.gu is null or pc.sigungu_code = pat.gu::char(5))
          and (pat.gu is null or (b.pnu >= pat.gu::char(19)
                                        and b.pnu <= (pat.gu || repeat('9',14))::char(19)))
          and b.nm_key like pat.p escape '\')            as nm_cnt
  )
  select greatest(c.addr_cnt, c.nm_cnt) > search_scope_limit(),
         least(greatest(c.addr_cnt, c.nm_cnt), 2147483647)::int
  from c;
end;
$$;

comment on function search_scope(text, text) is
  '§8.1 검색어가 몇 곳과 맞는지 세어 "너무 넓은 검색"인지 알려준다. sigungu 를 주면 그 구 안에서만 센다. '
  '화면은 결과가 0건일 때 이걸 불러 "찾는 게 없음"과 "너무 넓음"을 구분한다. '
  '**찾힐 수 있는 필지(mv_search_parcel)만** 센다 — 건물 없는 필지를 세면 판정이 실제보다 넓어진다.';

-- ── 4) 검색 본체 — 고른 구 안에서만 ─────────────────────────────────────────
create or replace function search_buildings(q text, lim int default 25, sigungu text default null)
returns table (
  bld_id         text,
  pnu            char(19),
  bld_nm         text,
  road_addr      text,
  jibun_addr     text,
  -- 상권 지도의 마커 자리(2026-08-14e). **필지(parcel.geom)** 좌표라 한 땅에 여러 동이면
  -- 같은 점이고, 상권 판정(list_building_districts)과 같은 칸을 본다 — 마커와 글자가
  -- 서로 다른 칸을 보면 "지도는 상권 밖, 글자는 상권 안"이 된다.
  lat            double precision,
  lng            double precision,
  bld_cnt_in_pnu int,
  floor_cnt      int,
  min_floor      smallint,
  max_floor      smallint,
  has_roof       boolean,
  total_cnt      bigint,
  -- 소유 구조 세 칸(2026-10-09a · 결정 0036 결정 5) — building 원값 그대로(null 은 null,
  -- 0 은 0). '미상' 판정은 화면 몫이다. ⛔ 기존 13칸 **뒤에만** 붙인다 — 칸은 자리로
  -- 맞춰지므로 앞에 끼우면 api 쌍둥이·화면이 칸을 엇갈려 읽는다.
  is_jiphap      boolean,
  approve_date   date,
  parking_cnt    integer,
  -- 건물 사양 세 칸(2026-10-11c · 물결 2-1) — building 원값 그대로(0 은 0 — 승강기의 0 에는
  -- 대장 미기재가 섞여 있고 호수 0 은 일반건축물에서 정상이다). ⛔ 기존 16칸 **뒤에만** 붙인다(위 세 칸과 같은 이유).
  ho_cnt         integer,
  elevator_ride  smallint,
  elevator_emgen smallint,
  -- 건물 주용도(2026-10-12 PR②) — building.main_use 원값. 화면이 대장 호수를 주거에서 숨기는 데 쓴다.
  -- ⛔ 기존 19칸 **뒤에만** 붙인다(위와 같은 이유).
  bld_main_use   text
)
language plpgsql
stable
security definer
set search_path = public
set plan_cache_mode = force_custom_plan
as $$
#variable_conflict use_column
begin
  return query
with pat as not materialized (
    select
      case when esc.v is null then null else '%' || esc.v || '%' end as p,
      case when esc.v is null then null else '%' || esc.v      end as p_end,
      -- ⚠️ k 는 **이스케이프 전** 값이다(정확일치·앞글자일치 정렬에 쓴다).
      search_key(q) as k,
      esc.gu
    from (
      select case when search_key(q) is null then null
                  else replace(replace(replace(search_key(q), '\', '\\'),
                               '%', '\%'), '_', '\_')
             end as v,
             nullif(btrim(coalesce(sigungu, '')), '') as gu
    ) esc
  ),
  -- ① 주소 두 칸은 같은 표라 한 번만 훑는다. 그 표는 **검색 전용 요약표**이고,
  --    구를 골랐으면 그 구만 본다(이제 이게 기본 경로다 — idx_msp_sigungu).
  --    `limit 상한+1` 이 범위 게이트를 겸한다(구를 안 고른 경로의 안전망).
  addr as materialized (
    select pc.pnu, pc.road_addr, pc.jibun_addr_key
      from mv_search_parcel pc
      cross join pat
     where pat.p is not null
       -- ⛔ `::char(5)` 를 지우지 말 것 — 컬럼이 char(5) 인데 text 와 견주면 **컬럼 쪽**이
       --    text 로 캐스트돼 색인이 Index Cond 가 아니라 Filter 로 떨어진다(라이브 실측
       --    2026-09-10: Parallel Seq Scan 188,442행·버퍼 5,312·116ms → Index Scan 12,138행·버퍼 353·8ms).
       --    형제 `search_stores` 가 같은 처방을 쓴다(결정 0028 §백로그).
       -- ⚠️ 5자보다 긴 입력은 bpchar 캐스트가 조용히 자른다 — 구 코드는 서버 목록에서만
       --    오고 화면도 /^\d{5}$/ 로 막으므로(src/lib/urlState.ts) 실사용 0건이다.
       -- ⛔ `pat.gu is null or` 절반은 그대로 둔다 — 이 함수는 구를 안 고른 전국 검색을
       --    일부러 허용한다(구 없이는 답이 안 되는 `search_stores` 와 다른 점이다).
       and (pat.gu is null or pc.sigungu_code = pat.gu::char(5))
       and (pc.road_addr_key  like pat.p escape '\'
         or pc.jibun_addr_key like pat.p escape '\')
     limit search_scope_limit() + 1
  ),
  -- ⛔ 주소 가지와 이름 가지를 OR 하나로 합치지 말 것 — 서로 다른 두 표라 조인 전에
  --    한 표를 못 걸러 gin_trgm 인덱스가 통째로 무력화된다(2026-08-08 실측).
  nm as materialized (
    select b.bld_id, b.pnu, b.nm_key, b.display_nm as bld_nm,
           pc.road_addr, pc.jibun_addr_key
      from building b
      join mv_search_parcel pc on pc.pnu = b.pnu
      cross join pat
     where pat.p is not null
       and (pat.gu is null or pc.sigungu_code = pat.gu::char(5))
       and (pat.gu is null or (b.pnu >= pat.gu::char(19)
                                     and b.pnu <= (pat.gu || repeat('9',14))::char(19)))
       and b.nm_key like pat.p escape '\'
     limit search_scope_limit() + 1
  ),
  gate as (
    select ((select count(*) from addr) > search_scope_limit()
         or (select count(*) from nm)   > search_scope_limit()) as broad
  ),
  hit as (
    select b.bld_id, b.pnu, b.nm_key, b.display_nm as bld_nm,
           a.road_addr, a.jibun_addr_key
      from addr a
      join building b on b.pnu = a.pnu
     where not (select g.broad from gate g)
    union
    select n.bld_id, n.pnu, n.nm_key, n.bld_nm, n.road_addr, n.jibun_addr_key
      from nm n
     where not (select g.broad from gate g)
  ),
  eligible as (
    select h.*,
           count(*) over () as total_cnt,
           coalesce(h.jibun_addr_key like (select p_end from pat) escape '\', false)
             as jibun_hit
    from hit h
    -- 층 자료가 아예 없는 건물은 빈 스택이 되므로 뺀다(2026-08-13 실측: 242,631 중 239개).
    where exists (
      select 1 from building_floor f
      where f.bld_id = h.bld_id and f.floor_no is not null
    )
  ),
  top as (
    select e.*
    from eligible e
    cross join pat
    order by
      e.jibun_hit                    desc,
      (e.nm_key = pat.k)             desc nulls last,
      (e.nm_key like pat.k || '%')   desc nulls last,
      (e.bld_nm is null)             asc,
      length(e.bld_nm)               asc nulls last,
      e.road_addr                    asc nulls last,
      e.bld_id
    limit greatest(1, least(coalesce(lim, 25), 100))
  )
  -- ② 지번주소 조립·좌표 뽑기는 여기서 처음 한다 — 25행에만 필요하다.
  --    parcel 은 pnu 가 기본키라 이 조인은 25번의 색인 조회다(요약표에 geom 을 넣어
  --    표를 키우는 것보다 싸다 — 요약표는 188,442행이고 검색마다 통째로 훑힌다).
  select
    t.bld_id, t.pnu, t.bld_nm, t.road_addr,
    parcel_jibun_addr(pc.sido_nm, pc.sigungu_nm, pc.emd_nm, pc.jibun) as jibun_addr,
    st_y(p.geom)::double precision as lat,
    st_x(p.geom)::double precision as lng,
    (select count(*)::int from building b2 where b2.pnu = t.pnu) as bld_cnt_in_pnu,
    fs.floor_cnt, fs.min_floor, fs.max_floor, fs.has_roof,
    t.total_cnt,
    bo.is_jiphap, bo.approve_date, bo.parking_cnt,
    bo.ho_cnt, bo.elevator_ride, bo.elevator_emgen,
    bo.main_use
  from top t
  join mv_search_parcel pc on pc.pnu = t.pnu
  join parcel p on p.pnu = t.pnu
  -- ③ 소유 구조 세 칸(2026-10-09a)은 결과를 줄인 **뒤** 기본키(bld_id)로 한 번 더 읽는다 —
  --    lim 행(최대 100)번의 색인 조회다. ⛔ 위 hit·nm 가지에 실어 나르지 말 것 — 검색 가지는
  --    낱말 하나에도 민감하다(가지 2→3 에 763→1,550ms · search_stores 머리말).
  --    top 의 bld_id 는 building 에서 왔으므로 이 조인은 행을 줄이지 않는다.
  --    건물 사양 세 칸(2026-10-11c)도 같은 조인에서 꺼낸다 — 조인을 하나 더 두지 않는다.
  join building bo on bo.bld_id = t.bld_id
  join lateral (
    select
      count(*)::int                                    as floor_cnt,
      min(s.floor_no) filter (where s.floor_no <> 99)  as min_floor,
      max(s.floor_no) filter (where s.floor_no <> 99)  as max_floor,
      coalesce(bool_or(s.floor_no = 99), false)        as has_roof
    from v_building_floor_stack s
    where s.bld_id = t.bld_id
  ) fs on true
  order by
    t.jibun_hit                     desc,
    (t.nm_key = search_key(q))      desc nulls last,
    (t.nm_key like search_key(q) || '%') desc nulls last,
    (t.bld_nm is null)              asc,
    length(t.bld_nm)                asc nulls last,
    t.road_addr                     asc nulls last,
    t.bld_id;
end;
$$;

comment on function search_buildings(text, int, text) is
  '§8.1 건물 검색. 건물 1개 = 1행이며 total_cnt로 정확한 전체 건수를 함께 준다. '
  'sigungu 를 주면 **그 구 안에서만** 찾는다(2026-08-13e, 사장님 결정) — 같은 건물 이름이 '
  '여러 구에 겹치기 때문이다(이름 33,851종 중 2,443종이 2개 이상 구에 존재). '
  'lat·lng 는 상권 지도의 마커 자리다(2026-08-14e) — **필지(parcel.geom) 좌표**라 한 땅에 '
  '여러 동이면 같은 점이고, 상권 판정(list_building_districts)과 같은 칸을 본다. '
  'security definer — 원본 표가 anon에게 닫혀 있어 소유자 권한으로 대신 읽는다. '
  '입력의 % _ \ 는 서버가 리터럴로 이스케이프하고, 빈 검색어는 0건으로 잘라낸다. '
  '이름은 building.display_nm(동명칭 폴백 + 개인 성명 가림)만 본다 — 보이는 것 = 검색되는 것. '
  '주소는 mv_search_parcel(건물이 있는 필지만)을 본다. ⚠️ 자료 적재 후 `python scripts/post_load.py` 필수. '
  'is_jiphap·approve_date·parking_cnt 는 building 원값 그대로다(2026-10-09a) — null·0 을 '
  '"미상"으로 읽을지는 화면이 정한다. '
  'ho_cnt·elevator_ride·elevator_emgen 도 building 원값 그대로다(2026-10-11c) — 승강기 0 에는 대장 미기재가 섞여 있고 '
  '호수 0 은 일반건축물에서 정상이다. '
  'bld_main_use 는 building.main_use(건물 주용도) 원값이다(2026-10-12). '
  '⛔ 주소 가지와 이름 가지를 OR로 합치지 말 것 — 두 조인 테이블에 걸친 OR은 gin_trgm 인덱스를 무력화한다';

-- ⚠️ public 원본은 회수만 한다 — 열리는 쪽은 api.* 래퍼뿐(2026-09-05a). Postgres 는 새 함수의 EXECUTE 를 PUBLIC 에 기본 부여한다.
revoke all on function search_scope(text, text) from public;
-- 2026-09-05a: public.* 원본은 닫는다 — 화면은 api.* 래퍼만 부른다(security definer).
revoke all on function search_scope(text, text) from public, anon, authenticated;
revoke all on function search_buildings(text, int, text) from public, anon, authenticated;
revoke all on function list_open_sigungu() from public, anon, authenticated;
revoke all on function list_building_districts(text) from public, anon, authenticated;
revoke all on function search_scope_limit() from public, anon, authenticated;


-- ── 5) 상호명으로 찾기 — 가게 이름으로 그 땅에 닿는다 (2026-09-09c · 결정 0028) ─
-- 검색창은 여태 건물 이름과 주소만 알았다. 그런데 창업자는 건물 이름을 모른다
-- — "스타벅스 있는 건물"로 찾는다(결정 0014). 점포 자료 277만 행은 상호가 100% 채워져
-- 있는데 그리로 들어오는 문이 하나도 없었다.
-- ⛔ 기존 search_buildings 에 상호 가지를 붙이지 않는다 — 가지 2→3 에 763→1,550ms 실측.
-- ⛔ 점포 표를 직접 훑지 않는다 — 2글자 검색어는 trigram 을 못 타 구로 좁혀도 7.6초다.
--    찾는 자리는 필지별 가게 이름 요약표(mv_parcel_store_names)의 store_names_key 다(위 §8.1).

create or replace function search_stores(
  q        text,
  lim      int  default 50,
  sigungu  text default null,
  p_offset int  default 0
)
returns table (
  pnu               char(19),
  bld_id            text,
  bld_nm            text,
  road_addr         text,
  jibun_addr        text,
  lat               double precision,
  lng               double precision,
  bld_cnt_in_pnu    int,
  floor_cnt         int,
  min_floor         smallint,
  max_floor         smallint,
  has_roof          boolean,
  matched_names     text[],
  match_store_cnt   int,
  total_parcel_cnt  bigint,
  total_store_cnt   bigint,
  too_broad         boolean,
  store_snapshot_ym text
)
language plpgsql
stable
security definer
set search_path = public
set plan_cache_mode = force_custom_plan
as $$
#variable_conflict use_column
begin
  return query
with pat as not materialized (
    -- 전처리는 형제 search_buildings 의 것을 **글자 그대로** 물려받는다 — 같은 검색어에
    -- 건물과 가게가 다른 답을 내면 안 된다. k 는 **이스케이프 전** 값이다(정확일치 정렬용).
    select
      case when esc.v is null then null else '%' || esc.v || '%' end as p,
      search_key(q) as k,
      esc.gu
    from (
      select case when search_key(q) is null then null
                  else replace(replace(replace(search_key(q), '\', '\\'),
                               '%', '\%'), '_', '\_')
             end as v,
             nullif(btrim(coalesce(sigungu, '')), '') as gu
    ) esc
  ),
  -- ① 이름이 걸린 **땅**을 찾는다. 구를 안 골랐으면 0건이다(결정 0007) —
  --    상호는 같은 이름이 전국에 널려 있어 구 없이는 답이 될 수 없다.
  hit as (
    select m.pnu, p.road_addr, m.store_names, m.store_snapshot_ym
      from mv_parcel_store_names m
      -- ⓘ road_addr 은 아래 정렬의 tie-break 에만 쓴다. 요약표에 road_addr 을 또 담지
      --    않는 이유는, 같은 사실을 두 표가 들고 있으면 언젠가 갈리기 때문이다 —
      --    필지 기본키 조회 한 번이 그 위험보다 싸다.
      join parcel p on p.pnu = m.pnu
      cross join pat
     where pat.p is not null
       and pat.gu is not null
       -- ⛔ `::char(5)` 를 지우지 말 것 — 컬럼이 char(5) 인데 text 와 견주면 **컬럼 쪽**이
       --    text 로 캐스트돼 색인이 Index Cond 가 아니라 Filter 로 떨어진다(형제 표 라이브
       --    실측 2026-09-10: 2글자 검색 859.9ms → 76.6ms, 훑는 행 188,442 → 12,138).
       --    `list_parcel_buildings` 의 `p_pnu::char(19)` 와 같은 처방(2026-08-16b).
       -- ⚠️ 5자보다 긴 입력은 bpchar 캐스트가 조용히 자른다 — 구 코드는 서버 목록에서만
       --    오므로 실사용 0건이다.
       and m.sigungu_code = pat.gu::char(5)
       and m.store_names_key like pat.p escape '\'
       -- 층 자료가 아예 없는 건물뿐인 땅은 눌러도 빈 화면이라 뺀다
       -- (검색·결정 0025 와 **같은 규칙** — 갈리면 들어온 길에 따라 다른 답이 된다).
       and exists (
         select 1 from building b
          where b.pnu = m.pnu
            and exists (select 1 from building_floor f
                         where f.bld_id = b.bld_id and f.floor_no is not null)
       )
  ),
  -- ② 그 땅 안에서 **어느 이름이 몇 곳** 걸렸나. 요약표 한 줄 안에서 센다(되짚기 없음).
  matched as (
    select h.pnu, h.road_addr, h.store_snapshot_ym,
           agg.n        as match_store_cnt,
           agg.exact_hit
      -- ⓘ 화면에 적을 이름 셋(matched_names)은 여기서 안 만든다 — 아래 rows_out 의
      --    lateral 로 내려갔다(2026-09-10b · 0028 §백로그 🟡-5). 여기서 만들면
      --    게이트 상한(6,000땅)까지 땅마다 돌고 나서 50줄만 낸다.
      from hit h
      cross join pat
      join lateral (
        select count(*)::int as n,
               coalesce(bool_or(search_key(u.nm) = pat.k), false) as exact_hit
          from unnest(h.store_names) as u(nm)
         where search_key(u.nm) like pat.p escape '\'
      ) agg on true
     -- ⓘ store_names_key 는 이름들을 '|' 로 이은 한 줄이라, 검색어가 그 이음매를 걸치면
     --    ①에서 걸리고도 실제 이름은 하나도 안 맞을 수 있다. 그 헛것을 여기서 뺀다 —
     --    그래야 아래 총계(땅 수·가게 수)가 화면에 서는 줄과 같은 말을 한다.
     where agg.n > 0
  ),
  tot as (
    select m.*,
           count(*) over ()               as total_parcel_cnt,
           sum(m.match_store_cnt) over () as total_store_cnt
      from matched m
  ),
  -- ③ 너무 넓은 검색어인가. 구 안 최다가 '학원' 강남 898땅이라 실제로는 거의 안 닿는
  --    안전망이다(구를 안 고르면 애초에 0건이라 여기 오지도 않는다).
  gate as (
    select coalesce((select max(t.total_parcel_cnt) from tot t), 0)
             > search_scope_limit() as broad
  ),
  page as (
    -- ⛔ 무거운 조인(대표 동·주소 조립·좌표·층 집계) 전에 **상한을 먼저** 건다.
    --    tie-break 에 pnu 를 둔다 — 없으면 같은 수끼리 순서가 흔들려 '더 보기'가
    --    이미 본 줄을 다시 가져오거나 건너뛴다(결정 0025 와 같은 이유).
    select t.*
      from tot t
      cross join gate g
     where not g.broad
     order by t.match_store_cnt desc,
              t.exact_hit       desc,
              t.road_addr       asc nulls last,
              t.pnu
     limit  greatest(1, least(coalesce(lim, 50), 200))
     offset greatest(0, coalesce(p_offset, 0))
  ),
  rows_out as (
    select
      pg.pnu,
      rep.bld_id,
      rep.bld_nm,
      p.road_addr,
      parcel_jibun_addr(p.sido_nm, p.sigungu_nm, p.emd_nm, p.jibun) as jibun_addr,
      -- ⛔ 좌표는 geom 에서만 뽑는다. parcel 의 lat/lng **칸**을 쓰면 검색·상권판정과
      --    자리가 갈려 "마커는 상권 밖인데 글자는 상권 안"이 된다(2026-08-14e 규칙).
      st_y(p.geom)::double precision as lat,
      st_x(p.geom)::double precision as lng,
      cnt.bld_cnt_in_pnu,
      fs.floor_cnt, fs.min_floor, fs.max_floor, fs.has_roof,
      mn.matched_names,
      pg.match_store_cnt,
      pg.total_parcel_cnt,
      pg.total_store_cnt,
      false as too_broad,
      pg.store_snapshot_ym::text as store_snapshot_ym,
      pg.exact_hit
    from page pg
    -- ⓘ pat 은 한 줄짜리 CTE 라 cross join 이 행수를 바꾸지 않는다. 아래 mn lateral 이
    --    검색 패턴(pat.p)과 정확일치 키(pat.k)를 쓰므로 여기서 한 번 끌어온다.
    cross join pat
    join parcel p on p.pnu = pg.pnu
    join lateral (
      -- 대표 동 = 연면적 최대(결정 0025 와 같은 자). 층 자료 없는 동은 뺀다.
      select b.bld_id, b.display_nm as bld_nm
        from building b
       where b.pnu = pg.pnu
         and exists (select 1 from building_floor f
                      where f.bld_id = b.bld_id and f.floor_no is not null)
       order by b.total_area_m2 desc nulls last, b.bld_id
       limit 1
    ) rep on true
    join lateral (
      -- 1 보다 크면 화면이 "같은 땅에 N동"을 적고, 누르면 list_parcel_buildings 로 펼친다.
      -- ⛔ 그 함수도 층 자료 없는 동을 빼므로 여기서도 같은 조건으로 센다 — 안 그러면
      --    "3동"이라 적어 놓고 펼치면 2동만 나온다.
      select count(*)::int as bld_cnt_in_pnu
        from building b2
       where b2.pnu = pg.pnu
         and exists (select 1 from building_floor f
                      where f.bld_id = b2.bld_id and f.floor_no is not null)
    ) cnt on true
    join lateral (
      -- ⛔ 층수 규칙을 여기서 새로 정하지 않는다 — 검색 함수의 것을 글자 그대로 옮겼다.
      --    갈리면 같은 건물이 "지하2~15층"과 "지하2~99층"으로 갈린다.
      select count(*)::int                                    as floor_cnt,
             min(s.floor_no) filter (where s.floor_no <> 99)  as min_floor,
             max(s.floor_no) filter (where s.floor_no <> 99)  as max_floor,
             coalesce(bool_or(s.floor_no = 99), false)        as has_roof
        from v_building_floor_stack s
       where s.bld_id = rep.bld_id
    ) fs on true
    join lateral (
      -- 화면에 적을 이름 최대 3개 — 정확히 같은 이름 먼저, 그다음 가나다.
      -- ⛔ 원문 그대로 낸다(간판에 걸린 공개 이름이다 — 결정 0028 결정 5).
      -- ⛔ 이 셈을 ②(matched)로 되돌리지 말 것 — 거기서 하면 게이트 상한(6,000땅)까지
      --    땅마다 unnest→like→정렬을 돌고 나서 50줄만 낸다. 여기(page 뒤)면 **page 가 자른 줄 수만큼**
      --    (기본 50 · 상한 200)이다(2026-09-10b · 0028 §백로그 🟡-5).
      -- ⓘ 되짚는 곳이 점포 표가 아니라 **요약표의 같은 한 줄**(유일 색인 idx_mpsn_pnu)이라
      --    "점포 표 되짚기 금지(3.2초)"와는 무관하다.
      select array_agg(d.nm order by d.is_exact desc, d.nm) as matched_names
      from (
        select distinct u2.nm,
               (search_key(u2.nm) = pat.k) as is_exact
          from mv_parcel_store_names m2,
               unnest(m2.store_names) as u2(nm)
         where m2.pnu = pg.pnu
           and search_key(u2.nm) like pat.p escape '\'
         order by is_exact desc, nm
         limit 3
      ) d
    ) mn on true
    union all
    -- ⛔ 게이트에 걸리면 **0건이 아니라 한 줄**이다 — 0건이면 화면이 "그런 가게가 없다"고
    --    말하게 되는데 사실은 "너무 많다"이다. 지금의 search_scope 는 상호를 안 세므로
    --    (그걸 고치면 "기존 검색 함수 불변"이 깨진다) 이 함수가 제 총계를 함께 낸다.
    select
      null::char(19), null::text, null::text, null::text, null::text,
      null::double precision, null::double precision,
      null::int, null::int, null::smallint, null::smallint, null::boolean,
      null::text[], null::int,
      gr.total_parcel_cnt, gr.total_store_cnt,
      true, gr.store_snapshot_ym::text,
      false
    from (
      select max(t.total_parcel_cnt) as total_parcel_cnt,
             max(t.total_store_cnt)  as total_store_cnt,
             max(t.store_snapshot_ym) as store_snapshot_ym
        from tot t
    ) gr
    cross join gate g
    where g.broad
  )
  select
    o.pnu, o.bld_id, o.bld_nm, o.road_addr, o.jibun_addr, o.lat, o.lng,
    o.bld_cnt_in_pnu, o.floor_cnt, o.min_floor, o.max_floor, o.has_roof,
    o.matched_names, o.match_store_cnt, o.total_parcel_cnt, o.total_store_cnt,
    o.too_broad, o.store_snapshot_ym
  from rows_out o
  order by
    o.too_broad        desc,
    o.match_store_cnt  desc nulls last,
    o.exact_hit        desc,
    o.road_addr        asc nulls last,
    o.pnu;
end;
$$;

-- ⚠️ create or replace 는 권한을 유지하지만, 대시보드가 같은 함수를 다시 만들면
--    Supabase 기본 권한이 anon 을 자동으로 붙인다. 만든 자리에서 닫는다.
revoke all on function search_stores(text, int, text, int) from public, anon, authenticated;

comment on function search_stores(text, int, text, int) is
  '결정 0028 상호명으로 찾기 — 한 줄은 건물이 아니라 **땅(필지)** 이다(점포는 필지에만 붙는다: '
  'unit_business.unit_id 전량 NULL — 건물로 줄세우면 한 땅의 동들이 같은 가게를 복사해 갖는다). '
  '찾는 자리는 형제 요약표 mv_parcel_store_names 다(mv_search_parcel 은 한 글자도 안 건드린다). '
  '⛔ sigungu 를 안 주면 0건이다(결정 0007 — 상호는 같은 이름이 전국에 널려 있다). '
  '일치한 상호는 최대 3개(matched_names)와 그 땅의 일치 가게 수(match_store_cnt)만 나가고, '
  'biz_no·업종 코드·점포 좌표는 한 글자도 안 나간다. 층은 이 줄에 안 적는다 — 층 결측이 셋 중 '
  '하나라 있을 때만 적으면 없는 줄이 1층으로 읽히고, 가져오려면 점포 표를 되짚어야 한다(3.2초). '
  '너무 넓은 검색어는 0건이 아니라 too_broad=true 한 줄로 답한다(총 땅 수·가게 수 포함). '
  'store_snapshot_ym 은 "몇 년 몇 월 기준 점포 자료"를 화면이 적기 위한 값 — ⛔ 폐업 추정은 '
  '하지 않는다(지난 분기 가게는 안 나온다). security definer — 점포 표가 anon 에게 닫혀 있어 '
  '소유자 권한으로 대신 읽는다.';

-- api 쌍둥이 — 화면이 부르는 문. (public 원본은 닫힌 채, 이 문만 anon 에게 연다 — 2026-09-01b 규칙)
create or replace function api.search_stores(
  q        text,
  lim      int  default 50,
  sigungu  text default null,
  p_offset int  default 0
)
returns table (
  pnu               char(19),
  bld_id            text,
  bld_nm            text,
  road_addr         text,
  jibun_addr        text,
  lat               double precision,
  lng               double precision,
  bld_cnt_in_pnu    int,
  floor_cnt         int,
  min_floor         smallint,
  max_floor         smallint,
  has_roof          boolean,
  matched_names     text[],
  match_store_cnt   int,
  total_parcel_cnt  bigint,
  total_store_cnt   bigint,
  too_broad         boolean,
  store_snapshot_ym text
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.search_stores(q, lim, sigungu, p_offset) $$;

revoke all on function api.search_stores(text, int, text, int) from public, anon, authenticated;
grant execute on function api.search_stores(text, int, text, int) to anon, authenticated;

comment on function api.search_stores(text, int, text, int) is
  '결정 0028 상호명으로 찾기 — 화면이 부르는 문. 본체는 public.search_stores 이고 '
  '이 쌍둥이는 칸을 다시 나열하지 않고 통째로 넘긴다(칸 순서가 두 곳에서 갈리면 에러 없이 '
  '값이 뒤바뀐다). ⛔ public 원본은 끝까지 닫아 둔다.';


-- =====================================================================
-- Stage A — 층별 화면의 실거래 "사실 표시" (2026-08-15, 결정 0012)
-- =====================================================================
-- 결정 0012 는 시세 표시를 두 단계로 갈랐고, 여기 있는 것은 **Stage A** 뿐이다 —
-- 추정이 한 톨도 없고, 신고된 거래를 보여주거나 세어서 중앙값·사분위를 낼 뿐이다(층은 아래 ⓪ 의 바른 층이 먼저).
-- (추정 밴드 = Stage B 는 백테스트 성적표가 나온 뒤 따로 결재한다.)
--
-- 왜 둘인가: 자기 실거래가 있는 필지는 **서울 1.8% · 대전 1.4%** 뿐이라(2026-08-15 실측)
-- 이력만 붙이면 98% 건물이 빈칸이다. 그래서 구 단위 분포를 함께 낸다(항상 보여줄 수 있다).
-- 왜 구인가: 실거래의 동은 **문자**(emd_nm), 건물의 법정동은 **코드**라 이름 대조가 조용히
-- 어긋난다. 구는 pnu 앞 5자리로 확정된다. 법정동은 매핑 검증 후의 경로다(결정 0012 §4).

-- 국세청 기준시가 표 — 설명·색인·잠금은 아래 「국세청 기준시가」 묶음에 있다(여기는 바로 아래 요약표가 읽어서 정의만 먼저).
create table if not exists nts_base_price (
  id              bigserial primary key,
  -- 조립 실패('가,확정예정지번' 11,008행)를 **버리지 않고** 담기 위해 NULL 을 허용한다.
  pnu             char(19),
  -- 원본이 적어 준 법정동코드 그대로(광주 29·전남 46 포함). pnu 는 통합코드 12 로 재코딩된
  -- 값이라, 원본을 잃으면 "우리가 바꾼 것"과 "원래 그랬던 것"을 다시 못 가린다.
  bjd_code_orig   char(10)  not null,
  special_cd      text      not null,   -- '일반지번' / '산' / '가,확정예정지번' (원문 보존)
  bld_nm          text,                 -- 상가건물블록주소 (= 건물 이름)
  dong_nm         text,                 -- 상가건물동주소   (예: '1(단일)')
  floor_no        smallint,             -- 지상 n / 지하 -n / 옥탑 99 / 불명 NULL
  ho              text,                 -- 상가건물호주소 (22행은 비어 있다 → NULL)
  area_m2         numeric(12,2),        -- 전용면적
  common_area_m2  numeric(12,2),        -- 공유면적 (총액을 재려면 전용+공유가 필요하다)
  price_per_m2    numeric(14,2),        -- 고시가격 = ㎡당
  kind            text      not null,   -- 상가종류코드: '상가' / '오피스텔'
  notice_date     date      not null,   -- 고시일자 (2026년 판은 전 행 2026-01-01)
  created_at      timestamptz default now(),
  constraint chk_nts_floor check (floor_no is null or floor_no <> 0)
);

-- ── ⓪ 실거래의 바른 층 (2026-12-31b · 2026-12-31c · 결정 0050) ────────────────────────────
-- 신고된 실거래의 층 칸에 층이 아니라 **호 번호의 앞 숫자**가 든 거래가 있다(5층 건물의 「50층」 —
-- 5001~5020호가 있는 층이 5층이다). 건축물대장과 맞대 **분명한 것만** 「거래 번호 → 바른 층」 으로 모아 둔다.
-- `transaction.floor_no` 는 신고 원문 그대로 둔다(고치지 않는다 — 되돌릴 때 이 요약표만 지우면 된다).
-- 갈래 셋(칸 rule) — 위 갈래가 먼저고, 앞 갈래에 든 거래는 뒤 갈래에 다시 안 든다.
-- 【갈래 1 · lead = 호 번호】 아래 다섯 조건을 **모두** 채울 때만 든다. 하나라도 어긋나면 안 든다 = 적힌 층 그대로 보인다(애매하면 안 바꾸는 쪽).
--   1) 땅이 붙은 집합 거래이고, 적힌 층이 그 땅의 최고층보다 높다. 최고층 = 층별개요·표제부 지상층수·호 셋 중
--      최댓값(여러 동이면 땅 전체에서 가장 높은 값). ⛔ 층별개요·표제부 중 하나는 최고층을 알아야 한다 — 호가 전부
--      1층으로 몰려 적힌 동이 실재해, 호의 층만 믿으면 멀쩡한 12층 거래가 1층이 된다.
--   2) 호 이름의 앞 숫자가 적힌 층과 같은 호가 **전부** 한 층에 있다(층이 빈 호가 섞이거나 지하·지상에 나뉘면 탈락).
--      번호 뒤에 꼬리가 붙은 호(「지하1001-1호」·「1001호(지하)」)도 이 「전부」 에 넣는다 — 빼면 지하에 같은 번호가
--      있는 것을 모르고 바꾼다. ⛔ 숫자는 `[0-9]` 로만 찾는다(역슬래시 d 는 창고 정렬 규칙에 따라 전각 숫자도 잡아
--      ::int 에서 멈춘다 — 호 하나 때문에 굽기 전체가 선다). 띄어 쓴 이름(「지하1 1001호」)·앞에 0 이 붙은 번호·
--      전각 숫자도 여기서는 읽는다(못 읽으면 바꾸는 쪽으로 틀린다).
--      줄표 꼴(「B10-01호」·「10-1호」)은 **면적까지 같을 때만** 넣는다 — 이름만으로는 그 숫자가 층 칸에 들어갔는지 모른다. 늘 넣으면
--      맞는 거래 26건이 빠지고(2026-12-31 받아 둔 자료), 아예 안 넣으면 지하 「10-01호」 를 1층으로 바꾼다.
--   3) 그 호들 가운데 전유면적이 거래 면적과 **정확히** 같은 호가 하나 이상 있다(꼬리 붙은 호는 여기서는 안 친다).
--   4) 그 층은 지상이고, 적힌 수의 끝 숫자 하나를 뗀 수가 그 층이다(80 → 8 · 51 → 5 · 12 → 1).
--   5) 그 밖은 전부 안 바꾼다(일반 거래 · 땅 없는 거래 · 층 미상 · 지하 · 옥탑 99).
-- 【갈래 2 · area = 면적】(2026-12-31c) 최고층 안이라 갈래 1 이 못 보는 거래(「21층」 으로 적힌 1층 2151호)를 면적으로 가린다. 모두 채울 때만.
--   6) 땅이 붙은 집합 거래 · 지분 아님(지분은 면적이 호 하나의 면적이 아니다) · 층이 적혀 있고 옥탑(99)이 아님.
--   7) 거래 면적과 같은 호(±0.01㎡ — 자료끼리 반올림이 다르다)가 대장에서 한 층에만 있다. 층이 빈 호가 섞이면 탈락.
--   8) 국세청 기준시가에서도 그 면적이 **같은 층에만** 있다. 줄이 없거나 다르면 탈락 — ⛔ 이 조건을 빼면 대장이 틀린 곳에서
--      멀쩡한 거래가 바뀐다(대장은 지하 6층, 기준시가와 신고는 6층인 건물이 실재한다).
--   9) 지상끼리 한 층 차이는 안 바꾼다(202호를 2층으로 신고하고 대장이 1층이라 하는 꼴 — 부르는 층이 다를 뿐일 수 있다).
--  10) 적힌 층이 그 호 이름의 끝 번호에서 온 것이 보인다(2151 → 21 · 123A → 12 · 108 → 1).
--      ⛔ 이런 이름은 읽지 않는다 — 지하 글자가 붙은 호(「B108」·「비101」·「지하101」 · 층을 말하는 이름이라 「1층」으로 잘못
--      적힌 것인지 1층의 다른 호가 장부에서 빠진 것인지 못 가른다) · 가운데가 띄어진 이름(「101 203호」는 붙이면 12 가 된다) ·
--      숫자 둘 + 글자(「12B호」). **지하의 호는 이름이 숫자(+호)뿐일 때만 읽는다**(「108호」 는 읽고 「티-엘125」·「BF108」·「S103」 은
--      안 읽는다 — 지하를 말하는 앞 글자가 여럿이라 하나씩 막지 않는다). 그 이름만 근거인 거래는 적힌 층 그대로다.
--  11) 그 층이 층별개요에 있는 층이다.
--   ⓘ 지하로 바뀌는 것도 든다(「1층」 으로 적힌 지하 108호) — 갈래 1 과 다르다.
-- 【갈래 3 · manual = 손 목록】(2026-12-31c) 규칙으로는 못 가르지만 문서로 하나씩 확인한 거래. 신고 층·면적이 확인한 때와 같고
--   대장에 그 면적 호가 그 층에 지금도 있을 때만 든다(자료가 바뀌면 저절로 빠지고 post_load.py 가 [주의]로 알린다).
--   ⛔ 줄을 더하거나 빼면 post_load.py 의 TX_FLOOR_FIX_HAND_IDS 도 같이 고친다(시험이 대조한다). 글 안에 쌍반점(;)을 쓰지 않는다.
-- ⛔ 아래 list_parcel_transactions 보다 **위**에 있어야 한다 — `language sql` 함수는 만들 때 본문의 표를 찾으므로,
--    뒤에 두면 빈 창고에서 정본을 처음부터 돌릴 때 그 함수에서 깨진다.
-- ⛔ mv_sigungu_tx_stats 가 이 표를 읽는다 — post_load.py 는 이 표를 **먼저** 굽는다(차례가 뒤집히면 구 단가만 옛
--    바른 층으로 구워진다 · 에러 0).
create materialized view if not exists mv_tx_floor_fix as
with lead_fix as materialized (                -- 갈래 1 · 호 번호(12-31b 본문 글자 그대로)
with t as materialized (
  select t.tx_id, t.pnu, t.floor_no as f, t.bld_area_m2 as a
  from transaction t
  where t.tx_type = '집합' and t.pnu is not null
    and t.floor_no between 10 and 98          -- 99 = 옥탑(절대 규칙 4)은 건드리지 않는다
    and t.bld_area_m2 is not null
),
p as materialized (select distinct pnu from t),
tp as materialized (
  select p.pnu,
         greatest(                             -- 문서(층별개요·표제부)가 아는 최고층
           (select max(x.floor_no) from building_floor x where x.pnu = p.pnu and x.floor_no between 1 and 98),
           (select max(b.ground_floors) from building b where b.pnu = p.pnu)) as top_doc,
         (select max(u.floor_no) from unit u where u.pnu = p.pnu and u.floor_no between 1 and 98) as top_unit
  from p
),
g as materialized (                            -- 조건 1
  select distinct t.pnu, t.f, t.a from t join tp using (pnu)
  where tp.top_doc >= 1 and t.f > greatest(tp.top_doc, tp.top_unit)
),
u as materialized (
  select u.pnu, u.floor_no as lf, u.excl_area_m2 as a,
         (regexp_match(h.nm, '([0-9]{1,3})[0-9]{2}$'))[1]::int as lead,
         array(                                -- 이름 안 네 자리 번호 전부의 앞 숫자(앞에 붙은 0 은 뗌) — 꼬리가 붙은 호용
           select n.g[1]::int
           from regexp_matches(r.txt, '(?<![0-9])0*([0-9]{2})[0-9]{2}(?![0-9])', 'g') n(g)) as leads,
         array(                                -- 줄표 꼴(「B10-01호」·「10-1호」)의 앞 숫자
           select n.g[1]::int
           from regexp_matches(r.txt, '(?<![0-9])0*([0-9]{2})(?=-[0-9]{1,3}(?![0-9]))', 'g') n(g)) as dashes
  from (select distinct pnu from g) q join unit u on u.pnu = q.pnu
  cross join lateral (select regexp_replace(u.ho, '\s+|호\s*$', '', 'g') as nm) h
  cross join lateral (                         -- 빈칸을 지운 이름 + 원래 이름(지우면 「지하1 1001호」 가 11001 로 붙는다)
    select translate(h.nm || ' ' || u.ho, '０１２３４５６７８９－–—−', '0123456789----') as txt) r
),
m as materialized (                            -- 앞 숫자가 f 인 호만 모은다
  select g.pnu, g.f, g.a,
         count(*) filter (where u.lead = g.f and u.a = g.a) as n_k,  -- 그중 면적이 같은 호(꼬리 붙은 호는 안 침)
         count(*) filter (where u.lf is null) as lead_null,  -- 그중 층이 빈 호
         min(u.lf) as lead_min, max(u.lf) as lead_max
  from g join u on u.pnu = g.pnu
    and (u.lead = g.f or g.f = any(u.leads) or (g.f = any(u.dashes) and u.a = g.a))
  group by 1, 2, 3
)
select t.tx_id,
       t.f                   as reported_floor,   -- 신고 원문에 적힌 층(되짚기·점검용)
       m.lead_min::smallint  as floor_no          -- 바른 층
from t join m on m.pnu = t.pnu and m.f = t.f and m.a = t.a
where m.lead_null = 0 and m.lead_min = m.lead_max          -- 조건 2
  and m.n_k >= 1                                            -- 조건 3
  and m.lead_min >= 1 and t.f / 10 = m.lead_min
),
at as materialized (                           -- 갈래 2 · 면적(조건 6) — 볼 거래
  select t.tx_id, t.pnu, t.floor_no as f, t.bld_area_m2 as a
  from transaction t
  where t.tx_type = '집합' and t.pnu is not null
    and t.is_share = false                     -- 지분은 면적이 호 하나의 면적이 아니다
    and t.floor_no is not null and t.floor_no <> 99
    and t.bld_area_m2 is not null
),
ak as materialized (                           -- (땅, 면적)마다 맞댈 면적 셋 — 세 표의 면적 칸이 모두 소수 둘째 자리라 「±0.01 안」이 곧 이 셋이다
  select k.pnu, k.a, k.a + d.x as ea
  from (select distinct pnu, a from at) k cross join (values (-0.01), (0), (0.01)) d(x)
),
-- ⛔ 아래 둘은 큰 표를 처음부터 끝까지 **한 번만** 읽게 쓴 것이다 — 뜻은 그냥 (땅, 면적) 이음과 같다. pnu::text 를 떼면 땅마다 색인으로
--    들락거려 5분을 넘기고(운영 실측), 「(… in …) is true」 줄을 빼거나 풀면 볼 땅이 아닌 줄까지 전부 정렬한다.
uh as materialized (                           -- 그 면적의 호(대장)
  select k.pnu, k.a, u.floor_no, u.ho
  from ak k join unit u on u.pnu::text = k.pnu::text and u.excl_area_m2 = k.ea
  where (u.pnu in (select pnu from at)) is true
),
nk as materialized (                           -- 조건 8 · 국세청 기준시가에서 그 면적의 층(쌓인 모든 해) — ok = 전부 한 층
  select k.pnu, k.a, min(n.floor_no) as l,
         count(*) = count(n.floor_no) and min(n.floor_no) = max(n.floor_no) as ok
  from ak k join nts_base_price n on n.pnu::text = k.pnu::text and n.area_m2 = k.ea
  where (n.pnu in (select pnu from at)) is true
  group by k.pnu, k.a
),
uk as materialized (                           -- 조건 7 · 대장에서 그 면적의 층 — ok = 전부 한 층(층이 빈 호가 섞이면 탈락)
  select pnu, a, min(floor_no) as l,
         count(*) = count(floor_no) and min(floor_no) = max(floor_no) and min(floor_no) <> 99 as ok
  from uh
  group by pnu, a
),
hn as materialized (                           -- 조건 10 · 그 면적의 호 이름에서 읽은 번호(끝 두 글자를 뗀 수 · 끝이 글자면 숫자 셋 이상일 때만)
  select distinct pnu, a, (regexp_match(regexp_replace(ho, '\s+|호\s*$', '', 'g'),
                                        '[0-9]{1,3}(?=[0-9]{2}$)|[0-9]{2,3}(?=[0-9][A-Za-z]$)'))[1]::int as f
  from uh
  where ho !~ '지하|지층|[Bb비지]-?[0-9]|\S\s+[^호\s]'                 -- 지하 글자 호 · 가운데가 띄어진 이름은 읽지 않는다
    and (floor_no >= 1 or ho ~ '^\s*[0-9]+\s*호?\s*$')             -- 지하의 호는 이름이 숫자(+호)뿐일 때만 — 지하를 말하는 앞 글자가 「B」·「비」 말고도 「엘」·「BF」·「S」 등 여럿이라 하나씩 막지 않는다
),
area_fix as materialized (
  select t.tx_id, t.f, u.l
  from at t join uk u on u.pnu = t.pnu and u.a = t.a and u.ok
            join nk n on n.pnu = t.pnu and n.a = t.a and n.ok and n.l = u.l
  where t.f <> u.l
    and not (t.f >= 1 and u.l >= 1 and abs(t.f - u.l) = 1)          -- 조건 9 · 지상 한 층 차이는 안 바꾼다
    and exists (                               -- 조건 10 · 적힌 층이 그 호 이름의 번호에서 온 것임이 보인다
      select 1 from hn h where h.pnu = t.pnu and h.a = t.a and h.f = t.f)
    and exists (                               -- 조건 11 · 층별개요에 있는 층
      select 1 from building_floor x where x.pnu = t.pnu and x.floor_no = u.l)
),
hand (tx_id, reported_floor, area, floor_no, src, checked_on) as (values      -- 갈래 3 · 사람이 문서로 확인한 거래
    -- 월곡두산위브아파트
    ('ec9b99b242fb9b6e927a-0', 3, 7.84, 2, '대장 원본 202611 + 국세청 기준시가', date '2026-12-31'),
    -- LG팰리스빌딩
    ('9c1c3cea2135d758fd24-0', 5, 90.72, 4, '대장 원본 202611 + 국세청 기준시가', date '2026-12-31'),
    ('9c1c3cea2135d758fd24-1', 5, 90.72, 4, '대장 원본 202611 + 국세청 기준시가', date '2026-12-31'),
    ('e385dc48529eaa818215-0', 5, 123.81, 4, '대장 원본 202611 + 국세청 기준시가', date '2026-12-31'),
    -- 한신인터밸리24
    ('03f814c5c0e1c0f5e774-0', 2, 48.98, 1, '대장 원본 202611 + 국세청 기준시가', date '2026-12-31'),
    ('63efdebfb3fc996d1ac9-0', 2, 59.4, 1, '대장 원본 202611 + 국세청 기준시가', date '2026-12-31'),
    ('9e5a8ab734cfe45b8732-0', 2, 63.41, 1, '대장 원본 202611 + 국세청 기준시가', date '2026-12-31'),
    ('b64e6555215ccc514160-0', 2, 79.27, 1, '대장 원본 202611 + 국세청 기준시가', date '2026-12-31'),
    ('b290739874398180b8c4-0', 2, 82.69, 1, '대장 원본 202611 + 국세청 기준시가', date '2026-12-31'),
    ('25cdced70dead134f346-0', 3, 32.86, 2, '대장 원본 202611 + 국세청 기준시가', date '2026-12-31'),
    ('89b56f8fbab0bf68a4a5-0', 3, 74.55, 2, '대장 원본 202611 + 국세청 기준시가', date '2026-12-31'),
    ('89b56f8fbab0bf68a4a5-1', 3, 74.55, 2, '대장 원본 202611 + 국세청 기준시가', date '2026-12-31'),
    -- 장미아파트 비상가 1동 지층
    ('217245ee8b4509ba7a70-0', 22, 11.11, -1, '대장 원본 202611 + 국세청 기준시가', date '2026-12-31'),
    -- 마포월드컵제이스카이(망원동 523) — 서울서부지방법원 2025타경51252 경매 물건 글의 문장 그대로:
    -- 「지하1층 지상15층 건 중 제지1층 제103호, 제104호, 제105호로서」 https://m.richgo.ai/auctionMobile/C91HUONM
    -- 47.97㎡ = 105호 · 69.12㎡ = 103호(건축물대장에 그 면적은 그 호 하나뿐) · 층별개요의 1층은 주차장뿐
    ('34e4b06a78205546cb05-0', 1, 47.97, -1, '대장 105호 + 서울서부지방법원 2025타경51252 물건 글(제지1층 제105호)', date '2026-12-31'),
    ('943dce89a121eaff17af-0', 1, 69.12, -1, '대장 103호 + 서울서부지방법원 2025타경51252 물건 글(제지1층 제103호)', date '2026-12-31')
),
hand_fix as materialized (                     -- 확인한 때와 자료가 달라졌으면 저절로 빠진다
  select h.tx_id, t.floor_no as f, h.floor_no as l
  from hand h join transaction t on t.tx_id = h.tx_id
    and t.floor_no = h.reported_floor and t.bld_area_m2 = h.area
  where exists (
    select 1 from unit u
    where u.pnu = t.pnu and u.floor_no = h.floor_no and abs(u.excl_area_m2 - h.area) <= 0.01)
)
select f.tx_id,
       f.reported_floor,                       -- 신고 원문에 적힌 층(되짚기·점검용)
       f.floor_no,                             -- 바른 층
       'lead'::text as rule                    -- 어느 갈래로 들었나(점검용)
from lead_fix f
union all
select a.tx_id, a.f, a.l::smallint, 'area'
from area_fix a
where not exists (select 1 from lead_fix f where f.tx_id = a.tx_id)
union all
select h.tx_id, h.f, h.l::smallint, 'manual'
from hand_fix h
where not exists (select 1 from lead_fix f where f.tx_id = h.tx_id)
  and not exists (select 1 from area_fix a where a.tx_id = h.tx_id);

comment on materialized view mv_tx_floor_fix is
  '결정 0050 실거래의 바른 층 — 거래 번호(tx_id) → 층(floor_no). 신고된 층 칸에 층이 아니라 호 번호의 숫자가 든 집합 거래 가운데 '
  '분명한 것만 든다. rule = 어느 갈래로 들었나: '
  'lead = 그 땅 최고층보다 높게 적혔고 앞 숫자가 같은 호가 전부 같은 지상 한 층(전유면적 같은 호 있음 · 끝 숫자를 뗀 수가 그 층) · '
  'area = 거래 면적과 같은 호가 건축물대장과 국세청 기준시가 둘 다에서 같은 한 층에만 있고, 적힌 층이 그 호 이름의 번호에서 온 것이 보임'
  '(지상 한 층 차이는 뺀다) · manual = 사람이 문서로 하나씩 확인한 거래. 애매하면 들지 않는다(적힌 층 그대로 보인다). '
  'reported_floor 는 신고 원문에 적힌 층(되짚기·점검용) — transaction 은 고치지 않는다. '
  '⚠️ 실거래·건축물대장·기준시가를 새로 넣으면 `python scripts/post_load.py` 로 갱신할 것(mv_sigungu_tx_stats 보다 먼저 굽는다). '
  '⛔ anon 에게 열지 않는다 — 화면은 list_parcel_transactions()·get_sigungu_tx_stats() 의 층으로만 본다.';

-- `concurrently` 갱신의 전제 조건(거래 하나에 바른 층은 하나뿐이다).
create unique index if not exists idx_mtff_tx on mv_tx_floor_fix (tx_id);

analyze mv_tx_floor_fix;

-- ⛔ 요약표는 공개키에게 열지 않는다(아래 「닫힌 요약표 전부」 묶음에도 같은 줄이 있다).
revoke all on mv_tx_floor_fix from public, anon, authenticated;

-- ── ① 이 필지의 실거래 이력 ─────────────────────────────────────────────────
-- 202401 부터인 이유: 실거래 지번은 **2024-01 부터만 공개**된다(그 전은 100% 마스킹 —
--   알려진한계). 구간을 명시해 "이 목록이 무엇의 전부인지"를 함수가 스스로 말하게 한다.
-- 1,000행 상한인 이유(2027-01-02b · 그전에는 100행): 가장 많은 필지가 **904건**이라(라이브 실측 2027-01-02) 지금은
--   전부 나온다. 화면 통로(PostgREST)도 한 번에 1,000줄까지만 내줘서 더 올려도 소용없다 — 1,000건에 가까운 필지가
--   생기면 나눠 받는 길을 만든다. ⚠️ 화면의 `TX_LIST_CAP`(src/lib/appConstants.ts)과 같은 수여야 한다.
-- ⚠️ 파라미터 `pnu` 가 `transaction.pnu` 와 겹친다 — 함수명으로 한정하지 않으면 컬럼이
--    이겨 `where t.pnu = t.pnu`(= 전 국토 거래)가 된다(list_building_districts 와 같은 함정).
-- ⓘ is_share(2026-10-08a): 지분 거래도 **지우지 않고** 그대로 낸다 — 화면이 그 줄에 '지분'
--    꼬리표를 단다. 단가 계산(참고 시세·구 단가)에서만 빠진다.
create or replace function list_parcel_transactions(pnu text)
returns table (
  floor_no     smallint,
  contract_ym  text,
  contract_day smallint,
  bld_area_m2  numeric,
  price_won    bigint,
  unit_price   numeric,
  tx_type      text,
  is_share     boolean
)
language sql
stable
security definer
set search_path = public
as $$
  -- 층 = 바른 층(분명한 것만 · 위 ⓪)이 있으면 그것, 없으면 신고된 층 그대로(2026-12-31b · 결정 0050).
  select coalesce(fx.floor_no, t.floor_no) as floor_no,
         t.contract_ym::text,
         t.contract_day,
         t.bld_area_m2,
         t.price_won,
         t.unit_price,
         t.tx_type,
         t.is_share
  from transaction t
  left join mv_tx_floor_fix fx on fx.tx_id = t.tx_id
  -- ⛔ `::char(19)` 캐스트를 지우지 말 것(2026-09-27c). pnu 칸이 char(19) 인데 text 와 견주면
  --    **칸 쪽**이 text 로 캐스트돼 idx_tx_pnu 를 못 탄다 — 라이브 실측으로 거래 0건 필지가
  --    idx_tx_pnu10_ym 으로 2024년 이후 거래 2.8만 행을 훑어 1,876쪽을 만졌다(찬 캐시면
  --    그 쪽마다 창고 읽기다). 캐스트하면 idx_tx_pnu 한 번에 2쪽이다. 형제 함수들의 `p_pnu::char(19)` 와
  --    같은 처방이다(2026-08-16b). 서명(pnu text)은 화면 약속이라 그대로 둔다.
  where t.pnu = list_parcel_transactions.pnu::char(19)
    and t.contract_ym >= '202401'
  -- 계약일이 없는 행(구 자료)이 최신인 척 위로 올라오면 안 된다 → nulls last.
  -- 마지막 tx_id 는 같은 날 여러 건일 때 순서가 호출마다 흔들리지 않게 하는 못이다.
  order by t.contract_ym desc, t.contract_day desc nulls last, t.tx_id
  limit 1000;
$$;

comment on function list_parcel_transactions(text) is
  'Stage A(결정 0012) 이 필지의 실거래 이력 — 신고된 거래의 목록이다(추정 없음). '
  '지번이 공개된 구간(202401 이후)만 나온다: 그 전은 지번이 100% 마스킹돼 필지에 붙지 않는다. '
  '최신순 1,000행 상한(가장 많은 필지가 904건 — 2027-01-02 실측). 없는 pnu 는 빈 결과(에러가 아니다). '
  'security definer — transaction 이 anon 에게 닫혀 있어 소유자 권한으로 대신 읽는다. '
  '나가는 것은 층·계약시점·면적·금액·단가·거래유형·지분 여부뿐(상호명·개인정보 없음). '
  '2026-10-08a: is_share = 지분 거래(건물 일부 몫) — 목록에서 지우지 않고 그대로 낸다(단가 계산에서만 뺀다). '
  '2026-12-31b: 층 칸에 호 번호 앞 숫자가 든 분명한 거래는 건축물대장과 맞댄 바른 층으로 낸다(mv_tx_floor_fix · 근거 = 결정 0050) — 나머지 거래의 층과 다른 칸은 신고된 그대로';

-- ── ①-1 용도 묶음 (2026-10-18a · 결정 0040) ─────────────────────────────────
-- 참고 시세·구 층대 단가·동네 단가 흐름이 **같은 용도끼리** 세게 하는 자. 묶음은 넷 + 둘:
--   shop(상가 = 1·2종 근린생활·판매) / office(업무) / lodging(숙박) / other(기타 — 교육연구·그 밖)
--   + 대장 층에만 있는 resid(주거 = 단독·공동주택) · 비어 있으면 NULL.
-- 묶음표는 **여기 두 함수 한 곳**에만 둔다. 2026-10-18a(결정 0041) 뒤 쓰는 곳 = 구 층대 단가·동네 단가 흐름 두 요약표의
-- price_use_group_nm(main_use) = 'shop' 조건(참고 시세 사다리와 그 백테스트는 결정 0041 로 내렸다 · cd 는 지금 쓰는 곳 0 — 결정 0041 ㉦ 으로 남김).
-- ⛔ 두 함수에 `set search_path`·`security definer` 를 붙이지 않는다 — 붙이면 SQL 함수 인라인이
--    막혀 요약표 33만 행 스캔에서 행마다 함수 호출이 남는다(옛 형제 price_floor_band 의 2.3배 선례).
--    표를 한 줄도 안 읽는 순수 계산이라 search_path 가 필요 없다.
-- ⚠️ 모르는 글자는 조용히 other 가 된다 — `post_load.py --check` 가 "transaction.main_use 가
--    7종 밖인 행 수"를 [주의]로 센다(0 이 기대).
create or replace function price_use_group_cd(p_cd text)
returns text
language sql
immutable
parallel safe
as $$
  -- 대장 주용도코드(building_floor.main_purps_cd) 앞 두 자리. Z3(옛 기타근린생활)·Z6(옛 판매및영업)은
  -- 옛 분류라 상가로 본다(Z3 에는 사무소·공공시설이 약 1할 섞여 있다 — 알려진한계). Z8 등 그 밖은 other.
  select case
    when nullif(p_cd, '') is null                          then null
    when left(p_cd, 2) in ('03', '04', '07', 'Z3', 'Z6')   then 'shop'
    when left(p_cd, 2) in ('14')                           then 'office'
    when left(p_cd, 2) in ('15')                           then 'lodging'
    when left(p_cd, 2) in ('01', '02')                     then 'resid'
    else                                                        'other'
  end
$$;

comment on function price_use_group_cd(text) is
  '결정 0040 용도 묶음(대장 코드) — main_purps_cd 앞 두 자리: 03·04·07·Z3·Z6=shop(상가) / 14=office(업무) / '
  '15=lodging(숙박) / 01·02=resid(주거) / NULL·빈 글자=NULL / 그 밖=other(기타). '
  '인라인되게 search_path 를 안 박는다. 내부용';

revoke all on function price_use_group_cd(text) from public, anon, authenticated;

create or replace function price_use_group_nm(p_nm text)
returns text
language sql
immutable
parallel safe
as $$
  -- 실거래 건물 주용도(transaction.main_use — 국토부 buildingUse 이름 7종). 주거 묶음은 없다
  -- (상업업무용 실거래에는 주택이 안 온다).
  select case
    when nullif(p_nm, '') is null                              then null
    when p_nm in ('제1종근린생활', '제2종근린생활', '판매')     then 'shop'
    when p_nm in ('업무')                                      then 'office'
    when p_nm in ('숙박')                                      then 'lodging'
    else                                                            'other'
  end
$$;

comment on function price_use_group_nm(text) is
  '결정 0040 용도 묶음(실거래 이름) — transaction.main_use: 제1종근린생활·제2종근린생활·판매=shop(상가) / '
  '업무=office / 숙박=lodging / NULL·빈 글자=NULL / 교육연구·기타·모르는 글자=other(기타). '
  '구 층대 단가·동네 단가 흐름 요약표가 shop 만 센다. 인라인되게 search_path 를 안 박는다. 내부용';

revoke all on function price_use_group_nm(text) from public, anon, authenticated;

-- ── ② 구 × 층대 단가 분포 (사전계산) ────────────────────────────────────────
-- 왜 집합만: 통건물(일반)은 지번이 100% 마스킹되고 건물 한 채 값이라 ㎡당 단가의 성격이
--   다르다. 섞으면 분포가 오염된다.
-- 왜 window_from 을 굳혀 두나: 물질화뷰는 갱신 시점에 계산돼 그대로 굳는다. 화면이
--   "최근 24개월"이라고만 적으면 갱신을 미룬 날 그 문구만 조용히 거짓말이 된다.
--   시각은 KST 고정 — now() 는 UTC 라 월말·월초에 한 달이 어긋난다(timezone 룰).
-- 왜 unit_price 가 있는 행만 세나: n 은 화면에 "표본 N건"으로 나가고 중앙값은 unit_price
--   로 낸다. 단가가 없는 행을 n 에 세면 근거로 쓴 것보다 표본이 많다고 말하게 된다.
-- ⚠️ '지하'는 건물 몇 곳의 거래뿐이다 — 2017년부터 국토부가 상업업무용 실거래의 지하 floor 를 빈 값으로 줘
--    대부분 '층미상'에 있고(알려진한계), 대장과 맞대 층이 분명해진 것만 '지하'로 온다(결정 0050).
--    그래서 화면은 이 줄의 가운데값을 쓰지 않는다(건수만 · 결정 0051 — 낱건은 아래 list_sigungu_basement_tx).
-- ⚠️ 옥탑(99)은 '3층이상'에 들어간다(결정 0012 의 층대 정의가 ">=3").
-- ⓘ 층대는 **바른 층** 기준이다(2026-12-31b · 결정 0050) — 「10층」으로 적힌 1층 거래가 '3층이상' 값을 끌어올리지
--    않게 위 ⓪ 의 mv_tx_floor_fix 를 먼저 본다. 목록(①)과 같은 표를 읽어 둘이 다른 층을 말하지 않는다.
-- ⛔ 지분 거래는 뺀다(2026-10-08a) — 건물 일부 몫만 사고판 거래라 ㎡당 단가가 약 0.39배로 낮게
--    나와 분포를 끌어내린다. n(표본 수)도 지분을 뺀 수다(단가의 근거 수이므로).
-- ⛔ 상가(근생·판매) 거래만 센다(2026-10-18a · 결정 0040 D3) — 업무·숙박이 섞이면 구 안에서 비중이
--    해마다 바뀌어 단가가 조용히 출렁인다(강남 3층+ 업무 834만 vs 2종근생 1,621만). 화면 제목이
--    「상가 거래 기준」이라 이 조건을 빼면 제목이 거짓말이 된다.
create materialized view if not exists mv_sigungu_tx_stats as
with win as (
  select to_char((now() at time zone 'Asia/Seoul') - interval '24 months', 'YYYYMM') as from_ym
)
select
  t.sigungu_code,
  case
    when coalesce(fx.floor_no, t.floor_no) is null then '층미상'
    when coalesce(fx.floor_no, t.floor_no) < 0     then '지하'
    when coalesce(fx.floor_no, t.floor_no) = 1     then '1층'
    when coalesce(fx.floor_no, t.floor_no) = 2     then '2층'
    else                                                '3층이상'
  end                                                              as floor_band,
  min(w.from_ym)                                                   as window_from,
  count(*)::int                                                    as n,
  percentile_cont(0.5)  within group (order by t.unit_price)       as median_unit_price,
  percentile_cont(0.25) within group (order by t.unit_price)       as p25_unit_price,
  percentile_cont(0.75) within group (order by t.unit_price)       as p75_unit_price
from transaction t
cross join win w
left join mv_tx_floor_fix fx on fx.tx_id = t.tx_id
where t.tx_type = '집합'
  and t.unit_price is not null
  and not t.is_share
  and price_use_group_nm(t.main_use) = 'shop'
  and t.contract_ym >= w.from_ym
group by t.sigungu_code, 2;

comment on materialized view mv_sigungu_tx_stats is
  'Stage A(결정 0012) 구×층대 실거래 단가 분포 — 집합(구분소유) 거래만, 갱신 시점 기준 24개월. '
  '2026-10-08a: 지분 거래(is_share)는 뺀다 — 건물 일부 몫이라 ㎡당 단가가 낮게 나온다. '
  '2026-10-18a: 상가(근생·판매) 거래만 — 결정 0040 D3(price_use_group_nm(main_use) = shop · 업무·숙박·기타는 안 센다). '
  '2026-12-31b: 층대는 바른 층(mv_tx_floor_fix · 결정 0050) 기준 — 층 칸에 호 번호 앞 숫자가 든 분명한 거래만 옮겨 센다. '
  'window_from 은 그 창의 시작 달을 굳혀 둔 것이다(화면이 "최근 24개월"만 적으면 갱신을 미룬 날 '
  '그 문구가 조용히 거짓말이 된다). n 은 단가를 낼 수 있었던 행 수 = 중앙값의 실제 근거 수다. '
  '⚠️ 자료를 새로 넣으면 `python scripts/post_load.py` 로 갱신할 것. '
  '⛔ anon 에게 열지 않는다 — 화면은 get_sigungu_tx_stats() 로만 읽는다.';

-- `concurrently` 갱신의 전제 조건(없으면 갱신 중 이 표를 읽는 화면이 통째로 잠긴다).
create unique index if not exists idx_msts_key on mv_sigungu_tx_stats (sigungu_code, floor_band);

analyze mv_sigungu_tx_stats;

-- 층대 5칸을 **항상 같은 순서로** 내보낸다. 표본 0 인 층대는 물질화뷰에 행 자체가 없어,
-- 그대로 내면 그 칸이 화면에서 사라져 "지하는 아예 안 판다"처럼 읽힌다.
-- 구 이름도 서버가 준다 — 화면에 지역명을 글자로 박으면 자료가 늘 때 화면만 낡는다
-- (list_open_sigungu·list_building_districts 와 같은 원칙).
create or replace function get_sigungu_tx_stats(sigungu text)
returns table (
  floor_band        text,
  n                 int,
  median_unit_price numeric,
  p25_unit_price    numeric,
  p75_unit_price    numeric,
  window_from       text,
  sigungu_nm        text
)
language sql
stable
security definer
set search_path = public
as $$
  select b.band,
         coalesce(s.n, 0),
         s.median_unit_price,
         s.p25_unit_price,
         s.p75_unit_price,
         -- 창은 갱신할 때 한 번 정해져 표 전체가 같은 값을 가진다. 그 구에 거래가
         -- 한 건도 없어도 "언제부터 세었는지"는 말할 수 있어야 하므로 전체에서 읽는다.
         (select max(m.window_from) from mv_sigungu_tx_stats m),
         (select o.sigungu_nm from mv_open_sigungu o
           where o.sigungu_code = get_sigungu_tx_stats.sigungu)
  from (values ('지하', 1), ('1층', 2), ('2층', 3), ('3층이상', 4), ('층미상', 5)) as b(band, ord)
  left join mv_sigungu_tx_stats s
    on s.sigungu_code = get_sigungu_tx_stats.sigungu
   and s.floor_band  = b.band
  order by b.ord;
$$;

comment on function get_sigungu_tx_stats(text) is
  'Stage A(결정 0012) 구 실거래 단가 분포 — 층대 5칸을 **항상 같은 순서로** 돌려준다. '
  '표본이 없는 층대는 물질화뷰에 행이 없으므로 여기서 n=0 으로 채운다(칸이 사라지면 '
  '"그 층은 아예 안 판다"처럼 읽힌다). 화면은 n<5 면 수치를 감추고 "표본 부족"만 적는다. '
  'window_from 은 집계한 창의 시작 달, sigungu_nm 은 구 이름(화면에 지역명을 박지 않기 위해 '
  '서버가 준다). security definer — 물질화뷰가 anon 에게 닫혀 있어 소유자 권한으로 대신 읽는다. '
  '상가(근생·판매) 거래만 — 결정 0040 D3·D8(2026-10-18a)';

revoke all on function list_parcel_transactions(text) from public, anon, authenticated;
revoke all on function get_sigungu_tx_stats(text) from public, anon, authenticated;

-- ── ②-1 구의 지하 거래 낱건 (2026-12-31d · 결정 0051) ───────────────────────
-- 왜 낱건인가: 지하는 대장과 맞대 층이 분명해진 거래뿐이라 한 구에 몇 건, 그것도 건물 몇 곳의 것이다.
--   가운데값 하나로 적으면 구 전체의 지하 값으로 읽힌다 → 화면은 거래마다 점 하나 + 「건물 N곳, M건」.
-- ⛔ where 는 위 mv_sigungu_tx_stats 와 **같은 조건**이어야 한다 — 다르면 「지하 N건」과 점 수가 갈린다.
--    창의 시작 달은 다시 계산하지 않고 그 표의 window_from 을 읽는다(갱신을 미룬 날 둘이 어긋나지 않게).
-- ⛔ 캐스트 둘(::char(5) · ::char(6))을 지우지 말 것 — 칸이 char 라 text 와 견주면 칸 쪽이 캐스트돼 idx_tx_region 을 못 탄다.
-- ⓘ building_no 는 상한 100 으로 자른 **뒤에** 매긴다 — 이 답 안의 땅들을 땅 번호(pnu) 차례로 1부터 센 번호다. 땅 번호 자체는 내보내지 않는다.
create or replace function list_sigungu_basement_tx(sigungu text)
returns table (
  floor_no     smallint,
  contract_ym  text,
  bld_area_m2  numeric,
  price_won    bigint,
  unit_price   numeric,
  building_no  int
)
language sql
stable
security definer
set search_path = public
as $$
  select r.floor_no, r.contract_ym, r.bld_area_m2, r.price_won, r.unit_price,
         case when r.pnu is not null then (dense_rank() over (order by r.pnu))::int end
  from (
    select coalesce(fx.floor_no, t.floor_no) as floor_no,
           t.contract_ym::text               as contract_ym,
           t.bld_area_m2, t.price_won, t.unit_price,
           t.pnu, t.contract_day, t.tx_id
    from transaction t
    left join mv_tx_floor_fix fx on fx.tx_id = t.tx_id
    where t.sigungu_code = list_sigungu_basement_tx.sigungu::char(5)
      and t.tx_type = '집합'
      and t.unit_price is not null
      and not t.is_share
      and price_use_group_nm(t.main_use) = 'shop'
      and t.contract_ym >= (select max(m.window_from) from mv_sigungu_tx_stats m)::char(6)
      and coalesce(fx.floor_no, t.floor_no) < 0
    order by t.contract_ym desc, t.contract_day desc nulls last, t.tx_id
    limit 100
  ) r
  order by r.contract_ym desc, r.contract_day desc nulls last, r.tx_id;
$$;

comment on function list_sigungu_basement_tx(text) is
  '결정 0051 구 상가의 지하 거래 낱건 — 화면이 지하 가운데값 대신 거래마다 점 하나를 찍는 재료(건물 몇 곳의 거래라 '
  '가운데값을 내면 구 전체의 지하 값처럼 읽힌다). 세는 조건은 mv_sigungu_tx_stats 의 「지하」 칸과 같다(집합 · 단가 있음 · '
  '지분 아님 · 상가 · 바른 층이 0 아래 · 창의 시작 달은 그 요약표의 window_from). 최신순 100행 상한. '
  'building_no 는 이 답 안에서 땅마다 매긴 번호일 뿐이다(건물 수를 세는 데만 쓴다 · 땅을 모르면 NULL) — '
  '땅 번호·주소·건물 이름·거래 번호는 내보내지 않는다. security definer — transaction 이 anon 에게 닫혀 있어 소유자 권한으로 대신 읽는다';

revoke all on function list_sigungu_basement_tx(text) from public, anon, authenticated;


-- ── ③ 구 × 연도 단가 흐름 (사전계산 · 2026-09-09a · 결정 0027) ──────────────
-- 위 ②가 "지금 얼마쯤인가"(최근 24개월)라면 이쪽은 "그동안 어떻게 움직였나"다.
-- 2024-01 이전 거래는 지번이 가려져 PNU 가 0 이라 건물에는 못 붙이고 구에는 붙는다 —
-- 그래서 **지역 카드로만** 낸다(결정 0027 §1).
-- ⚠️ n 과 n_all 을 둘 다 둔다: n 은 단가(unit_price)가 있어 중앙값의 근거가 된 행 수,
--    n_all 은 집합 거래 전부(층 미상 비율의 분모). 하나만 두면 "근거 수"와 "그 해 거래
--    수"가 섞여, 몇 건으로 낸 가운데값을 많은 표본처럼 말하게 된다(절대 규칙 3).
-- ⚠️ ym_cnt(그 해에 자료가 있는 달 수)·first_ym·last_ym: 자료가 해의 일부뿐인 해를
--    화면이 "(9~12월분)"이라 적을 수 있게 — 안 적으면 그 해가 유난히 한산해 보인다.
-- ⚠️ ②의 24개월 창·게이트·성적표는 건드리지 않는다(백필은 그 창 밖이다).
-- ⛔ 지분 거래(2026-10-08a): 단가 셋·n·median_area_m2 에서는 **빼고**, n_all·floor_missing·
--    ym_cnt·first_ym·last_ym 에는 **그대로 센다**(👤 결정 — 그 해 거래 N건은 실제로 있던 거래 수다).
--    그래서 where 가 아니라 filter 다 — where 에 걸면 건수까지 줄어든다.
-- ⛔ 상가(근생·판매) 거래만(2026-10-18a · 결정 0040 D3·D8) — 이건 **where** 다. 단가·건수·층 미상 %가
--    같은 거래 집단(상가)을 말해야 한다("그 해 거래 N건"도 상가 거래 수). 지분과 거꾸로다 — 헷갈리지 말 것.
create materialized view if not exists mv_sigungu_tx_yearly as
select
  t.sigungu_code,
  substr(t.contract_ym, 1, 4)                                                   as yr,
  count(*)::int                                                                 as n_all,
  count(*) filter (where t.unit_price is not null and not t.is_share)::int      as n,
  percentile_cont(0.5)  within group (order by t.unit_price)
    filter (where t.unit_price is not null and not t.is_share)                  as median_unit_price,
  percentile_cont(0.25) within group (order by t.unit_price)
    filter (where t.unit_price is not null and not t.is_share)                  as p25_unit_price,
  percentile_cont(0.75) within group (order by t.unit_price)
    filter (where t.unit_price is not null and not t.is_share)                  as p75_unit_price,
  -- 그 해 단가의 **근거가 된 거래 한 건**이 얼마나 큰 물건이었나(2026-09-09b).
  -- ⛔ filter 를 위 셋과 **똑같이** 둔다 — 다른 모집단에서 재면 두 숫자가 서로 다른 거래를
  --    말하게 된다. `unit_price` 는 `bld_area_m2 > 0` 일 때만 생기는 생성 컬럼이라, 이
  --    filter 하나로 면적이 0·빈 행은 자연히 빠진다(면적 조건을 따로 적을 이유가 없다).
  percentile_cont(0.5)  within group (order by t.bld_area_m2)
    filter (where t.unit_price is not null and not t.is_share)                  as median_area_m2,
  count(*) filter (where t.floor_no is null)::int                               as floor_missing,
  count(distinct t.contract_ym)::int                                            as ym_cnt,
  min(t.contract_ym)                                                            as first_ym,
  max(t.contract_ym)                                                            as last_ym
from transaction t
where t.tx_type = '집합'
  and price_use_group_nm(t.main_use) = 'shop'
group by t.sigungu_code, substr(t.contract_ym, 1, 4);

comment on materialized view mv_sigungu_tx_yearly is
  '결정 0027 구×연도 집합(구분소유) 실거래 단가 요약 — 동네 매매 단가 흐름 카드의 재료. '
  'n 은 단가가 있어 중앙값 근거가 된 행 수, n_all 은 그 해 집합 거래 전부(층 미상 비율 분모), '
  'ym_cnt·first_ym·last_ym 은 자료가 해의 일부뿐인지 화면이 적기 위한 값. '
  '2026-09-09b: median_area_m2 = 그 해 단가의 근거가 된 거래 **한 건**의 건물면적 중앙값(㎡) — '
  '단가와 같은 모집단에서 잰다. 다른 해보다 유난히 작으면 초소형 구획이 무더기로 거래된 해다. '
  '2026-10-08a: 지분 거래(is_share)는 단가 셋·n·median_area_m2 에서 빼고 n_all·floor_missing·ym_cnt·first_ym·last_ym 에는 센다. '
  '2026-10-18a: 상가(근생·판매) 거래만 — 결정 0040 D3·D8(where — 단가·n_all·floor_missing·ym_cnt·first_ym·last_ym 모두 상가 거래만). '
  '⚠️ 자료를 새로 넣으면 `python scripts/post_load.py` 로 갱신할 것. '
  '⛔ anon 에게 열지 않는다 — 화면은 api.get_sigungu_tx_yearly() 로만 읽는다.';

-- `concurrently` 갱신의 전제 조건(없으면 갱신 중 이 표를 읽는 화면이 통째로 잠긴다).
create unique index if not exists idx_msty_key on mv_sigungu_tx_yearly (sigungu_code, yr);

analyze mv_sigungu_tx_yearly;

-- 연도 오름차순. 구 이름도 서버가 준다(화면에 지역명을 박지 않는다 — get_sigungu_tx_stats 와 같은 원칙).
-- 표본이 없는 해는 행이 없다 — 이 카드는 "이어진 흐름"이 아니라 "자료가 있는 해의 사실"이라 빈 해를 0 으로 채우지 않는다
-- (채우면 "그 해엔 거래가 없었다"로 읽히는데 실제로는 자료가 없는 것일 수 있다).
create or replace function get_sigungu_tx_yearly(sigungu text)
returns table (
  yr                text,
  n                 int,
  n_all             int,
  median_unit_price numeric,
  p25_unit_price    numeric,
  p75_unit_price    numeric,
  median_area_m2    numeric,
  floor_missing     int,
  ym_cnt            int,
  first_ym          text,
  last_ym           text,
  sigungu_nm        text
)
language sql
stable
security definer
set search_path = public
as $$
  select m.yr, m.n, m.n_all, m.median_unit_price, m.p25_unit_price, m.p75_unit_price,
         m.median_area_m2, m.floor_missing, m.ym_cnt, m.first_ym, m.last_ym,
         (select o.sigungu_nm from mv_open_sigungu o
           where o.sigungu_code = get_sigungu_tx_yearly.sigungu)
  from mv_sigungu_tx_yearly m
  where m.sigungu_code = get_sigungu_tx_yearly.sigungu
  order by m.yr;
$$;

comment on function get_sigungu_tx_yearly(text) is
  '결정 0027 구 실거래 단가의 연도별 흐름 — 집합 거래만, 연도 오름차순, 자료가 있는 해만. '
  '화면은 n<5 면 수치를 감추고 "표본 부족"만 적는다(절대 규칙 3). security definer — 물질화뷰가 '
  'anon 에게 닫혀 있어 소유자 권한으로 대신 읽는다. sigungu_nm 은 구 이름(화면에 지역명을 박지 않기 위해). '
  '2026-09-09b: median_area_m2 = 그 해 단가의 근거가 된 거래 한 건의 건물면적 중앙값(㎡). '
  '⛔ 숫자를 거르는 칸이 아니다 — 초소형 구획이 무더기로 거래된 해를 사람이 알아보게 하는 사실 한 칸이다. '
  '상가(근생·판매) 거래만 — 결정 0040 D3·D8(2026-10-18a)';

revoke all on function get_sigungu_tx_yearly(text) from public, anon, authenticated;


-- =====================================================================
-- 반경 조회용 지리 인덱스
-- =====================================================================
-- 기존 idx_parcel_geom 은 **geometry** 인덱스라 미터 단위 반경 질의(geography)에 붙지 않는다.
-- 4326 geometry 로 거리를 재면 단위가 '도(degree)'라 위도에 따라 실제 거리가 달라진다 — 그래서 미터로 잰다
-- (아래 둘레의 업종 분포·인허가 반경 500m 가 이 색인을 탄다 · 처음 이 색인을 낳은 참고 시세 사다리는 결정 0041 로 내렸다).
-- ⚠️ 이 인덱스를 만드는 동안 parcel(1.1M 행)에 **쓰기가 잠긴다**(SHARE 락 — 읽기는 된다).
--    대시보드 SQL Editor 는 한 트랜잭션이라 concurrently 를 쓸 수 없다. 적재 작업과
--    겹치지 않는 시간에 적용할 것.
-- ⓘ 좌표는 지금 parcel.lat/lng 와 geom 이 같은 값에서 나온다(load_sangkwon_snapshot 이
--    lat/lng 로 geom 을 만든다). 둘이 어긋나지 않게 하는 제약은 아직 없다(별건).
create index if not exists idx_parcel_geog on parcel using gist ((geom::geography));

-- =====================================================================
-- 둘레의 업종 분포 (결정 0014 · 마이그레이션 2026-08-22c)
-- =====================================================================
-- 층별 화면에 "이 동네에 무슨 장사가 몇 곳 있나"를 두 자로 보여준다:
--   ① 상권 스코프 — 이 땅이 속한 상권(들) 안. 겹치면 전부(결정 0011 과 같은 규칙)
--   ② 반경 스코프 — 이 땅에서 500m 안
--
-- ## 왜 ①만 미리 계산하나 (2026-08-22 라이브 실측이 정했다)
--
--   ① 그때그때 세기                    → 12,512ms(찬 캐시) / 56ms(더운 캐시)
--   ② 반경, geom::geography 로 바로     → 47,756ms  ← 캐스트가 gist 인덱스를 죽인다
--   ③ 반경, bbox 선거름 + geography     →  2,976ms  ← 3초 제한 코앞
--   ④ 반경, 이웃 필지 PNU 배열 경유     →    469ms  ← 채택
--
-- ①이 더울 때 56ms 인데 찰 때 12.5초인 것이 핵심이다 — 2026-08-11 v_coverage_stats 500
-- 사고와 같은 병이라, 더운 캐시로 재고 "빠르다"고 하면 첫 방문자만 죽는다. 상권 안 점포
-- 수는 (상권, 분기)만으로 정해지고 필지와 무관하므로 미리 계산할 수 있다(굽기 26.7초 ·
-- 62,457행 · 5.6MB · 읽기 0.32ms). ⚠️ 반대로 반경은 답이 필지마다 달라 미리 못 굽는다.
--
-- ## 왜 반경을 이웃 필지로 재나
--
-- (처음엔) 참고 시세 사다리가 같은 화면에서 "반경 500m"를 이웃 필지로 정의해 썼다 — 두 블록이
-- 서로 다른 자로 500m 를 재면 비교가 거짓말이 된다(그 사다리는 결정 0041 로 내렸다). 두 자의 답을 8곳에서 대조해 최대
-- 차이 1.4% 임을 확인했다(unit_business.pnu 채움률 99.94%).
--
-- ⓘ 이 조인은 상권 쪽 색인 idx_district_geom 으로 간다(점포 표는 최신 분기만 순차로 훑는다 —
--    2026-10-01 EXPLAIN). 점포 쪽 idx_ub_geom 은 계획에 없고 09-27·10-01 갱신 때도 안 쓰여
--    2026-10-01b 로 지웠다.
create materialized view if not exists mv_district_industry_mix as
select d.district_id,
       ub.snapshot_ym,
       ub.cat_l_cd, ub.cat_l_nm,
       ub.cat_m_cd, ub.cat_m_nm,
       count(*)::int as n
from district d
join unit_business ub
  on ub.geom is not null
 and st_contains(d.geom, ub.geom)
where ub.snapshot_ym = (select r.loaded_ym from snapshot_release r)   -- 표지 loaded_ym(결정 0035)
group by 1, 2, 3, 4, 5, 6;

comment on materialized view mv_district_industry_mix is
  '상권 × 업종(중분류) 점포 수 — 최신 분기 한 개만. 살아있는 쿼리는 찬 캐시에서 12.5초라 '
  '미리 굽는다(라이브 실측, 굽기 26.7초 · 읽기 0.32ms). 대분류는 이 표를 합쳐서 낸다. '
  '⚠️ 상권이 겹치는 자리의 점포는 **양쪽에 모두** 세어진다(2026-08-22 실측: 상권 안 462,858곳 중 '
  '17,946곳 = 3.9% 가 두 상권에 겹침, 3겹은 0건). 상권끼리 더하면 그만큼 부풀려진다. '
  '⚠️ 어느 분기인지는 **구울 때** 굳는다 — 표지 loaded_ym(다 들어온 분기 · 결정 0035)으로 굽고, post_load.py 가 구운 뒤 화면 기준(published_ym)을 올린다. '
  '⛔ anon 에게 열지 않는다 — 화면은 list_industry_mix 함수로만 읽는다.';

-- `concurrently` 갱신의 전제 조건. 조회(상권 몇 개 + 분기 하나)도 이 인덱스로 탄다(0.32ms).
create unique index if not exists mv_district_industry_mix_key
  on mv_district_industry_mix (district_id, snapshot_ym, cat_m_cd);

analyze mv_district_industry_mix;

-- ⚠️ 파라미터를 `p_` 로 시작하는 이유: `pnu` 는 컬럼 이름과 겹친다. 겹치면 PostgreSQL 이
--    컬럼을 우선 집어 `where p.pnu = p.pnu`(= 전 국토)가 된다.
-- ⛔ `p_pnu::char(19)` 캐스트를 지우지 말 것 — 컬럼이 char(19) 라 text 와 견주면 **컬럼 쪽**이
--    캐스트돼 인덱스가 통째로 죽는다(2026-08-16b 실측 459.8ms↔0.796ms).
create or replace function list_industry_mix(p_pnu text)
returns jsonb
language sql
stable
security definer
set search_path = public
as $$
  with snap as (
    -- 두 블록이 반드시 **같은 분기**를 말하게 한다. 정본은 사전계산표 쪽이다 —
    -- 표가 낡으면 두 블록이 **함께** 낡을 뿐, 서로 다른 분기를 말하지는 않는다
    -- (한 화면에서 두 숫자가 다른 기간을 말하는 것이 가장 나쁜 상태다).
    select coalesce(
             (select max(m.snapshot_ym) from mv_district_industry_mix m),
             (select r.published_ym from snapshot_release r)) as ym
  ),
  me as (
    -- 좌표가 없으면 아예 답하지 않는다. 여기를 열어 두면 반경 0곳이 "이 동네엔 가게가
    -- 없다"는 **단정**으로 새어 나간다(list_building_districts 와 같은 원칙).
    select p.geom as g, p.geom::geography as gg
    from parcel p
    where p.pnu = p_pnu::char(19) and p.geom is not null
  ),
  hit as (
    -- 술어를 st_contains 로 맞춘다 — 결정 0008·0011 의 실측이 이 술어로 나온 숫자다.
    select d.district_id, d.district_nm, d.district_type, d.source_nm, d.area_m2
    from district d cross join me
    where st_contains(d.geom, me.g)
  ),
  near as (
    -- ⚠️ char(19)[] 이라야 한다. text[] 로 두면 배열 조건이 인덱스 안으로 못 들어가
    --    힙 필터로 밀린다(list_price_bands L4 주석의 실측과 같은 병).
    -- 마지막 인자 false = 구면으로 잰다. list_price_bands 와 같은 자를 쓴다.
    select coalesce(array_agg(p.pnu), '{}'::char(19)[]) as pnus
    from parcel p cross join me
    where p.geom is not null
      and st_dwithin(p.geom::geography, me.gg, 500, false)
  ),
  dcat as (
    select h.district_id, m.cat_l_cd, m.cat_l_nm, sum(m.n)::int as n
    from hit h
    join mv_district_industry_mix m
      on m.district_id = h.district_id
     and m.snapshot_ym = (select ym from snap)
    group by 1, 2, 3
  ),
  rcat as (
    select ub.cat_l_cd, ub.cat_l_nm, count(*)::int as n
    from unit_business ub cross join near
    where ub.snapshot_ym = (select ym from snap)
      and ub.pnu = any(near.pnus)
    group by 1, 2
  ),
  dj as (
    select h.area_m2, h.district_id,
           jsonb_build_object(
             'district_id', h.district_id,
             'name', h.district_nm,
             'type', h.district_type,
             'source_nm', h.source_nm,
             'total', coalesce((select sum(c.n) from dcat c
                                 where c.district_id = h.district_id), 0)::int,
             'cats', coalesce((select jsonb_agg(
                                        jsonb_build_object('cd', c.cat_l_cd,
                                                           'nm', c.cat_l_nm,
                                                           'n',  c.n)
                                        order by c.n desc, c.cat_l_cd)
                                 from dcat c where c.district_id = h.district_id),
                              '[]'::jsonb)
           ) as j
    from hit h
  )
  select jsonb_build_object(
    'snapshot_ym', (select ym from snap),
    'radius_m', 500,
    -- 좁은 상권이 더 구체적인 설명이라 먼저 온다(list_building_districts 와 같은 정렬).
    'districts', coalesce((select jsonb_agg(dj.j order by dj.area_m2 asc, dj.district_id)
                            from dj), '[]'::jsonb),
    -- 좌표가 없으면 null 이다. **빈 집계가 아니라 "모른다"** 라서 화면이 그 블록을 감춘다.
    'radius', case when exists (select 1 from me) then jsonb_build_object(
        'total', coalesce((select sum(r.n) from rcat r), 0)::int,
        'cats',  coalesce((select jsonb_agg(
                                    jsonb_build_object('cd', r.cat_l_cd,
                                                       'nm', r.cat_l_nm,
                                                       'n',  r.n)
                                    order by r.n desc, r.cat_l_cd)
                            from rcat r), '[]'::jsonb)
      ) else null end
  );
$$;

comment on function list_industry_mix(text) is
  '결정 0014 이 필지 둘레의 업종 분포(대분류). districts = 속한 상권마다 한 묶음(겹치면 전부, '
  '좁은 상권 먼저) · radius = 반경 500m. radius 가 null 이면 필지 좌표가 없어 **모른다**는 뜻이고 '
  '빈 집계와 다르다. snapshot_ym 은 두 블록이 함께 쓰는 분기다(사전계산표가 정본). '
  '⚠️ 상권끼리 더하지 말 것 — 겹치는 자리의 점포는 양쪽에 세어진다(실측 3.9%). '
  'security definer — unit_business·parcel·district 가 anon 에게 닫혀 있어 소유자 권한으로 '
  '대신 읽는다. **나가는 것은 업종별 개수뿐이다 — 상호명은 한 글자도 나가지 않는다.**';

-- 대분류를 누를 때만 부른다(첫 화면에서 75종을 다 내려보내지 않는다).
-- ⛔ `p_cat::char(2)` 캐스트도 같은 이유다 — cat_l_cd 가 char(2) 다.
create or replace function list_industry_detail(p_pnu text, p_cat text)
returns jsonb
language sql
stable
security definer
set search_path = public
as $$
  with snap as (
    select coalesce(
             (select max(m.snapshot_ym) from mv_district_industry_mix m),
             (select r.published_ym from snapshot_release r)) as ym
  ),
  me as (
    select p.geom as g, p.geom::geography as gg
    from parcel p
    where p.pnu = p_pnu::char(19) and p.geom is not null
  ),
  hit as (
    select d.district_id, d.district_nm, d.area_m2
    from district d cross join me
    where st_contains(d.geom, me.g)
  ),
  near as (
    select coalesce(array_agg(p.pnu), '{}'::char(19)[]) as pnus
    from parcel p cross join me
    where p.geom is not null
      and st_dwithin(p.geom::geography, me.gg, 500, false)
  ),
  dsub as (
    select h.district_id, m.cat_m_cd, m.cat_m_nm, sum(m.n)::int as n
    from hit h
    join mv_district_industry_mix m
      on m.district_id = h.district_id
     and m.snapshot_ym = (select ym from snap)
     and m.cat_l_cd = p_cat::char(2)
    group by 1, 2, 3
  ),
  rsub as (
    select ub.cat_m_cd, ub.cat_m_nm, count(*)::int as n
    from unit_business ub cross join near
    where ub.snapshot_ym = (select ym from snap)
      and ub.pnu = any(near.pnus)
      and ub.cat_l_cd = p_cat::char(2)
    group by 1, 2
  ),
  dj as (
    select h.area_m2, h.district_id,
           jsonb_build_object(
             'district_id', h.district_id,
             'name', h.district_nm,
             'total', coalesce((select sum(s.n) from dsub s
                                 where s.district_id = h.district_id), 0)::int,
             'cats', coalesce((select jsonb_agg(
                                        jsonb_build_object('cd', s.cat_m_cd,
                                                           'nm', s.cat_m_nm,
                                                           'n',  s.n)
                                        order by s.n desc, s.cat_m_cd)
                                 from dsub s where s.district_id = h.district_id),
                              '[]'::jsonb)
           ) as j
    from hit h
  )
  select jsonb_build_object(
    'snapshot_ym', (select ym from snap),
    'radius_m', 500,
    -- 물어본 업종을 그대로 돌려준다 — 화면이 늦게 도착한 답(그 사이 다른 업종을 고른
    -- 경우)을 버릴 수 있어야 한다. 이게 없으면 목록이 조용히 뒤바뀐다.
    'cat_l_cd', p_cat,
    'districts', coalesce((select jsonb_agg(dj.j order by dj.area_m2 asc, dj.district_id)
                            from dj), '[]'::jsonb),
    'radius', case when exists (select 1 from me) then jsonb_build_object(
        'total', coalesce((select sum(s.n) from rsub s), 0)::int,
        'cats',  coalesce((select jsonb_agg(
                                    jsonb_build_object('cd', s.cat_m_cd,
                                                       'nm', s.cat_m_nm,
                                                       'n',  s.n)
                                    order by s.n desc, s.cat_m_cd)
                            from rsub s), '[]'::jsonb)
      ) else null end
  );
$$;

comment on function list_industry_detail(text, text) is
  '결정 0014 고른 대분류 안의 중분류 분포. 반환 구조는 list_industry_mix 와 같고 cat_l_cd 를 '
  '그대로 되돌려 준다(늦게 도착한 답을 화면이 버릴 수 있게). '
  'security definer — **나가는 것은 업종별 개수뿐이다(상호명 없음).**';

revoke all on function list_industry_mix(text) from public, anon, authenticated;
revoke all on function list_industry_detail(text, text) from public, anon, authenticated;


-- ── 업종별 층 분포 (2026-10-09b · 물결 2-2 · 결정 0036 결정 18 ⑲~㉑) ──────────────────
-- 업종 분포 카드에서 대분류를 고르면 그 대분류(창업자 칩이면 짝 중분류까지) 가게가 몇 층에
-- 있는지를 한 줄로 보탠다. 범위는 형제 둘과 같다 — 속한 상권 안(미리 굽는다) + 반경 500m(그때그때).
-- ⓘ 옛 한 인자 판 industry_floor_band(smallint)(2026-10-09b) 자리다 — 2026-10-14b 가 두 인자 판으로 바꾸고 옛 판을
--    지웠다(같은 이름이 둘 남으면 post_load --check 함수 대조가 [사고]). 되살리지 말 것.
-- 업종별 층 줄의 층 묶음 다섯 — 지하(b) · 1층(1) · 2층(2) · 3층 이상(3+ — 옥탑 99 포함) · 층 미상(na).
-- 2026-10-14b(물결 2-2c): floor_no 가 NULL 이어도 '지하인데 층 모름' 칸(unit_business.floor_basement_unknown)이
-- true 면 지하(b)로 센다 — 층 번호는 지어내지 않고(절대 규칙 4) 묶음만 지하로 옮긴다.
-- ⛔ 층 미상(NULL)을 빼지 않는다 — 점포 표의 절반쯤(202606 전국 50.3%)이 층이 비어 있어서,
--    빼면 남은 넷이 그 범위의 전부처럼 읽힌다. 미상은 경고가 아니라 **값**이다.
-- ⛔ `strict` 를 붙이지 말 것 — strict 면 NULL 입력에 함수가 아예 안 불리고 NULL 을 돌려줘,
--    층 미상이 'na' 묶음이 아니라 이름 없는 묶음이 된다(화면 열쇠 다섯이 깨진다). 칸이 NULL 인
--    옛 분기 행(👤 D1 — 거슬러 채우지 않는다)도 그래서 'na' 로 간다.
-- ⛔ 칸 검사는 `is true` 로 — `= true`·`coalesce` 를 빼면 NULL 칸이 'b' 로도 'na' 로도 안 가는 갈래가 생긴다.
create or replace function industry_floor_band(p_floor smallint, p_basement_unknown boolean)
returns text
language sql
immutable
as $$
  select case
           when p_floor is null and p_basement_unknown is true then 'b'
           when p_floor is null then 'na'
           when p_floor < 0     then 'b'
           when p_floor = 1     then '1'
           when p_floor = 2     then '2'
           else '3+'
         end;
$$;

comment on function industry_floor_band(smallint, boolean) is
  '업종별 층 분포의 층 묶음 다섯(2026-10-09b · 두 인자 판 2026-10-14b) — 층 NULL 이고 지하인데 층 모름 칸이 true 면 ''b''(지하) · '
  '그 밖의 NULL = ''na''(층 미상 — 칸 NULL 인 옛 분기 포함) · 음수 = ''b''(지하) · 1 = ''1'' · 2 = ''2'' · '
  '그 밖 = ''3+''(3층 이상 — 옥탑 99 는 ''3+''). 요약표 mv_district_industry_floor 와 list_industry_floors 가 '
  '같은 이 함수로 묶는다(두 범위가 다른 자로 묶이지 않게). strict 가 아니다 — NULL 도 묶음이다.';

-- 공개키가 직접 부를 일이 없다 — 요약표·함수 안에서만 쓴다(🚪 닫힌 채 태어나도 한 번 더 닫는다).
revoke all on function industry_floor_band(smallint, boolean) from public, anon, authenticated;

-- 형제 mv_district_industry_mix 의 정의를 그대로 두고 층 묶음 칸 하나만 더했다. 분기도 같은 자 —
-- 표지 loaded_ym(결정 0035 · published 가 아니다)으로 굽고, post_load.py 가 업종 표와 한 트랜잭션에서
-- 굽는다. 같은 (상권·분기·중분류)의 n 을 층 묶음끼리 더하면 형제 표의 n 과 같아야 한다 —
-- post_load.py --check 가 그 합을 대조한다(어긋나면 [낡음]).
-- 2026-10-14b(물결 2-2c): 층 묶음을 두 인자 판으로 다시 구웠다(_next → 바꿔 끼우기 · 유일 색인 이름까지 되돌림).
create materialized view if not exists mv_district_industry_floor as
select d.district_id,
       ub.snapshot_ym,
       ub.cat_l_cd, ub.cat_l_nm,
       ub.cat_m_cd, ub.cat_m_nm,
       public.industry_floor_band(ub.floor_no, ub.floor_basement_unknown) as floor_band,
       count(*)::int as n
from district d
join unit_business ub
  on ub.geom is not null
 and st_contains(d.geom, ub.geom)
where ub.snapshot_ym = (select r.loaded_ym from snapshot_release r)   -- 표지 loaded_ym(결정 0035)
group by 1, 2, 3, 4, 5, 6, 7;

comment on materialized view mv_district_industry_floor is
  '상권 × 업종(중분류) × 층 묶음 점포 수 — 최신 분기 한 개만(2026-10-09b · 물결 2-2 · 두 인자 묶음 2026-10-14b). '
  'mv_district_industry_mix 의 층 묶음 판 — 같은 (상권·중분류) 의 n 합이 형제와 같아야 한다(post_load --check 가 대조). '
  '층 묶음은 industry_floor_band(floor_no, floor_basement_unknown) 다섯(b · 1 · 2 · 3+ · na — 옥탑 99 는 3+, '
  '숫자 없이 지하라고만 적힌 가게는 칸이 채워진 분기부터 b, 층 미상은 na 로 그대로 센다). '
  '⚠️ 상권이 겹치는 자리의 점포는 **양쪽에 모두** 세어진다(형제와 같다 — 상권끼리 더하지 말 것). '
  '⚠️ 어느 분기인지는 **구울 때** 굳는다 — 표지 loaded_ym(다 들어온 분기 · 결정 0035)으로 굽고, post_load.py 가 구운 뒤 화면 기준(published_ym)을 올린다. '
  '⛔ anon 에게 열지 않는다 — 화면은 list_industry_floors 함수로만 읽는다.';

-- `concurrently` 갱신의 전제 조건(형제와 같은 꼴 + 층 묶음).
create unique index if not exists mv_district_industry_floor_key
  on mv_district_industry_floor (district_id, snapshot_ym, cat_m_cd, floor_band);

analyze mv_district_industry_floor;

-- ⛔ 새 물질화뷰는 anon 에게 자동으로 열린다(pg_default_acl) — 만든 자리에서 닫는다(아래 목록에도 한 번 더).
revoke all on mv_district_industry_floor from public, anon, authenticated;

-- 대분류를 고른 뒤에만 부른다(첫 화면 미리 부르기에 넣지 않는다). 칸 둘은 형제 list_industry_detail 과
-- 같은 자를 쓴다 — snap(1순위 요약표 · 2순위 published) · me · hit · near 가 글자 그대로 같다.
-- p_cat_m 이 null 이면 그 대분류 전체, 배열이면 그 중분류들만(창업자 칩의 짝 — 학원은 코드 둘).
-- ⛔ `p_cat_l::char(2)` · `p_cat_m::char(4)[]` 캐스트를 지우지 말 것 — 칸이 char 라 text 로 견주면
--    컬럼 쪽이 캐스트돼 색인이 죽는다(2026-08-16b 와 같은 병).
-- ⛔ bands 열쇠 다섯은 **늘 다 있다**(없는 묶음은 0) — 화면 검증기가 열쇠 하나라도 빠지면 그 응답을 버린다.
-- 2026-10-14b(물결 2-2c): 반경 집계도 요약표와 같은 두 인자 묶음 · 응답에 basement_unknown_counted —
--    그 분기가 '지하인데 층 모름' 칸이 채워진 분기인가(화면이 설명 문구 두 벌을 가른다 · 👤 D2').
create or replace function list_industry_floors(p_pnu text, p_cat_l text, p_cat_m text[] default null)
returns jsonb
language sql
stable
security definer
set search_path = public
as $$
  with snap as (
    select coalesce(
             (select max(m.snapshot_ym) from mv_district_industry_floor m),
             (select r.published_ym from snapshot_release r)) as ym
  ),
  me as (
    select p.geom as g, p.geom::geography as gg
    from parcel p
    where p.pnu = p_pnu::char(19) and p.geom is not null
  ),
  hit as (
    select d.district_id, d.district_nm, d.area_m2
    from district d cross join me
    where st_contains(d.geom, me.g)
  ),
  near as (
    select coalesce(array_agg(p.pnu), '{}'::char(19)[]) as pnus
    from parcel p cross join me
    where p.geom is not null
      and st_dwithin(p.geom::geography, me.gg, 500, false)
  ),
  band as (
    -- 열쇠 다섯 — 순서는 화면이 정한다(FLOOR_BAND_ORDER). 여기서는 빠짐없이 있게만 한다.
    select v.k from (values ('b'), ('1'), ('2'), ('3+'), ('na')) as v(k)
  ),
  counted as (
    -- 그 분기 점포 행 하나(기본키 차례 첫 행 — 색인 한 번)의 '지하인데 층 모름' 칸이 채워졌나.
    -- 칸은 2026-10-14a 뒤 적재한 분기만 true/false 이고 옛 분기는 NULL 이다(👤 D1 · 적재기가 한 분기 안
    -- NULL 0 을 확인한다). 분기에 행이 없으면 false — 화면은 옛 문구를 그대로 둔다.
    select coalesce((
             select ub.floor_basement_unknown is not null
             from unit_business ub
             where ub.snapshot_ym = (select ym from snap)
             order by ub.biz_no
             limit 1), false) as v
  ),
  dsub as (
    select h.district_id, m.floor_band, sum(m.n)::int as n
    from hit h
    join mv_district_industry_floor m
      on m.district_id = h.district_id
     and m.snapshot_ym = (select ym from snap)
     and m.cat_l_cd = p_cat_l::char(2)
     and (p_cat_m is null or m.cat_m_cd = any(p_cat_m::char(4)[]))
    group by 1, 2
  ),
  rsub as (
    select public.industry_floor_band(ub.floor_no, ub.floor_basement_unknown) as floor_band, count(*)::int as n
    from unit_business ub cross join near
    where ub.snapshot_ym = (select ym from snap)
      and ub.pnu = any(near.pnus)
      and ub.cat_l_cd = p_cat_l::char(2)
      and (p_cat_m is null or ub.cat_m_cd = any(p_cat_m::char(4)[]))
    group by 1
  ),
  dj as (
    select h.area_m2, h.district_id,
           jsonb_build_object(
             'district_id', h.district_id,
             'name', h.district_nm,
             'total', coalesce((select sum(s.n) from dsub s
                                 where s.district_id = h.district_id), 0)::int,
             'bands', (select jsonb_object_agg(b.k, coalesce(s.n, 0))
                       from band b
                       left join dsub s
                         on s.district_id = h.district_id and s.floor_band = b.k)
           ) as j
    from hit h
  )
  select jsonb_build_object(
    'snapshot_ym', (select ym from snap),
    'radius_m', 500,
    -- 물어본 업종을 그대로 돌려준다 — 화면이 늦게 도착한 답(그 사이 다른 업종·칩을 고른 경우)을 버린다.
    'cat_l_cd', p_cat_l,
    'cat_m_cds', p_cat_m,
    -- true 면 숫자 없이 '지하'라고만 적힌 가게가 지하(b)에 들어 있다 — 화면 설명 문구가 바뀐다.
    'basement_unknown_counted', (select v from counted),
    'districts', coalesce((select jsonb_agg(dj.j order by dj.area_m2 asc, dj.district_id)
                            from dj), '[]'::jsonb),
    -- 좌표가 없으면 null — **빈 집계가 아니라 "모른다"** 라서 화면이 그 줄을 안 그린다.
    'radius', case when exists (select 1 from me) then jsonb_build_object(
        'total', coalesce((select sum(s.n) from rsub s), 0)::int,
        'bands', (select jsonb_object_agg(b.k, coalesce(s.n, 0))
                  from band b
                  left join rsub s on s.floor_band = b.k)
      ) else null end
  );
$$;

comment on function list_industry_floors(text, text, text[]) is
  '물결 2-2(2026-10-09b) 고른 대분류(p_cat_m 이 있으면 그 중분류들만)의 층 묶음 분포. districts = 속한 상권마다 '
  '(좁은 상권 먼저) · radius = 반경 500m(좌표가 없으면 null — 모른다). bands 는 열쇠 다섯(b · 1 · 2 · 3+ · na)이 '
  '늘 다 있다(없으면 0). cat_l_cd·cat_m_cds 를 그대로 되돌려 준다(늦게 도착한 답을 화면이 버릴 수 있게). '
  '분기는 형제 list_industry_detail 과 같은 자(1순위 요약표 · 2순위 published). '
  '2026-10-14b(물결 2-2c): 층 묶음은 두 인자 판(숫자 없이 지하라고만 적힌 가게 → b) · basement_unknown_counted = '
  '그 분기가 지하인데 층 모름 칸이 채워진 분기인가(옛 분기 false — 화면 설명 문구 두 벌). '
  'security definer — **나가는 것은 개수뿐이다(상호명 없음).**';

revoke all on function list_industry_floors(text, text, text[]) from public, anon, authenticated;

-- ── 업종 비중 비교 (2026-10-12a · 물결 2-3 · 결정 0036 결정 18 ㉓~㉖) ──────────────────
-- 상권 업종 비중의 견줄 숫자 — 같은 시·도 같은 종류 상권들의 가운데값(대분류만 · 반경 블록은 비교 안 함).
-- 재료는 형제 요약표 mv_district_industry_mix 라 분기는 그 표의 분기(표지 loaded_ym) 그대로다 —
-- post_load.py 가 그 표를 구운 **뒤** 같은 트랜잭션에서 이 표를 굽는다(QUARTER_MVS 다섯째).
-- ⛔ 모집단에서 점포 30곳 미만 상권을 뺀다(having sum(n) >= 30) — 몇 곳뿐인 상권의 비중(1곳이면 100%)이
--    가운데값을 흔든다. 화면도 30곳 미만 상권에는 비교값을 안 적는다(개업·폐업 카드와 같은 30).
-- ⛔ 그 업종이 없는 상권은 비중 0 으로 넣는다 — 상권 × 대분류를 cross join 하고 coalesce(n, 0).
--    빼고 세면 드문 업종(숙박 등)의 가운데값이 부푼다(2026-10-12 실측 서울 골목 숙박 1.8% vs 2.3%).
-- ⛔ 지역 이름을 여기 박지 않는다 — sido_cd(sigungu_code 앞 2자리)만 두고 화면이 '서울'·'대전'을 붙인다.
-- ⓘ 범위 'type' = 같은 종류끼리 · 'all' = 그 시·도 상권 전체(종류가 30곳 미만일 때 함수가 이쪽을 고른다).
-- ⓘ district_type 은 null 대신 '' 를 둔다('all' 줄도 '') — null 이 든 유일 색인은 중복을 못 막는다.
create materialized view if not exists mv_industry_mix_median as
with tot as (
  -- 상권별 총수 — 점포 30곳 이상 상권만 모집단에 든다
  select m.district_id, m.snapshot_ym, sum(m.n)::int as total
  from mv_district_industry_mix m
  group by 1, 2
  having sum(m.n) >= 30
),
pop as (
  select t.district_id, t.snapshot_ym, t.total,
         left(d.sigungu_code, 2) as sido_cd,
         coalesce(d.district_type, '') as district_type
  from tot t
  join district d on d.district_id = t.district_id
),
cat as (
  -- 그 분기에 있는 대분류 전부(이름은 코드마다 하나 — min 으로 고른다)
  select m.snapshot_ym, m.cat_l_cd, min(m.cat_l_nm) as cat_l_nm
  from mv_district_industry_mix m
  group by 1, 2
),
dcat as (
  select m.district_id, m.snapshot_ym, m.cat_l_cd, sum(m.n)::int as n
  from mv_district_industry_mix m
  group by 1, 2, 3
),
share as (
  -- 모집단 상권 × 대분류(cross join) — 없는 업종은 0
  select p.snapshot_ym, p.sido_cd, p.district_type, p.district_id, c.cat_l_cd, c.cat_l_nm,
         coalesce(dc.n, 0)::float8 / p.total as share
  from pop p
  cross join cat c
  left join dcat dc
    on dc.district_id = p.district_id and dc.snapshot_ym = p.snapshot_ym and dc.cat_l_cd = c.cat_l_cd
  where c.snapshot_ym = p.snapshot_ym
)
select s.snapshot_ym, s.sido_cd, 'type'::text as scope, s.district_type,
       count(distinct s.district_id)::int as pop_n,
       s.cat_l_cd, min(s.cat_l_nm) as cat_l_nm,
       round((percentile_cont(0.5) within group (order by s.share) * 100)::numeric, 1)::numeric(5,1) as med_pct
from share s
group by s.snapshot_ym, s.sido_cd, s.district_type, s.cat_l_cd
union all
select s.snapshot_ym, s.sido_cd, 'all'::text, ''::text,
       count(distinct s.district_id)::int,
       s.cat_l_cd, min(s.cat_l_nm),
       round((percentile_cont(0.5) within group (order by s.share) * 100)::numeric, 1)::numeric(5,1)
from share s
group by s.snapshot_ym, s.sido_cd, s.cat_l_cd;

comment on materialized view mv_industry_mix_median is
  '상권 업종 비중(대분류)의 가운데값 — 같은 시·도 같은 종류 상권끼리(scope type) + 그 시·도 상권 전체(scope all) · '
  '분기 하나(2026-10-12a · 물결 2-3). 재료는 mv_district_industry_mix 라 분기는 그 표의 분기(표지 loaded_ym)다 — '
  'post_load.py 가 그 표 뒤에 같은 트랜잭션에서 굽는다. '
  '⛔ 모집단은 점포 30곳 이상 상권만(몇 곳뿐인 상권의 비중이 가운데값을 흔든다 · 화면도 30곳 미만 상권엔 비교값을 안 적는다). '
  '⛔ 그 업종이 없는 상권은 비중 0 으로 넣고 센다(빼면 드문 업종의 가운데값이 부푼다). '
  'pop_n = 그 묶음의 모집단 상권 수(post_load --check 가 all 줄을 30곳 이상 상권 수와 대조한다). '
  'district_type 은 null 대신 빈 글자(all 줄도 빈 글자) — null 이 든 유일 색인은 중복을 못 막는다. '
  '지역 이름은 없다(sido_cd 만 — 화면이 붙인다). '
  '⛔ anon 에게 열지 않는다 — 화면은 list_industry_median 함수로만 읽는다.';

-- `concurrently` 갱신의 전제 조건 — district_type 이 null 이 아니라('') 평범한 유일 색인으로 된다.
create unique index if not exists mv_industry_mix_median_key
  on mv_industry_mix_median (snapshot_ym, sido_cd, scope, district_type, cat_l_cd);

analyze mv_industry_mix_median;

-- ⛔ 새 물질화뷰는 anon 에게 자동으로 열린다(pg_default_acl) — 만든 자리에서 닫는다(아래 목록에도 한 번 더).
revoke all on mv_industry_mix_median from public, anon, authenticated;

-- 속한 상권마다 업종 비중의 가운데값(비교값)을 낸다. 화면은 업종 분포 카드의 **상권 블록**에만 쓴다
-- (반경 블록은 비교 상대가 없어 이 함수가 아예 안 낸다). snap·me·hit 는 형제 list_industry_mix 와 글자 그대로
-- 같다 — 같은 분기·같은 상권을 말하게(시험이 대조한다).
-- ⛔ 이 상권 점포가 min_total(30) 미만이면 pop 은 null · cats 는 [] — 화면은 비교값 대신 사실 한 줄을 적는다.
-- ⛔ 모집단 고르기: 같은 sido_cd·같은 종류 묶음의 pop_n 이 min_pop(30) 이상이면 그 묶음(type), 아니면 같은 sido_cd
--    상권 전체(all) — 이름이 아니라 **수**로 가른다. all 도 30 미만이거나 요약표에 그 묶음이 없으면(낡은 표)
--    그 상권 줄을 아예 안 낸다 — '30곳이 안 돼' 라고 잘못 말하지 않게.
-- ⛔ 지역 이름을 내지 않는다(sido_cd 만) · 판단 낱말을 내지 않는다(숫자만).
create or replace function list_industry_median(p_pnu text)
returns jsonb
language sql
stable
security definer
set search_path = public
as $$
  with lim as (
    select 30 as min_total, 30 as min_pop
  ),
  snap as (
    select coalesce(
             (select max(m.snapshot_ym) from mv_district_industry_mix m),
             (select r.published_ym from snapshot_release r)) as ym
  ),
  me as (
    select p.geom as g, p.geom::geography as gg
    from parcel p
    where p.pnu = p_pnu::char(19) and p.geom is not null
  ),
  hit as (
    select d.district_id, d.district_nm, d.district_type, d.source_nm, d.area_m2
    from district d cross join me
    where st_contains(d.geom, me.g)
  ),
  hd as (
    -- 상권마다 시·도 코드 + 그 분기 총수(형제 list_industry_mix 의 total 과 같은 셈)
    select h.district_id, h.area_m2, h.district_type,
           left(d.sigungu_code, 2) as sido_cd,
           coalesce((select sum(m.n) from mv_district_industry_mix m
                      where m.district_id = h.district_id
                        and m.snapshot_ym = (select ym from snap)), 0)::int as total
    from hit h
    join district d on d.district_id = h.district_id
  ),
  pick as (
    -- 모집단 하나 — 같은 종류(type)가 min_pop 이상이면 그것, 아니면 시·도 전체(all)
    select hd.district_id, g.scope, g.district_type, g.pop_n
    from hd
    cross join lateral (
      select t.scope, t.district_type, t.pop_n
      from mv_industry_mix_median t
      where t.snapshot_ym = (select ym from snap)
        and t.sido_cd = hd.sido_cd
        and t.pop_n >= (select min_pop from lim)
        and ((t.scope = 'type' and t.district_type = coalesce(hd.district_type, ''))
             or t.scope = 'all')
      order by (t.scope = 'type') desc
      limit 1
    ) g
    where hd.total >= (select min_total from lim)
  ),
  dj as (
    select hd.area_m2, hd.district_id,
           jsonb_build_object(
             'district_id', hd.district_id,
             'type', hd.district_type,
             'total', hd.total,
             'pop', case when p.district_id is null then null else jsonb_build_object(
                      'scope', p.scope,
                      'sido_cd', hd.sido_cd,
                      'district_type', nullif(p.district_type, ''),
                      'n', p.pop_n) end,
             'cats', coalesce((select jsonb_agg(
                                        jsonb_build_object('cd', t.cat_l_cd,
                                                           'nm', t.cat_l_nm,
                                                           'med_pct', t.med_pct)
                                        order by t.med_pct desc, t.cat_l_cd)
                                 from mv_industry_mix_median t
                                 where p.district_id is not null
                                   and t.snapshot_ym = (select ym from snap)
                                   and t.sido_cd = hd.sido_cd
                                   and t.scope = p.scope
                                   and t.district_type = p.district_type),
                              '[]'::jsonb)
           ) as j
    from hd
    left join pick p on p.district_id = hd.district_id
    where hd.total < (select min_total from lim) or p.district_id is not null
  )
  select jsonb_build_object(
    'snapshot_ym', (select ym from snap),
    'min_total', (select min_total from lim),
    'min_pop', (select min_pop from lim),
    -- 좁은 상권 먼저(형제 list_industry_mix 와 같은 정렬). 좌표가 없으면 [] — 반경 비교는 없다(radius 칸 없음).
    'districts', coalesce((select jsonb_agg(dj.j order by dj.area_m2 asc, dj.district_id)
                            from dj), '[]'::jsonb)
  );
$$;

comment on function list_industry_median(text) is
  '물결 2-3(2026-10-12a) 속한 상권마다 업종 비중(대분류) 가운데값 — 비교값. districts = 상권마다 total · pop · cats '
  '(좁은 상권 먼저 · 좌표가 없으면 []). pop = 고른 모집단(scope type = 같은 시·도 같은 종류 · all = 그 시·도 상권 전체 — '
  '종류 묶음이 min_pop 미만일 때) · 상권 점포가 min_total 미만이면 pop null · cats []. 둘 다 30(점포 30곳 이상 상권만 '
  '모집단에 든다). 분기는 형제 list_industry_mix 와 같은 자(1순위 업종 요약표 · 2순위 published). 지역 이름은 없다(sido_cd 만). '
  'security definer — **나가는 것은 백분율 가운데값과 개수뿐이다(상호명 없음).**';

revoke all on function list_industry_median(text) from public, anon, authenticated;

-- ── 업종 비중 비교 · 중분류 (2026-10-13a · 물결 2-3b · 결정 0036 결정 18 ㉗~㉚) ─────────────
-- 고른 대분류 안의 중분류 비중에 견줄 숫자 — 같은 시·도 같은 종류 상권들의 가운데값(반경 블록은 비교 안 함).
-- 재료는 형제 요약표 mv_district_industry_mix 라 분기는 그 표의 분기(표지 loaded_ym) 그대로다 —
-- post_load.py 가 그 표를 구운 **뒤** 같은 트랜잭션에서 이 표를 굽는다(QUARTER_MVS 여섯째).
-- ⛔ 몫 = 그 상권의 중분류 n ÷ 그 상권의 **그 대분류** n(👤 ㉘ — 화면의 중분류 막대와 같은 분모). 상권 전체 점포가 아니다.
-- ⛔ 모집단에서 그 대분류 가게가 30곳 미만인 상권을 뺀다(having sum(n) >= 30 — (상권, 분기, 대분류)마다 · 👤 ㉙).
--    몇 곳뿐인 상권의 몫(1곳이면 100%)이 가운데값을 흔든다. 화면도 그 대분류 30곳 미만 상권엔 비교값을 안 적는다.
-- ⛔ 그 중분류가 없는 상권은 몫 0 으로 넣는다 — (상권, 대분류) × 그 분기 그 대분류의 중분류를 cross join 하고 coalesce(n, 0).
--    빼고 세면 드문 중분류의 가운데값이 부푼다(2-3 과 같은 병).
-- ⛔ 지역 이름을 여기 박지 않는다 — sido_cd(sigungu_code 앞 2자리)만 두고 화면이 '서울'·'대전'을 붙인다.
-- ⓘ 범위 'type' = 같은 종류끼리 · 'all' = 그 시·도 상권 전체(종류가 30곳 미만일 때 함수가 이쪽을 고른다).
-- ⓘ district_type 은 null 대신 '' 를 둔다('all' 줄도 '') — null 이 든 유일 색인은 중복을 못 막는다.
-- ⓘ 대분류·중분류 코드의 빈 값은 운영 0(2026-10-13 실측 0/62,457) — 이음은 형제와 같은 = 라 빈 대분류는 모집단에서 떨어진다.
-- ⛔ 빈 중분류는 중분류 목록(cat)에서 뺀다(cat_m_cd is not null) — 안 빼면 cd 가 null 인 몫 0.0 줄이 생기고 함수 cats 에
--    cd null 이 실린다. 분모(cat_total)에는 그대로 든다 — 빈 중분류 가게도 그 대분류 가게라 화면 막대 분모와 같게.
--    post_load --check 의 다시 세기가 같은 규칙으로 센다.
create materialized view if not exists mv_industry_mix_median_m as
with tot as (
  -- (상권, 분기, 대분류)마다 그 대분류 가게 수 — 그 대분류 가게 30곳 이상 상권만 모집단에 든다
  select m.district_id, m.snapshot_ym, m.cat_l_cd, sum(m.n)::int as cat_total
  from mv_district_industry_mix m
  group by 1, 2, 3
  having sum(m.n) >= 30
),
pop as (
  select t.district_id, t.snapshot_ym, t.cat_l_cd, t.cat_total,
         left(d.sigungu_code, 2) as sido_cd,
         coalesce(d.district_type, '') as district_type
  from tot t
  join district d on d.district_id = t.district_id
),
cat as (
  -- 그 분기 그 대분류에 있는 중분류 전부(이름은 코드마다 하나 — min 으로 고른다)
  select m.snapshot_ym, m.cat_l_cd, m.cat_m_cd, min(m.cat_m_nm) as cat_m_nm
  from mv_district_industry_mix m
  where m.cat_m_cd is not null
  group by 1, 2, 3
),
dcat as (
  select m.district_id, m.snapshot_ym, m.cat_l_cd, m.cat_m_cd, sum(m.n)::int as n
  from mv_district_industry_mix m
  group by 1, 2, 3, 4
),
share as (
  -- 모집단 (상권, 대분류) × 그 대분류의 중분류(cross join) — 없는 중분류는 0 · 분모는 그 상권의 그 대분류 가게 수
  select p.snapshot_ym, p.sido_cd, p.district_type, p.district_id, p.cat_l_cd, c.cat_m_cd, c.cat_m_nm,
         coalesce(dc.n, 0)::float8 / p.cat_total as share
  from pop p
  cross join cat c
  left join dcat dc
    on dc.district_id = p.district_id and dc.snapshot_ym = p.snapshot_ym
   and dc.cat_l_cd = c.cat_l_cd and dc.cat_m_cd = c.cat_m_cd
  where c.snapshot_ym = p.snapshot_ym and c.cat_l_cd = p.cat_l_cd
)
select s.snapshot_ym, s.sido_cd, 'type'::text as scope, s.district_type, s.cat_l_cd,
       count(distinct s.district_id)::int as pop_n,
       s.cat_m_cd, min(s.cat_m_nm) as cat_m_nm,
       round((percentile_cont(0.5) within group (order by s.share) * 100)::numeric, 1)::numeric(5,1) as med_pct
from share s
group by s.snapshot_ym, s.sido_cd, s.district_type, s.cat_l_cd, s.cat_m_cd
union all
select s.snapshot_ym, s.sido_cd, 'all'::text, ''::text, s.cat_l_cd,
       count(distinct s.district_id)::int,
       s.cat_m_cd, min(s.cat_m_nm),
       round((percentile_cont(0.5) within group (order by s.share) * 100)::numeric, 1)::numeric(5,1)
from share s
group by s.snapshot_ym, s.sido_cd, s.cat_l_cd, s.cat_m_cd;

comment on materialized view mv_industry_mix_median_m is
  '상권 업종 비중(고른 대분류 안의 중분류 몫)의 가운데값 — 같은 시·도 같은 종류 상권끼리(scope type) + 그 시·도 상권 전체(scope all) · '
  '분기 하나(2026-10-13a · 물결 2-3b). 재료는 mv_district_industry_mix 라 분기는 그 표의 분기(표지 loaded_ym)다 — '
  'post_load.py 가 그 표 뒤에 같은 트랜잭션에서 굽는다. '
  '몫 = 그 상권의 중분류 가게 수 ÷ 그 상권의 그 대분류 가게 수(화면의 중분류 막대와 같은 분모 — 상권 전체 점포가 아니다). '
  '⛔ 모집단은 그 대분류 가게가 30곳 이상인 상권만(몇 곳뿐인 상권의 몫이 가운데값을 흔든다 · 화면도 그 대분류 30곳 미만 상권엔 비교값을 안 적는다). '
  '⛔ 그 중분류가 없는 상권은 몫 0 으로 넣고 센다(그 분기 그 대분류의 중분류 전부 — 빼면 드문 중분류의 가운데값이 부푼다). '
  'pop_n = 그 묶음·그 대분류의 모집단 상권 수(post_load --check 가 all 줄을 그 대분류 30곳 이상 상권 수와 대조하고 값을 다시 센다). '
  'district_type 은 null 대신 빈 글자(all 줄도 빈 글자) — null 이 든 유일 색인은 중복을 못 막는다. '
  '대분류·중분류 코드의 빈 값은 운영 0(2026-10-13 실측) · 빈 중분류는 중분류 줄로 내지 않는다(분모인 그 대분류 가게 수에는 든다). '
  '지역 이름은 없다(sido_cd 만 — 화면이 붙인다). '
  '⛔ anon 에게 열지 않는다 — 화면은 list_industry_median_m 함수로만 읽는다.';

-- `concurrently` 갱신의 전제 조건 — district_type 이 null 이 아니라('') 평범한 유일 색인으로 된다.
create unique index if not exists mv_industry_mix_median_m_key
  on mv_industry_mix_median_m (snapshot_ym, sido_cd, scope, district_type, cat_l_cd, cat_m_cd);

analyze mv_industry_mix_median_m;

-- ⛔ 새 물질화뷰는 anon 에게 자동으로 열린다(pg_default_acl) — 만든 자리에서 닫는다(아래 목록에도 한 번 더).
revoke all on mv_industry_mix_median_m from public, anon, authenticated;

-- 고른 대분류 안 중분류 몫의 가운데값(비교값)을 속한 상권마다 낸다. 화면은 대분류를 고른 뒤의 상세 블록 중
-- **상권 블록**에만 쓴다(반경 블록은 비교 상대가 없어 이 함수가 아예 안 낸다). snap·me·hit 는 형제
-- list_industry_median 과 글자 그대로 같다 — 같은 분기·같은 상권을 말하게(시험이 대조한다).
-- ⛔ total = 이 상권의 **그 대분류** 가게 수(형제 list_industry_detail 의 상권 total 과 같은 셈) — 0 이면 그 상권 줄이
--    없다(화면 상세 블록이 이미 '이 안에 … 가게가 없습니다'). min_total(30) 미만이면 pop 은 null · cats 는 [].
-- ⛔ 모집단 고르기: 같은 sido_cd·같은 종류 묶음의 그 대분류 pop_n 이 min_pop(30) 이상이면 그 묶음(type), 아니면 같은
--    sido_cd 상권 전체(all) — 이름이 아니라 **수**로 가른다. all 도 30 미만이거나 요약표에 그 묶음이 없으면
--    그 상권 줄을 아예 안 낸다 — '30곳이 안 돼' 라고 잘못 말하지 않게.
-- ⛔ `p_cat_l::char(2)` 캐스트를 지우지 말 것 — 칸이 char(2) 라 text 로 견주면 컬럼 쪽이 캐스트돼 색인이 죽는다.
-- ⛔ 지역 이름을 내지 않는다(sido_cd 만) · 판단 낱말을 내지 않는다(숫자만).
create or replace function list_industry_median_m(p_pnu text, p_cat_l text)
returns jsonb
language sql
stable
security definer
set search_path = public
as $$
  with lim as (
    select 30 as min_total, 30 as min_pop
  ),
  snap as (
    select coalesce(
             (select max(m.snapshot_ym) from mv_district_industry_mix m),
             (select r.published_ym from snapshot_release r)) as ym
  ),
  me as (
    select p.geom as g, p.geom::geography as gg
    from parcel p
    where p.pnu = p_pnu::char(19) and p.geom is not null
  ),
  hit as (
    select d.district_id, d.district_nm, d.district_type, d.source_nm, d.area_m2
    from district d cross join me
    where st_contains(d.geom, me.g)
  ),
  hd as (
    -- 상권마다 시·도 코드 + 그 분기 그 대분류 가게 수(형제 list_industry_detail 의 상권 total 과 같은 셈)
    select h.district_id, h.area_m2, h.district_type,
           left(d.sigungu_code, 2) as sido_cd,
           coalesce((select sum(m.n) from mv_district_industry_mix m
                      where m.district_id = h.district_id
                        and m.snapshot_ym = (select ym from snap)
                        and m.cat_l_cd = p_cat_l::char(2)), 0)::int as total
    from hit h
    join district d on d.district_id = h.district_id
  ),
  pick as (
    -- 모집단 하나 — 같은 종류(type)의 그 대분류 모집단이 min_pop 이상이면 그것, 아니면 시·도 전체(all)
    select hd.district_id, g.scope, g.district_type, g.pop_n
    from hd
    cross join lateral (
      select t.scope, t.district_type, t.pop_n
      from mv_industry_mix_median_m t
      where t.snapshot_ym = (select ym from snap)
        and t.sido_cd = hd.sido_cd
        and t.cat_l_cd = p_cat_l::char(2)
        and t.pop_n >= (select min_pop from lim)
        and ((t.scope = 'type' and t.district_type = coalesce(hd.district_type, ''))
             or t.scope = 'all')
      order by (t.scope = 'type') desc
      limit 1
    ) g
    where hd.total >= (select min_total from lim)
  ),
  dj as (
    select hd.area_m2, hd.district_id,
           jsonb_build_object(
             'district_id', hd.district_id,
             'type', hd.district_type,
             'total', hd.total,
             'pop', case when p.district_id is null then null else jsonb_build_object(
                      'scope', p.scope,
                      'sido_cd', hd.sido_cd,
                      'district_type', nullif(p.district_type, ''),
                      'n', p.pop_n) end,
             'cats', coalesce((select jsonb_agg(
                                        jsonb_build_object('cd', t.cat_m_cd,
                                                           'nm', t.cat_m_nm,
                                                           'med_pct', t.med_pct)
                                        order by t.med_pct desc, t.cat_m_cd)
                                 from mv_industry_mix_median_m t
                                 where p.district_id is not null
                                   and t.snapshot_ym = (select ym from snap)
                                   and t.sido_cd = hd.sido_cd
                                   and t.scope = p.scope
                                   and t.district_type = p.district_type
                                   and t.cat_l_cd = p_cat_l::char(2)),
                              '[]'::jsonb)
           ) as j
    from hd
    left join pick p on p.district_id = hd.district_id
    where (hd.total > 0 and hd.total < (select min_total from lim)) or p.district_id is not null
  )
  select jsonb_build_object(
    'snapshot_ym', (select ym from snap),
    -- 물어본 대분류를 그대로 돌려준다 — 화면이 늦게 도착한 답(그 사이 다른 대분류를 고른 경우)을 버린다.
    'cat_l_cd', p_cat_l,
    'min_total', (select min_total from lim),
    'min_pop', (select min_pop from lim),
    -- 좁은 상권 먼저(형제 list_industry_median 과 같은 정렬). 좌표가 없으면 [] — 반경 비교는 없다(radius 칸 없음).
    'districts', coalesce((select jsonb_agg(dj.j order by dj.area_m2 asc, dj.district_id)
                            from dj), '[]'::jsonb)
  );
$$;

comment on function list_industry_median_m(text, text) is
  '물결 2-3b(2026-10-13a) 속한 상권마다 고른 대분류 안 중분류 몫의 가운데값 — 비교값. districts = 상권마다 total(그 상권의 '
  '그 대분류 가게 수) · pop · cats(좁은 상권 먼저 · 좌표가 없으면 [] · 그 대분류 가게가 0 인 상권은 줄 없음). pop = 고른 모집단'
  '(scope type = 같은 시·도 같은 종류 · all = 그 시·도 상권 전체 — 종류 묶음이 min_pop 미만일 때) · total 이 min_total 미만이면 '
  'pop null · cats []. 둘 다 30(그 대분류 가게 30곳 이상 상권만 모집단에 든다). cat_l_cd 를 그대로 되돌려 준다(늦게 도착한 답을 '
  '화면이 버릴 수 있게). 분기는 형제 list_industry_median 과 같은 자(1순위 업종 요약표 · 2순위 published). 지역 이름은 없다'
  '(sido_cd 만). security definer — **나가는 것은 백분율 가운데값과 개수뿐이다(상호명 없음).**';

revoke all on function list_industry_median_m(text, text) from public, anon, authenticated;


-- ── ⛔ 요약표는 공개키에게 열지 않는다 (2026-08-13f) ─────────────────────────
-- Supabase 는 스키마 public 에 기본 권한을 걸어 두어 **새로 만드는 표·물질화뷰마다
-- anon 에게 전체 권한을 자동으로 준다.** 2026-08-08 의 `revoke ... on all tables` 는
-- 그 시점에 있던 것만 닫는 일회성 명령이라, 오늘 만든 이 둘이 그 사이로 열렸다.
-- 실측(적대검증): `GET /rest/v1/mv_search_parcel?limit=3` 이 200 + 188,442행 카운트까지
-- 가능했다 — 검색 상한 게이트를 REST 페이지네이션으로 통째로 건너뛸 수 있었다.
-- ⚠️ 물질화뷰는 `enable row level security` 도 못 걸어(테이블 전용) 이중 방어가 없다.
revoke all on mv_search_parcel from public, anon, authenticated;
revoke all on mv_open_sigungu  from public, anon, authenticated;
revoke all on mv_sigungu_tx_stats from public, anon, authenticated;
-- 실거래의 바른 층(2026-12-31b · 결정 0050). 새 표 블록에도 같은 줄이 있다(이 묶음이 "닫힌 요약표 전부"의 목록).
revoke all on mv_tx_floor_fix from public, anon, authenticated;
-- 각주 집계를 미리 계산해 둔 표(2026-08-22d). 값은 집계 4개뿐이라 새어도 큰일은
-- 아니지만, "새 요약표는 닫는다"에 예외를 만들면 다음번엔 위험한 표가 같은 논리로 열린다.
-- 화면은 v_coverage_stats 뷰로만 읽는다.
revoke all on mv_coverage_stats from public, anon, authenticated;
-- 상호명은 안 나가더라도 이 표가 열리면 **전국 상권의 업종 구성이 통째로** 긁힌다(2026-08-22c).
revoke all on mv_district_industry_mix from public, anon, authenticated;
-- 그 층 묶음 판(2026-10-09b · 물결 2-2). 새 표 블록에도 같은 줄이 있다(이 묶음이 "닫힌 요약표 전부"의 목록).
revoke all on mv_district_industry_floor from public, anon, authenticated;
-- 업종 비중 가운데값(2026-10-12a · 물결 2-3). 새 표 블록에도 같은 줄이 있다(이 묶음이 "닫힌 요약표 전부"의 목록).
revoke all on mv_industry_mix_median from public, anon, authenticated;
-- 업종 비중 중분류 가운데값(2026-10-13a · 물결 2-3b). 새 표 블록에도 같은 줄이 있다(이 묶음이 "닫힌 요약표 전부"의 목록).
revoke all on mv_industry_mix_median_m from public, anon, authenticated;
-- 구×연도 단가 요약(2026-09-09a). 이 표는 아래 기본권한 회수보다 **먼저** 만들어지므로,
-- 새 환경에서 이 줄이 없으면 anon 이 그대로 읽을 수 있다 — 화면은 함수로만 읽는다.
revoke all on mv_sigungu_tx_yearly from public, anon, authenticated;
-- 필지별 가게 이름 요약표(2026-09-09c · 결정 0028). 새 표 블록에도 같은 회수 문장이 있지만
-- 여기에 한 번 더 적는다 — 이 묶음이 "닫힌 요약표 전부"의 목록이라, 빠지면 다음 사람이
-- 훑을 때 열린 표로 읽힌다(중복 revoke 는 무해하다). ⛔ 이 표가 열리면 **구 전체의 상호가
-- REST 로 통째** 나간다 — 화면은 search_stores 함수로만 읽는다.
revoke all on mv_parcel_store_names from public, anon, authenticated;

-- 그리고 **앞으로 만들 것도 자동으로 안 열리게** 기본값 자체를 바꾼다.
-- 이게 없으면 다음에 표를 하나 더 만들 때 같은 일이 또 난다(사람 기억에 의존하게 된다).
alter default privileges in schema public revoke all on tables from anon, authenticated;
alter default privileges in schema public revoke all on sequences from anon, authenticated;
-- ⚠️ **함수도 반드시 포함해야 한다.** 2026-08-13f 는 표·시퀀스만 닫아 반쪽이었고,
--    라이브를 다시 보니 `pg_default_acl`(객체종류 f)이 여전히 anon 에게 EXECUTE 를
--    자동으로 주고 있었다 — 새 함수를 만들 때마다 사람이 revoke 를 기억해야 하는 상태.
--    실제로 트리거용 `unit_business_append_only` 가 그렇게 열려 있었다(2026-08-13g).
alter default privileges in schema public revoke all on functions from anon, authenticated;
-- ⛔ **위 줄은 PUBLIC 을 한 번도 못 막았다** (2026-09-01 라이브 실측). PostgreSQL 내장
--    기본값이 새 함수에 **PUBLIC 에게 EXECUTE** 를 준다(공식 문서 §5.8 표 5.2). `anon`·
--    `authenticated` 는 그 기본값에 **애초에 없어서** 회수해도 PUBLIC 이 그대로 남는다.
--    ⛔ **`pg_default_acl` 의 public 스키마 항목을 오독하지 말 것** (2026-09-01 2차 검증에서
--      정정). 그 항목이 `{postgres=X, service_role=X}` 로 보이고 PUBLIC 이 없는데, 예전
--      주석은 이것을 "Supabase 부트스트랩이 PUBLIC 을 막아 둔 것"이라 읽었다 — **둘 다 틀렸다.**
--        ① 스키마별 항목에 PUBLIC 이 없는 것은 **아무 뜻이 없다.** 스키마별 기본권한은
--           전역 기본값에 **더하기만** 하고 빼지 못하므로, 항목에 안 적혀도 PUBLIC 은 온다.
--        ② 거기서 anon·authenticated 가 빠져 있는 것은 **바로 위 우리 줄이 한 일**이지
--           Supabase 가 한 일이 아니다.
--    ⇒ 실제 차단은 **파일 맨 앞의 전역 한 줄**이 한다(첫 `create function` 앞 — 거기 있어야
--      그 아래 모든 함수에 걸린다). 마이그레이션 2026-09-01b.

-- 트리거가 부르는 함수는 사람이 직접 부를 일이 없다. 노출면은 "화면이 쓰는 것"만 남긴다.
revoke all on function unit_business_append_only() from public, anon, authenticated;

-- ── 생성 컬럼이 부르는 헬퍼는 **쓰는 롤**에게 EXECUTE 가 필요하다 (2026-09-01 독립 검토) ──
--
-- ⛔ **여기 빠지면 적재가 죽는다 — 그런데 지금 라이브에서는 안 죽는다.** 그 차이가 함정이다.
--    `parcel`·`building` 의 검색 키 컬럼이 `generated always as (search_key(...)) stored` 라,
--    PostgreSQL 은 **INSERT/UPDATE 하는 그 순간 그 롤로** 이 함수들을 부른다. 적재기는
--    service_role 로 쓴다(scripts/collectors/*.py 가 SANGGA_SUPABASE_SERVICE_KEY 사용).
-- ⚠️ 지금까지 정본에는 이 세 함수에 대한 grant 가 **한 줄도 없었다.** 라이브가 도는 이유는
--    우리 파일이 아니라 **Supabase 부트스트랩의 스키마별 기본권한**(`pg_default_acl` 실측:
--    `postgres | public | f → postgres=X | service_role=X`)이다. 즉 **물려받은 것이지 우리가
--    말한 것이 아니었다.** 맨 Postgres 로 이 파일만 돌려 창고를 세우면 적재가
--    `permission denied for function search_key` 로 죽는다.
-- ⓘ 라이브에 적용해도 변화 0이다(이미 그 권한을 갖고 있다) — 정본이 **스스로 완결되게**
--    하는 것이 목적이다.
-- ⛔ anon 에게는 주지 않는다. 화면은 이 함수들을 직접 부르지 않고, 저장된 컬럼 값만 읽는다.
grant execute on function search_key(text)                          to service_role;
grant execute on function building_display_nm(text, text)           to service_role;
grant execute on function parcel_jibun_addr(text, text, text, text) to service_role;


-- 상한 함수는 내부용이다. 화면은 search_scope() 가 돌려주는 판정만 쓴다.
-- (search_scope() 자체의 revoke·grant 는 그 함수를 만드는 자리에 한 벌만 둔다 —
--  같은 grant 를 두 곳에 적어 두면 한쪽 서명이 낡아도 다른 쪽이 가려 준다.)
revoke all on function search_scope_limit() from public, anon, authenticated;

-- =====================================================================
-- 공개 접근 정책 — RLS + 최소 권한 (2026-08-08 추가)
-- =====================================================================
-- ⚠️ 이 절이 없으면 이 파일로 만든 DB는 무방비다. 2026-08-08에 일회용 Supabase
--    Postgres 컨테이너로 실증했다 — 이 절 이전의 schema.sql만 적용한 DB에서
--    공개키 롤(anon)이 원본 표를 읽고, INSERT하고, building_floor를 통째로
--    DELETE하는 데까지 성공했다.
--
-- 왜 여기 없었나: Supabase 공식 문서상 SQL Editor로 만든 표는 RLS가 자동으로
--    켜지지 않는다("If you create one in raw SQL or with the SQL Editor,
--    remember to enable RLS yourself"). 라이브 DB는 누군가 손으로 켜 둔 상태였고
--    그 사실이 코드 어디에도 없었다 = 재현 불가능한 보안.
--
-- 설계 선택: 뷰를 security_invoker=true로 바꿔 원본 표에 읽기 정책을 다는 길도
--    있으나, 그러면 unit_business(상호명)·transaction(실거래)이 anon에게 통째로
--    열린다. 상호명 노출은 CLAUDE.md에서 변호사 검토 대상이므로 노출면을 최소로
--    유지한다 — 원본 표는 닫고, 화면이 읽는 뷰 하나만 연다.

alter table bjd_code         enable row level security;
alter table parcel           enable row level security;
alter table building         enable row level security;
alter table building_floor   enable row level security;
alter table unit             enable row level security;
alter table unit_business    enable row level security;
alter table transaction      enable row level security;
alter table district         enable row level security;
-- 내부용 매핑표. 화면은 이 표를 직접 읽지 않는다(함수를 거친다).
-- ⛔ Supabase 는 **새로 생기는 표를 anon 에 자동으로 연다**(pg_default_acl) — 아래
--    `revoke ... on all tables` 는 이 파일을 돌리는 그 순간의 표만 닫는 일회성 명령이다.
--    그래서 마이그레이션(2026-08-14c)에서는 만든 자리에서 따로 한 번 더 닫는다.
alter table district_rone_map enable row level security;
alter table rent_stat        enable row level security;
alter table collect_progress enable row level security;
alter table api_quota_log    enable row level security;

-- 정책은 일부러 하나도 만들지 않는다. RLS 켬 + 정책 0개 = 공개 롤에게 원본 표는
-- 완전히 안 보인다. 수집·적재 스크립트는 service_role 키를 쓰고, service_role은
-- RLS를 우회하므로 영향이 없다(2026-08-08 컨테이너 실측: 읽기·쓰기 정상).

-- 이중 잠금 — Supabase는 public 스키마 표에 anon/authenticated 권한을 기본으로
-- 준다. RLS만으로도 막히지만, 나중에 정책 하나를 잘못 달면 그 순간 열린다.
-- 권한 자체를 회수해 두면 실수 하나로는 안 뚫린다.
-- (PostGIS 시스템 객체 관련 WARNING 몇 줄이 나오는 것은 정상 — 아래 주석 참조)
revoke all on all tables in schema public from anon, authenticated;

-- 화면이 실제로 읽는 뷰 하나만 연다(src/lib/appConstants.ts의 FLOOR_STACK_VIEW).
-- authenticated에도 주는 이유: 지금은 로그인이 없지만 나중에 붙였을 때 화면이
-- 조용히 빈 목록으로 바뀌는 사고를 막는다. 둘 다 읽기 전용이다.
grant select on v_floor_stack to anon, authenticated;
-- 각주 숫자용 집계 뷰(집계값 4개뿐 — 상호명·좌표 없음).
-- ⛔ **먼저 회수하고 준다.** 라이브 실측(2026-08-22)에서 이 뷰만 anon·authenticated 에게
--    INSERT·UPDATE·DELETE·TRUNCATE·REFERENCES·TRIGGER 까지 열려 있었다(v_floor_stack 은
--    SELECT 하나뿐 — 둘이 어긋나 있었다). 출처는 Supabase 기본 권한(pg_default_acl) 이고,
--    `grant select` 는 **더하기라** 그걸 못 걷어낸다.
-- ℹ️ **이 파일로 만드는 새 환경에서는 위 `revoke all on all tables` 스윕이 두 뷰를 모두
--    덮으므로 원래도 SELECT 만이다.** 어긋난 것은 라이브뿐이었다 — 그 스윕은 *돌린 그 시점의*
--    객체만 닫는 일회성 명령이라, 그 뒤에 만들어진(또는 대시보드로 다시 만들어진) 뷰에는
--    안 걸린다. 그래서 정본에도 짝을 남겨 **어느 경로로 만들어져도 같은 상태**가 되게 한다.
--    (같은 이유로 v_floor_stack 은 건드리지 않는다 — 라이브·새 환경 둘 다 이미 SELECT 만이다.)
-- ⚠️ 뷰 아래가 물질화뷰라 실제 쓰기는 어차피 실패한다 — 그래도 선언은 최소 권한이어야
--    한다. 나중에 속이 쓰기 가능한 것으로 바뀌면 그 순간 경보 없이 진짜로 열린다.
revoke all on v_coverage_stats from public, anon, authenticated;
grant select on v_coverage_stats to anon, authenticated;

-- 검색 함수의 public 원본은 닫는다 — 열리는 것은 api.search_buildings 뿐(2026-09-05a)
revoke all on function search_buildings(text, int, text) from public;
revoke all on function search_buildings(text, int, text) from public, anon, authenticated;

-- 뷰가 RLS를 우회하는 것이 사고가 아니라 선택임을 코드에 남긴다(기본값이지만 명시).
alter view v_floor_stack           set (security_invoker = false);
alter view v_building_floor_stack  set (security_invoker = false);
alter view v_unit_current          set (security_invoker = false);
alter view v_coverage_stats        set (security_invoker = false);

-- ⚠️ 위 revoke는 **표만** 다룬다 — 함수(RPC)는 별개다.
--    Postgres는 새로 만든 함수에 EXECUTE를 PUBLIC에게 기본으로 준다. 즉 우리가 public
--    스키마에 함수를 하나 만들면 그 순간 anon이 REST `/rpc/<이름>`으로 부를 수 있다.
--    **새 함수를 만들 때는 노출 여부를 의식적으로 정할 것**(화면이 쓸 함수면 그대로 두고,
--    아니면 `revoke execute on function ... from anon, authenticated`).
--    지금 우리가 만든 함수는 0개다(노출된 256개는 전부 PostGIS·pg_trgm 것).

-- ⚠️ 남은 구멍 — PostGIS 시스템 표 (우리 권한으로는 못 막는다, 2026-08-08 실측)
--    spatial_ref_sys / geometry_columns / geography_columns는 소유자가
--    supabase_admin이라 postgres 롤의 revoke가 WARNING만 내고 실패한다
--    (postgres는 슈퍼유저가 아니고 set role supabase_admin도 거부된다).
--    라이브 실측: anon이 spatial_ref_sys에 INSERT 권한(HTTP 409 중복키로 확인)과
--    DELETE 권한(HTTP 204로 확인)을 가진다. parcel.geom은 12,274행 전부 채워져
--    있어 PostGIS를 실사용 중이므로 좌표계표가 지워지면 좌표 변환이 깨진다.
--    원인: PostGIS가 extensions가 아니라 public 스키마에 설치돼 REST에 노출됨.
--    (Supabase 공식 권장 = extensions 스키마 설치)
--    해결 후보 — 공개 배포 전 결정 필요:
--      (A) 공개용 뷰만 별도 스키마(api)에 두고 PostgREST 노출 스키마를 그쪽으로
--          변경 → public 자체가 REST에서 사라진다. 단 service_role로 public 표에
--          REST 쓰기를 하는 수집·적재기의 경로를 함께 조정해야 한다.
--      (B) Supabase 지원팀에 권한 회수 요청.
--    ✅ 2026-08-22e 에서 (A)를 채택해 아래 "API 스키마" 절로 구현했다.


-- =====================================================================
-- API 스키마 — PostgREST 가 보는 곳을 public 밖으로 옮긴다 (2026-08-22e 추가)
-- =====================================================================
-- 위 "남은 구멍"의 해결이다. PostGIS 가 public 에 설치돼 `spatial_ref_sys` 같은
-- 시스템 표가 REST 로 노출되는데 소유자가 supabase_admin 이라 **우리 권한으로는 회수가
-- 안 된다.** 그래서 회수 대신 **이사**한다 — PostgREST 가 보는 스키마 목록에서 public 을
-- 빼면 public 안의 모든 것이 REST 에서 사라진다.
--
-- 2026-08-08 이 "미검증"으로 미뤄 둔 전제 2개는 2026-08-22 도커 실측으로 둘 다 통과했다:
--   (전제1) 노출 목록에서 public 제거 가능 → ✅ 되고, public 접근은 PGRST106/406 으로 막힌다.
--   (전제2) pass-through 뷰로 업서트 가능 → ✅ PK 자동 감지가 뷰를 관통한다(단일·복합 PK 모두).
--           ⇒ 수집·적재기는 코드 변경 0(REST 경로도 표 이름도 그대로).
-- 상세·적용 순서·드리프트 복구 SQL 은 supabase/migrations/2026-08-22e_api_schema.sql 헤더.
--
-- ⚠️ 노출 목록의 **순서가 `api, public`** 이라야 한다. profile 헤더를 안 보내는 클라이언트
--    (파이썬 수집기)는 "첫 스키마"를 타기 때문이다. 화면(supabase-js)은 기본으로
--    `accept-profile: public` 을 보내므로 `db: { schema: 'api' }` 가 필수다.

create schema if not exists api;

-- 스키마를 여는 것과 그 안을 읽는 것은 별개다. usage 가 없으면 PostgREST 가 못 연다.
grant usage on schema api to anon, authenticated, service_role;

-- ⛔ **`public` 쪽에는 이 줄이 없었다** (문서화된 백로그 — 2026-09-01 감사에서 정리).
--    라이브는 Supabase 가 깔아 준 상태라 멀쩡하지만(`nspacl` 에 anon=U 실측), 그건 물려받은
--    것이지 정본이 말한 것이 아니다. **정본만으로 새 창고를 세우면** anon 이 public 스키마를
--    못 열어, 그 안을 읽는 정의자 함수들이 다른 이유로 죽는다.
--    ⓘ 실행 권한(위 기본권한 블록)과는 별개 축이다 — usage 는 "방문을 여는 것", execute 는
--      "그 안의 물건을 쓰는 것". 하나만 있어도 안 된다.
grant usage on schema public to anon, authenticated, service_role;

-- ⛔ 기본값부터 닫는다 — Supabase 는 새 객체마다 anon 에 권한을 자동으로 준다
--    (pg_default_acl). public 에서 2026-08-13f·13g 가 겪은 함정을 새 스키마에서
--    반복하지 않는다. ⚠️ 이 문장은 **실행한 롤이 만드는 것**에만 걸리므로, 아래에서
--    객체마다 revoke 를 한 번 더 명시한다(최종 방어선은 post_load.py --check).
alter default privileges in schema api revoke all on tables from anon, authenticated;
alter default privileges in schema api revoke all on sequences from anon, authenticated;
alter default privileges in schema api revoke all on functions from anon, authenticated;
-- ⛔ **위 세 줄만으로는 함수가 안 막힌다** (2026-09-01 라이브 실측으로 발견).
--    PostgreSQL 의 내장 기본값은 새 함수에 **PUBLIC 에게 EXECUTE** 를 준다(공식 문서
--    §5.8 표 5.2). 그런데 그 기본값에 `anon`·`authenticated` 는 애초에 없어서, 위 줄은
--    **없는 것을 회수하는 셈**이라 아무 일도 하지 않는다 — 실제로 라이브 `pg_default_acl`
--    에 `api` 항목이 **0건**이었다(어느 롤에도 없음). 즉 이 스키마는 그동안 내장 기본값
--    (= PUBLIC 에 열림) 위에 서 있었다. 지금 함수 17개가 안전한 것은 전부 만든 자리에서
--    명시 회수를 해 왔기 때문이지 이 기본 규칙 덕이 아니다.
--    ⓘ 대조로 `public` 스키마는 항목이 있고 PUBLIC 이 빠져 있다 — Supabase 부트스트랩이
--      걸어 둔 것이라 **우리가 건 규칙이 아니다.** 아래 두 줄로 우리 뜻을 명시한다.
--    ⚠️ 여전히 "실행한 롤이 만드는 것"에만 걸린다 — 만든 자리 revoke 관습은 그대로 둔다.
--    마이그레이션 2026-09-01b.
-- ⛔ **여기에 `in schema api … from public` 을 적지 말 것 — 아무 일도 안 한다.**
--    공식 문서가 우리가 쓰던 바로 그 문장을 '효과 없음' 예시로 든다:
--      "Per-schema REVOKE is only useful to reverse the effects of a previous per-schema
--       GRANT." / "This command has no effect, unless it is undoing a matching GRANT:
--       ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;"
--    스키마별 기본권한은 전역 기본값에 **더하기만** 할 뿐 빼지 못한다.
--    ⇒ 진짜 차단은 **전역 한 줄**이고, 이 파일 위쪽(public 기본권한 블록 끝)에 있다.
--    (이 자리에 스키마별 형태를 한 번 넣었다가 라이브에서 무효임이 드러나 지웠다 — 2026-09-01b.)

-- ── 화면이 읽는 뷰 2개 ───────────────────────────────────────────────────────
-- 원본을 옮기지 않고 **덧붙인다** — 옮기면 public 을 읽는 다른 뷰·함수가 전부 깨진다.
-- 뷰의 기본값 `security_invoker = false` 덕에 소유자(postgres) 권한으로 읽으므로,
-- 나중에 public 쪽 anon 권한을 전부 회수해도 이 뷰는 그대로 돈다(자립).
-- ⚠️ **`select *` 는 만들 때의 칼럼 목록으로 굳는다.** public 쪽 뷰에 칼럼을 덧붙여도
--    이 쌍둥이는 옛 칼럼만 낸다 — 에러가 아니라 조용한 누락이라 아무도 모른다.
--    그러니 public 뷰의 칼럼을 바꾸는 마이그레이션은 **반드시** 이 두 줄을 다시 실행하고
--    `notify pgrst, 'reload schema';` 까지 해야 한다(2026-08-24a 가 그 형태의 첫 사례).
create or replace view api.v_floor_stack as select * from public.v_floor_stack;
create or replace view api.v_coverage_stats as select * from public.v_coverage_stats;

-- 먼저 회수하고 준다(grant 는 더하기라 자동으로 붙은 쓰기 권한을 못 걷어낸다).
revoke all on api.v_floor_stack     from public, anon, authenticated;
revoke all on api.v_coverage_stats  from public, anon, authenticated;
grant select on api.v_floor_stack     to anon, authenticated;
grant select on api.v_coverage_stats  to anon, authenticated;

-- ── 화면이 부르는 함수 9개 — 같은 서명으로 감싼다 ────────────────────────────
-- ⚠️ 서명(파라미터 이름·타입·기본값)과 돌려주는 칸 이름을 원본과 한 글자도 다르지 않게
--    적는다. PostgREST 는 JSON 키 이름으로 인자를 찾으므로 하나만 달라도 PGRST202 다.
-- ⚠️ `set search_path = ''` 라 본문의 이름은 전부 `public.` 으로 완전수식한다 —
--    누가 검색경로를 갈아끼워도 다른 함수가 대신 불릴 수 없다(security definer 표준 방어).
-- ⓘ volatility 는 원본과 맞춘다(전부 stable).
create or replace function api.search_buildings(q text, lim int default 25, sigungu text default null)
returns table (
  bld_id         text,
  pnu            char(19),
  bld_nm         text,
  road_addr      text,
  jibun_addr     text,
  lat            double precision,
  lng            double precision,
  bld_cnt_in_pnu int,
  floor_cnt      int,
  min_floor      smallint,
  max_floor      smallint,
  has_roof       boolean,
  total_cnt      bigint,
  is_jiphap      boolean,
  approve_date   date,
  parking_cnt    integer,
  ho_cnt         integer,
  elevator_ride  smallint,
  elevator_emgen smallint,
  bld_main_use   text
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.search_buildings(q, lim, sigungu) $$;

create or replace function api.search_scope(q text, sigungu text default null)
returns table (too_broad boolean, match_cnt int)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.search_scope(q, sigungu) $$;

create or replace function api.list_open_sigungu()
returns table (sido_code char(2), sido_nm text, sigungu_code char(5), sigungu_nm text, building_cnt int)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.list_open_sigungu() $$;

create or replace function api.list_building_districts(bld_id text)
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$ select public.list_building_districts(bld_id) $$;

create or replace function api.list_parcel_transactions(pnu text)
returns table (
  floor_no     smallint,
  contract_ym  text,
  contract_day smallint,
  bld_area_m2  numeric,
  price_won    bigint,
  unit_price   numeric,
  tx_type      text,
  is_share     boolean
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.list_parcel_transactions(pnu) $$;

create or replace function api.get_sigungu_tx_stats(sigungu text)
returns table (
  floor_band        text,
  n                 int,
  median_unit_price numeric,
  p25_unit_price    numeric,
  p75_unit_price    numeric,
  window_from       text,
  sigungu_nm        text
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.get_sigungu_tx_stats(sigungu) $$;

create or replace function api.list_sigungu_basement_tx(sigungu text)
returns table (
  floor_no     smallint,
  contract_ym  text,
  bld_area_m2  numeric,
  price_won    bigint,
  unit_price   numeric,
  building_no  int
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.list_sigungu_basement_tx(sigungu) $$;

create or replace function api.get_sigungu_tx_yearly(sigungu text)
returns table (
  yr                text,
  n                 int,
  n_all             int,
  median_unit_price numeric,
  p25_unit_price    numeric,
  p75_unit_price    numeric,
  median_area_m2    numeric,
  floor_missing     int,
  ym_cnt            int,
  first_ym          text,
  last_ym           text,
  sigungu_nm        text
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.get_sigungu_tx_yearly(sigungu) $$;

create or replace function api.list_industry_mix(p_pnu text)
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$ select public.list_industry_mix(p_pnu) $$;

create or replace function api.list_industry_detail(p_pnu text, p_cat text)
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$ select public.list_industry_detail(p_pnu, p_cat) $$;

create or replace function api.list_industry_floors(p_pnu text, p_cat_l text, p_cat_m text[] default null)
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$ select public.list_industry_floors(p_pnu, p_cat_l, p_cat_m) $$;

create or replace function api.list_industry_median(p_pnu text)
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$ select public.list_industry_median(p_pnu) $$;

create or replace function api.list_industry_median_m(p_pnu text, p_cat_l text)
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$ select public.list_industry_median_m(p_pnu, p_cat_l) $$;

-- Postgres 는 새 함수의 EXECUTE 를 PUBLIC(모든 롤)에게 기본으로 준다. 위 기본값 변경은
-- anon·authenticated 만 다루므로 PUBLIC 경로가 남는다 — 먼저 회수하고 필요한 롤에만 준다.
revoke all on function api.search_buildings(text, int, text)  from public, anon, authenticated;
revoke all on function api.search_scope(text, text)           from public, anon, authenticated;
revoke all on function api.list_open_sigungu()                from public, anon, authenticated;
revoke all on function api.list_building_districts(text)      from public, anon, authenticated;
revoke all on function api.list_parcel_transactions(text)     from public, anon, authenticated;
revoke all on function api.get_sigungu_tx_stats(text)         from public, anon, authenticated;
revoke all on function api.list_sigungu_basement_tx(text)     from public, anon, authenticated;
revoke all on function api.get_sigungu_tx_yearly(text)        from public, anon, authenticated;
revoke all on function api.list_industry_mix(text)            from public, anon, authenticated;
revoke all on function api.list_industry_detail(text, text)   from public, anon, authenticated;
revoke all on function api.list_industry_floors(text, text, text[]) from public, anon, authenticated;
revoke all on function api.list_industry_median(text)          from public, anon, authenticated;
revoke all on function api.list_industry_median_m(text, text) from public, anon, authenticated;

grant execute on function api.search_buildings(text, int, text)  to anon, authenticated;
grant execute on function api.search_scope(text, text)           to anon, authenticated;
grant execute on function api.list_open_sigungu()                to anon, authenticated;
grant execute on function api.list_building_districts(text)      to anon, authenticated;
grant execute on function api.list_parcel_transactions(text)     to anon, authenticated;
grant execute on function api.get_sigungu_tx_stats(text)         to anon, authenticated;
grant execute on function api.list_sigungu_basement_tx(text)     to anon, authenticated;
grant execute on function api.get_sigungu_tx_yearly(text)        to anon, authenticated;
grant execute on function api.list_industry_mix(text)            to anon, authenticated;
grant execute on function api.list_industry_detail(text, text)   to anon, authenticated;
grant execute on function api.list_industry_floors(text, text, text[]) to anon, authenticated;
grant execute on function api.list_industry_median(text)          to anon, authenticated;
grant execute on function api.list_industry_median_m(text, text) to anon, authenticated;

-- ── 수집·적재기가 REST 로 쓰는 표 — pass-through 뷰 ──────────────────────────
-- 이 목록은 스크립트를 훑어 뽑은 것이다(`/rest/v1/` 와 upsert 대상). 여기 **없는 것**은
-- 일부러 없다 — district·district_rone_map·물질화뷰들은 psql(dbx.py)
-- 로만 다루므로 REST 경로가 필요 없고, 안 만드는 것이 곧 노출면을 줄이는 일이다.
--
-- ⚠️ **뷰는 RLS 를 우회한다.** 아래 표는 전부 RLS 가 켜져 있지만 이 뷰는 소유자 권한으로
--    읽으므로 RLS 가 안 걸린다 — **권한만이 방어선**이다. anon 에게 하나라도 새면
--    상호명(unit_business)·실거래(transaction)가 통째로 나간다. 그래서 표마다 revoke 를
--    명시한다(자동 개방이 없기를 믿고 넘어가지 않는다).
create or replace view api.parcel           as select * from public.parcel;
create or replace view api.building         as select * from public.building;
create or replace view api.unit             as select * from public.unit;
create or replace view api.building_floor   as select * from public.building_floor;
create or replace view api.unit_business    as select * from public.unit_business;
create or replace view api.transaction      as select * from public.transaction;
create or replace view api.rent_stat        as select * from public.rent_stat;
create or replace view api.collect_progress as select * from public.collect_progress;
create or replace view api.api_quota_log    as select * from public.api_quota_log;
create or replace view api.bjd_code         as select * from public.bjd_code;

revoke all on api.parcel           from public, anon, authenticated;
revoke all on api.building         from public, anon, authenticated;
revoke all on api.unit             from public, anon, authenticated;
revoke all on api.building_floor   from public, anon, authenticated;
revoke all on api.unit_business    from public, anon, authenticated;
revoke all on api.transaction      from public, anon, authenticated;
revoke all on api.rent_stat        from public, anon, authenticated;
revoke all on api.collect_progress from public, anon, authenticated;
revoke all on api.api_quota_log    from public, anon, authenticated;
revoke all on api.bjd_code         from public, anon, authenticated;

grant select, insert, update, delete on api.parcel           to service_role;
grant select, insert, update, delete on api.building         to service_role;
grant select, insert, update, delete on api.unit             to service_role;
grant select, insert, update, delete on api.building_floor   to service_role;
grant select, insert, update, delete on api.unit_business    to service_role;
grant select, insert, update, delete on api.transaction      to service_role;
grant select, insert, update, delete on api.rent_stat        to service_role;
grant select, insert, update, delete on api.collect_progress to service_role;
grant select, insert, update, delete on api.api_quota_log    to service_role;
grant select, insert, update, delete on api.bjd_code         to service_role;

-- ── 분기 표지 올리기 — 적재기 전용 (결정 0035 · 2026-10-07a) ──────────────────
-- 적재기(load_sangkwon_snapshot.py)가 **전국 적재 + 교차검증 일치** 뒤 REST
-- `POST /rest/v1/rpc/mark_snapshot_loaded`(service 키)로 부른다. 표지의 loaded_ym 만 적는다 —
-- 화면 기준(published_ym)은 post_load.py 가 요약표를 구운 뒤 올린다(이 함수는 안 건드린다).
-- ⛔ service_role 만 부른다 — 공개 호출 허용 목록(post_load.py --check)에 넣지 않는다.
-- ⛔ loaded_ym 이하(이미 들어온 분기·같은 분기 재실행·옛 분기 백필 --snapshot-ym 201512)는 **아무것도
--    안 바꾸고** 지금 표지를 돌려준다 — 앞으로만 간다(loaded ≥ published 가 늘 성립).
-- ⛔ `set search_path = ''` — 표는 전부 public. 으로 한정한다.
create or replace function api.mark_snapshot_loaded(p_ym text, p_rows int)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_cur public.snapshot_release;
begin
  if p_ym is null or p_ym !~ '^\d{6}$' then
    raise exception '분기는 YYYYMM 여섯 자리여야 합니다 (받은 값: %)', p_ym
      using errcode = '22023';
  end if;
  if not exists (select 1 from public.unit_business u where u.snapshot_ym = p_ym::char(6)) then
    raise exception '점포 표(unit_business)에 % 분기 행이 없습니다 — 적재가 끝난 뒤에 부르세요', p_ym
      using errcode = '22023';
  end if;
  select * into v_cur from public.snapshot_release r where r.id = 1 for update;
  if not found then
    raise exception '표지(snapshot_release)가 비었습니다 — python scripts/publish_snapshot.py --ym <분기> 로 먼저 채우세요'
      using errcode = '55000';
  end if;
  if p_ym <= v_cur.loaded_ym::text then
    return to_jsonb(v_cur);
  end if;
  update public.snapshot_release r
     set loaded_ym = p_ym, loaded_at = now(), loaded_rows = p_rows
   where r.id = 1
  returning * into v_cur;
  return to_jsonb(v_cur);
end
$$;

comment on function api.mark_snapshot_loaded(text, int) is
  '결정 0035 — 적재기가 전국 적재 + 교차검증 일치 뒤 부르는 분기 표지 올리기(loaded_ym · loaded_at · loaded_rows). '
  '분기 모양이 YYYYMM 이 아니거나 점포 표에 그 분기 행이 0 이면 에러. loaded_ym 이하(이미 들어온 분기·같은 분기 '
  '재실행·옛 분기 백필)는 아무것도 안 바꾸고 지금 표지를 돌려준다(앞으로만 — loaded ≥ published 가 늘 성립). '
  '화면 기준(published_ym)은 안 건드린다 — '
  'post_load.py 가 요약표를 구운 뒤 올린다. service_role 전용(공개 호출 허용 목록 밖).';

-- ⛔ 만든 자리에서 닫고 service_role 에게만 준다(공개키는 부르지 못한다).
revoke all on function api.mark_snapshot_loaded(text, int) from public, anon, authenticated;
grant execute on function api.mark_snapshot_loaded(text, int) to service_role;

-- =====================================================================
-- 우편함 — 화면에서 들어오는 짧은 글 한 통 (2026-08-24b)
-- =====================================================================
-- 사람이 쓴 의견(kind=opinion)과 화면이 죽으며 자동으로 남긴 것(kind=error)을 한 표로
-- 받는다. 둘은 다른 문제로 보이지만 필요한 길이 같아서("밖에서 안으로 짧은 글 넣기")
-- 길을 두 번 뚫지 않는다.
--
-- ⛔ 이것은 "쓰기 권한을 여는 일"이 아니다 — 표는 밖에서 통째로 잠겨 있고, **정해진 모양의
--    편지만 넣는 함수** 하나만 열린다(이 파일의 다른 공개 기능과 같은 구조). 넣은 사람도
--    자기 편지를 다시 못 읽는다. 읽기는 service_role 만 한다.
-- ⛔ 개인정보 칸이 없다 — 이름·연락처·이메일을 받지 않는다. 받는 순간 처리방침·보관기간·
--    파기절차가 따라붙는데, 아직 아무도 모르는 서비스가 오지도 않은 문의를 위해 법적 의무를
--    먼저 지는 것은 순서가 거꾸로다. 필요해지면 그때 칸을 붙인다.
create table if not exists app_feedback (
  id          bigserial primary key,
  kind        text not null check (kind in ('opinion', 'error')),
  -- 상한은 함수가 자르지만, 함수를 우회하는 길이 생겨도 표가 스스로 지키게 제약을 둔다.
  -- ⛔ **여기 담긴 글을 나중에 화면에 뿌릴 때 그대로 HTML 로 넣지 말 것.** 지금은 읽는
  --    화면이 없어서(dbx.py 로만 본다) 위험이 0 이지만, 관리 화면을 만드는 PR 은 이 표를
  --    처음 보는 사람이 쓸 수 있다. 저장할 때는 아무것도 안 거른다 — 거르는 책임은
  --    **보여주는 쪽**에 있다(2026-08-24 적대검증이 남긴 예고).
  body        text not null check (char_length(body) between 1 and 2000),
  -- 무엇을 보던 중이었나(건물·구·화면). 오류면 브라우저 종류까지.
  -- ⚠️ 모양을 강제하지 않는다 — 담을 칸이 늘 때마다 마이그레이션을 해야 하면 "그냥 안 담는"
  --    선택을 하게 된다. 읽는 쪽에서 없는 칸을 견디게 쓴다.
  context     jsonb,
  created_at  timestamptz not null default now()
);

comment on table app_feedback is
  '화면에서 들어온 짧은 글 한 통. kind=opinion 은 사람이 쓴 의견, kind=error 는 '
  '화면이 죽으며 자동으로 남긴 것. ★ anon 에게 통째로 닫혀 있고 api.submit_feedback() '
  '함수로만 들어온다(넣기 전용 — 넣은 사람도 못 읽는다). 개인정보 칸 없음(2026-08-24b).';

-- 분당 상한을 재는 쿼리가 매번 전수를 훑지 않게 한다.
create index if not exists idx_app_feedback_created on app_feedback (created_at desc);

-- RLS 를 켜되 정책은 하나도 만들지 않는다 = 전부 거부(다른 표와 같은 방식).
alter table app_feedback enable row level security;

-- ⛔ RLS 만 믿지 않는다 — security definer 경로는 RLS 를 우회하므로 권한이 방어선이다.
--    ⚠️ 위쪽 `revoke all on all tables in schema public` 은 그 줄을 지날 때의 표만 닫는
--       일회성 명령이라 여기서 만든 표에는 안 걸린다. 만든 자리에서 다시 닫는다.
revoke all on app_feedback from public, anon, authenticated;
-- bigserial 이 함께 만드는 시퀀스도 닫는다(표만 닫으면 "닫았다"가 반쪽이 된다).
revoke all on sequence app_feedback_id_seq from public, anon, authenticated;

-- 반환값이 boolean 인 이유: void 면 화면이 성공·실패를 모른 채 "보냈습니다"를 띄우게 된다.
create or replace function submit_feedback(
  p_kind    text,
  p_body    text,
  p_context jsonb default null
)
returns boolean
language plpgsql
volatile
security definer
set search_path = public
as $$
declare
  v_kind text := lower(btrim(coalesce(p_kind, '')));
  v_body text := btrim(coalesce(p_body, ''));
  v_ctx  jsonb := p_context;
begin
  -- 예외를 던지지 않고 거짓을 돌려준다 — 오류 기록 경로에서 예외가 나면
  -- **오류를 알리다 오류가 나는** 꼴이 된다.
  if v_kind not in ('opinion', 'error') then
    return false;
  end if;
  if v_body = '' then
    return false;
  end if;

  -- 거절이 아니라 자르기 — 긴 의견을 통째로 버리는 것이 더 나쁘다.
  v_body := left(v_body, 2000);

  -- 곁다리가 너무 크면 곁다리만 버린다. 본문은 살린다.
  if v_ctx is not null and char_length(v_ctx::text) > 4000 then
    v_ctx := null;
  end if;

  -- ⛔ 인터넷에 열린 구멍은 언젠가 봇이 찾는다. "아직 아무도 모른다"는 방어가 아니다.
  --    IP 를 모르므로(PostgREST 뒤라 client_addr 이 프록시다) 전역 상한으로 막는다.
  --
  -- ⛔ **세기와 넣기 사이를 잠그지 않으면 상한이 안 걸린다.** 동시에 들어온 요청들은
  --    각자 자기 시점의 count 를 보므로 서로가 넣는 중이라는 것을 모른 채 전부 통과한다
  --    (READ COMMITTED 기본 격리). 그러면 천천히 보내는 사람만 막히고 **한꺼번에 쏟아붓는
  --    봇은 그대로 지나간다** — 막으려던 상대를 정확히 못 막는다(2026-08-24 적대검증).
  perform pg_advisory_xact_lock(hashtext('app_feedback_rate_limit'));

  -- 분당 상한(2026-08-24b) — 순간적으로 쏟아붓는 것을 막는다.
  if (select count(*) from app_feedback where created_at > now() - interval '1 minute') >= 60 then
    return false;
  end if;

  -- 하루 상한(2026-08-24c) — 분당 상한만으로는 하루 86,400통까지 열려 있다.
  -- 본문 2,000자 + 곁다리 4,000자면 하루 500MB 까지 자랄 수 있는 문이라, 창고 등급을
  -- 생각하면 그대로 둘 수 없다.
  --
  -- ⛔ **"표 전체 총량"으로 막지 않는다.** 총량 상한은 한 번 차면 90일이 지날 때까지
  --    정상 사용자를 **영구히** 막는다 — 봇 한 번에 서비스가 통째로 벙어리가 된다.
  --    하루 창은 하루면 저절로 풀리므로 그 함정이 없다.
  -- ⚠️ 1,000 은 **안전망이지 사업 기준이 아니다.** 지금 실사용은 하루 0~몇 통이라
  --    수백 배 여유다. 주간 알림이 실제 건수를 보여주기 시작하면 그 숫자로 조인다.
  -- ⚠️ 종류별로 따로 센다 — 합쳐서 재면 오류가 쏟아지는 날(정작 알림이 가장 필요한 날)
  --    사람의 의견이 밀려난다.
  if (select count(*) from app_feedback
      where kind = v_kind and created_at > now() - interval '1 day') >= 1000 then
    return false;
  end if;

  insert into app_feedback (kind, body, context) values (v_kind, v_body, v_ctx);

  -- 들어온 김에 오래된 것을 치운다(보관 정책). 예약 장치를 새로 들이지 않고 이미 있는
  -- 길에 얹는다 — 밖에 새 문을 안 여는 가장 싼 방법이다.
  --
  -- ⚠️ 치우다 실패해도 **편지 넣기를 막지 않는다.** 이 함수는 오류 보고 경로이기도 해서
  --    "오류를 알리다 오류가 나면 안 된다"는 원칙이 이미 서 있다. 치우기는 곁다리 살림이고,
  --    그 살림이 실제로 도는지는 get_feedback_stats().oldest_days 가 따로 감시한다
  --    (조용히 삼켜도 눈이 있는 자리다).
  begin
    perform purge_old_feedback();
  exception when others then
    null;
  end;

  return true;
end;
$$;

comment on function submit_feedback(text, text, jsonb) is
  '화면에서 온 짧은 글 한 통을 app_feedback 에 넣는다. 넣었으면 true, 모양이 아니거나 '
  '상한(분당 60 · 종류별 하루 1,000)에 걸리면 false — 예외를 던지지 않는다. 넣은 뒤 '
  '90일 지난 글을 함께 치운다(2026-08-24c). security definer: 표가 anon 에게 통째로 '
  '닫혀 있어 소유자 권한으로 대신 넣는다.';

-- ⚠️ create or replace 는 권한을 유지하지만, 대시보드가 같은 함수를 다시 만들면
--    Supabase 기본 권한이 anon 을 자동으로 붙인다. 만든 자리에서 다시 닫는다.
revoke all on function submit_feedback(text, text, jsonb) from public, anon, authenticated;

-- 화면이 실제로 부르는 것. public 은 REST 노출에서 빠져 있어(2026-08-24 옛 문 닫기)
-- api 쪽에 통과 함수가 없으면 화면에서 못 부른다.
create or replace function api.submit_feedback(
  p_kind    text,
  p_body    text,
  p_context jsonb default null
)
returns boolean
language sql
volatile
security definer
set search_path = ''
as $$ select public.submit_feedback(p_kind, p_body, p_context) $$;

revoke all on function api.submit_feedback(text, text, jsonb) from public, anon, authenticated;
grant execute on function api.submit_feedback(text, text, jsonb) to anon, authenticated;

-- ⛔ public.submit_feedback 은 끝까지 닫아 둔다 — 통과 함수가 security definer 라
--    소유자 권한으로 부르므로 anon 에게 열 필요가 없다.

-- =====================================================================
-- 의견함 — 주간 건수 알림 · 보관 정책 · 하루 상한 (2026-08-24c)
-- =====================================================================
-- 우편함을 만들어 놓고 **읽을 계기가 없었다.** 매주 건수를 알려 주는 길과, 오래된 글을
-- 스스로 치우는 길을 함께 낸다. 상세한 이유·버린 선택지는
-- supabase/migrations/2026-08-24c_feedback_digest_and_retention.sql 머리말 참조.
--
-- ⛔ 밖으로 새로 열린 것은 api.get_feedback_stats() **하나**뿐이고 **숫자만** 준다.
--    지우는 함수는 밖에 안 연다 — 편지가 들어올 때 submit_feedback 이 스스로 치운다.

-- ── 보관 정책 ────────────────────────────────────────────────────────────────
create or replace function purge_old_feedback()
returns bigint
language plpgsql
volatile
security definer
set search_path = public
as $$
declare
  v_deleted bigint;
begin
  -- ⚠️ 90일은 인자가 아니라 **본문에 박힌 상수**다. 인자로 열어 두면 "유연성"이라는
  --    이름으로 언젠가 최근 글까지 지울 수 있는 문이 된다. 기한을 바꾸려면 이 파일을
  --    고쳐 새 마이그레이션을 내야 한다 — 그 마찰이 방어선이다.
  delete from app_feedback where created_at < now() - interval '90 days';
  get diagnostics v_deleted = row_count;
  return v_deleted;
end;
$$;

comment on function purge_old_feedback() is
  '90일보다 오래된 의견·오류 기록을 지운다(멱등 — 이미 지워졌으면 0). 인자가 없어 그 '
  '기한을 밖에서 바꿀 방법이 없다. ⛔ api 통과 함수를 만들지 않는다 — 밖에서 부를 수 '
  '없어야 한다. 부르는 곳은 submit_feedback 안(편지가 올 때)과 dbx.py(사람) 둘뿐.';

revoke all on function purge_old_feedback() from public, anon, authenticated;

-- ── 주간 알림이 읽는 숫자 ────────────────────────────────────────────────────
create or replace function get_feedback_stats(p_days integer default 7)
returns table(
  opinion_cnt  bigint,   -- 최근 p_days 일 동안 온 사람의 의견
  error_cnt    bigint,   -- 최근 p_days 일 동안 화면이 자동으로 남긴 오류
  total_cnt    bigint,   -- 표에 남아 있는 전부 (보관 정책 덕에 최대 90일치)
  oldest_days  integer   -- 가장 오래된 글의 나이(일). 비어 있으면 NULL
)
language sql
stable
security definer
set search_path = public
as $$
  select
    count(*) filter (
      where kind = 'opinion'
        and created_at > now() - (least(greatest(coalesce(p_days, 7), 1), 90) || ' days')::interval
    ),
    count(*) filter (
      where kind = 'error'
        and created_at > now() - (least(greatest(coalesce(p_days, 7), 1), 90) || ' days')::interval
    ),
    count(*),
    -- ⭐ 이 한 칸이 "치우기가 실제로 도는지"를 지켜본다. 편지가 안 들어오는 동안에는
    --    치우기도 안 돌기 때문에(치우기를 넣기 경로에 얹었다), 이 값이 90을 넘으면
    --    보관 정책이 밀린 것이고 주간 알림이 그 사실로 이슈를 연다.
    (extract(epoch from (now() - min(created_at))) / 86400)::integer
  from app_feedback;
$$;

comment on function get_feedback_stats(integer) is
  '의견함 숫자만 돌려준다 — 최근 p_days(기본 7·1~90 사이로 자름)일 의견/오류 건수, 표 '
  '전체 건수, 가장 오래된 글의 나이(일). ⛔ body·context 는 어떤 칸으로도 안 나간다. '
  '주간 알림 워크플로 전용(2026-08-24c).';

revoke all on function get_feedback_stats(integer) from public, anon, authenticated;

-- api 통과 함수 — 화면이 아니라 GitHub Actions 주간 워크플로가 공개키(anon)로 부른다.
-- ⓘ 공개키는 비밀값이 아니다 — 이미 배포된 화면의 자바스크립트 묶음에 그대로 실려 있어
--   누구나 라이브에서 읽을 수 있다. 워크플로에 둬도 노출면이 늘지 않는다(비밀값 0 유지).
create or replace function api.get_feedback_stats(p_days integer default 7)
returns table(
  opinion_cnt bigint,
  error_cnt   bigint,
  total_cnt   bigint,
  oldest_days integer
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.get_feedback_stats(p_days) $$;

revoke all on function api.get_feedback_stats(integer) from public, anon, authenticated;
grant execute on function api.get_feedback_stats(integer) to anon, authenticated;

-- ⛔ api.purge_old_feedback 은 **일부러 안 만든다.** 지우는 일이 밖에서 불릴 수 있으면,
--    지금은 무해해도 "유연성"을 이유로 인자가 붙는 날 데이터 파괴 창구가 된다.
-- 안 알리면 새 스키마 캐시가 다음 재시작까지 안 잡혀 404 가 난다.
notify pgrst, 'reload schema';

-- =====================================================================
-- 방문 세는 장치 — 날짜별 합계만 · 숫자는 닫고 신호만 연다 (2026-12-31a · 결정 0048 물결 2)
-- =====================================================================
-- 화면이 「몇 번 열렸나 · 사람이 썼나 · 무엇을 눌렀나」를 날짜별 합계로만 센다. 누가·언제·어느 건물인지는 받지도 않는다.
-- 까닭·버린 선택지는 supabase/migrations/2026-12-31a_usage_count.sql 머리말 참조.
--
-- ⛔ 공개키에 여는 문은 둘뿐이다 — api.count_usage(세기 · 돌려주는 값 없음) · api.get_usage_signal(지난주 신호 한 낱말).
--    숫자를 읽는 get_usage_stats 와 옮기는 rollup_usage_counts 에는 api 통과 함수를 만들지 않는다.

-- ── 표 셋 ────────────────────────────────────────────────────────────────────
-- 「없음」은 NULL 이 아니라 '-' 다 — 기본키 칸이라 NULL 을 못 쓰고, on conflict 가 NULL 끼리를 같다고 안 본다.
create table if not exists usage_count_daily (
  day    date   not null,   -- 한국 날짜
  event  text   not null,
  dim    text   not null,   -- 화면 사건 = entry·ref·device·visit / 그 밖 = detail
  val    text   not null,
  n      bigint not null,
  primary key (day, event, dim, val)
);

comment on table usage_count_daily is
  '방문 세는 장치의 날짜별 합계(결정 0048 물결 2). 사람·시각·주소·건물 번호는 담지 않는다. '
  '화면 사건(page_open·page_engaged) 한 번은 갈래 넷(entry·ref·device·visit)에 한 줄씩 +1 이라 합계는 한 갈래로만 센다. '
  '91~97일 지난 줄은 rollup_usage_counts() 가 usage_count_weekly 로 옮긴다.';

create table if not exists usage_count_weekly (
  week_start  date   not null,   -- 한국 달력의 월요일
  event       text   not null,
  dim         text   not null,
  val         text   not null,
  n           bigint not null,
  primary key (week_start, event, dim, val)
);

comment on table usage_count_weekly is
  '방문 세는 장치의 주 합계 — 13주 지난 날 줄을 주 단위로 합쳐 둔 것. ⛔ 기한이 없다(지우는 코드를 만들지 않는다).';

-- 통별 상한을 재는 자리. 줄은 많아야 셋(auto·engaged·human)이고 count_usage 가 처음 불릴 때 스스로 만든다.
create table if not exists usage_count_gate (
  bucket  text        primary key,
  minute  timestamptz not null,
  n       integer     not null,
  day     date        not null,
  day_n   integer     not null
);

comment on table usage_count_gate is
  '방문 세는 장치의 상한 통 셋(auto = 저절로 뜨는 page_open · engaged = 첫 몸짓 page_engaged · human = 그 뒤 누른 것). '
  '이번 분에 센 수와 오늘(한국 날짜) 센 수만 들고 있다.';

-- 숫자는 밖에 안 보인다(👤 결정) — 표 셋 모두 공개키에 닫는다.
alter table usage_count_daily  enable row level security;
alter table usage_count_weekly enable row level security;
alter table usage_count_gate   enable row level security;
revoke all on usage_count_daily  from public, anon, authenticated;
revoke all on usage_count_weekly from public, anon, authenticated;
revoke all on usage_count_gate   from public, anon, authenticated;

-- ── 그 주 월요일 ─────────────────────────────────────────────────────────────
create or replace function usage_week_start(d date)
returns date
language sql
immutable
as $$ select d - (extract(isodow from d)::integer - 1) $$;

comment on function usage_week_start(date) is
  '그 날짜가 든 주의 월요일. 받는 값이 이미 한국 날짜라 시간대와 상관없다.';

revoke all on function usage_week_start(date) from public, anon, authenticated;

-- ── 13주 지난 날 줄을 주 합계로 ──────────────────────────────────────────────
create or replace function rollup_usage_counts()
returns bigint
language plpgsql
volatile
security definer
set search_path = public
as $$
declare
  -- ⚠️ 91일은 인자가 아니라 본문 상수다(purge_old_feedback 의 90일과 같은 까닭 — 인자로 열면 최근 줄까지
  --    합쳐 버릴 수 있는 문이 된다). 월요일에서 빼므로 자르는 날도 월요일이고, 한 주는 늘 통째로 옮겨진다.
  v_cut   date := usage_week_start((now() at time zone 'Asia/Seoul')::date) - 91;
  v_moved bigint;
begin
  -- ⛔ 지우기와 더하기는 한 문장이다 — 나누면 중간에 끊겼을 때 줄이 사라지거나 두 번 더해진다.
  with gone as (
    delete from usage_count_daily where day < v_cut
    returning day, event, dim, val, n
  ), put as (
    insert into usage_count_weekly as w (week_start, event, dim, val, n)
    select usage_week_start(g.day), g.event, g.dim, g.val, sum(g.n)::bigint
    from gone g
    group by 1, 2, 3, 4
    on conflict (week_start, event, dim, val) do update set n = w.n + excluded.n
  )
  select count(*) into v_moved from gone;
  return v_moved;
end;
$$;

comment on function rollup_usage_counts() is
  '이번 주 월요일(한국)에서 91일 앞보다 오래된 날 줄을 주 합계로 옮기고, 옮긴 날 줄 수를 돌려준다(또 돌면 0). '
  '⛔ api 통과 함수를 만들지 않는다. 부르는 곳은 count_usage 안(통마다 그날 첫 호출)과 dbx.py(사람)뿐.';

revoke all on function rollup_usage_counts() from public, anon, authenticated;

-- ── 한 번 세기 ───────────────────────────────────────────────────────────────
create or replace function count_usage(
  p_event   text,
  p_detail  text default '-',
  p_ref     text default '-',
  p_device  text default '-',
  p_visit   text default '-'
)
returns boolean
language plpgsql
volatile
security definer
set search_path = public
as $$
declare
  v_screen  boolean := coalesce(p_event in ('page_open', 'page_engaged'), false);
  -- ⛔ page_engaged 는 자기 통이다 — 주간 신호가 이것 하나로 갈린다. 누른 것들과 한 통이면 공개키로 검색을 쏟아 하루 상한을
  --    채우는 것만으로 진짜 손님의 몸짓이 버려져 신호가 거짓 「사람 방문 0」이 된다.
  v_bucket  text    := case p_event when 'page_open' then 'auto' when 'page_engaged' then 'engaged' else 'human' end;
  -- 상한은 안전망이지 사업 기준이 아니다(어림값 — 켠 뒤 2주를 보고 조인다).
  v_cap_min integer := case v_bucket when 'auto' then 120   else 60   end;
  v_cap_day integer := case v_bucket when 'auto' then 20000 else 3000 end;
  v_ok      boolean;
  v_minute  timestamptz := date_trunc('minute', now());
  v_today   date        := (now() at time zone 'Asia/Seoul')::date;
  v_gate    usage_count_gate%rowtype;
  v_new_day boolean := false;
begin
  -- 1) 값 검증이 맨 앞이다 — 틀린 값이 상한 통을 깎으면 아무나 엉터리 값으로 진짜 손님을 굶길 수 있다.
  --    모르는 값은 조용히 버린다(예외를 던지지 않는다).
  if v_screen then
    -- 화면 사건의 세부 = 어느 화면으로 들어왔나(entry). 새로고침·뒤로/앞으로 다시 뜬 화면은 주소와 상관없이 reload 다.
    v_ok := p_detail in ('home', 'hub', 'bld', 'reload')
        and p_ref    in ('google', 'naver', 'direct', 'internal', 'other')
        and p_device in ('phone', 'pc')
        and p_visit  in ('first', 'return');
  else
    -- 갈래는 화면 사건에만 붙는다 — 다른 사건에 붙여 보내면 통째로 버린다.
    v_ok := p_ref = '-' and p_device = '-' and p_visit = '-'
        and case p_event
              when 'bld_open'      then p_detail in ('first', 'second')
              when 'search'        then p_detail = '-'
              when 'share_copy'    then p_detail = '-'
              when 'print'         then p_detail = '-'
              when 'feedback_sent' then p_detail = '-'
              when 'role_pick'     then p_detail in ('investor', 'founder', 'broker', 'browse', 'clear')
              when 'card_open'     then p_detail in (
                'district', 'floors', 'industry', 'tx', 'floorgap', 'rent',
                'openclose', 'sales', 'pop', 'history', 'lhNotice', 'txFlow')
              else false
            end;
  end if;
  if v_ok is not true then
    return false;
  end if;

  -- 2) ⛔ 재기와 더하기 사이를 잠근다 — 안 잠그면 한꺼번에 온 요청이 전부 상한을 지나간다(submit_feedback 과 같은 까닭).
  perform pg_advisory_xact_lock(hashtext('usage_count_gate'));

  insert into usage_count_gate (bucket, minute, n, day, day_n)
  values (v_bucket, v_minute, 0, v_today, 0)
  on conflict (bucket) do nothing;
  select * into v_gate from usage_count_gate where bucket = v_bucket;

  -- now() 는 요청이 시작된 시각이라, 잠금을 기다린 요청은 앞선 분·날을 들고 올 수 있다. 뒤로는 되돌리지 않는다(<).
  if v_gate.minute < v_minute then
    v_gate.minute := v_minute;
    v_gate.n      := 0;
  end if;
  if v_gate.day < v_today then
    v_gate.day   := v_today;
    v_gate.day_n := 0;
    v_new_day    := true;
  end if;

  -- 3) 통별 상한. 통이 갈려 있어 한 통이 차도(로봇이 화면을 쏟아 열거나 누군가 검색을 쏟아도) 다른 통은 계속 센다.
  if v_gate.n >= v_cap_min or v_gate.day_n >= v_cap_day then
    insert into usage_count_daily as d (day, event, dim, val, n)
    values (v_today, '_rate_limited', 'detail', v_bucket, 1)
    on conflict (day, event, dim, val) do update set n = d.n + 1;
    return false;
  end if;

  update usage_count_gate
     set minute = v_gate.minute, n = v_gate.n + 1, day = v_gate.day, day_n = v_gate.day_n + 1
   where bucket = v_bucket;

  -- 4) 세기.
  if v_screen then
    insert into usage_count_daily as d (day, event, dim, val, n)
    values (v_today, p_event, 'entry',  p_detail, 1),
           (v_today, p_event, 'ref',    p_ref,    1),
           (v_today, p_event, 'device', p_device, 1),
           (v_today, p_event, 'visit',  p_visit,  1)
    on conflict (day, event, dim, val) do update set n = d.n + 1;
  else
    insert into usage_count_daily as d (day, event, dim, val, n)
    values (v_today, p_event, 'detail', p_detail, 1)
    on conflict (day, event, dim, val) do update set n = d.n + 1;
  end if;

  -- 5) 그날 첫 호출이면 묵은 날 줄을 주 합계로 옮긴다(새 예약을 안 만든다). 옮기다 실패해도 세기는 남는다.
  -- ⛔ query_canceled 를 따로 적는다 — others 는 시간 초과 취소를 안 잡는다(PostgreSQL 문서 「Trapping Errors」: "OTHERS matches every
  --    error type except QUERY_CANCELED and ASSERT_FAILURE"). 빠지면 느린 날의 세기가 통째로 되돌려지고 다음 호출도 또 걸린다.
  if v_new_day then
    begin
      perform rollup_usage_counts();
    exception when query_canceled or others then
      null;
    end;
  end if;

  return true;
end;
$$;

comment on function count_usage(text, text, text, text, text) is
  '방문 세는 장치 — 정해 둔 사건·값이면 오늘(한국 날짜) 합계에 +1 하고 true, 모르는 값이거나 상한에 걸리면 false. '
  '상한은 통별로 auto 분당 120 · 하루 20,000 / engaged·human 저마다 분당 60 · 하루 3,000 이고, 넘친 것은 _rate_limited 줄에 센다. '
  '화면 사건의 p_detail 은 들어온 화면(home·hub·bld · 다시 뜬 화면은 reload)이다. security definer: 표가 anon 에게 닫혀 있다.';

revoke all on function count_usage(text, text, text, text, text) from public, anon, authenticated;

-- 화면이 부르는 문. ⛔ 값을 안 돌려준다(void) — 상한에 걸렸는지가 새면 지금 몇 명이 오는지가 샌다.
create or replace function api.count_usage(
  p_event   text,
  p_detail  text default '-',
  p_ref     text default '-',
  p_device  text default '-',
  p_visit   text default '-'
)
returns void
language sql
volatile
security definer
set search_path = ''
as $$ select public.count_usage(p_event, p_detail, p_ref, p_device, p_visit) $$;

revoke all on function api.count_usage(text, text, text, text, text) from public, anon, authenticated;
grant execute on function api.count_usage(text, text, text, text, text) to anon, authenticated;

-- ── 주간 알림이 읽는 신호 ────────────────────────────────────────────────────
create or replace function get_usage_signal()
returns text
language plpgsql
stable
security definer
set search_path = public
as $$
declare
  v_monday  date := usage_week_start((now() at time zone 'Asia/Seoul')::date);
  v_open    bigint;
  v_engaged bigint;
begin
  -- ⛔ 끝난 주만 본다 — 오늘 줄을 읽으면 부를 때마다 달라져 숫자를 되짚을 실마리가 된다.
  -- ⛔ 한 갈래(entry)만 더한다 — 한 번 열 때 네 갈래에 한 줄씩 오르므로 다 더하면 네 배다.
  select coalesce(sum(n) filter (where event = 'page_open'), 0),
         coalesce(sum(n) filter (where event = 'page_engaged'), 0)
    into v_open, v_engaged
  from usage_count_daily
  where day between v_monday - 7 and v_monday - 1
    and dim = 'entry';

  if v_open = 0 then
    return 'suspect';
  elsif v_engaged = 0 then
    return 'no_human';
  end if;
  return 'counting';
end;
$$;

comment on function get_usage_signal() is
  '지난 끝난 주(한국 월~일)의 신호 한 낱말 — counting(사람 방문 있음) · no_human(화면은 열렸는데 사람 몸짓 0) · '
  'suspect(화면 열림도 0 — 장치 고장 의심). ⛔ 숫자는 어떤 꼴로도 안 나간다.';

revoke all on function get_usage_signal() from public, anon, authenticated;

create or replace function api.get_usage_signal()
returns text
language sql
stable
security definer
set search_path = ''
as $$ select public.get_usage_signal() $$;

revoke all on function api.get_usage_signal() from public, anon, authenticated;
grant execute on function api.get_usage_signal() to anon, authenticated;

-- ── 자세한 숫자(우리만) ──────────────────────────────────────────────────────
create or replace function get_usage_stats(p_weeks integer default 2)
returns table(
  week_start  date,
  event       text,
  dim         text,
  val         text,
  n           bigint
)
language sql
stable
security definer
set search_path = public
as $$
  with span as (
    select usage_week_start((now() at time zone 'Asia/Seoul')::date) as monday,
           least(greatest(coalesce(p_weeks, 2), 1), 520) as weeks
  ), every as (
    select usage_week_start(d.day) as week_start, d.event, d.dim, d.val, d.n from usage_count_daily d
    union all
    select w.week_start, w.event, w.dim, w.val, w.n from usage_count_weekly w
  )
  select e.week_start, e.event, e.dim, e.val, sum(e.n)::bigint
  from every e cross join span s
  where e.week_start >= s.monday - 7 * s.weeks
    and e.week_start <  s.monday
  group by e.week_start, e.event, e.dim, e.val
  order by e.week_start desc, e.event, e.dim, e.val;
$$;

comment on function get_usage_stats(integer) is
  '끝난 주 p_weeks 개(기본 2 · 1~520 사이로 자름)의 주 합계. 화면 사건은 네 갈래에 같은 방문이 한 번씩 들어 있어 '
  '한 갈래만 더해야 한다. ⛔ api 통과 함수를 만들지 않는다 — 숫자는 dbx.py 로 우리만 읽는다(👤 결정).';

revoke all on function get_usage_stats(integer) from public, anon, authenticated;

notify pgrst, 'reload schema';

-- =====================================================================
-- 국세청 기준시가 — 상업용건물·오피스텔 호실 단위 (2026-08-27a)
-- =====================================================================
-- 국세청이 해마다 1월 1일자로 고시하는 **㎡당 기준시가**를 호실 하나에 한 줄씩 담는다
-- (2026년 판 실측 2,490,451행 · 전국 17개 시도, 포털 3036455). 상세한 실측 근거·버린
-- 선택지는 supabase/migrations/2026-08-27a_nts_base_price.sql 머리말 참조.
--
-- ⛔ **세금을 매길 때 쓰는 과세표준이지, 시장에서 사고파는 값이 아니다** — 화면에서도
--    "국세청 고시 기준시가"라는 이름 그대로 쓴다(절대 규칙 2).
-- ⭐ 층·호실 단위로 값이 매겨진 **유일한 전국 공공자료**다. 실거래가 없는 곳에서도
--    "이 건물 3층은 1층의 몇 할인가"를 말할 수 있는 재료다.
-- ⚠️ 고시가격은 **㎡당 단가**다 — 전 행 분포로 확정했다(중앙값 189만원/㎡. 총액이라면
--    상가 한 칸이 189만원이라는 뜻이 되어 말이 안 된다).
-- ⚠️ **공유면적을 함께 담는다.** 안 담으면 누군가 `고시가격 × 전용면적`으로 총액을 재고
--    공용부만큼 조용히 적게 나온다.
-- ⚠️ 층 구분은 실측 3종(지상층·지하층·**옥탑층 14행**)이다. 옥탑이 14행뿐이라 "둘뿐"으로
--    넘겨짚기 딱 좋은 자리 — 적재기는 모르는 구분값에서 **통째로 멈춘다**.
-- ⓘ 표 정의 문장은 위 「⓪ 실거래의 바른 층」 바로 앞에 있다(그 요약표가 이 표를 읽어 먼저 있어야 한다 · 2026-12-31c).
--    설명·색인·잠금은 여기 그대로다.

comment on table nts_base_price is
  '국세청 상업용건물·오피스텔 기준시가(호실 단위, 연 1회 고시). 고시가격은 **㎡당 단가**다 '
  '(전 행 분포로 확정 — 중앙값 189만원/㎡). ⛔ 과세표준이지 시세가 아니다. '
  '⛔ anon 에게 통째로 닫혀 있고 list_base_prices() 로만 읽는다. 원본 zip = '
  'data/raw/nts_base_price/ (포털 3036455).';
comment on column nts_base_price.pnu is
  '필지고유번호 19자리. 특수지코드가 ''가,확정예정지번''이면 조립 불가라 NULL(행은 보존).';
comment on column nts_base_price.bjd_code_orig is
  '원본 법정동코드. 광주 29·전남 46 은 우리 DB 통합코드 12 로 재코딩해 pnu 를 만들지만 '
  '이 칸은 원본 그대로 둔다.';
comment on column nts_base_price.floor_no is
  '지상n=n / 지하n=-n / 옥탑=99 / 불명=NULL. ⛔ 0 은 CHECK 로 막는다 — 지하와 결측이 '
  '섞이면 층별 집계가 조용히 오염된다(절대 규칙 4).';
comment on column nts_base_price.price_per_m2 is
  '고시가격(원/㎡). 총액을 재려면 (전용면적 + 공유면적)을 곱해야 한다 — 전용면적만 '
  '곱하면 공용부만큼 적게 나온다.';

-- 화면이 보는 길은 "이 필지의 층별"뿐이다. 필지 하나당 수십~수백 행이라 pnu 만으로 충분하다.
create index if not exists idx_nts_pnu on nts_base_price (pnu);
-- 같은 고시연도를 다시 넣을 때(재적재) 지우는 자리. 249만 행을 전수 훑지 않게 한다.
create index if not exists idx_nts_notice on nts_base_price (notice_date);

-- RLS 를 켜되 정책은 하나도 만들지 않는다 = 전부 거부(다른 표와 같은 방식).
alter table nts_base_price enable row level security;

-- ⛔ RLS 만 믿지 않는다 — security definer 경로는 RLS 를 우회하므로 권한이 방어선이다.
--    ⚠️ 위쪽 `revoke all on all tables in schema public` 은 그 줄을 지날 때의 표만 닫는
--       일회성 명령이라 여기서 만든 표에는 안 걸린다. 만든 자리에서 다시 닫는다.
revoke all on nts_base_price from public, anon, authenticated;
-- bigserial 이 함께 만드는 시퀀스도 닫는다(표만 닫으면 "닫았다"가 반쪽이 된다).
revoke all on sequence nts_base_price_id_seq from public, anon, authenticated;

-- ⛔ api 쪽 pass-through 뷰를 **일부러 안 만든다** — 적재기는 psql(dbx.py)로만 다루므로
--    REST 경로가 필요 없고, 안 만드는 것이 곧 노출면을 줄이는 일이다.

-- ── list_base_prices — 이 필지의 층별 기준시가 ────────────────────────────────
-- 층 하나에 한 줄. 값이 없으면 **줄이 아예 없다**(0 을 만들어 내지 않는다).
--
-- ⛔ **'상가' 종류만 센다.** 같은 건물에 오피스텔(1,331,606행)과 상가(1,158,845행)가 섞여
--    있는데, 오피스텔은 주거 가격이라 함께 중앙값을 내면 상가 값이 통째로 끌려간다.
--    실측 예: 신부파스칼텔 1층 상가 290만원/㎡ ↔ 2층 오피스텔 184만원/㎡.
-- ⛔ **여러 해가 쌓여도 한 해만 본다.** 필터 없이 묶으면 2026년과 2027년 값의 중앙값이라는
--    뜻 없는 숫자가 나온다. 그 필지에 있는 **가장 최근 고시일자**만 골라 그 안에서 센다.
-- ⚠️ 파라미터를 p_ 로 시작하는 이유: `pnu` 는 컬럼 이름과 겹친다. 겹치면 PostgreSQL 이
--    컬럼을 우선 집어 `where n.pnu = n.pnu`(= 전 국토)가 된다(결정 0041 로 지운 옛 list_price_bands 와
--    같은 함정).
create or replace function list_base_prices(p_pnu text)
returns table (
  floor_no             smallint,
  median_price_per_m2  numeric,
  ho_cnt               int,
  notice_date          date
)
language plpgsql
stable
security definer
set search_path = public
as $$
declare
  -- ⛔ **파라미터를 그대로 쓰지 말 것.** 서명은 text 인데 pnu 컬럼은 char(19) 다.
  --    `char컬럼 = text파라미터` 는 컬럼 쪽이 text 로 캐스트돼 **인덱스가 통째로 무력해진다**
  --    (2026-08-16b 라이브 실측: 459.8ms ↔ 0.796ms). 서명은 text 로 두고(PostgREST 가 보내는
  --    값이 text 다) 안에서 char(19) 로 받아 쓴다.
  v_pnu  char(19) := p_pnu;
  v_date date;
begin
  -- ⛔ **`+ 0` 을 빼지 말 것**(2027-01-01a). 답은 같지만, 빼면 호가 많은 필지에서 idx_nts_notice(전국을
  --    고시일 역순으로) 를 골라 약 200만 줄을 버린다 — 라이브 실측 19~25초라 화면 제한 3초에 걸려 칸이 통째로
  --    빈다. 칸을 식으로 감싸면 그 색인으로 최댓값을 찾을 수 없어 idx_nts_pnu 로 간다(2~15ms).
  select max(n.notice_date + 0) into v_date
    from nts_base_price n
   where n.pnu = v_pnu and n.kind = '상가';

  -- 이 필지에 상가 기준시가가 없다 = 줄 0개. 빈 목록과 "0원"은 다른 말이다.
  if v_date is null then
    return;
  end if;

  return query
    select n.floor_no,
           -- percentile_cont 는 numeric 을 double precision 으로 받아 계산한다. 고시가격은
           -- 원 단위 정수이므로 소수점을 남길 이유가 없어 되돌릴 때 반올림한다.
           round(percentile_cont(0.5) within group (order by n.price_per_m2)::numeric, 0),
           count(*)::int,
           v_date
      from nts_base_price n
     where n.pnu = v_pnu
       and n.kind = '상가'
       -- ⛔ 여기 `+ 0` 도 빼지 말 것 — 새 고시일을 통째로 넣은 직후 통계가 낡으면 「그 날짜는 거의 없다」고 어림해
       --    idx_nts_notice 로 새 해 전체를 읽는다(80만 줄 시험 창고에서 2~5ms → 190~250ms).
       and n.notice_date + 0 = v_date
       and n.price_per_m2 is not null
     group by n.floor_no
     -- 위층이 먼저 — 층별 스택 화면과 같은 순서(높은 층이 위).
     order by n.floor_no desc nulls last;
end;
$$;

comment on function list_base_prices(text) is
  '이 필지의 층별 국세청 기준시가 — 층, ㎡당 고시가격 중앙값, 호실 수, 고시일자. '
  '⛔ 종류가 ''상가''인 호실만 센다(오피스텔은 주거 가격이라 섞으면 상가 값이 끌려간다). '
  '⛔ 그 필지의 가장 최근 고시일자 한 해만 본다. 값이 없으면 줄이 없다(0 을 만들지 않는다).';

-- ⚠️ create or replace 는 권한을 유지하지만, 대시보드가 같은 함수를 다시 만들면
--    Supabase 기본 권한이 anon 을 자동으로 붙인다. 만든 자리에서 다시 닫는다.
revoke all on function list_base_prices(text) from public, anon, authenticated;

-- 화면이 실제로 부르는 것. public 은 REST 노출에서 빠져 있어(2026-08-24 옛 문 닫기)
-- api 쪽에 통과 함수가 없으면 화면에서 못 부른다.
create or replace function api.list_base_prices(p_pnu text)
returns table (
  floor_no             smallint,
  median_price_per_m2  numeric,
  ho_cnt               int,
  notice_date          date
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.list_base_prices(p_pnu) $$;

revoke all on function api.list_base_prices(text) from public, anon, authenticated;
grant execute on function api.list_base_prices(text) to anon, authenticated;

-- ⛔ public.list_base_prices 는 끝까지 닫아 둔다 — 통과 함수가 security definer 라
--    소유자 권한으로 부르므로 anon 에게 열 필요가 없다.

-- 안 알리면 새 스키마 캐시가 다음 재시작까지 안 잡혀 404 가 난다.
notify pgrst, 'reload schema';

-- =====================================================================
-- LH 상가 공고 알림판 (2026-08-28a)
-- =====================================================================
-- LH 가 내는 분양·임대 **상가** 공고를 받아 두고, 지금 살아 있는 것만 화면에 보여 준다
-- (포털 lhLeaseNoticeInfo1 · UPP_AIS_TP_CD='22'). 1년 창 실측 531건(전체 2,913건 중,
-- 2026-08-28). 상세한 실측 근거·버린 선택지는
-- supabase/migrations/2026-08-28a_lh_notice.sql 머리말 참조.
--
-- ⛔ **마감된 공고를 지우지 않는다** — 숨기는 일은 읽는 함수가 한다. 지우면 "이 지역에
--    상가 공고가 얼마나 자주 뜨는가"를 나중에 셀 수 없고, 그 값은 다른 어떤 자료로도
--    못 만든다.
-- ⛔ **호실 목록·가격 칸이 없다** — 같은 기관의 공급정보 API 가 상가 공고에는 빈 응답을
--    준다(2026-08-27 실측 2건). 상세는 dtl_url(LH 공고문)로 보낸다.
-- ⚠️ '전국' 공고(531건 중 59건)는 지역이 없는 게 아니라 **모든 지역**이라, NULL 이 아니라
--    is_nationwide 로 담는다 — 그러지 않으면 어느 지역에서도 안 보인다.
create table if not exists lh_notice (
  -- LH 공고 식별자. **숫자가 아니다** — '0000061158'·'BN-0001342'·'LN-…' 가 섞여 있다.
  pan_id         text primary key,
  pan_nm         text not null,
  -- 종류: 코드 · 화면용 짧은 이름 · **원문 이름**을 다 남긴다. 짧은 이름은 우리가 지은
  -- 말이라, 원문이 없으면 LH 가 종류를 늘렸을 때 대조할 근거가 사라진다.
  -- 실측 4종: 23 분양ㆍ(구)임대상가(입찰) / 24 임대상가(추첨) / 43 임대상가(입찰) /
  --           38 임대상가(공모ㆍ심사)
  kind_cd        text not null,
  kind_nm        text not null,
  kind_nm_src    text not null,
  spl_inf_tp_cd  text,                  -- 공급정보 구분코드(220·221·223·224)
  cnp_nm         text,                  -- LH 가 적어 준 지역 이름 그대로('경기도'·'전국')
  sido_code      char(2),               -- 우리 시도코드로 옮긴 것. 못 옮겼으면 NULL(수집기가 경고)
  is_nationwide  boolean not null default false,
  -- ⛔ 상태에 CHECK 를 걸지 않는다 — LH 가 새 상태를 쓰는 날 수집이 통째로 멈춘다.
  --    실측 5종(접수마감·상담요청·공고중·정정공고중·접수중).
  pan_ss         text,
  notice_date    date,                  -- 원본 '2026.08.27' 을 날짜로. 비어 있을 수 있다
  close_date     date,
  dtl_url        text,
  collected_at   timestamptz not null default now()
);

comment on table lh_notice is
  'LH 분양·임대 상가 공고 목록(포털 lhLeaseNoticeInfo1, UPP_AIS_TP_CD=22 만). '
  '⛔ 마감된 공고도 지우지 않는다 — 숨기는 일은 list_lh_notices() 가 한다. '
  '⛔ anon 에게 통째로 닫혀 있고 list_lh_notices() 로만 읽는다. '
  '⛔ 호실 목록·가격은 없다(공급정보 API 가 상가에는 빈 응답 — 2026-08-27 실측).';
comment on column lh_notice.pan_id is
  'LH 공고 식별자. 숫자가 아니다 — ''0000061158''·''BN-0001342''·''LN-…'' 가 섞여 있다.';
comment on column lh_notice.sido_code is
  '시도 2자리. LH 지역명을 옮긴 값이며 옮기지 못했으면 NULL(수집기가 경고한다). '
  '''전국''은 NULL 이 아니라 is_nationwide=true 로 담는다.';
comment on column lh_notice.kind_nm_src is
  'LH 원문 종류명. kind_nm 은 화면용으로 우리가 줄인 말이라, 원문이 있어야 나중에 '
  'LH 가 종류를 늘렸을 때 대조할 수 있다.';

create index if not exists idx_lh_notice_close on lh_notice (close_date);
create index if not exists idx_lh_notice_sido on lh_notice (sido_code);

alter table lh_notice enable row level security;

-- ⛔ 위쪽의 `revoke all on all tables in schema public` 은 그 줄을 지날 때의 표만 닫는
--    일회성 명령이라 여기서 만든 표에는 안 걸린다. 만든 자리에서 다시 닫는다.
revoke all on lh_notice from public, anon, authenticated;

-- ── list_lh_notices — 이 지역에서 지금 살아 있는 공고 ─────────────────────────
-- ⛔ 마감 지난 것을 여기서 뺀다(창고에는 남는다). 화면이 스스로 거르게 두면 언젠가 한
--    화면이 그 규칙을 빠뜨리고, 그날 사용자는 끝난 공고를 보고 헛걸음한다.
-- ⛔ 마감일을 **모르는** 공고(NULL)는 빼지 않는다 — 모른다고 숨기면 살아 있는 공고가
--    조용히 사라진다. 정렬에서 맨 뒤로 보낸다.
-- ⛔ **본문을 여기서 손보지 말 것 — 마이그레이션이 정본이다.**
--    함수 본문 주석은 `pg_proc.prosrc` 에 그대로 실려 **라이브에서 읽힌다.** 즉 여기서
--    주석 한 줄만 다듬어도 그 순간 정본↔라이브가 어긋난다(2026-09-01 2차 검증에서 실제로
--    5줄이 어긋나 있었다 — 드리프트를 잡겠다는 작업이 같은 드리프트를 남긴 것이다).
--    아래 블록은 `supabase/migrations/2026-09-05c_lh_fold_and_dedupe.sql` 에서 **글자 그대로**
--    복사한 것이고, tests/test_schema_function_drift.py 가 그 일치를 지킨다.
--    바꿀 일이 생기면 **새 마이그레이션 파일**을 만들고 그 본문을 여기 복사한다.
--
-- 배경 설명(본문에 넣으면 라이브와 어긋나므로 여기 둔다):
--  · 시간축: now()(timestamptz) → at time zone 'Asia/Seoul'(서울 벽시계) → ::date(서울
--    달력 날짜). 이 DB 의 TimeZone 은 UTC 이고 어느 롤에도 재정의가 없다(실측).
--    STABLE 이라 idx_lh_notice_close 를 그대로 탄다. 마이그레이션 2026-09-01a.
--  · 2026-09-01c: 본문 주석이 "NULL 마감일은 여전히 뺀다"로 적혀 **코드와 반대말**을
--    하고 있었다(코드는 남긴다). 01a 를 제자리에서 고치지 않고 새 파일로 정정했다 —
--    그 문구가 라이브 prosrc 에 그대로 있어 01a 는 그 시점 라이브를 정확히 재현하기 때문.
--  · 2026-09-01d: '접수마감'은 마감일과 무관하게 뺀다. 이 표는 pan_ss 에 CHECK 를 안 걸어
--    두었으므로 **허용 목록**으로 바꾸면 새 상태가 오는 날 살아 있는 공고가 통째로 사라진다.
--  · 2026-09-05c: 칸 둘(is_nationwide·dup_cnt)을 함께 준다. is_nationwide 는 **LH 가 지역을
--    '전국'이라 적었다**는 뜻이고(수집기 map_sido 실측 — 빈 칸은 false 다), 화면은 그 줄들을
--    접어 두되 **제목으로 지역을 추측하지 않는다**(결재 ①). dup_cnt 는 대괄호 표시·공백을
--    지운 제목이 같은 줄이 몇이었나이며, 그중 최신 한 줄만 나간다(결재 ②). 상한 200 은
--    형제 list_district_buildings 와 같은 자릿수다(상한 없는 목록 함수는 자료가 늘 때 위험).
create or replace function list_lh_notices(p_sido text)
returns table (
  pan_id        text,
  pan_nm        text,
  kind_nm       text,
  pan_ss        text,
  notice_date   date,
  close_date    date,
  dtl_url       text,
  collected_at  timestamptz,
  is_nationwide boolean,
  dup_cnt       int
)
language plpgsql
stable
security definer
set search_path = public
as $$
declare
  -- ⛔ 파라미터를 그대로 쓰지 않는다 — 서명은 text 인데 컬럼은 char(2) 라, 그대로 비교하면
  --    컬럼 쪽이 캐스트돼 인덱스가 무력해진다(2026-08-16b 와 같은 함정).
  -- ⚠️ 앞 2자리만 쓴다 — 화면의 지역 고르개는 시군구 코드(11680)를 들고 있다.
  v_sido char(2) := nullif(left(btrim(coalesce(p_sido, '')), 2), '');
begin
  return query
    with alive as (
      -- ⛔ kind_cd 는 화면에 안 나가지만 **묶는 열쇠의 절반**이라 여기서 함께 든다
      --    (아래 partition 참조). 빼면 분양과 임대가 한 줄로 합쳐진다.
      select n.pan_id, n.pan_nm, n.kind_nm, n.kind_cd, n.pan_ss,
             n.notice_date, n.close_date, n.dtl_url, n.collected_at, n.is_nationwide,
             -- ⛔ 같은 공고를 묶는 열쇠(2026-09-05c). **대괄호 표시와 공백을 둘 다** 지운다 —
             --    재게시는 `[정정공고]` 가 붙거나 띄어쓰기가 달라지는 두 가지로 흔들려서,
             --    하나만 지우면 라이브에서 60·62 가 나왔다(둘 다 지우면 59 — 2026-09-01 실측).
             -- ⛔ 여기서 제목을 더 뭉개지 말 것 — 열쇠가 헐거워지면 **서로 다른 공고가 합쳐져**
             --    사용자가 못 보는 공고가 생긴다(여러 줄로 세는 것보다 나쁘다).
             regexp_replace(n.pan_nm, '\[[^]]*\]|\s+', '', 'g') as norm_key
        from lh_notice n
       where ((v_sido is not null and n.sido_code = v_sido) or n.is_nationwide)
         -- ⛔ `current_date` 로 되돌리지 말 것 — 이 DB 는 UTC 라 한국 새벽에 끝난 공고가
         --    아침 9시까지 남는다(2026-09-01a 머리말).
         -- ⛔ 마감일을 **모르는** 것(NULL)은 이 판정에서 **제외한다 = 그대로 남긴다.**
         --    모른다 ≠ 끝났다 — 모른다고 숨기면 살아 있는 공고가 조용히 사라진다.
         and (n.close_date is null or n.close_date >= (now() at time zone 'Asia/Seoul')::date)
         -- ⛔ LH 가 **끝났다고 적어 준 것**은 마감일과 무관하게 뺀다(2026-09-01d).
         --    마감일이 먼 미래로 적힌 공고는 날짜 필터가 원리적으로 못 거른다 —
         --    실측으로 '접수마감'인데 마감일 2028-12-31 인 것이 2건 있었고 하나는 [취소공고]다.
         -- ⛔ **허용 목록으로 바꾸지 말 것** — 새 상태가 생기는 날 살아 있는 공고가 통째로
         --    사라진다(표 정의가 CHECK 를 안 건 것과 같은 이유). 모르는 상태는 통과시킨다.
         and (n.pan_ss is null or n.pan_ss <> '접수마감')
    ),
    ranked as (
      -- 같은 열쇠(**종류 + 정규화 제목**) 안에서 **최신 한 줄만** 남긴다(rn=1). 최신은
      -- 공고일 → 받아 둔 시각 → pan_id 순으로 정한다 — 마지막 pan_id 까지 두는 것은
      -- 같은 질문에 매번 같은 답이 나오게 하기 위해서다(정렬 기준이 부족하면 흔들린다).
      -- ⛔ 종류(kind_cd)를 partition 에서 빼지 말 것 — 분양과 임대는 제목이 같아도 다른
      --    물건이라 합치면 하나가 화면에서 사라진다(창고 전체 실측 417 vs 419 = 2쌍).
      -- dup_cnt = **나 말고 몇 줄이 더 있었나**(0 이면 재게시 없음). 화면은 이 값이 있을
      -- 때만 "정정·재게시 N회"를 적는다.
      select a.*,
             row_number() over (partition by a.kind_cd, a.norm_key
                                    order by a.notice_date desc nulls last,
                                             a.collected_at desc,
                                             a.pan_id desc) as rn,
             (count(*) over (partition by a.kind_cd, a.norm_key) - 1)::int as dup_cnt
        from alive a
    )
    -- ⚠️ 바깥 별칭을 `n` 으로 둔다 — 아래 정렬이 `n.close_date` 로 읽혀야 마감 임박순 가드
    --    (tests/test_lh_notice_migration.py)가 옛 판들과 **같은 글자**로 이 함수를 지킨다.
    select n.pan_id, n.pan_nm, n.kind_nm, n.pan_ss,
           n.notice_date, n.close_date, n.dtl_url, n.collected_at,
           n.is_nationwide, n.dup_cnt
      from ranked n
     where n.rn = 1
     order by n.close_date asc nulls last, n.notice_date desc nulls last, n.pan_id
     -- ⛔ 상한을 없애지 말 것(2026-09-05c) — 형제 list_district_buildings 와 같은 자릿수다.
     --    닿으면 조용히 잘리는 쪽은 마감이 먼 것·마감일 미상이다. 닿기 시작하면 상한을
     --    늘릴 게 아니라 페이지를 만들 때다.
     limit 200;
end;
$$;

-- ⛔ 이 코멘트는 라이브·마이그레이션과 **글자 그대로 같아야 한다.** 2026-09-01a 가 본문만
--    정본에 옮기고 코멘트를 빠뜨려, **드리프트를 잡는 작업이 새 드리프트를 만들었다**
--    (라이브 195자 vs 정본 2문장 — 같은 날 적대검증에서 잡혔다). 회귀 가드는
--    tests/test_lh_notice_migration.py 의 코멘트 대조 시험이다.
comment on function list_lh_notices(text) is
  '이 지역에서 지금 살아 있는 LH 상가 공고(마감 지난 것은 뺀다 — 창고에는 남아 있다). '
  '''전국'' 공고는 어느 지역을 골라도 함께 나온다. 시군구 코드를 넘겨도 앞 2자리로 본다. '
  '⛔ 마감 판정은 **한국 날짜**다(2026-09-01a) — DB 세션이 UTC 라 current_date 를 쓰면 '
  '한국 새벽 0~9시에 어제 끝난 공고가 남는다. '
  '⛔ LH 가 ''접수마감''이라 적은 것은 마감일과 무관하게 뺀다(2026-09-01d) — '
  '마감일이 먼 미래인 공고는 날짜만으로는 영영 못 거른다. '
  '⛔ is_nationwide 는 **LH 가 지역을 ''전국''이라 적었다**는 뜻이다(칸이 빈 것이 아니다) — '
  '화면은 그 줄들을 접어 두고 제목으로 지역을 추측하지 않는다(2026-09-05c). '
  '⛔ **종류가 같고** 대괄호 표시·공백을 지운 제목이 같으면 **최신 한 줄만** 주고 dup_cnt 로 나머지 수를 '
  '알린다(2026-09-05c) — 재게시는 새 pan_id 를 받아 같은 물건이 여러 줄이 된다. '
  '⛔ 200건에서 끊는다(2026-09-05c) — 상한 없는 목록은 자료가 늘 때 창고·화면을 함께 끈다.';

revoke all on function list_lh_notices(text) from public, anon, authenticated;

create or replace function api.list_lh_notices(p_sido text)
returns table (
  pan_id        text,
  pan_nm        text,
  kind_nm       text,
  pan_ss        text,
  notice_date   date,
  close_date    date,
  dtl_url       text,
  collected_at  timestamptz,
  is_nationwide boolean,
  dup_cnt       int
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.list_lh_notices(p_sido) $$;

revoke all on function api.list_lh_notices(text) from public, anon, authenticated;
grant execute on function api.list_lh_notices(text) to anon, authenticated;

-- ⛔ public.list_lh_notices 는 끝까지 닫아 둔다 — 통과 함수가 security definer 다.

-- 안 알리면 새 스키마 캐시가 다음 재시작까지 안 잡혀 404 가 난다.
notify pgrst, 'reload schema';

-- =====================================================================
-- 건축인허가 — 곧 올라오는 건물 (2026-08-28b)
-- =====================================================================
-- 건축 허가를 받았지만 **아직 사용승인이 안 난** 건물이다(건축HUB 분류 01·opnTaskCd 0101,
-- 전국·월간). 한 줄에 허가일·착공일·사용승인일이 같이 있어서 **사용승인일이 빈 칸이면
-- 아직 안 지어진 건물**이라는 뜻이 된다. 2026-07 판 실측: 원본 6,498,901행 → 적재 대상
-- 556,527행(그중 착공 61,332). 실측 근거·버린 선택지는
-- supabase/migrations/2026-08-28b_arch_permit.sql 머리말 참조.
--
-- ⚠️ **월 1회 수동 갱신**이고, 원본은 건축HUB 에 최근 3개월치만 남는다 — 받은 zip 은
--    `python scripts/backup_raw.py` 로 백업할 것(절대 규칙 6 과 같은 이유).
-- ⛔ **PK 가 두 칸인 이유**: 같은 허가건이 달마다 다시 나오므로, 한 칸짜리 PK 로 두면
--    다음 달 적재가 PK 충돌로 통째로 실패한다(적재는 새 달을 **먼저 넣고** 관문을 통과한 뒤에
--    옛 달을 지우므로, 적재 도중엔 두 달이 함께 있다). 읽는 함수는 가장 최근 기준월만 본다.
-- ⛔ **mgm_pmsrgst_pk 는 text 다** — 22자리 값이 있어 bigint 를 넘친다(원본도 VARCHAR(33)).
-- ⛔ 용도로 거르지 않고 다 담는다 — 무엇을 상가로 볼지는 읽는 함수 한 곳에서만 정한다.
create table if not exists arch_permit (
  -- 관리_허가대장_PK. **숫자로 담지 않는다** — 22자리가 있어 bigint 를 넘는다.
  mgm_pmsrgst_pk  text      not null,
  -- 기준월(YYYYMM). 적재가 새 달을 넣은 뒤 옛 달을 지워 표는 평소 한 달분이다(옛 파일을 잘못
  -- 넣으면 다음 적재 때까지 두 달 · 2026-09-27).
  -- 읽는 함수는 가장 최근 한 벌만 본다.
  loaded_ym       char(6)   not null,
  -- 조립 실패(블록·특수지번 등)를 **버리지 않고** 담기 위해 NULL 을 허용한다.
  pnu             char(19),
  sigungu_cd      char(5),
  plat_plc        text,                   -- 대지 위치(지번 주소 원문)
  arch_gb_nm      text,                   -- 신축·증축·개축 …
  main_purps_cd   text,                   -- 주용도 코드(5자리). 앞 두 글자가 대분류다
  main_purps_nm   text,
  tot_area        numeric(19,9),          -- 연면적(㎡)
  arch_pms_day    date      not null,     -- 필터가 유효한 최근 날짜만 통과시킨다
  real_stcns_day  date,                   -- 실제 착공일. 있으면 **땅을 파기 시작한 것**
  -- 담는 행은 전부 NULL 이다(그것이 곧 '미준공'이다). 적재 SQL 이 다시 확인한다.
  use_apr_day     date,
  crtn_day        date,                   -- 원본 생성일자
  created_at      timestamptz default now(),
  primary key (mgm_pmsrgst_pk, loaded_ym)
);

comment on table arch_permit is
  '건축인허가 기본개요 중 **아직 사용승인이 안 난 최근 허가분**(건축HUB 분류 01·0101, 전국 월간). '
  '2026-07 판 실측 556,527행(원본 6,498,901행에서). 적재가 새 달을 넣고 관문을 통과한 뒤 옛 달을 '
  '지워 표는 평소 한 달분이다(옛 파일을 잘못 넣으면 다음 적재 때까지 두 달 · 2026-09-27). 읽는 함수는 가장 최근 기준월만 본다. ⛔ anon 에게 통째로 닫혀 있고 count_nearby_permits() 로만 읽는다 — '
  '그것도 개수만 나간다(건물 주소·이름은 한 글자도 안 나간다). '
  '⚠️ 원본은 건축HUB 에 최근 3개월치만 남는다 — 받은 zip 은 backup_raw.py 로 백업할 것.';
comment on column arch_permit.mgm_pmsrgst_pk is
  '관리 허가대장 PK. **text 다** — 22자리 값이 있어 bigint 를 넘친다(원본도 VARCHAR(33)).';
comment on column arch_permit.loaded_ym is
  '원본 파일의 기준월(YYYYMM). 같은 허가건이 달마다 다시 나오므로 PK 의 한 칸이다 — '
  '한 칸짜리 PK 로 두면 다음 달 적재가 PK 충돌로 통째로 실패한다.';
comment on column arch_permit.use_apr_day is
  '사용승인일. 이 표에서는 **항상 NULL** 이다(그것이 곧 미준공이라는 뜻) — 값이 생기면 '
  '적재 관문이 통째로 되돌린다.';
comment on column arch_permit.real_stcns_day is
  '실제 착공일. 있으면 이미 공사가 시작된 것이라 "곧"이 더 가깝다는 뜻이다.';

-- 읽는 길은 "이 필지들 중 상가 미준공 몇 곳"뿐이다. 그래서 pnu 로 찾고, 세는 데 필요한
-- 칸을 **include 로 함께 실어** 힙에 안 가게 한다(idx_ub_pnu_cat 과 같은 처방).
-- ⛔ include 다섯 칸을 지우지 말 것 — 지워도 **에러는 안 나고 느려지기만 한다**.
--    arch_pms_day 는 2026-09-27e 에 더했다(읽는 함수가 '2년 넘게 미착공'을 세려고 허가일을
--    꺼내는데 include 에 없어 행마다 힙에 갔다 — Index Scan 58쪽 실측).
create index if not exists idx_arch_permit_pnu on arch_permit (pnu)
  include (loaded_ym, use_apr_day, main_purps_cd, real_stcns_day, arch_pms_day);

-- 같은 기준월을 다시 넣을 때(월 1회 갱신) 지우는 자리. 55만 행을 전수 훑지 않게 한다.
create index if not exists idx_arch_permit_ym on arch_permit (loaded_ym);

alter table arch_permit enable row level security;

-- ⛔ 위쪽의 `revoke all on all tables in schema public` 은 그 줄을 지날 때의 표만 닫는
--    일회성 명령이라 여기서 만든 표에는 안 걸린다. 만든 자리에서 다시 닫는다.
revoke all on arch_permit from public, anon, authenticated;

-- ── count_nearby_permits — 둘레에 곧 올라올 상가 건물이 몇 곳인가 ─────────────
-- 한 줄만 돌려준다: 전체 곳수 · 그중 이미 착공한 곳수 · 그중 2년 넘게 착공
-- 기록이 없는 곳수(2026-09-05b) · 어느 달 자료인가.
--
-- 무엇을 '상가'로 보나 (2026-07 판 적재 대상 556,527행 실측 분포가 근거다):
--   03 제1종근린생활 24,952 · 04 제2종근린생활 39,882 · 07 판매 1,617 · 14 업무 5,967
--   = 72,419곳(적재 대상의 13.0%). 앞 두 글자로 보므로 `04005 제조업소` 같은 하위 코드도
--   저절로 따라온다.
-- 일부러 뺀 것: 15 숙박·16 위락·27 관광휴게(상가 축이 아니다) · 17 공장·18 창고(산업물류) ·
--   01·02 주택(주거) · **주용도가 빈 값 389,822행(70%)**(모르는 것을 상가라고 부르지 않는다 —
--   세면 화면 숫자가 대여섯 배로 부푼다).
--
-- ⛔ 좌표가 없으면 **줄을 아예 안 돌려준다**. 0 을 돌려주면 "둘레에 아무것도 안 생긴다"는
--    단정이 되는데 사실은 모르는 것이다(list_industry_mix 와 같은 원칙).
create or replace function count_nearby_permits(p_pnu text)
returns table (
  total_cnt    int,
  started_cnt  int,
  stale_cnt    int,
  base_ym      text
)
language plpgsql
stable
security definer
set search_path = public
as $$
declare
  -- ⛔ **파라미터를 그대로 쓰지 말 것.** 서명은 text 인데 pnu 컬럼은 char(19) 다.
  --    `char컬럼 = text파라미터` 는 컬럼 쪽이 캐스트돼 **인덱스가 통째로 무력해진다**
  --    (2026-08-16b 라이브 실측: 459.8ms ↔ 0.796ms).
  v_pnu char(19) := p_pnu;
  v_ym  char(6);
  -- 기준월의 **말일**. '2년 넘게 미착공'을 재는 자다 — 오늘이 아니라 **자료가
  -- 말하는 시점**이다. 이 표는 그 달의 상태를 찍은 것이라, 오늘로 재면 자료가
  -- 보지 못한 시간까지 섞어 세게 된다.
  v_month_end date;
begin
  select max(a.loaded_ym) into v_ym from arch_permit a;
  -- 아직 한 번도 안 담았다 = 줄 0개. "0곳"과 "모른다"는 다른 말이다.
  if v_ym is null then
    return;
  end if;
  v_month_end := (to_date(v_ym, 'YYYYMM') + interval '1 month' - interval '1 day')::date;

  return query
    with me as (
      select p.geom::geography as gg
        from parcel p
       where p.pnu = v_pnu and p.geom is not null
    ),
    near as (
      -- ⚠️ char(19)[] 이라야 한다. text[] 로 두면 배열 조건이 인덱스 안으로 못 들어가
      --    힙 필터로 밀린다(list_industry_mix 주석의 실측과 같은 병).
      -- 마지막 인자 false = 구면으로 잰다. 형제 함수들과 같은 자를 쓴다.
      select coalesce(array_agg(p.pnu), '{}'::char(19)[]) as pnus
        from parcel p cross join me
       where p.geom is not null
         and st_dwithin(p.geom::geography, me.gg, 500, false)
    ),
    hit as (
      -- ⛔ 허가일은 **세는 데만** 쓴다. 밖으로 나가는 것은 여전히 개수뿐이다.
      select a.real_stcns_day, a.arch_pms_day
        from arch_permit a cross join near
       where a.pnu = any(near.pnus)
         and a.loaded_ym = v_ym
         -- 표에는 미준공만 담기지만 규칙을 한 군데에만 두지 않는다 — 언젠가 누가 완공분까지
         -- 담기로 해도 이 화면은 계속 '곧 올라올 것'만 말해야 한다.
         and a.use_apr_day is null
         and left(a.main_purps_cd, 2) = any(array['03', '04', '07', '14'])
    )
    select (select count(*) from hit)::int,
           (select count(*) from hit where hit.real_stcns_day is not null)::int,
           -- ⛔ **재는 자는 기준월의 말일이다 — 오늘이 아니다.** 자료가 그 달
           --    상태라, 오늘로 재면 자료가 보지 못한 시간까지 섞어 세게 된다.
           -- ⛔ **빼는 수가 아니다.** 위 전체 곳수 안에 들어 있는 부분집합이다.
           -- ⛔ **'실효됐다'가 아니다.** 원본에 실효 칸이 아예 없어, 우리가 아는
           --    것은 '그 달 자료에 착공 기록이 없다'까지다(사장님 결재 2026-09-05).
           --    부등호도 **넘는 것만** 센다 — 딱 2년은 아직 아니다.
           (select count(*) from hit
             where hit.real_stcns_day is null
               and hit.arch_pms_day < (v_month_end - interval '2 years')::date)::int,
           v_ym::text
     where exists (select 1 from me);
end;
$$;

comment on function count_nearby_permits(text) is
  '이 필지에서 반경 500m 안에 **곧 올라올 상가 건물**이 몇 곳인가 — 전체 곳수, 그중 이미 '
  '착공한 곳수, 자료의 기준월. 대상은 사용승인이 안 난 최근(2023-01-01 이후) 허가분 중 '
  '주용도 대분류가 03(1종근생)·04(2종근생)·07(판매)·14(업무)인 것뿐이다. '
  '⛔ 주용도가 빈 값인 허가는 세지 않는다(모르는 것을 상가라고 부르지 않는다). '
  '⛔ 필지 좌표가 없으면 줄을 아예 안 돌려준다 — 0 곳과 "모른다"는 다른 말이다. '
  'security definer — arch_permit·parcel 이 anon 에게 닫혀 있어 소유자 권한으로 대신 읽는다. '
  '**나가는 것은 개수와 기준월뿐이다 — 건물 주소·이름은 한 글자도 안 나간다.** '
  '2026-09-05b: stale_cnt = 그중 **기준월 말일 기준으로 허가 후 2년 넘게 착공 기록이 '
  '없는** 곳수(전체 곳수 안에 들어 있는 부분집합이다). ⛔ "허가가 실효됐다"는 뜻이 '
  '아니다 — 원본에 실효 칸이 없어 단정하지 않는다.';

revoke all on function count_nearby_permits(text) from public, anon, authenticated;

create or replace function api.count_nearby_permits(p_pnu text)
returns table (
  total_cnt    int,
  started_cnt  int,
  stale_cnt    int,
  base_ym      text
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.count_nearby_permits(p_pnu) $$;

revoke all on function api.count_nearby_permits(text) from public, anon, authenticated;
grant execute on function api.count_nearby_permits(text) to anon, authenticated;

-- ⛔ public.count_nearby_permits 는 끝까지 닫아 둔다 — 통과 함수가 security definer 다.

-- =====================================================================
-- 함수: list_rent_stats — 이 땅이 속한 상권의 임대 조사값 (2026-08-31a · 결정 0024)
--   2026-10-04a(결정 0031): 돌려주는 칸 끝에 income_yield_rate · floor_rent 를 더했다
--   (칸이 바뀌어 api 쌍둥이부터 지우고 다시 만들었다 — 마이그레이션 머리말 참조).
--   2026-12-14a(#422): 한 상권·한 종류 안에서 그 상권 줄들의 최신 분기보다 낡은 줄은 내지 않는다
--   (돌려주는 칸·서명은 그대로 — 아래 「왜 낡은 줄을 빼나」).
-- =====================================================================
-- `rent_stat` 은 2026-08-09 에 7,232행이 들어왔는데 **읽는 코드가 0줄**이었다. 이 함수
-- 하나가 층별 화면의 여섯 번째 카드를 먹인다.
--
-- ⛔ **역산하지 않는다.** 절대 규칙 5(결정 0031 로 개정)대로 부동산원이 공표한 값만 나른다 —
--    층별 임대료도 부동산원이 층 구간마다 공표한 값이라 그대로 나간다(floor_rent).
--    이 함수는 조사값을 **그대로** 나른다 — 곱하지도, 나누지도, 층으로 펴지도 않는다.
--    그래서 나가는 값에 `floor_util_ratio` 가 없다(있으면 화면이 언젠가 곱하게 된다).
--
-- ## 왜 상권을 거쳐 가나
--
-- rent_stat 의 지역 축은 시군구가 아니라 **상권**이다(같은 강남 안에서도 상권마다 값이
-- 다르다). 그래서 필지 → 상권(공간) → district_rone_map(이름) → rent_stat 으로 두 번
-- 건너간다. 이을 근거가 없으면 **줄이 아예 없다** — 시·도 평균으로 메우지 않는다.
-- 부동산원 표본이 닿지 않는 자리가 실제로 훨씬 많고(전국 상권 중 조사 대상은 일부다),
-- 그 자리에 상위 평균을 적으면 조사하지 않은 곳을 조사한 것처럼 말하게 된다.
--
-- ## 왜 (경로, 종류)마다 최신 분기를 따로 고르나
--
-- 전체 최신 분기 하나로 잘라 내면, 그 분기에 그 종류의 표본이 없는 상권에서 **그 종류가
-- 통째로 사라진다**(사용자에게는 "오피스는 조사 안 하는 동네"로 보인다). 줄마다 분기를
-- 함께 내보내므로 화면은 각 줄이 언제 것인지 정직하게 적을 수 있다.
--
-- ⚠️ 한 상권이 R-ONE 경로를 **둘까지** 가진다(district_rone_map 의 PK 가 복합인 이유 —
--    부동산원이 bld_type 마다 서울 권역 분할을 달리한다). 그래서 조인이 상권당 여러 줄을
--    낼 수 있고, 그 줄들은 **서로 다른 조사구역의 값**이다 — 화면이 조사구역 이름을 함께
--    적어야 사람이 그 사실을 알 수 있다.
--
-- ## 왜 낡은 줄을 빼나 (2026-12-14a · #422)
--
-- 부동산원이 2026Q3 에 오피스 상권을 다시 나눠(`서울>여의도마포>여의도` → `서울>여의도지역>여의도`
-- 등) 옛 이름은 2026Q2 에서 멈추고 새 이름이 이어 간다. 짝 표가 한 상권에 옛·새 이름을 둘 다
-- 이으면 (조사구역, 종류)마다 최신 줄을 고르는 것만으로는 그 상권의 오피스 줄이 **둘**(옛 2분기 +
-- 새 3분기) 나가고, 화면 날짜 줄에 「(오피스 2026년 2분기)」가 남는다. 그래서 **(상권, 종류)마다
-- 그 상권 줄들의 최신 분기**보다 낡은 줄은 내지 않는다.
--   · 같은 최신 분기의 여러 조사구역 줄은 **그대로 다** 낸다 — 위 ⚠️ 대로 서로 다른 조사구역의 값이다.
--   · 옛 이름밖에 없는 상권(짝 못 지은 곳)은 그 줄이 곧 최신이라 그대로 남는다 — 2분기 값을 사실대로 보인다.
--   · 상권(district_id) 단위로 고른다 — 조사구역 단위로 고르면 낡은 줄이 그대로 남고(latest 가 이미
--     조사구역마다 최신이다), 종류만으로 고르면 한 필지가 든 다른 상권의 줄이 서로를 지운다.
-- ⛔ 종류(bld_type)끼리 더하거나 평균 내지 않는다 — 모집단이 다른 네 조사다.
-- ⚠️ `rent_stat` 에는 region_nm 인덱스가 없지만 표가 7,232행뿐이라 그대로 훑는다.
--    표가 자릿수 단위로 커지면 그때 인덱스를 만든다(지금 만들면 쓰지도 않을 것을 지킨다).
-- ⛔ `p_pnu::char(19)` 캐스트를 지우지 말 것 — 컬럼이 char(19) 라 text 와 견주면 **컬럼 쪽**이
--    캐스트돼 인덱스가 통째로 죽는다(2026-08-16b 실측 459.8ms↔0.796ms).
create or replace function list_rent_stats(p_pnu text)
returns table (
  district_nm       text,
  rone_region_nm    text,
  bld_type          text,
  quarter           text,
  vacancy_rate      numeric,
  rent_per_m2       numeric,
  yield_rate        numeric,
  income_yield_rate numeric,
  floor_rent        jsonb
)
language sql
stable
security definer
set search_path = public
as $$
  with me as (
    -- 좌표가 없으면 아예 답하지 않는다. 여기를 열어 두면 빈손이 "이 자리는 조사 대상이
    -- 아니다"라는 **단정**으로 새어 나간다(list_building_districts 와 같은 원칙).
    select p.geom as g
    from parcel p
    where p.pnu = p_pnu::char(19) and p.geom is not null
  ),
  hit as (
    -- 술어를 st_contains 로 맞춘다 — 결정 0008·0011·0014 의 실측이 이 술어로 나온 숫자다.
    select d.district_id, d.district_nm, d.area_m2
    from district d cross join me
    where st_contains(d.geom, me.g)
  ),
  pair as (
    -- 이을 근거가 없는 상권은 여기서 저절로 빠진다(district_rone_map 에 행이 없다).
    select h.district_id, h.district_nm, h.area_m2, m.rone_region_nm
    from hit h
    join district_rone_map m on m.district_id = h.district_id
  ),
  latest as (
    -- (조사구역, 종류)마다 가장 최근 분기 한 줄. 전체 최신 분기 하나로 자르면 그 분기에
    -- 표본이 없는 종류가 통째로 사라진다("오피스는 조사 안 하는 동네"로 보인다).
    -- 결정 0031: 소득수익률과 층별 임대료(공표값 그대로)를 같은 줄에 싣는다.
    -- ⛔ floor_util_ratio 는 여기에도 바깥 select 에도 넣지 않는다(결정 0024).
    select distinct on (r.region_nm, r.bld_type)
           r.region_nm, r.bld_type, r.quarter,
           r.vacancy_rate, r.rent_per_m2, r.yield_rate,
           r.income_yield_rate, r.floor_rent
    from rent_stat r
    where r.region_nm in (select p.rone_region_nm from pair p)
    order by r.region_nm, r.bld_type, r.quarter desc
  ),
  joined as (
    -- 2026-12-14a(#422): (상권, 종류)마다 그 상권 줄들의 최신 분기를 함께 싣는다 — 바깥에서 그보다
    -- 낡은 줄을 뺀다. 부동산원이 권역을 다시 나눠 옛 이름이 멈추고 새 이름이 이어 갈 때, 짝 표가 둘 다
    -- 이으면 낡은 줄이 함께 나가 화면 날짜 줄에 옛 분기가 남는다.
    -- ⛔ 같은 최신 분기의 여러 조사구역 줄은 그대로 다 낸다 — 서로 다른 조사구역의 값이다.
    -- ⛔ 묶음은 상권(district_id) × 종류다 — 조사구역으로 묶으면 낡은 줄이 그대로 남고, 종류만으로
    --    묶으면 한 필지가 든 다른 상권의 줄이 서로를 지운다.
    select p.district_id, p.district_nm, p.area_m2, p.rone_region_nm,
           l.region_nm, l.bld_type, l.quarter,
           l.vacancy_rate, l.rent_per_m2, l.yield_rate,
           l.income_yield_rate, l.floor_rent,
           max(l.quarter) over (partition by p.district_id, l.bld_type) as newest_quarter
    from pair p
    join latest l on l.region_nm = p.rone_region_nm
  )
  select j.district_nm,
         j.rone_region_nm,
         j.bld_type,
         j.quarter::text,
         j.vacancy_rate,
         j.rent_per_m2,
         j.yield_rate,
         j.income_yield_rate,
         j.floor_rent
  from joined j
  -- 옛 이름밖에 없는 상권은 그 줄이 곧 최신이라 그대로 남는다(짝 못 지은 곳은 사실대로 옛 분기).
  where j.quarter = j.newest_quarter
  -- 좁은 상권이 더 구체적인 설명이라 먼저 온다(list_building_districts 와 같은 정렬).
  order by j.area_m2 asc, j.district_id, j.bld_type, j.region_nm;
$$;

comment on function list_rent_stats(text) is
  '결정 0024·0031 이 필지가 속한 상권의 한국부동산원 임대동향조사 값 — 상권 이름, 부동산원 '
  '조사구역 이름, 건물 종류, 분기, 공실률(%), ㎡당 임대료(천원/㎡ 공표 단위 그대로), '
  '투자수익률(%, 분기 값), 소득수익률(%, 분기 값), 층별 ㎡당 임대료(jsonb — 열쇠 "-1"·"1"~"5"·"6+"·'
  '"6-10"·"11+", 천원/㎡ 공표값 그대로 · 조사값 없는 층 구간은 열쇠가 없다). '
  '⛔ 역산·환산을 하지 않는다(조사값 그대로 나른다 — 층별효용비율은 안 나간다). '
  '⛔ 이을 근거가 없으면 줄이 아예 없다 — 시·도 평균으로 메우지 않는다(조사 안 한 곳을 '
  '조사한 것처럼 말하지 않기 위해서다). (조사구역, 종류)마다 가장 최근 분기 한 줄만 준다 — '
  '전체 최신 분기로 자르면 그 분기에 표본이 없는 종류가 통째로 사라진다. '
  '한 상권·한 종류 안에서는 그 상권 줄들의 최신 분기보다 낡은 줄을 내지 않는다(2026-12-14a · '
  '부동산원이 권역을 다시 나눠 멈춘 옛 이름의 줄 — 같은 최신 분기의 여러 조사구역 줄은 다 낸다). '
  'security definer (district·district_rone_map·rent_stat·parcel 이 anon 에게 닫혀 있어 '
  '소유자 권한으로 대신 읽는다. 나가는 것은 상권·조사구역 이름과 공표 통계값뿐이다).';

-- ⚠️ create or replace 는 권한을 유지하지만, 대시보드가 같은 함수를 다시 만들면
--    Supabase 기본 권한이 anon 을 자동으로 붙인다. 만든 자리에서 다시 닫는다.
revoke all on function list_rent_stats(text) from public, anon, authenticated;

-- 화면이 실제로 부르는 것. public 은 REST 노출에서 빠져 있어(2026-08-24 옛 문 닫기)
-- api 쪽에 통과 함수가 없으면 화면에서 못 부른다.
create or replace function api.list_rent_stats(p_pnu text)
returns table (
  district_nm       text,
  rone_region_nm    text,
  bld_type          text,
  quarter           text,
  vacancy_rate      numeric,
  rent_per_m2       numeric,
  yield_rate        numeric,
  income_yield_rate numeric,
  floor_rent        jsonb
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.list_rent_stats(p_pnu) $$;

revoke all on function api.list_rent_stats(text) from public, anon, authenticated;
grant execute on function api.list_rent_stats(text) to anon, authenticated;

-- ⛔ public.list_rent_stats 는 끝까지 닫아 둔다 — 통과 함수가 security definer 다.

-- 안 알리면 새 스키마 캐시가 다음 재시작까지 안 잡혀 404 가 난다.
notify pgrst, 'reload schema';

-- =====================================================================
-- 함수: list_district_buildings / list_parcel_buildings — 상권 → 건물 다리
-- =====================================================================
-- 마이그레이션 2026-08-31b. 정방향 list_building_districts 의 짝이다.
--
-- 왜: 지도는 상권을 누르면 이름·유형만 알려주고 끝나 **막다른 길**이었다. 창업자는
--     건물 이름을 모르므로 검색으로 들어올 수 없다.
--
-- 판정은 정방향과 글자 그대로 같아야 한다 — st_contains(d.geom, parcel.geom).
--    다르면 "상권 목록으로 들어간 건물인데 그 건물 화면엔 그 상권이 안 뜨는" 모순이 난다.
--    필지는 폴리곤이 아니라 **점 하나**라, 경계에 걸친 땅은 "걸쳐서 빠지는" 것이 아니라
--    그 대표점이 안쪽이냐 바깥이냐로 갈린다.
--
-- 세로줄은 건물이 아니라 **땅(필지)** 이다. 점포 수를 필지 단위로만 셀 수 있어서다
--    (unit_business 3,388,580행의 unit_id 전량 NULL — 건물 단위로는 영영 못 가른다).
--    건물로 줄세우면 한 땅의 동들이 같은 점포 수를 **복사해** 갖는다: 명동 상위 10에
--    "롯데호텔 및 백화점 317" 이 네 줄 연달아 나온다(본관동·신관동·부속건물 2동).
--    한 땅에 동이 많은 것은 예외가 아니라 정상이다 — 전국 실측 20동 초과 637곳(21,635동),
--    최대 168동(헬리오시티) · 창덕궁 157 · 서울대 154 · 경복궁 140.
--
-- 미리 굽지 않는다. 형제 mv_district_industry_mix 는 **전 상권 x 전 점포**라 12.5초였고,
--    여기는 상권 하나만 본다 — 최대 상권도 찬 캐시 0.5초 / 더운 35ms(2026-08-31 실측).
--
-- 업종 인자 p_cat_m(2026-10-11a · 물결 2-2b · 결정 0036 결정 18 ⑨·㉒) — 창업자가 업종 칩을 고르면
--    화면이 그 칩의 짝 중분류 코드(founderChips.ts CHIP_MATCH[칩].catM)를 넘긴다. 그러면 그 업종 점포가
--    1곳 이상인 땅만, 그 업종 점포 수 많은 순으로 준다(새 칸 cat_store_cnt). store_cnt 는 늘 땅 전체.
--    ⛔ p_cat_m 이 null(칩 '전체' — 화면은 아예 안 보낸다)이면 행·순서·칸 값이 옛 3-인자 함수와 같다
--       (cat_store_cnt 만 null 로 더 붙는다). 반환 칸이 바뀌어 create or replace 로는 못 바꾼다 —
--       마이그레이션은 옛 3-인자 둘(api·public)을 지우고 다시 만든다.
create or replace function list_district_buildings(
  p_district_id text,
  p_limit       int default 50,
  p_offset      int default 0,
  p_cat_m       text[] default null
)
returns table (
  pnu              char(19),
  store_cnt        int,        -- 이 **땅**의 점포 수(최신 분기)
  cat_store_cnt    int,        -- 그중 고른 업종(p_cat_m) 점포 수 · p_cat_m 이 null 이면 null
  bld_cnt_in_pnu   int,        -- 1 보다 크면 화면이 "같은 땅에 N동"을 적는다
  bld_id           text,       -- 대표 동 = 연면적 최대. 아래 칸들은 검색 결과와 같은 모양
  bld_nm           text,
  road_addr        text,
  jibun_addr       text,
  lat              double precision,
  lng              double precision,
  floor_cnt        int,
  min_floor        smallint,
  max_floor        smallint,
  has_roof         boolean,
  total_parcel_cnt bigint,     -- 상한에 잘리기 전 전체 규모(모든 행에 같은 값)
  total_bld_cnt    bigint
)
language sql
stable
security definer
set search_path = public
as $$
  with scope as (
    -- ⛔ 정방향(list_building_districts)과 같은 판정. 좌표 없는 필지는 아예 안 본다 —
    --    st_contains 가 NULL 을 거짓으로 흘리면 "상권 밖"이라는 **단정**이 되어 버린다.
    select p.pnu
    from district d
    join parcel p on st_contains(d.geom, p.geom)
    where d.district_id = p_district_id
      and p.geom is not null
  ),
  elig as (
    -- 층 자료가 아예 없는 건물은 눌러도 빈 화면이라 뺀다
    -- (검색과 **같은 규칙** — 2026-08-13 실측 242,631 중 239동).
    select b.bld_id, b.pnu, b.display_nm, b.total_area_m2
    from scope sc
    join building b on b.pnu = sc.pnu
    where exists (
      select 1 from building_floor f
      where f.bld_id = b.bld_id and f.floor_no is not null
    )
  ),
  stores as (
    -- 고른 업종 점포도 같은 훑기 한 번에 센다 — cat_m_cd 는 색인 idx_ub_pnu_cat 의 include 칸이라
    -- 힙에 안 간다. ⛔ `p_cat_m::char(4)[]` 캐스트를 지우지 말 것(형제 list_industry_floors 와 같은 자 —
    -- 칸이 char(4) 라 text 로 견주면 컬럼 쪽이 캐스트된다). p_cat_m 이 null 이면 cat_n 은 0(아래에서 null 로).
    select ub.pnu, count(*)::int as n,
           (count(*) filter (where ub.cat_m_cd = any(p_cat_m::char(4)[])))::int as cat_n
    from unit_business ub
    join scope sc on sc.pnu = ub.pnu
    where ub.snapshot_ym = (select r.published_ym from snapshot_release r)
    group by 1
  ),
  land as (
    -- ⓘ 창 함수는 GROUP BY **뒤에** 돈다 → count(*) over () = 땅 수,
    --    sum(count(*)) over () = 동 수. 둘을 한 번에 얻으려고 이 모양을 쓴다.
    select e.pnu,
           coalesce(max(s.n), 0)::int as store_cnt,
           (case when p_cat_m is not null then coalesce(max(s.cat_n), 0) end)::int as cat_store_cnt,
           count(*)::int              as bld_cnt_in_pnu,
           count(*)      over ()      as total_parcel_cnt,
           sum(count(*)) over ()      as total_bld_cnt
    from elig e
    left join stores s on s.pnu = e.pnu
    group by e.pnu
    -- 업종을 골랐으면 그 업종 점포가 1곳 이상인 땅만(👤 2026-10-11). ⓘ having 은 창 함수 **앞에** 돈다 —
    -- 그래서 total_parcel_cnt·total_bld_cnt 는 거른 뒤의 규모다('더 보기'가 거른 목록 끝에서 멈춘다).
    having p_cat_m is null or coalesce(max(s.cat_n), 0) > 0
  ),
  page as (
    -- ⛔ 무거운 조인(주소 조립·좌표·층 집계) 전에 **상한을 먼저** 건다.
    --    검색 함수가 "25행에만 필요하다"며 쓰는 것과 같은 수법이다.
    -- 정렬 tie-break 에 pnu 를 둔다 — 없으면 같은 점포 수끼리 순서가 흔들려
    -- '더 보기'가 이미 본 줄을 다시 가져오거나 건너뛴다.
    -- 업종을 골랐으면 그 업종 점포 수가 먼저 · p_cat_m 이 null 이면 cat_store_cnt 가 전부 null 이라
    -- 첫 열쇠가 아무것도 가르지 않는다(옛 순서 store_cnt desc, pnu 그대로).
    select *
    from land
    order by cat_store_cnt desc nulls last, store_cnt desc, pnu
    limit  greatest(1, least(coalesce(p_limit, 50), 200))
    offset greatest(0, coalesce(p_offset, 0))
  )
  select
    pg.pnu,
    pg.store_cnt,
    pg.cat_store_cnt,
    pg.bld_cnt_in_pnu,
    rep.bld_id,
    rep.display_nm as bld_nm,
    p.road_addr,
    parcel_jibun_addr(p.sido_nm, p.sigungu_nm, p.emd_nm, p.jibun) as jibun_addr,
    -- ⛔ 좌표는 geom 에서만 뽑는다. parcel 의 lat/lng **칸**을 쓰면 검색·상권판정과
    --    자리가 갈려 "마커는 상권 밖인데 글자는 상권 안"이 된다(2026-08-14e 규칙).
    st_y(p.geom)::double precision as lat,
    st_x(p.geom)::double precision as lng,
    fs.floor_cnt, fs.min_floor, fs.max_floor, fs.has_roof,
    pg.total_parcel_cnt,
    pg.total_bld_cnt
  from page pg
  join parcel p on p.pnu = pg.pnu
  join lateral (
    select e.bld_id, e.display_nm
    from elig e
    where e.pnu = pg.pnu
    order by e.total_area_m2 desc nulls last, e.bld_id
    limit 1
  ) rep on true
  join lateral (
    -- ⛔ 층수 규칙을 여기서 새로 정하지 않는다 — 검색 함수의 것을 글자 그대로 옮겼다.
    --    갈리면 같은 건물이 들어온 길에 따라 "지하2~15층"과 "지하2~99층"으로 갈린다.
    select count(*)::int                                    as floor_cnt,
           min(s.floor_no) filter (where s.floor_no <> 99)  as min_floor,
           max(s.floor_no) filter (where s.floor_no <> 99)  as max_floor,
           coalesce(bool_or(s.floor_no = 99), false)        as has_roof
    from v_building_floor_stack s
    where s.bld_id = rep.bld_id
  ) fs on true
  order by pg.cat_store_cnt desc nulls last, pg.store_cnt desc, pg.pnu;
$$;

comment on function list_district_buildings(text, int, int, text[]) is
  '상권 하나에 속한 **땅(필지)** 목록을 점포 많은 순으로. 정방향 list_building_districts 와 '
  '같은 판정(st_contains + parcel.geom)을 써야 두 화면이 같은 말을 한다. '
  'store_cnt 는 **그 땅**의 점포 수다(건물별로는 영영 못 가른다 — unit_business.unit_id 전량 NULL). '
  '한 땅에 여러 동이면 대표 동(연면적 최대) 한 채만 싣고 bld_cnt_in_pnu 로 몇 동인지 알린다. '
  'p_cat_m(업종 중분류 코드 배열 · 2026-10-11a)을 주면 그 업종 점포가 1곳 이상인 땅만 그 업종 점포 많은 순으로 '
  '주고 cat_store_cnt 에 그 수를 싣는다(null 이면 옛 결과 그대로 · cat_store_cnt 는 null).';

-- Supabase 는 새 함수를 anon 에게 자동으로 연다(pg_default_acl) — 만든 자리에서 닫는다.
-- 2026-08-31 실측: 이 줄 없이 만드니 anon 실행 권한이 곧바로 t 였다.
revoke all on function list_district_buildings(text, int, int, text[]) from public, anon, authenticated;

-- 한 땅의 동 목록 — 목록에서 "같은 땅에 N동"을 **펼칠 때만** 부른다.
-- 목록에 동을 전부 실으면 대전역 상권에서 606동이 딸려 오는데, 필지의 94%
-- (176,488/188,442)는 동이 하나뿐이라 그 짐은 대부분 쓰이지 않는다.
create or replace function list_parcel_buildings(p_pnu text)
returns table (
  bld_id        text,
  bld_nm        text,
  dong_nm       text,
  total_area_m2 numeric,
  floor_cnt     int,
  min_floor     smallint,
  max_floor     smallint,
  has_roof      boolean
)
language sql
stable
security definer
set search_path = public
as $$
  select
    b.bld_id,
    b.display_nm as bld_nm,
    -- 동명칭을 함께 준다 — 한 땅의 동들은 **이름이 같은 일이 흔해서**(롯데호텔 4동 전부
    -- '롯데호텔 및 백화점') 이것 없이는 사용자가 무엇을 고르는지 알 수 없다.
    -- ⓘ 새로 여는 칸이 아니다: display_nm 은 건물명이 비면 이미 동명칭을 그대로 내보낸다.
    --    그래도 성명 가림을 한 번 더 통과시킨다 — 정상 동명칭엔 무해하고, 만에 하나
    --    사람 이름이 끝에 붙어 있으면 지운다.
    nullif(btrim(mask_person_name(b.dong_nm)), '') as dong_nm,
    b.total_area_m2,
    fs.floor_cnt, fs.min_floor, fs.max_floor, fs.has_roof
  from building b
  join lateral (
    select count(*)::int                                    as floor_cnt,
           min(s.floor_no) filter (where s.floor_no <> 99)  as min_floor,
           max(s.floor_no) filter (where s.floor_no <> 99)  as max_floor,
           coalesce(bool_or(s.floor_no = 99), false)        as has_roof
    from v_building_floor_stack s
    where s.bld_id = b.bld_id
  ) fs on true
  -- ⛔ `p_pnu::char(19)` 의 캐스트를 지우지 말 것. pnu 컬럼이 char(19) 인데 text 와 견주면
  --    **컬럼 쪽**이 text 로 캐스트돼 인덱스가 통째로 죽는다(2026-08-16b 실측 459.8ms↔0.796ms).
  where b.pnu = p_pnu::char(19)
    and exists (
      select 1 from building_floor f
      where f.bld_id = b.bld_id and f.floor_no is not null
    )
  order by b.total_area_m2 desc nulls last, b.bld_id;
$$;

comment on function list_parcel_buildings(text) is
  '한 필지에 선 동 목록. 목록 화면에서 "같은 땅에 N동"을 펼칠 때만 부른다. '
  '층 자료 없는 동은 뺀다(눌러도 빈 화면이라 — 검색과 같은 규칙). '
  '동명칭을 함께 주는 이유: 한 땅의 동들은 건물명이 같은 일이 흔해 이름만으로는 못 가린다.';

revoke all on function list_parcel_buildings(text) from public, anon, authenticated;

-- 화면이 실제로 부르는 것.
create or replace function api.list_district_buildings(
  p_district_id text,
  p_limit       int default 50,
  p_offset      int default 0,
  p_cat_m       text[] default null
)
returns table (
  pnu              char(19),
  store_cnt        int,
  cat_store_cnt    int,
  bld_cnt_in_pnu   int,
  bld_id           text,
  bld_nm           text,
  road_addr        text,
  jibun_addr       text,
  lat              double precision,
  lng              double precision,
  floor_cnt        int,
  min_floor        smallint,
  max_floor        smallint,
  has_roof         boolean,
  total_parcel_cnt bigint,
  total_bld_cnt    bigint
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.list_district_buildings(p_district_id, p_limit, p_offset, p_cat_m) $$;

revoke all on function api.list_district_buildings(text, int, int, text[]) from public, anon, authenticated;
grant execute on function api.list_district_buildings(text, int, int, text[]) to anon, authenticated;

create or replace function api.list_parcel_buildings(p_pnu text)
returns table (
  bld_id        text,
  bld_nm        text,
  dong_nm       text,
  total_area_m2 numeric,
  floor_cnt     int,
  min_floor     smallint,
  max_floor     smallint,
  has_roof      boolean
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.list_parcel_buildings(p_pnu) $$;

revoke all on function api.list_parcel_buildings(text) from public, anon, authenticated;
grant execute on function api.list_parcel_buildings(text) to anon, authenticated;

notify pgrst, 'reload schema';

-- =====================================================================
-- 함수: list_unit_floor_summary / list_floor_units — 호실 구성표 (2026-10-04b · 결정 0032)
--   2026-10-05a: list_floor_units 의 호 목록 정렬만 바꿨다(덩어리별 앞에서부터 · 결정 0032 후속).
-- =====================================================================
-- 표 unit(호실 2,950,009행)은 anon 에게 닫힌 채 두고 함수 둘로만 내보낸다 — 호실 줄의 73.39% 가
-- 주용도 '공동주택' 건물 안이라 표를 열면 아파트 세대 목록이 통째로 긁힌다.
--   · 층 종류(floor_kind)는 두 함수가 **글자 그대로 같은** `kind` CTE 로 정한다
--     (tests/test_unit_table_migration.py 가 두 본문을 대조한다).
--   · ⛔ 주거·오피스텔·미상 층: 요약은 면적 셋이 null · 목록은 0줄(서버가 막는다).
--   · ⛔ 인자는 bld_id(text) — pnu 로 받으면 같은 땅 옆 동 호실이 섞인다.
-- 공개 호출 허용 목록(scripts/post_load.py)에는 api 쌍둥이 둘만 있다(23 · 총계 27).
-- ── 1) 층별 요약 ────────────────────────────────────────────────────────────
create or replace function list_unit_floor_summary(p_bld_id text)
returns table (
  floor_no       smallint,
  unit_cnt       int,
  median_area_m2 numeric,
  min_area_m2    numeric,
  max_area_m2    numeric,
  floor_kind     text
)
language sql
stable
security definer
set search_path = public
as $$
  with u as (
    -- idx_unit_bld (bld_id, floor_no) 를 탄다. 호실 없는 건물은 여기서 0줄 → 결과도 0줄.
    select un.floor_no, un.excl_area_m2, un.floor_use
    from unit un
    where un.bld_id = p_bld_id
  ),
  fl as (
    -- 층 빈 값(floor_no is null) 호실도 한 줄로 모인다("층 미상" 줄).
    -- 복층 호실은 걸친 층마다 한 줄씩 들어 있어 층마다 한 번씩 세어진다.
    -- 면적은 0 보다 큰 것만 센다(0 이하 94행은 값이 아니다).
    select u.floor_no,
           max(u.floor_use) as first_use,
           count(*)::int    as unit_cnt,
           round((percentile_cont(0.5) within group (order by u.excl_area_m2)
                  filter (where u.excl_area_m2 > 0))::numeric, 2) as median_area_m2,
           min(u.excl_area_m2) filter (where u.excl_area_m2 > 0)   as min_area_m2,
           max(u.excl_area_m2) filter (where u.excl_area_m2 > 0)   as max_area_m2
    from u
    group by u.floor_no
  ),
  -- ▼ 층 종류 판정 — list_floor_units 와 글자 그대로 같다(tests/test_unit_table_migration.py) ▼
  kind as (
    select fl.*,
           case
             -- 층별개요에 쓸 줄이 없다 → 그 층 호실들의 첫 용도(unit.floor_use) 이름으로.
             -- ⓘ 이 길은 치지 않는 것·건물 주용도 규칙을 안 본다 — 이 길로 오는 층의 첫 용도에
             --    부대시설·복리시설·주차장은 0층이라(2026-10-04 검사관 실측) 지금은 해가 없다.
             when bf.n = 0 then
               case
                 when fl.first_use ~ nm.officetel_re then 'officetel'
                 when fl.first_use ~ nm.home_re then 'residential'
                 when nullif(btrim(fl.first_use), '') is not null then 'commercial'
                 else 'unknown'
               end
             when bf.has_other and bf.has_counted_home_or_ot then 'mixed'
             when bf.has_other then 'commercial'
             when bf.has_officetel then 'officetel'
             when bf.has_home then 'residential'
             -- 치지 않는 것(부대시설·복리시설·주차장)뿐인 층 — 이때만 건물 주용도를 본다.
             when (select b.main_use from building b where b.bld_id = p_bld_id) = '공동주택'
               then 'residential'
             else 'commercial'
           end as floor_kind
    from fl
    cross join (
      -- 이름 목록은 여기 한 곳뿐이다. 바꾸면 층 종류별 층 수가 바뀐다(결정 0032 실측과 대조할 것).
      -- ⓘ '공관'만은 이름 **전체**가 '공관'일 때만(^공관$) — 부분 일치면 외국공관·이공관·건공관이
      --    살림집으로 잡힌다(2026-10-04 실측 · 그 밖으로 간다). 나머지 낱말은 부분 일치.
      -- ⓘ 아파트(?!형공장) — '아파트형공장'(지식산업센터 옛 이름 · 기타용도 1,110행 · 84동)은 살림집이
      --    아니다('아파트형주택' 28행은 살림집이라 (?!형) 으로 넓히지 않는다). 주택·(?<!비)주거 —
      --    '점포,주택'·'노인복지주택'·'사무실,주거시설' 꼴이 그 밖으로 가 목록이 나가던 것을 막는다.
      --    '(비주거)'·'비주거(기타…)' 는 비주거라는 뜻이라 뒤보기 부정으로 뺀다(검사관 지적 2026-10-04).
      -- ⓘ 주택(?!용?계단)·주거(?!용?계단) — '주거계단실'·'주택계단실'·'주택용계단실'은 상가 층에 붙은
      --    계단 이름이지 살림집이 아니다(재검사 실측 9층 · 2026-10-04). '주택용대피소'는 그대로 걸린다.
      select '(아파트(?!형공장)|공동주택|다세대|연립|다가구|단독주택|다중주택|기숙사|도시형생활|주택(?!용?계단)|(?<!비)주거(?!용?계단)|^공관$)'::text as home_re,
             '오피스텔'::text                                       as officetel_re,
             array['부대시설', '복리시설', '주차장']::text[]        as skip_nm
    ) nm
    cross join lateral (
      select count(*) as n,
             coalesce(bool_or(f.main_purps_nm ~ nm.home_re
                              or coalesce(f.etc_purps, '') ~ nm.home_re), false)      as has_home,
             coalesce(bool_or(f.main_purps_nm ~ nm.officetel_re
                              or coalesce(f.etc_purps, '') ~ nm.officetel_re), false) as has_officetel,
             -- 섞임 판정 전용: 치지 않는 것(부대시설·복리시설·주차장) 줄은 "섞임 판정에서 없는 셈 친다"
             -- (결정 0032 :75) — 그 줄의 기타용도에 '(아파트)'·'(오피스텔)'이 적혀 있어도 상가 층을 섞임으로
             -- 보내지 않는다. ⓘ has_home·has_officetel 은 모든 줄 그대로(그 줄뿐인 층은 지금처럼 주거·오피스텔).
             coalesce(bool_or(not (f.main_purps_nm = any (nm.skip_nm))
                              and (f.main_purps_nm ~ nm.home_re or f.main_purps_nm ~ nm.officetel_re
                                   or coalesce(f.etc_purps, '') ~ nm.home_re
                                   or coalesce(f.etc_purps, '') ~ nm.officetel_re)), false) as has_counted_home_or_ot,
             -- 한 줄 = 한 갈래: 주용도·기타용도 어느 쪽에도 살림집·오피스텔 낱말이 없고 치지 않는 것도
             -- 아닌 줄만 '그 밖'이다('업무시설 / 기타용도 오피스텔' 한 줄은 오피스텔이지 섞임이 아니다).
             coalesce(bool_or(f.main_purps_nm !~ nm.home_re
                              and f.main_purps_nm !~ nm.officetel_re
                              and coalesce(f.etc_purps, '') !~ nm.home_re
                              and coalesce(f.etc_purps, '') !~ nm.officetel_re
                              and not (f.main_purps_nm = any (nm.skip_nm))), false)   as has_other
      from building_floor f
      where f.bld_id = p_bld_id
        and f.floor_no = fl.floor_no
        and not f.area_excluded
        and nullif(btrim(f.main_purps_nm), '') is not null
    ) bf
  )
  -- ▲ 층 종류 판정 끝 ▲
  select k.floor_no,
         k.unit_cnt,
         -- ⛔ 목록을 주는 층(commercial·mixed)에서만 면적을 낸다 — 주거·오피스텔·미상 층은 null.
         case when k.floor_kind in ('commercial', 'mixed') then k.median_area_m2 end as median_area_m2,
         case when k.floor_kind in ('commercial', 'mixed') then k.min_area_m2 end    as min_area_m2,
         case when k.floor_kind in ('commercial', 'mixed') then k.max_area_m2 end    as max_area_m2,
         k.floor_kind
  from kind k
  -- 높은 층이 위(옥탑 99 맨 위 · 층 미상 맨 끝). 정렬은 화면 편의일 뿐 계약이 아니다.
  order by k.floor_no desc nulls last;
$$;

comment on function list_unit_floor_summary(text) is
  '결정 0032 호실 구성표 — 한 건물(bld_id)의 층마다 호실 수와 전용면적(가운데값·최소·최대, 0 이하 제외) '
  '그리고 층 종류(floor_kind: commercial · mixed · residential · officetel · unknown). '
  '⛔ residential·officetel·unknown 층은 면적 셋이 null 이다(한두 세대뿐인 층이면 그 집 크기가 나간다). '
  '층 종류는 층별개요의 그 층 줄 전부(주용도 이름 + 기타용도)로 정하고, 층별개요가 없는 층은 '
  'unit.floor_use(그 층 첫 용도)로 정한다 — list_floor_units 와 글자 그대로 같은 판정식. '
  '호실 0 건물은 0줄. ⛔ 인자는 bld_id 다(pnu 로 받으면 같은 땅 옆 동 호실이 섞인다). '
  'security definer (unit·building_floor·building 이 anon 에게 닫혀 있어 소유자 권한으로 대신 읽는다. '
  '나가는 것은 층별 수와 목록 제공 층의 면적 요약뿐이다).';

-- 새 함수는 닫힌 채 태어나지만(2026-09-01b) 대시보드 판은 다르다 — 만든 자리에서 닫는다.
revoke all on function list_unit_floor_summary(text) from public, anon, authenticated;

-- ── 2) 한 층의 호 목록 ──────────────────────────────────────────────────────
create or replace function list_floor_units(
  p_bld_id   text,
  p_floor_no int,
  p_limit    int default 50,
  p_offset   int default 0
)
returns table (
  ho           text,
  excl_area_m2 numeric,
  total_cnt    bigint
)
language sql
stable
security definer
set search_path = public
as $$
  with u as (
    -- p_floor_no 가 빈 값이면 `=` 가 참이 안 돼 0줄이다("층 미상" 호실은 목록을 주지 않는다).
    select un.unit_id, un.floor_no, un.ho, un.excl_area_m2, un.floor_use
    from unit un
    where un.bld_id = p_bld_id
      and un.floor_no = p_floor_no
  ),
  fl as (
    select u.floor_no,
           max(u.floor_use) as first_use
    from u
    group by u.floor_no
  ),
  -- ▼ 층 종류 판정 — list_unit_floor_summary 와 글자 그대로 같다(tests/test_unit_table_migration.py) ▼
  kind as (
    select fl.*,
           case
             -- 층별개요에 쓸 줄이 없다 → 그 층 호실들의 첫 용도(unit.floor_use) 이름으로.
             -- ⓘ 이 길은 치지 않는 것·건물 주용도 규칙을 안 본다 — 이 길로 오는 층의 첫 용도에
             --    부대시설·복리시설·주차장은 0층이라(2026-10-04 검사관 실측) 지금은 해가 없다.
             when bf.n = 0 then
               case
                 when fl.first_use ~ nm.officetel_re then 'officetel'
                 when fl.first_use ~ nm.home_re then 'residential'
                 when nullif(btrim(fl.first_use), '') is not null then 'commercial'
                 else 'unknown'
               end
             when bf.has_other and bf.has_counted_home_or_ot then 'mixed'
             when bf.has_other then 'commercial'
             when bf.has_officetel then 'officetel'
             when bf.has_home then 'residential'
             -- 치지 않는 것(부대시설·복리시설·주차장)뿐인 층 — 이때만 건물 주용도를 본다.
             when (select b.main_use from building b where b.bld_id = p_bld_id) = '공동주택'
               then 'residential'
             else 'commercial'
           end as floor_kind
    from fl
    cross join (
      -- 이름 목록은 여기 한 곳뿐이다. 바꾸면 층 종류별 층 수가 바뀐다(결정 0032 실측과 대조할 것).
      -- ⓘ '공관'만은 이름 **전체**가 '공관'일 때만(^공관$) — 부분 일치면 외국공관·이공관·건공관이
      --    살림집으로 잡힌다(2026-10-04 실측 · 그 밖으로 간다). 나머지 낱말은 부분 일치.
      -- ⓘ 아파트(?!형공장) — '아파트형공장'(지식산업센터 옛 이름 · 기타용도 1,110행 · 84동)은 살림집이
      --    아니다('아파트형주택' 28행은 살림집이라 (?!형) 으로 넓히지 않는다). 주택·(?<!비)주거 —
      --    '점포,주택'·'노인복지주택'·'사무실,주거시설' 꼴이 그 밖으로 가 목록이 나가던 것을 막는다.
      --    '(비주거)'·'비주거(기타…)' 는 비주거라는 뜻이라 뒤보기 부정으로 뺀다(검사관 지적 2026-10-04).
      -- ⓘ 주택(?!용?계단)·주거(?!용?계단) — '주거계단실'·'주택계단실'·'주택용계단실'은 상가 층에 붙은
      --    계단 이름이지 살림집이 아니다(재검사 실측 9층 · 2026-10-04). '주택용대피소'는 그대로 걸린다.
      select '(아파트(?!형공장)|공동주택|다세대|연립|다가구|단독주택|다중주택|기숙사|도시형생활|주택(?!용?계단)|(?<!비)주거(?!용?계단)|^공관$)'::text as home_re,
             '오피스텔'::text                                       as officetel_re,
             array['부대시설', '복리시설', '주차장']::text[]        as skip_nm
    ) nm
    cross join lateral (
      select count(*) as n,
             coalesce(bool_or(f.main_purps_nm ~ nm.home_re
                              or coalesce(f.etc_purps, '') ~ nm.home_re), false)      as has_home,
             coalesce(bool_or(f.main_purps_nm ~ nm.officetel_re
                              or coalesce(f.etc_purps, '') ~ nm.officetel_re), false) as has_officetel,
             -- 섞임 판정 전용: 치지 않는 것(부대시설·복리시설·주차장) 줄은 "섞임 판정에서 없는 셈 친다"
             -- (결정 0032 :75) — 그 줄의 기타용도에 '(아파트)'·'(오피스텔)'이 적혀 있어도 상가 층을 섞임으로
             -- 보내지 않는다. ⓘ has_home·has_officetel 은 모든 줄 그대로(그 줄뿐인 층은 지금처럼 주거·오피스텔).
             coalesce(bool_or(not (f.main_purps_nm = any (nm.skip_nm))
                              and (f.main_purps_nm ~ nm.home_re or f.main_purps_nm ~ nm.officetel_re
                                   or coalesce(f.etc_purps, '') ~ nm.home_re
                                   or coalesce(f.etc_purps, '') ~ nm.officetel_re)), false) as has_counted_home_or_ot,
             -- 한 줄 = 한 갈래: 주용도·기타용도 어느 쪽에도 살림집·오피스텔 낱말이 없고 치지 않는 것도
             -- 아닌 줄만 '그 밖'이다('업무시설 / 기타용도 오피스텔' 한 줄은 오피스텔이지 섞임이 아니다).
             coalesce(bool_or(f.main_purps_nm !~ nm.home_re
                              and f.main_purps_nm !~ nm.officetel_re
                              and coalesce(f.etc_purps, '') !~ nm.home_re
                              and coalesce(f.etc_purps, '') !~ nm.officetel_re
                              and not (f.main_purps_nm = any (nm.skip_nm))), false)   as has_other
      from building_floor f
      where f.bld_id = p_bld_id
        and f.floor_no = fl.floor_no
        and not f.area_excluded
        and nullif(btrim(f.main_purps_nm), '') is not null
    ) bf
  )
  -- ▲ 층 종류 판정 끝 ▲
  select u.ho,
         u.excl_area_m2,
         count(*) over () as total_cnt   -- 쪽 나누기 전 그 층 호실 줄 전부의 수
  from u
  join kind k on k.floor_no = u.floor_no
  -- ⛔ 목록은 commercial·mixed 층에서만 — 주거·오피스텔·미상 층은 0줄(서버가 막는다).
  where k.floor_kind in ('commercial', 'mixed')
  -- 자연 정렬(2026-10-05a · 결정 0032 후속): 숫자가 든 이름 먼저. 이름을 숫자 덩어리·글자 덩어리로
  -- 나눠 **앞에서부터 차례로** 견준다 — 숫자 덩어리는 수로, 글자 덩어리는 글자로. 그래서 '3가001호 …
  -- 3가 마지막 호, 3나001호 …' 처럼 같은 글자 덩어리끼리 모인다(옛 판은 숫자만 견줘 가·나·다가 번갈아 섰다).
  --   · 숫자 덩어리 = 앞 0 을 떼고(전부 0 이면 '0') 그 길이를 세 자리로 앞에 붙인 글자 — 글자로 견줘도
  --     수 순서가 된다(9 → '0019' < 10 → '00210'). ⛔ 고정 폭으로 채우지 않는다(긴 숫자를 잘라 버린다).
  --   · 덩어리 배열(text[])을 collate "C" 로 견준다 — 원소별·바이트 순이라 데이터베이스 기본 정렬 규칙에
  --     기대지 않는다. 짧은 배열이 앞 덩어리가 같으면 먼저다.
  --   · 이름 끝의 '호' 한 글자는 떼고 나눈다 — 안 떼면 '1층2호' 가 '1층2-3호' 뒤로 간다('-' 가 '호' 보다
  --     앞 글자라서). 떼면 '1층2' 가 '1층2-3' 의 앞부분이라 먼저 온다(사람 눈 순서 · 옛 판도 그랬다).
  --   · ⛔ 빈 배열(이름이 빈 값·NULL)은 nullif(…, '{}') 로 NULL 로 바꿔 맨 끝에 둔다 — 빈 배열은 어떤 배열보다
  --     작아서 그대로 두면 빈 이름이 숫자 없는 이름들 **앞**에 선다(운영 NULL 호 2,005행 · 2026-10-05 실측).
  -- 숫자 없는 이름은 그 뒤, 빈 이름은 맨 끝. 마지막 동률은 이름 글자 순, 그래도 같으면 unit_id(쪽 나누기 안정).
  order by coalesce(u.ho ~ '[0-9]', false) desc,
           nullif(array(select case when m.g[1] ~ '^[0-9]'
                                    then lpad(length(coalesce(nullif(ltrim(m.g[1], '0'), ''), '0'))::text, 3, '0')
                                         || coalesce(nullif(ltrim(m.g[1], '0'), ''), '0')
                                    else m.g[1]
                               end
                          from regexp_matches(regexp_replace(u.ho, '호$', ''), '[0-9]+|[^0-9]+', 'g')
                               with ordinality as m(g, i)
                         order by m.i), '{}') collate "C" asc nulls last,
           nullif(u.ho, '') asc nulls last,   -- 빈 글자도 NULL 과 같이 맨 끝
           u.unit_id
  -- 한 번에 최대 200줄(결정 0026·0028 과 같은 상한) · 1 미만·빈 값이면 기본 50 · offset 음수면 0.
  limit  case when p_limit is null or p_limit < 1 then 50 else least(p_limit, 200) end
  offset greatest(0, coalesce(p_offset, 0));
$$;

comment on function list_floor_units(text, int, int, int) is
  '결정 0032 호실 구성표 — 한 건물(bld_id)의 한 층 호 목록(호 이름은 대장 원문 그대로 · 전용면적 · '
  '쪽 나누기 전 그 층 전체 수 total_cnt). ⛔ 그 층 종류가 commercial·mixed 가 아니면 0줄이다 — '
  '주거·오피스텔·미상 층의 세대 목록은 어떤 인자로도 나가지 않는다(서버가 막는다). '
  '층 종류는 list_unit_floor_summary 와 글자 그대로 같은 판정식. mixed 층에는 주거·오피스텔 호실도 '
  '함께 나온다(결정 0032 결정 3 — 호실마다의 용도는 아직 담지 않았다). p_floor_no 가 빈 값이면 0줄. '
  '한 번에 최대 200줄(p_limit 1 미만이면 50) · 자연 정렬(이름을 숫자·글자 덩어리로 나눠 앞에서부터 — '
  '숫자는 수로, 글자는 글자로 · collate "C" · 2026-10-05a). '
  '⛔ 인자는 bld_id 다(pnu 로 받으면 같은 땅 옆 동 호실이 섞인다). '
  'security definer (unit·building_floor·building 이 anon 에게 닫혀 있어 소유자 권한으로 대신 읽는다).';

revoke all on function list_floor_units(text, int, int, int) from public, anon, authenticated;

-- ── 3) api 쌍둥이 — 화면이 부르는 문 ────────────────────────────────────────
-- (public 원본은 닫힌 채, 이 문만 anon 에게 연다 — 2026-09-01b 규칙)
create or replace function api.list_unit_floor_summary(p_bld_id text)
returns table (
  floor_no       smallint,
  unit_cnt       int,
  median_area_m2 numeric,
  min_area_m2    numeric,
  max_area_m2    numeric,
  floor_kind     text
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.list_unit_floor_summary(p_bld_id) $$;

revoke all on function api.list_unit_floor_summary(text) from public, anon, authenticated;
grant execute on function api.list_unit_floor_summary(text) to anon, authenticated;

create or replace function api.list_floor_units(
  p_bld_id   text,
  p_floor_no int,
  p_limit    int default 50,
  p_offset   int default 0
)
returns table (
  ho           text,
  excl_area_m2 numeric,
  total_cnt    bigint
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.list_floor_units(p_bld_id, p_floor_no, p_limit, p_offset) $$;

revoke all on function api.list_floor_units(text, int, int, int) from public, anon, authenticated;
grant execute on function api.list_floor_units(text, int, int, int) to anon, authenticated;

-- ⛔ public 원본 둘과 표 unit 은 끝까지 닫아 둔다 — 열면 아파트 세대 목록이 통째로 긁힌다.

notify pgrst, 'reload schema';

-- =====================================================================
-- 표·함수: district_openclose / list_district_openclose — 서울 상권 개업·폐업 (2026-10-05b · 결정 0033)
-- =====================================================================
-- 서울시 상권분석서비스 「점포-상권」(OA-15577) 공표값을 그대로 담고 그대로 나른다 — 우리가
-- 계산하는 것은 상권 합산(업종 행의 더하기)과 서울시 산식 그대로의 비율뿐이다. 마이그레이션
-- supabase/migrations/2026-10-05b_district_openclose.sql 머리말 참조(실행 순서 — 수집 끝 → 같은 날
-- 적용 → 한 번에 적재). 이 표는 get_data_freshness 가 읽으므로 그 함수보다 **앞**에 둔다.
create table if not exists district_openclose (
  quarter                char(5) not null,              -- '20262' (서울시 표기 YYYYQ · Q 없음)
  district_id            text    not null references district(district_id),
  svc_induty_cd          text    not null,              -- 서울시 서비스 업종 100종 코드 (CS100001 …)
  svc_induty_cd_nm       text,
  stor_co                int,                           -- 일반 점포 수(프랜차이즈 제외)
  similr_induty_stor_co  int,                           -- 유사 업종 점포 수 = stor_co + frc_stor_co · 공표 비율의 분모
  opbiz_rt               numeric(6,2),                  -- 개업률 % (공표값 그대로 — 100 을 넘는 행도 있다)
  opbiz_stor_co          int,
  clsbiz_rt              numeric(6,2),                  -- 폐업률 % (공표값 그대로)
  clsbiz_stor_co         int,
  frc_stor_co            int,                           -- 프랜차이즈 점포 수
  source_nm              text,                          -- raw 파일 이름(어느 판에서 왔나)
  loaded_at              timestamptz default now(),
  primary key (quarter, district_id, svc_induty_cd)
);

comment on table district_openclose is '결정 0033 서울시 상권분석서비스(점포-상권 · OA-15577) 공표값 그대로 — (분기, 상권, 업종) 한 줄. 상권 합계 행은 원본에 없다(업종 행을 더한다). 공개키 읽기 금지 — 화면은 list_district_openclose 로만 읽는다';
comment on column district_openclose.similr_induty_stor_co is '유사 업종 점포 수(= stor_co + frc_stor_co, 원본 100% 성립). 서울시 개업률·폐업률의 분모 — stor_co 가 아니다(결정 0033 검산 99.93% · stor 분모면 96.1%)';
comment on column district_openclose.opbiz_rt is '개업률 % — 서울시 공표값 그대로(= 개업 점포 수 ÷ 유사 업종 점포 수 × 100 반올림). 유사 업종 점포 수가 0 이면 0 으로 공표된다. 100 을 넘는 행도 공표값 그대로다';
comment on column district_openclose.clsbiz_rt is '폐업률 % — 서울시 공표값 그대로(= 폐업 점포 수 ÷ 유사 업종 점포 수 × 100 반올림). 유사 업종 점포 수가 0 인데 폐업이 있는 행은 0 으로 공표된다(분기 안에 그 업종 마지막 가게까지 닫힘)';

-- 함수가 상권별로 최근 분기를 읽는 길. max(quarter) 는 기본키(첫 칸 quarter)가 받친다.
create index if not exists idx_district_openclose_district on district_openclose (district_id, quarter);

alter table district_openclose enable row level security;

-- ⛔ Supabase 는 새 표를 anon 에 자동으로 연다(pg_default_acl) — 만든 자리에서 닫는다.
revoke all on district_openclose from public, anon, authenticated;

create or replace function list_district_openclose(p_pnu text)
returns table (
  status           text,
  district_id      text,
  district_nm      text,
  district_type    text,
  latest_quarter   text,
  quarters         jsonb,
  industries       jsonb,
  other_industries jsonb,
  window_quarters  jsonb
)
language sql
stable
security definer
set search_path = public
as $$
  with recursive const as (
    -- 상권 합산 비율을 내는 최소 표본(결정 0033 결정 7 · 절대 규칙 3)과 보는 분기 창의 크기.
    -- 둘 다 한 곳에만 적는다.
    select 30 as min_similr, 8 as n_quarters
  ),
  me as (
    -- 좌표가 없으면 아무 상권에도 안 든다는 **단정**이 새어 나가지 않게 따로 가른다(no_coord).
    -- ⛔ pnu 칸은 char(19) — 인자를 그대로 견주면 칸 쪽이 text 로 캐스트돼 색인이 죽는다.
    select p.geom
    from parcel p
    where p.pnu = p_pnu::char(19) and p.geom is not null
  ),
  hit as (
    -- 서울 필지가 담긴 **서울시 상권**만. 술어는 list_building_districts 와 같은 st_contains.
    select d.district_id, d.district_nm, d.district_type, d.area_m2
    from district d cross join me
    where left(p_pnu::char(19), 2) = '11'
      and left(d.sigungu_code, 2) = '11'
      and st_contains(d.geom, me.geom)
  ),
  head as (
    -- 건물 단위 상태 셋 — 판정 순서가 곧 뜻이다(위부터, 서로 배타).
    --   no_coord               필지 좌표 없음(서울이든 아니든 — 모르는 것은 모른다고)
    --   not_seoul              시·도가 서울이 아님(대전 등 — 서울시 자료는 서울 상권만 다룬다)
    --   outside_seoul_district 서울인데 속한 서울시 상권이 없음
    -- 셋 다 아니면 null → 상권마다 ok / no_data 한 줄씩이 대신 나간다.
    select case
             when not exists (select 1 from me) then 'no_coord'
             when left(p_pnu::char(19), 2) <> '11' then 'not_seoul'
             when not exists (select 1 from hit) then 'outside_seoul_district'
           end as status
  ),
  win (quarter, n) as (
    -- **표 전체** 기준 가장 최근 8분기 — 모든 상권이 같은 창을 본다(상권마다 제 최신 8분기를
    -- 잡으면 자료가 끊긴 상권이 몇 해 전 숫자를 '최근'처럼 보인다). 한 분기씩 기본키(첫 칸
    -- quarter)를 거꾸로 짚어 내려간다 — distinct 로 168만 행을 훑지 않는다.
    select max(o.quarter), 1 from district_openclose o
    union all
    select (select max(o.quarter) from district_openclose o where o.quarter < w.quarter), w.n + 1
    from win w cross join const c
    where w.n < c.n_quarters and w.quarter is not null
  ),
  wq as (
    -- 창 그 자체(표 전체 최근 8분기 · 최신 → 옛 순 · 표가 비었으면 빈 배열) — 화면이 그 상권의
    -- latest_quarter 와 견주어 "이 상권은 n분기까지"를 말할 수 있게 **모든 줄에 같은 값**을 싣는다.
    select coalesce(jsonb_agg(w.quarter::text order by w.quarter desc)
                      filter (where w.quarter is not null), '[]'::jsonb) as window_quarters
    from win w
  ),
  qs as (
    -- 창 안의 분기 × 이 필지의 상권. 창 안에서 그 상권에 빠진 분기는 빠진 채 둔다(채우지 않는다).
    select h.district_id, w.quarter
    from hit h cross join win w
    where w.quarter is not null
  ),
  sums as (
    -- ⛔ 그 상권·분기의 업종 행 **전부**를 더한다(결정 0033 결정 7 합산 규칙). 유사 업종 점포 수가
    --   0 인데 개업·폐업이 있는 행(분기 안에 그 업종 마지막 가게까지 닫힘)도 분자에 넣는다 —
    --   닫힌 가게는 실제로 닫혔다. 여기에 유사 업종 점포 수 조건을 걸면 그 가게들이 숫자에서 사라진다.
    select o.district_id, o.quarter,
           sum(o.similr_induty_stor_co) as similr,
           sum(o.stor_co)               as stor,
           sum(o.frc_stor_co)           as frc,
           sum(o.opbiz_stor_co)         as opbiz,
           sum(o.clsbiz_stor_co)        as clsbiz
    from qs
    join district_openclose o on o.district_id = qs.district_id and o.quarter = qs.quarter
    group by o.district_id, o.quarter
  ),
  latest as (
    -- 그 상권이 창 안에서 **실제로 가진** 최신 분기 — 창의 최신(표 전체 최신)과 다를 수 있다
    -- (화면이 "이 상권은 20xx년 n분기까지"라고 따로 말할 수 있게 그대로 돌려준다).
    -- 창 안에 행이 하나도 없으면 여기 없다 → no_data.
    select s.district_id, max(s.quarter) as quarter
    from sums s
    group by s.district_id
  ),
  ranked as (
    -- 최신 분기 업종 행 — 유사 업종 점포 수가 많은 순(같으면 코드 순). 위 10개만 따로 싣고
    -- 나머지는 '그 밖 N업종' 한 덩어리로 더한다. 업종 행의 비율은 공표값 그대로다.
    select o.*,
           row_number() over (partition by o.district_id
                              order by o.similr_induty_stor_co desc, o.svc_induty_cd) as rn
    from latest l
    join district_openclose o on o.district_id = l.district_id and o.quarter = l.quarter
  ),
  rows_out as (
    select hd.status,
           null::text as district_id, null::text as district_nm, null::text as district_type,
           null::text as latest_quarter,
           null::jsonb as quarters, null::jsonb as industries, null::jsonb as other_industries,
           0::numeric as sort_area
    from head hd
    where hd.status is not null
    union all
    select case when l.quarter is null then 'no_data' else 'ok' end,
           h.district_id, h.district_nm, h.district_type,
           l.quarter::text,
           (select jsonb_agg(jsonb_build_object(
                     'quarter',               s.quarter::text,
                     'similr_induty_stor_co', s.similr,
                     'stor_co',               s.stor,
                     'frc_stor_co',           s.frc,
                     'opbiz_stor_co',         s.opbiz,
                     'clsbiz_stor_co',        s.clsbiz,
                     -- 서울시 산식 그대로(분모 = 유사 업종 점포 수). 표본이 모자라면 비율은 null —
                     -- 개수만 나간다. 분모가 0 이면 여기서 이미 null 이다(min_similr > 0).
                     'opbiz_rt',  case when s.similr >= c.min_similr
                                       then round(s.opbiz * 100.0 / s.similr, 2) end,
                     'clsbiz_rt', case when s.similr >= c.min_similr
                                       then round(s.clsbiz * 100.0 / s.similr, 2) end)
                   order by s.quarter desc)
              from sums s cross join const c
             where s.district_id = h.district_id),
           (select jsonb_agg(jsonb_build_object(
                     'svc_induty_cd',         r.svc_induty_cd,
                     'svc_induty_cd_nm',      r.svc_induty_cd_nm,
                     'similr_induty_stor_co', r.similr_induty_stor_co,
                     'stor_co',               r.stor_co,
                     'frc_stor_co',           r.frc_stor_co,
                     'opbiz_stor_co',         r.opbiz_stor_co,
                     'opbiz_rt',              r.opbiz_rt,
                     'clsbiz_stor_co',        r.clsbiz_stor_co,
                     'clsbiz_rt',             r.clsbiz_rt)
                   order by r.rn)
              from ranked r
             where r.district_id = h.district_id and r.rn <= 10),
           (select case when count(*) > 0 then jsonb_build_object(
                     'industry_count',        count(*),
                     'similr_induty_stor_co', sum(r.similr_induty_stor_co),
                     'stor_co',               sum(r.stor_co),
                     'frc_stor_co',           sum(r.frc_stor_co),
                     'opbiz_stor_co',         sum(r.opbiz_stor_co),
                     'clsbiz_stor_co',        sum(r.clsbiz_stor_co),
                     'opbiz_rt',  case when sum(r.similr_induty_stor_co) >= max(c.min_similr)
                                       then round(sum(r.opbiz_stor_co) * 100.0
                                                  / sum(r.similr_induty_stor_co), 2) end,
                     'clsbiz_rt', case when sum(r.similr_induty_stor_co) >= max(c.min_similr)
                                       then round(sum(r.clsbiz_stor_co) * 100.0
                                                  / sum(r.similr_induty_stor_co), 2) end) end
              from ranked r cross join const c
             where r.district_id = h.district_id and r.rn > 10),
           h.area_m2
    from hit h
    left join latest l on l.district_id = h.district_id
  )
  select ro.status, ro.district_id, ro.district_nm, ro.district_type, ro.latest_quarter,
         ro.quarters, ro.industries, ro.other_industries, wq.window_quarters
  from rows_out ro cross join wq
  -- 좁은 상권이 더 구체적인 설명이라 먼저 온다(list_building_districts 와 같은 정렬).
  order by ro.sort_area asc, ro.district_id;
$$;

comment on function list_district_openclose(text) is
  '결정 0033 이 필지가 속한 서울시 상권마다(좁은 상권 먼저 · 합치지 않는다) 서울시 상권분석서비스가 '
  '공표한 개업·폐업 — 표 전체 기준 최근 8분기(모든 상권이 같은 창) 안의 상권 합산(유사 업종 점포 수·'
  '점포 수·프랜차이즈·개업·폐업의 합과, '
  '서울시 산식 그대로의 비율 = 개업 합 ÷ 유사 업종 점포 수 합 × 100 · 폐업 같음 · 유사 업종 점포 수 합이 '
  '30 미만이면 비율 null · 창 안에서 그 상권에 빠진 분기는 빠진 채) + 그 상권의 최신 분기 업종별 표(유사 업종 '
  '점포 수 상위 10 · 나머지는 그 밖 N업종 합 · 업종 행의 비율은 공표값 그대로). latest_quarter 는 그 상권이 '
  '창 안에서 실제로 가진 최신 분기다(표 전체 최신과 다를 수 있다). window_quarters 는 그 창의 분기 목록(jsonb · '
  '최신 → 옛 순 · 표가 비었으면 빈 배열)이고 status 와 무관하게 **모든 줄에 같은 값**이다(no_coord·not_seoul·'
  'outside_seoul_district 줄에도). '
  '합산은 업종 행 전부를 더한다(유사 업종 점포 수 0 인데 폐업이 있는 '
  '행도 분자에 든다). status 로 빈 상태를 가른다: no_coord(필지 좌표 없음) → not_seoul(서울 아님) → '
  'outside_seoul_district(서울인데 속한 서울시 상권 없음) — 이 셋은 한 줄만, 아니면 상권마다 ok(창 안에 행 있음) / '
  'no_data(창 안에 행 없음 — 창 밖 옛 분기만 있어도 no_data). 대전은 not_seoul 이다 — 숫자 0 이 아니라 그 자료가 없는 곳이다. '
  'security definer (district_openclose·district·parcel 이 anon 에게 닫혀 있어 소유자 권한으로 대신 '
  '읽는다. 나가는 것은 상권 이름·종류와 서울시 공표 수·비율뿐이다).';

-- 만든 자리에서 다시 닫는다(대시보드 판은 anon 을 붙인다).
revoke all on function list_district_openclose(text) from public, anon, authenticated;

-- 화면이 실제로 부르는 것. public 은 REST 노출에서 빠져 있어(2026-08-24 옛 문 닫기)
-- api 쪽에 통과 함수가 없으면 화면에서 못 부른다.
create or replace function api.list_district_openclose(p_pnu text)
returns table (
  status           text,
  district_id      text,
  district_nm      text,
  district_type    text,
  latest_quarter   text,
  quarters         jsonb,
  industries       jsonb,
  other_industries jsonb,
  window_quarters  jsonb
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.list_district_openclose(p_pnu) $$;

revoke all on function api.list_district_openclose(text) from public, anon, authenticated;
grant execute on function api.list_district_openclose(text) to anon, authenticated;

-- ⛔ public.list_district_openclose 는 끝까지 닫아 둔다 — 통과 함수가 security definer 다.

-- =====================================================================
-- 함수: list_district_openclose_all — 개업·폐업 「전부 보기」 (2026-10-25a · 결정 0038 H · V6)
-- =====================================================================
-- 마이그레이션 supabase/migrations/2026-10-25a_district_openclose_all.sql 머리말 참조.
-- list_district_openclose 의 글 그대로에서 창만 바꿨다(표 전체 최근 8분기 → 표 전체 분기 전부 + total_quarters 칸).
-- ⛔ list_district_openclose 는 그대로다(같은 이름에 인자를 더하면 PGRST203). 화면은 모양 검사기를 함께 쓴다.
create or replace function list_district_openclose_all(p_pnu text)
returns table (
  status           text,
  district_id      text,
  district_nm      text,
  district_type    text,
  latest_quarter   text,
  quarters         jsonb,
  industries       jsonb,
  other_industries jsonb,
  window_quarters  jsonb,
  total_quarters   int
)
language sql
stable
security definer
set search_path = public
as $$
  with recursive const as (
    -- 상권 합산 비율을 내는 최소 표본(결정 0033 결정 7 · 절대 규칙 3) — list_district_openclose 와 같은 값.
    -- ⓘ 창의 크기는 없다 — 이 함수의 창은 표 전체 분기 전부다(결정 0038 H · V6).
    select 30 as min_similr
  ),
  me as (
    -- 좌표가 없으면 아무 상권에도 안 든다는 **단정**이 새어 나가지 않게 따로 가른다(no_coord).
    -- ⛔ pnu 칸은 char(19) — 인자를 그대로 견주면 칸 쪽이 text 로 캐스트돼 색인이 죽는다.
    select p.geom
    from parcel p
    where p.pnu = p_pnu::char(19) and p.geom is not null
  ),
  hit as (
    -- 서울 필지가 담긴 **서울시 상권**만. 술어는 list_building_districts 와 같은 st_contains.
    select d.district_id, d.district_nm, d.district_type, d.area_m2
    from district d cross join me
    where left(p_pnu::char(19), 2) = '11'
      and left(d.sigungu_code, 2) = '11'
      and st_contains(d.geom, me.geom)
  ),
  head as (
    -- 건물 단위 상태 셋 — 판정 순서가 곧 뜻이다(위부터, 서로 배타).
    --   no_coord               필지 좌표 없음(서울이든 아니든 — 모르는 것은 모른다고)
    --   not_seoul              시·도가 서울이 아님(대전 등 — 서울시 자료는 서울 상권만 다룬다)
    --   outside_seoul_district 서울인데 속한 서울시 상권이 없음
    -- 셋 다 아니면 null → 상권마다 ok / no_data 한 줄씩이 대신 나간다.
    select case
             when not exists (select 1 from me) then 'no_coord'
             when left(p_pnu::char(19), 2) <> '11' then 'not_seoul'
             when not exists (select 1 from hit) then 'outside_seoul_district'
           end as status
  ),
  win (quarter, n) as (
    -- **표 전체 분기 전부** — 모든 상권이 같은 창을 본다(상권마다 제 분기만 잡으면 자료가 끊긴 상권이
    -- 몇 해 전 숫자를 '최근'처럼 보인다). 한 분기씩 기본키(첫 칸 quarter)를 거꾸로 짚어 내려가고, 더 옛
    -- 분기가 없으면(max 가 null) 멈춘다 — distinct 로 168만 행을 훑지 않는다.
    select max(o.quarter), 1 from district_openclose o
    union all
    select (select max(o.quarter) from district_openclose o where o.quarter < w.quarter), w.n + 1
    from win w
    where w.quarter is not null
  ),
  wq as (
    -- 창 그 자체(표 전체 분기 전부 · 최신 → 옛 순 · 표가 비었으면 빈 배열)와 그 개수 — 화면이 그 상권의
    -- latest_quarter 와 견주어 "이 상권은 n분기까지"를 말하고, 단추 「전부 보기 (N분기)」의 N 을 이 칸에서
    -- 읽게 **모든 줄에 같은 값**을 싣는다(화면에 분기 수를 박지 않는다). 마지막 null 줄은 세지 않는다.
    select coalesce(jsonb_agg(w.quarter::text order by w.quarter desc)
                      filter (where w.quarter is not null), '[]'::jsonb) as window_quarters,
           count(w.quarter)::int as total_quarters
    from win w
  ),
  qs as (
    -- 창 안의 분기 × 이 필지의 상권. 창 안에서 그 상권에 빠진 분기는 빠진 채 둔다(채우지 않는다).
    select h.district_id, w.quarter
    from hit h cross join win w
    where w.quarter is not null
  ),
  sums as (
    -- ⛔ 그 상권·분기의 업종 행 **전부**를 더한다(결정 0033 결정 7 합산 규칙). 유사 업종 점포 수가
    --   0 인데 개업·폐업이 있는 행(분기 안에 그 업종 마지막 가게까지 닫힘)도 분자에 넣는다 —
    --   닫힌 가게는 실제로 닫혔다. 여기에 유사 업종 점포 수 조건을 걸면 그 가게들이 숫자에서 사라진다.
    select o.district_id, o.quarter,
           sum(o.similr_induty_stor_co) as similr,
           sum(o.stor_co)               as stor,
           sum(o.frc_stor_co)           as frc,
           sum(o.opbiz_stor_co)         as opbiz,
           sum(o.clsbiz_stor_co)        as clsbiz
    from qs
    join district_openclose o on o.district_id = qs.district_id and o.quarter = qs.quarter
    group by o.district_id, o.quarter
  ),
  latest as (
    -- 그 상권이 창 안에서 **실제로 가진** 최신 분기 — 창의 최신(표 전체 최신)과 다를 수 있다
    -- (화면이 "이 상권은 20xx년 n분기까지"라고 따로 말할 수 있게 그대로 돌려준다).
    -- 창 안에 행이 하나도 없으면 여기 없다 → no_data.
    select s.district_id, max(s.quarter) as quarter
    from sums s
    group by s.district_id
  ),
  ranked as (
    -- 최신 분기 업종 행 — 유사 업종 점포 수가 많은 순(같으면 코드 순). 위 10개만 따로 싣고
    -- 나머지는 '그 밖 N업종' 한 덩어리로 더한다. 업종 행의 비율은 공표값 그대로다.
    select o.*,
           row_number() over (partition by o.district_id
                              order by o.similr_induty_stor_co desc, o.svc_induty_cd) as rn
    from latest l
    join district_openclose o on o.district_id = l.district_id and o.quarter = l.quarter
  ),
  rows_out as (
    select hd.status,
           null::text as district_id, null::text as district_nm, null::text as district_type,
           null::text as latest_quarter,
           null::jsonb as quarters, null::jsonb as industries, null::jsonb as other_industries,
           0::numeric as sort_area
    from head hd
    where hd.status is not null
    union all
    select case when l.quarter is null then 'no_data' else 'ok' end,
           h.district_id, h.district_nm, h.district_type,
           l.quarter::text,
           (select jsonb_agg(jsonb_build_object(
                     'quarter',               s.quarter::text,
                     'similr_induty_stor_co', s.similr,
                     'stor_co',               s.stor,
                     'frc_stor_co',           s.frc,
                     'opbiz_stor_co',         s.opbiz,
                     'clsbiz_stor_co',        s.clsbiz,
                     -- 서울시 산식 그대로(분모 = 유사 업종 점포 수). 표본이 모자라면 비율은 null —
                     -- 개수만 나간다. 분모가 0 이면 여기서 이미 null 이다(min_similr > 0).
                     'opbiz_rt',  case when s.similr >= c.min_similr
                                       then round(s.opbiz * 100.0 / s.similr, 2) end,
                     'clsbiz_rt', case when s.similr >= c.min_similr
                                       then round(s.clsbiz * 100.0 / s.similr, 2) end)
                   order by s.quarter desc)
              from sums s cross join const c
             where s.district_id = h.district_id),
           (select jsonb_agg(jsonb_build_object(
                     'svc_induty_cd',         r.svc_induty_cd,
                     'svc_induty_cd_nm',      r.svc_induty_cd_nm,
                     'similr_induty_stor_co', r.similr_induty_stor_co,
                     'stor_co',               r.stor_co,
                     'frc_stor_co',           r.frc_stor_co,
                     'opbiz_stor_co',         r.opbiz_stor_co,
                     'opbiz_rt',              r.opbiz_rt,
                     'clsbiz_stor_co',        r.clsbiz_stor_co,
                     'clsbiz_rt',             r.clsbiz_rt)
                   order by r.rn)
              from ranked r
             where r.district_id = h.district_id and r.rn <= 10),
           (select case when count(*) > 0 then jsonb_build_object(
                     'industry_count',        count(*),
                     'similr_induty_stor_co', sum(r.similr_induty_stor_co),
                     'stor_co',               sum(r.stor_co),
                     'frc_stor_co',           sum(r.frc_stor_co),
                     'opbiz_stor_co',         sum(r.opbiz_stor_co),
                     'clsbiz_stor_co',        sum(r.clsbiz_stor_co),
                     'opbiz_rt',  case when sum(r.similr_induty_stor_co) >= max(c.min_similr)
                                       then round(sum(r.opbiz_stor_co) * 100.0
                                                  / sum(r.similr_induty_stor_co), 2) end,
                     'clsbiz_rt', case when sum(r.similr_induty_stor_co) >= max(c.min_similr)
                                       then round(sum(r.clsbiz_stor_co) * 100.0
                                                  / sum(r.similr_induty_stor_co), 2) end) end
              from ranked r cross join const c
             where r.district_id = h.district_id and r.rn > 10),
           h.area_m2
    from hit h
    left join latest l on l.district_id = h.district_id
  )
  select ro.status, ro.district_id, ro.district_nm, ro.district_type, ro.latest_quarter,
         ro.quarters, ro.industries, ro.other_industries, wq.window_quarters, wq.total_quarters
  from rows_out ro cross join wq
  -- 좁은 상권이 더 구체적인 설명이라 먼저 온다(list_building_districts 와 같은 정렬).
  order by ro.sort_area asc, ro.district_id;
$$;

comment on function list_district_openclose_all(text) is
  '결정 0038 H(V6 · 2026-10-25a) 개업·폐업 카드의 「전부 보기」 — list_district_openclose 와 같은 모양·같은 셈(상권마다 · '
  '좁은 상권 먼저 · 서울시 산식 그대로의 비율 · 유사 업종 점포 수 합 30 미만이면 비율 null · 빠진 분기는 빠진 채 · '
  '최신 분기 업종 상위 10 + 그 밖 N업종 · status 다섯 갈래)인데 창만 다르다: 표 전체 기준 최근 8분기가 아니라 **표 전체 분기 전부** '
  '(모든 상권이 같은 창). window_quarters 는 그 전부(최신 → 옛 순 · 표가 비었으면 빈 배열)이고 total_quarters 는 그 개수다 — '
  '둘 다 status 와 무관하게 모든 줄에 같은 값이다. latest_quarter 는 그 상권이 실제로 가진 최신 분기다(표 전체 최신과 다를 수 있다 — '
  '8분기 창에서 no_data 이던 상권이 여기서 ok 로 바뀔 수 있으니 화면은 그 분기를 꼭 함께 적는다). '
  'list_district_openclose 는 그대로 둔다(같은 이름에 인자를 더하면 PostgREST 가 못 고른다 — PGRST203). '
  'security definer (district_openclose·district·parcel 이 anon 에게 닫혀 있어 소유자 권한으로 대신 '
  '읽는다. 나가는 것은 상권 이름·종류와 서울시 공표 수·비율뿐이다).';

-- 만든 자리에서 다시 닫는다(대시보드 판은 anon 을 붙인다).
revoke all on function list_district_openclose_all(text) from public, anon, authenticated;

-- 화면이 실제로 부르는 것. public 은 REST 노출에서 빠져 있어(2026-08-24 옛 문 닫기)
-- api 쪽에 통과 함수가 없으면 화면에서 못 부른다.
create or replace function api.list_district_openclose_all(p_pnu text)
returns table (
  status           text,
  district_id      text,
  district_nm      text,
  district_type    text,
  latest_quarter   text,
  quarters         jsonb,
  industries       jsonb,
  other_industries jsonb,
  window_quarters  jsonb,
  total_quarters   int
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.list_district_openclose_all(p_pnu) $$;

revoke all on function api.list_district_openclose_all(text) from public, anon, authenticated;
grant execute on function api.list_district_openclose_all(text) to anon, authenticated;

-- ⛔ public.list_district_openclose_all 는 끝까지 닫아 둔다 — 통과 함수가 security definer 다.

-- =====================================================================
-- 표·함수: 서울 상권 4종 — 추정매출 · 길단위인구 · 상주인구 · 직장인구 (2026-10-31a · 결정 0045 PR②)
-- =====================================================================
-- 서울시 상권분석서비스 열린 API 네 종의 공표값을 그대로 담는다(우리가 계산하는 것은 함수의 상권 합 — 업종 행의
-- 더하기 — 뿐이다). 적재는 scripts/collectors/load_seoul_trdar.py(네 표를 한 트랜잭션으로 · 분할 적재 금지).
-- 칸 이름은 API 칸 이름의 소문자 그대로다. 숫자는 API 가 실수 꼴(157199.0)로 주는 정수값이다(적재기가 정수로 옮기고,
-- 소수 꼬리가 0 이 아니면 멈춘다).
-- 이 표들은 get_data_freshness 가 읽으므로(분기 · 표지) 그 함수보다 **앞**에 둔다.
create table if not exists district_sales (
  quarter                    char(5) not null,      -- '20262' (서울시 표기 YYYYQ · Q 없음 — district_openclose 와 같다)
  district_id                text    not null references district(district_id),
  svc_induty_cd              text    not null,      -- 서울시 서비스 업종 100종 코드 (CS100001 …)
  svc_induty_cd_nm           text,
  thsmon_selng_amt           bigint,                -- 당월 매출 금액(원) — 상권 합은 int4 를 넘는다
  thsmon_selng_co            int,                   -- 당월 매출 건수
  mdwk_selng_amt             bigint,                -- 주중
  wkend_selng_amt            bigint,                -- 주말
  mon_selng_amt              bigint,
  tues_selng_amt             bigint,
  wed_selng_amt              bigint,
  thur_selng_amt             bigint,
  fri_selng_amt              bigint,
  sat_selng_amt              bigint,
  sun_selng_amt              bigint,
  tmzon_00_06_selng_amt      bigint,                -- 시간대
  tmzon_06_11_selng_amt      bigint,
  tmzon_11_14_selng_amt      bigint,
  tmzon_14_17_selng_amt      bigint,
  tmzon_17_21_selng_amt      bigint,
  tmzon_21_24_selng_amt      bigint,
  ml_selng_amt               bigint,                -- 성별
  fml_selng_amt              bigint,
  agrde_10_selng_amt         bigint,                -- 연령대
  agrde_20_selng_amt         bigint,
  agrde_30_selng_amt         bigint,
  agrde_40_selng_amt         bigint,
  agrde_50_selng_amt         bigint,
  agrde_60_above_selng_amt   bigint,
  mdwk_selng_co              int,
  wkend_selng_co             int,
  mon_selng_co               int,
  tues_selng_co              int,
  wed_selng_co               int,
  thur_selng_co              int,
  fri_selng_co               int,
  sat_selng_co               int,
  sun_selng_co               int,
  tmzon_00_06_selng_co       int,
  tmzon_06_11_selng_co       int,
  tmzon_11_14_selng_co       int,
  tmzon_14_17_selng_co       int,
  tmzon_17_21_selng_co       int,
  tmzon_21_24_selng_co       int,
  ml_selng_co                int,
  fml_selng_co               int,
  agrde_10_selng_co          int,
  agrde_20_selng_co          int,
  agrde_30_selng_co          int,
  agrde_40_selng_co          int,
  agrde_50_selng_co          int,
  agrde_60_above_selng_co    int,
  source_nm                  text,                  -- raw 파일 이름(어느 판에서 왔나)
  loaded_at                  timestamptz default now(),
  primary key (quarter, district_id, svc_induty_cd)
);

comment on table district_sales is '결정 0045 서울시 상권분석서비스 추정매출(OA-15572 · VwsmTrdarSelngQq) 공표값 그대로 — (분기, 상권, 업종) 한 줄. 서울시가 카드 결제 금액을 바탕으로 추정해 공표한 값이다(산출식은 서울시 몫 · 우리는 더하기만 한다). 상권 합계 행은 원본에 없다(업종 행을 더한다). 공개키 읽기 금지 — 화면은 list_district_sales 로만 읽는다';

-- 함수가 상권별로 최근 분기를 읽는 길. max(quarter)(신선도)는 기본키(첫 칸 quarter)가 받친다.
create index if not exists idx_district_sales_district on district_sales (district_id, quarter);

alter table district_sales enable row level security;

-- ⛔ Supabase 는 새 표를 anon 에 자동으로 연다(pg_default_acl) — 만든 자리에서 닫는다.
revoke all on district_sales from public, anon, authenticated;

create table if not exists district_pop_flow (
  quarter                    char(5) not null,      -- '20262'
  district_id                text    not null references district(district_id),
  tot_flpop_co               bigint,                -- 총 길단위인구(서울시 칸 이름은 「유동인구」 · 단위 미표기)
  ml_flpop_co                bigint,
  fml_flpop_co               bigint,
  agrde_10_flpop_co          bigint,
  agrde_20_flpop_co          bigint,
  agrde_30_flpop_co          bigint,
  agrde_40_flpop_co          bigint,
  agrde_50_flpop_co          bigint,
  agrde_60_above_flpop_co    bigint,
  tmzon_00_06_flpop_co       bigint,
  tmzon_06_11_flpop_co       bigint,
  tmzon_11_14_flpop_co       bigint,
  tmzon_14_17_flpop_co       bigint,
  tmzon_17_21_flpop_co       bigint,
  tmzon_21_24_flpop_co       bigint,
  mon_flpop_co               bigint,
  tues_flpop_co              bigint,
  wed_flpop_co               bigint,
  thur_flpop_co              bigint,
  fri_flpop_co               bigint,
  sat_flpop_co               bigint,
  sun_flpop_co               bigint,
  source_nm                  text,
  loaded_at                  timestamptz default now(),
  primary key (quarter, district_id)
);

comment on table district_pop_flow is '결정 0045 서울시 상권분석서비스 길단위인구(OA-15568 · VwsmTrdarFlpopQq) 공표값 그대로 — (분기, 상권) 한 줄. 서울시 칸 이름은 「유동인구」이고 단위(일평균·분기 합)는 원문에 적혀 있지 않다. 공개키 읽기 금지 — 화면은 list_district_pop 으로만 읽는다';

create index if not exists idx_district_pop_flow_district on district_pop_flow (district_id, quarter);

alter table district_pop_flow enable row level security;

revoke all on district_pop_flow from public, anon, authenticated;

create table if not exists district_pop_resident (
  quarter                    char(5) not null,      -- '20262' — ⚠️ 값은 4분기 코드에서만 바뀐다(seoul_trdar_release)
  district_id                text    not null references district(district_id),
  tot_repop_co               int,                   -- 총 상주인구
  ml_repop_co                int,
  fml_repop_co               int,
  agrde_10_repop_co          int,
  agrde_20_repop_co          int,
  agrde_30_repop_co          int,
  agrde_40_repop_co          int,
  agrde_50_repop_co          int,
  agrde_60_above_repop_co    int,
  mag_10_repop_co            int,                   -- 남성 연령대
  mag_20_repop_co            int,
  mag_30_repop_co            int,
  mag_40_repop_co            int,
  mag_50_repop_co            int,
  mag_60_above_repop_co      int,
  fag_10_repop_co            int,                   -- 여성 연령대
  fag_20_repop_co            int,
  fag_30_repop_co            int,
  fag_40_repop_co            int,
  fag_50_repop_co            int,
  fag_60_above_repop_co      int,
  tot_hshld_co               int,                   -- 총 가구
  apt_hshld_co               int,                   -- 아파트 가구
  non_apt_hshld_co           int,                   -- 비아파트 가구
  source_nm                  text,
  loaded_at                  timestamptz default now(),
  primary key (quarter, district_id)
);

comment on table district_pop_resident is '결정 0045 서울시 상권분석서비스 상주인구(OA-15584 · VwsmTrdarRepopQq) 공표값 그대로 — (분기, 상권) 한 줄. 서울시가 1년 중 4분기에 한 번 값을 바꾸고 다음 해 1·2·3분기는 같은 값이다(10-31 실측: 20234 값이 20262 까지 그대로 — 2024·2025 갱신 건너뜀). 「YYYY년 기준」은 seoul_trdar_release.value_quarter 로 쓴다. 공개키 읽기 금지';

create index if not exists idx_district_pop_resident_district on district_pop_resident (district_id, quarter);

alter table district_pop_resident enable row level security;

revoke all on district_pop_resident from public, anon, authenticated;

create table if not exists district_pop_worker (
  quarter                       char(5) not null,   -- '20262' — ⚠️ 값은 4분기 코드에서만 바뀐다(seoul_trdar_release)
  district_id                   text    not null references district(district_id),
  tot_wrc_popltn_co             int,                -- 총 직장인구
  ml_wrc_popltn_co              int,
  fml_wrc_popltn_co             int,
  agrde_10_wrc_popltn_co        int,
  agrde_20_wrc_popltn_co        int,
  agrde_30_wrc_popltn_co        int,
  agrde_40_wrc_popltn_co        int,
  agrde_50_wrc_popltn_co        int,
  agrde_60_above_wrc_popltn_co  int,
  mag_10_wrc_popltn_co          int,
  mag_20_wrc_popltn_co          int,
  mag_30_wrc_popltn_co          int,
  mag_40_wrc_popltn_co          int,
  mag_50_wrc_popltn_co          int,
  mag_60_above_wrc_popltn_co    int,
  fag_10_wrc_popltn_co          int,
  fag_20_wrc_popltn_co          int,
  fag_30_wrc_popltn_co          int,
  fag_40_wrc_popltn_co          int,
  fag_50_wrc_popltn_co          int,
  fag_60_above_wrc_popltn_co    int,
  source_nm                     text,
  loaded_at                     timestamptz default now(),
  primary key (quarter, district_id)
);

comment on table district_pop_worker is '결정 0045 서울시 상권분석서비스 직장인구(OA-15569 · VwsmTrdarWrcPopltnQq) 공표값 그대로 — (분기, 상권) 한 줄. 서울시가 1년 중 4분기에 한 번 값을 바꾸고 다음 해 1·2·3분기는 같은 값이다(10-31 실측: 20244 값이 20262 까지 그대로). 「YYYY년 기준」은 seoul_trdar_release.value_quarter 로 쓴다. 공개키 읽기 금지';

create index if not exists idx_district_pop_worker_district on district_pop_worker (district_id, quarter);

alter table district_pop_worker enable row level security;

revoke all on district_pop_worker from public, anon, authenticated;

-- 네 표의 표지 — 적재기가 같은 트랜잭션에서 네 줄을 올린다. value_quarter 는 이웃 분기의 상권별 숫자를 견주어
-- 「하나라도 바뀐 상권이 있는 마지막 분기」를 적재기가 계산한 것이다(매출·길단위인구는 분기마다 바뀌어 max 와 같다).
create table if not exists seoul_trdar_release (
  tbl            text        primary key,           -- district_sales · district_pop_flow · district_pop_resident · district_pop_worker
  max_quarter    char(5)     not null,              -- 그 표에 든 가장 최근 분기
  value_quarter  char(5)     not null,              -- 값이 마지막으로 바뀐 분기
  loaded_at      timestamptz not null default now(),
  check (value_quarter <= max_quarter)
);

comment on table seoul_trdar_release is '결정 0045 서울 상권 4종의 표지 — 표마다 가장 최근 분기(max_quarter)와 값이 마지막으로 바뀐 분기(value_quarter). 상주 2024·2025 갱신 건너뜀 실측 10-31(서울시 공지 「1년 중 4분기에 한 번」과 다르다) — 그래서 「다음 갱신 예정」은 계산하지 않고 이 값만 적는다. 공개키 읽기 금지';

alter table seoul_trdar_release enable row level security;

revoke all on seoul_trdar_release from public, anon, authenticated;

create or replace function list_district_sales(p_pnu text)
returns table (
  status           text,
  district_id      text,
  district_nm      text,
  district_type    text,
  latest_quarter   text,
  window_quarters  text[],
  trend            jsonb,
  top              jsonb,
  rest_cnt         int,
  rest_amt         bigint,
  rest_co          bigint,
  industries       jsonb
)
language sql
stable
security definer
set search_path = public
as $$
  with recursive const as (
    -- 보는 분기 창의 크기 · 따로 싣는 상위 업종 수 · 업종 전부의 상한. 셋 다 한 곳에만 적는다.
    select 8 as n_quarters, 5 as n_top, 100 as n_industries
  ),
  me as (
    -- 좌표가 없으면 아무 상권에도 안 든다는 **단정**이 새어 나가지 않게 따로 가른다(no_coord).
    -- ⛔ pnu 칸은 char(19) — 인자를 그대로 견주면 칸 쪽이 text 로 캐스트돼 색인이 죽는다.
    select p.geom
    from parcel p
    where p.pnu = p_pnu::char(19) and p.geom is not null
  ),
  hit as (
    -- 서울 필지가 담긴 **서울시 상권**만. 술어는 list_building_districts 와 같은 st_contains.
    select d.district_id, d.district_nm, d.district_type, d.area_m2
    from district d cross join me
    where left(p_pnu::char(19), 2) = '11'
      and left(d.sigungu_code, 2) = '11'
      and st_contains(d.geom, me.geom)
  ),
  head as (
    -- 건물 단위 상태 셋 — 판정 순서가 곧 뜻이다(위부터, 서로 배타).
    --   no_coord               필지 좌표 없음(서울이든 아니든 — 모르는 것은 모른다고)
    --   not_seoul              시·도가 서울이 아님(대전 등 — 서울시 자료는 서울 상권만 다룬다)
    --   outside_seoul_district 서울인데 속한 서울시 상권이 없음
    -- 셋 다 아니면 null → 상권마다 ok / no_data 한 줄씩이 대신 나간다.
    select case
             when not exists (select 1 from me) then 'no_coord'
             when left(p_pnu::char(19), 2) <> '11' then 'not_seoul'
             when not exists (select 1 from hit) then 'outside_seoul_district'
           end as status
  ),
  win (quarter, n) as (
    -- **표 전체** 기준 가장 최근 8분기 — 모든 상권이 같은 창을 본다(list_district_openclose 와 같은 꼴 · 상권마다
    -- 제 최신 8분기를 잡으면 자료가 끊긴 상권이 몇 해 전 숫자를 '최근'처럼 보인다). 한 분기씩 기본키(첫 칸
    -- quarter)를 거꾸로 짚어 내려간다 — distinct 로 수십만 행을 훑지 않는다.
    select max(o.quarter), 1 from district_sales o
    union all
    select (select max(o.quarter) from district_sales o where o.quarter < w.quarter), w.n + 1
    from win w cross join const c
    where w.n < c.n_quarters and w.quarter is not null
  ),
  wq as (
    -- 창 그 자체(최신 → 옛 순 · 표가 비었으면 빈 배열) — **모든 줄에 같은 값**을 싣는다.
    select coalesce(array_agg(w.quarter::text order by w.quarter desc)
                      filter (where w.quarter is not null), '{}'::text[]) as window_quarters
    from win w
  ),
  qs as (
    -- 창 안의 분기 × 이 필지의 상권. 창 안에서 그 상권에 빠진 분기는 빠진 채 둔다(채우지 않는다).
    select h.district_id, w.quarter
    from hit h cross join win w
    where w.quarter is not null
  ),
  sums as (
    -- 그 상권·분기의 업종 행 **전부**를 더한다(당월 매출 금액·건수 — 서울시가 상권 합계 행을 안 준다).
    select o.district_id, o.quarter,
           sum(o.thsmon_selng_amt) as amt,
           sum(o.thsmon_selng_co)  as co
    from qs
    join district_sales o on o.district_id = qs.district_id and o.quarter = qs.quarter
    group by o.district_id, o.quarter
  ),
  latest as (
    -- 그 상권이 창 안에서 **실제로 가진** 최신 분기(표 전체 최신과 다를 수 있다). 창 안에 행이 없으면 여기 없다 → no_data.
    select s.district_id, max(s.quarter) as quarter
    from sums s
    group by s.district_id
  ),
  ranked as (
    -- 최신 분기 업종 행 — 당월 매출 금액이 큰 순(같으면 코드 순).
    select o.*,
           row_number() over (partition by o.district_id
                              order by o.thsmon_selng_amt desc, o.svc_induty_cd) as rn
    from latest l
    join district_sales o on o.district_id = l.district_id and o.quarter = l.quarter
  ),
  rest as (
    -- 상위 5 밖 업종 — 수와 합(한 덩어리).
    select r.district_id,
           count(*)::int                    as cnt,
           sum(r.thsmon_selng_amt)::bigint  as amt,
           sum(r.thsmon_selng_co)::bigint   as co
    from ranked r cross join const c
    where r.rn > c.n_top
    group by r.district_id
  ),
  rows_out as (
    select hd.status,
           null::text as district_id, null::text as district_nm, null::text as district_type,
           null::text as latest_quarter,
           null::jsonb as trend, null::jsonb as top,
           null::int as rest_cnt, null::bigint as rest_amt, null::bigint as rest_co,
           null::jsonb as industries,
           0::numeric as sort_area
    from head hd
    where hd.status is not null
    union all
    select case when l.quarter is null then 'no_data' else 'ok' end,
           h.district_id, h.district_nm, h.district_type,
           l.quarter::text,
           (select jsonb_agg(jsonb_build_object(
                     'quarter', s.quarter::text,
                     'amt',     s.amt,
                     'co',      s.co)
                   order by s.quarter desc)
              from sums s
             where s.district_id = h.district_id),
           (select jsonb_agg(jsonb_build_object(
                     'cd',        r.svc_induty_cd,
                     'nm',        r.svc_induty_cd_nm,
                     'amt',       r.thsmon_selng_amt,
                     'co',        r.thsmon_selng_co,
                     'mdwk_amt',  r.mdwk_selng_amt,
                     'wkend_amt', r.wkend_selng_amt)
                   order by r.rn)
              from ranked r cross join const c
             where r.district_id = h.district_id and r.rn <= c.n_top),
           case when l.quarter is not null then coalesce(rs.cnt, 0) end,
           case when l.quarter is not null then coalesce(rs.amt, 0) end,
           case when l.quarter is not null then coalesce(rs.co, 0) end,
           (select jsonb_agg(jsonb_build_object(
                     'cd',  r.svc_induty_cd,
                     'nm',  r.svc_induty_cd_nm,
                     'amt', r.thsmon_selng_amt,
                     'co',  r.thsmon_selng_co)
                   order by r.rn)
              from ranked r cross join const c
             where r.district_id = h.district_id and r.rn <= c.n_industries),
           h.area_m2
    from hit h
    left join latest l on l.district_id = h.district_id
    left join rest rs on rs.district_id = h.district_id
  )
  select ro.status, ro.district_id, ro.district_nm, ro.district_type, ro.latest_quarter,
         wq.window_quarters, ro.trend, ro.top, ro.rest_cnt, ro.rest_amt, ro.rest_co, ro.industries
  from rows_out ro cross join wq
  -- 좁은 상권이 더 구체적인 설명이라 먼저 온다(list_building_districts 와 같은 정렬).
  order by ro.sort_area asc, ro.district_id;
$$;

comment on function list_district_sales(text) is
  '결정 0045 이 필지가 속한 서울시 상권마다(좁은 상권 먼저 · 합치지 않는다) 서울시 상권분석서비스가 공표한 '
  '추정매출 — 표 전체 기준 최근 8분기(모든 상권이 같은 창) 안의 상권 합(trend: 분기마다 당월 매출 금액 합 amt · '
  '건수 합 co · 최신 → 옛 순 · 창 안에서 그 상권에 빠진 분기는 빠진 채) + 그 상권의 최신 분기 업종 상위 5(top: '
  '당월 매출 금액 큰 순 · 같으면 코드 순 · 주중·주말 금액 포함) + 그 밖 업종 수·금액 합·건수 합(rest_cnt·rest_amt·'
  'rest_co) + 최신 분기 업종 전부(industries · 같은 차례 · 상한 100). latest_quarter 는 그 상권이 창 안에서 실제로 '
  '가진 최신 분기다. window_quarters 는 창의 분기 목록(최신 → 옛 순 · 표가 비었으면 빈 배열)이고 모든 줄에 같은 값이다. '
  '상권 찾기·status 는 list_district_openclose 와 같은 글이다: no_coord(필지 좌표 없음) → not_seoul(서울 아님) → '
  'outside_seoul_district(서울인데 속한 서울시 상권 없음) — 이 셋은 한 줄만, 아니면 상권마다 ok / no_data(창 안에 행 없음). '
  '값은 서울시가 카드 결제 금액을 바탕으로 추정해 공표한 상권 값이며 이 건물의 매출이 아니다. '
  'security definer (district_sales·district·parcel 이 anon 에게 닫혀 있어 소유자 권한으로 대신 읽는다. '
  '나가는 것은 상권 이름·종류와 서울시 공표 금액·건수뿐이다).';

-- 만든 자리에서 다시 닫는다(대시보드 판은 anon 을 붙인다).
revoke all on function list_district_sales(text) from public, anon, authenticated;

-- 화면이 실제로 부르는 것. public 은 REST 노출에서 빠져 있어(2026-08-24 옛 문 닫기)
-- api 쪽에 통과 함수가 없으면 화면에서 못 부른다.
create or replace function api.list_district_sales(p_pnu text)
returns table (
  status           text,
  district_id      text,
  district_nm      text,
  district_type    text,
  latest_quarter   text,
  window_quarters  text[],
  trend            jsonb,
  top              jsonb,
  rest_cnt         int,
  rest_amt         bigint,
  rest_co          bigint,
  industries       jsonb
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.list_district_sales(p_pnu) $$;

revoke all on function api.list_district_sales(text) from public, anon, authenticated;
grant execute on function api.list_district_sales(text) to anon, authenticated;

-- ⛔ public.list_district_sales 는 끝까지 닫아 둔다 — 통과 함수가 security definer 다.

create or replace function list_district_pop(p_pnu text)
returns table (
  status                  text,
  district_id             text,
  district_nm             text,
  district_type           text,
  flow_table_quarter      char(5),
  flow_quarter            char(5),
  flow                    jsonb,
  resident_value_quarter  char(5),
  resident_last_quarter   char(5),
  resident                jsonb,
  worker_value_quarter    char(5),
  worker_last_quarter     char(5),
  worker                  jsonb
)
language sql
stable
security definer
set search_path = public
as $$
  with me as (
    -- 좌표가 없으면 아무 상권에도 안 든다는 **단정**이 새어 나가지 않게 따로 가른다(no_coord).
    -- ⛔ pnu 칸은 char(19) — 인자를 그대로 견주면 칸 쪽이 text 로 캐스트돼 색인이 죽는다.
    select p.geom
    from parcel p
    where p.pnu = p_pnu::char(19) and p.geom is not null
  ),
  hit as (
    -- 서울 필지가 담긴 **서울시 상권**만. 술어는 list_building_districts 와 같은 st_contains.
    select d.district_id, d.district_nm, d.district_type, d.area_m2
    from district d cross join me
    where left(p_pnu::char(19), 2) = '11'
      and left(d.sigungu_code, 2) = '11'
      and st_contains(d.geom, me.geom)
  ),
  head as (
    -- 건물 단위 상태 셋 — 판정 순서가 곧 뜻이다(위부터, 서로 배타).
    --   no_coord               필지 좌표 없음(서울이든 아니든 — 모르는 것은 모른다고)
    --   not_seoul              시·도가 서울이 아님(대전 등 — 서울시 자료는 서울 상권만 다룬다)
    --   outside_seoul_district 서울인데 속한 서울시 상권이 없음
    -- 셋 다 아니면 null → 상권마다 ok / no_data 한 줄씩이 대신 나간다.
    select case
             when not exists (select 1 from me) then 'no_coord'
             when left(p_pnu::char(19), 2) <> '11' then 'not_seoul'
             when not exists (select 1 from hit) then 'outside_seoul_district'
           end as status
  ),
  rel as (
    -- 상주·직장의 「값이 마지막으로 바뀐 분기」(value_quarter)와 그 표의 가장 최근 분기(max_quarter) — 표 전체 기준
    -- 하나(적재기가 표지에 적는다 · 상권마다 아니다). 길단위인구는 표 전체 최신 분기 — 화면이 그 상권의 분기와 견주어
    -- 「이 상권 자료는 ○분기까지」를 쓸 수 있게 모든 상권 줄에 같은 값을 싣는다.
    select (select r.value_quarter from seoul_trdar_release r where r.tbl = 'district_pop_resident') as resident_vq,
           (select r.max_quarter   from seoul_trdar_release r where r.tbl = 'district_pop_resident') as resident_mq,
           (select r.value_quarter from seoul_trdar_release r where r.tbl = 'district_pop_worker')   as worker_vq,
           (select r.max_quarter   from seoul_trdar_release r where r.tbl = 'district_pop_worker')   as worker_mq,
           (select max(o.quarter) from district_pop_flow o)                                          as flow_tq
  ),
  rows_out as (
    select hd.status,
           null::text as district_id, null::text as district_nm, null::text as district_type,
           null::char(5) as flow_table_quarter, null::char(5) as flow_quarter, null::jsonb as flow,
           null::char(5) as resident_value_quarter, null::char(5) as resident_last_quarter, null::jsonb as resident,
           null::char(5) as worker_value_quarter, null::char(5) as worker_last_quarter, null::jsonb as worker,
           0::numeric as sort_area
    from head hd
    where hd.status is not null
    union all
    -- 셋 중 그 상권에 자료가 없는 것은 그 칸(분기·값)만 null — 셋 다 없을 때만 no_data.
    -- ⛔ 상주·직장 값은 **표지의 max_quarter 분기 행**에서만 읽는다 — 그 상권이 옛 분기에서 끊겼으면(10-31 raw 실측:
    --   상주 4곳 · 직장 2곳) 옛 값을 「YYYY년 기준」으로 내보내지 않고 그 칸을 비운다. 그 상권이 가진 마지막 분기는
    --   *_last_quarter 로 따로 준다(화면이 「이 상권 자료는 ○분기까지」를 쓸 수 있게).
    select case when f.quarter is null and rs.quarter is null and wk.quarter is null
                then 'no_data' else 'ok' end,
           h.district_id, h.district_nm, h.district_type,
           rel.flow_tq,
           f.quarter,
           case when f.quarter is not null then jsonb_build_object(
             'tot',            f.tot_flpop_co,
             'ml',             f.ml_flpop_co,
             'fml',            f.fml_flpop_co,
             'agrde_10',       f.agrde_10_flpop_co,
             'agrde_20',       f.agrde_20_flpop_co,
             'agrde_30',       f.agrde_30_flpop_co,
             'agrde_40',       f.agrde_40_flpop_co,
             'agrde_50',       f.agrde_50_flpop_co,
             'agrde_60_above', f.agrde_60_above_flpop_co,
             'tmzon_00_06',    f.tmzon_00_06_flpop_co,
             'tmzon_06_11',    f.tmzon_06_11_flpop_co,
             'tmzon_11_14',    f.tmzon_11_14_flpop_co,
             'tmzon_14_17',    f.tmzon_14_17_flpop_co,
             'tmzon_17_21',    f.tmzon_17_21_flpop_co,
             'tmzon_21_24',    f.tmzon_21_24_flpop_co,
             'mon',            f.mon_flpop_co,
             'tues',           f.tues_flpop_co,
             'wed',            f.wed_flpop_co,
             'thur',           f.thur_flpop_co,
             'fri',            f.fri_flpop_co,
             'sat',            f.sat_flpop_co,
             'sun',            f.sun_flpop_co) end,
           case when rs.quarter is not null then rel.resident_vq end,
           (select max(o.quarter) from district_pop_resident o where o.district_id = h.district_id),
           case when rs.quarter is not null then jsonb_build_object(
             'tot',            rs.tot_repop_co,
             'ml',             rs.ml_repop_co,
             'fml',            rs.fml_repop_co,
             'agrde_10',       rs.agrde_10_repop_co,
             'agrde_20',       rs.agrde_20_repop_co,
             'agrde_30',       rs.agrde_30_repop_co,
             'agrde_40',       rs.agrde_40_repop_co,
             'agrde_50',       rs.agrde_50_repop_co,
             'agrde_60_above', rs.agrde_60_above_repop_co,
             'mag_10',         rs.mag_10_repop_co,
             'mag_20',         rs.mag_20_repop_co,
             'mag_30',         rs.mag_30_repop_co,
             'mag_40',         rs.mag_40_repop_co,
             'mag_50',         rs.mag_50_repop_co,
             'mag_60_above',   rs.mag_60_above_repop_co,
             'fag_10',         rs.fag_10_repop_co,
             'fag_20',         rs.fag_20_repop_co,
             'fag_30',         rs.fag_30_repop_co,
             'fag_40',         rs.fag_40_repop_co,
             'fag_50',         rs.fag_50_repop_co,
             'fag_60_above',   rs.fag_60_above_repop_co,
             'tot_hshld',      rs.tot_hshld_co,
             'apt_hshld',      rs.apt_hshld_co,
             'non_apt_hshld',  rs.non_apt_hshld_co) end,
           case when wk.quarter is not null then rel.worker_vq end,
           (select max(o.quarter) from district_pop_worker o where o.district_id = h.district_id),
           case when wk.quarter is not null then jsonb_build_object(
             'tot',            wk.tot_wrc_popltn_co,
             'ml',             wk.ml_wrc_popltn_co,
             'fml',            wk.fml_wrc_popltn_co,
             'agrde_10',       wk.agrde_10_wrc_popltn_co,
             'agrde_20',       wk.agrde_20_wrc_popltn_co,
             'agrde_30',       wk.agrde_30_wrc_popltn_co,
             'agrde_40',       wk.agrde_40_wrc_popltn_co,
             'agrde_50',       wk.agrde_50_wrc_popltn_co,
             'agrde_60_above', wk.agrde_60_above_wrc_popltn_co,
             'mag_10',         wk.mag_10_wrc_popltn_co,
             'mag_20',         wk.mag_20_wrc_popltn_co,
             'mag_30',         wk.mag_30_wrc_popltn_co,
             'mag_40',         wk.mag_40_wrc_popltn_co,
             'mag_50',         wk.mag_50_wrc_popltn_co,
             'mag_60_above',   wk.mag_60_above_wrc_popltn_co,
             'fag_10',         wk.fag_10_wrc_popltn_co,
             'fag_20',         wk.fag_20_wrc_popltn_co,
             'fag_30',         wk.fag_30_wrc_popltn_co,
             'fag_40',         wk.fag_40_wrc_popltn_co,
             'fag_50',         wk.fag_50_wrc_popltn_co,
             'fag_60_above',   wk.fag_60_above_wrc_popltn_co) end,
           h.area_m2
    from hit h
    cross join rel
    -- 길단위인구는 그 상권이 가진 **가장 최근 분기** 한 행(색인 (district_id, quarter) 를 거꾸로 한 번 짚는다) ·
    -- 상주·직장은 **표지 max_quarter 분기** 한 행(기본키로 한 번 짚는다 — 없으면 null).
    left join lateral (select o.* from district_pop_flow o
                        where o.district_id = h.district_id order by o.quarter desc limit 1) f on true
    left join district_pop_resident rs on rs.district_id = h.district_id and rs.quarter = rel.resident_mq
    left join district_pop_worker wk on wk.district_id = h.district_id and wk.quarter = rel.worker_mq
  )
  select ro.status, ro.district_id, ro.district_nm, ro.district_type,
         ro.flow_table_quarter, ro.flow_quarter, ro.flow,
         ro.resident_value_quarter, ro.resident_last_quarter, ro.resident,
         ro.worker_value_quarter, ro.worker_last_quarter, ro.worker
  from rows_out ro
  -- 좁은 상권이 더 구체적인 설명이라 먼저 온다(list_building_districts 와 같은 정렬).
  order by ro.sort_area asc, ro.district_id;
$$;

comment on function list_district_pop(text) is
  '결정 0045 이 필지가 속한 서울시 상권마다(좁은 상권 먼저 · 합치지 않는다) 서울시 상권분석서비스가 공표한 '
  '인구 셋 — 길단위인구(flow: 그 상권이 가진 가장 최근 분기 flow_quarter 의 숫자 22칸 · flow_table_quarter = 표 전체 '
  '최신 분기 · 서울시 칸 이름은 「유동인구」 · 단위 미표기) · 상주인구(resident: 표지 seoul_trdar_release 의 그 표 '
  'max_quarter 분기 행의 숫자 24칸 · 가구 셋 포함) · 직장인구(worker: 같은 규칙 · 숫자 21칸). 그 상권이 그 분기 행을 '
  '안 가졌으면(옛 분기에서 끊김) 그 칸은 null 이고 옛 값을 내보내지 않는다 — 그 상권의 마지막 분기는 '
  'resident_last_quarter·worker_last_quarter. '
  '상주·직장은 서울시가 1년 중 4분기에 한 번 값을 바꾸고 다음 해 1·2·3분기가 같은 값이라 「YYYY년 기준」은 '
  'resident_value_quarter·worker_value_quarter(표지의 값이 마지막으로 바뀐 분기 · 표 전체 기준 하나)로 쓴다. '
  '셋 중 그 상권에 자료가 없는 것은 그 칸만 null 이고, 셋 다 없으면 no_data 다. '
  '상권 찾기·status 는 list_district_openclose 와 같은 글이다: no_coord → not_seoul → outside_seoul_district(이 셋은 한 줄만) · '
  '아니면 상권마다 ok / no_data. 값은 상권 단위 공표값이며 이 건물의 인구가 아니다. '
  'security definer (district_pop_*·seoul_trdar_release·district·parcel 이 anon 에게 닫혀 있어 소유자 권한으로 대신 '
  '읽는다. 나가는 것은 상권 이름·종류와 서울시 공표 수뿐이다).';

revoke all on function list_district_pop(text) from public, anon, authenticated;

create or replace function api.list_district_pop(p_pnu text)
returns table (
  status                  text,
  district_id             text,
  district_nm             text,
  district_type           text,
  flow_table_quarter      char(5),
  flow_quarter            char(5),
  flow                    jsonb,
  resident_value_quarter  char(5),
  resident_last_quarter   char(5),
  resident                jsonb,
  worker_value_quarter    char(5),
  worker_last_quarter     char(5),
  worker                  jsonb
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.list_district_pop(p_pnu) $$;

revoke all on function api.list_district_pop(text) from public, anon, authenticated;
grant execute on function api.list_district_pop(text) to anon, authenticated;

-- ⛔ public.list_district_pop 는 끝까지 닫아 둔다 — 통과 함수가 security definer 다.

-- =====================================================================
-- 함수: get_parcel_land_price — 이 땅의 개별공시지가 (2026-10-11b · 결정 0036 결정 7)
-- =====================================================================
-- 마이그레이션 supabase/migrations/2026-10-11b_parcel_land_price.sql 머리말 참조.
-- 층별 화면의 건물 기본 사양 자리에 '개별공시지가 땅 1㎡당 N만원 · YYYY년 공시' 한 줄을 그린다(결정 0036 결정 7).
-- 칸은 브이월드 토지특성 적재 때 이미 채워져 있었는데(parcel.land_price · land_price_year) 화면이 부르는
-- 함수 중 이 칸을 내주는 곳이 없었다. 땅값은 **필지** 값이라 인자는 pnu 다(같은 땅 다른 동이면 같은 값).
-- 값이 없으면 **줄이 아예 없다**(0행) — 0 을 만들어 내지 않는다. 화면도 0행·실패를 '자료 없음'으로 적지 않고
-- 그 줄을 그리지 않는다(실패를 없음으로 말하면 거짓이다).
-- ⓘ land_price 0 은 값이다(적재기가 원본 '0' 을 0 으로 담는다 — 결측과 안 섞는다). 걸러 내지 않는다.
-- ⚠️ 파라미터를 p_ 로 시작하는 이유: 반환 칸 이름(land_price)과 표 칸이 겹쳐도 인자가 섞이지 않게.
create or replace function get_parcel_land_price(p_pnu text)
returns table (
  land_price      integer,
  land_price_year smallint
)
language plpgsql
stable
security definer
set search_path = public
as $$
declare
  -- ⛔ **파라미터를 그대로 쓰지 말 것.** 서명은 text 인데 pnu 칸은 char(19) 다.
  --    `char칸 = text파라미터` 는 칸 쪽이 text 로 캐스트돼 **기본키 색인이 무력해진다**
  --    (2026-08-16b 라이브 실측: 459.8ms ↔ 0.796ms). 안에서 char(19) 로 받아 쓴다.
  v_pnu char(19) := p_pnu;
begin
  -- ⓘ 반환 칸 이름이 plpgsql 변수가 되므로 표 칸은 늘 별칭(p.)을 붙여 읽는다(이름 충돌 오류 방지).
  return query
    select p.land_price, p.land_price_year
      from parcel p
     where p.pnu = v_pnu
       and p.land_price is not null
       and p.land_price_year is not null;
end;
$$;

comment on function get_parcel_land_price(text) is
  '이 필지의 개별공시지가(원/㎡)와 그 공시 기준연도 — 한 줄 또는 0줄(값이나 연도가 없으면 줄이 없다 · '
  '0 을 만들지 않는다). 브이월드 토지특성(parcel.land_price · land_price_year)을 그대로 나른다 — '
  '땅값만이고 공시가격이지 시세가 아니다. 결정 0036 결정 7 · 2026-10-11b. '
  'security definer (parcel 이 anon 에게 닫혀 있어 소유자 권한으로 대신 읽는다. 나가는 것은 숫자 두 개뿐이다).';

-- ⚠️ create or replace 는 권한을 유지하지만, 대시보드가 같은 함수를 다시 만들면
--    Supabase 기본 권한이 anon 을 자동으로 붙인다. 만든 자리에서 다시 닫는다.
revoke all on function get_parcel_land_price(text) from public, anon, authenticated;

-- 화면이 실제로 부르는 것. public 은 REST 노출에서 빠져 있어(2026-08-24 옛 문 닫기)
-- api 쪽에 통과 함수가 없으면 화면에서 못 부른다.
create or replace function api.get_parcel_land_price(p_pnu text)
returns table (
  land_price      integer,
  land_price_year smallint
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.get_parcel_land_price(p_pnu) $$;

revoke all on function api.get_parcel_land_price(text) from public, anon, authenticated;
grant execute on function api.get_parcel_land_price(text) to anon, authenticated;

-- ⛔ public.get_parcel_land_price 는 끝까지 닫아 둔다 — 통과 함수가 security definer 다.

-- =====================================================================
-- 함수: list_floor_industry — 층 목록의 층별 업종 띠 (2026-10-24a · 결정 0038 D · V4)
-- =====================================================================
-- 마이그레이션 supabase/migrations/2026-10-24a_floor_industry.sql 머리말 참조.
-- 층 목록 카드의 층 줄마다 면적 막대 아래 **가는 업종 띠**를 그린다(결정 0038 D · V4) — 색 = 소진공 대분류 ·
-- 길이 = 이 땅 점포 수. 층 줄의 「점포 N」(v_floor_stack.store_cnt)과 **같은 행 집합**을 센다 — 같은 땅(pnu) ·
-- 같은 분기(snapshot_release.published_ym) · 같은 층 번호. 그래서 층 목록에 있는 층이면 그 층 줄들의 합이 곧
-- 그 층의 store_cnt 다(화면이 그 합을 대조해 어긋나면 띠를 통째로 버린다).
-- 층 번호가 없는 가게(floor_no null — 원본에 층이 비었거나 읽을 수 없거나, 숫자 없이 '지'만 적힌 가게)는
-- **한 묶음(na)** 으로 floor_no null 줄에 센다 — 숨기지 않는다(화면 카드 아래 「층 모름 N곳」).
-- ⓘ 층 목록(층별개요)에 없는 층 번호의 가게도 그 층 번호 그대로 나간다 — 「자리 없는 점포」로 묶는 것은 화면이 한다
--   (이 함수는 건물을 모르고 땅만 안다 — 같은 땅 여러 동이면 동마다 같은 답이다 · store_cnt 와 같은 D등급).
-- ⓘ 업종은 대분류(cat_l_cd · cat_l_nm)까지만 나간다 — 상호·소분류·biz_no·좌표는 한 글자도 안 나간다.
-- ⚠️ 파라미터를 p_ 로 시작하는 이유: 반환 칸 이름(floor_no·store_cnt …)과 표 칸이 겹쳐도 인자가 섞이지 않게.
create or replace function list_floor_industry(p_pnu text)
returns table (
  floor_no  smallint,
  cat_l_cd  text,
  cat_l_nm  text,
  store_cnt integer
)
language plpgsql
stable
security definer
set search_path = public
as $$
declare
  -- ⛔ **파라미터를 그대로 쓰지 말 것.** 서명은 text 인데 pnu 칸은 char(19) 다.
  --    `char칸 = text파라미터` 는 칸 쪽이 text 로 캐스트돼 **색인이 무력해진다**
  --    (2026-08-16b 라이브 실측: 459.8ms ↔ 0.796ms). 안에서 char(19) 로 받아 쓴다.
  v_pnu char(19) := p_pnu;
begin
  -- ⓘ 반환 칸 이름이 plpgsql 변수가 되므로 표 칸은 늘 별칭(u.·r.)을 붙여 읽는다(이름 충돌 오류 방지).
  -- ⓘ idx_ub_pnu_cat (pnu, snapshot_ym) include (cat_l_cd, cat_l_nm, …, floor_no …) 하나로 힙에 안 간다
  --   (2026-10-24 운영 읽기 실측 강남파이낸스센터 115점포: Index Only Scan · Heap Fetches 0 · 2.3ms).
  -- ⛔ 분기 조건은 v_floor_stack 의 store_cnt 와 글자 그대로 같다 — 다르면 띠 합이 「점포 N」과 어긋난다.
  return query
    select u.floor_no,
           u.cat_l_cd::text,
           u.cat_l_nm,
           count(*)::int
      from unit_business u
     where u.pnu = v_pnu
       and u.snapshot_ym = (select r.published_ym from snapshot_release r)
     group by u.floor_no, u.cat_l_cd, u.cat_l_nm
     order by u.floor_no desc nulls last, u.cat_l_cd nulls last, u.cat_l_nm nulls last;
end;
$$;

comment on function list_floor_industry(text) is
  '이 필지의 점포를 (층, 소진공 대분류)로 센다 — 층 목록 카드의 층별 업종 띠(결정 0038 D · V4 · 2026-10-24a). '
  '분기 = snapshot_release.published_ym · 같은 땅·같은 분기·같은 층이라 층 목록에 있는 층이면 합이 v_floor_stack.store_cnt 와 같다. '
  '층 번호가 없는 가게는 floor_no null 줄 하나의 묶음(na) · 층 목록에 없는 층 번호는 그대로 나가고 화면이 「자리 없는 점포」로 묶는다. '
  '점포는 땅 단위라 같은 땅 여러 동이면 동마다 같은 답이다(D등급). '
  'security definer (unit_business 가 anon 에게 닫혀 있어 소유자 권한으로 대신 읽는다. 나가는 것은 층·대분류·개수뿐이다).';

-- ⚠️ create or replace 는 권한을 유지하지만, 대시보드가 같은 함수를 다시 만들면
--    Supabase 기본 권한이 anon 을 자동으로 붙인다. 만든 자리에서 다시 닫는다.
revoke all on function list_floor_industry(text) from public, anon, authenticated;

-- 화면이 실제로 부르는 것. public 은 REST 노출에서 빠져 있어(2026-08-24 옛 문 닫기)
-- api 쪽에 통과 함수가 없으면 화면에서 못 부른다.
create or replace function api.list_floor_industry(p_pnu text)
returns table (
  floor_no  smallint,
  cat_l_cd  text,
  cat_l_nm  text,
  store_cnt integer
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.list_floor_industry(p_pnu) $$;

revoke all on function api.list_floor_industry(text) from public, anon, authenticated;
grant execute on function api.list_floor_industry(text) to anon, authenticated;

-- ⛔ public.list_floor_industry 는 끝까지 닫아 둔다 — 통과 함수가 security definer 다.

-- =====================================================================
-- 함수: list_rent_stat_history — 상권 임대 동향의 8분기 흐름 (2026-10-24b · 결정 0038 C · V5)
-- =====================================================================
-- 마이그레이션 supabase/migrations/2026-10-24b_rent_stat_history.sql 머리말 참조.
-- 상권 임대 동향 카드의 **8분기 흐름**(공실률 · ㎡당 임대료 · 투자수익률 작은 그림 셋 · 결정 0038 C · V5)을 먹인다.
-- 이 땅이 속한 부동산원 조사구역마다 **네 종류 × 전 분기**를 한 번에 준다 — 화면은 종류를 바꿀 때 서버를 다시
-- 부르지 않고 이 답에서 고른다.
-- ⛔ 조사구역은 list_rent_stats 와 **같은 길**(필지 → 상권(st_contains) → district_rone_map)로 찾는다 — 아래
--    me·hit·pair 는 그 함수의 글 그대로다(tests/test_rent_stat_history_migration.py 가 글자로 대조한다). 길이
--    갈리면 카드의 값과 흐름이 서로 다른 조사구역을 말한다(에러 없이).
-- ⛔ 역산·환산·평균을 하지 않는다 — 공표값을 그대로 나른다(절대 규칙 5 · 결정 0031). 층별효용비율은 안 나간다.
-- ⛔ 종류(bld_type)끼리 섞지 않는다 — 줄마다 종류를 함께 내보낸다.
-- ⓘ 상권이 여럿이어도 같은 조사구역은 **한 벌만** 나간다(`in (select …)` — 상권마다 되풀이하지 않는다).
--   어느 상권의 줄인지는 list_rent_stats 가 말하고, 화면은 조사구역 이름으로 짝짓는다.
-- ⓘ 빠진 분기는 줄이 없다 — 화면이 "–" 로 둔다(0 으로 메우지 않는다).
-- ⛔ `p_pnu::char(19)` 캐스트를 지우지 말 것 — 컬럼이 char(19) 라 text 와 견주면 **컬럼 쪽**이
--    캐스트돼 인덱스가 통째로 죽는다(2026-08-16b 실측 459.8ms↔0.796ms).
create or replace function list_rent_stat_history(p_pnu text)
returns table (
  rone_region_nm    text,
  bld_type          text,
  quarter           text,
  vacancy_rate      numeric,
  rent_per_m2       numeric,
  yield_rate        numeric,
  income_yield_rate numeric
)
language sql
stable
security definer
set search_path = public
as $$
  with me as (
    -- 좌표가 없으면 아예 답하지 않는다. 여기를 열어 두면 빈손이 "이 자리는 조사 대상이
    -- 아니다"라는 **단정**으로 새어 나간다(list_building_districts 와 같은 원칙).
    select p.geom as g
    from parcel p
    where p.pnu = p_pnu::char(19) and p.geom is not null
  ),
  hit as (
    -- 술어를 st_contains 로 맞춘다 — 결정 0008·0011·0014 의 실측이 이 술어로 나온 숫자다.
    select d.district_id, d.district_nm, d.area_m2
    from district d cross join me
    where st_contains(d.geom, me.g)
  ),
  pair as (
    -- 이을 근거가 없는 상권은 여기서 저절로 빠진다(district_rone_map 에 행이 없다).
    select h.district_id, h.district_nm, h.area_m2, m.rone_region_nm
    from hit h
    join district_rone_map m on m.district_id = h.district_id
  )
  -- ⛔ floor_util_ratio·floor_rent 는 넣지 않는다 — 층별 표는 list_rent_stats 의 최신 한 줄이 맡는다.
  select r.region_nm,
         r.bld_type,
         r.quarter::text,
         r.vacancy_rate,
         r.rent_per_m2,
         r.yield_rate,
         r.income_yield_rate
  from rent_stat r
  where r.region_nm in (select p.rone_region_nm from pair p)
  order by r.region_nm, r.bld_type, r.quarter;
$$;

comment on function list_rent_stat_history(text) is
  '결정 0038 C(V5 · 2026-10-24b) 이 필지가 속한 상권의 부동산원 조사구역마다 임대동향조사 값의 **전 분기** — '
  '조사구역 이름, 건물 종류, 분기, 공실률(%), ㎡당 임대료(천원/㎡ 공표 단위 그대로), 투자수익률(%, 분기 값), '
  '소득수익률(%, 분기 값). 네 종류를 한 번에 준다(화면이 종류를 바꿀 때 서버를 다시 부르지 않는다). '
  '조사구역은 list_rent_stats 와 같은 길(필지 → 상권 → district_rone_map)로 찾는다. '
  '⛔ 역산·환산·평균을 하지 않는다(조사값 그대로 — 층별효용비율은 안 나간다). '
  '⛔ 이을 근거가 없으면 줄이 아예 없다 — 시·도 평균으로 메우지 않는다. 빠진 분기는 줄이 없다(0 으로 안 메운다). '
  'security definer (district·district_rone_map·rent_stat·parcel 이 anon 에게 닫혀 있어 '
  '소유자 권한으로 대신 읽는다. 나가는 것은 조사구역 이름과 공표 통계값뿐이다).';

-- ⚠️ create or replace 는 권한을 유지하지만, 대시보드가 같은 함수를 다시 만들면
--    Supabase 기본 권한이 anon 을 자동으로 붙인다. 만든 자리에서 다시 닫는다.
revoke all on function list_rent_stat_history(text) from public, anon, authenticated;

-- 화면이 실제로 부르는 것. public 은 REST 노출에서 빠져 있어(2026-08-24 옛 문 닫기)
-- api 쪽에 통과 함수가 없으면 화면에서 못 부른다.
create or replace function api.list_rent_stat_history(p_pnu text)
returns table (
  rone_region_nm    text,
  bld_type          text,
  quarter           text,
  vacancy_rate      numeric,
  rent_per_m2       numeric,
  yield_rate        numeric,
  income_yield_rate numeric
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.list_rent_stat_history(p_pnu) $$;

revoke all on function api.list_rent_stat_history(text) from public, anon, authenticated;
grant execute on function api.list_rent_stat_history(text) to anon, authenticated;

-- ⛔ public.list_rent_stat_history 는 끝까지 닫아 둔다 — 통과 함수가 security definer 다.

-- =====================================================================
-- 표·함수: 대전시 동네 폐업 (2026-10-29a · 결정 0044)
-- =====================================================================
-- 대전광역시 상권분석 서비스(8989.daejeon.go.kr)가 내는 **행정동 × 업종(표준산업분류 소분류) × 월 폐업 수**를
-- 공표값 그대로 담고, 대전 건물의 개업·폐업 카드 자리에서 그 건물이 선 동의 분기별 폐업 건수를 보여 준다.
-- ⛔ 대전시는 개업 수를 내지 않는다 — 폐업만 싣는다 · 대전시 점포 수·폐업률(%)은 쓰지 않는다(👤 결정 0044 ⑤).
-- ⛔ 넣는 것은 가게 업종(씨앗 scripts/seeds/daejeon8989_industries.csv 의 y 33종) · 2025-01 이후 달만이다(적재기
--    scripts/collectors/load_daejeon8989_closure.py — 통째 교체 · 받은 날 표지 한 줄).
-- 표 넷은 전부 공개키에게 닫혀 있다(RLS 켬 + 정책 0 + 권한 회수) — 화면은 함수로만 읽는다.
-- 이 표들은 get_data_freshness 가 읽으므로(받은 날 표지) 그 함수보다 **앞**에 둔다.
create table if not exists daejeon_dong_closure (
  ym         text not null check (ym ~ '^\d{4}(0[1-9]|1[0-2])$'),
  dong_nm    text not null,
  induty_nm  text not null,
  clsbiz_co  int  not null check (clsbiz_co > 0),
  primary key (dong_nm, ym, induty_nm)
);

comment on table daejeon_dong_closure is
  '결정 0044 대전시 상권분석 서비스(8989.daejeon.go.kr) 행정동 월별 폐업 수 공표값 그대로 — (행정동, 달, 업종) 한 줄. '
  '가게 업종(씨앗 y 33종) · 2025-01 이후 달만 넣는다(적재기 load_daejeon8989_closure.py 가 통째 교체). '
  '공개키 읽기 금지 — 화면은 get_daejeon_dong_closure 로만 읽는다';
comment on column daejeon_dong_closure.ym is '폐업 년월 YYYYMM(원본 「폐업 년월」 그대로)';
comment on column daejeon_dong_closure.dong_nm is '행정동 이름(원본 「행정동 명」 그대로 — 대전시 자료에는 코드가 없다)';
comment on column daejeon_dong_closure.induty_nm is '업종 이름 — 한국표준산업분류 소분류(원본 「업종분류명(소분류)」 그대로 · 소진공 업종과 다르다)';
comment on column daejeon_dong_closure.clsbiz_co is '폐업 개수(원본 그대로 · 1 이상 — 0 인 줄은 원본에 없다)';

alter table daejeon_dong_closure enable row level security;

-- ⛔ Supabase 는 새 표를 anon 에 자동으로 연다(pg_default_acl) — 만든 자리에서 닫는다.
revoke all on daejeon_dong_closure from public, anon, authenticated;

-- 땅 → 행정동 지도 ⓐ — 소진공 대전 점포 csv 의 지번코드(= PNU)마다 점포가 가장 많은 행정동(동점이면 그 땅은 없다).
create table if not exists daejeon_pnu_dong (
  pnu      char(19) primary key,
  dong_nm  text not null
);

comment on table daejeon_pnu_dong is
  '결정 0044 땅(PNU) → 행정동 이름 ⓐ — 소진공 대전 점포 csv 의 지번코드마다 점포가 가장 많은 행정동(동점이면 뺀다). '
  '대전시 자료에는 행정동 이름만 있어 건물에 붙이는 다리다. 적재기가 폐업 표와 함께 통째 교체한다. 공개키 접근 0';

alter table daejeon_pnu_dong enable row level security;

revoke all on daejeon_pnu_dong from public, anon, authenticated;

-- 땅 → 행정동 지도 ⓑ — 법정동(PNU 앞 10자리)이 소진공 자료에서 행정동 하나로만 이어질 때만.
create table if not exists daejeon_bjd_dong (
  bjd_cd   char(10) primary key,
  dong_nm  text not null
);

comment on table daejeon_bjd_dong is
  '결정 0044 법정동(PNU 앞 10자리) → 행정동 이름 ⓑ — 소진공 대전 점포 csv 에서 그 법정동이 행정동 하나로만 이어질 때만. '
  'ⓐ(daejeon_pnu_dong)에 없는 땅의 대비책이다. 적재기가 통째 교체한다. 공개키 접근 0';

alter table daejeon_bjd_dong enable row level security;

revoke all on daejeon_bjd_dong from public, anon, authenticated;

-- 받은 날 표지 — 한 줄뿐. 함수의 창(받은 날의 달 − 6개월)과 신선도 줄(받은 날 + 3개월)이 이 칸을 읽는다.
create table if not exists daejeon_closure_release (
  id           int primary key default 1 check (id = 1),
  received_on  date not null,
  loaded_at    timestamptz not null default now()
);

comment on table daejeon_closure_release is
  '결정 0044 대전시 동네 폐업 받은 날 표지 — 한 줄뿐(id = 1). 사람이 대전시 사이트에서 한 달씩 받은 날(받은 날 폴더 이름)을 '
  '적재기가 폐업 표와 같은 트랜잭션에서 적는다. 0줄이면 get_daejeon_dong_closure 가 0줄을 준다(화면은 옛 카드 그대로). 공개키 접근 0';
comment on column daejeon_closure_release.received_on is
  '받은 날 — 창의 끝 = 이 날의 달 − 6개월(최근 6개월은 아직 덜 들어온다 · 👤 결정 0044 ③) · 신선도 다음 갱신 예정 = 이 날 + 3개월';

alter table daejeon_closure_release enable row level security;

revoke all on daejeon_closure_release from public, anon, authenticated;

-- 대전 건물의 개업·폐업 카드 자리(결정 0044 ①) — 그 건물이 선 행정동의 분기별 폐업 건수.
-- ⛔ 창 = 2025년 1분기부터, 세 달이 모두 「받은 날의 달 − 6개월」 이하인 분기만, 그중 최근 8분기 ·
--    업종 표 = 창의 최근 4분기 합. 적재기의 START_YM·LAG_MONTHS·MAX_QUARTERS·SUM_QUARTERS 와 같은 수다(시험이 대조).
-- ⛔ `p_pnu::char(19)` 캐스트를 지우지 말 것 — 칸이 char(19) 라 text 와 견주면 **칸 쪽**이 캐스트돼 색인이 죽는다.
create or replace function get_daejeon_dong_closure(p_pnu text)
returns table (
  status        text,
  dong_nm       text,
  received_on   date,
  quarters      jsonb,
  sum_quarters  jsonb,
  clsbiz_sum    int,
  industries    jsonb
)
language sql
stable
security definer
set search_path = public
as $$
  with const as (
    -- 👤 결정 0044 ③ — 2025-01 부터 · 최근 6개월은 뺀다 · 최근 8분기 · 업종 표 = 최근 4분기.
    select date '2025-01-01' as start_month, 6 as lag_months, 8 as max_quarters, 4 as sum_quarters
  ),
  rel as (
    -- 받은 날 표지. 0줄이면(아직 안 넣음) 이 함수도 0줄 — 화면은 옛 카드 그대로 선다.
    select r.received_on from daejeon_closure_release r
  ),
  me as (
    -- ⓐ 땅 → 동 먼저, 없으면 ⓑ 법정동 → 동. 둘 다 없으면 null → no_dong.
    select coalesce(
             (select m.dong_nm from daejeon_pnu_dong m where m.pnu = p_pnu::char(19)),
             (select b.dong_nm from daejeon_bjd_dong b where b.bjd_cd = left(p_pnu::char(19), 10)::char(10))
           ) as dong_nm
  ),
  win as (
    -- 분기 시작 달마다 — 마지막 달(시작 + 2개월)이 「받은 날의 달 − 6개월」 이하인 것만 = 시작이
    -- 「받은 날의 달 − 8개월」 이하. 그중 최근 max_quarters 개.
    select q.qs
    from rel cross join const c
    cross join lateral generate_series(c.start_month::timestamp,
                                       date_trunc('month', rel.received_on::timestamp)
                                         - make_interval(months => c.lag_months + 2),
                                       interval '3 months') as q(qs)
    order by q.qs desc
    limit (select c2.max_quarters from const c2)
  ),
  wq as (
    -- 분기 코드는 서울 개업·폐업 카드와 같은 'YYYYQ' 다섯 자리(화면이 같은 글로 읽는다).
    select w.qs,
           to_char(w.qs, 'YYYY') || extract(quarter from w.qs)::int::text as quarter,
           row_number() over (order by w.qs desc) <= (select c.sum_quarters from const c) as recent
    from win w
  ),
  hits as (
    -- 이 동 · 창 안 세 달의 폐업 줄(표에는 0 인 줄이 없다 — 빈 분기는 아래에서 0 으로 채운다).
    select q.quarter, q.recent, d.induty_nm, d.clsbiz_co
    from wq q
    cross join me
    join daejeon_dong_closure d
      on d.dong_nm = me.dong_nm
     and d.ym between to_char(q.qs, 'YYYYMM') and to_char(q.qs + interval '2 months', 'YYYYMM')
  ),
  st as (
    -- 판정 순서가 곧 뜻이다: 대전이 아님 → 동을 못 찾음 → ok.
    select case
             when left(p_pnu::char(19), 2) is distinct from '30' then 'not_daejeon'
             when me.dong_nm is null then 'no_dong'
             else 'ok'
           end as status,
           me.dong_nm
    from me
  )
  select s.status,
         case when s.status = 'ok' then s.dong_nm end,
         r.received_on,
         -- 창 전부(옛 → 새) · 폐업이 없던 분기도 0 으로(빠진 것이 아니라 0 건이다 — 원본은 0 인 줄을 안 낸다).
         case when s.status = 'ok' then
           (select coalesce(jsonb_agg(jsonb_build_object(
                     'quarter',   q.quarter,
                     'clsbiz_co', (select coalesce(sum(h.clsbiz_co), 0) from hits h where h.quarter = q.quarter))
                   order by q.qs), '[]'::jsonb)
              from wq q) end,
         -- 업종 표·큰 숫자가 더한 분기(창의 최근 4분기 · 옛 → 새).
         case when s.status = 'ok' then
           (select coalesce(jsonb_agg(q.quarter order by q.qs), '[]'::jsonb) from wq q where q.recent) end,
         case when s.status = 'ok' then
           (select coalesce(sum(h.clsbiz_co), 0)::int from hits h where h.recent) end,
         -- 업종별 최근 4분기 합 — 많은 순(같으면 이름 순) · 0 건 업종은 줄이 없다.
         case when s.status = 'ok' then
           (select coalesce(jsonb_agg(jsonb_build_object('induty_nm', i.induty_nm, 'clsbiz_co', i.n)
                                      order by i.n desc, i.induty_nm collate "C"), '[]'::jsonb)
              from (select h.induty_nm, sum(h.clsbiz_co)::int as n
                      from hits h
                     where h.recent
                     group by h.induty_nm) i) end
  from st s
  cross join rel r;
$$;

comment on function get_daejeon_dong_closure(text) is
  '결정 0044(2026-10-29a) 대전 건물의 개업·폐업 카드 자리 — 그 건물이 선 행정동(ⓐ 땅 → 동 · 없으면 ⓑ 법정동 → 동)의 '
  '대전시 공표 폐업 건수(가게 업종 33종). 창 = 2025년 1분기부터 세 달이 모두 「받은 날의 달 − 6개월」 이하인 분기 · 최근 8분기 '
  '(quarters — 옛 → 새 · 폐업 0 인 분기도 0) · 업종 표와 clsbiz_sum 은 창의 최근 4분기(sum_quarters) 합 · industries 는 많은 순 · '
  '0 건 업종 없음. status = not_daejeon(대전 밖) · no_dong(동을 못 찾음) · ok — ok 가 아니면 숫자 칸은 null. '
  '받은 날 표지가 0줄이면 0줄. 개업 수·점포 수·폐업률은 없다(대전시가 개업 수를 내지 않는다 · 결정 0044 ⑤). '
  'security definer (표 넷이 anon 에게 닫혀 있어 소유자 권한으로 대신 읽는다. 나가는 것은 행정동 이름·업종 이름·공표 폐업 수뿐이다).';

-- ⚠️ create or replace 는 권한을 유지하지만, 대시보드가 같은 함수를 다시 만들면
--    Supabase 기본 권한이 anon 을 자동으로 붙인다. 만든 자리에서 다시 닫는다.
revoke all on function get_daejeon_dong_closure(text) from public, anon, authenticated;

-- 화면이 실제로 부르는 것. public 은 REST 노출에서 빠져 있어(2026-08-24 옛 문 닫기)
-- api 쪽에 통과 함수가 없으면 화면에서 못 부른다.
create or replace function api.get_daejeon_dong_closure(p_pnu text)
returns table (
  status        text,
  dong_nm       text,
  received_on   date,
  quarters      jsonb,
  sum_quarters  jsonb,
  clsbiz_sum    int,
  industries    jsonb
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.get_daejeon_dong_closure(p_pnu) $$;

revoke all on function api.get_daejeon_dong_closure(text) from public, anon, authenticated;
grant execute on function api.get_daejeon_dong_closure(text) to anon, authenticated;

-- ⛔ public.get_daejeon_dong_closure 는 끝까지 닫아 둔다 — 통과 함수가 security definer 다.

-- =====================================================================
-- 표·함수: 이 자리 가게 이력 (2026-11-01a · 결정 0045 PR④)
-- =====================================================================
-- 소진공 상가(상권)정보 분기 자료(2017Q4~ · 서울+대전)를 **로컬 zip 에서 한 번 읽어**(scripts/build_store_history.py)
-- 가게(사슬)마다 한 줄로 담는다. 옛 분기는 DB 에 두지 않는다(unit_business 는 최근 4분기 보관 · 2026-10-28) —
-- 결과표만 적재기(scripts/collectors/load_store_history.py · 통째 교체 · 한 트랜잭션)가 넣는다.
-- 열쇠 규칙(👤 결정 0045 함정 5): ① 상가업소번호로 잇는다 ② 번호가 끝난 사슬은 다음 분기 새 번호 중 같은
--   (pnu, 층, 정규화 상호)가 정확히 하나일 때만(끝난 쪽도 하나) ③ 층 모름이면 안 잇는다 ④ 정규화 = 공백 제거 +
--   전각→반각 ⑤ 값은 마지막 분기 값 ⑥ 한 분기라도 빠지면 새 사슬.
-- ⛔ seen_cnt 는 「자료에 보인 분기 수」이지 영업 기간이 아니다 · 지금 안 보임 ≠ 폐업 · 옛 상호 ≠ 그 시절 간판.
-- 두 표는 공개키에게 닫혀 있다(RLS 켬 + 정책 0 + 권한 회수) — 화면은 get_store_history 로만 읽는다.
-- 표지 store_history_release 를 get_data_freshness 가 읽으므로 그 함수보다 **앞**에 둔다.
create table if not exists store_history (
  pnu          char(19) not null,
  floor_no     smallint check (floor_no is null or floor_no <> 0),
  biz_name     text not null,
  biz_no_last  text not null,
  first_ym     char(6) not null check (first_ym ~ '^\d{4}(03|06|09|12)$'),
  last_ym      char(6) not null check (last_ym ~ '^\d{4}(03|06|09|12)$'),
  seen_cnt     smallint not null check (seen_cnt >= 1),
  is_current   boolean not null,
  n_links      smallint not null default 0 check (n_links >= 0),
  truncated    boolean not null,
  primary key (biz_no_last, last_ym),
  check (first_ym <= last_ym)
);

-- 함수가 땅 하나의 줄을 「지금 보임 → 보인 분기 수」 차례로 꺼낸다.
create index if not exists idx_store_history_pnu on store_history (pnu, is_current desc, seen_cnt desc);

comment on table store_history is
  '결정 0045 PR④ 이 자리 가게 이력 — 소진공 상가(상권)정보 분기 자료(2017Q4~ · 서울+대전)를 로컬 zip 에서 한 번 읽어 '
  '가게(사슬)마다 한 줄(scripts/build_store_history.py → load_store_history.py 가 통째 교체). '
  '「N분기 보임」은 자료에 보인 분기 수이지 영업 기간이 아니다 · 안 보임 ≠ 폐업 · 빠졌다 돌아온 번호는 새 사슬. '
  '열쇠 = 상가업소번호(①) + 번호가 끝난 사슬만 같은 땅·층·정규화 상호가 양쪽 다 정확히 하나일 때 잇는다(②~⑥). '
  '주 열쇠 = (마지막 번호, 마지막 분기) — 한 분기에 같은 번호는 한 줄이라 늘 다르다. 같은 가게가 번호 둘로 동시에 올라 있다 '
  '한쪽만 돌아오면 같은 first_ym 줄이 둘 날 수 있다(자료 성질 · 10-31 빌드 17건 + 본사 번호 이동 2건). '
  '공개키 읽기 금지 — 화면은 get_store_history 로만 읽는다';
comment on column store_history.floor_no is '마지막 분기의 층(정수 · 지하 음수 · 옥탑 99 · 모름 null — 0 없음 · 절대 규칙 4)';
comment on column store_history.biz_name is '마지막 분기의 상호(원문 그대로)';
comment on column store_history.biz_no_last is '마지막 분기의 상가업소번호(보조 열쇠로 이었으면 새 번호)';
comment on column store_history.first_ym is '처음 보인 분기 YYYYMM(분기말 달) — 201712 이면 그 전은 모른다(truncated)';
comment on column store_history.last_ym is '마지막으로 보인 분기 YYYYMM(분기말 달)';
comment on column store_history.seen_cnt is '자료에 보인 분기 수(사슬은 끊김이 없어 first~last 분기 수와 같다) — 영업 기간이 아니다';
comment on column store_history.is_current is '결과표의 마지막 분기에 보이는가';
comment on column store_history.n_links is '보조 열쇠(같은 땅·층·정규화 상호)로 이은 횟수';
comment on column store_history.truncated is 'first_ym 이 결과표의 첫 분기(201712)인가 — 그 전 기록은 읽지 않았다';

alter table store_history enable row level security;

-- ⛔ Supabase 는 새 표를 anon 에 자동으로 연다(pg_default_acl) — 만든 자리에서 닫는다.
revoke all on store_history from public, anon, authenticated;

-- 가게 이력 표지 — 한 줄뿐(id = 1). 적재기가 통째 교체와 같은 트랜잭션에서 적는다.
create table if not exists store_history_release (
  id         smallint primary key check (id = 1),
  first_ym   char(6) not null check (first_ym ~ '^\d{4}(03|06|09|12)$'),
  last_ym    char(6) not null check (last_ym ~ '^\d{4}(03|06|09|12)$'),
  built_on   date not null,
  row_cnt    integer not null,
  loaded_at  timestamptz not null default now(),
  check (first_ym <= last_ym)
);

comment on table store_history_release is
  '결정 0045 PR④ 가게 이력 표지 — 한 줄뿐(id = 1). first_ym = 결과표의 첫 분기(201712 — 화면 「○년 ○분기~」) · '
  'last_ym = 결과표의 마지막 분기 · built_on = 로컬에서 구운 날 · '
  'row_cnt = 넣은 줄 수. 신선도 16번 줄과 post_load --check 가 읽는다 · snapshot_release.published_ym 과 같아야 정상'
  '(다르면 --check [주의] — 새 분기 적재 뒤 다시 굽고 넣는다). 0줄이면 get_store_history 도 0줄. 공개키 읽기 금지';

alter table store_history_release enable row level security;

-- ⛔ Supabase 는 새 표를 anon 에 자동으로 연다(pg_default_acl) — 만든 자리에서 닫는다.
revoke all on store_history_release from public, anon, authenticated;

-- 땅(필지) 하나의 가게 줄 — 지금 보임 → 보인 분기 수 ↓ → 층 차례 · 넘기기(p_limit 1~100 · p_offset 0 이상).
--   표지가 0줄이면(적재 전) 0줄 — 화면은 카드째 숨긴다. 그 땅에 줄이 없으면 status 'no_data' 한 줄(total_cnt 0).
create or replace function get_store_history(p_pnu text, p_limit int default 20, p_offset int default 0)
returns table (
  status           text,
  floor_no         smallint,
  biz_name         text,
  first_ym         char(6),
  last_ym          char(6),
  seen_cnt         smallint,
  is_current       boolean,
  truncated        boolean,
  total_cnt        integer,
  current_cnt      integer,
  history_first_ym char(6),
  history_last_ym  char(6)
)
language sql
stable
security definer
set search_path = public
as $$
  with pa as (
    -- 넘기기 인자 — 한 번에 1~100줄 · 음수 offset 은 0(넘치는 인자로 표를 통째로 긁지 못하게).
    -- offset 상한 2,000,000 — 한 땅 최대 줄 수(10-31 빌드 1,951)보다 넉넉히 크고, 아래 셈(off + lim)이 정수를 넘지 않게
    --   (p_offset 2147483647 에서 22003 정수 넘침 — 보완 2 G-2).
    select least(greatest(coalesce(p_limit, 20), 1), 100) as lim,
           least(greatest(coalesce(p_offset, 0), 0), 2000000) as off
  ),
  rel as (
    -- 표지. 0줄이면(아직 안 넣음) 이 함수도 0줄.
    select r.first_ym, r.last_ym from store_history_release r
  ),
  mine as (
    -- ⛔ char(19) 로 견준다 — text 로 견주면 칸이 캐스트돼 색인이 죽는다.
    select h.floor_no, h.biz_name, h.first_ym, h.last_ym, h.seen_cnt, h.is_current, h.truncated,
           row_number() over (order by h.is_current desc, h.seen_cnt desc, h.floor_no asc nulls last,
                                       h.biz_name, h.biz_no_last, h.last_ym) as rn
    from store_history h
    where h.pnu = p_pnu::char(19)
  ),
  cnt as (
    select count(*)::int as n, (count(*) filter (where mine.is_current))::int as n_cur from mine
  )
  select case when c.n = 0 then 'no_data' else 'ok' end,
         m.floor_no, m.biz_name, m.first_ym, m.last_ym, m.seen_cnt, m.is_current, m.truncated,
         c.n,
         c.n_cur,
         r.first_ym,
         r.last_ym
  from rel r
  cross join cnt c
  cross join pa
  left join mine m on m.rn > pa.off and m.rn <= pa.off::bigint + pa.lim
  where c.n = 0 or m.rn is not null
  order by m.rn;
$$;

comment on function get_store_history(text, integer, integer) is
  '결정 0045 PR④ 이 자리 가게 이력 — 그 땅(필지)의 가게 줄(건물 값이 아니라 그 땅에 보인 점포 줄). 줄 = 마지막 층·상호·'
  '처음/마지막 보인 분기·보인 분기 수·지금 보임·첫 분기부터인가(truncated). 차례 = 지금 보임 → 보인 분기 수 ↓ → 층(모름 끝) → '
  '상호. 넘기기 p_limit(1~100 으로 자름 · 기본 20) · p_offset(음수면 0 · 상한 2,000,000 — 넘치는 인자로 정수 넘침이 나지 않게). total_cnt = 그 땅 줄 전체 수(모든 줄에 같은 값) · '
  'current_cnt = 그 땅에서 지금 보이는 줄 수(모든 줄에 같은 값 · no_data 면 0) · history_first_ym·history_last_ym = 표지의 첫·마지막 분기. 표지가 0줄이면 0줄(적재 전 — 화면은 카드째 숨김) · 그 땅에 줄이 없으면 '
  'status no_data 한 줄(total_cnt 0). D등급 — 「N분기 보임」은 자료에 보인 분기 수이지 영업 기간이 아니고, 지금 안 보이는 '
  '가게도 문을 닫았다는 뜻이 아닐 수 있다. security definer (표 둘이 anon 에게 닫혀 있어 소유자 권한으로 대신 읽는다. '
  '나가는 것은 그 땅의 층·상호·분기 수뿐이고 상가업소번호는 안 나간다).';

-- ⚠️ create or replace 는 권한을 유지하지만, 대시보드가 같은 함수를 다시 만들면
--    Supabase 기본 권한이 anon 을 자동으로 붙인다. 만든 자리에서 다시 닫는다.
revoke all on function get_store_history(text, integer, integer) from public, anon, authenticated;

-- 화면이 실제로 부르는 것. public 은 REST 노출에서 빠져 있어(2026-08-24 옛 문 닫기)
-- api 쪽에 통과 함수가 없으면 화면에서 못 부른다.
create or replace function api.get_store_history(p_pnu text, p_limit int default 20, p_offset int default 0)
returns table (
  status           text,
  floor_no         smallint,
  biz_name         text,
  first_ym         char(6),
  last_ym          char(6),
  seen_cnt         smallint,
  is_current       boolean,
  truncated        boolean,
  total_cnt        integer,
  current_cnt      integer,
  history_first_ym char(6),
  history_last_ym  char(6)
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.get_store_history(p_pnu, p_limit, p_offset) $$;

revoke all on function api.get_store_history(text, integer, integer) from public, anon, authenticated;
grant execute on function api.get_store_history(text, integer, integer) to anon, authenticated;

-- ⛔ public.get_store_history 는 끝까지 닫아 둔다 — 통과 함수가 security definer 다.

-- =====================================================================
-- 표·함수: 되찾은 옛 거래 — 번지가 가려진 거래를 대장과 맞댄 것 (2027-01-02a)
-- =====================================================================
-- 번지가 가려진 옛 거래를 정부 내려받기 파일의 「도로명」 칸으로 건축물대장과 맞대, **맞는 땅이 하나뿐일 때만** 그 땅에
-- 붙인 것이다(scripts/build_found_tx.py → scripts/collectors/load_found_tx.py 가 통째 교체).
-- 통째 건물(whole)은 모든 해, 칸(unit)은 202312 까지만 — 2024년부터의 칸 거래는 번지가 공개돼 list_parcel_transactions 가
-- 준다(여기에도 담으면 두 번 센다 → 표의 check 가 막는다).
-- ⛔ 세 표 모두 공개키에 닫혀 있다(RLS 켬 + 정책 0 + 권한 회수) — 화면은 get_parcel_found_txs 로만 읽는다.
create table if not exists tx_found (
  found_id      integer primary key,
  pnu           char(19) not null check (pnu ~ '^\d{19}$'),
  kind          text not null check (kind in ('whole', 'unit')),
  contract_ym   char(6) not null check (contract_ym ~ '^\d{4}(0[1-9]|1[0-2])$'),
  contract_day  smallint check (contract_day between 1 and 31),
  area_m2       numeric(12,2) not null check (area_m2 > 0),
  land_area_m2  numeric(12,2) check (land_area_m2 > 0),
  price_won     bigint not null check (price_won > 0),
  check (kind <> 'unit' or contract_ym <= '202312')
);

create index if not exists idx_tx_found_pnu on tx_found (pnu);

comment on table tx_found is
  '번지가 가려진 옛 거래를 대장과 맞대 되찾은 것 — 동 이름·도로명·넓이·가린 번지의 첫 숫자와 자릿수가 모두 맞는 땅이 하나뿐일 때만 '
  '담는다(층과 지은 해는 안 본다). 지분·해제 거래는 없다. 적재할 때마다 통째로 바뀐다. 공개키 읽기 금지 — 화면은 get_parcel_found_txs 로만 읽는다';
comment on column tx_found.found_id is '결과표의 줄 번호(다시 구우면 바뀐다) — 똑같은 줄이 둘인 거래를 가르고 차례를 못 박는다';
comment on column tx_found.kind is 'whole = 건물을 통째로 판 거래(모든 해) · unit = 칸 거래(202312 까지만)';
comment on column tx_found.area_m2 is 'whole 은 건물 전체 넓이(연면적) · unit 은 전용면적 — 정부 파일에 적힌 그대로(㎡)';
comment on column tx_found.land_area_m2 is '땅 넓이(㎡) — whole 만 · unit 은 null';
comment on column tx_found.price_won is '거래금액(원)';

alter table tx_found enable row level security;
-- ⛔ Supabase 는 새 표를 anon 에 자동으로 연다(pg_default_acl) — 만든 자리에서 닫는다.
revoke all on tx_found from public, anon, authenticated;

-- 가린 땅 — 내려 달라는 요청이 온 땅. 손으로 한 줄 넣으면 바로 안 나간다. ⛔ 적재기는 이 표를 건드리지 않는다
-- (비우면 내려 달라고 한 땅이 다음 적재에 다시 나온다).
create table if not exists tx_found_hidden (
  pnu        char(19) primary key check (pnu ~ '^\d{19}$'),
  hidden_at  timestamptz not null default now(),
  note       text
);

comment on table tx_found_hidden is
  '되찾은 거래를 보이지 않을 땅 — get_parcel_found_txs 가 이 땅에는 빈 목록을 준다. 적재기(load_found_tx.py)는 이 표를 비우지 않는다. '
  'note 에 요청한 사람의 이름·연락처를 적지 않는다. 공개키 읽기 금지';

alter table tx_found_hidden enable row level security;
revoke all on tx_found_hidden from public, anon, authenticated;

-- 표지 — 한 줄뿐(id = 1). 적재기가 통째 교체와 같은 트랜잭션에서 적는다.
create table if not exists tx_found_release (
  id         smallint primary key check (id = 1),
  last_ym    char(6) not null check (last_ym ~ '^\d{4}(0[1-9]|1[0-2])$'),
  built_on   date not null,
  row_cnt    integer not null,
  loaded_at  timestamptz not null default now()
);

comment on table tx_found_release is
  '되찾은 거래의 표지 — 한 줄뿐(id = 1). last_ym = 읽은 정부 파일의 가장 늦은 계약월(두 시도 가운데 덜 온 쪽) · built_on = 로컬에서 구운 날 · '
  'row_cnt = 넣은 줄 수(post_load --check 가 tx_found 의 실제 줄 수와 견준다). 0줄이면 아직 적재 전. 공개키 읽기 금지';

alter table tx_found_release enable row level security;
revoke all on tx_found_release from public, anon, authenticated;

-- 땅 하나의 되찾은 거래 — 통째·칸 두 목록(최근 것부터). 없는 땅·가린 땅은 두 목록이 빈 배열 · 적재 전이면 last_ym 이 null.
create or replace function get_parcel_found_txs(pnu text)
returns jsonb
language sql
stable
security definer
set search_path = public
as $$
  with mine as (
    -- ⛔ `::char(19)` 를 지우지 말 것 — text 로 견주면 칸이 캐스트돼 색인이 죽는다. 인자는 함수 이름을 붙여 부른다
    --    (그냥 `pnu` 는 표의 칸이 이겨 모든 땅이 나온다).
    select f.found_id, f.kind, f.contract_ym, f.contract_day, f.area_m2, f.land_area_m2, f.price_won
    from tx_found f
    where f.pnu = get_parcel_found_txs.pnu::char(19)
      and not exists (select 1 from tx_found_hidden h where h.pnu = get_parcel_found_txs.pnu::char(19))
  )
  select jsonb_build_object(
    'last_ym', (select r.last_ym::text from tx_found_release r),
    'whole', coalesce((
      select jsonb_agg(jsonb_build_object('ym', m.contract_ym::text, 'day', m.contract_day, 'area', m.area_m2,
                                          'land', m.land_area_m2, 'price', m.price_won)
                       order by m.contract_ym desc, m.contract_day desc nulls last, m.found_id)
      from mine m where m.kind = 'whole'), '[]'::jsonb),
    'unit', coalesce((
      select jsonb_agg(jsonb_build_object('ym', m.contract_ym::text, 'day', m.contract_day, 'area', m.area_m2,
                                          'price', m.price_won)
                       order by m.contract_ym desc, m.contract_day desc nulls last, m.found_id)
      from mine m where m.kind = 'unit'), '[]'::jsonb)
  );
$$;

comment on function get_parcel_found_txs(text) is
  '번지가 가려졌던 옛 거래 가운데 이 땅의 것 — {last_ym, whole:[{ym,day,area,land,price}], unit:[{ym,day,area,price}]} · 최근 것부터 · 상한 없음'
  '(가장 많은 땅이 3천여 건). whole = 통째로 판 거래(모든 해 · area 는 연면적 · land 는 땅 넓이), unit = 칸 거래(202312 까지 — 그 뒤는 '
  'list_parcel_transactions 가 준다). price 는 원. day·land 는 null 일 수 있다. 없는 땅·가린 땅(tx_found_hidden)은 두 목록이 빈 배열, '
  '적재 전이면 last_ym 이 null. 층은 주지 않는다(맞추는 데 쓰지 않았다). security definer — 표 셋이 anon 에게 닫혀 있어 소유자 권한으로 대신 읽는다';

revoke all on function get_parcel_found_txs(text) from public, anon, authenticated;

-- 화면이 실제로 부르는 것(public 은 REST 노출에서 빠져 있다).
create or replace function api.get_parcel_found_txs(pnu text)
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$ select public.get_parcel_found_txs(pnu) $$;

revoke all on function api.get_parcel_found_txs(text) from public, anon, authenticated;
grant execute on function api.get_parcel_found_txs(text) to anon, authenticated;

-- ⛔ public.get_parcel_found_txs 는 끝까지 닫아 둔다 — 통과 함수가 security definer 다.

-- =====================================================================
-- 표·함수: 대전 상권 인구 — SGIS 집계구 (2026-11-01b · 결정 0045 PR⑤)
-- =====================================================================
-- 통계청 SGIS 가 집계구(동보다 작은 통계 구역)마다 낸 인구·가구·종사자·사업체 총괄을 대전 상권 면에 **겹친 면적
-- 비율로 나눠 담은** 상권 합계만 싣는다(👤 결정 0045 ③-1 — 대전만 · 집계구 경계는 안 싣는다). 서울은 서울시 공표값(PR②).
-- 굽기는 로컬(scripts/build_sgis_district_pop.py — 겹침 ≥ 100㎡ · 통째 = 겹침/집계구 ≥ 0.99), 적재는
-- scripts/collectors/load_sgis_district_pop.py(통째 교체 · 받은 날 표지 한 줄 · 한 트랜잭션).
-- ⛔ 어림(C 등급)이다 — 집계구 안에서 고르게 산다고 보고 나눈 값이라 늘 범위와 함께 낸다(👤 ③-3 · 함정 6):
--    하한 = 상권 안에 통째로 든 집계구의 합 · 상한 = 조금이라도 걸친 집계구 전부의 합. 「상권 안 합계 — 건물 값 아님」.
-- 표 둘은 공개키에게 닫혀 있다(RLS 켬 + 정책 0 + 권한 회수) — 화면은 get_district_census_pop 으로만 읽는다.
-- 표지 sgis_census_release 를 get_data_freshness 가 읽으므로 그 함수보다 **앞**에 둔다.
create table if not exists district_census_pop (
  district_id    text primary key,
  district_nm    text not null,
  district_type  text,
  sigungu_code   char(5) not null,
  area_m2        numeric not null check (area_m2 > 0),
  n_overlap      integer not null check (n_overlap >= 1),
  n_full         integer not null,
  cover_pct      numeric not null,
  pop            integer not null,
  pop_lo         integer not null,
  pop_hi         integer not null,
  hh             integer not null,
  hh_lo          integer not null,
  hh_hi          integer not null,
  emp            integer not null,
  emp_lo         integer not null,
  emp_hi         integer not null,
  est            integer not null,
  est_lo         integer not null,
  est_hi         integer not null,
  check (0 <= n_full and n_full <= n_overlap),
  check (0 <= pop_lo and pop_lo <= pop and pop <= pop_hi),
  check (0 <= hh_lo and hh_lo <= hh and hh <= hh_hi),
  check (0 <= emp_lo and emp_lo <= emp and emp <= emp_hi),
  check (0 <= est_lo and est_lo <= est and est <= est_hi)
);

comment on table district_census_pop is
  '결정 0045 PR⑤ 대전 상권 안 인구 — 통계청 SGIS 집계구 총괄(인구·가구·종사자·사업체)을 상권 면에 겹친 면적 비율로 '
  '나눠 담은 상권 합계(어림 · C 등급 · 상권 안 합계이지 건물 값이 아니다). 값 = Σ(겹침 비율 × 집계구 값) · '
  '하한(_lo) = 상권 안에 통째로(겹침/집계구 ≥ 0.99) 든 집계구의 합 · 상한(_hi) = 100㎡ 이상 걸친 집계구 전부의 합 · '
  'n_overlap = 걸친 집계구 수 · n_full = 통째로 든 수 · cover_pct = 겹침 합/상권 면적(%). 기준 = 표지 sgis_census_release '
  '(통계 연도 · 집계구 경계 기준일 · 받은 날 폴더 — 2026-10-08 판은 2024년 통계 · 2025년 2분기 경계). '
  'scripts/build_sgis_district_pop.py → load_sgis_district_pop.py 가 통째 교체. 공개키 읽기 금지 — 화면은 '
  'get_district_census_pop 으로만 읽는다(사업체 수 est 는 화면에 안 내보낸다)';

alter table district_census_pop enable row level security;

-- ⛔ Supabase 는 새 표를 anon 에 자동으로 연다(pg_default_acl) — 만든 자리에서 닫는다.
revoke all on district_census_pop from public, anon, authenticated;

-- SGIS 상권 인구 표지 — 한 줄뿐(id = 1). 적재기가 통째 교체와 같은 트랜잭션에서 적는다.
create table if not exists sgis_census_release (
  id              smallint primary key check (id = 1),
  received_on     date not null,
  base_year       smallint not null,
  bnd_base_date   date not null,
  n_oa_total      integer not null,
  rows_cnt        integer not null,
  built_at        timestamptz not null,
  overlap_min_m2  numeric not null,
  full_ratio      numeric not null
);

comment on table sgis_census_release is
  '결정 0045 PR⑤ SGIS 상권 인구 표지 — 한 줄뿐(id = 1). received_on = SGIS 자료제공에서 받은 날(원본 폴더 이름 끝) · '
  'base_year = 통계 기준 연도 · bnd_base_date = 집계구 경계 기준일 · n_oa_total = 경계 파일의 집계구 수(전국) · '
  'rows_cnt = 넣은 상권 줄 수 · built_at = 로컬에서 구운 시각 · overlap_min_m2·full_ratio = 굽기 상수(100㎡ · 0.99). '
  '신선도 17번 줄(받은 날 + 12개월)이 읽는다. 0줄이면 get_district_census_pop 도 0줄. 공개키 읽기 금지';

alter table sgis_census_release enable row level security;

-- ⛔ Supabase 는 새 표를 anon 에 자동으로 연다(pg_default_acl) — 만든 자리에서 닫는다.
revoke all on sgis_census_release from public, anon, authenticated;

-- 필지가 속한 대전 상권마다(좁은 상권 먼저 · 합치지 않는다) SGIS 상권 인구 한 줄.
--   상권 찾기·status·차례는 list_district_pop 글 그대로(서울 → 대전) · 표지 0줄이면 0줄 · 사업체 수(est)는 안 내보낸다.
create or replace function get_district_census_pop(p_pnu text)
returns table (
  status         text,
  district_id    text,
  district_nm    text,
  district_type  text,
  area_m2        numeric,
  n_overlap      integer,
  n_full         integer,
  cover_pct      numeric,
  pop            integer,
  pop_lo         integer,
  pop_hi         integer,
  hh             integer,
  hh_lo          integer,
  hh_hi          integer,
  emp            integer,
  emp_lo         integer,
  emp_hi         integer,
  received_on    date,
  base_year      smallint,
  bnd_base_date  date
)
language sql
stable
security definer
set search_path = public
as $$
  with me as (
    -- 좌표가 없으면 아무 상권에도 안 든다는 **단정**이 새어 나가지 않게 따로 가른다(no_coord).
    -- ⛔ pnu 칸은 char(19) — 인자를 그대로 견주면 칸 쪽이 text 로 캐스트돼 색인이 죽는다.
    select p.geom
    from parcel p
    where p.pnu = p_pnu::char(19) and p.geom is not null
  ),
  hit as (
    -- 대전 필지가 담긴 **대전 상권**만. 술어는 list_building_districts 와 같은 st_contains.
    select d.district_id, d.district_nm, d.district_type, d.area_m2
    from district d cross join me
    where left(p_pnu::char(19), 2) = '30'
      and left(d.sigungu_code, 2) = '30'
      and st_contains(d.geom, me.geom)
  ),
  head as (
    -- 건물 단위 상태 셋 — 판정 순서가 곧 뜻이다(위부터, 서로 배타).
    --   no_coord                 필지 좌표 없음(대전이든 아니든 — 모르는 것은 모른다고)
    --   not_daejeon              시·도가 대전이 아님(서울 등 — 서울은 서울시 공표값 카드가 따로 있다)
    --   outside_daejeon_district 대전인데 속한 대전 상권이 없음
    -- 셋 다 아니면 null → 상권마다 ok / no_data 한 줄씩이 대신 나간다.
    select case
             when not exists (select 1 from me) then 'no_coord'
             when left(p_pnu::char(19), 2) <> '30' then 'not_daejeon'
             when not exists (select 1 from hit) then 'outside_daejeon_district'
           end as status
  ),
  rel as (
    -- 표지. 0줄이면(아직 안 넣음) 이 함수도 0줄 — 화면은 카드째 숨긴다.
    select r.received_on, r.base_year, r.bnd_base_date from sgis_census_release r
  ),
  rows_out as (
    select hd.status,
           null::text as district_id, null::text as district_nm, null::text as district_type,
           null::numeric as area_m2, null::integer as n_overlap, null::integer as n_full, null::numeric as cover_pct,
           null::integer as pop, null::integer as pop_lo, null::integer as pop_hi,
           null::integer as hh, null::integer as hh_lo, null::integer as hh_hi,
           null::integer as emp, null::integer as emp_lo, null::integer as emp_hi,
           0::numeric as sort_area
    from head hd
    where hd.status is not null
    union all
    -- 결과표에 그 상권 줄이 없으면 no_data(숫자 칸은 전부 null — 0 이 아니다).
    -- ⛔ 값·하한·상한·겹친 수·통째 수를 **그대로** 낸다 — 「범위가 값의 2배 넘으면 범위만」은 화면 몫(👤 ③-3).
    select case when c.district_id is null then 'no_data' else 'ok' end,
           h.district_id, h.district_nm, h.district_type,
           c.area_m2, c.n_overlap, c.n_full, c.cover_pct,
           c.pop, c.pop_lo, c.pop_hi,
           c.hh, c.hh_lo, c.hh_hi,
           c.emp, c.emp_lo, c.emp_hi,
           h.area_m2
    from hit h
    left join district_census_pop c on c.district_id = h.district_id
  )
  select ro.status, ro.district_id, ro.district_nm, ro.district_type,
         ro.area_m2, ro.n_overlap, ro.n_full, ro.cover_pct,
         ro.pop, ro.pop_lo, ro.pop_hi,
         ro.hh, ro.hh_lo, ro.hh_hi,
         ro.emp, ro.emp_lo, ro.emp_hi,
         r.received_on, r.base_year, r.bnd_base_date
  from rows_out ro
  cross join rel r
  -- 좁은 상권이 더 구체적인 설명이라 먼저 온다(list_building_districts 와 같은 정렬).
  order by ro.sort_area asc, ro.district_id;
$$;

comment on function get_district_census_pop(text) is
  '결정 0045 PR⑤ 이 필지가 속한 대전 상권마다(좁은 상권 먼저 · 합치지 않는다) 통계청 SGIS 집계구 통계를 겹친 면적 '
  '비율로 나눠 담은 상권 안 인구 — 거주 인구(pop) · 가구(hh) · 총종사자(emp) 셋, 각각 값 · 하한(_lo = 통째로 든 집계구 합) · '
  '상한(_hi = 걸친 집계구 전부 합) + 걸친 집계구 수 n_overlap · 통째 수 n_full · 덮임 cover_pct · 상권 면적 area_m2 · '
  '표지의 받은 날·통계 연도·경계 기준일. 어림(C 등급)이고 상권 안 합계이지 이 건물의 값이 아니다 — 값·범위는 그대로 '
  '내보내고 「범위가 값의 2배 넘으면 범위만」은 화면이 정한다. 사업체 수는 안 내보낸다(👤 결정 0045 ③-1 셋만). '
  '상권 찾기·status 는 list_district_pop 과 같은 글이다(서울 → 대전): no_coord → not_daejeon → outside_daejeon_district'
  '(이 셋은 한 줄만) · 아니면 상권마다 ok / no_data(결과표에 그 상권 줄 없음). 표지가 0줄이면 0줄. '
  'security definer (district_census_pop·sgis_census_release·district·parcel 이 anon 에게 닫혀 있어 소유자 권한으로 '
  '대신 읽는다. 나가는 것은 상권 이름·종류와 상권 합계 수뿐이다).';

-- ⚠️ create or replace 는 권한을 유지하지만, 대시보드가 같은 함수를 다시 만들면
--    Supabase 기본 권한이 anon 을 자동으로 붙인다. 만든 자리에서 다시 닫는다.
revoke all on function get_district_census_pop(text) from public, anon, authenticated;

-- 화면이 실제로 부르는 것. public 은 REST 노출에서 빠져 있어(2026-08-24 옛 문 닫기)
-- api 쪽에 통과 함수가 없으면 화면에서 못 부른다.
create or replace function api.get_district_census_pop(p_pnu text)
returns table (
  status         text,
  district_id    text,
  district_nm    text,
  district_type  text,
  area_m2        numeric,
  n_overlap      integer,
  n_full         integer,
  cover_pct      numeric,
  pop            integer,
  pop_lo         integer,
  pop_hi         integer,
  hh             integer,
  hh_lo          integer,
  hh_hi          integer,
  emp            integer,
  emp_lo         integer,
  emp_hi         integer,
  received_on    date,
  base_year      smallint,
  bnd_base_date  date
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.get_district_census_pop(p_pnu) $$;

revoke all on function api.get_district_census_pop(text) from public, anon, authenticated;
grant execute on function api.get_district_census_pop(text) to anon, authenticated;

-- ⛔ public.get_district_census_pop 는 끝까지 닫아 둔다 — 통과 함수가 security definer 다.

-- =====================================================================
-- 표·함수: 서울 지하철 승하차 — 역사마스터 + 월별 시간대 승하차 (2026-11-02a · 결정 0045 PR⑥)
-- =====================================================================
-- 서울시가 공표하는 교통카드(1회용 포함) 개찰 기준 지하철 역별·시간대별 승하차 인원(OA-12252 `CardSubwayTime`)과
-- 역사마스터(OA-21232 `subwayStationMaster` — 역 좌표)를 **그대로** 싣는다(👤 결정 0045 ④-1·2 — 서울 지하철만 ·
-- 반경 500m · 역마다 거리 · 문구 「승하차 인원(카드 기준)」 · 「유동인구」 안 씀).
-- 수집 scripts/collectors/collect_seoul_subway.py → 적재 scripts/collectors/load_seoul_subway.py(마스터 upsert ·
-- 승하차 달 단위 교체 · 한 트랜잭션 · 짝표 씨앗 scripts/seeds/subway_*_map.csv).
-- ⛔ 환승역은 서울시가 관리 호선 한 줄에 몰아 센다(충무로 3호선 = 승차 100~190 · 하차 0 / 4호선 = 승차 약 95만) —
--    그래서 호선마다 줄을 세우지 않고 **역 묶음(group_id)** 으로 합친다(정규화 이름이 같고 서로 600m 안 · 👤 Q1 「가」).
-- 표 둘은 공개키에게 닫혀 있다(RLS 켬 + 정책 0 + 권한 회수) — 화면은 list_nearby_subway 로만 읽는다.
-- 승하차 표를 get_data_freshness 가 읽으므로 그 함수보다 **앞**에 둔다.
create table if not exists subway_station (
  station_id     text primary key,
  station_nm     text not null,
  name_norm      text not null,
  line_nm        text not null,
  group_id       integer not null,
  lat            double precision not null,
  lng            double precision not null,
  geom           geometry(Point, 4326) not null,
  has_ridership  boolean not null default false,
  loaded_at      timestamptz not null default now()
);

create index if not exists idx_subway_station_geog on subway_station using gist ((geom::geography));
create index if not exists idx_subway_station_group on subway_station (group_id);

comment on table subway_station is
  '결정 0045 PR⑥ 서울시 역사마스터(OA-21232 subwayStationMaster) — 수도권 전체 역(2026-11-02 784역 · 서울 밖 279역 포함 · '
  '서울 경계 건물의 500m 안 경기 역도 잡힌다). station_id = BLDN_ID 원문 · station_nm = BLDN_NM 원문 · line_nm = ROUTE 원문 · '
  'lat/lng = WGS84 십진수 도 그대로(geom 은 그 점 · SRID 4326). name_norm = 공백 전부 제거 → 괄호와 그 안 제거(「잠실(송파구청)」 '
  '→ 「잠실」 · 적재기가 셈). group_id = 같은 역 묶음 — name_norm 이 같고 서로 600m 안(하버사인 · 사슬도 한 묶음)인 역들 '
  '(600m 넘어 갈리는 같은 이름 = 다른 역 — 양평 5호선/중앙선 · 운정 · 신촌 2호선/경의중앙선). has_ridership = 승하차 행이 한 번이라도 '
  '붙은 역(신분당선·GTX 등 서울시 승하차 자료 밖 노선 역은 false). 적재 scripts/collectors/load_seoul_subway.py(upsert · '
  '승하차가 가리키지 않는 사라진 역만 지움). 공개키 읽기 금지 — 화면은 list_nearby_subway 로만 읽는다';

alter table subway_station enable row level security;

-- ⛔ Supabase 는 새 표를 anon 에 자동으로 연다(pg_default_acl) — 만든 자리에서 닫는다.
revoke all on subway_station from public, anon, authenticated;

-- 월별 승하차 — 서울시 원문 한 줄(달 · 원문 호선 · 원문 역)이 한 줄. 기본키 = 원문 열쇠(짝표 뒤 같은 마스터 역으로 원문 두
-- 줄이 모일 수 있다 — 창동 4호선 + 창동 경원선 · 공항철도 역의 경의선 라벨 줄 · 둘 다 진짜 자료라 합치지도 버리지도 않는다).
create table if not exists subway_ridership_m (
  use_mm        char(6) not null check (use_mm ~ '^\d{6}$'),
  ride_line_nm  text not null,
  ride_sttn_nm  text not null,
  station_id    text not null references subway_station (station_id),
  line_nm       text not null,
  on_sum        integer not null,
  off_sum       integer not null,
  on_h04        integer not null,
  on_h05        integer not null,
  on_h06        integer not null,
  on_h07        integer not null,
  on_h08        integer not null,
  on_h09        integer not null,
  on_h10        integer not null,
  on_h11        integer not null,
  on_h12        integer not null,
  on_h13        integer not null,
  on_h14        integer not null,
  on_h15        integer not null,
  on_h16        integer not null,
  on_h17        integer not null,
  on_h18        integer not null,
  on_h19        integer not null,
  on_h20        integer not null,
  on_h21        integer not null,
  on_h22        integer not null,
  on_h23        integer not null,
  on_h00        integer not null,
  on_h01        integer not null,
  on_h02        integer not null,
  on_h03        integer not null,
  off_h04       integer not null,
  off_h05       integer not null,
  off_h06       integer not null,
  off_h07       integer not null,
  off_h08       integer not null,
  off_h09       integer not null,
  off_h10       integer not null,
  off_h11       integer not null,
  off_h12       integer not null,
  off_h13       integer not null,
  off_h14       integer not null,
  off_h15       integer not null,
  off_h16       integer not null,
  off_h17       integer not null,
  off_h18       integer not null,
  off_h19       integer not null,
  off_h20       integer not null,
  off_h21       integer not null,
  off_h22       integer not null,
  off_h23       integer not null,
  off_h00       integer not null,
  off_h01       integer not null,
  off_h02       integer not null,
  off_h03       integer not null,
  job_ymd       date,
  loaded_at     timestamptz not null default now(),
  primary key (use_mm, ride_line_nm, ride_sttn_nm),
  check (on_sum >= 0 and off_sum >= 0)
);

create index if not exists idx_subway_ridership_station on subway_ridership_m (station_id, use_mm);

comment on table subway_ridership_m is
  '결정 0045 PR⑥ 서울시 지하철 호선별 역별 시간대별 승하차 인원(OA-12252 CardSubwayTime) — 교통카드(선후불 + 1회용) 개찰 '
  '기준 · 「환승객 여부와 상관없이 집계」(포털 FAQ — 환승 통로로 갈아탄 사람은 개찰을 안 지나 안 센다) · 공공누리 1유형. '
  '한 줄 = (달 use_mm, 원문 호선 ride_line_nm, 원문 역 ride_sttn_nm) · on_h04~on_h03 / off_h04~off_h03 = 그 달 합계 '
  '(서울시 칸 차례 4시 → 23시 → 0시 → 3시) · on_sum/off_sum = 24칸 합 · job_ymd = 서울시 작업일(다음 달 3일 꼴). '
  'station_id = 짝표(scripts/seeds/subway_*_map.csv) 뒤 붙은 역사마스터 역 · line_nm = 그 행이 붙은 호선(호선 짝표 뒤 글 · '
  '역 짝표 map 행은 원문 호선 그대로 — 단 호선 짝표로 바뀌는 경의선 라벨 행(계양·검암·김포공항)은 씨앗의 마스터 호선). '
  '⛔ 환승역은 서울시가 관리 호선 한 줄에 몰아 센다(충무로 3호선 하차 0) — 호선마다 줄을 세우지 말고 subway_station.group_id '
  '로 묶어 더한다. 같은 원문 줄이 두 번 온 달(202603·202607 — 값이 완전히 같음)은 적재기가 하나로 넣는다. '
  '적재 scripts/collectors/load_seoul_subway.py(달 단위 교체). 공개키 읽기 금지 — 화면은 list_nearby_subway 로만 읽는다';

alter table subway_ridership_m enable row level security;

-- ⛔ Supabase 는 새 표를 anon 에 자동으로 연다(pg_default_acl) — 만든 자리에서 닫는다.
revoke all on subway_ridership_m from public, anon, authenticated;

-- 필지에서 500m 안 서울 지하철 역 묶음마다(가까운 순 · 최대 10줄) 최근 12개월 하루 평균 승하차 + 시간대 여섯 칸.
--   상태 = no_coord → not_seoul → no_data → no_station(한 줄 · 가장 가까운 역이 1,500m 안이면 이름·호선·거리) → 묶음마다 ok.
create or replace function list_nearby_subway(p_pnu text)
returns table (
  status           text,
  group_id         integer,
  station_nm       text,
  lines            text[],
  lines_with_data  text[],
  dist_m           integer,
  has_data         boolean,
  window_from      char(6),
  window_to        char(6),
  months_n         integer,
  on_daily         integer,
  off_daily        integer,
  bins             jsonb,
  nearest_nm       text,
  nearest_lines    text[],
  nearest_dist_m   integer
)
language sql
stable
security definer
set search_path = public
as $$
  with me as (
    -- 좌표가 없으면 「역 없음」이라는 **단정**이 새어 나가지 않게 따로 가른다(no_coord).
    -- ⛔ pnu 칸은 char(19) — 인자를 그대로 견주면 칸 쪽이 text 로 캐스트돼 색인이 죽는다.
    select p.geom::geography as gg
    from parcel p
    where p.pnu = p_pnu::char(19) and p.geom is not null
  ),
  win as (
    -- 창 = 표 전체 기준 최근 12개월(👤 0045 ③-0 ⓕ) — 모든 역이 같은 창이다(역마다 제 최신 달로 잡지 않는다).
    select max(r.use_mm) as to_mm,
           to_char(to_date(max(r.use_mm), 'YYYYMM') - interval '11 months', 'YYYYMM') as from_mm
    from subway_ridership_m r
  ),
  near as (
    -- 반경 500m(구 판정 · 함정 8 — parcel.geom 점만 · bbox 선필터는 gist 가 스스로 한다).
    select s.station_id, s.group_id, st_distance(s.geom::geography, me.gg, false) as d
    from subway_station s cross join me
    where st_dwithin(s.geom::geography, me.gg, 500, false)
  ),
  head as (
    -- 건물 단위 상태 넷 — 판정 순서가 곧 뜻이다(위부터, 서로 배타).
    --   no_coord    필지 좌표 없음(서울이든 아니든 — 모르는 것은 모른다고)
    --   not_seoul   시·도가 서울이 아님(서울시 지하철 자료는 서울만)
    --   no_data     역사마스터가 비었거나 승하차 표가 비었음 — 화면은 덩이 자체를 안 그린다(적재 전 창에 「역 없음」이라는
    --               거짓이 서지 않게 · 메인 결정 ⓓ)
    --   no_station  500m 안 역 0(사실 — 서울 열린 건물 땅의 약 35.7% · 2026-11-02 실측)
    -- 넷 다 아니면 null → 묶음마다 ok 한 줄씩이 대신 나간다.
    select case
             when not exists (select 1 from me) then 'no_coord'
             when left(p_pnu::char(19), 2) <> '11' then 'not_seoul'
             when not exists (select 1 from subway_station) or (select w.to_mm from win w) is null then 'no_data'
             when not exists (select 1 from near) then 'no_station'
           end as status
  ),
  grp as (
    -- 반경 안 역이 든 묶음 — 거리 = 묶음 역 가운데 가장 가까운 점 · 가까운 순 10묶음까지.
    select n.group_id, min(n.d) as d
    from near n
    group by n.group_id
    order by min(n.d), n.group_id
    limit 10
  ),
  gst as (
    -- 묶음의 역 전부(500m 밖 같은 역사 역도 — 묶음 = 한 역사).
    select g.group_id, s.station_id, s.station_nm, s.line_nm
    from grp g join subway_station s on s.group_id = g.group_id
  ),
  rides as (
    -- 창 안 승하차 행 — 묶음 안 모든 역의 모든 원문 줄(환승역 몰아 세기가 여기서 합쳐진다).
    select gs.group_id, r.*
    from gst gs
    join subway_ridership_m r on r.station_id = gs.station_id
    cross join win w
    where r.use_mm between w.from_mm and w.to_mm
  ),
  days as (
    -- 분모 = 창 안 그 묶음이 **가진** 달들의 일수 합(빠진 달은 분모에도 안 넣는다 · 메인 결정 ⓔ).
    select m.group_id, count(*)::int as months_n,
           sum(extract(day from (to_date(m.use_mm, 'YYYYMM') + interval '1 month' - interval '1 day')))::int as n_days
    from (select distinct x.group_id, x.use_mm from rides x) m
    group by m.group_id
  ),
  agg as (
    -- 시간대 여섯 칸(👤 Q4 「나」) = 4~7 · 7~10 · 10~14 · 14~17 · 17~21 · 21~(다음 날 4시 전까지).
    select x.group_id,
           sum(x.on_sum)::numeric as on_s, sum(x.off_sum)::numeric as off_s,
           sum(x.on_h04 + x.on_h05 + x.on_h06)::numeric as on_1,
           sum(x.off_h04 + x.off_h05 + x.off_h06)::numeric as off_1,
           sum(x.on_h07 + x.on_h08 + x.on_h09)::numeric as on_2,
           sum(x.off_h07 + x.off_h08 + x.off_h09)::numeric as off_2,
           sum(x.on_h10 + x.on_h11 + x.on_h12 + x.on_h13)::numeric as on_3,
           sum(x.off_h10 + x.off_h11 + x.off_h12 + x.off_h13)::numeric as off_3,
           sum(x.on_h14 + x.on_h15 + x.on_h16)::numeric as on_4,
           sum(x.off_h14 + x.off_h15 + x.off_h16)::numeric as off_4,
           sum(x.on_h17 + x.on_h18 + x.on_h19 + x.on_h20)::numeric as on_5,
           sum(x.off_h17 + x.off_h18 + x.off_h19 + x.off_h20)::numeric as off_5,
           sum(x.on_h21 + x.on_h22 + x.on_h23 + x.on_h00 + x.on_h01 + x.on_h02 + x.on_h03)::numeric as on_6,
           sum(x.off_h21 + x.off_h22 + x.off_h23 + x.off_h00 + x.off_h01 + x.off_h02 + x.off_h03)::numeric as off_6,
           array_agg(distinct x.line_nm order by x.line_nm) as lines_with_data
    from rides x
    group by x.group_id
  ),
  glines as (
    -- 호선 = 묶음 역들의 마스터 호선 ∪ 창 안 붙은 승하차 행의 호선(⊇ lines_with_data · 메인 결정 ⑥-1).
    select u.group_id, array_agg(distinct u.ln order by u.ln) as lines
    from (select gs.group_id, gs.line_nm as ln from gst gs
          union
          select x.group_id, x.line_nm from rides x) u
    group by u.group_id
  ),
  rep as (
    -- 묶음 대표 이름 = station_id 가 가장 작은 역의 원문 이름.
    select distinct on (gs.group_id) gs.group_id, gs.station_nm
    from gst gs
    order by gs.group_id, gs.station_id
  ),
  nearest as (
    -- no_station 줄의 가장 가까운 역 하나(KNN) — 1,500m 안일 때만 이름·호선·거리를 낸다(👤 Q3 「가」 · 승하차 수는 안 냄).
    select s.group_id, st_distance(s.geom::geography, me.gg, false) as d
    from subway_station s cross join me
    order by s.geom::geography <-> me.gg
    limit 1
  ),
  nearest_out as (
    select (select r.station_nm from subway_station r where r.group_id = nr.group_id
             order by r.station_id limit 1) as nm,
           (select array_agg(distinct r.line_nm order by r.line_nm) from subway_station r
             where r.group_id = nr.group_id) as lines,
           round(nr.d)::int as dist_m
    from nearest nr
    where nr.d <= 1500
  ),
  rows_out as (
    -- 빈 상태 넷은 한 줄(status 만 값 · no_station 만 가장 가까운 역 셋).
    select hd.status,
           null::integer as group_id, null::text as station_nm, null::text[] as lines,
           null::text[] as lines_with_data, null::integer as dist_m, null::boolean as has_data,
           null::char(6) as window_from, null::char(6) as window_to, null::integer as months_n,
           null::integer as on_daily, null::integer as off_daily, null::jsonb as bins,
           (select o.nm from nearest_out o where hd.status = 'no_station') as nearest_nm,
           (select o.lines from nearest_out o where hd.status = 'no_station') as nearest_lines,
           (select o.dist_m from nearest_out o where hd.status = 'no_station') as nearest_dist_m,
           0::double precision as sort_d, 0 as sort_g
    from head hd
    where hd.status is not null
    union all
    -- 묶음마다 ok — 하루 평균 = Σ(창 안 합) ÷ Σ(그 달들의 일수)(월별 평균의 평균이 아니다 · 메인 결정 ⓔ).
    -- 창 안 승하차가 없는 묶음(신분당선 등 서울시 자료 밖 노선 역)은 has_data false · 숫자 칸 null(👤 Q2 「가」).
    select 'ok', g.group_id, rp.station_nm, gl.lines, a.lines_with_data, round(g.d)::int,
           a.group_id is not null,
           w.from_mm::char(6), w.to_mm::char(6), coalesce(dy.months_n, 0),
           round(a.on_s / dy.n_days)::int, round(a.off_s / dy.n_days)::int,
           case when a.group_id is not null then jsonb_build_object(
             'h04_07', jsonb_build_object('on', round(a.on_1 / dy.n_days)::int, 'off', round(a.off_1 / dy.n_days)::int),
             'h07_10', jsonb_build_object('on', round(a.on_2 / dy.n_days)::int, 'off', round(a.off_2 / dy.n_days)::int),
             'h10_14', jsonb_build_object('on', round(a.on_3 / dy.n_days)::int, 'off', round(a.off_3 / dy.n_days)::int),
             'h14_17', jsonb_build_object('on', round(a.on_4 / dy.n_days)::int, 'off', round(a.off_4 / dy.n_days)::int),
             'h17_21', jsonb_build_object('on', round(a.on_5 / dy.n_days)::int, 'off', round(a.off_5 / dy.n_days)::int),
             'h21_04', jsonb_build_object('on', round(a.on_6 / dy.n_days)::int, 'off', round(a.off_6 / dy.n_days)::int))
           end,
           null::text, null::text[], null::integer,
           g.d, g.group_id
    from grp g
    cross join win w
    join rep rp on rp.group_id = g.group_id
    join glines gl on gl.group_id = g.group_id
    left join agg a on a.group_id = g.group_id
    left join days dy on dy.group_id = g.group_id
    where (select hd.status from head hd) is null
  )
  select ro.status, ro.group_id, ro.station_nm, ro.lines, ro.lines_with_data, ro.dist_m, ro.has_data,
         ro.window_from, ro.window_to, ro.months_n, ro.on_daily, ro.off_daily, ro.bins,
         ro.nearest_nm, ro.nearest_lines, ro.nearest_dist_m
  from rows_out ro
  -- 가까운 묶음이 먼저(거리 같으면 묶음 번호 차례).
  order by ro.sort_d, ro.sort_g;
$$;

comment on function list_nearby_subway(text) is
  '결정 0045 PR⑥ 이 필지에서 반경 500m 안 서울 지하철 역 묶음마다(가까운 순 · 최대 10줄) 서울시 공표 교통카드 승하차 — '
  '묶음 = 정규화 이름이 같고 서로 600m 안인 역들(환승역 · 서울시가 관리 호선 한 줄에 몰아 세므로 호선마다 따로 내지 않는다 — '
  '충무로 3호선 하차 0). 줄마다 대표 이름 · 호선 전부(lines = 마스터 호선 ∪ 붙은 승하차 호선) · 창 안 자료가 있는 호선 · 거리(m · '
  '묶음 역 가운데 가장 가까운 점) · 창(표 전체 최근 달 기준 12개월 · window_from~window_to) · 그 묶음이 가진 달 수 months_n · '
  '하루 평균 승차·하차(창 안 합 ÷ 그 달들의 일수 합) · 시간대 여섯 칸 bins(h04_07 · h07_10 · h10_14 · h14_17 · h17_21 · h21_04 '
  '마다 on·off 하루 평균). 창 안 승하차가 없는 묶음(신분당선·GTX 등 서울시 자료 밖 노선)은 has_data false · 숫자 null. '
  '상태(위부터 배타): no_coord(필지 좌표 없음) → not_seoul(서울 아님) → no_data(역사마스터나 승하차 표가 비었음 — 화면은 덩이를 '
  '안 그린다) → no_station(500m 안 역 0 · 한 줄 · 가장 가까운 역이 1,500m 안이면 nearest_nm·nearest_lines·nearest_dist_m) → '
  '묶음마다 ok. 역 승하차 수이지 이 건물 앞을 지나는 사람 수(유동인구)가 아니고 이 건물의 값이 아니다. '
  'security definer (subway_station·subway_ridership_m·parcel 이 anon 에게 닫혀 있어 소유자 권한으로 대신 읽는다. '
  '나가는 것은 역 이름·호선·거리와 역 묶음 합계 수뿐이다).';

-- ⚠️ create or replace 는 권한을 유지하지만, 대시보드가 같은 함수를 다시 만들면
--    Supabase 기본 권한이 anon 을 자동으로 붙인다. 만든 자리에서 다시 닫는다.
revoke all on function list_nearby_subway(text) from public, anon, authenticated;

-- 화면이 실제로 부르는 것. public 은 REST 노출에서 빠져 있어(2026-08-24 옛 문 닫기)
-- api 쪽에 통과 함수가 없으면 화면에서 못 부른다.
create or replace function api.list_nearby_subway(p_pnu text)
returns table (
  status           text,
  group_id         integer,
  station_nm       text,
  lines            text[],
  lines_with_data  text[],
  dist_m           integer,
  has_data         boolean,
  window_from      char(6),
  window_to        char(6),
  months_n         integer,
  on_daily         integer,
  off_daily        integer,
  bins             jsonb,
  nearest_nm       text,
  nearest_lines    text[],
  nearest_dist_m   integer
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.list_nearby_subway(p_pnu) $$;

revoke all on function api.list_nearby_subway(text) from public, anon, authenticated;
grant execute on function api.list_nearby_subway(text) to anon, authenticated;

-- ⛔ public.list_nearby_subway 는 끝까지 닫아 둔다 — 통과 함수가 security definer 다.

-- =====================================================================
-- 함수: get_data_freshness — 이 자료는 언제 것인가 (2026-09-05d)
-- =====================================================================
-- 마이그레이션 2026-09-05d. 화면 아래 푸터의 표 한 장이 이 함수 하나만 부른다.
--
-- 왜: 신선도를 아는 길이 `python scripts/post_load.py --check` 뿐이었다 — 우리만 볼 수
--     있는 자리다. 보는 사람은 이 화면의 숫자가 언제 것인지 알 방법이 없었다.
--
-- 날짜를 화면에 박지 않기 위한 함수다. 글자로 적어 두면 적재하는 순간부터 그 글자만
--    거짓말을 한다(코드는 한 줄도 안 고쳤는데 화면이 옛 분기를 말한다). 기준일은 창고에서
--    읽고, "다음 갱신 예정"은 **규칙으로 계산**한다 — 어느 쪽도 사람이 적는 숫자가 아니다.
--
-- 규칙은 다섯뿐이고 함수 안에 한 번씩만 적혀 있다: 분기 자료는 분기말 + 5개월 - 하루(다음
--    분기가 공개되는 달의 말일), 월간 자료(인허가 기준월 · 건축물대장 판 — 2026-10-15a)는
--    기준월 + 3개월 - 하루(다음 판이 공개되는 달의 말일), 실거래는 계약월 + 2개월 - 하루
--    (2026-10-15a · 사장님 결정 — 매달 최근 6개월을 다시 받는다), 국세청 기준시가는 고시일의
--    다음 해 3월 31일, 필지(개별공시지가)는 공시 연도의 다음 해 6월 30일(2026-10-12b · 사장님
--    결정). 주기가 없는 자료는 null 이다 — 없는 주기를 지어내면 "늦었다"는 거짓 신호가 화면에 뜬다.
-- ⓘ 2026-10-29a(결정 0044) — 여섯째 규칙: 대전시 동네 폐업은 받은 날 + 3개월(분기마다 사람이 대전시 사이트에서 받는다).
-- ⓘ 2026-10-31a(결정 0045) — 서울 상권 4종 세 줄: 추정매출·길단위인구(13·14)는 개업·폐업과 같은 분기 규칙,
--   상주·직장인구(15)는 예정일 없음('none' · 사장님 결정 10-31) + 기준 = 값이 바뀐 분기 둘을 글로 합침. 새 규칙 0.
-- ⓘ 2026-11-01a(결정 0045 PR④) — 가게 이력 한 줄(16): 기준 = 표지 store_history_release.last_ym · 점포 줄과 같은 분기 규칙(sangkwon). 새 규칙 0.
-- ⓘ 2026-11-01b(결정 0045 PR⑤) — 일곱째 규칙: SGIS 상권 인구(17)는 받은 날 + 12개월('sgis' · 연 1회 사람이 신청해 받는다).
-- ⓘ 2026-11-02a(결정 0045 PR⑥) — 여덟째 규칙: 지하철 승하차(18)는 기준월 + 2개월의 5일('subway' · 서울시가 매달 5일 무렵
--   전월분 게시). 그리고 서울시 상권분석서비스 세 줄(11·13·14 · 'seoul_openclose')은 분기말 + 5개월 − 하루 → **+ 6개월 − 하루**
--   (👤 2026-11-02 「가」 — 서울시 안내문 「1분기 5월 말 · 2분기 8월 말 · 3분기 11월 말 · 4분기 다음 해 2월 말」).
--
-- ⓘ 월간 규칙은 2026-10-01a 에 바뀌었다(사장님 결정 2026-10-01). 옛 규칙(기준월 + 2개월 - 하루)은
--    **지금 들어 있는 판이 게시된 달**의 말일을 띄웠다 — 건축HUB 인허가 월간 파일은 그 달 다음 달
--    20일 무렵 게시되므로(202608 → 9월 20일 무렵), 매달 1일~20일 무렵에는 이미 지난 날짜가 화면에
--    떴다(2026-10-01 라이브: 202608 → 2026-09-30). 이제 202608 → 2026-10-31(9월분이 게시되는 달).
--
-- 모양이 안 맞으면 계산하지 않는다. `to_date('2026Q3','YYYYMM')` 은 **에러**이고, 그 한 줄이
--    터지면 표가 통째로 사라진다(unit_business.snapshot_ym 은 컬럼 주석이 두 형식을 허용한다).
--
-- api_quota_log 는 안 본다 — 그건 우리 호출 장부이지 자료의 나이가 아니다(하한선일 뿐이라
--    신선도의 근거로 쓰면 틀린 날짜를 자신 있게 적게 된다).
--
-- 시간대는 Asia/Seoul 로 고정한다. 이 DB 는 UTC 라(2026-09-01a) 그냥 날짜로 자르면 한국
--    새벽 0~9시에 어제 날짜가 찍힌다 — 신선도 표가 하루 낡아 보이는 자리다.
create or replace function get_data_freshness()
returns table (
  src           text,
  basis_kind    text,
  basis         text,
  next_expected date,
  cadence       text
)
language sql
stable
security definer
set search_path = public
as $$
  with raw as (
    -- ⓘ 순서를 ord 로 못 박는다. union all 은 순서를 보장하지 않으므로, 이 숫자가 없으면
    --   화면의 줄 순서가 실행할 때마다 달라질 수 있다(사람은 그걸 자료가 바뀐 것으로 읽는다).
    select 1 as ord,
           '점포·업종 (상권정보)'::text as src,
           '분기'::text                 as basis_kind,
           (select r.published_ym::text from snapshot_release r) as basis,
           'sangkwon'::text             as rule_kind,
           '분기마다 (다음 분기 자료가 공개되면 사람이 적재)'::text as cadence
    union all
    -- 2026-10-15a — 실거래는 매달 최근 6개월을 다시 받는다(사장님 결정 2026-10-15 · 규칙 'tx').
    select 2, '실거래 (매매)', '계약월',
           (select max(t.contract_ym)::text from transaction t),
           'tx',
           '월 1회 (최근 6개월 다시 받기)'
    union all
    -- 2026-10-15a — 기준은 적재일(max(building.updated_at))이 아니라 표지의 판이다(30개 구를 다 넣은 뒤
    --   사람이 올린다). 규칙은 인허가와 같은 월간 갈래 — 건축HUB 일괄 파일도 다음 달 20일 무렵 게시된다.
    select 3, '건축물대장', '판',
           (select r.release_ym::text from ledger_release r),
           'permit',
           '월간 파일 (사람이 적재)'
    union all
    select 4, '상권 경계', '계산일',
           (select (max(t.computed_at) at time zone 'Asia/Seoul')::date::text from district t),
           'none',
           '비정기 (원천이 바뀌면)'
    union all
    select 5, 'LH 상가 공고', '수집일',
           (select (max(t.collected_at) at time zone 'Asia/Seoul')::date::text from lh_notice t),
           'none',
           '주 1회 감시 · 적재는 사람'
    union all
    select 6, '건축 인허가', '기준월',
           (select max(t.loaded_ym)::text from arch_permit t),
           'permit',
           '월 1회'
    union all
    select 7, '국세청 기준시가', '고시일',
           (select max(t.notice_date)::text from nts_base_price t),
           'nts',
           '연 1회 (매년 3월 고시)'
    union all
    select 8, '상권 임대 동향 (부동산원)', '분기',
           (select max(t.quarter)::text from rent_stat t),
           'rone',
           '분기마다'
    union all
    -- ⓘ 9번(옛 성적표 줄)은 2026-10-18a(결정 0041)에 뺐다 — 뒤 번호는 그대로 둔다(순서만 정하는 칸이다).
    -- 2026-10-12b — 기준은 우리가 받아 둔 날(updated_at)이 아니라 개별공시지가의 공시 연도다
    --   (사장님 결정 2026-10-12). smallint 라 '2026' 네 자리로 나온다.
    select 10, '필지 (토지 특성)', '공시 연도',
           (select max(t.land_price_year)::text from parcel t),
           'land_year',
           '연 1회 (브이월드)'
    union all
    -- 결정 0033 — 서울시 상권분석서비스 개업·폐업. 분기 꼴이 'YYYYQ' 다섯 자리(Q 없음)다.
    select 11, '상권 개업·폐업 (서울시)', '분기',
           (select max(t.quarter)::text from district_openclose t),
           'seoul_openclose',
           '분기마다'
    union all
    -- 2026-10-29a(결정 0044) — 대전시 동네 폐업. 기준 = 사람이 대전시 사이트에서 받은 날(표지 한 줄)이다.
    select 12, '동네 폐업 (대전시)', '받은 날',
           (select r.received_on::text from daejeon_closure_release r),
           'daejeon_closure',
           '분기마다 (사람이 대전시 사이트에서 받음)'
    union all
    -- 2026-10-31a(결정 0045) — 서울시 상권분석서비스 추정매출·길단위인구. 분기 꼴은 개업·폐업과 같은 'YYYYQ' 라
    --   같은 규칙(seoul_openclose — 분기말 + 6개월 - 하루 · 👤 2026-11-02 「가」 · 2026-11-02a 부터)을 쓴다.
    select 13, '상권 추정매출 (서울시)', '분기',
           (select max(t.quarter)::text from district_sales t),
           'seoul_openclose',
           '분기마다'
    union all
    select 14, '상권 길단위인구 (서울시)', '분기',
           (select max(t.quarter)::text from district_pop_flow t),
           'seoul_openclose',
           '분기마다'
    union all
    -- 2026-10-31a(결정 0045 · 사장님 결정 10-31 「다음 예정 없음」) — 상주·직장인구는 한 줄. 기준 = 값이 마지막으로
    --   바뀐 분기 둘을 글로 합친다(표지 seoul_trdar_release). 서울시 공지는 연 1회지만 실제 갱신이 불규칙(상주
    --   2024·2025 건너뜀)이라 예정일을 계산하지 않는다('none' → null). 표지가 비면 basis 도 null(화면 '자료 없음').
    select 15, '상권 상주·직장인구 (서울시)', '값이 바뀐 분기',
           (select '상주 ' || left(a.value_quarter, 4) || '년 ' || right(a.value_quarter, 1) || '분기, 직장 '
                   || left(b.value_quarter, 4) || '년 ' || right(b.value_quarter, 1) || '분기'
              from seoul_trdar_release a, seoul_trdar_release b
             where a.tbl = 'district_pop_resident' and b.tbl = 'district_pop_worker'),
           'none',
           '연 1회 (서울시 공지) · 실제는 불규칙 — 예정일 계산 안 함'
    union all
    -- 2026-11-01a(결정 0045 PR④) — 가게 이력 결과표의 마지막 분기. 점포 줄(ord 1)과 같은 `sangkwon` 규칙 — 같은 분기면
    --   같은 날 「지났습니다」가 뜬다(정상 · 새 분기 적재 → 빌드 → 적재 순서). 표지가 비면 basis null(화면 '자료 없음').
    select 16, '가게 이력 (점포 자료 누적)', '분기',
           (select r.last_ym::text from store_history_release r),
           'sangkwon',
           '분기마다 (새 분기 점포 자료를 적재한 뒤 다시 굽는다)'
    union all
    -- 2026-11-01b(결정 0045 PR⑤) — SGIS 집계구 통계를 대전 상권에 나눠 담은 결과표의 받은 날(표지 sgis_census_release).
    --   사람이 SGIS 자료제공에서 연 1회 신청해 받는다 — 받은 날 + 12개월(규칙 'sgis'). 표지가 비면 basis null(화면 '자료 없음').
    select 17, '상권 인구 (통계청 집계구)', '받은 날',
           (select r.received_on::text from sgis_census_release r),
           'sgis',
           '연 1회 (사람이 SGIS 자료제공에서 신청해 받음)'
    union all
    -- 2026-11-02a(결정 0045 PR⑥) — 서울시 지하철 승하차의 기준월(표 전체 max(use_mm) — 기본키 첫 칸이 받친다).
    --   서울시가 매달 5일 무렵 전월분을 게시한다 — 기준월 + 2개월의 5일(규칙 'subway'). 표가 비면 basis null(화면 '자료 없음').
    select 18, '지하철 승하차 (서울시)', '기준월',
           (select max(t.use_mm)::text from subway_ridership_m t),
           'subway',
           '매달 (서울시가 다음 달 5일 무렵 전월분 게시)'
  ),
  norm as (
    -- 분기 규칙을 쓰는 세 줄을 **같은 모양('YYYYMM' 분기말 달)** 으로 맞춘다. 이렇게 해야
    -- 아래 계산이 한 번만 적힌다 — 세 벌로 적어 두면 한쪽만 고쳐지는 날 자료끼리 서로
    -- 다른 주기를 말한다.
    -- ⛔ 서울시 분기 꼴('20262')은 둘째 갈래(`YYYYQn`)에도 첫째 갈래(여섯 자리)에도 안 걸린다 —
    --   셋째 갈래가 없으면 그 줄은 에러 없이 '정해진 주기 없음'(null)이 된다(결정 0033 v3 재검사).
    select r.*,
           case
             when r.rule_kind = 'sangkwon' and r.basis ~ '^\d{4}(0[1-9]|1[0-2])$'
               then r.basis
             when r.rule_kind = 'rone' and r.basis ~ '^\d{4}Q[1-4]$'
               then left(r.basis, 4) || lpad((right(r.basis, 1)::int * 3)::text, 2, '0')
             when r.rule_kind = 'seoul_openclose' and r.basis ~ '^\d{4}[1-4]$'
               then left(r.basis, 4) || lpad((right(r.basis, 1)::int * 3)::text, 2, '0')
           end as q_ym
    from raw r
  )
  select n.src,
         n.basis_kind,
         n.basis,
         case
           -- 서울시 상권분석서비스 분기 자료(개업·폐업·추정매출·길단위인구 — 'seoul_openclose'): 분기말 + 6개월 - 하루
           --   (👤 2026-11-02 「가」 · 2026-11-02a — 서울시 안내문 「1분기 5월 말 · 2분기 8월 말 · 3분기 11월 말 ·
           --   4분기 다음 해 2월 말」 게시). 아래 일반 분기 갈래보다 **앞**에 둔다(case 는 위에서부터 고른다).
           when n.q_ym is not null and n.rule_kind = 'seoul_openclose'
             then (to_date(n.q_ym, 'YYYYMM') + interval '6 months' - interval '1 day')::date
           -- 분기 자료(상권정보 · 부동산원 · 가게 이력): 다음 분기가 **공개되는 달**의 말일(분기말 + 5개월 - 하루).
           when n.q_ym is not null
             then (to_date(n.q_ym, 'YYYYMM') + interval '5 months' - interval '1 day')::date
           -- 월간 자료(인허가 기준월 · 건축물대장 판): 다음 판이 **공개되는 달**의 말일(기준월 + 3개월 - 하루).
           when n.rule_kind = 'permit' and n.basis ~ '^\d{4}(0[1-9]|1[0-2])$'
             then (to_date(n.basis, 'YYYYMM') + interval '3 months' - interval '1 day')::date
           -- 실거래: 계약월 + 2개월 - 하루(사장님 결정 2026-10-15 — 매달 최근 6개월을 다시 받는다).
           when n.rule_kind = 'tx' and n.basis ~ '^\d{4}(0[1-9]|1[0-2])$'
             then (to_date(n.basis, 'YYYYMM') + interval '2 months' - interval '1 day')::date
           -- 연 1회: 다음 해 3월 31일(국세청 고시가 매년 3월).
           when n.rule_kind = 'nts' and n.basis ~ '^\d{4}-\d{2}-\d{2}$'
             then make_date(left(n.basis, 4)::int + 1, 3, 31)
           -- 연 1회: 개별공시지가는 공시 연도의 다음 해 6월 30일(사장님 결정 2026-10-12).
           --   네 자리 연도일 때만 — 모양이 다르면 ::int 가 터져 표가 통째로 사라진다.
           when n.rule_kind = 'land_year' and n.basis ~ '^\d{4}$'
             then make_date(n.basis::int + 1, 6, 30)
           -- 대전시 동네 폐업: 받은 날 + 3개월(분기마다 사람이 받는다 — 2026-10-29a · 결정 0044).
           --   'YYYY-MM-DD' 일 때만 — 모양이 다르면 ::date 가 터져 표가 통째로 사라진다.
           when n.rule_kind = 'daejeon_closure' and n.basis ~ '^\d{4}-\d{2}-\d{2}$'
             then (n.basis::date + interval '3 months')::date
           -- SGIS 상권 인구: 받은 날 + 12개월(연 1회 사람이 신청해 받는다 — 2026-11-01b · 결정 0045 PR⑤).
           --   'YYYY-MM-DD' 일 때만 — 모양이 다르면 ::date 가 터져 표가 통째로 사라진다.
           when n.rule_kind = 'sgis' and n.basis ~ '^\d{4}-\d{2}-\d{2}$'
             then (n.basis::date + interval '12 months')::date
           -- 지하철 승하차(서울시): 기준월 + 2개월의 5일(서울시가 매달 5일 무렵 전월분 게시 — 2026-11-02a · 결정 0045 PR⑥).
           --   'YYYYMM' 일 때만 — 모양이 다르면 to_date 가 터져 표가 통째로 사라진다.
           when n.rule_kind = 'subway' and n.basis ~ '^\d{4}(0[1-9]|1[0-2])$'
             then (to_date(n.basis, 'YYYYMM') + interval '2 months' + interval '4 days')::date
         end as next_expected,
         n.cadence
  from norm n
  order by n.ord;
$$;

comment on function get_data_freshness() is
  '화면 아래 "이 자료는 언제 것인가" 표. 열일곱 갈래 자료의 가장 최근 도장(분기·계약월·판·'
  '계산일·수집일·기준월·고시일·공시 연도·받은 날·값이 바뀐 분기)을 창고에서 읽어 한 줄씩 준다. '
  '⛔ 숫자를 화면에 박지 않기 위한 함수다 — 신선도를 글자로 적어 두면 적재하는 순간부터 '
  '그 글자만 거짓말을 한다. next_expected 도 사람이 적는 값이 아니라 규칙으로 계산한다: '
  '분기 자료는 분기말 달 + 5개월 - 하루(다음 분기가 공개되는 달의 말일 · 서울시 상권분석서비스 분기 자료는 + 6개월 - 하루 — 분기 꼴 셋 '
  '''YYYYMM''·''YYYYQn''·''YYYYQ''(서울시 다섯 자리)를 같은 분기말 달로 맞춘 뒤 한 번만 계산), 월간 자료'
  '(인허가 기준월·건축물대장 판)는 기준월 + 3개월 - 하루(다음 판이 공개되는 달의 말일), 실거래는 계약월 + '
  '2개월 - 하루(매달 최근 6개월을 다시 받는다), 국세청 기준시가는 고시일의 다음 해 3월 31일, '
  '필지(개별공시지가)는 공시 연도의 다음 해 6월 30일(기준값이 네 자리 연도일 때만), 대전시 동네 폐업은 '
  '받은 날 + 3개월(분기마다 사람이 받는다 · 기준값이 YYYY-MM-DD 일 때만), SGIS 상권 인구는 받은 날 + 12개월(연 1회 · 같은 모양일 때만), 지하철 승하차(서울시)는 기준월 + 2개월의 5일(매달 · YYYYMM 일 때만). '
  '서울 상권 추정매출·길단위인구는 '
  '개업·폐업과 같은 분기 규칙(분기말 + 6개월 - 하루 — 서울시 안내문의 게시 달 말일)이고, 서울 상권 상주·직장인구는 실제 갱신이 불규칙해 예정일을 계산하지 않는다'
  '(기준 = 값이 마지막으로 바뀐 분기 둘을 글로 합침). '
  '주기가 없는 자료는 null 이다 — 없는 주기를 지어내면 "늦었다"는 거짓 신호가 뜬다. '
  '기준값이 그 모양이 아니면 계산하지 않고 그 칸만 비운다(to_date 가 터지면 표가 통째로 '
  '사라진다). timestamptz 는 전부 Asia/Seoul 로 옮겨 날짜를 자른다 — 이 DB 가 UTC 라 '
  '그냥 자르면 한국 새벽 0~9시에 어제 날짜가 찍힌다. '
  '⛔ api_quota_log 는 안 본다 — 그건 우리 호출 장부이지 자료의 나이가 아니고, 하한선일 뿐이다. '
  '자료가 0행이면 basis 가 null 이고 줄은 그대로 나온다(화면이 "자료 없음"이라 적는다 — '
  '줄을 빼면 "그런 자료를 안 쓴다"로 읽힌다). '
  'security definer (열일곱 표가 전부 anon 에게 닫혀 있어 소유자 권한으로 대신 읽는다. '
  '나가는 것은 집계 도장 열일곱 개뿐이고 원본 행은 한 줄도 안 나간다). 2026-09-05d · 월간 규칙 2026-10-01a · '
  '서울 개업·폐업 2026-10-05b · 필지 공시 연도 2026-10-12b · 실거래·대장 판 월간 규칙 2026-10-15a · '
  '성적표 줄 뺌 2026-10-18a(결정 0041) · 대전시 동네 폐업 2026-10-29a(결정 0044) · 서울 상권 4종 세 줄 2026-10-31a(결정 0045) · 가게 이력 2026-11-01a(결정 0045 PR④) · SGIS 상권 인구 2026-11-01b(결정 0045 PR⑤) · 지하철 승하차·서울시 세 줄 + 6개월 2026-11-02a(결정 0045 PR⑥)';

-- ⚠️ create or replace 는 권한을 유지하지만, 대시보드가 같은 함수를 다시 만들면
--    Supabase 기본 권한이 anon 을 자동으로 붙인다. 만든 자리에서 다시 닫는다.
revoke all on function get_data_freshness() from public, anon, authenticated;

-- 화면이 실제로 부르는 것. public 은 REST 노출에서 빠져 있어(2026-08-24 옛 문 닫기)
-- api 쪽에 통과 함수가 없으면 화면에서 못 부른다.
create or replace function api.get_data_freshness()
returns table (
  src           text,
  basis_kind    text,
  basis         text,
  next_expected date,
  cadence       text
)
language sql
stable
security definer
set search_path = ''
as $$ select * from public.get_data_freshness() $$;

revoke all on function api.get_data_freshness() from public, anon, authenticated;
grant execute on function api.get_data_freshness() to anon, authenticated;

-- ⛔ public.get_data_freshness 는 끝까지 닫아 둔다 — 통과 함수가 security definer 라
--    소유자 권한으로 부르므로 anon 에게 열 필요가 없다.

-- 안 알리면 새 스키마 캐시가 다음 재시작까지 안 잡혀 404 가 난다.
notify pgrst, 'reload schema';

-- =====================================================================
-- 완료
-- =====================================================================
-- 다음 단계:
--   1) 법정동코드 적재
--   2) 상권정보 분기 파일 → unit_business + parcel/building/unit
--   3) 조인 성공률 측정 (90% 미만이면 정규화 로직 재점검)
-- =====================================================================
