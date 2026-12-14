# -*- coding: utf-8 -*-
"""마이그레이션 2026-12-14a(상권 임대 동향 — 한 상권·한 종류의 낡은 조사구역 줄 빼기 · #422 보완)의 불변식.

왜
--
부동산원이 2026Q3 에 오피스 상권을 다시 나눠 옛 이름(`서울>여의도마포>여의도`)은 2026Q2 에서 멈추고 새 이름
(`서울>여의도지역>여의도`)이 이어 간다. #422 짝 표가 한 상권에 옛·새 이름을 둘 다 이으면, (조사구역, 종류)마다 최신
줄을 고르던 옛 함수는 그 상권의 오피스 줄을 **둘**(옛 2분기 + 새 3분기) 내고 화면 날짜 줄에 「(오피스 2026년 2분기)」가
남는다. 12-14a 는 (상권, 종류)마다 그 상권 줄들의 최신 분기보다 낡은 줄을 뺀다.

무엇을 막나
-----------
  1) 정본(schema.sql)과 12-14a 의 글자가 갈린다 — `create or replace` 는 머리 속성을 새 정의로 덮어쓰고 드리프트 가드
     (test_schema_function_drift.py)는 `$$` 안 본문만 본다(CLAUDE.md ⛔ 2026-10-01a). 그래서 함수 머리·본문·comment·
     revoke·api 쌍둥이·grant 덩어리를 **통째로** 글자 대조한다.
  2) 덩어리 순서 — `set lock_timeout` 이 `begin;` 앞 · 함수가 begin/commit 안 · `notify pgrst` 는 commit 뒤 · drop 0
     (서명·돌려주는 칸이 그대로라 지울 까닭이 없다 — 지우면 끊긴 사이 임대 카드가 사라진다).
  3) 본문이 층별효용비율을 내보낸다(결정 0024) — 별표·json 통째 싣기 포함.
  4) (로컬 PostgreSQL 이 있으면) 옛 판(2026-10-04a 의 함수 덩어리 그대로) 위에 12-14a 를 **파일 통째로** 적용해 실제
     줄을 본다 — 고치기 전에는 오피스 줄이 둘(결함 재현) · 고친 뒤에는
       A. 같은 상권·같은 종류의 낡은 줄은 빠진다(여의도 오피스 = 새 이름 3분기 한 줄 · 상가 종류는 옛 이름 그대로)
       B. 옛 이름 하나뿐인 상권은 2분기 줄이 그대로 남는다(강남대로 — 짝 못 지은 곳)
       C. 같은 최신 분기의 두 조사구역 줄은 둘 다 남는다(서로 다른 조사구역의 값 — 함수 머리 주석 ⚠️)
       D. 한 필지가 든 **다른 상권**의 줄은 서로를 지우지 않는다(넓은 상권이 옛 이름만 이으면 그 상권엔 2분기 줄)

ⓘ 탐지는 이 파일 안의 작은 함수로 빼서 가드 본체와 양성 대조가 **같은 함수**를 지난다(CLAUDE.md ⛔ 2026-10-02 #190).
ⓘ 로컬 PostgreSQL 도우미·흉내 판은 형제 tests/test_rent_stat_history_migration.py 에서 복사해 왔다.
⚠️ 한계: 라이브에 적용됐는지는 못 본다(CI 에 DB 가 없다 — CI 는 1~3 만). 적용 뒤 확인 = 마이그레이션 머리말.
"""

import glob
import os
import re
import shutil
import socket
import subprocess
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MIG_DIR = os.path.join(ROOT, "supabase", "migrations")
# 적용 날이 바뀌면 메인이 적용 전에 파일 이름을 바꾸므로 이름 끝으로 찾는다(형제 관습).
MIGRATION = (sorted(glob.glob(os.path.join(MIG_DIR, "*_rent_stats_newest_quarter.sql")))
             or [os.path.join(MIG_DIR, "(없음)_rent_stats_newest_quarter.sql")])[-1]
OLD = os.path.join(MIG_DIR, "2026-10-04a_rent_floor_rent.sql")
SCHEMA = os.path.join(ROOT, "supabase", "schema.sql")

START = "create or replace function list_rent_stats(p_pnu text)\n"
END = "grant execute on function api.list_rent_stats(text) to anon, authenticated;\n"


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read().replace("\r\n", "\n")


@pytest.fixture(scope="module")
def mig():
    return read(MIGRATION)


@pytest.fixture(scope="module")
def schema():
    return read(SCHEMA)


# ── 탐지 함수 (본체와 양성 대조가 같은 함수를 지난다) ─────────────────────────


def section(sql):
    """`create or replace function list_rent_stats(p_pnu text)` 줄부터 api 쌍둥이 grant 줄까지(머리·본문·comment·
    revoke·api 쌍둥이·grant). 시작 줄이 한 번이 아니면 None — 두 번이면 어느 쪽이 실제 동작인지 글자로 못 정한다."""
    if sql.count(START) != 1:
        return None
    s = sql.index(START)
    e = sql.find(END, s)
    return None if e < 0 else sql[s:e + len(END)]


def statements(sql):
    """줄 전체 주석(`--` 로 시작하는 줄)을 걷은 실제 문장 — 주석으로 죽인 문장을 "있다"로 세지 않는다."""
    return "\n".join(ln for ln in sql.splitlines() if not ln.lstrip().startswith("--"))


def code_only(text):
    """줄 끝 주석까지 걷는다(작은따옴표 글 안의 `--` 도 자른다 — 이 본문에는 그런 글이 없다)."""
    text = re.sub(r"(?s)/\*.*?\*/", "", text)
    return "\n".join(re.sub(r"--.*$", "", ln) for ln in text.splitlines())


def public_body(sql):
    m = re.search(r"(?s)" + re.escape(START) + r".*?\$\$(.*?)\$\$\s*;", sql)
    return m.group(1) if m else None


def ratio_leaks(body):
    """형제 test_rent_floor_migration.ratio_leaks 와 같은 잣대 — 효용비율 이름 · 별표 · json 통째."""
    code = code_only(body or "")
    found = []
    if re.search(r"(?i)floor_util_ratio", code):
        found.append("floor_util_ratio")
    if re.search(r"\b\w+\s*\.\s*\*", code):
        found.append("줄 통째(별표)")
    if re.search(r"(?i)\b(?:to_jsonb|row_to_json|to_json)\s*\(", code):
        found.append("줄을 json 으로 통째")
    return found


def order_problems(sql):
    """set lock_timeout → begin → 함수 → commit → notify 순서 · drop 0. 문제 목록을 돌려준다."""
    code = statements(sql)

    def pos(pat):
        m = re.search(pat, code)
        return m.start() if m else -1

    lock, begin = pos(r"(?im)^set\s+lock_timeout\b"), pos(r"(?im)^begin\s*;")
    fn, commit = pos(r"(?im)^create\s+or\s+replace\s+function\s+list_rent_stats\s*\("), pos(r"(?im)^commit\s*;")
    notify = pos(r"(?im)^notify\s+pgrst\b")
    bad = []
    if min(lock, begin, fn, commit, notify) < 0:
        bad.append("빠진 문장")
    elif not lock < begin < fn < commit < notify:
        bad.append("순서")
    if re.search(r"(?im)^\s*drop\b", code):
        bad.append("drop")
    return bad


# ── 1) 정본 글자 대조 ────────────────────────────────────────────────────────


class TestMirror:
    def test_section_matches_the_schema(self, mig, schema):
        """머리·본문·comment·revoke·api 쌍둥이·grant 가 정본과 글자 그대로."""
        ms, ss = section(mig), section(schema)
        assert ms is not None and ss is not None, "덩어리를 못 찾았습니다 — 탐지가 헛돌면 대조가 통째로 무의미합니다"
        assert ms == ss, "12-14a 의 list_rent_stats 덩어리가 정본과 글자가 다릅니다"

    def test_section_detector_sees_a_one_letter_change(self, schema):
        """양성 대조 — 본문 한 글자(흔한 꼴) · comment 한 글자 · grant 한 줄 빠짐(변형)이면 갈라진다."""
        good = section(schema)
        for old, new in (("where j.quarter = j.newest_quarter", "where j.quarter >= j.newest_quarter"),
                         ("낡은 줄을 내지 않는다(2026-12-14a", "낡은 줄을 내지 않는다(2026-12-14b"),
                         (END, "")):
            assert old in schema
            assert section(schema.replace(old, new, 1)) != good, old

    def test_section_detector_refuses_two_definitions(self, schema):
        assert section(schema + "\n" + START) is None

    def test_the_comment_says_the_new_rule(self, mig):
        m = re.search(r"(?ms)^comment\s+on\s+function\s+list_rent_stats\s*\(\s*text\s*\)\s+is.*?';\s*$", mig)
        assert m, "comment on function 을 못 찾았습니다"
        assert "최신 분기보다 낡은 줄을 내지 않는다" in m.group(0)
        assert "같은 최신 분기의 여러 조사구역 줄은 다 낸다" in m.group(0)

    def test_signature_and_columns_are_unchanged(self, mig):
        """서명·돌려주는 칸이 10-04a 그대로 — 임대 카드와 세 잣대가 그 응답을 나눠 쓴다."""
        old = read(OLD)

        def head(sql):
            s = sql.index(START)
            return sql[s:sql.index("$$", s)]

        assert head(mig) == head(old)


# ── 2) 순서 · 3) 효용비율 ─────────────────────────────────────────────────────


class TestShape:
    def test_order(self, mig):
        assert order_problems(mig) == []

    @pytest.mark.parametrize("mutate, want", [
        (lambda s: s.replace("begin;\n", "", 1), "빠진 문장"),
        (lambda s: s.replace("notify pgrst, 'reload schema';\n", "", 1).replace("begin;\n",
                                                                                "notify pgrst, 'reload schema';\nbegin;\n", 1),
         "순서"),
        (lambda s: s.replace("begin;\n", "begin;\ndrop function if exists api.list_rent_stats(text);\n", 1), "drop"),
    ], ids=["begin_없음", "notify_앞", "drop"])
    def test_order_detector_catches_mutations(self, mig, mutate, want):
        assert want in order_problems(mutate(mig))

    def test_order_detector_ignores_a_commented_drop(self, mig):
        assert order_problems(mig.replace("begin;\n", "begin;\n-- drop function x(text);\n", 1)) == []

    @pytest.mark.parametrize("which", ("mig", "schema"))
    def test_no_ratio_leak(self, mig, schema, which):
        body = public_body(mig if which == "mig" else schema)
        assert body is not None
        assert ratio_leaks(body) == []

    @pytest.mark.parametrize("bad", ["select j.* from joined j", "select floor_util_ratio from rent_stat",
                                     "select to_jsonb(r) from rent_stat r"])
    def test_ratio_leak_detector_catches_shapes(self, bad):
        assert ratio_leaks(bad)


# ── 4) 실제 적용 (로컬 PostgreSQL 이 있을 때만) ───────────────────────────────

SHIM = """
create schema api;
do $do$ begin
  if not exists (select from pg_roles where rolname = 'anon') then create role anon; end if;
  if not exists (select from pg_roles where rolname = 'authenticated') then create role authenticated; end if;
end $do$;
create table parcel (pnu char(19) primary key, geom text);
create table district (district_id text primary key, district_nm text, area_m2 numeric, geom text);
create table district_rone_map (district_id text, rone_region_nm text, primary key (district_id, rone_region_nm));
create table rent_stat (
  quarter char(6) not null,
  region_code text not null,
  region_nm text,
  bld_type text not null,
  vacancy_rate numeric(5,2),
  rent_per_m2 numeric(10,2),
  yield_rate numeric(5,2),
  conversion_rate numeric(5,2),
  rent_price_index numeric(8,2),
  floor_util_ratio jsonb,
  floor_rent jsonb,
  income_yield_rate numeric(5,2),
  primary key (quarter, region_code, bld_type)
);
-- 흉내 낸 공간 판정: 점 이름이 도형 글자 안에 '|이름|' 꼴로 들어 있으면 담긴 것(형제 시험과 같은 꼴).
create function st_contains(poly text, pt text) returns boolean language sql immutable
  as 'select position(''|'' || pt || ''|'' in poly) > 0';
"""

OLD_Y, NEW_Y = "서울>여의도마포>여의도", "서울>여의도지역>여의도"
GANG = "서울>강남>강남대로"
PNU_YEO = "1156011000100010000"   # 좁은 상권 D_YEO(옛·새 이름 둘) · 넓은 상권 D_WIDE(옛 이름만) 둘 다에 든다
PNU_GANG = "1168010100100010000"  # 상권 D_GANG(옛 이름 하나뿐 — 짝 못 지은 곳)
PNU_TWO = "1111010100100010000"   # 상권 D_TWO(같은 3분기의 두 조사구역 RA·RB)

FIXTURE = """
insert into parcel values ('{yeo}', 'A'), ('{gang}', 'B'), ('{two}', 'C');
insert into district values
  ('D_YEO', '여의도', 100, '|A|'), ('D_WIDE', '여의도넓은', 900, '|A|'),
  ('D_GANG', '강남대로', 100, '|B|'), ('D_TWO', '두구역', 100, '|C|');
insert into district_rone_map values
  ('D_YEO', '{old_y}'), ('D_YEO', '{new_y}'), ('D_WIDE', '{old_y}'), ('D_GANG', '{gang_nm}'),
  ('D_TWO', 'RA'), ('D_TWO', 'RB');
insert into rent_stat (quarter, region_code, region_nm, bld_type, vacancy_rate, rent_per_m2, yield_rate) values
  ('2026Q1', 'y1', '{old_y}', '오피스', 9.00, 30.00, 1.00),
  ('2026Q2', 'y1', '{old_y}', '오피스', 8.00, 31.00, 1.10),
  ('2026Q3', 'y2', '{old_y}', '집합상가', 7.00, 70.00, 0.70),
  ('2026Q3', 'y3', '{old_y}', '중대형상가', 6.00, 60.00, 0.60),
  ('2026Q3', 'n1', '{new_y}', '오피스', 5.00, 33.00, 1.20),
  ('2026Q2', 'g1', '{gang_nm}', '오피스', 4.00, 40.00, 0.90),
  ('2026Q3', 'g2', '{gang_nm}', '집합상가', 3.00, 80.00, 0.80),
  ('2026Q3', 'a1', 'RA', '오피스', 2.00, 20.00, 0.50),
  ('2026Q3', 'b1', 'RB', '오피스', 1.00, 21.00, 0.40);
""".format(yeo=PNU_YEO, gang=PNU_GANG, two=PNU_TWO, old_y=OLD_Y, new_y=NEW_Y, gang_nm=GANG)


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    psycopg2 = pytest.importorskip("psycopg2")
    initdb, pg_ctl = shutil.which("initdb"), shutil.which("pg_ctl")
    if not initdb or not pg_ctl:
        pytest.skip("로컬 PostgreSQL(initdb·pg_ctl)이 없다 — CI 는 글자 가드(1~3)만 본다")
    data = str(tmp_path_factory.mktemp("pgdata"))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    subprocess.run([initdb, "-D", data, "-U", "postgres", "-A", "trust", "-E", "UTF8",
                    "--no-locale"], check=True, capture_output=True)
    log = os.path.join(data, "log.txt")
    # ⛔ capture_output 금지 — 서버 자식이 파이프를 물려받아 run() 이 끝없이 기다린다(Windows 실측).
    subprocess.run([pg_ctl, "-D", data, "-l", log, "-w", "-t", "60", "-o",
                    "-p {} -c listen_addresses=127.0.0.1".format(port), "start"],
                   check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=120)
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
        yield conn
        conn.close()
    finally:
        subprocess.run([pg_ctl, "-D", data, "-m", "fast", "-w", "stop"], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)


def _rows(cur, pnu, fn="list_rent_stats"):
    cur.execute("select district_nm, rone_region_nm, bld_type, quarter, rent_per_m2 from {}(%s)".format(fn), (pnu,))
    return [(d, r, t, q, float(v)) for d, r, t, q, v in cur.fetchall()]


@pytest.fixture(scope="module")
def run(pg):
    """옛 판(10-04a 덩어리 그대로)에서 줄을 뜬 뒤 12-14a 를 **파일 통째로** 적용한다 → (커서, 적용 전 줄)."""
    c = pg.cursor()
    c.execute("drop schema if exists api cascade; drop schema if exists public cascade; create schema public;")
    c.execute(SHIM)
    c.execute(FIXTURE)
    c.execute(section(read(OLD)))
    before = {pnu: _rows(c, pnu) for pnu in (PNU_YEO, PNU_GANG, PNU_TWO)}
    c.execute(read(MIGRATION))
    return c, before


class TestRealRun:
    def test_old_function_shows_both_office_rows(self, run):
        """결함 재현 — 옛 함수는 여의도 상권에 오피스 줄을 둘(옛 2분기 + 새 3분기) 낸다(이 판이 결함을 볼 수 있다)."""
        _c, before = run
        office = sorted(r for r in before[PNU_YEO] if r[0] == "여의도" and r[2] == "오피스")
        assert office == [("여의도", OLD_Y, "오피스", "2026Q2", 31.0), ("여의도", NEW_Y, "오피스", "2026Q3", 33.0)]

    def test_a_stale_row_is_dropped_and_other_types_stay(self, run):
        """A — 여의도 오피스는 새 이름 3분기 한 줄 · 상가 두 종류는 옛 이름 그대로."""
        c, _ = run
        got = sorted(r for r in _rows(c, PNU_YEO) if r[0] == "여의도")
        assert got == sorted([("여의도", NEW_Y, "오피스", "2026Q3", 33.0),
                              ("여의도", OLD_Y, "집합상가", "2026Q3", 70.0),
                              ("여의도", OLD_Y, "중대형상가", "2026Q3", 60.0)])

    def test_d_another_district_keeps_its_own_newest(self, run):
        """D — 같은 필지가 든 넓은 상권은 옛 이름만 이으므로 그 상권의 오피스는 2분기 줄 그대로(서로 안 지움)."""
        c, _ = run
        got = sorted(r for r in _rows(c, PNU_YEO) if r[0] == "여의도넓은")
        assert got == sorted([("여의도넓은", OLD_Y, "오피스", "2026Q2", 31.0),
                              ("여의도넓은", OLD_Y, "집합상가", "2026Q3", 70.0),
                              ("여의도넓은", OLD_Y, "중대형상가", "2026Q3", 60.0)])

    def test_b_single_old_name_stays(self, run):
        """B — 옛 이름 하나뿐인 강남대로는 오피스 2026Q2 줄이 그대로 남는다(옛 함수와 같은 답)."""
        c, before = run
        got = _rows(c, PNU_GANG)
        assert sorted(got) == sorted([("강남대로", GANG, "오피스", "2026Q2", 40.0),
                                      ("강남대로", GANG, "집합상가", "2026Q3", 80.0)])
        assert got == before[PNU_GANG]

    def test_c_two_regions_of_the_same_quarter_both_stay(self, run):
        """C — 같은 3분기의 두 조사구역 줄은 둘 다(서로 다른 조사구역의 값 · 옛 함수와 같은 답)."""
        c, before = run
        got = _rows(c, PNU_TWO)
        assert got == [("두구역", "RA", "오피스", "2026Q3", 20.0), ("두구역", "RB", "오피스", "2026Q3", 21.0)]
        assert got == before[PNU_TWO]

    def test_order_is_narrow_district_first(self, run):
        """정렬은 그대로 — 좁은 상권(100)이 넓은 상권(900) 앞."""
        c, _ = run
        names = [r[0] for r in _rows(c, PNU_YEO)]
        assert names == ["여의도"] * 3 + ["여의도넓은"] * 3

    def test_api_twin_works_with_an_empty_search_path(self, run):
        c, _ = run
        c.execute("set search_path to ''")
        try:
            c.execute("select count(*) from api.list_rent_stats(%s)", (PNU_YEO,))
            assert c.fetchone()[0] == 6
        finally:
            c.execute("reset search_path")

    def test_one_signature_and_closed_public(self, run):
        """이름당 pg_proc 1(PGRST203 방지) · public 은 anon 에게 닫힘 · api 쌍둥이만 열림."""
        c, _ = run
        c.execute("select n.nspname, count(*) from pg_proc p join pg_namespace n on n.oid = p.pronamespace "
                  "where p.proname = 'list_rent_stats' group by 1 order by 1")
        assert c.fetchall() == [("api", 1), ("public", 1)]
        c.execute("select has_function_privilege('anon', 'public.list_rent_stats(text)', 'execute'), "
                  "has_function_privilege('anon', 'api.list_rent_stats(text)', 'execute')")
        assert c.fetchone() == (False, True)
