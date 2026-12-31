# -*- coding: utf-8 -*-
"""구의 지하 거래 낱건 — 마이그레이션 2026-12-31d(list_sigungu_basement_tx)의 불변식 (결정 0051).

무엇을 막나
-----------
구 단가 칸은 지하 가운데값 대신 거래마다 점 하나를 찍고 「건물 N곳, M건」을 적는다. 이 함수의 조건이 요약표
(mv_sigungu_tx_stats)와 한 줄이라도 다르면 점 수와 건수가 **에러 없이** 갈린다. 땅 번호가 새어 나가는 것도 막는다.

여기서 보는 것
  1) 글자 — 시간 제한이 begin 앞 · 한 덩어리 · 정본과 글자 일치 · 요약표의 조건을 그대로 쓰나 · 권한 줄
  2) 로컬 PostgreSQL 이 있으면 표본 행을 넣고 마이그레이션 원문을 그대로 돌린다(없으면 건너뜀). 기대값은 손으로 적었다.

ⓘ 도우미는 형제 시험(test_tx_floor_fix_migration)에서 **복사**해 왔다(import 안 함 — 시험끼리 얽히면 한쪽 고장이 다른 쪽을 가린다).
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
MIG = os.path.join(ROOT, "supabase", "migrations", "2026-12-31d_basement_tx.sql")
FN = "list_sigungu_basement_tx"
STATS = "mv_sigungu_tx_stats"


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


def stats_block():
    return stmt_at(r"^create materialized view if not exists {} as".format(STATS), read(SCHEMA))


# ── 1) 글자 ────────────────────────────────────────────────────────────────


def test_시간_제한이_begin_앞이고_한_덩어리며_알림은_commit_뒤다():
    body = flat(read(MIG))
    marks = ["set lock_timeout = '2s';", "begin;", "create or replace function " + FN, "commit;", "notify pgrst, 'reload schema';"]
    at = [body.index(m) for m in marks]
    assert at == sorted(at)
    assert body.count("begin;") == body.count("commit;") == 1


@pytest.mark.parametrize("name", [FN, "api." + FN])
def test_정본과_글자가_같다(name):
    assert fn_block(name, read(MIG)) == fn_block(name, read(SCHEMA))


def test_comment_도_정본과_같다():
    head = r"^comment on function {}\(text\) is".format(FN)
    assert stmt_at(head, read(MIG)) == stmt_at(head, read(SCHEMA))


def test_요약표의_조건을_한_줄도_빠짐없이_쓴다():
    """창 조건만 표의 window_from 을 읽는 꼴로 바뀐다 — 나머지는 글자 그대로."""
    where = flat(stats_block()).split(" where ")[1].split(" group by ")[0]
    conds = where.split(" and ")
    assert len(conds) == 5 and conds[-1] == "t.contract_ym >= w.from_ym"
    mine = flat(fn_block(FN, read(SCHEMA)))
    for c in conds[:-1]:
        assert c in mine, c
    assert "t.contract_ym >= (select max(m.window_from) from {} m)::char(6)".format(STATS) in mine
    assert "now()" not in mine
    assert "left join mv_tx_floor_fix fx on fx.tx_id = t.tx_id" in mine
    assert "left join mv_tx_floor_fix fx on fx.tx_id = t.tx_id" in flat(stats_block())


@pytest.mark.parametrize("path", [MIG, SCHEMA], ids=os.path.basename)
def test_구_번호는_칸과_같은_꼴로_바꿔_견준다(path):
    """칸이 char(5)라 text 와 견주면 칸 쪽이 캐스트돼 색인(idx_tx_region)을 못 탄다 — 답은 같고 느려지기만 해서 실행 시험은 못 잡는다."""
    assert "where t.sigungu_code = {}.sigungu::char(5) and".format(FN) in flat(fn_block(FN, read(path)))


@pytest.mark.parametrize("path", [MIG, SCHEMA], ids=os.path.basename)
def test_원본은_닫고_쌍둥이만_연다(path):
    sql = flat(read(path))
    for name in (FN, "api." + FN):
        assert "revoke all on function {}(text) from public, anon, authenticated;".format(name) in sql
    assert "grant execute on function api.{}(text) to anon, authenticated;".format(FN) in sql
    assert "grant execute on function {}(text)".format(FN) not in sql
    assert "grant execute on function public.{}".format(FN) not in sql


# ── 2) 로컬 PostgreSQL ─────────────────────────────────────────────────────

GU, OTHER = "11680", "11650"
LAND_A, LAND_B, LAND_C = ("1168010100100010000", "1168010100100020000", "1168010100100030000")

# (거래, 땅, 신고 층, 바른 층(없으면 None), 달, 날, 면적, 고칠 칸) — 요약표를 구운 날은 2026-10-15 → 창은 202410 부터.
IN = [
    ("raw_minus", LAND_B, -1, None, "202610", 5, 10, {}),
    ("fixed_down", LAND_A, 1, -1, "202610", 5, 20, {}),          # 신고는 1층, 바른 층은 지하 1층
    ("no_day", LAND_B, -2, None, "202610", None, 10, {}),        # 날이 없으면 그 달의 맨 뒤
    ("no_land", None, -1, None, "202605", 1, 10, {}),            # 땅을 모른다 → 번호 없음
    ("window_edge", LAND_C, -1, None, "202410", 1, 10, {}),      # 창의 첫 달 — 지금 시각으로 다시 세면 빠진다
]
OUT = [                                                              # 하나씩만 어긴다
    ("too_old", LAND_A, -1, None, "202409", 1, 10, {}),
    ("other_gu", LAND_A, -1, None, "202610", 1, 10, {"sigungu_code": OTHER}),
    ("whole_building", LAND_A, -1, None, "202610", 1, 10, {"tx_type": "일반"}),
    ("no_unit_price", LAND_A, -1, None, "202610", 1, None, {}),
    ("share", LAND_A, -1, None, "202610", 1, 10, {"is_share": True}),
    ("office", LAND_A, -1, None, "202610", 1, 10, {"main_use": "업무"}),
    ("fixed_up", LAND_A, -1, 2, "202610", 1, 10, {}),            # 신고는 지하, 바른 층은 2층
    ("ground", LAND_A, 1, None, "202610", 1, 10, {}),
    ("unknown", LAND_A, None, None, "202610", 1, 10, {}),
]


def shim():
    """적용 전 창고 흉내 — 요약표 정의는 정본 글자 그대로, 「지금」만 2026-10-15 로 못 박는다."""
    schema = read(SCHEMA)
    stats = stats_block()
    assert stats.count("now()") == 1
    return "\n".join(["""
do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'anon') then create role anon; end if;
  if not exists (select 1 from pg_roles where rolname = 'authenticated') then create role authenticated; end if;
end $$;
create schema api;
grant usage on schema api, public to anon, authenticated;
create table fix_src (tx_id text, floor_no smallint);
create materialized view mv_tx_floor_fix as select tx_id, floor_no from fix_src;
revoke all on mv_tx_floor_fix from public, anon, authenticated;
""",
                      stmt_at(r"^create table if not exists transaction \(", schema),
                      "alter table transaction add column if not exists is_share boolean not null default false;",
                      fn_block("price_use_group_nm", schema),
                      stats.replace("now()", "'2026-10-15 12:00+09'::timestamptz")])


def put(cur, rows):
    for tx, pnu, floor, fixed, ym, day, area, over in rows:
        v = dict({"tx_id": tx, "pnu": pnu, "sigungu_code": GU, "floor_no": floor, "bld_area_m2": area,
                  "price_won": 100000000, "contract_ym": ym, "contract_day": day, "tx_type": "집합",
                  "main_use": "판매", "is_share": False}, **over)
        cur.execute("insert into transaction ({}) values ({})".format(
            ", ".join(v), ", ".join(["%s"] * len(v))), list(v.values()))
        if fixed is not None:
            cur.execute("insert into fix_src values (%s, %s)", (tx, fixed))
    cur.execute("refresh materialized view mv_tx_floor_fix; refresh materialized view {};".format(STATS))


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
def new_db(pg_port):
    import psycopg2
    conns = []

    def connect(db):
        last = None
        for _ in range(30):
            try:
                conn = psycopg2.connect(host="127.0.0.1", port=pg_port, user="postgres", dbname=db)
                conn.autocommit = True
                conns.append(conn)
                return conn
            except psycopg2.OperationalError as exc:
                last = exc
                time.sleep(0.5)
        raise AssertionError("로컬 PostgreSQL 에 못 붙었다: {}".format(last))

    root = connect("postgres").cursor()

    def make(name, rows=()):
        root.execute("create database {}".format(name))
        cur = connect(name).cursor()
        cur.execute(shim())
        put(cur, rows)
        cur.execute(read(MIG))      # 마이그레이션 원문 그대로(set · begin … commit · notify)
        return cur

    yield make
    for conn in conns:
        conn.close()


@pytest.fixture(scope="module")
def db(new_db):
    return new_db("main_run", IN + OUT)


def rows(cur, gu=GU):
    cur.execute("select * from api.{}(%s)".format(FN), (gu,))
    return cur.fetchall()


class TestRealRun:
    def test_조건에_드는_다섯_줄만_최신순으로_온다(self, db):
        got = [(r[0], r[1], float(r[2]), r[3], float(r[4])) for r in rows(db)]
        assert got == [
            (-1, "202610", 20.0, 100000000, 5000000.0),       # fixed_down — 같은 날이면 거래 번호 차례
            (-1, "202610", 10.0, 100000000, 10000000.0),      # raw_minus
            (-2, "202610", 10.0, 100000000, 10000000.0),      # no_day
            (-1, "202605", 10.0, 100000000, 10000000.0),      # no_land
            (-1, "202410", 10.0, 100000000, 10000000.0),      # window_edge
        ]

    def test_건물_번호는_같은_땅이면_같고_모르는_땅은_비어_있다(self, db):
        assert [r[5] for r in rows(db)] == [1, 2, 2, None, 3]

    def test_지하_건수가_요약표와_같다(self, db):
        db.execute("select sigungu_code, n from {} where floor_band = '지하' order by 1".format(STATS))
        assert db.fetchall() == [(OTHER, 1), (GU, 5)]
        assert len(rows(db)) == 5 and len(rows(db, OTHER)) == 1

    def test_나가는_칸은_여섯이고_땅_번호가_없다(self, db):
        db.execute("select * from api.{}(%s)".format(FN), (GU,))
        assert [c[0] for c in db.description] == [
            "floor_no", "contract_ym", "bld_area_m2", "price_won", "unit_price", "building_no"]
        text = repr(db.fetchall())
        assert "11680101" not in text and "raw_minus" not in text

    def test_공개_롤은_쌍둥이만_부른다(self, db):
        import psycopg2
        for role in ("anon", "authenticated"):
            for name, want in (("api." + FN, True), ("public." + FN, False)):
                db.execute("select has_function_privilege(%s, %s, 'execute')", (role, name + "(text)"))
                assert db.fetchone() == (want,), (role, name)
        db.execute("set role anon")
        try:
            assert len(rows(db)) == 5
            with pytest.raises(psycopg2.errors.InsufficientPrivilege):
                db.execute("select * from public.{}('11680')".format(FN))
        finally:
            db.execute("reset role")

    def test_모르는_구와_빈_창고는_빈_답이다(self, db, new_db):
        assert rows(db, "99999") == []
        assert rows(new_db("empty_run")) == []

    def test_백_줄에서_끊고_번호는_남은_줄_안에서_매긴다(self, new_db):
        """오래된 30건(땅 A)은 잘려 나간다 → 남은 두 땅이 1·2 번이다(자르기 전에 매기면 2·3 이 된다)."""
        many = [("t%03d" % i, LAND_A if i < 30 else (LAND_B if i % 2 else LAND_C), -1, None,
                 "202501" if i < 30 else "202601", 1, 10, {}) for i in range(130)]
        got = rows(new_db("cap_run", many))
        assert len(got) == 100
        assert {r[1] for r in got} == {"202601"}
        assert {r[5] for r in got} == {1, 2}

    def test_한_번_더_돌려도_같고_머리말의_되돌리기가_둘_다_지운다(self, new_db):
        cur = new_db("again_run", IN)
        before = rows(cur)
        cur.execute(read(MIG))
        assert rows(cur) == before and len(before) == 5
        drops = re.findall(r"drop function if exists [\w.]+\(text\)", read(MIG))
        assert len(drops) == 2
        cur.execute("begin; {}; {}; commit;".format(*drops))
        cur.execute("select count(*) from pg_proc where proname = %s", (FN,))
        assert cur.fetchone() == (0,)
