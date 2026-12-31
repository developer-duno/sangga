-- =====================================================================
-- 실거래의 바른 층 — 면적으로 가리는 갈래와 손 목록을 더한다 (2026-12-31c · 결정 0050)
-- =====================================================================
-- 왜
-- --
-- 앞 판(2026-12-31b)은 적힌 층이 그 땅의 최고층보다 **높을 때만** 본다. 최고층 안에 들어오는 거래(「21층」 으로 적힌
-- 1층 2151호 · 「1층」 으로 적힌 지하 108호)는 이름만으로 못 가려 그대로 두었다. 그 가운데 거래 면적이 건축물대장과
-- 국세청 기준시가 둘 다에서 한 층만 가리키는 것을 더한다(사장님 결정 2026-12-31 — 애매한 채 두지 말고 가려라).
-- 새로 드는 거래 = 140건(면적 125 · 손 목록 15) · 앞 판의 466건은 그대로 — 2026-12-31 운영에서 읽기로 잰 수다.
-- 근거가 지하 글자 호(「B108」·「비101」·「티-엘125」 꼴)뿐인 5건은 뺐다.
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
-- ①·② 굽기는 읽는 표에 ACCESS SHARE(SELECT 와 같은 잠금)만 잡는다 → 화면은 그동안 옛 판 둘을 그대로 읽는다.
-- 이름 바꾸기는 ACCESS EXCLUSIVE 다(ALTER TABLE 문서: 따로 적지 않은 꼴은 전부 그 잠금 · 물질화뷰는 그 문서를 따른다).
-- 떨어뜨리기도 ACCESS EXCLUSIVE 로 본다(문서는 DROP TABLE 만 이름을 적었다). 둘 다 commit 까지 쥔다 → 요약표 **둘 다** 옆 이름으로
-- 굽고 색인·권한까지 마친 뒤, 막는 일은 맨 끝의 떨어뜨리기 둘과 이름 바꾸기 넷(③)에만 둔다.
-- 앞 판 굽기는 운영에서 47초(파일 전체)였다. 새 갈래는 처음 식이 5분을 넘겨 끊겼고(땅마다 색인으로 호를 들락거림),
-- 표를 한 번씩만 훑게 고친 지금 꼴은 ① 의 식 전체가 68.6초다(2026-12-31 운영에서 읽기로 잼 · 지하 이름 조건을 더하기 전 식 —
-- 그 조건을 더한 뒤에는 면적·손 목록 갈래만 재어 14.1초).
-- statement_timeout 300초는 **문장마다** 따로 걸린다.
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
--   SET ×2 · BEGIN · (SELECT n · COMMENT · CREATE INDEX · ANALYZE · REVOKE) ×2 — 첫 n = 바른 층 줄 수 ·
--   DROP MATERIALIZED VIEW ×2 · (ALTER MATERIALIZED VIEW · ALTER INDEX) ×2 · COMMIT
--   확인: select rule, count(*) from mv_tx_floor_fix group by 1 /* lead 466 · area 125 · manual 15 안팎 */
--
-- 되돌리기 — **새 마이그레이션 파일**로(적용한 뒤에는 이 파일이 원장이라 고치지 않는다)
-- -----------------------------------------------------------------------------------------------------------------------
--   이 파일의 `set lock_timeout` 부터 끝까지를 그대로 베끼고(시간 제한 둘 · 굽기 먼저 → 이름 바꾸기 차례가 함께 온다) 두 곳만 바꾼다.
--   (1) ① 의 본문(「as」 다음 줄부터 쌍반점까지) → 앞 판 본문 = 2026-12-31b_tx_floor_fix.sql 70-119행 그대로.
--   (2) ① 의 comment 문장 → 앞 판 comment = 2026-12-31b_tx_floor_fix.sql 121-127행 그대로(요약표 이름만 _next 로).
--   ⛔ 창고만 되돌리지 않는다 — 앞 판에는 rule 칸이 없어 새 post_load.py 의 건수 조회가 깨진다. 이 PR 의 되돌림(정본 ·
--      post_load.py)과 **함께** 한다. 화면은 설명 글 한 문장만 바뀌었다(단가 흐름 카드).
--   ⓘ 행 번호와 위 두 줄은 tests/test_tx_floor_fix_migration.py 가 실제로 꺼내 돌려 본다.

set lock_timeout = '2s';
set statement_timeout = '300s';

-- ⛔ 여기부터 commit 까지가 **한 덩어리**다(위 머리말 참조).
begin;

-- ① 바른 층의 새 판을 옆 이름으로 굽는다(이 동안 화면은 옛 판을 그대로 읽는다). 본문은 정본과 글자 그대로.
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

comment on materialized view mv_tx_floor_fix_next is
  '결정 0050 실거래의 바른 층 — 거래 번호(tx_id) → 층(floor_no). 신고된 층 칸에 층이 아니라 호 번호의 숫자가 든 집합 거래 가운데 '
  '분명한 것만 든다. rule = 어느 갈래로 들었나: '
  'lead = 그 땅 최고층보다 높게 적혔고 앞 숫자가 같은 호가 전부 같은 지상 한 층(전유면적 같은 호 있음 · 끝 숫자를 뗀 수가 그 층) · '
  'area = 거래 면적과 같은 호가 건축물대장과 국세청 기준시가 둘 다에서 같은 한 층에만 있고, 적힌 층이 그 호 이름의 번호에서 온 것이 보임'
  '(지상 한 층 차이는 뺀다) · manual = 사람이 문서로 하나씩 확인한 거래. 애매하면 들지 않는다(적힌 층 그대로 보인다). '
  'reported_floor 는 신고 원문에 적힌 층(되짚기·점검용) — transaction 은 고치지 않는다. '
  '⚠️ 실거래·건축물대장·기준시가를 새로 넣으면 `python scripts/post_load.py` 로 갱신할 것(mv_sigungu_tx_stats 보다 먼저 굽는다). '
  '⛔ anon 에게 열지 않는다 — 화면은 list_parcel_transactions()·get_sigungu_tx_stats() 의 층으로만 본다.';

-- post_load 의 refresh concurrently 가 유일 색인을 요구한다(이름은 ③ 에서 제 이름으로).
create unique index idx_mtff_tx_next on mv_tx_floor_fix_next (tx_id);

analyze mv_tx_floor_fix_next;

-- ⛔ 새로 만든 객체는 저절로 열려 있을 수 있다(pg_default_acl) — 만든 자리에서 닫는다.
revoke all on mv_tx_floor_fix_next from public, anon, authenticated;

-- ② 구 × 층대 단가 — 정의는 정본 그대로, 읽는 바른 층만 ① 의 새 판이다(③ 에서 이름이 바뀌면 정의도 그 이름을 따라간다).
create materialized view mv_sigungu_tx_stats_next as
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
left join mv_tx_floor_fix_next fx on fx.tx_id = t.tx_id
where t.tx_type = '집합'
  and t.unit_price is not null
  and not t.is_share
  and price_use_group_nm(t.main_use) = 'shop'
  and t.contract_ym >= w.from_ym
group by t.sigungu_code, 2;

comment on materialized view mv_sigungu_tx_stats_next is
  'Stage A(결정 0012) 구×층대 실거래 단가 분포 — 집합(구분소유) 거래만, 갱신 시점 기준 24개월. '
  '2026-10-08a: 지분 거래(is_share)는 뺀다 — 건물 일부 몫이라 ㎡당 단가가 낮게 나온다. '
  '2026-10-18a: 상가(근생·판매) 거래만 — 결정 0040 D3(price_use_group_nm(main_use) = shop · 업무·숙박·기타는 안 센다). '
  '2026-12-31b: 층대는 바른 층(mv_tx_floor_fix · 결정 0050) 기준 — 층 칸에 호 번호 앞 숫자가 든 분명한 거래만 옮겨 센다. '
  'window_from 은 그 창의 시작 달을 굳혀 둔 것이다(화면이 "최근 24개월"만 적으면 갱신을 미룬 날 '
  '그 문구가 조용히 거짓말이 된다). n 은 단가를 낼 수 있었던 행 수 = 중앙값의 실제 근거 수다. '
  '⚠️ 자료를 새로 넣으면 `python scripts/post_load.py` 로 갱신할 것. '
  '⛔ anon 에게 열지 않는다 — 화면은 get_sigungu_tx_stats() 로만 읽는다.';

-- `concurrently` 갱신의 전제 조건(없으면 갱신 중 이 표를 읽는 화면이 통째로 잠긴다).
create unique index idx_msts_key_next on mv_sigungu_tx_stats_next (sigungu_code, floor_band);

analyze mv_sigungu_tx_stats_next;

-- ⛔ 다시 만든 뷰는 다시 열려 있을 수 있다(pg_default_acl) — 만든 자리에서 다시 닫는다.
revoke all on mv_sigungu_tx_stats_next from public, anon, authenticated;

-- ③ 갈아 끼운다 — 화면이 막히는 것은 여기서부터 commit 까지뿐이다(굽는 일이 없다). 구 단가가 바른 층에 기대고 있어 먼저 떨어뜨린다.
drop materialized view if exists mv_sigungu_tx_stats;
drop materialized view if exists mv_tx_floor_fix;
alter materialized view mv_tx_floor_fix_next rename to mv_tx_floor_fix;
alter index idx_mtff_tx_next rename to idx_mtff_tx;
alter materialized view mv_sigungu_tx_stats_next rename to mv_sigungu_tx_stats;
alter index idx_msts_key_next rename to idx_msts_key;

commit;
