-- =====================================================================
-- 2026-12-14a — 상권 임대 동향: 한 상권·한 종류의 낡은 조사구역 줄 빼기 (#422 보완)
-- =====================================================================
--
-- 왜
-- --
-- 부동산원이 2026Q3 에 오피스 상권을 다시 나눴다 — 옛 이름(`서울>여의도마포>여의도` 등)은 2026Q2 에서
-- 멈추고 새 이름(`서울>여의도지역>여의도`)이 이어 간다. #422 가 짝 표(district_rone_map)에 새 이름 줄을 더해
-- 한 상권이 옛·새 이름 둘에 이어지면, list_rent_stats 의 `latest` 는 (조사구역, 종류)마다 최신 줄을 고르므로
-- 그 상권의 오피스 줄이 **둘**(옛 2분기 + 새 3분기) 나간다 → 화면(src/lib/rentStats.ts rentSourceBasis) 날짜 줄
-- 괄호에 「(오피스 2026년 2분기)」가 남는다. 👤 2026-12-14 「겹침 줄 = 이번 PR 에서 같이」.
--
-- 무엇이 바뀌나
-- -------------
--   ① list_rent_stats 본문 — (상권, 종류)마다 그 상권 줄들의 최신 분기보다 낡은 줄은 내지 않는다(joined 덩어리 +
--      바깥 where). 같은 최신 분기의 여러 조사구역 줄은 **그대로 다** 낸다(서로 다른 조사구역의 값). 옛 이름밖에
--      없는 상권(짝 못 지은 곳 — 강남대로 등)은 그 줄이 곧 최신이라 그대로 남는다.
--   ② comment on function — 새 동작 한 문장을 더했다.
--   ⓘ 돌려주는 칸·서명·머리(language · stable · security definer · set search_path)는 그대로라 `create or replace`
--      로 된다(지우지 않는다). api 쌍둥이는 글 그대로 다시 적고 권한을 다시 닫는다/연다(형제 관습 — 대시보드가
--      다시 만들면 Supabase 기본 권한이 anon 을 붙인다). 공개 호출 허용 목록은 그대로다.
--   ⛔ 「기타」 묶음(강남기타·도심기타·기타지역>기타·대전>기타)은 잇지 않는다 — 짝 표는 #422 1차분 그대로(👤 12-14).
-- ⛔ 머리·본문·comment·revoke 는 정본(schema.sql)과 글자 그대로다 — tests/test_rent_stats_newest_quarter_migration.py
--    가 대조하고, 로컬 PostgreSQL 이 있으면 옛 판(2026-10-04a) 위에 이 파일을 통째로 적용해 줄을 실제로 본다.
--
-- 잠금
-- ----
-- 함수만 바꾼다 — 표·뷰 잠금 없음. 형제 관습대로 `lock_timeout` 은 **begin 앞**(세션 설정)에 둔다.
--
-- ⛔ 전부 아니면 전무 — `begin; … commit;`
-- -----------------------------------------
-- `scripts/dbx.py -f` 는 자동커밋이다. 한 덩어리로 묶는다. `notify pgrst` 는 commit **뒤**.
--
-- 실행 순서 — 짝 표 적재와 같은 창에서
-- ------------------------------------
-- 이 파일을 먼저 넣어도 지금(짝 표 옛 판) 화면은 그대로다 — 한 상권·한 종류에 이름이 하나뿐이면 걸러질 줄이 없다
-- (같은 분기 두 구역은 그대로 둘). 그래서 **이 파일 → 짝 표 적재(load_rone_map.py)** 순서가 안전하다(반대 순서면
-- 그 사이 여의도 등 오피스 칸에 옛 2분기 줄이 함께 뜬다).
--   ① python scripts/dbx.py -f supabase/migrations/2026-12-14a_rent_stats_newest_quarter.sql
--   ② python scripts/load_rone_map.py (#422 짝 표)
--   ③ seed 에서 뺀 여의도마포 셋 9줄을 DB 에서도 지운다 — load_rone_map.py 는 seed 에서 뺀 줄을 안 지운다(세기만 한다):
--        delete from district_rone_map where rone_region_nm in
--          ('서울>여의도마포>공덕역','서울>여의도마포>당산역','서울>여의도마포>여의도');   -- 9행 기대
--      (①이 이 9줄을 걸러 화면 영향은 0 이다 — 짝 표를 seed 와 같게 두는 위생)
--   ④ python scripts/post_load.py --check — 0 이어야 한다
--      (정본↔라이브 함수 일치 — 합친 뒤 ① 전에 본 폴더에서 --check 를 돌리면 list_rent_stats 본문이 갈려 [사고]가
--      나는 것이 정상이다). 종류별 신선도 [주의] 두 줄(오피스 98/143곳 · 집합상가 2/217곳 · 12-14 이름표로 계산)은
--      정상이다 — 오피스 98곳은 새 이름이 「기타」 묶음뿐이거나 없어 일부러 안 이은 곳(docs/알려진한계.md).
--
-- 적용 뒤 확인 (dbx — 읽기만)
-- --------------------------
--   select oid::regprocedure, proconfig, prosecdef, provolatile from pg_proc where proname = 'list_rent_stats';
--     -- 두 줄(public·api) · 둘 다 prosecdef t · provolatile s
--   여의도 상권 필지 하나로 select bld_type, rone_region_nm, quarter from list_rent_stats('<pnu>') —
--     짝 표 적재 뒤 오피스는 `서울>여의도지역>여의도` 2026Q3 한 줄 · 상가 세 종류는 옛 이름 그대로.
--   강남대로 필지 하나 — 오피스 `서울>강남>강남대로` 2026Q2 한 줄 그대로(짝 못 지은 곳).
--
-- 되돌리기
-- --------
-- **새 마이그레이션 파일**로 2026-10-04a 의 list_rent_stats 정의·comment·revoke 를 다시 적용하고(서명 같음 →
-- create or replace) 이 PR 의 정본 덩어리를 revert. 적용된 이 파일은 고치지 않는다(원장).

set statement_timeout = '60s';
set lock_timeout = '5s';

begin;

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

commit;

notify pgrst, 'reload schema';
