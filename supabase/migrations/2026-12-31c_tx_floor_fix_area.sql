-- =====================================================================
-- 실거래의 바른 층 — 면적으로 가리는 갈래와 손 목록을 더한다 (2026-12-31c · 결정 0050)
-- =====================================================================
-- 왜
-- --
-- 앞 판(2026-12-31b)은 적힌 층이 그 땅의 최고층보다 **높을 때만** 본다. 최고층 안에 들어오는 거래(「21층」 으로 적힌
-- 1층 2151호 · 「1층」 으로 적힌 지하 B108호)는 이름만으로 못 가려 그대로 두었다. 그 가운데 거래 면적이 건축물대장과
-- 국세청 기준시가 둘 다에서 한 층만 가리키는 것을 더한다(사장님 결정 2026-12-31 — 애매한 채 두지 말고 가려라).
-- 받아 둔 자료로 되짚은 수: 새로 드는 거래 145건(면적 130 · 손 목록 15) · 앞 판의 466건은 그대로.
--
-- 무엇이 바뀌나
-- ------------
--   ① mv_tx_floor_fix — 갈래 셋(칸 rule = lead · area · manual). lead 는 앞 판 본문 글자 그대로다.
--      조건은 정본(schema.sql) 「⓪ 실거래의 바른 층」 머리말. transaction 표는 고치지 않는다.
--      손 목록 줄은 정의 안에 있다 → 한 건을 빼려면 그 줄만 뺀 새 마이그레이션을 만든다.
--   ② mv_sigungu_tx_stats — 정의 글자 변경 0. 앞의 것에 기대고 있어 함께 다시 굽는다(층대 숫자만 옮겨 간다).
--   안 바꾸는 것: list_parcel_transactions(거래 번호와 층 칸만 읽는다 · 문자열 본문 sql 함수라 이름으로 다시 찾는다) ·
--   api 쌍둥이 · get_data_freshness. 새 함수 0 · 새 grant 0.
--
-- 잠금과 걸리는 시간 (PostgreSQL 공식 문서 explicit-locking · sql-altertable — 2026-12-31 확인)
-- ------------------
-- ① 굽기는 읽는 표에 ACCESS SHARE(SELECT 와 같은 잠금)만 잡는다 → 화면은 그동안 옛 판을 그대로 읽는다.
-- 이름 바꾸기는 ACCESS EXCLUSIVE 다(ALTER TABLE 문서: 따로 적지 않은 꼴은 전부 그 잠금 · 물질화뷰는 그 문서를 따른다).
-- 떨어뜨리기도 ACCESS EXCLUSIVE 로 본다(문서는 DROP TABLE 만 이름을 적었다). 둘 다 commit 까지 쥔다 → 오래 걸리는 굽기를
-- 맨 앞에 두고 나머지(약 600줄 색인 · 구 단가 굽기)를 뒤에 붙여 막는 시간을 줄인다.
-- 앞 판 굽기는 운영에서 47초(파일 전체)였다. 새 갈래의 운영 시간은 못 쟀다 → statement_timeout 300초.
-- `lock_timeout` 은 **begin 앞**(세션 설정)에 둔다 — 2초 넘게 못 잡으면 통째로 되돌아가 아무것도 안 바뀐다(다시 돌리면 된다).
--
-- ⛔ 전부 아니면 전무 — `begin; … commit;`
-- `scripts/dbx.py -f` 는 자동커밋이라 묶지 않으면 중간에 끊겼을 때 요약표 둘이 사라진 채 남는다(목록 함수까지 죽는다).
-- ⓘ 한 번 더 돌려도 같은 결과다(새 판을 다시 굽고 갈아 끼운다).
--
-- 운영 순서 (사장님 허락 뒤 · 본 폴더에서)
-- ----------------------------------------
--   python scripts/dbx.py -f supabase/migrations/2026-12-31c_tx_floor_fix_area.sql → PR 합치기 →
--   python scripts/post_load.py → python scripts/post_load.py --check
--
-- 적용한 사람이 보게 되는 것
-- --------------------------
--   SET ×2 · BEGIN · SELECT n(바른 층 줄 수) · DROP MATERIALIZED VIEW ×2 · ALTER MATERIALIZED VIEW · COMMENT ·
--   CREATE INDEX · ANALYZE · REVOKE · SELECT n · COMMENT · CREATE INDEX · ANALYZE · REVOKE · COMMIT
--   확인: select rule, count(*) from mv_tx_floor_fix group by 1 /* lead 466 · area 130 · manual 15 안팎 */
--
-- 되돌리기 — **새 마이그레이션 파일**로(적용한 뒤에는 이 파일이 원장이라 고치지 않는다) + 정본·post_load.py 되돌림(PR revert)
-- -----------------------------------------------------------------------------------------------------------------------
--   ⓘ **글자 그대로 옮겨 올 곳**만 적는다 — 행 번호는 tests/test_tx_floor_fix_migration.py 가 실제로 꺼내 돌려 본다.
--   ⓘ 화면 코드는 바뀐 것이 없어 창고만 되돌리면 된다.
--
--   set lock_timeout = '2s';
--   begin;
--   -- (1) 기대는 것부터 지운다:
--   --     drop materialized view if exists mv_sigungu_tx_stats;
--   --     drop materialized view if exists mv_tx_floor_fix;
--   -- (2) 앞 판 요약표 = 2026-12-31b_tx_floor_fix.sql 69-135행(create · comment · 색인 · analyze · revoke) 그대로.
--   -- (3) 구 단가 = 2026-12-31b_tx_floor_fix.sql 191-237행 그대로.
--   commit;

set lock_timeout = '2s';
set statement_timeout = '300s';

-- ⛔ 여기부터 commit 까지가 **한 덩어리**다(위 머리말 참조).
begin;

-- ① 새 판을 옆 이름으로 굽는다(오래 걸리는 일을 먼저 — 이 동안 화면은 옛 판을 그대로 읽는다). 본문은 정본과 글자 그대로.
create materialized view mv_tx_floor_fix_next as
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
ak as materialized (select distinct pnu, a from at),
uk as materialized (                           -- 조건 7 · 그 면적 호가 대장에서 한 층(l)에만
  select k.pnu, k.a, min(u.floor_no) as l
  from ak k join unit u on u.pnu = k.pnu and abs(u.excl_area_m2 - k.a) <= 0.01
  group by k.pnu, k.a
  having count(*) = count(u.floor_no)          -- 층이 빈 호가 섞이면 탈락
    and min(u.floor_no) = max(u.floor_no) and min(u.floor_no) <> 99
),
nk as materialized (                           -- 조건 8 · 국세청 기준시가도 그 면적이 같은 층에만
  select k.pnu, k.a, k.l
  from uk k join nts_base_price n on n.pnu = k.pnu and abs(n.area_m2 - k.a) <= 0.01
  group by k.pnu, k.a, k.l
  having count(*) = count(n.floor_no)
    and min(n.floor_no) = k.l and max(n.floor_no) = k.l
),
area_fix as materialized (
  select t.tx_id, t.f, k.l
  from at t join nk k on k.pnu = t.pnu and k.a = t.a
  where t.f <> k.l
    and not (t.f >= 1 and k.l >= 1 and abs(t.f - k.l) = 1)          -- 조건 9 · 지상 한 층 차이는 안 바꾼다
    and exists (                               -- 조건 10 · 적힌 층이 그 호 이름의 번호에서 온 것임이 보인다
      select 1 from unit u
      where u.pnu = t.pnu and abs(u.excl_area_m2 - t.a) <= 0.01
        and (regexp_match(regexp_replace(u.ho, '\s+|호\s*$', '', 'g'), '([0-9]{1,3})[0-9][0-9A-Za-z]$'))[1]::int = t.f)
    and exists (                               -- 조건 11 · 층별개요에 있는 층
      select 1 from building_floor x where x.pnu = t.pnu and x.floor_no = k.l)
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
    -- 마포월드컵제이스카이
    ('34e4b06a78205546cb05-0', 1, 47.97, -1, '법원 경매 2025타경51252 물건 표시(제지1층 제103호·제105호)', date '2026-12-31'),
    ('943dce89a121eaff17af-0', 1, 69.12, -1, '법원 경매 2025타경51252 물건 표시(제지1층 제103호·제105호)', date '2026-12-31')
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

-- ② 구 단가 요약표가 옛 판에 기대고 있어 먼저 떨어뜨린다(④ 에서 정본 그대로 다시 굽는다).
drop materialized view if exists mv_sigungu_tx_stats;

-- ③ 옛 판을 지우고 새 판에 제 이름을 준다.
drop materialized view if exists mv_tx_floor_fix;
alter materialized view mv_tx_floor_fix_next rename to mv_tx_floor_fix;

comment on materialized view mv_tx_floor_fix is
  '결정 0050 실거래의 바른 층 — 거래 번호(tx_id) → 층(floor_no). 신고된 층 칸에 층이 아니라 호 번호의 숫자가 든 집합 거래 가운데 '
  '분명한 것만 든다. rule = 어느 갈래로 들었나: '
  'lead = 그 땅 최고층보다 높게 적혔고 앞 숫자가 같은 호가 전부 같은 지상 한 층(전유면적 같은 호 있음 · 끝 숫자를 뗀 수가 그 층) · '
  'area = 거래 면적과 같은 호가 건축물대장과 국세청 기준시가 둘 다에서 같은 한 층에만 있고, 적힌 층이 그 호 이름의 번호에서 온 것이 보임'
  '(지상 한 층 차이는 뺀다) · manual = 사람이 문서로 하나씩 확인한 거래. 애매하면 들지 않는다(적힌 층 그대로 보인다). '
  'reported_floor 는 신고 원문에 적힌 층(되짚기·점검용) — transaction 은 고치지 않는다. '
  '⚠️ 실거래·건축물대장·기준시가를 새로 넣으면 `python scripts/post_load.py` 로 갱신할 것(mv_sigungu_tx_stats 보다 먼저 굽는다). '
  '⛔ anon 에게 열지 않는다 — 화면은 list_parcel_transactions()·get_sigungu_tx_stats() 의 층으로만 본다.';

-- post_load 의 refresh concurrently 가 이 유일 색인을 요구한다(옛 색인은 옛 판과 함께 사라져 이름이 비어 있다).
create unique index if not exists idx_mtff_tx on mv_tx_floor_fix (tx_id);

analyze mv_tx_floor_fix;

-- ⛔ 새로 만든 객체는 저절로 열려 있을 수 있다(pg_default_acl) — 만든 자리에서 닫는다.
revoke all on mv_tx_floor_fix from public, anon, authenticated;

-- ④ 구 × 층대 단가 — 정의는 한 글자도 안 바꾼다. 새 판의 층으로 다시 셀 뿐이다.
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

-- `concurrently` 갱신의 전제 조건(없으면 갱신 중 이 표를 읽는 화면이 통째로 잠긴다).
create unique index if not exists idx_msts_key on mv_sigungu_tx_stats (sigungu_code, floor_band);

analyze mv_sigungu_tx_stats;

-- ⛔ 다시 만든 뷰는 다시 열려 있을 수 있다(pg_default_acl) — 만든 자리에서 다시 닫는다.
revoke all on mv_sigungu_tx_stats from public, anon, authenticated;

commit;
