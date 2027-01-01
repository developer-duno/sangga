-- =====================================================================
-- 2027-01-02a — 되찾은 옛 거래 (표 셋 + 함수 하나 + api 쌍둥이)
-- =====================================================================
-- 왜
-- --
-- 정부 실거래 공개 자료는 옛 거래(칸은 2023년까지 · 통째 건물은 전부)의 번지를 가려서, 사이트에는 2024년 뒤 칸 거래만
-- 보인다. 정부 내려받기 파일의 「도로명」 칸을 더해 건축물대장과 맞대면, 맞는 땅이 하나뿐인 거래는 그 땅에 붙일 수 있다.
--
-- 무엇이 생기나 (전부 새 객체 — 있는 표·요약표·함수는 한 글자도 안 바꾼다)
-- ------------------------------------------------------------------------
--   ① tx_found — 되찾은 거래(통째 = 모든 해 · 칸 = 202312 까지). 처음 적재 약 20만 줄.
--   ② tx_found_hidden — 내려 달라는 요청이 온 땅. ⛔ 적재기는 이 표를 비우지 않는다.
--   ③ tx_found_release — 표지 한 줄(어느 달까지의 파일인가 · 줄 수).
--   ④ get_parcel_found_txs(닫힘) + api.get_parcel_found_txs(공개키) — 화면이 부르는 문.
--   공개 호출 허용 목록 +1(post_load.py 의 ANON_CALLABLE_ALLOWLIST).
-- ⛔ 표·함수·comment 는 정본(schema.sql)과 글자 그대로다 — tests/test_found_tx_migration.py 가 대조한다.
--
-- 잠금
-- ----
-- 새 객체만 만들어 **기존 표를 잠그지 않는다**. 형제 관습대로 `lock_timeout` 은 **begin 앞**(세션 설정)에 둔다.
--
-- ⛔ 전부 아니면 전무 — `begin; … commit;`. `scripts/dbx.py -f` 는 자동커밋이라 중간에 끊기면 닫기 전의 표가 남는다.
--    `notify pgrst` 는 commit **뒤**.
--
-- 운영 순서 (사장님 허락 뒤 · 본 폴더에서)
-- ----------------------------------------
--   python scripts/dbx.py -f supabase/migrations/2027-01-02a_found_tx.sql → PR 합치기 →
--   python scripts/build_found_tx.py → python scripts/collectors/load_found_tx.py --dry-run → 실적재 →
--   python scripts/post_load.py → python scripts/post_load.py --check
--   ⓘ 적재 전에는 함수가 {"last_ym": null, "whole": [], "unit": []} 를 준다 — 화면은 칸을 숨긴다.
--   ⓘ 이 파일을 넣고 PR 을 합치기 전에 본 폴더(main)에서 `--check` 를 돌리면 새 함수가 허용 목록 밖이라 [사고]가 되는 것이 정상이다.
--
-- 적용 뒤 확인 (dbx — 읽기만)
-- ---------------------------
--   select has_table_privilege('anon', 'tx_found', 'select'),
--          has_table_privilege('anon', 'tx_found_hidden', 'select');                          -- f · f
--   select has_function_privilege('anon', 'get_parcel_found_txs(text)', 'execute'),
--          has_function_privilege('anon', 'api.get_parcel_found_txs(text)', 'execute');       -- f · t
--   select api.get_parcel_found_txs('1111010100100010000');                                   -- 적재 전이면 빈 목록 둘
--
-- 되돌리기 — **새 마이그레이션 파일**로(적용한 뒤에는 이 파일이 원장이라 고치지 않는다)
-- ------------------------------------------------------------------------------------
--   화면에서만 내리기: revoke execute on function api.get_parcel_found_txs(text) from anon, authenticated;
--   전부 걷기: set lock_timeout → begin → drop function api.get_parcel_found_txs(text) → drop function
--   public.get_parcel_found_txs(text) → drop table tx_found, tx_found_release → commit → notify.
--   ⛔ tx_found_hidden 은 남긴다(내려 달라는 요청의 기록이다). 정본·허용 목록 되돌림과 함께.
-- =====================================================================

set lock_timeout = '5s';
set statement_timeout = '60s';

begin;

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

commit;

-- PostgREST 가 새 함수를 바로 알아보게(commit 뒤라야 보인다).
notify pgrst, 'reload schema';
