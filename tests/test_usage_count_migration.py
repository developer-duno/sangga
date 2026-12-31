# -*- coding: utf-8 -*-
"""마이그레이션 *_usage_count.sql(방문 세는 장치 — 결정 0048 물결 2)의 불변식.

두 겹으로 본다.

  ① 글자 가드(언제나 돈다 · CI 포함)
     · 정본(schema.sql) ↔ 마이그 **글자 대조**: 표 셋 · RLS·회수 · 함수 일곱(머리까지) · comment
     · 공개키에 여는 문은 api.count_usage · api.get_usage_signal 둘뿐 · 숫자·합치기 함수에 api 쌍둥이 0
     · 주 합계 표를 지우는 코드 0 · 91일은 본문 상수 · 화면 카드 열쇠 = 허용 값 · 허용 총계 41
     · 덩어리: lock_timeout 이 begin 앞 · begin/commit 하나 · notify 는 commit 뒤 · 새 객체만
  ② 실행 가드(로컬 PostgreSQL 이 있을 때만 · ⛔ CI 는 건너뛴다)
     ⛔ 이 마이그나 schema.sql 의 세는 장치 함수를 고치면 서브 컴퓨터에서 이 파일을 `--pg` 로 돌린다 — CI 는 ①(글자 가드)만
       보므로, 두 파일을 똑같이 틀리게 고치면 CI 는 초록이다.
     마이그를 **통째로** 돌린 뒤 세기·상한·합치기·신호·권한을 실제로 부른다.
     ⓘ 시각은 밖에서 넣는다 — 함수들의 search_path 앞에 가짜 now() 가 든 스키마를 끼워(본문은 그대로) 원하는 순간을
       '지금'으로 만든다. 실제로 흐른 시간에 기대는 단언은 0 이다.

ⓘ 도우미는 이 파일 안에서만 쓴다(시험 파일끼리 import 하지 않는 레포 관습).
"""

import datetime
import glob
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOUND = sorted(glob.glob(os.path.join(ROOT, "supabase", "migrations", "*_usage_count.sql")))
SCHEMA = os.path.join(ROOT, "supabase", "schema.sql")

if os.path.join(ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))

import post_load  # noqa: E402

TABLES = ("usage_count_daily", "usage_count_weekly", "usage_count_gate")
COUNT_SIG = "(text, text, text, text, text)"
CLOSED = (("usage_week_start", "(date)"), ("rollup_usage_counts", "()"), ("count_usage", COUNT_SIG),
          ("get_usage_signal", "()"), ("get_usage_stats", "(integer)"))
OPENED = (("api.count_usage", COUNT_SIG), ("api.get_usage_signal", "()"))
SIGNALS = {"counting", "no_human", "suspect"}


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read().replace("\r\n", "\n")


@pytest.fixture(scope="module")
def mig():
    assert len(FOUND) == 1, "*_usage_count.sql 마이그가 정확히 하나여야 합니다: {}".format(FOUND)
    return read(FOUND[0])


@pytest.fixture(scope="module")
def schema():
    return read(SCHEMA)


def statements(sql):
    """줄 전체 주석을 걷은 실제 문장만(주석으로 죽인 문장을 '있다'로 보지 않게)."""
    return "\n".join(ln for ln in sql.splitlines() if not ln.lstrip().startswith("--"))


def fn_block(sql, name):
    m = re.search(r"(?ms)^create or replace function " + re.escape(name) + r"\s*\(.*?\$\$;", sql)
    assert m, "{} 의 정의를 못 찾았습니다".format(name)
    return m.group(0)


def comment_block(sql, kind, name):
    m = re.search(r"(?ms)^comment on " + kind + " " + re.escape(name) + r"\b.*?';$", sql)
    assert m, "{} 의 comment 를 못 찾았습니다".format(name)
    return m.group(0)


def table_block(sql, name):
    m = re.search(r"(?ms)^create table if not exists " + name + r" \(.*?^\);", sql)
    assert m, "{} 표를 못 찾았습니다".format(name)
    return m.group(0)


def granted_functions(sql):
    return re.findall(r"(?im)^grant execute on function ([\w.]+)\s*\(", statements(sql))


def created_functions(sql):
    return re.findall(r"(?im)^create or replace function ([\w.]+)\s*\(", statements(sql))


# ── ① 글자 가드 ─────────────────────────────────────────────────────────────


class TestMirrorsTheSchema:
    @pytest.mark.parametrize("name", TABLES)
    def test_tables(self, mig, schema, name):
        assert table_block(mig, name) == table_block(schema, name)
        assert comment_block(mig, "table", name) == comment_block(schema, "table", name)

    @pytest.mark.parametrize("name", [n for n, _ in CLOSED + OPENED])
    def test_functions(self, mig, schema, name):
        assert fn_block(mig, name) == fn_block(schema, name)

    @pytest.mark.parametrize("name", [n for n, _ in CLOSED])
    def test_comments(self, mig, schema, name):
        assert comment_block(mig, "function", name) == comment_block(schema, "function", name)

    def test_the_mirror_sees_a_head_only_change(self, mig, schema):
        """양성 대조 — 머리 한 줄만 달라도 걸린다."""
        good = fn_block(schema, "count_usage")
        bad = schema.replace(good, good.replace("set search_path = public\n", "", 1), 1)
        assert fn_block(mig, "count_usage") != fn_block(bad, "count_usage")


class TestDoors:
    def test_only_two_doors_are_open(self, mig, schema):
        want = [n for n, _ in OPENED]
        assert granted_functions(mig) == want
        assert [g for g in granted_functions(schema) if "usage" in g] == want

    def test_no_api_twin_for_the_closed_ones(self, mig, schema):
        for sql in (mig, schema):
            made = [f for f in created_functions(sql) if f.startswith("api.") and "usage" in f]
            assert made == [n for n, _ in OPENED]

    @pytest.mark.parametrize("name,sig", CLOSED + OPENED)
    def test_every_function_is_revoked(self, mig, schema, name, sig):
        for sql in (mig, schema):
            assert "revoke all on function {}{} from public, anon, authenticated;".format(name, sig) in statements(sql)

    @pytest.mark.parametrize("name", TABLES)
    def test_tables_are_closed(self, mig, schema, name):
        for sql in (mig, schema):
            code = statements(sql)
            assert re.search(r"(?m)^alter table {}\s+enable row level security;".format(name), code)
            assert re.search(r"(?m)^revoke all on {}\s+from public, anon, authenticated;".format(name), code)

    def test_the_twin_returns_nothing(self, mig):
        head = fn_block(mig, "api.count_usage").split("$$")[0]
        assert "\nreturns void\n" in head and "boolean" not in head

    def test_post_load_allowlist(self):
        for name, _ in OPENED:
            assert name in post_load.ANON_CALLABLE_ALLOWLIST
        for name, _ in CLOSED:
            assert name not in post_load.ANON_CALLABLE_ALLOWLIST
            assert name == "count_usage" or name == "get_usage_signal" \
                or "api." + name not in post_load.ANON_CALLABLE_ALLOWLIST
        for name in TABLES:
            assert name not in post_load.ANON_READABLE_ALLOWLIST
        assert len(post_load.ANON_READABLE_ALLOWLIST) + len(post_load.ANON_CALLABLE_ALLOWLIST) == 42


class TestPromises:
    def test_weekly_totals_are_never_deleted(self, schema):
        """👤 주 합계는 기한 없음 — 지우는 문장이 정본·스크립트 어디에도 없다."""
        pat = r"(?i)\b(?:delete\s+from|truncate(?:\s+table)?|drop\s+table(?:\s+if\s+exists)?)\s+(?:public\.)?{}\b"
        weekly = re.compile(pat.format("usage_count_weekly"))
        assert re.search(pat.format("usage_count_daily"), schema), "양성 대조 — 날 줄을 옮기는 delete 는 잡혀야 한다"
        texts = [schema] + [read(p) for p in glob.glob(os.path.join(ROOT, "scripts", "**", "*.py"), recursive=True)]
        assert len(texts) > 20
        assert not [t[:60] for t in texts if weekly.search(t)]

    def test_the_cut_is_a_constant_in_the_body(self, mig):
        block = fn_block(mig, "rollup_usage_counts")
        assert "function rollup_usage_counts()\n" in block and "::date) - 91;" in block

    def test_card_keys_match_the_screen(self, mig):
        """화면의 카드 열쇠 = 서버가 받는 card_open 세부 — 어긋난 카드는 조용히 안 세어진다."""
        src = read(os.path.join(ROOT, "src", "lib", "sectionCards.ts"))
        keys = []
        for const in ("SECTION_PLAN", "ENTRY_SECTION_PLAN"):
            m = re.search(r"(?ms)^export const " + const + r" = \{\n(.*?)^\} as const", src)
            assert m, const
            keys += re.findall(r"(?m)^  (\w+): \{", m.group(1))
        body = fn_block(mig, "count_usage")
        allowed = re.search(r"(?s)when 'card_open'\s+then p_detail in \((.*?)\)", body).group(1)
        assert sorted(re.findall(r"'(\w+)'", allowed)) == sorted(keys) and len(keys) == 12


class TestMigrationShape:
    def test_settings_before_begin_and_notify_after_commit(self, mig):
        code = statements(mig)
        begin, commit = re.search(r"(?m)^begin;", code).start(), re.search(r"(?m)^commit;", code).start()
        assert code.index("set lock_timeout = '5s';") < begin < commit < code.index("notify pgrst, 'reload schema';")
        assert len(re.findall(r"(?m)^begin;", code)) == 1 and len(re.findall(r"(?m)^commit;", code)) == 1

    def test_only_new_objects(self, mig):
        code = statements(mig)
        assert not re.search(r"(?im)^(?:drop|insert|update|delete|truncate)\s", code)
        assert re.findall(r"(?im)^create table if not exists (\w+)", code) == list(TABLES)
        assert sorted(created_functions(mig)) == sorted(n for n, _ in CLOSED + OPENED)
        assert set(re.findall(r"(?im)^alter table (\w+)", code)) == set(TABLES)

    def test_header_tells_how_to_go_back(self, mig):
        head = mig[: mig.index("\nbegin;")]
        for s in ("되돌리기", "revoke execute on function api.count_usage", "39 → 41", "실행 순서", "post_load.py --check"):
            assert s in head, s


# ── ② 실행 가드 (로컬 PostgreSQL 이 있을 때만) ──────────────────────────────

# Supabase 처럼 새 표·함수에 공개키 권한이 저절로 붙는 판을 만든다 — 그래야 「닫았다」가 뜻을 가진다.
SHIM = """
create role anon;
create role authenticated;
create schema api;
grant usage on schema api, public to anon, authenticated;
alter default privileges in schema public grant all on tables to anon, authenticated;
alter default privileges in schema public grant execute on functions to anon, authenticated;
alter default privileges in schema api grant execute on functions to anon, authenticated;
"""
FAKE_CLOCK = """
create schema clock;
create function clock.now() returns timestamptz language sql stable
  as $f$ select current_setting('fake.now')::timestamptz $f$;
""" + "\n".join("alter function {}{} set search_path = clock, pg_catalog, public;".format(n, s)
                for n, s in CLOSED if n != "usage_week_start")

PAGE = ("bld", "naver", "phone", "return")
# 서버가 받는 낱말 전부 — 화면이 보내는 것과 같다. 여기 없는 것은 전부 버려야 한다.
ENTRIES = ("home", "hub", "bld", "reload")
REFS = ("google", "naver", "direct", "internal", "other")
CARDS = ("district", "floors", "industry", "tx", "floorgap", "rent", "openclose", "sales", "pop", "history",
         "lhNotice", "txFlow")
DETAILS = {"bld_open": ("first", "second"), "search": ("-",), "share_copy": ("-",), "print": ("-",),
           "feedback_sent": ("-",), "role_pick": ("investor", "founder", "broker", "browse", "clear"),
           "card_open": CARDS}


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    psycopg2 = pytest.importorskip("psycopg2")
    initdb, pg_ctl = shutil.which("initdb"), shutil.which("pg_ctl")
    if not initdb or not pg_ctl:
        pytest.skip("로컬 PostgreSQL(initdb·pg_ctl)이 없다 — CI 는 글자 가드(①)만 본다")
    data = str(tmp_path_factory.mktemp("pgdata"))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    subprocess.run([initdb, "-D", data, "-U", "postgres", "-A", "trust", "-E", "UTF8",
                    "--no-locale"], check=True, capture_output=True)
    log = os.path.join(data, "log.txt")
    # ⛔ capture_output 금지 — 서버 자식이 파이프를 물려받아 run() 이 끝없이 기다린다(Windows 실측).
    subprocess.run([pg_ctl, "-D", data, "-l", log, "-w", "-t", "60", "-o",
                    "-p {} -c listen_addresses=127.0.0.1 -c unix_socket_directories=''".format(port), "start"],
                   check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=120)

    def connect():
        conn = psycopg2.connect(host="127.0.0.1", port=port, user="postgres", dbname="postgres")
        conn.autocommit = True
        return conn

    try:
        for i in range(30):
            try:
                connect().close()
                break
            except psycopg2.OperationalError:
                assert i < 29, "로컬 PostgreSQL 에 못 붙었다"
                time.sleep(0.5)
        yield connect
    finally:
        subprocess.run([pg_ctl, "-D", data, "-m", "fast", "-w", "stop"], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)


class Db:
    """한 연결 — `at(글)` 로 '지금'을 정하고 함수를 부른다."""

    def __init__(self, connect):
        self.conn = connect()
        self.cur = self.conn.cursor()

    def run(self, sql, *args):
        self.cur.execute(sql, args or None)
        return self.cur.fetchall() if self.cur.description else None

    def one(self, sql, *args):
        return self.run(sql, *args)[0][0]

    def at(self, when):
        self.run("select set_config('fake.now', %s, false)", when)

    def count(self, event, *rest):
        args = [event] + list(rest)
        return self.one("select count_usage({})".format(", ".join(["%s"] * len(args))), *args)

    def daily(self):
        return {(str(d), e, k, v): n for d, e, k, v, n in
                self.run("select day, event, dim, val, n from usage_count_daily")}

    def weekly(self):
        return {(str(d), e, k, v): n for d, e, k, v, n in
                self.run("select week_start, event, dim, val, n from usage_count_weekly")}

    def seed(self, day, n=1, event="search", dim="detail", val="-"):
        self.run("insert into usage_count_daily values (%s, %s, %s, %s, %s)", day, event, dim, val, n)

    def gate(self, bucket, minute, n, day, day_n):
        self.run("insert into usage_count_gate values (%s, %s, %s, %s, %s)", bucket, minute, n, day, day_n)


@pytest.fixture
def db(pg):
    d = Db(pg)
    d.run("set client_min_messages = warning; drop schema if exists clock cascade; drop schema if exists api cascade; "
          "drop schema if exists public cascade; create schema public; "
          "drop role if exists anon; drop role if exists authenticated;")
    d.run(SHIM)
    d.run(read(FOUND[0]))
    d.run("reset statement_timeout; reset lock_timeout;")
    d.run(FAKE_CLOCK)
    d.at("2027-01-06 12:00:00+09")          # 수요일
    yield d
    d.conn.close()


class TestCounting:
    def test_a_screen_event_adds_one_to_four_rows(self, db):
        assert db.count("page_open", *PAGE) is True
        assert db.count("page_open", *PAGE) is True
        day = "2027-01-06"
        assert db.daily() == {(day, "page_open", "entry", "bld"): 2, (day, "page_open", "ref", "naver"): 2,
                              (day, "page_open", "device", "phone"): 2, (day, "page_open", "visit", "return"): 2}

    def test_the_other_events_add_one_row(self, db):
        assert db.count("search") is True
        assert db.count("role_pick", "clear") is True
        assert db.daily() == {("2027-01-06", "search", "detail", "-"): 1,
                              ("2027-01-06", "role_pick", "detail", "clear"): 1}

    def test_every_word_the_screen_sends_is_counted(self, db):
        """막는 쪽만 보면 맞는 낱말까지 버려도 초록이다 — 받는 낱말 전부를 하나씩 센다."""
        wanted = {}
        for event in ("page_open", "page_engaged"):
            for args in ([(e, "direct", "pc", "first") for e in ENTRIES] + [("home", r, "pc", "first") for r in REFS]
                         + [("home", "direct", d, v) for d in ("phone", "pc") for v in ("first", "return")]):
                assert db.count(event, *args) is True, (event, args)
                for dim, val in zip(("entry", "ref", "device", "visit"), args):
                    key = ("2027-01-06", event, dim, val)
                    wanted[key] = wanted.get(key, 0) + 1
        for event, details in DETAILS.items():
            for detail in details:
                assert db.count(event, detail) is True, (event, detail)
                wanted[("2027-01-06", event, "detail", detail)] = 1
        assert db.daily() == wanted

    @pytest.mark.parametrize("text", ["아무 글", "", "first ", "x" * 5000])
    def test_no_event_takes_free_text(self, db, text):
        """⛔ 한 사건이라도 아무 글이나 받으면 공개키로 줄을 끝없이 늘릴 수 있다."""
        for event in DETAILS:
            assert db.count(event, text) is False, event
        for event in ("page_open", "page_engaged"):
            for i in range(4):
                args = list(PAGE)
                args[i] = text
                assert db.count(event, *args) is False, (event, i)
        assert db.daily() == {}

    @pytest.mark.parametrize("args", [
        ("search", "-", "google"),                              # 갈래는 화면 사건에만
        ("search", "강남"), ("nope",), (None,), ("_rate_limited", "human"),
        ("bld_open", "third"), ("bld_open",), ("role_pick", "투자자"), ("card_open", "band"),
        ("page_open",), ("page_open", "home", "daum", "pc", "first"), ("page_open", "home", "google", "pc", None),
        ("page_engaged", "home", "google", "tablet", "first"), ("search", None), ("search", "-", None),
    ])
    def test_unknown_values_are_dropped_and_do_not_use_the_cap(self, db, args):
        assert db.count(*args) is False
        assert db.daily() == {} and db.run("select * from usage_count_gate") == []
        assert db.count("search") is True, "양성 대조 — 맞는 값은 센다"

    @pytest.mark.parametrize("zone", ["UTC", "Asia/Seoul", "America/New_York"])
    def test_the_day_is_the_korean_day_whatever_the_session_zone(self, db, zone):
        db.run("select set_config('timezone', %s, false)", zone)
        db.at("2027-01-03 14:59:59+00")
        db.count("search")
        db.at("2027-01-03 15:00:00+00")
        db.count("search")
        assert sorted(k[0] for k in db.daily()) == ["2027-01-03", "2027-01-04"]


class TestCaps:
    def fill(self, db, bucket, n, day_n):
        db.gate(bucket, "2027-01-06 12:00:00+09", n, "2027-01-06", day_n)

    def test_minute_cap_human_and_it_opens_next_minute(self, db):
        assert [db.count("search") for _ in range(61)] == [True] * 60 + [False]
        assert db.daily()[("2027-01-06", "_rate_limited", "detail", "human")] == 1
        assert db.daily()[("2027-01-06", "search", "detail", "-")] == 60
        db.at("2027-01-06 12:01:00+09")
        assert db.count("search") is True

    def test_minute_cap_engaged(self, db):
        assert [db.count("page_engaged", *PAGE) for _ in range(61)] == [True] * 60 + [False]
        assert db.daily()[("2027-01-06", "_rate_limited", "detail", "engaged")] == 1
        assert db.daily()[("2027-01-06", "page_engaged", "entry", PAGE[0])] == 60

    def test_auto_cap_does_not_starve_human(self, db):
        self.fill(db, "auto", 119, 119)
        assert [db.count("page_open", *PAGE) for _ in range(2)] == [True, False]
        assert db.count("page_engaged", *PAGE) is True
        assert db.daily()[("2027-01-06", "_rate_limited", "detail", "auto")] == 1
        assert ("2027-01-06", "_rate_limited", "detail", "human") not in db.daily()

    def test_each_bucket_counts_only_its_own(self, db):
        """사건마다 어느 통에 드는지 전부 — 누른 것 하나라도 engaged 에 섞이면 그것을 쏟아 신호를 거짓으로 만들 수 있다."""
        for event, args, bucket in ([("page_open", PAGE, "auto"), ("page_engaged", PAGE, "engaged")]
                                    + [(e, d[:1], "human") for e, d in DETAILS.items()]):
            db.run("delete from usage_count_gate")
            assert db.count(event, *args) is True, event
            assert db.run("select bucket, n, day_n from usage_count_gate") == [(bucket, 1, 1)], event

    def test_human_cap_does_not_starve_engaged(self, db):
        self.fill(db, "human", 60, 3000)
        assert db.count("search") is False
        assert db.count("page_engaged", *PAGE) is True

    @pytest.mark.parametrize("bucket,cap,args", [("auto", 20000, ("page_open",) + PAGE), ("human", 3000, ("search",)),
                                                 ("engaged", 3000, ("page_engaged",) + PAGE)])
    def test_day_cap_and_it_opens_the_next_korean_day(self, db, bucket, cap, args):
        self.fill(db, bucket, 0, cap - 1)
        assert [db.count(*args) for _ in range(2)] == [True, False]
        db.at("2027-01-06 23:59:59+09")
        assert db.count(*args) is False
        db.at("2027-01-07 00:00:00+09")
        assert db.count(*args) is True

    def test_a_late_request_does_not_turn_the_clock_back(self, db):
        """잠금을 기다린 요청이 앞선 분을 들고 와도 이번 분에 센 수가 0 으로 안 돌아간다."""
        self.fill(db, "human", 60, 60)
        db.at("2027-01-06 11:59:59+09")
        assert db.count("search") is False

    def test_a_late_request_from_yesterday_does_not_reopen_today(self, db):
        """자정 바로 앞에 떠난 요청이 늦게 와도 오늘 센 수가 0 으로 안 돌아간다."""
        db.gate("human", "2027-01-07 00:00:00+09", 0, "2027-01-07", 3000)
        db.at("2027-01-06 23:59:59+09")
        assert db.count("search") is False
        assert db.run("select day::text, day_n from usage_count_gate") == [("2027-01-07", 3000)]

    def test_two_at_once_cannot_both_pass_the_last_seat(self, db, pg):
        self.fill(db, "human", 59, 59)
        other = Db(pg)
        other.at("2027-01-06 12:00:00+09")
        got = []
        db.conn.autocommit = False
        assert db.count("search") is True
        t = threading.Thread(target=lambda: got.append(other.count("search")))
        t.start()
        wait_until_blocked(pg)
        db.conn.commit()
        t.join(30)
        db.conn.autocommit = True
        other.conn.close()
        assert got == [False]

    def test_reading_and_adding_are_one_step(self, db, pg):
        """둘이 함께 「59통째」를 읽고 둘 다 들어가는 틈 — 재기와 더하기 사이를 잠가야 막힌다.

        위 시험은 이 틈을 못 본다(첫째가 이미 더한 뒤라 둘째는 그 줄에서 저절로 기다린다). 여기서는 더하기 직전에 둘을
        함께 세워 둔다: 더하기 앞 방아쇠가 자물쇠 42 를 기다리고, 그 자물쇠는 둘 다 기다리는 것을 본 뒤에 푼다.
        """
        self.fill(db, "human", 59, 59)
        db.run("create function hold() returns trigger language plpgsql as "
               "$f$ begin perform pg_advisory_xact_lock_shared(42); return null; end $f$; "
               "create trigger t before update on usage_count_gate for each statement execute function hold();")
        db.run("select pg_advisory_lock(42)")
        two, got = [Db(pg), Db(pg)], []
        for d in two:
            d.at("2027-01-06 12:00:00+09")
        threads = [threading.Thread(target=lambda d=d: got.append(d.count("search"))) for d in two]
        for i, th in enumerate(threads):
            th.start()
            wait_until_blocked(pg, i + 1)
        db.run("select pg_advisory_unlock(42)")
        for th in threads:
            th.join(30)
        for d in two:
            d.conn.close()
        assert sorted(got) == [False, True]


def wait_until_blocked(pg, waiting=1):
    """다른 연결이 잠금을 기다리는 줄이 보일 때까지 — 잠든 시간이 아니라 사실을 기다린다."""
    eye = Db(pg)
    try:
        for _ in range(200):
            if eye.one("select count(*) from pg_locks where not granted") >= waiting:
                return
            time.sleep(0.05)
        raise AssertionError("둘째 연결이 잠금에서 안 기다렸다 — 겹침이 만들어지지 않았다")
    finally:
        eye.conn.close()


class TestWeekStart:
    @pytest.mark.parametrize("day,monday", [
        ("2027-01-04", "2027-01-04"), ("2027-01-10", "2027-01-04"), ("2027-01-11", "2027-01-11"),
        ("2026-12-31", "2026-12-28"), ("2027-01-03", "2026-12-28"),              # 해 넘김
        ("2028-02-29", "2028-02-28"), ("2028-03-05", "2028-02-28"), ("2028-03-06", "2028-03-06"),
    ])
    def test_monday(self, db, day, monday):
        assert str(db.one("select usage_week_start(%s::date)", day)) == monday

    def test_agrees_with_the_calendar_for_three_years(self, db):
        for d, got in db.run("select d::date, usage_week_start(d::date) "
                             "from generate_series('2026-01-01'::date, '2028-12-31', '1 day') d"):
            assert got == d - datetime.timedelta(days=d.weekday())


class TestRollup:
    @pytest.mark.parametrize("now", ["2027-04-05 00:00:00+09", "2027-04-08 12:00:00+09", "2027-04-11 23:59:59+09"])
    def test_the_line_is_this_monday_minus_91_days(self, db, now):
        """월요일 0시·목요일·일요일 밤 — 같은 주면 자르는 날이 같다(2027-01-04)."""
        db.at(now)
        db.seed("2027-01-03", 5)
        db.seed("2027-01-04", 7)
        assert db.one("select rollup_usage_counts()") == 1
        assert db.weekly() == {("2026-12-28", "search", "detail", "-"): 5}
        assert db.daily() == {("2027-01-04", "search", "detail", "-"): 7}

    def test_seven_days_become_one_row_and_twice_is_the_same(self, db):
        db.at("2027-04-08 12:00:00+09")
        for i in range(7):
            db.seed(str(datetime.date(2026, 12, 28) + datetime.timedelta(days=i)), i + 1)
        assert db.one("select rollup_usage_counts()") == 7
        assert db.one("select rollup_usage_counts()") == 0
        assert db.weekly() == {("2026-12-28", "search", "detail", "-"): 28} and db.daily() == {}

    def test_adds_to_an_existing_week_instead_of_overwriting(self, db):
        db.at("2027-04-08 12:00:00+09")
        db.run("insert into usage_count_weekly values ('2026-12-28', 'search', 'detail', '-', 100)")
        db.seed("2026-12-30", 3)
        db.one("select rollup_usage_counts()")
        assert db.weekly() == {("2026-12-28", "search", "detail", "-"): 103}

    def test_keys_are_kept_apart(self, db):
        db.at("2027-04-08 12:00:00+09")
        for ev, dim, val, n in (("page_open", "ref", "naver", 1), ("page_open", "ref", "google", 2),
                                ("page_engaged", "ref", "naver", 4), ("page_open", "entry", "home", 8)):
            db.seed("2027-01-01", n, ev, dim, val)
        db.one("select rollup_usage_counts()")
        assert db.weekly() == {("2026-12-28", "page_open", "ref", "naver"): 1,
                               ("2026-12-28", "page_open", "ref", "google"): 2,
                               ("2026-12-28", "page_engaged", "ref", "naver"): 4,
                               ("2026-12-28", "page_open", "entry", "home"): 8}

    def test_two_at_once_move_the_rows_only_once(self, db, pg):
        db.at("2027-04-08 12:00:00+09")
        db.seed("2026-12-30", 3)
        other = Db(pg)
        other.at("2027-04-08 12:00:00+09")
        got = []
        db.conn.autocommit = False
        assert db.one("select rollup_usage_counts()") == 1
        t = threading.Thread(target=lambda: got.append(other.one("select rollup_usage_counts()")))
        t.start()
        wait_until_blocked(pg)
        db.conn.commit()
        t.join(30)
        db.conn.autocommit = True
        other.conn.close()
        assert got == [0] and db.weekly() == {("2026-12-28", "search", "detail", "-"): 3} and db.daily() == {}

    BREAK = ("create function boom() returns trigger language plpgsql as $f$ begin raise exception 'boom'; end $f$; "
             "create trigger t before insert on usage_count_weekly for each row execute function boom();")

    def test_a_failure_in_the_middle_leaves_both_tables_alone(self, db):
        import psycopg2
        db.at("2027-04-08 12:00:00+09")
        db.seed("2026-12-30", 3)
        db.run(self.BREAK)
        with pytest.raises(psycopg2.errors.RaiseException):
            db.one("select rollup_usage_counts()")
        assert db.daily() == {("2026-12-30", "search", "detail", "-"): 3} and db.weekly() == {}

    def test_a_failed_rollup_does_not_stop_the_count(self, db):
        db.count("search")
        db.seed("2026-12-30", 3)
        db.run(self.BREAK)
        db.at("2027-04-08 12:00:00+09")
        assert db.count("search") is True
        assert db.daily()[("2027-04-08", "search", "detail", "-")] == 1
        assert db.daily()[("2026-12-30", "search", "detail", "-")] == 3

    def test_a_rollup_that_runs_out_of_time_does_not_stop_the_count(self, db):
        """시간 한도에 걸린 합치기(QUERY_CANCELED)는 others 가 안 잡는다 — 그래도 그날 줄은 서야 한다."""
        db.count("search")
        db.seed("2026-12-30", 3)
        # 한도(1초)보다 훨씬 느린 합치기 — 취소가 오면 바로 끝나 시험은 1초 남짓이다.
        db.run(self.BREAK.replace("raise exception 'boom';", "perform pg_sleep(60); return new;"))
        db.at("2027-04-08 12:00:00+09")
        db.run("set statement_timeout = '1s'")
        assert db.count("search") is True
        db.run("reset statement_timeout")
        assert db.daily()[("2027-04-08", "search", "detail", "-")] == 1
        assert db.daily()[("2026-12-30", "search", "detail", "-")] == 3 and db.weekly() == {}

    def test_the_first_call_of_the_day_moves_the_old_rows(self, db):
        db.count("search")
        db.seed("2026-12-30", 3)
        db.count("search")
        assert db.weekly() == {}, "같은 날 둘째 호출은 안 옮긴다"
        db.at("2027-04-08 12:00:00+09")
        assert db.count("search") is True
        assert db.weekly() == {("2026-12-28", "search", "detail", "-"): 3}
        db.seed("2027-01-02", 1)
        db.count("search")
        assert ("2027-01-02", "search", "detail", "-") in db.daily(), "그날 둘째 호출은 안 옮긴다"


class TestSignal:
    def signal(self, db):
        got = db.one("select api.get_usage_signal()")
        assert got in SIGNALS
        return got

    def test_three_words(self, db):
        """오늘 = 2027-01-06(수) → 보는 주 = 2026-12-28 ~ 2027-01-03."""
        assert self.signal(db) == "suspect"
        db.seed("2026-12-28", 1, "page_open", "entry", "home")
        assert self.signal(db) == "no_human"
        db.seed("2027-01-03", 1, "page_engaged", "entry", "home")
        assert self.signal(db) == "counting"

    WEEK = tuple("2027-01-{:02d}".format(d) for d in range(4, 11))      # 월~일

    @pytest.mark.parametrize("flooded,visited", [
        ((), WEEK),                                                    # 공격 없음
        (WEEK, WEEK),                                                  # 날마다 검색으로 하루 상한까지
        (WEEK[:2] + WEEK[3:], WEEK),                                   # 수요일만 비움 · 그날 손님 있음
        (WEEK[:2] + WEEK[3:], WEEK[:2] + WEEK[3:]),                    # 수요일만 비움 · 그날만 손님 없음
    ], ids=["none", "every-day", "spare-wed-visited", "spare-wed-empty"])
    def test_flooding_searches_cannot_flip_the_signal(self, db, flooded, visited):
        """⛔ 공개키로 검색을 쏟아도 진짜 손님의 몸짓은 세어진다 — 신호로 어느 날 사람이 왔는지도 못 알아낸다."""
        for day in self.WEEK:
            if day in flooded:
                for minute in range(51):
                    db.at("{} 00:{:02d}:00+09".format(day, minute))
                    db.run("select count_usage('search') from generate_series(1, 60)")
                assert db.count("print") is False, "하루 상한이 안 찼다 — 공격이 만들어지지 않았다"
            db.at(day + " 12:00:00+09")
            if day in visited:
                db.count("page_open", *PAGE)
                db.count("page_engaged", *PAGE)
        db.at("2027-01-11 10:00:00+09")
        assert self.signal(db) == "counting"

    def test_the_weeks_next_to_it_do_not_count(self, db):
        for day in ("2026-12-27", "2027-01-04", "2027-01-06"):
            for ev in ("page_open", "page_engaged"):
                db.seed(day, 9, ev, "entry", "home")
        assert self.signal(db) == "suspect"

    def test_only_the_entry_rows_are_added(self, db):
        for dim, val in (("ref", "naver"), ("device", "pc"), ("visit", "first")):
            db.seed("2027-01-01", 9, "page_open", dim, val)
        assert self.signal(db) == "suspect"

    @pytest.mark.parametrize("zone", ["UTC", "Asia/Seoul", "America/New_York"])
    def test_it_turns_over_at_monday_midnight_in_korea(self, db, zone):
        db.run("select set_config('timezone', %s, false)", zone)
        db.seed("2027-01-05", 1, "page_open", "entry", "home")
        db.at("2027-01-10 14:59:59+00")
        assert self.signal(db) == "suspect"
        db.at("2027-01-10 15:00:00+00")
        assert self.signal(db) == "no_human"


class TestStats:
    def test_only_finished_weeks_and_both_tables(self, db):
        db.seed("2027-01-04", 50)                         # 이번 주 — 빠진다
        db.seed("2027-01-01", 2)
        db.seed("2027-01-02", 3)
        db.run("insert into usage_count_weekly values ('2026-09-28', 'search', 'detail', '-', 40)")
        rows = [(str(w), e, k, v, n) for w, e, k, v, n in db.run("select * from get_usage_stats()")]
        assert rows == [("2026-12-28", "search", "detail", "-", 5)]
        rows = [(str(w), n) for w, _, _, _, n in db.run("select * from get_usage_stats(520)")]
        assert rows == [("2026-12-28", 5), ("2026-09-28", 40)]

    @pytest.mark.parametrize("weeks,want", [(0, 1), (-3, 1), (1, 1), (None, 2), (2, 2), (9999, 3)])
    def test_weeks_are_clamped(self, db, weeks, want):
        for day in ("2016-12-28", "2017-02-01", "2026-12-23", "2026-12-30"):
            db.seed(day)
        # 2016-12-28 은 520주보다 앞, 2017-02-01 은 안쪽이다.
        assert len(db.run("select * from get_usage_stats(%s)", weeks)) == want


class TestPermissions:
    @pytest.mark.parametrize("role", ["anon", "authenticated"])
    @pytest.mark.parametrize("sql", [
        "select * from usage_count_daily", "select * from usage_count_weekly", "select * from usage_count_gate",
        "insert into usage_count_daily values ('2027-01-01', 'search', 'detail', '-', 1)",
        "select * from get_usage_stats(2)", "select rollup_usage_counts()", "select get_usage_signal()",
        "select count_usage('search')", "select usage_week_start('2027-01-01')",
    ])
    def test_the_public_key_is_refused(self, db, role, sql):
        import psycopg2
        db.run("set role " + role)
        with pytest.raises(psycopg2.errors.InsufficientPrivilege):
            db.run(sql)

    @pytest.mark.parametrize("role", ["anon", "authenticated"])
    def test_the_two_doors_work_and_the_counting_one_says_nothing(self, db, role):
        db.gate("human", "2027-01-06 12:00:00+09", 59, "2027-01-06", 59)
        db.run("set role " + role)
        said = [db.run("select api.count_usage('search')") for _ in range(2)]
        assert said == [[(None,)], [(None,)]], "센 것과 상한에 걸린 것이 바깥에서 같아 보여야 한다"
        assert db.one("select api.get_usage_signal()") in SIGNALS
        db.run("reset role")
        assert db.daily()[("2027-01-06", "search", "detail", "-")] == 1
        assert db.daily()[("2027-01-06", "_rate_limited", "detail", "human")] == 1

    def test_no_api_twin_for_numbers(self, db):
        assert db.run("select p.proname, p.prorettype::regtype::text from pg_proc p "
                      "where p.pronamespace = 'api'::regnamespace order by 1") == [
            ("count_usage", "void"), ("get_usage_signal", "text")]

    def test_running_the_file_twice_is_harmless(self, db):
        db.count("search")
        db.run(read(FOUND[0]))
        assert db.daily() == {("2027-01-06", "search", "detail", "-"): 1}
