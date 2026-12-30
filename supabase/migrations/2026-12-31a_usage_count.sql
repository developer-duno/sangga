-- =====================================================================
-- 2026-12-31a — 방문 세는 장치 (결정 0048 물결 2 · 표 셋 + 함수 다섯 + api 쌍둥이 둘 · 손님 화면에 새로 보이는 것 0)
-- =====================================================================
--
-- 왜
-- --
-- 결정 0048 은 「사람이 와서 쓰는가」를 숫자 넷으로 보기로 했는데, 지금은 셀 자리가 없다. 바깥 분석 도구를 붙이면 손님의
-- 기록이 밖으로 나가므로, 우리 창고에 **날짜별 합계만** 둔다. 사람을 가리키는 것(접속 주소·시각·건물 번호)은 받지 않는다.
-- 👤 결정: 깃허브에는 신호만 · 숫자는 닫음 · 날짜별 줄은 13주 뒤 주 합계로 합침 · 주 합계는 기한 없음.
--
-- 무엇이 생기나 (전부 새 객체 — 기존 표·함수는 한 글자도 안 바꾼다)
-- ------------------------------------------------------------------
--   ① 표 셋 — usage_count_daily(날짜별 합계) · usage_count_weekly(주 합계 · 기한 없음) · usage_count_gate(상한 통 셋).
--      셋 다 RLS 켬 + 권한 회수(공개키 0).
--   ② count_usage(닫힘) + api.count_usage(공개키 · 돌려주는 값 없음) — 화면이 부르는 세는 문.
--   ③ usage_week_start · rollup_usage_counts(닫힘) — 13주 지난 날 줄을 주 합계로. count_usage 가 통마다 그날 첫 호출 때
--      스스로 부른다(새 예약 0).
--   ④ get_usage_signal(닫힘) + api.get_usage_signal(공개키) — 지난주 신호 한 낱말. 매주 도는 의견함 워크플로가 읽는다.
--   ⑤ get_usage_stats(닫힘 · 쌍둥이 없음) — 자세한 숫자. 읽는 길은 본 폴더의 dbx.py 뿐이다.
--   공개 호출 허용 총계 39 → 41(post_load.py ANON_CALLABLE_ALLOWLIST).
-- ⛔ 표·함수·comment 는 정본(schema.sql)과 글자 그대로다 — tests/test_usage_count_migration.py 가 대조한다.
--
-- 버린 선택지
-- -----------
--   · 한 번 올 때마다 한 줄 — 시각과 차례가 남아 한 사람의 움직임을 엮을 수 있다.
--   · 숫자를 공개키에 여는 것 — 누구나 우리 방문 수를 읽는다(👤 닫음).
--   · 합치는 일을 예약으로 돌리는 것 — 지켜볼 예약이 하나 더 는다. 의견함 치우기처럼 들어온 김에 한다.
--
-- 잠금
-- ----
-- 새 표와 새 함수만 만들어 **기존 표를 잠그지 않는다**. 그래도 형제 관습대로 `lock_timeout` 은 **begin 앞**(세션 설정)에 둔다.
--
-- ⛔ 전부 아니면 전무 — `begin; … commit;`. `scripts/dbx.py -f` 는 자동커밋이라 중간에 끊기면 닫기 전의 표가 남는다.
--    `notify pgrst` 는 commit **뒤**.
--
-- 실행 순서 — 마이그(DB 먼저) → 머지 (Claude 가 dbx 로 · 사장님께 여쭌 뒤)
-- ----------------------------------------------------------------------
--   ① python scripts/dbx.py -f supabase/migrations/2026-12-31a_usage_count.sql
--   ② 머지(main) — 화면이 세기 시작한다. ①보다 먼저 합쳐도 화면은 멀쩡하지만(세기 실패를 삼킨다) 그동안은 안 세어진다.
--   ③ python scripts/post_load.py --check — 0 이어야 한다(허용 목록 41 · 정본↔라이브 함수 일치)
--   ⓘ ①과 머지 사이에 **본 폴더(main)** 에서 `--check` 를 돌리면 새 함수 둘이 허용 목록 밖이라 [사고]가 되는 것이 **정상**이다.
--
-- 적용 뒤 확인 (dbx)
-- ------------------
--   select has_table_privilege('anon', 'usage_count_daily', 'select'),
--          has_function_privilege('anon', 'get_usage_stats(integer)', 'execute');      -- f · f
--   select has_function_privilege('anon', 'api.get_usage_signal()', 'execute');        -- t
--   select api.get_usage_signal();                    -- 켠 주에는 suspect 가 정상이다(끝난 주가 아직 없다)
--
-- 되돌리기
-- --------
--   세기만 멈추기: revoke execute on function api.count_usage(text, text, text, text, text) from anon, authenticated;
--   (화면은 실패를 삼키므로 그대로 돈다. 표는 지우지 않는다 — 모은 숫자가 사라진다.)
-- =====================================================================

set statement_timeout = '60s';
set lock_timeout = '5s';

begin;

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

commit;

notify pgrst, 'reload schema';
