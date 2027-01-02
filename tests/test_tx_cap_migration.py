# -*- coding: utf-8 -*-
"""이 땅의 거래 목록 상한 100 → 1,000건 — 마이그레이션 2027-01-02b(list_parcel_transactions)의 불변식.

무엇을 막나
-----------
바뀌는 것은 숫자 하나지만 함수를 통째로 다시 만든다 — 머리(security definer·search_path)나 바른 층 이음이 옛 판으로 돌아가도
에러가 안 난다. 그리고 상한은 창고와 화면(`TX_LIST_CAP`) 두 곳에 적혀 있어, 한쪽만 바꾸면 화면이 「최근 N건까지」를 거짓으로 말한다.

여기서 보는 것
  1) 글자 — 시간 제한이 begin 앞 · 한 덩어리 · 정본과 글자 일치 · 앞 판과 상한만 다름 · 권한 줄 · 화면 상수와 같은 수
  2) 로컬 PostgreSQL 이 있으면 앞 판 함수 → 자료 → 새 마이그레이션 원문 차례로 돌린다(없으면 건너뜀).
     1,001건 땅에서 1,000건만 · 차례 그대로. 자료는 지어냈고, 기대하는 차례는 넣을 때 적어 둔 번호(price_won)다.

ⓘ 도우미는 형제 시험(test_base_price_slow_migration)에서 **복사**해 왔다(import 안 함 — 시험끼리 얽히면 한쪽 고장이 다른 쪽을 가린다).
"""

import io
import os
import re
import shutil
import socket
import subprocess
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA = os.path.join(ROOT, "supabase", "schema.sql")
MIG = os.path.join(ROOT, "supabase", "migrations", "2027-01-02b_tx_cap_1000.sql")
OLD = os.path.join(ROOT, "supabase", "migrations", "2026-12-31b_tx_floor_fix.sql")
CONSTANTS = os.path.join(ROOT, "src", "lib", "appConstants.ts")
FN = "list_parcel_transactions"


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
    assert stmt_at(head, read(MIG)) == stmt_at(head, read(SCHEMA))
    assert "최신순 1,000행 상한" in stmt_at(head, read(MIG))


@pytest.mark.parametrize("path", [MIG, SCHEMA], ids=os.path.basename)
def test_앞_판과_다른_것은_상한_숫자뿐이다(path):
    """머리·바른 층 이음·차례를 함께 지킨다 — PostgreSQL 이 없는 CI 에서는 이 시험이 그것들을 본다."""
    want = flat(fn_block(FN, read(OLD)))
    assert want.count("limit 100;") == 1
    assert flat(fn_block(FN, read(path))) == want.replace("limit 100;", "limit 1000;")


def test_함수_하나만_바꾸고_원본은_닫아_둔다():
    sql = flat(read(MIG))
    assert re.findall(r"create or replace function ([\w.]+)", sql) == [FN]
    assert "revoke all on function {}(text) from public, anon, authenticated;".format(FN) in sql
    assert not re.search(r"\b(grant|drop|alter|delete|insert|update|create (unique )?(table|index|view))\b", sql, re.I)


def test_쌍둥이는_제_상한이_없고_화면_상수는_창고와_같은_수다():
    assert "limit" not in flat(fn_block("api." + FN, read(SCHEMA)))
    limits = re.findall(r"limit (\d+)", flat(fn_block(FN, read(SCHEMA))))
    cap = re.findall(r"(?m)^export const TX_LIST_CAP = ([\d_]+);", read(CONSTANTS))
    assert limits == ["1000"] and [c.replace("_", "") for c in cap] == limits


# ── 2) 로컬 PostgreSQL ─────────────────────────────────────────────────────

BIG, MID, NONE = "1168010100199990001", "1168010100199990002", "1168010100199990003"

SHIM = """
do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'anon') then create role anon; end if;
  if not exists (select 1 from pg_roles where rolname = 'authenticated') then create role authenticated; end if;
end $$;
create schema api;
grant usage on schema api, public to anon, authenticated;
"""


def rows(pnu, n):
    """거래 n건 — price_won 이 「나와야 하는 차례」(1 = 가장 최근)다.

    한 달 28건: 앞 24건은 날이 둘씩 같고(28일부터 거꾸로) 뒤 4건은 날을 모른다(그 달의 맨 뒤). 거래 번호는 같은 날 안에서만
    차례와 맞고 날끼리는 거꾸로라, 차례의 어느 조각을 빼도 어긋난다.
    """
    months = ["{}{:02d}".format(y, m) for y in (2026, 2025, 2024) for m in range(12, 0, -1)]
    out = []
    for r in range(n):
        at = r % 28
        no = 22 - at + at % 2 * 2 if at < 24 else at
        out.append(("{}-{:02d}-{:04d}".format(pnu[-1], no, n - r), pnu, months[r // 28], 28 - at // 2 if at < 24 else None,
                    r + 1, r % 50 == 7))
    return out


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
    """앞 판 함수 → 자료 → 답 → 새 마이그레이션 원문 → 답."""
    conn = connect_to("postgres")
    conn.autocommit = True
    cur = conn.cursor()
    schema = read(SCHEMA)
    cur.execute(SHIM)
    cur.execute(stmt_at(r"^create table if not exists transaction \(", schema))
    cur.execute("alter table transaction add column if not exists is_share boolean not null default false;"
                "create table mv_tx_floor_fix (tx_id text primary key, floor_no smallint);")
    cur.execute(fn_block(FN, read(OLD)))
    cur.execute(fn_block("api." + FN, schema))
    cur.execute("revoke all on function api.{0}(text) from public; grant execute on function api.{0}(text) to anon, authenticated;"
                .format(FN))
    data = rows(BIG, 1001) + rows(MID, 150)
    data += [("old-" + p[-1], p, "202312", 31, 999999, False) for p in (BIG, MID)]   # 번지가 공개되기 전 — 안 나온다
    data.sort(key=lambda r: r[0][::-1])                                              # 넣은 차례에 기대지 않게 섞는다
    cur.executemany("insert into transaction (tx_id, pnu, sigungu_code, contract_ym, contract_day, price_won, is_share, floor_no,"
                    " bld_area_m2, tx_type, main_use) values (%s, %s, '11680', %s, %s, %s, %s, 9, 10.3, '집합', '판매')", data)
    cur.execute("insert into mv_tx_floor_fix values ('1-22-1001', 3)")               # BIG 의 가장 최근 거래만 바른 층이 있다

    def ask(pnu):
        cur.execute("select * from api.{}(%s)".format(FN), (pnu,))
        return cur.fetchall()

    got = {"cur": cur, "before": {p: ask(p) for p in (BIG, MID, NONE)}}
    cur.execute(read(MIG))
    got["after"] = {p: ask(p) for p in (BIG, MID, NONE)}
    yield got
    conn.close()


def order(answer):
    return [r[4] for r in answer]


class TestRealRun:
    def test_천한_건_땅에서_최근_천_건만_차례대로_나온다(self, run):
        assert order(run["before"][BIG]) == list(range(1, 101))      # 앞 판 — 백 건에서 끊긴다(양성 대조)
        assert order(run["after"][BIG]) == list(range(1, 1001))

    def test_천_건이_안_되는_땅은_전부_나온다(self, run):
        assert len(run["before"][MID]) == 100
        assert order(run["after"][MID]) == list(range(1, 151))
        assert run["before"][NONE] == run["after"][NONE] == []

    def test_앞_백_건의_칸은_하나도_안_달라진다(self, run):
        for pnu in (BIG, MID):
            assert run["after"][pnu][:100] == run["before"][pnu]
        assert [r[0] for r in run["after"][BIG][:2]] == [3, 9]       # 바른 층이 있으면 그것, 없으면 신고된 층
        assert sum(r[7] for r in run["after"][BIG]) == 20            # 지분 거래도 지우지 않고 낸다

    def test_공개_롤은_쌍둥이만_부른다(self, run):
        import psycopg2
        cur = run["cur"]
        for role in ("anon", "authenticated"):
            for name, want in (("api." + FN, True), ("public." + FN, False)):
                cur.execute("select has_function_privilege(%s, %s, 'execute')", (role, name + "(text)"))
                assert cur.fetchone() == (want,), (role, name)
        cur.execute("set role anon")
        try:
            cur.execute("select count(*) from api.{}(%s)".format(FN), (BIG,))
            assert cur.fetchone() == (1000,)
            for sql in ("select * from public.{}('{}')".format(FN, BIG), "select 1 from public.transaction limit 1"):
                with pytest.raises(psycopg2.errors.InsufficientPrivilege):
                    cur.execute(sql)
        finally:
            cur.execute("reset role")
