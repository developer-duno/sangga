-- =====================================================================
-- 이 땅의 거래 목록 상한 100 → 1,000건 (2027-01-02b)
-- =====================================================================
-- 왜
-- --
-- 2024년부터의 거래를 서버가 땅마다 최근 백 건에서 끊는다. 넘는 땅이 26곳, 가장 많은 땅이 904건이다(2027-01-02 운영에서
-- 읽기로 잼). 그 땅들은 화면에 「최근 100건까지」라고 적히고 나머지 거래가 안 보였다. 천 건으로 올리면 지금은 전부 보인다.
-- 더 올리지 않는 까닭 — 화면 통로(PostgREST)가 한 번에 천 줄까지만 내준다(실측). 그보다 크게 적으면 통로가 말없이 끊는다.
--
-- 무엇이 바뀌나 (함수 하나의 숫자 하나)
-- --------------------------------------
--   public.list_parcel_transactions(text) 끝의 상한 숫자와, 그 숫자를 적은 comment 한 줄. 고르는 조건 · 차례 · 내는 칸 ·
--   머리(language · stable · security definer · search_path) · 닫힘(revoke)은 정본 글자 그대로다.
--   api 쌍둥이는 이 함수를 그대로 부르기만 하고 제 상한이 없어 안 건드린다. 표 · 색인도 그대로다.
--
-- 앞의 것
-- -------
-- 2026-12-31b(바른 층 · 결정 0050)가 이 함수를 마지막으로 다시 만들었다.
--
-- 잠금
-- ----
-- 함수만 다시 만든다 — 표에 화면을 막는 잠금이 없다. 형제 관습대로 `lock_timeout` 은 **begin 앞**(세션 설정)에 둔다.
--
-- ⛔ 전부 아니면 전무 — `begin; … commit;`
-- `scripts/dbx.py -f` 는 자동커밋이라 묶지 않으면 함수만 바뀌고 닫는 줄이 빠진 채 남을 수 있다. `notify pgrst` 는 commit **뒤**.
--
-- 운영 순서 (사장님 허락 뒤 · 본 폴더에서)
-- ----------------------------------------
--   python scripts/dbx.py -f supabase/migrations/2027-01-02b_tx_cap_1000.sql → 바로 PR 합치기 → python scripts/post_load.py --check
--   ⚠️ 창고와 화면의 상한 숫자가 다른 동안 거래가 백 건을 넘는 땅의 글이 틀린다. 창고가 먼저면 거래는 다 보이는데 옛 화면이
--      「최근 100건까지」라 적고, 화면이 먼저면 백 건에서 끊긴 것을 말하지 않는다(끊긴 줄을 모르게 되는 쪽이 더 나쁘다).
--      그래서 창고가 먼저고, 이어서 바로 합친다.
--
-- 적용 뒤 확인 (dbx — 읽기만)
-- ---------------------------
--   ① 백 건을 넘는 땅이 전부 나오나(두 수가 같아야 한다 — 1,000 을 넘는 땅이 없을 때):
--     select t.pnu, count(*) as in_table, (select count(*) from api.list_parcel_transactions(t.pnu::text)) as shown
--       from transaction t where t.contract_ym >= '202401' and t.pnu is not null group by t.pnu having count(*) > 100
--      order by 2 desc;
--   ② python scripts/post_load.py --check — 공개 롤 허용 목록과 정본 함수 드리프트.
--
-- 되돌리기 — **새 마이그레이션 파일**로(적용한 뒤에는 이 파일이 원장이라 고치지 않는다)
-- ------------------------------------------------------------------------------------
--   2026-12-31b 의 list_parcel_transactions 정의·comment·revoke 를 그대로 담아 set lock_timeout → begin → … → commit → notify.
--   정본(supabase/schema.sql)과 화면(`TX_LIST_CAP`) 되돌림과 함께.

set lock_timeout = '2s';
set statement_timeout = '60s';

begin;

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

revoke all on function list_parcel_transactions(text) from public, anon, authenticated;

commit;

-- 서명은 그대로지만 형제 관습대로 PostgREST 에 알린다(commit 뒤라야 보인다).
notify pgrst, 'reload schema';
