-- =====================================================================
-- 실거래의 바른 층 — 층 칸에 호 번호가 든 분명한 거래만 대장과 맞대 바로 보인다 (2026-12-31b · 결정 0050)
-- =====================================================================
-- 왜
-- --
-- 신고된 실거래의 층 칸에 층이 아니라 호 번호의 앞 숫자가 든 거래가 있다(5층 건물의 「50층」 — 5001~5020호가 있는
-- 층은 5층이다). 화면 목록이 없는 층을 말하고, 구 층대 단가에서는 1·2층 거래가 '3층이상' 에 섞인다.
-- 사장님 결정 16(2026-12-31): 분명한 것은 바른 층으로 그냥 보인다 · 애매한 것은 바꾸지 않는다.
-- 설계 때 운영 창고 실측(2026-12-31 · 읽기 전용): 드는 거래 466건(땅 32곳) · 구 단가 120칸 중 19칸이 바뀐다.
--
-- 무엇을 만드나
-- ------------
--   ① mv_tx_floor_fix(새 요약표) — 거래 번호 → 바른 층. 다섯 조건은 정본(schema.sql) 「⓪ 실거래의 바른 층」 머리말.
--      transaction 표는 고치지 않는다.
--   ② list_parcel_transactions — 층만 coalesce(바른 층, 신고된 층). 돌려주는 칸·머리(security definer · set
--      search_path · stable)·차례·100줄 상한은 그대로다. 서명과 칸이 같아 replace 로 갈아 끼우고 api 쌍둥이는 안 건드린다.
--   ③ mv_sigungu_tx_stats — 층대를 바른 층으로 나눈다. where·24개월 창·가운데값 셈·칸은 그대로다.
--      ⛔ 물질화뷰는 정의를 못 고친다 → 떨어뜨리고 다시 굽는다(2026-10-18a 와 같은 꼴). 매달린 뷰는 없다
--      (get_sigungu_tx_stats 는 문자열 본문 sql 함수라 의존이 기록되지 않는다).
--   안 바꾸는 것: mv_sigungu_tx_yearly(층은 '없음' 셈에만 쓴다) · api 쌍둥이 둘 · get_data_freshness.
--   새 함수 0 · 새 grant 0 · 칸 바꿈 0.
--
-- 잠금과 걸리는 시간
-- ------------------
-- ① 은 읽기 잠금(ACCESS SHARE)만 잡고 약 40초 걸린다(설계 때 본문 실측 36.8초) → 세션 기본 시간 제한보다 길 수 있어
-- statement_timeout 을 300초로 넓힌다. ③ 의 떨어뜨리기는 mv_sigungu_tx_stats 에 ACCESS EXCLUSIVE 를 잡고 commit
-- 까지 간다 → 오래 걸리는 ① 을 먼저 하고 ③ 을 맨 끝에 둬 구 단가 조회가 기다리는 시간을 줄인다(③ 굽기 1초 안팎 — 추정).
-- `lock_timeout` 은 **begin 앞**(세션 설정)에 둔다 — 2초 넘게 못 잡으면 통째로 되돌아가 아무것도 안 바뀐다(다시 돌리면 된다 ·
-- 그때 ① 의 40초도 다시 든다).
--
-- ⛔ 전부 아니면 전무 — `begin; … commit;`
-- `scripts/dbx.py -f` 는 자동커밋이라 묶지 않으면 중간에 끊겼을 때 구 단가가 통째로 사라진 채 남는다. 한 덩어리라
-- 목록과 구 단가가 **같은 순간에** 바른 층으로 넘어간다.
-- ⓘ 이미 적용된 창고에 한 번 더 돌리면 ① 에서 "이미 있다" 로 멈추고 통째 되돌아간다(바뀌는 것 0).
--
-- 운영 순서 (사장님 허락 뒤 · 본 폴더에서)
-- ----------------------------------------
--   python scripts/dbx.py -f supabase/migrations/2026-12-31b_tx_floor_fix.sql → PR 합치기 →
--   python scripts/post_load.py → python scripts/post_load.py --check
--   ⚠️ 합치기 전 본 폴더의 post_load.py 는 새 요약표를 모른다(그 사이 돌리면 새 표만 안 구워진다 · 에러 0).
--
-- 적용한 사람이 보게 되는 것
-- --------------------------
--   SET ×2 · BEGIN · SELECT n(바른 층 줄 수) · COMMENT · CREATE INDEX · ANALYZE · REVOKE ·
--   CREATE FUNCTION · COMMENT · REVOKE ·
--   DROP MATERIALIZED VIEW · SELECT n · COMMENT · CREATE INDEX · ANALYZE · REVOKE · COMMIT
--
-- 되돌리기 — **새 마이그레이션 파일**로(적용한 뒤에는 이 파일이 원장이라 고치지 않는다) + 정본·post_load.py 되돌림(PR revert)
-- -----------------------------------------------------------------------------------------------------------------------
--   ⓘ 함수 정의 문장을 여기 글자로 적지 않는다(tests/test_schema_function_drift.py 의 파서가 주석을 안 걷는다). 대신
--     **글자 그대로 옮겨 올 곳**을 적는다 — 행 번호는 tests/test_tx_floor_fix_migration.py 가 실제로 꺼내 돌려 본다.
--
--   set lock_timeout = '2s';
--   begin;
--   -- (1) list_parcel_transactions = 2026-10-08a_transaction_share_flag.sql 121-168행(정의 · comment · revoke) 그대로.
--   -- (2) mv_sigungu_tx_stats = 2026-10-18a_price_use_group.sql 370-414행(drop · create · comment · 색인 · analyze · revoke) 그대로.
--   -- (3) 그 **뒤에** 새 요약표를 지운다(구 단가 요약표가 기대고 있어 먼저 지우면 막힌다):
--   --     drop materialized view if exists mv_tx_floor_fix;
--   commit;
--   ⚠️ post_load.py 의 REFRESH_MVS 에서 한 줄을 함께 뺀다 — 안 빼면 없는 요약표를 갱신하려다 멈춘다.

set lock_timeout = '2s';
set statement_timeout = '300s';

-- ⛔ 여기부터 commit 까지가 **한 덩어리**다(위 머리말 참조).
begin;

-- ① 새 요약표 — 거래 번호 → 바른 층(정본과 글자 그대로).
create materialized view mv_tx_floor_fix as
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
  and m.lead_min >= 1 and t.f / 10 = m.lead_min;            -- 조건 4

comment on materialized view mv_tx_floor_fix is
  '결정 0050 실거래의 바른 층 — 거래 번호(tx_id) → 층(floor_no). 신고된 층 칸에 호 번호 앞 숫자가 든 집합 거래 가운데 '
  '건축물대장과 맞대 분명한 것만 든다: 그 땅 최고층보다 높게 적혔고 · 앞 숫자가 같은 호가(꼬리 붙은 호까지) 전부 같은 지상 한 층이고 · '
  '그 가운데 전유면적이 같은 호가 있고 · 적힌 수의 끝 숫자를 뗀 수가 그 층이다. 애매하면 들지 않는다(적힌 층 그대로 보인다). '
  'reported_floor 는 신고 원문에 적힌 층(되짚기·점검용) — transaction 은 고치지 않는다. '
  '⚠️ 실거래나 건축물대장을 새로 넣으면 `python scripts/post_load.py` 로 갱신할 것(mv_sigungu_tx_stats 보다 먼저 굽는다). '
  '⛔ anon 에게 열지 않는다 — 화면은 list_parcel_transactions()·get_sigungu_tx_stats() 의 층으로만 본다.';

-- post_load 의 refresh concurrently 가 이 유일 색인을 요구한다.
create unique index if not exists idx_mtff_tx on mv_tx_floor_fix (tx_id);

analyze mv_tx_floor_fix;

-- ⛔ 새로 만든 객체는 저절로 열려 있을 수 있다(pg_default_acl) — 만든 자리에서 닫는다.
revoke all on mv_tx_floor_fix from public, anon, authenticated;

-- ② 실거래 목록 — 층만 바른 층으로(머리·comment 까지 정본과 글자 그대로).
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
  limit 100;
$$;

comment on function list_parcel_transactions(text) is
  'Stage A(결정 0012) 이 필지의 실거래 이력 — 신고된 거래의 목록이다(추정 없음). '
  '지번이 공개된 구간(202401 이후)만 나온다: 그 전은 지번이 100% 마스킹돼 필지에 붙지 않는다. '
  '최신순 100행 상한(한 필지 852건인 곳이 실재한다). 없는 pnu 는 빈 결과(에러가 아니다). '
  'security definer — transaction 이 anon 에게 닫혀 있어 소유자 권한으로 대신 읽는다. '
  '나가는 것은 층·계약시점·면적·금액·단가·거래유형·지분 여부뿐(상호명·개인정보 없음). '
  '2026-10-08a: is_share = 지분 거래(건물 일부 몫) — 목록에서 지우지 않고 그대로 낸다(단가 계산에서만 뺀다). '
  '2026-12-31b: 층 칸에 호 번호 앞 숫자가 든 분명한 거래는 건축물대장과 맞댄 바른 층으로 낸다(mv_tx_floor_fix · 근거 = 결정 0050) — 나머지 거래의 층과 다른 칸은 신고된 그대로';

-- ⛔ public 원본은 닫는다 — 화면은 api 쌍둥이로만 들어온다(2026-09-01b).
revoke all on function list_parcel_transactions(text) from public, anon, authenticated;

-- ③ 구 × 층대 단가 — 층대를 바른 층으로. 물질화뷰는 정의를 못 고친다 → 떨어뜨리고 다시 굽는다.
drop materialized view if exists mv_sigungu_tx_stats;

create materialized view mv_sigungu_tx_stats as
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

-- 뷰와 함께 사라진 유일 색인을 다시 만든다 — 없으면 post_load 의 refresh concurrently 가 멈춘다.
create unique index if not exists idx_msts_key on mv_sigungu_tx_stats (sigungu_code, floor_band);

analyze mv_sigungu_tx_stats;

-- ⛔ 다시 만든 뷰는 다시 열려 있을 수 있다(pg_default_acl) — 만든 자리에서 다시 닫는다.
revoke all on mv_sigungu_tx_stats from public, anon, authenticated;

commit;
