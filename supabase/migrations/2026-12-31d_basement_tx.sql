-- =====================================================================
-- 구의 지하 거래 낱건을 내는 함수 (2026-12-31d · 결정 0051)
-- =====================================================================
-- 왜
-- --
-- 바른 층(결정 0050)으로 지하 거래가 드러났지만 한 구에 몇 건, 그것도 건물 몇 곳의 것이다. 구 단가 칸에 가운데값
-- 하나로 적으면 구 전체의 지하 값으로 읽힌다 → 사장님 결정 42(2026-12-31): 가운데값 대신 거래마다 점 하나 +
-- 「낮은 값~높은 값」 + 「건물 N곳, M건」. 그 점의 재료를 내는 함수다.
--
-- 무엇이 생기나 (새 함수 둘만 — 있는 표·요약표·함수는 한 글자도 안 바꾼다)
-- ------------------------------------------------------------------------
--   ① list_sigungu_basement_tx(sigungu) — mv_sigungu_tx_stats 의 「지하」 칸과 같은 조건의 거래. 최신순 100행.
--      공개키에 닫힘. 땅 번호는 내보내지 않는다(이 답 안의 땅들을 땅 번호 차례로
--      1부터 센 building_no 만).
--   ② api 쌍둥이 — 화면은 이쪽만 부른다(anon · authenticated 실행). 공개 호출 허용 목록 +1
--      (post_load.py 의 ANON_CALLABLE_ALLOWLIST).
--
-- 앞의 것
-- -------
-- 2026-12-31b·c(mv_tx_floor_fix)가 먼저 들어 있어야 한다 — 없으면 함수 만들기가 그 이름을 못 찾아 멈추고 통째로 되돌아간다.
--
-- 잠금
-- ----
-- 함수만 만든다 — 표·뷰에 화면을 막는 잠금이 없다. 형제 관습대로 `lock_timeout` 은 **begin 앞**(세션 설정)에 둔다.
--
-- ⛔ 전부 아니면 전무 — `begin; … commit;`
-- `scripts/dbx.py -f` 는 자동커밋이라 묶지 않으면 원본만 있고 api 쌍둥이가 없는 채 남을 수 있다. `notify pgrst` 는 commit **뒤**.
--
-- 운영 순서 (사장님 허락 뒤 · 본 폴더에서)
-- ----------------------------------------
--   2026-12-31c → python scripts/dbx.py -f supabase/migrations/2026-12-31d_basement_tx.sql → PR 합치기 →
--   python scripts/post_load.py → python scripts/post_load.py --check
--   ⓘ 화면이 먼저 나가도 깨지지 않는다 — 함수가 없으면 지하 띠는 건수만 적는다.
--
-- 적용 뒤 확인 (dbx — 읽기만)
-- ---------------------------
--   지하 건수가 구마다 요약표와 같은가(어긋난 줄 0 이 기대 · 한 구 100건을 넘으면 그 구는 100):
--     select s.sigungu_code, s.n, (select count(*) from list_sigungu_basement_tx(s.sigungu_code)) as got
--     from mv_sigungu_tx_stats s where s.floor_band = '지하'
--       and least(s.n, 100) <> (select count(*) from list_sigungu_basement_tx(s.sigungu_code));
--
-- 되돌리기 — **새 마이그레이션 파일**로(적용한 뒤에는 이 파일이 원장이라 고치지 않는다)
-- ------------------------------------------------------------------------------------
--   set lock_timeout → begin → drop function if exists api.list_sigungu_basement_tx(text) →
--   drop function if exists public.list_sigungu_basement_tx(text) → commit → notify. 정본·허용 목록 되돌림(이 PR)과 함께.

set lock_timeout = '2s';
set statement_timeout = '60s';

begin;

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

revoke all on function api.list_sigungu_basement_tx(text) from public, anon, authenticated;
grant execute on function api.list_sigungu_basement_tx(text) to anon, authenticated;

commit;

-- PostgREST 가 새 함수를 바로 알아보게(commit 뒤라야 보인다).
notify pgrst, 'reload schema';
