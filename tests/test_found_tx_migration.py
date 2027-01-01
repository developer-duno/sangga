# -*- coding: utf-8 -*-
"""마이그레이션 2027-01-02a_found_tx.sql(되찾은 옛 거래)의 불변식.

  ① 글자 — 정본(schema.sql)과 글자 일치 · 한 덩어리(lock_timeout 이 begin 앞 · notify 가 commit 뒤) · 새 객체만 ·
     공개키에는 api 쌍둥이만 열림 · `::char(19)`
  ② 로컬 PostgreSQL 이 있으면(없으면 건너뜀 · CI 도) 마이그 파일을 통째로 돌리고 적재기의 진짜 SQL 을 psql 로 넣은 뒤
     anon 으로 함수를 불러 본다 — 빈 땅 · 가린 땅 · 차례 · 적재 뒤에도 가린 땅은 안 나옴 · 줄 수가 크게 줄면 통째 되돌림.

ⓘ 도우미는 형제 시험에서 복사해 왔다(시험 파일끼리 import 하지 않는 레포 관습). 값은 전부 지어냈다.
"""

import csv
import hashlib
import io
import json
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
MIG = os.path.join(ROOT, "supabase", "migrations", "2027-01-02a_found_tx.sql")
SCHEMA = os.path.join(ROOT, "supabase", "schema.sql")
for _p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "scripts", "collectors")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import load_found_tx as L  # noqa: E402
import post_load  # noqa: E402

TABLES = ("tx_found", "tx_found_hidden", "tx_found_release")
FN = "get_parcel_found_txs"


def read(path):
    with io.open(path, encoding="utf-8") as f:
        return f.read().replace("\r\n", "\n")


def statements(sql):
    return "\n".join(ln for ln in sql.splitlines() if not ln.lstrip().startswith("--"))


@pytest.fixture(scope="module")
def mig():
    return read(MIG)


# ── ① 글자 ───────────────────────────────────────────────────────────────────


def test_body_is_the_schema_letter_for_letter(mig):
    """begin 과 commit 사이 전부(표 · 색인 · comment · 권한 · 함수 머리와 본문)가 정본에 그대로 한 번 있다."""
    body = mig[mig.index("\nbegin;\n") + len("\nbegin;\n"):mig.index("\ncommit;\n")].strip()
    assert body.count("create table") == 3 and body.count("create or replace function") == 2      # 헛초록 방지
    assert read(SCHEMA).count(body) == 1


def test_settings_before_begin_and_notify_after_commit(mig):
    code = statements(mig)
    at = [code.index(s) for s in ("set lock_timeout = '5s';", "\nbegin;\n", "\ncommit;\n", "notify pgrst")]
    assert at == sorted(at)
    assert code.count("begin;") == 1 and code.count("commit;") == 1


def test_only_new_objects(mig):
    code = statements(mig)
    assert not re.search(r"(?im)^\s*(?:drop|insert|update|delete|truncate)\b", code)
    assert re.findall(r"(?im)^alter\s+table\s+(\w+)\s+(.*);", code) == [
        (t, "enable row level security") for t in TABLES]


def test_only_the_api_twin_is_granted(mig):
    code = statements(mig)
    assert re.findall(r"(?im)^grant\b.*", code) == [
        "grant execute on function api.get_parcel_found_txs(text) to anon, authenticated;"]
    for name in ("function " + FN + "(text)", "function api." + FN + "(text)") + TABLES:
        assert "revoke all on {} from public, anon, authenticated;".format(name) in code, name


def test_land_number_is_cast_everywhere(mig):
    """⛔ 캐스트를 지우면 에러 없이 색인만 죽는다 — 두 자리 다."""
    body = statements(mig).split("$$")[1]
    assert len(re.findall(r"pnu\s*=\s*get_parcel_found_txs\.pnu::char\(19\)", body)) == 2
    assert len(re.findall(r"get_parcel_found_txs\.pnu", body)) == 2


def test_post_load_lists():
    assert "api." + FN in post_load.ANON_CALLABLE_ALLOWLIST and "public." + FN not in post_load.ANON_CALLABLE_ALLOWLIST
    assert "tx_found" in post_load.ANALYZE_TABLES


def test_no_banned_words(mig):
    for w in ("적정가격", "적정가", "감정가", "평가액", "가치평가"):
        assert w not in mig


# ── ② 진짜 창고 ──────────────────────────────────────────────────────────────

PA, PB, PC, NONE = ("1199910100104120000", "1199910100104550000", "3099910100100070001", "1199910100199990000")
# 결과표 줄(found_id 는 매길 때) — 같은 날 둘 · 날 모름 · 통째와 칸 · 다른 땅.
ROWS = (
    (PA, "whole", "202612", "29", "500.00", "200.00", "4300000000"),
    (PA, "whole", "201905", "3", "500.00", "", "2100000000"),
    (PA, "unit", "202312", "20", "33.10", "", "265000000"),
    (PA, "unit", "202312", "20", "40.00", "", "300000000"),
    (PA, "unit", "202312", "2", "33.10", "", "264000000"),
    (PA, "unit", "202312", "", "33.10", "", "263000000"),
    (PA, "unit", "200601", "31", "33.10", "", "90000000"),
    (PB, "unit", "201001", "5", "12.00", "", "50000000"),
) + tuple((PC, "unit", "2011%02d" % m, "1", "10.00", "", "10000000") for m in range(1, 13))
EMPTY = {"whole": [], "unit": []}


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    psycopg2 = pytest.importorskip("psycopg2")
    initdb, pg_ctl = shutil.which("initdb"), shutil.which("pg_ctl")
    if not initdb or not pg_ctl or not shutil.which("psql"):
        pytest.skip("로컬 PostgreSQL 이 없다 — CI 는 글자(①)만 본다")
    data = str(tmp_path_factory.mktemp("pgdata"))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    subprocess.run([initdb, "-D", data, "-U", "postgres", "-A", "trust", "-E", "UTF8", "--no-locale"],
                   check=True, capture_output=True)
    # ⛔ capture_output 금지 — 서버 자식이 파이프를 물려받아 run() 이 끝없이 기다린다(Windows 실측).
    subprocess.run([pg_ctl, "-D", data, "-l", os.path.join(data, "log.txt"), "-w", "-t", "60", "-o",
                    "-p {} -c listen_addresses=127.0.0.1".format(port), "start"], check=True,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    try:
        conn = None
        for _ in range(30):
            try:
                conn = psycopg2.connect(host="127.0.0.1", port=port, user="postgres", dbname="postgres")
                break
            except psycopg2.OperationalError:
                time.sleep(0.5)
        assert conn is not None, "로컬 PostgreSQL 에 못 붙었다"
        conn.autocommit = True
        yield conn, port
        conn.close()
    finally:
        subprocess.run([pg_ctl, "-D", data, "-m", "fast", "-w", "stop"], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)


@pytest.fixture
def store(pg, tmp_path, monkeypatch):
    """마이그만 들어간 새 판. Supabase 처럼 새 표·함수가 anon 에게 저절로 열리는 기본 권한을 깔아 둔다."""
    conn, port = pg
    cur = conn.cursor()
    cur.execute("reset role; drop schema if exists api cascade; drop schema public cascade; create schema public;"
                "drop owned by anon, authenticated;" if _role_exists(cur) else
                "create role anon; create role authenticated;")
    cur.execute("create schema if not exists api; grant usage on schema public, api to anon, authenticated;"
                "alter default privileges grant all on tables to anon, authenticated;"
                "alter default privileges grant execute on functions to anon, authenticated;")
    cur.execute(read(MIG))
    monkeypatch.setattr(post_load.dbx, "parts",
                        lambda: (["-h", "127.0.0.1", "-p", str(port), "-U", "postgres", "-d", "postgres"], ""))
    monkeypatch.setitem(sys.modules, "dbx", post_load.dbx)

    def load(rows=ROWS, last_ym="202612"):
        """적재기 main 을 그대로 — 진짜 psql 과 \\copy 를 지난다."""
        path = tmp_path / "20270102.csv"
        with io.open(path, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(L.OUT_COLUMNS)
            w.writerows((i,) + r for i, r in enumerate(rows, 1))
        kinds = [r[1] for r in rows]
        (tmp_path / "20270102.meta.json").write_text(json.dumps({
            "built_on": "2027-01-02", "last_ym": last_ym, "rows": len(rows), "whole": kinds.count("whole"),
            "unit": kinds.count("unit"), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "score": {"scored": 10000, "right": 10000}}), encoding="utf-8")
        return L.main(["--csv", str(path)])

    def call(pnu):
        cur.execute("set role anon")
        try:
            cur.execute("select api.get_parcel_found_txs(%s)", (pnu,))
            return cur.fetchone()[0]
        finally:
            cur.execute("reset role")
    store = type("Store", (), {"cur": cur, "load": staticmethod(load), "call": staticmethod(call)})
    return store


def _role_exists(cur):
    cur.execute("select count(*) from pg_roles where rolname = 'anon'")
    return cur.fetchone()[0] == 1


def count(store, table="tx_found"):
    store.cur.execute("select count(*) from " + table)
    return store.cur.fetchone()[0]


def test_before_any_load_last_ym_is_null(store):
    assert store.call(PA) == dict(EMPTY, last_ym=None)


def test_answer_shape_order_and_values(store):
    assert store.load() == 0
    assert store.call(PA) == {
        "last_ym": "202612",
        "whole": [{"ym": "202612", "day": 29, "area": 500, "land": 200, "price": 4300000000},
                  {"ym": "201905", "day": 3, "area": 500, "land": None, "price": 2100000000}],
        "unit": [{"ym": "202312", "day": 20, "area": 33.1, "price": 265000000},
                 {"ym": "202312", "day": 20, "area": 40, "price": 300000000},
                 {"ym": "202312", "day": 2, "area": 33.1, "price": 264000000},
                 {"ym": "202312", "day": None, "area": 33.1, "price": 263000000},
                 {"ym": "200601", "day": 31, "area": 33.1, "price": 90000000}]}


@pytest.mark.parametrize("pnu", [NONE, "", None, "1199910100"])
def test_unknown_land_is_two_empty_lists(store, pnu):
    store.load()
    assert store.call(pnu) == dict(EMPTY, last_ym="202612")


def test_hidden_land_stays_hidden_after_the_next_load(store):
    store.load()
    store.cur.execute("insert into tx_found_hidden (pnu, note) values (%s, 'test')", (PA,))
    assert store.call(PA) == dict(EMPTY, last_ym="202612")
    assert store.load() == 0
    assert count(store, "tx_found_hidden") == 1
    assert store.call(PA) == dict(EMPTY, last_ym="202612")
    assert len(store.call(PB)["unit"]) == 1            # 다른 땅은 그대로 나온다


def test_reload_replaces_everything(store):
    store.load()
    changed = ((PA, "whole", "201905", "3", "500.00", "", "2200000000"),) + ROWS[1:-1]
    assert store.load(changed, last_ym="202701") == 0
    assert count(store) == len(ROWS) - 1
    assert [w["ym"] for w in store.call(PA)["whole"]] == ["201905", "201905"]
    assert store.call(PA)["last_ym"] == "202701"


def mixed(whole, unit):
    return ((PB, "whole", "201001", "5", "12.00", "", "50000000"),) * whole + ROWS[7:8] * unit


@pytest.mark.parametrize("whole,unit,ok", [
    (9, 18, True),          # 둘 다 딱 10%
    (8, 40, False),         # 통째만 크게 줄었다 — 합은 오히려 늘었다
    (40, 17, False),        # 칸만 크게 줄었다
    (0, 20, False),         # 통째가 사라졌다
])
def test_shrinking_more_than_ten_percent_in_either_kind_rolls_back(store, whole, unit, ok):
    assert store.load(mixed(10, 20)) == 0
    assert (store.load(mixed(whole, unit), last_ym="202701") == 0) is ok
    assert count(store) == (whole + unit if ok else 30)
    assert store.call(PA)["last_ym"] == ("202701" if ok else "202612")


def test_row_count_must_match_the_result_file(store, tmp_path):
    """csv 가 중간에서 잘린 채 올라가면 통째로 되돌린다 — 적재기가 센 줄 수와 창고에 오른 줄 수를 견준다."""
    store.load()
    sql = L.build_sql(str(tmp_path / "20270102.csv"), len(ROWS) + 1, {"last_ym": "202701", "built_on": "2027-01-02"})
    assert post_load.dbx.run_sql(sql) != 0
    assert count(store) == len(ROWS) and store.call(PA)["last_ym"] == "202612"


def until_waiting(cur):
    """적재가 다른 자물쇠 앞에서 기다리기 시작할 때까지."""
    for _ in range(100):
        cur.execute("select count(*) from pg_stat_activity where wait_event_type = 'Lock' and application_name = 'psql'")
        if cur.fetchone()[0]:
            return
        time.sleep(0.05)
    raise AssertionError("적재가 기다리는 자리까지 오지 않았다")


@pytest.fixture
def other(pg):
    """다른 접속 하나 — 자물쇠를 쥐고 있는 쪽."""
    import psycopg2
    conn = psycopg2.connect(host="127.0.0.1", port=pg[1], user="postgres", dbname="postgres")
    yield conn
    conn.close()


def test_a_visitor_during_the_load_gets_the_old_answer(store, other):
    """표를 갈아 끼운 뒤(표지 줄 앞에서 멈춰 세움) 부른 손님도 기다리지 않고 옛 답을 받는다."""
    store.load()
    old = store.call(PA)
    other.cursor().execute("select 1 from tx_found_release for update")
    got = []
    t = threading.Thread(target=lambda: got.append(store.load(ROWS[:1] + ROWS[:-1], last_ym="202701")))
    t.start()
    try:
        until_waiting(store.cur)
        store.cur.execute("set statement_timeout = '2s'")
        assert store.call(PA) == old
    finally:
        store.cur.execute("set statement_timeout = 0")
        other.rollback()
        t.join(30)
    assert got == [0]
    assert len(store.call(PA)["whole"]) == 3 and store.call(PA)["last_ym"] == "202701"


def test_the_load_does_not_wait_forever_for_a_lock(store, other):
    store.load()
    other.cursor().execute("lock table tx_found in share mode")
    got = []
    t = threading.Thread(target=lambda: got.append(store.load(last_ym="202701")))
    t.start()
    t.join(12)                                     # 기다리는 한도는 5초
    alive = t.is_alive()
    other.rollback()
    t.join(30)
    assert not alive and got != [0]
    assert store.call(PA)["last_ym"] == "202612"


@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_public_roles_cannot_touch_the_tables(store, table, role):
    store.cur.execute("select " + " or ".join(
        "has_table_privilege('{}', '{}', '{}')".format(role, table, p)
        for p in ("select", "insert", "update", "delete", "truncate")))
    assert store.cur.fetchone()[0] is False


def test_public_roles_can_call_only_the_api_twin(store):
    store.cur.execute("select has_function_privilege('anon', 'public.get_parcel_found_txs(text)', 'execute'), "
                      "has_function_privilege('anon', 'api.get_parcel_found_txs(text)', 'execute')")
    assert store.cur.fetchone() == (False, True)


@pytest.mark.parametrize("bad", [
    "(99, '{p}', 'unit', '202401', 1, 10, null, 1)",        # 칸은 202312 까지
    "(99, '{p}', 'part', '202001', 1, 10, null, 1)",
    "(99, '{p}', 'whole', '202013', 1, 10, null, 1)",
    "(99, '{p}', 'whole', '202001', 1, 10, null, 0)",
])
def test_table_checks_refuse(store, bad):
    with pytest.raises(Exception, match="check constraint"):
        store.cur.execute("insert into tx_found values " + bad.format(p=PA))


def test_big_land_uses_the_index(store):
    """함수 본문을 그대로 꺼내 계획을 본다 — 캐스트가 살아 있으면 땅 색인, 없으면 통째 훑기."""
    store.cur.execute("insert into tx_found select g, lpad((g / 5)::text, 19, '1'), 'whole', '202001', 1, 10, null, 1 "
                      "from generate_series(1, 50000) g; analyze tx_found")
    body = statements(read(MIG)).split("$$")[1].strip().rstrip(";")
    probe = body.replace("get_parcel_found_txs.pnu", "'{}'::text".format(PA))

    def plan(sql):
        store.cur.execute("explain " + sql)
        return "\n".join(r[0] for r in store.cur.fetchall())
    assert "idx_tx_found_pnu" in plan(probe)
    assert "idx_tx_found_pnu" not in plan(probe.replace("::char(19)", ""))       # 양성 대조


def test_post_load_line_reads_the_real_tables(store, capsys):
    post_load.report_found_tx_release()
    assert "[주의] 되찾은 옛 거래 표지 없음" in capsys.readouterr().out
    store.load()
    capsys.readouterr()
    post_load.report_found_tx_release()
    assert capsys.readouterr().out.strip() == "[정상] 되찾은 옛 거래 — 202612 까지 · 줄 20 · 빌드 2027-01-02"
    store.cur.execute("delete from tx_found where found_id = 1")
    post_load.report_found_tx_release()
    assert capsys.readouterr().out.startswith("[주의] 되찾은 옛 거래 표지의 줄 수 20 ≠ 실제 19")
