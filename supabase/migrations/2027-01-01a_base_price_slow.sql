-- =====================================================================
-- 기준시가 — 호가 많은 필지에서 안 나오던 고장 (2027-01-01a)
-- =====================================================================
-- 왜
-- --
-- 호가 많은 땅에서 api.list_base_prices 가 500 으로 끝나 화면에서 국세청 기준시가가 통째로 안 보였다(양재동 215
-- 하이브랜드 = 1165010200102150000 등). 창고 안에서 재면 19~25초인데 손님 롤(anon)의 제한은 3초다. 보통 땅은 0.004초.
-- 느린 곳은 함수의 첫 문장, 「이 필지의 가장 최근 고시일」이다. 최댓값 하나만 달라는 물음이라 계획기가
-- idx_nts_notice(고시일 하나짜리 색인)를 뒤에서부터 읽다가 이 필지의 줄을 처음 만나면 멈추는 길을 고른다. 이 필지의
-- 줄이 많을수록 「금방 만난다」고 어림하는데, 지금은 전국이 같은 고시일(2026-01-01)이라 1,966,774줄을 버린다.
-- 서비스 지역에서 상가 호가 150 이상인 땅 551곳 가운데 32곳이 그 길을 고른다(2027-01-01 운영에서 읽기로 잼).
--
-- 무엇이 바뀌나 (함수 하나의 식 둘)
-- ----------------------------------
--   public.list_base_prices(text) 의 두 문장이 고시일 칸 대신 「고시일에 0 을 더한 식」을 쓴다. 날짜에 0 을 더해도
--   같은 날짜라 답은 같고, 식에는 색인이 없으니 idx_nts_notice 를 못 쓰고 idx_nts_pnu 로 간다.
--   ① 첫 문장의 최댓값 — 위 고장의 자리다. 같은 날 운영에서 ① 만 바꿔 잰 값: 큰 땅 8곳이 두 문장 합 2~15ms.
--   ② 둘째 문장의 「그 고시일만」 — 지금은 멀쩡하지만, 해마다 새 고시일을 통째로 넣은 직후 통계가 낡으면 그 날짜가
--      거의 없다고 어림해 idx_nts_notice 로 새 해 전체를 읽는다(80만 줄 시험 창고에서 2~5ms → 190~250ms). 미리 막는다.
--   머리(language · stable · security definer · search_path) · comment · 닫힘(revoke)은 정본 글자 그대로다.
--   api 쌍둥이 · 표 · 색인은 안 건드린다. idx_nts_notice 를 지워서 풀지 않는다 — 재적재의 지우기와
--   get_data_freshness 의 「전국에서 가장 최근 고시일」이 그 색인을 쓴다.
--
-- 앞의 것
-- -------
-- 2026-08-27a(표와 이 함수). 그 뒤로 이 함수를 다시 만든 마이그레이션은 없다.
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
--   python scripts/dbx.py -f supabase/migrations/2027-01-01a_base_price_slow.sql → PR 합치기 → python scripts/post_load.py --check
--   ⓘ 다른 마이그레이션과 앞뒤가 없다. 화면 코드도 안 바뀐다 — 넣는 순간 큰 상가의 기준시가가 나온다.
--
-- 적용 뒤 확인 (dbx — 읽기만)
-- ---------------------------
--   ① 큰 땅이 바로 나오나(적용 전에는 19~25초 · 줄 수 0 이면 고장):
--     select count(*) as floors, sum(ho_cnt) as hos, max(notice_date) from api.list_base_prices('1165010200102150000');
--   ② 계획에 idx_nts_notice 가 없나:
--     explain select max(n.notice_date + (0)) from nts_base_price n
--      where n.pnu = '1165010200102150000'::char(19) and n.kind = '상가';
--   ③ 화면 길(REST · 공개키)로도 200 인가 — 라이브에서 그 건물을 열어 기준시가가 보이는지 본다.
--
-- 되돌리기 — **새 마이그레이션 파일**로(적용한 뒤에는 이 파일이 원장이라 고치지 않는다)
-- ------------------------------------------------------------------------------------
--   2026-08-27a 의 list_base_prices 정의·comment·revoke 를 그대로 담아 set lock_timeout → begin → … → commit → notify.
--   정본(supabase/schema.sql) 되돌림과 함께. 되돌리면 큰 상가의 기준시가가 다시 안 나온다.

set lock_timeout = '2s';
set statement_timeout = '60s';

begin;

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

revoke all on function list_base_prices(text) from public, anon, authenticated;

commit;

-- 서명은 그대로지만 형제 관습대로 PostgREST 에 알린다(commit 뒤라야 보인다).
notify pgrst, 'reload schema';
