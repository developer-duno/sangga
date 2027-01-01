# -*- coding: utf-8 -*-
"""호가 많은 땅의 기준시가 — 마이그레이션 2027-01-01a(list_base_prices)의 불변식.

무엇을 막나
-----------
「이 필지의 가장 최근 고시일」을 `max(n.notice_date)` 로 물으면 호가 많은 땅에서 계획기가 idx_nts_notice(전국을 고시일
역순으로)를 골라 약 200만 줄을 버린다 → 화면 제한 3초에 걸려 기준시가가 통째로 안 보인다. `+ 0` 한 글자 차이고 답이
같아서, 누가 「쓸데없는 셈」으로 보고 지워도 답을 보는 시험은 전부 초록이다. 그래서 글자와 실행 계획을 본다.
둘째 문장(그 고시일만 세기)의 `+ 0` 도 같다 — 새 고시일을 넣고 통계를 아직 안 잡은 동안 새 해 전체를 읽는 길을 막는다.

여기서 보는 것
  1) 글자 — 시간 제한이 begin 앞 · 한 덩어리 · 정본과 글자 일치 · 옛 정의와 식 둘만 다름 · 권한 줄
  2) 로컬 PostgreSQL 이 있으면 옛 마이그레이션 원문 → 자료 → 새 마이그레이션 원문 차례로 돌린다(없으면 건너뜀).
     답이 그대로인지, 계획이 바뀌는지(옛 식이 그 색인을 타는 것까지 짝으로) 본다. 기대값은 손으로 적었다.

ⓘ 도우미는 형제 시험(test_basement_tx_migration)에서 **복사**해 왔다(import 안 함 — 시험끼리 얽히면 한쪽 고장이 다른 쪽을 가린다).
"""

import io
import os
import re
import shutil
import socket
import subprocess
import time
from datetime import date

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA = os.path.join(ROOT, "supabase", "schema.sql")
MIG = os.path.join(ROOT, "supabase", "migrations", "2027-01-01a_base_price_slow.sql")
OLD = os.path.join(ROOT, "supabase", "migrations", "2026-08-27a_nts_base_price.sql")
FN = "list_base_prices"


def read(path):
    with io.open(path, encoding="utf-8") as fh:
        return fh.read().replace("\r\n", "\n")


def flat(sql):
    return re.sub(r"\s+", " ", re.sub(r"--[^\n]*", "", sql)).strip()


def fn_block(name, sql):
    m = re.search(r"(?im)^create\s+or\s+replace\s+function\s+{}\s*\(".format(re.escape(name)), sql)
    assert m, "함수 {} 를 못 찾았습니다".format(name)
    end = sql.index("$$;", sql.index("$$", m.end()) + 2)
    return sql[m.start():end + 3]


def stmt_at(pattern, sql):
    """줄머리 pattern 부터 작은따옴표 밖의 첫 `;` 까지."""
    m = re.search("(?m)" + pattern, sql)
    assert m, pattern
    i, quoted = m.start(), False
    while quoted or sql[i] != ";":
        quoted ^= sql[i] == "'"
        i += 1
    return sql[m.start():i + 1]


def latest_date_query(path, pnu):
    """함수 본문의 「가장 최근 고시일」 문장을 그대로 꺼내 땅 번호만 채운 것."""
    found = re.findall(r"select (max\([^;]*?\)) into v_date (from [^;]*);", flat(fn_block(FN, read(path))))
    assert len(found) == 1
    assert found[0][1].count("v_pnu") == 1
    return "select {} {}".format(*found[0]).replace("v_pnu", "'{}'::char(19)".format(pnu))


def floors_query(path, pnu, day):
    """함수 본문의 둘째 문장(층별 가운데값)을 그대로 꺼내 땅 번호와 고시일만 채운 것."""
    found = re.findall(r"return query (select [^;]*);", flat(fn_block(FN, read(path))))
    assert len(found) == 1
    return found[0].replace("v_pnu", "'{}'::char(19)".format(pnu)).replace("v_date", "'{}'::date".format(day))


# ── 1) 글자 ────────────────────────────────────────────────────────────────


def test_시간_제한이_begin_앞이고_한_덩어리며_알림은_commit_뒤다():
    body = flat(read(MIG))
    marks = ["set lock_timeout = '2s';", "begin;", "create or replace function " + FN, "comment on function " + FN,
             "revoke all on function " + FN, "commit;", "notify pgrst, 'reload schema';"]
    at = [body.index(m) for m in marks]
    assert at == sorted(at)
    assert body.count("begin;") == body.count("commit;") == 1


def test_머리와_본문과_comment_가_정본과_글자까지_같다():
    assert fn_block(FN, read(MIG)) == fn_block(FN, read(SCHEMA))
    head = r"^comment on function {}\(text\) is".format(FN)
    assert stmt_at(head, read(MIG)) == stmt_at(head, read(SCHEMA)) == stmt_at(head, read(OLD))


@pytest.mark.parametrize("path", [MIG, SCHEMA], ids=os.path.basename)
def test_옛_정의와_다른_것은_고시일_식_둘뿐이다(path):
    """`+ 0` 을 하나라도 빼면 여기서 빨강이다 — PostgreSQL 이 없는 CI 에서는 이 시험이 그 식을 지킨다."""
    want = flat(fn_block(FN, read(OLD)))
    for was, now in (("max(n.notice_date)", "max(n.notice_date + 0)"),
                     ("and n.notice_date = v_date", "and n.notice_date + 0 = v_date")):
        assert want.count(was) == 1
        want = want.replace(was, now)
    assert flat(fn_block(FN, read(path))) == want


def test_함수_하나만_바꾸고_원본은_닫아_둔다():
    sql = flat(read(MIG))
    assert re.findall(r"create or replace function ([\w.]+)", sql) == [FN]
    assert "revoke all on function {}(text) from public, anon, authenticated;".format(FN) in sql
    assert not re.search(r"\b(grant|drop|alter|delete|insert|update|create (unique )?(table|index|view))\b", sql, re.I)


# ── 2) 로컬 PostgreSQL ─────────────────────────────────────────────────────

BIG = "1165010200109990000"          # 호가 많은 땅(상가 4,000호)
MIXED = "1168010100100010000"        # 상가·오피스텔 섞임 · 고시일 둘 · 값 빈 호 · 층 모름
OFFICETEL = "1168010100100020000"    # 오피스텔만
NO_PRICE = "1168010100100030000"     # 최신 고시일의 값이 전부 비었다(앞 해에는 있었다)
ONE = "1168010100100040000"          # 앞 해 고시일만 있는 땅
NONE = "1168010100100050000"         # 줄이 없는 땅

D25, D26, D27 = date(2025, 1, 1), date(2026, 1, 1), date(2027, 1, 1)

# (땅, 종류, 고시일, 층, ㎡당)
ROWS = [
    (MIXED, "상가", D26, 1, 3000000), (MIXED, "상가", D26, 1, 1000000), (MIXED, "상가", D26, 1, 2000000),
    (MIXED, "상가", D26, 2, 1000000), (MIXED, "상가", D26, 2, 1000001),       # 짝수 → 반올림
    (MIXED, "상가", D26, 2, None),                                            # 값 빈 호 — 세지 않는다
    (MIXED, "상가", D26, -1, 700000), (MIXED, "상가", D26, 99, 500000), (MIXED, "상가", D26, None, 400000),
    (MIXED, "상가", D25, 1, 9000000), (MIXED, "상가", D25, 3, 9000000),       # 앞 해 — 안 섞인다
    (MIXED, "오피스텔", D26, 1, 8000000), (MIXED, "오피스텔", D27, 1, 8000000),  # 더 최근이어도 고시일을 못 민다
    (OFFICETEL, "오피스텔", D26, 1, 2000000),
    (NO_PRICE, "상가", D26, 1, None), (NO_PRICE, "상가", D25, 1, 1500000),
    (ONE, "상가", D25, 5, 1234567),
]

WANT = {
    # 위층이 먼저, 층을 모르는 줄은 맨 뒤
    MIXED: [(99, 500000, 1, D26), (2, 1000001, 2, D26), (1, 2000000, 3, D26), (-1, 700000, 1, D26), (None, 400000, 1, D26)],
    OFFICETEL: [], NO_PRICE: [], NONE: [],
    ONE: [(5, 1234567, 1, D25)],
    BIG: [(4, 1000004, 1000, D26), (3, 1000003, 1000, D26), (2, 1000002, 1000, D26), (1, 1000001, 1000, D26)],
}

SHIM = """
do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'anon') then create role anon; end if;
  if not exists (select 1 from pg_roles where rolname = 'authenticated') then create role authenticated; end if;
end $$;
create schema api;
grant usage on schema api, public to anon, authenticated;
"""

# 큰 땅을 먼저, 나머지 8만 줄을 뒤에 — 고시일이 모두 같으면 역순 읽기는 나머지를 다 지나야 큰 땅에 닿는다(운영과 같은 모양).
BULK = """
insert into nts_base_price (pnu, bjd_code_orig, special_cd, floor_no, price_per_m2, kind, notice_date)
  select '{big}', '1165010200', '일반지번', 1 + i % 4, 1000001 + i % 4, '상가', '2026-01-01' from generate_series(0, 3999) i;
insert into nts_base_price (pnu, bjd_code_orig, special_cd, floor_no, price_per_m2, kind, notice_date)
  select '11110101001' || lpad((i / 20)::text, 8, '0'), '1111010100', '일반지번', 1, 1000000,
         case when i % 2 = 0 then '상가' else '오피스텔' end, '2026-01-01' from generate_series(0, 79999) i;
""".format(big=BIG)


@pytest.fixture(scope="module")
def pg_port(tmp_path_factory):
    pytest.importorskip("psycopg2")
    initdb, pg_ctl = shutil.which("initdb"), shutil.which("pg_ctl")
    if not initdb or not pg_ctl:
        pytest.skip("로컬 PostgreSQL(initdb·pg_ctl)이 없다 — CI 는 글자 가드만 본다")
    data = str(tmp_path_factory.mktemp("pgdata"))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    subprocess.run([initdb, "-D", data, "-U", "postgres", "-A", "trust", "-E", "UTF8", "--no-locale"],
                   check=True, capture_output=True)
    # ⛔ capture_output 금지 — 서버 자식이 파이프를 물려받아 run() 이 끝없이 기다린다(Windows 실측).
    subprocess.run([pg_ctl, "-D", data, "-l", os.path.join(data, "log.txt"), "-w", "-t", "60", "-o",
                    "-p {} -c listen_addresses=127.0.0.1".format(port), "start"],
                   check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=120)
    try:
        yield port
    finally:
        subprocess.run([pg_ctl, "-D", data, "-m", "fast", "-w", "stop"], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)


def answers(cur):
    out = {}
    for pnu in WANT:
        cur.execute("select * from api.{}(%s)".format(FN), (pnu,))
        out[pnu] = cur.fetchall()
    return out


def index_scans(connect):
    """큰 땅으로 함수를 한 번 부르는 동안 두 색인을 연 횟수 — 함수 안의 계획은 explain 에 안 보여서 이걸로 센다.

    ⛔ **새 연결에서** 센다. PL/pgSQL 은 한 연결에서 다섯 번까지만 그 땅에 맞춘 계획을 짜고 그 뒤로는 땅을 모르는 공용
    계획을 쓸 수 있어, 이미 여러 번 부른 연결에서는 옛 함수도 필지 색인으로 가 덫이 안 보인다(2027-01-01 실측).
    """
    conn = connect()
    try:
        cur = conn.cursor()
        cur.execute("select * from api.{}(%s)".format(FN), (BIG,))
        cur.fetchall()
        cur.execute("select pg_stat_get_xact_numscans('idx_nts_notice'::regclass), "
                    "pg_stat_get_xact_numscans('idx_nts_pnu'::regclass)")
        return cur.fetchone()
    finally:
        conn.close()


@pytest.fixture(scope="module")
def connect_to(pg_port):
    import psycopg2

    def connect(db):
        last = None
        for _ in range(30):
            try:
                return psycopg2.connect(host="127.0.0.1", port=pg_port, user="postgres", dbname=db)
            except psycopg2.OperationalError as exc:
                last = exc
                time.sleep(0.5)
        raise AssertionError("로컬 PostgreSQL 에 못 붙었다: {}".format(last))

    return connect


@pytest.fixture(scope="module")
def run(connect_to):
    """옛 마이그레이션 → 자료 → (답·색인) → 새 마이그레이션 → (답·색인). 두 번째 마이그레이션은 원문 그대로."""
    def connect():
        return connect_to("postgres")

    conn = connect()
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute(SHIM)
    cur.execute(read(OLD))
    cur.execute(BULK)
    cur.executemany("insert into nts_base_price (pnu, kind, notice_date, floor_no, price_per_m2, bjd_code_orig, special_cd) "
                    "values (%s, %s, %s, %s, %s, '1168010100', '일반지번')", ROWS)
    cur.execute("vacuum analyze nts_base_price")
    got = {"cur": cur, "before": answers(cur), "scans_before": index_scans(connect)}
    cur.execute(read(MIG))
    got.update(after=answers(cur), scans_after=index_scans(connect))
    yield got
    conn.close()


@pytest.fixture(scope="module")
def stale(run, connect_to):
    """새 고시일(2027)을 통째로 넣고 통계를 아직 안 잡은 창고 — 통계는 2026년만 안다(저절로 잡히지 않게 끈다)."""
    run["cur"].execute("create database stale_run")
    conn = connect_to("stale_run")
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute(SHIM)
    cur.execute(read(OLD))
    cur.execute("alter table nts_base_price set (autovacuum_enabled = false)")
    cur.execute(BULK)
    cur.execute("vacuum analyze nts_base_price")
    assert BULK.count("'2026-01-01'") == 2
    cur.execute(BULK.replace("'2026-01-01'", "'2027-01-01'"))
    cur.execute(read(MIG))
    yield cur
    conn.close()


def plan(cur, sql):
    cur.execute("explain " + sql)
    return "\n".join(r[0] for r in cur.fetchall())


class TestRealRun:
    def test_고치기_전과_답이_같고_손으로_적은_값과도_같다(self, run):
        assert run["before"] == run["after"]
        got = {k: [(f, int(p), n, d) for f, p, n, d in v] for k, v in run["after"].items()}
        assert got == WANT

    def test_큰_땅에서_옛_식은_고시일_색인을_거꾸로_읽고_새_식은_안_읽는다(self, run):
        """옛 식 쪽은 양성 대조다 — 이 자료가 그 덫을 정말 만드는지 보지 않으면 새 식의 초록이 뜻이 없다."""
        cur = run["cur"]
        assert "Index Scan Backward using idx_nts_notice" in plan(cur, latest_date_query(OLD, BIG))
        for path in (MIG, SCHEMA):
            new = plan(cur, latest_date_query(path, BIG))
            assert "idx_nts_notice" not in new, new
            assert "idx_nts_pnu" in new, new

    def test_함수를_실제로_불러도_고시일_색인을_한_번도_안_연다(self, run):
        assert run["scans_before"] == (1, 1)     # 옛 함수 — 첫 문장이 고시일 색인을 연다
        assert run["scans_after"] == (0, 2)      # 두 문장 모두 필지 색인

    def test_새_고시일을_넣고_통계가_낡아도_둘째_문장이_필지_색인으로_간다(self, stale, connect_to):
        """옛 식은 「2027년 줄은 거의 없다」는 낡은 통계를 믿고 고시일 색인으로 새 해 전체를 읽는다(양성 대조)."""
        assert "using idx_nts_notice" in plan(stale, floors_query(OLD, BIG, D27))
        for path in (MIG, SCHEMA):
            new = plan(stale, floors_query(path, BIG, D27))
            assert "idx_nts_notice" not in new, new
            assert "idx_nts_pnu" in new, new
        assert index_scans(lambda: connect_to("stale_run")) == (0, 2)
        stale.execute("select * from api.{}(%s)".format(FN), (BIG,))
        assert [(f, int(p), n, d) for f, p, n, d in stale.fetchall()] == [(f, p, n, D27) for f, p, n, _ in WANT[BIG]]

    def test_공개_롤은_쌍둥이만_부른다(self, run):
        import psycopg2
        cur = run["cur"]
        for role in ("anon", "authenticated"):
            for name, want in (("api." + FN, True), ("public." + FN, False)):
                cur.execute("select has_function_privilege(%s, %s, 'execute')", (role, name + "(text)"))
                assert cur.fetchone() == (want,), (role, name)
        cur.execute("set role anon")
        try:
            cur.execute("select * from api.{}(%s)".format(FN), (ONE,))
            assert len(cur.fetchall()) == 1
            for sql in ("select * from public.{}('{}')".format(FN, ONE), "select 1 from public.nts_base_price limit 1"):
                with pytest.raises(psycopg2.errors.InsufficientPrivilege):
                    cur.execute(sql)
        finally:
            cur.execute("reset role")
