# -*- coding: utf-8 -*-
"""실거래의 바른 층 — 마이그레이션 2026-12-31b 의 불변식 (결정 0050 · 사장님 결정 16).

무엇을 막나
-----------
신고된 실거래의 층 칸에 층이 아니라 호 번호의 앞 숫자가 든 거래가 있다(5층 건물의 「50층」). 건축물대장과 맞대
**분명한 것만** 바른 층으로 보인다. 틀리면 에러 없이 멀쩡한 층이 다른 층으로 바뀐다 — 그래서 "바뀌어야 하는 것"보다
"바뀌면 안 되는 것"을 더 많이 본다(조건 하나를 지키는 표본이 하나씩 있다).

여기서 보는 것
  1) 마이그레이션 글자 — 시간 제한이 begin 앞 · 한 덩어리 · 차례(새 표 → 목록 → 구 단가) · 정본과 글자 일치 ·
     앞 판(원장)에서 층 말고는 안 바뀌었나 · 권한 · 새 함수·grant·칸 바꿈 0
  2) 정본 — 새 요약표가 그것을 읽는 함수보다 위에 있나 · 닫힌 요약표 목록에 있나
  3) post_load.py 의 건수 줄 — 0건·낡은 거래 번호·못 읽음
  4) 로컬 PostgreSQL 이 있으면 표본 행을 넣고 실제로 돌린다(없으면 건너뜀 — CI 는 1)~3)만). 표본의 기대값은
     계획서의 표에서 손으로 적은 것이다(SQL 로 다시 셈하지 않는다).

ⓘ 도우미는 형제 시험(test_price_use_group_migration)에서 **복사**해 왔다(import 안 함 — 시험끼리 얽히면 한쪽 고장이
  다른 쪽을 가린다).
"""

import io
import os
import re
import shutil
import socket
import subprocess
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA = os.path.join(ROOT, "supabase", "schema.sql")
MIGS = os.path.join(ROOT, "supabase", "migrations")
MIG = os.path.join(MIGS, "2026-12-31b_tx_floor_fix.sql")
# 이 마이그가 다시 만드는 둘의 앞 판(원장) — 적용 전 모양과 되돌리기의 재료.
MIG_LIST_OLD = os.path.join(MIGS, "2026-10-08a_transaction_share_flag.sql")
MIG_STATS_OLD = os.path.join(MIGS, "2026-10-18a_price_use_group.sql")
SCRIPTS_DIR = os.path.join(ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import post_load  # noqa: E402  (scripts 폴더를 길에 넣은 뒤라야 찾는다 — 형제 시험과 같은 꼴)

FIX = "mv_tx_floor_fix"
STATS = "mv_sigungu_tx_stats"
RE_LINE_COMMENT = re.compile(r"--[^\n]*")


def read(path):
    with io.open(path, encoding="utf-8") as fh:
        return fh.read().replace("\r\n", "\n")


def code(sql):
    """`--` 주석을 지운다 — 주석 속 글자(설명용)에 걸리면 가드가 거짓말을 한다."""
    return RE_LINE_COMMENT.sub("", sql)


def flat(sql):
    return re.sub(r"\s+", " ", code(sql)).strip()


def fn_block(name, sql):
    """`create or replace function <이름>(` 부터 `$$;` 까지(주석 포함 원문 — 머리 포함)."""
    m = re.search(r"(?im)^create\s+or\s+replace\s+function\s+{}\s*\(".format(re.escape(name)), sql)
    assert m, "함수 {} 를 못 찾았습니다".format(name)
    end = sql.index("$$;", sql.index("$$", m.end()) + 2)
    return sql[m.start():end + 3]


def stmt_at(pattern, sql):
    """줄머리 pattern 부터 작은따옴표 밖의 첫 `;` 까지(여러 줄 comment 문장도 통째로)."""
    m = re.search(pattern, sql, re.M)
    assert m, pattern
    i, quoted = m.start(), False
    while True:
        c = sql[i]
        if c == "'":
            quoted = not quoted
        elif c == ";" and not quoted:
            return sql[m.start():i + 1]
        i += 1


def mv_select(name, sql):
    """`create materialized view [if not exists] <name> as` 다음부터 `;` 까지(본문만)."""
    m = re.search(r"(?im)^create materialized view (?:if not exists )?{} as\n".format(name), sql)
    assert m, name
    return sql[m.end():sql.index(";", m.end()) + 1]


def at(pattern, sql):
    m = re.search(pattern, sql, re.M)
    assert m, pattern
    return m.start()


# ── 1. 마이그레이션 글자 ─────────────────────────────────────────────────────


def test_마이그_시간_제한이_begin_앞이고_한_덩어리다():
    src = code(read(MIG))
    begin, commit = at(r"^begin;", src), at(r"^commit;", src)
    assert at(r"^set lock_timeout = '2s';", src) < begin
    assert at(r"^set statement_timeout = '300s';", src) < begin
    assert len(re.findall(r"(?m)^begin;", src)) == 1 and len(re.findall(r"(?m)^commit;", src)) == 1
    ddl = [m.start() for m in re.finditer(r"(?m)^(alter|drop|create|comment|grant|revoke|analyze) ", src)]
    assert ddl and begin < min(ddl) and max(ddl) < commit
    assert "concurrently" not in src[begin:commit]


def test_마이그_차례는_새_표_목록_구_단가다():
    """오래 걸리는 새 표를 먼저, 구 단가 조회를 막는 떨어뜨리기를 맨 끝에 — 막는 시간을 줄인다."""
    src = code(read(MIG))
    order = [src.index("create materialized view {} as".format(FIX)),
             src.index("create or replace function list_parcel_transactions("),
             src.index("drop materialized view if exists {};".format(STATS)),
             src.index("create materialized view {} as".format(STATS))]
    assert order == sorted(order)


@pytest.mark.parametrize("mv", [FIX, STATS])
def test_마이그_요약표_본문이_정본과_글자_일치(mv):
    mig = read(MIG)
    assert mv_select(mv, mig) == mv_select(mv, read(SCHEMA))
    assert "create materialized view if not exists" not in code(mig), "if not exists 면 옛 판이 남아도 아무 일도 안 한다"


def test_마이그_목록_함수가_정본과_글자_일치():
    """머리(security definer·search_path·stable)까지 — create or replace 는 머리를 덮어쓴다."""
    block = fn_block("list_parcel_transactions", read(MIG))
    assert block == fn_block("list_parcel_transactions", read(SCHEMA))
    head = flat(block.split("$$")[0])
    assert head.endswith("language sql stable security definer set search_path = public as")


@pytest.mark.parametrize("pattern", [
    r"^comment on materialized view mv_tx_floor_fix is",
    r"^comment on function list_parcel_transactions\(text\) is",
    r"^comment on materialized view mv_sigungu_tx_stats is",
    r"^create unique index if not exists idx_mtff_tx",
    r"^create unique index if not exists idx_msts_key",
])
def test_마이그_comment_와_색인이_정본과_글자_일치(pattern):
    assert stmt_at(pattern, read(MIG)) == stmt_at(pattern, read(SCHEMA))


def test_목록_함수는_앞_판에서_층_칸과_이음_한_줄만_달라졌다():
    old = flat(fn_block("list_parcel_transactions", read(MIG_LIST_OLD)))
    new = flat(fn_block("list_parcel_transactions", read(MIG)))
    want = old.replace("select t.floor_no,", "select coalesce(fx.floor_no, t.floor_no) as floor_no,", 1).replace(
        "from transaction t where", "from transaction t left join mv_tx_floor_fix fx on fx.tx_id = t.tx_id where", 1)
    assert want != old and new == want


def test_구_단가는_앞_판에서_층대_판정과_이음_한_줄만_달라졌다():
    old = flat(mv_select(STATS, read(MIG_STATS_OLD)))
    new = flat(mv_select(STATS, read(MIG)))
    assert old.count("when t.floor_no") == 4
    want = old.replace("when t.floor_no", "when coalesce(fx.floor_no, t.floor_no)").replace(
        "cross join win w where", "cross join win w left join mv_tx_floor_fix fx on fx.tx_id = t.tx_id where", 1)
    assert new == want


def test_마이그_새_함수_grant_칸_바꿈이_없고_셋_다_닫는다():
    src = flat(read(MIG))
    assert re.findall(r"create or replace function ([\w.]+)\(", src) == ["list_parcel_transactions"]
    assert not re.search(r"\bgrant\b", src) and not re.search(r"\balter\b", src) and "cascade" not in src
    for what in (FIX, STATS, "function list_parcel_transactions(text)"):
        assert "revoke all on {} from public, anon, authenticated;".format(what) in src


def test_마이그_머리말에는_함수_정의_글자가_없다():
    """함수 드리프트 시험의 파서는 주석을 안 걷는다 — 머리말에 정의 글자가 있으면 다음 본문을 삼킨다."""
    raw = read(MIG)
    head = raw[:raw.index("\nset lock_timeout")]
    assert "되돌리기" in head
    assert not re.search(r"create\s+(or\s+replace\s+)?function\s+[\w.]+\s*\(", head, re.I)


# ── 2. 정본 ──────────────────────────────────────────────────────────────────


def test_정본_새_요약표가_그것을_읽는_곳보다_위에_있다():
    """`language sql` 함수는 만들 때 본문의 표를 찾는다 — 뒤에 두면 빈 창고에서 정본이 깨진다(아래 실제 실행이 까닭을 보인다)."""
    src = code(read(SCHEMA))
    made = src.index("create materialized view if not exists {} as".format(FIX))
    for table in ("transaction", "building", "building_floor", "unit"):
        assert src.index("create table if not exists {} (".format(table)) < made, table
    assert made < src.index("create or replace function list_parcel_transactions(")
    assert made < src.index("create materialized view if not exists {} as".format(STATS))


def test_정본_새_요약표는_만든_자리와_목록_두_곳에서_닫는다():
    assert code(read(SCHEMA)).count("revoke all on {} from public, anon, authenticated;".format(FIX)) == 2


# ── 3. post_load.py 의 건수 줄 ───────────────────────────────────────────────


def test_건수_SQL_은_ASCII_다():
    """query_one 은 psql -c 라 한글이 깨진다."""
    assert post_load.TX_FLOOR_FIX_SQL.isascii()


@pytest.mark.parametrize("raw,want", [
    ("466|32|0|0", (466, 32, 0, 0)), (" 0|0|0|0\n", (0, 0, 0, 0)), ("5|2|1|3", (5, 2, 1, 3))])
def test_건수_판정(raw, want):
    assert post_load.judge_tx_floor_fix(raw) == want


@pytest.mark.parametrize("raw", ["", "466", "466|32|0", "a|b|c|d", "ERROR: x"])
def test_건수_꼴이_다르면_0_으로_읽지_않는다(raw):
    with pytest.raises(ValueError):
        post_load.judge_tx_floor_fix(raw)


def fake_db(monkeypatch, counts, ids="a,b", still="0"):
    """query_one 흉내 — 건수 줄 · 거래 번호 목록 · 잃은 거래 세기(psql -tA 가 내는 글자 그대로)."""
    asked = []

    def query(sql):
        asked.append(sql)
        if sql == post_load.TX_FLOOR_FIX_SQL:
            return counts
        return ids if sql == post_load.TX_FLOOR_FIX_IDS_SQL else still
    monkeypatch.setattr(post_load, "query_one", query)
    return asked


def test_건수_줄_정상_0건_낡음_짝_빠짐_못_읽음(monkeypatch, capsys):
    fake_db(monkeypatch, "466|32|0|0")
    assert post_load.report_tx_floor_fix({"a", "b"}) == (466, 32, 0, 0, 0)
    out = capsys.readouterr().out
    assert "바른 층 466건(땅 32곳)" in out and "바른 층을 잃은 거래 0건" in out and "[주의]" not in out

    fake_db(monkeypatch, "0|0|0|0", ids="")
    post_load.report_tx_floor_fix(set())
    out = capsys.readouterr().out
    assert out.startswith("[주의]") and "0건" in out

    fake_db(monkeypatch, "466|32|2|0")
    post_load.report_tx_floor_fix({"a", "b"})
    out = capsys.readouterr().out
    assert "바른 층 466건(땅 32곳)" in out and "[주의] 바른 층 표에 있는데 실거래 표에 없는 거래 번호 2개" in out

    fake_db(monkeypatch, "466|32|0|5")
    post_load.report_tx_floor_fix({"a", "b"})
    assert "[주의] 바른 층이 있는 거래와 땅·적힌 층·면적이 같은데 표에 없는 거래 5건" in capsys.readouterr().out

    def boom(sql):
        raise RuntimeError("no such relation")
    monkeypatch.setattr(post_load, "query_one", boom)
    assert post_load.report_tx_floor_fix({"a"}) is None
    assert "[주의]" in capsys.readouterr().out


def test_굽기_앞뒤로_바른_층을_잃은_거래를_센다(monkeypatch, capsys):
    asked = fake_db(monkeypatch, "2|1|0|0", ids="a,b", still="1")
    assert post_load.read_tx_floor_fix_ids() == {"a", "b"}
    asked.clear()
    # c·d 가 표에서 사라졌고 그 가운데 실거래에 아직 있는 것은 1건(나머지는 거래 자체가 없어졌다 = 잃은 것이 아니다).
    assert post_load.report_tx_floor_fix({"a", "b", "c", "d"})[4] == 1
    assert "[주의] 이번에 구우며 바른 층을 잃은 거래 1건" in capsys.readouterr().out
    assert asked[-1] == "select count(*) from transaction where tx_id in ('c', 'd');"


def test_굽기_앞_목록을_못_읽었으면_0건이라고_하지_않는다(monkeypatch, capsys):
    fake_db(monkeypatch, "466|32|0|0")
    assert post_load.report_tx_floor_fix(None)[4] is None
    out = capsys.readouterr().out
    assert "세지 못했습니다" in out and "잃은 거래 0건" not in out

    def boom(sql):
        raise RuntimeError("no such relation")
    monkeypatch.setattr(post_load, "query_one", boom)
    assert post_load.read_tx_floor_fix_ids() is None


def test_잃은_거래가_많으면_나눠_묻는다(monkeypatch):
    """윈도우 명령줄은 32KB 가 상한이다 — 거래 번호 2,500개를 한 문장에 넣으면 psql 이 뜨지 못한다."""
    asked = fake_db(monkeypatch, "0|0|0|0", ids="", still="7")
    before = {"{:023d}".format(i) for i in range(2500)}
    assert post_load.count_tx_floor_fix_lost(before) == 21
    counts = [q for q in asked if q != post_load.TX_FLOOR_FIX_IDS_SQL]
    assert len(counts) == 3 and max(map(len, counts)) < 30000


@pytest.mark.parametrize("raw,stale,marks", [
    ("466|32|0|0", False, ["[신선]"]), ("466|32|1|0", True, ["[낡음]"]), ("0|0|0|0", False, ["[주의]"]),
    ("466|32|0|3", False, ["[주의]"]), ("466|32|1|3", True, ["[낡음]", "[주의]"])])
def test_check_판정(monkeypatch, capsys, raw, stale, marks):
    fake_db(monkeypatch, raw)
    assert post_load.report_tx_floor_fix_freshness()[2] is stale
    out = capsys.readouterr().out
    assert re.findall(r"(?m)^\[..\]", out) == marks


def test_check_의_신선_줄은_못_보는_것을_함께_말한다(monkeypatch, capsys):
    fake_db(monkeypatch, "466|32|0|0")
    post_load.report_tx_floor_fix_freshness()
    out = capsys.readouterr().out
    assert "없어진 번호 0" in out and "처음 보는 새 거래와 바뀐 대장은 굽기 전엔 못 봅니다" in out


def test_check_못_읽으면_신선하다고_하지_않는다(monkeypatch):
    """형제 "낡았나" 점검과 같다 — 조회가 실패하면 예외가 그대로 올라가 --check 가 멈춘다."""
    def boom(sql):
        raise RuntimeError("no such relation")
    monkeypatch.setattr(post_load, "query_one", boom)
    with pytest.raises(RuntimeError):
        post_load.report_tx_floor_fix_freshness()


# ── 4. 로컬 PostgreSQL 로 실제 실행 (없으면 건너뜀 — 형제 test_price_use_group_migration 과 같은 방식) ──


class Sample:
    """땅 하나 + 거래 하나. want = 화면에 보여야 할 층(바뀌지 않으면 적힌 층 그대로)."""

    def __init__(self, sid, floor, area, want, units=(), bf=(), gf=(), tx_type="집합", main_use="판매",
                 share=False, pnu=True):
        self.sid, self.floor, self.area, self.want = sid, floor, area, want
        self.units, self.bf, self.gf = units, bf, gf
        self.tx_type, self.main_use, self.share, self.pnu = tx_type, main_use, share, pnu


UP5 = range(1, 6)

# 바뀌어야 하는 것
CHANGED = [
    # 5층 건물 · 5001~5020호가 5층. 같은 면적의 301호가 3층에 있어도 상관없다(층은 앞 숫자가 같은 호로만 정한다).
    Sample("lead_only", 50, "33.05", 5, bf=UP5,
           units=[("{}호".format(5000 + i), 5, "33.05") for i in range(1, 21)] + [("301호", 3, "33.05")]),
    # 1층 건물의 숫자 넷짜리 호(10→1).
    Sample("ten_to_one", 10, "12.00", 1, bf=[1], units=[("101{}호".format(i), 1, "12.00") for i in range(4)]),
    # 앞 글자·빈칸·끝 「호」 가 붙은 호 이름 → 앞 숫자 18.
    Sample("messy_ho", 18, "15.00", 1, bf=[1, 2, 3], units=[("에이 1809 호", 1, "15.00")]),
    # 여러 동 땅 — 옆 동이 20층이지만 적힌 30층은 그보다도 높다.
    Sample("two_dongs", 30, "21.00", 3, bf=[1, 2, 3], gf=[3, 20], units=[("3001", 3, "21.00")]),
    # 층별개요 없이 표제부 지상층수만 있는 땅.
    Sample("title_only", 40, "22.00", 4, gf=[4], units=[("4001호", 4, "22.00")]),
    # 2층으로 옮겨 가는 것(구 단가 '2층' 칸).
    Sample("twenty_to_two", 20, "14.00", 2, bf=[1, 2], units=[("2001호", 2, "14.00")]),
    # 지분 거래 · 업무 거래 — 목록의 층은 바뀌고 구 단가에는 원래처럼 안 든다.
    Sample("share", 10, "11.00", 1, bf=[1], units=[("1001호", 1, "11.00")], share=True),
    Sample("office", 10, "11.50", 1, bf=[1], units=[("1001호", 1, "11.50")], main_use="업무"),
    # 옥탑 99 는 최고층이 아니다 — 층별개요에 옥탑 줄이 있거나 옥탑 호가 있어도 5층 건물의 「50층」은 최고층 위다.
    Sample("rooftop_floor_row", 50, "13.00", 5, bf=[1, 2, 3, 4, 5, 99], units=[("5001호", 5, "13.00")]),
    Sample("rooftop_unit", 50, "13.50", 5, bf=UP5, units=[("5001호", 5, "13.50"), ("옥탑", 99, "9.00")]),
    # 80층대(8층 건물의 8001호) — 이 땅에는 같은 꼴 거래가 하나 더 있다(SIDES 의 side_twin).
    Sample("eighty", 80, "16.00", 8, bf=range(1, 9), units=[("8001호", 8, "16.00")]),
    # 꼬리 붙은 호가 있어도 **같은 층**이면 그대로 분명하다(운영 자료의 「2274-1호」 꼴 — 466건 중 6건이 이런 땅이다).
    Sample("tail_same_floor", 22, "17.00", 2, bf=[1, 2], units=[("2201호", 2, "17.00"), ("2274-1호", 2, "9.00")]),
    # 번호가 10 인 지하 호 — 끝 숫자 둘을 떼면 남는 것이 없어 「앞 숫자 10」 이 아니다.
    Sample("short_number", 10, "18.00", 1, bf=[1], units=[("1001호", 1, "18.00"), ("지하10호", -1, "18.00")]),
    # 다섯 자리 호(앞 숫자 110·100)와 「110-01호」 는 앞 숫자가 10 이 아니다 — 지하에 있고 면적이 같아도 상관없다.
    Sample("longer_numbers", 10, "18.30", 1, bf=[1], units=[("1001호", 1, "18.30")] + [
        (ho, -1, "18.30") for ho in ("11001-1호", "10011-1호", "110-01호", "10-0101호")]),
    # 줄표 꼴 「10-01호」 가 지하에 있어도 면적이 다르면 그대로 분명하다(받아 둔 자료의 466건 중 26건이 이런 땅이다).
    Sample("dash_other_area", 10, "18.10", 1, bf=[1], units=[("1001호", 1, "18.10"), ("B10-01호", -1, "99.00")]),
    # 줄표 호는 **그 면적의 거래만** 애매하게 만든다 — 지하 「10-01호」 는 10㎡ 뿐이라 11㎡ 거래는 1층으로 바뀌고,
    # 같은 땅·같은 「10층」 의 10㎡ 거래(SIDES 의 side_dash)는 그대로다.
    Sample("dash_two_areas", 10, "11.00", 1, bf=[1],
           units=[("1001호", 1, "11.00"), ("1002호", 1, "10.00"), ("10-01호", -1, "10.00")]),
    # 면적까지 같은 줄표 호라도 **같은 층**이면 그대로 분명하다.
    Sample("dash_same_floor", 10, "18.20", 1, bf=[1], units=[("1001호", 1, "18.20"), ("A10-01호", 1, "18.20")]),
]

# 바뀌면 안 되는 것 — 하나가 조건 하나를 지킨다. 나머지 조건은 모두 맞게 두어 그 조건이 빠지면 바뀌어 버린다.
FIT = [("1001호", 1, "10.00")]
KEPT = [
    # 조건 1 — 최고층 안쪽
    Sample("in_range_differs", 3, "10.00", 3, bf=UP5, units=[("301호", 2, "10.00")]),
    Sample("equal_to_top", 12, "10.00", 12, bf=range(1, 13), units=[("1201호", 1, "10.00")]),
    Sample("top_by_floors", 10, "10.00", 10, bf=range(1, 13), units=FIT),
    Sample("top_by_title", 10, "10.00", 10, gf=[12], units=FIT),
    # ⓘ 층별개요 1층을 함께 둔다 — 없으면 호를 안 볼 때 최고층이 '모름' 이 돼 엉뚱한 까닭으로 안 바뀐다.
    Sample("top_by_units", 10, "10.00", 10, bf=[1], units=FIT + [("1201호", 12, "99.00")]),
    Sample("other_dong_has_it", 15, "10.00", 15, bf=[1, 2, 3], gf=[3, 20], units=[("1501호", 1, "10.00")]),
    Sample("no_ledger", 50, "10.00", 50),
    # 호의 층만 있고 층별개요·표제부가 최고층을 모르는 땅(없거나 0) — 호가 1층에 몰려 적힌 동일 수 있다.
    Sample("units_only", 12, "10.00", 12, units=[("1201호", 1, "10.00"), ("1202호", 1, "10.00")]),
    Sample("title_says_zero", 10, "10.00", 10, gf=[0], units=FIT),
    # 대상 밖 — 일반 거래 · 땅 없음 · 층 미상 · 옥탑 · 9 이하
    Sample("not_jiphap", 10, "10.00", 10, bf=[1], units=FIT, tx_type="일반"),
    Sample("no_land", 10, "10.00", 10, bf=[1], units=FIT, pnu=False),
    Sample("floor_unknown", None, "10.00", None, bf=[1], units=FIT),
    Sample("rooftop", 99, "10.00", 99, bf=range(1, 10), units=[("9901호", 9, "10.00")]),
    Sample("nine", 9, "10.00", 9, bf=[1], units=[("901호", 1, "10.00")]),
    # 조건 2 — 앞 숫자가 같은 호가 두 층에(지하·지상 · 지상 두 층 · 그 면적의 호는 지상 한 층뿐인 것까지) · 층이 빈 호가 섞임
    Sample("both_sides", 10, "10.00", 10, bf=[1], units=FIT + [("1001호", -1, "10.00")]),
    Sample("same_area_one_floor", 10, "10.00", 10, bf=[1], units=FIT + [("1002호", -1, "10.05")]),
    Sample("two_upper_floors", 50, "20.00", 50, bf=UP5, units=[("5001호", 5, "20.00"), ("5002호", 4, "30.00")]),
    # 가장 낮은 층(1층)은 조건 4 에 맞아 보이지만 같은 번호 호가 2층에도 있다 — '전부 한 층' 만이 이것을 거른다.
    Sample("lowest_looks_right", 10, "10.00", 10, bf=[1, 2], units=FIT + [("1002호", 2, "20.00")]),
    Sample("blank_floor_pair", 10, "10.00", 10, bf=[1], units=FIT + [("1002호", None, "10.00")]),
    Sample("blank_floor_other_area", 10, "10.00", 10, bf=[1], units=FIT + [("1002호", None, "99.00")]),
    # 조건 2 — 꼬리가 붙어 끝 숫자로는 못 읽는 호가 다른 층에 있음(「1001-101호」 는 1 로 잘못 읽힌다) · 그 층이 빔
    Sample("tail_dash", 10, "10.00", 10, bf=[1], units=FIT + [("지하1001-1호", -1, "10.00")]),
    Sample("tail_paren", 10, "10.00", 10, bf=[1], units=FIT + [("1001호(지하)", -1, "10.00")]),
    Sample("tail_second_number", 10, "10.00", 10, bf=[1], units=FIT + [("1동1001-1호", -1, "10.00")]),
    Sample("tail_letter", 10, "10.00", 10, bf=[1], units=FIT + [("B1002A", -1, "20.00")]),
    Sample("tail_two_digits", 10, "10.00", 10, bf=[1], units=FIT + [("1001-01호", -1, "10.00")]),
    Sample("tail_three_digits", 10, "10.00", 10, bf=[1], units=FIT + [("1001-101호", -1, "10.00")]),
    Sample("tail_blank_floor", 10, "10.00", 10, bf=[1], units=FIT + [("1002-1호", None, "20.00")]),
    # 조건 2 — 꼬리 붙은 호의 둘째 번호가 걸림(첫 번호 1101 만 읽으면 놓친다)
    Sample("tail_range", 10, "10.00", 10, bf=[1], units=FIT + [("1101~1001-1호", -1, "20.00")]),
    # 조건 2 — 줄표 꼴로 적힌 호가 다른 층에 있고 면적까지 같음(그 층이 빈 것도)
    Sample("dash_basement", 10, "10.00", 10, bf=[1], units=FIT + [("10-01호", -1, "10.00")]),
    Sample("dash_one_digit", 10, "10.00", 10, bf=[1], units=FIT + [("10-1호", -1, "10.00")]),
    Sample("dash_letter", 10, "10.00", 10, bf=[1], units=FIT + [("지하B10－01호", -1, "10.00")]),
    Sample("dash_blank_floor", 10, "10.00", 10, bf=[1], units=FIT + [("B10-01호", None, "10.00")]),
    # 조건 2 — 띄어 쓴 이름은 빈칸을 지우면 숫자가 붙는다(11001 · 10011002 · 1011001)
    Sample("space_basement", 10, "10.00", 10, bf=[1], units=FIT + [("지하1 1001호", -1, "10.00")]),
    Sample("space_two_numbers", 10, "10.00", 10, bf=[1], units=FIT + [("1001 1002호", -1, "20.00")]),
    Sample("space_dong", 10, "10.00", 10, bf=[1], units=FIT + [("101 1001호", -1, "10.00")]),
    # 빈칸을 지워야 읽히는 꼴(번호 가운데가 띄어짐) — 원래 이름만 보면 놓친다
    Sample("space_inside", 10, "10.00", 10, bf=[1], units=FIT + [("10 01-1호", -1, "20.00")]),
    # 조건 2 — 앞에 0 이 붙은 번호 · 전각 숫자
    Sample("zero_padded", 10, "10.00", 10, bf=[1], units=FIT + [("01001-1호", -1, "10.00")]),
    Sample("wide_digits", 10, "10.00", 10, bf=[1], units=FIT + [("１００１호", -1, "10.00")]),
    # 조건 3 — 면적이 같은 호가 줄표 호뿐이면 안 친다
    Sample("area_only_on_dash", 10, "10.00", 10, bf=[1], units=[("1001호", 1, "99.00"), ("10-01호", 1, "10.00")]),
    # 조건 2 — 다섯 자리 호의 앞 숫자는 셋이다(11001호 → 110). 둘만 읽으면 10 이 돼 1층으로 바뀐다.
    Sample("five_digits", 10, "10.00", 10, bf=[1], units=[("11001호", 1, "10.00")]),
    # 조건 3 — 면적이 같은 호가 꼬리 붙은 호뿐이면 안 친다(번호가 딱 맞는 호만 근거로 쓴다)
    Sample("area_only_on_tail", 10, "10.00", 10, bf=[1], units=[("1001호", 1, "99.00"), ("1002-1호", 1, "10.00")]),
    # 조건 3 — 면적 0.01 다름 · 같은 면적이 아예 없음 · 같은 면적 호는 있지만 앞 숫자가 다름
    Sample("area_off", 10, "10.01", 10, bf=[1], units=FIT),
    Sample("area_absent", 10, "77.00", 10, bf=[1], units=FIT),
    Sample("lead_differs", 10, "10.00", 10, bf=[1], units=[("1101호", 1, "10.00")]),
    # 조건 4 — 지하로 감 · 한 층 차이 · 끝 숫자를 떼도 그 층이 아님
    Sample("to_basement", 20, "10.00", 20, bf=[1], units=[("2001호", -2, "10.00")]),
    Sample("one_apart", 16, "10.00", 16, bf=range(1, 16), units=[("1601호", 15, "10.00")]),
    Sample("twelve_to_two", 12, "10.00", 12, bf=UP5, units=[("1201호", 2, "10.00")]),
]
SAMPLES = CHANGED + KEPT
# 같은 땅의 다른 거래(거래 번호 · 땅 · 적힌 층 · 면적 · 계약일 · 보여야 할 층) — 바뀌는 거래 옆에서 제 층을 지켜야 한다.
SIDES = [
    ("side_3", "lead_only", 3, "33.05", 28, 3),
    ("side_null", "lead_only", None, "33.05", None, None),
    ("side_area", "messy_ho", 18, "77.00", 1, 18),        # 적힌 층은 같고 면적이 다르다
    ("side_floor", "messy_ho", 15, "15.00", 1, 15),       # 면적은 같고 적힌 층이 다르다(15 → 1 로도 떨어지는 수)
    ("side_dash", "dash_two_areas", 10, "10.00", 1, 10),  # 줄표 호와 면적이 같은 쪽만 안 바뀐다
    ("side_twin", "eighty", 80, "16.00", 1, 8),           # 둘 다 같다 → 함께 바뀐다(땅 수 < 거래 수)
]
MOVED = sorted([s.sid for s in CHANGED] + ["side_twin"])
PNU = {s.sid: "11680101001{:04d}0000".format(i + 1) for i, s in enumerate(SAMPLES)}


def column_type(table, col):
    """정본에서 그 칸의 자료형을 읽는다 — 흉내 표가 정본과 다른 자료형이 되지 않게."""
    ddl = code(stmt_at(r"^create table if not exists {} \(".format(table), read(SCHEMA)))
    m = re.search(r"(?m)^\s*{}\s+(\w+(?:\([\d,]+\))?)".format(col), ddl)
    assert m, (table, col)
    return m.group(1)


def shim():
    """적용 전 창고 흉내 — 맞대는 표 셋은 쓰는 칸만(PostGIS 없음), 나머지는 원장 글자 그대로.

    새 객체가 저절로 공개 롤에 열리는 것(Supabase 기본권한)도 흉내 낸다 — 그래야 revoke 가 빠진 것이 드러난다.
    """
    def cols(table, names):
        return "create table {} ({});".format(table, ", ".join(
            "{} {}".format(n, column_type(table, n)) for n in names))
    schema = read(SCHEMA)
    out = ["""
do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'anon') then create role anon; end if;
  if not exists (select 1 from pg_roles where rolname = 'authenticated') then create role authenticated; end if;
end $$;
create schema api;
grant usage on schema api, public to anon, authenticated;
alter default privileges in schema public grant all on tables to anon, authenticated;
create table mv_open_sigungu (sigungu_code char(5), sigungu_nm text);
""",
           stmt_at(r"^create table if not exists transaction \(", schema),
           "alter table transaction add column if not exists is_share boolean not null default false;",
           cols("building", ["pnu", "ground_floors"]),
           cols("building_floor", ["pnu", "floor_no"]),
           cols("unit", ["pnu", "floor_no", "ho", "excl_area_m2"]),
           fn_block("price_use_group_nm", schema)]
    stats_old = read(MIG_STATS_OLD)
    for mv in (STATS, "mv_sigungu_tx_yearly"):
        out.append("create materialized view {} as\n{}".format(mv, mv_select(mv, stats_old)))
    out.append(stmt_at(r"^create unique index if not exists idx_msts_key", stats_old))
    out.append(stmt_at(r"^create unique index if not exists idx_msty_key", stats_old))
    list_old = read(MIG_LIST_OLD)
    out.append(fn_block("list_parcel_transactions", list_old))
    out.append(fn_block("api.list_parcel_transactions", list_old))
    out.append("grant execute on function api.list_parcel_transactions(text) to anon, authenticated;")
    out.append(fn_block("get_sigungu_tx_stats", schema))
    joined = "\n".join(out)
    assert FIX not in joined
    return joined


def load_samples(cur):
    for i, s in enumerate(SAMPLES):
        pnu = PNU[s.sid]
        cur.execute("insert into transaction (tx_id, pnu, sigungu_code, floor_no, bld_area_m2, price_won, contract_ym,"
                    " contract_day, tx_type, main_use, is_share) values (%s, %s, '11680', %s, %s, %s,"
                    " to_char(now(), 'YYYYMM'), %s, %s, %s, %s)",
                    (s.sid, pnu if s.pnu else None, s.floor, s.area, 10000000 + i * 1000000, 1 + i % 28,
                     s.tx_type, s.main_use, s.share))
        for f in s.bf:
            cur.execute("insert into building_floor (pnu, floor_no) values (%s, %s)", (pnu, f))
        for g in s.gf:
            cur.execute("insert into building (pnu, ground_floors) values (%s, %s)", (pnu, g))
        for ho, f, a in s.units:
            cur.execute("insert into unit (pnu, ho, floor_no, excl_area_m2) values (%s, %s, %s, %s)", (pnu, ho, f, a))
    for tid, sid, f, area, day, _ in SIDES:
        cur.execute("insert into transaction (tx_id, pnu, sigungu_code, floor_no, bld_area_m2, price_won, contract_ym,"
                    " contract_day, tx_type, main_use) values (%s, %s, '11680', %s, %s, 5000000,"
                    " to_char(now(), 'YYYYMM'), %s, '집합', '판매')", (tid, PNU[sid], f, area, day))
    cur.execute("refresh materialized view {}; refresh materialized view mv_sigungu_tx_yearly;".format(STATS))


def listing(cur):
    """모든 표본 땅의 거래 목록(함수가 낸 차례 그대로) → {땅: [줄…]}."""
    out = {}
    for sid, pnu in PNU.items():
        cur.execute("select * from api.list_parcel_transactions(%s)", (pnu,))
        out[sid] = cur.fetchall()
    return out


def bands(cur):
    cur.execute("select floor_band, n from get_sigungu_tx_stats('11680')")
    return dict(cur.fetchall())


def yearly(cur):
    cur.execute("select * from mv_sigungu_tx_yearly order by 1, 2")
    return cur.fetchall()


@pytest.fixture(scope="module")
def pg_port(tmp_path_factory):
    pytest.importorskip("psycopg2")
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
        yield port
    finally:
        subprocess.run([pg_ctl, "-D", data, "-m", "fast", "-w", "stop"], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)


@pytest.fixture(scope="module")
def new_db(pg_port):
    """이름을 주면 적용 전 모양의 새 창고를 만들어 커서를 준다(시험끼리 자료를 안 섞는다)."""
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

    def make(name, samples=True, icu=False):
        root.execute("create database {}{}".format(name, (
            " template template0 encoding 'UTF8' locale_provider icu icu_locale 'en-US' locale 'C'" if icu else "")))
        cur = connect(name).cursor()
        cur.execute(shim())
        if samples:
            load_samples(cur)
        return cur

    yield make
    for conn in conns:
        conn.close()


@pytest.fixture(scope="module")
def applied(new_db):
    cur = new_db("main_run")
    before = (listing(cur), bands(cur), yearly(cur))
    cur.execute(read(MIG))   # 마이그레이션 원문 그대로(set · begin … commit)
    return cur, before


class TestRealRun:
    @pytest.mark.parametrize("s", CHANGED, ids=lambda s: s.sid)
    def test_분명한_것은_바른_층으로(self, applied, s):
        cur, _ = applied
        cur.execute("select reported_floor, floor_no from {} where tx_id = %s".format(FIX), (s.sid,))
        assert cur.fetchall() == [(s.floor, s.want)]
        cur.execute("select floor_no from api.list_parcel_transactions(%s)", (PNU[s.sid],))
        assert s.want in [r[0] for r in cur.fetchall()]

    @pytest.mark.parametrize("s", KEPT, ids=lambda s: s.sid)
    def test_애매한_것은_적힌_층_그대로(self, applied, s):
        cur, _ = applied
        cur.execute("select count(*) from {} where tx_id = %s".format(FIX), (s.sid,))
        assert cur.fetchone() == (0,)
        if s.pnu:
            cur.execute("select floor_no from api.list_parcel_transactions(%s)", (PNU[s.sid],))
            assert cur.fetchall() == [(s.want,)]

    def test_표에는_바뀌는_거래만_한_줄씩_있다(self, applied):
        cur, _ = applied
        cur.execute("select tx_id from {} order by 1".format(FIX))
        assert [r[0] for r in cur.fetchall()] == MOVED

    def test_같은_땅의_다른_거래는_제_층을_지킨다(self, applied):
        cur, _ = applied
        cur.execute("select t.tx_id, coalesce(fx.floor_no, t.floor_no) from transaction t left join {} fx using (tx_id)"
                    " where t.tx_id like 'side%'".format(FIX))
        assert dict(cur.fetchall()) == {tid: want for tid, _, _, _, _, want in SIDES}

    def test_신고_원문은_그대로다(self, applied):
        cur, _ = applied
        cur.execute("select tx_id, floor_no from transaction where tx_id not like 'side%'")
        assert dict(cur.fetchall()) == {s.sid: s.floor for s in SAMPLES}

    def test_목록은_층_칸_말고는_줄_수_차례_값이_그대로다(self, applied):
        cur, (before, _, _) = applied
        after = listing(cur)
        for sid, rows in before.items():
            assert [r[1:] for r in after[sid]] == [r[1:] for r in rows], sid
        # 바뀌는 거래 옆의 멀쩡한 줄: 28일 3층이 맨 위, 계약일 없는 층 미상이 맨 아래, 50층은 5층으로.
        assert [r[0] for r in before["lead_only"]] == [3, 50, None]
        assert [r[0] for r in after["lead_only"]] == [3, 5, None]

    def test_구_단가는_옮겨_갈_뿐_늘거나_줄지_않는다(self, applied):
        """1층으로 = ten_to_one·messy_ho·short_number·longer_numbers·dash 셋, 2층으로 = twenty_to_two·tail_same_floor. 지분·업무는 원래처럼 안 든다."""
        cur, (_, before, _) = applied
        after = bands(cur)
        assert before["1층"] == 0 and before["2층"] == 0      # 적용 전에는 전부 '3층이상' 에 섞여 있다
        assert after["1층"] == 7 and after["2층"] == 2
        assert after["3층이상"] == before["3층이상"] - 9
        assert after["층미상"] == before["층미상"] == 2
        assert sum(after.values()) == sum(before.values())

    def test_동네_흐름은_한_칸도_안_바뀐다(self, applied):
        cur, (_, _, before) = applied
        cur.execute("refresh materialized view concurrently mv_sigungu_tx_yearly")
        assert yearly(cur) == before and before

    def test_새_표는_공개_롤에_닫혀_있고_목록_함수는_열려_있다(self, applied):
        cur, _ = applied
        cur.execute("create table probe_open (x int)")      # 양성 대조 — 이 창고에서 새 표는 저절로 열린다
        cur.execute("select has_table_privilege('anon', 'probe_open', 'select')")
        assert cur.fetchone() == (True,)
        for mv in (FIX, STATS):
            for role in ("anon", "authenticated"):
                cur.execute("select has_table_privilege(%s, %s, 'select')", (role, mv))
                assert cur.fetchone() == (False,), (role, mv)
        cur.execute("set role anon")
        try:
            cur.execute("select floor_no from api.list_parcel_transactions(%s)", (PNU["ten_to_one"],))
            assert cur.fetchall() == [(1,)]
        finally:
            cur.execute("reset role")

    def test_한_번_더_돌리면_멈추고_아무것도_안_바뀐다(self, applied):
        cur, _ = applied
        import psycopg2
        before = (listing(cur), bands(cur))
        with pytest.raises(psycopg2.errors.DuplicateTable):
            cur.execute(read(MIG))
        cur.execute("rollback")
        assert (listing(cur), bands(cur)) == before

    def test_건수_줄의_SQL_이_실제로_센다(self, new_db):
        cur = new_db("count_run")
        cur.execute(read(MIG))
        cur.execute(post_load.TX_FLOOR_FIX_SQL)
        assert post_load.judge_tx_floor_fix(cur.fetchone()[0]) == (18, 17, 0, 0)     # 거래 18 · 땅 17
        # 실거래에서 사라진 거래 번호 하나 — 다시 굽기 전에는 낡은 번호로 잡히고, 다시 구우면 없어진다.
        cur.execute("delete from transaction where tx_id = 'ten_to_one'")
        cur.execute(post_load.TX_FLOOR_FIX_SQL)
        assert post_load.judge_tx_floor_fix(cur.fetchone()[0]) == (18, 16, 1, 0)
        cur.execute("refresh materialized view concurrently {}".format(FIX))
        cur.execute(post_load.TX_FLOOR_FIX_SQL)
        assert post_load.judge_tx_floor_fix(cur.fetchone()[0]) == (17, 16, 0, 0)
        # 새로 들어온 거래: 이미 바른 층이 있는 짝이 있으면(땅·층·면적 같음) 굽기 전에 1건으로 보이고, 면적이나 거래 종류가 다르면 안 센다.
        for tid, area, kind in (("late_twin", "16.00", "집합"), ("late_other", "16.01", "집합"), ("late_kind", "16.00", "일반")):
            cur.execute("insert into transaction (tx_id, pnu, sigungu_code, floor_no, bld_area_m2, price_won, contract_ym,"
                        " tx_type, main_use) values (%s, %s, '11680', 80, %s, 1000000, to_char(now(), 'YYYYMM'),"
                        " %s, '판매')", (tid, PNU["eighty"], area, kind))
        cur.execute(post_load.TX_FLOOR_FIX_SQL)
        assert post_load.judge_tx_floor_fix(cur.fetchone()[0]) == (17, 16, 0, 1)
        cur.execute("refresh materialized view concurrently {}".format(FIX))
        cur.execute(post_load.TX_FLOOR_FIX_SQL)
        assert post_load.judge_tx_floor_fix(cur.fetchone()[0]) == (18, 16, 0, 0)

    def test_잃은_거래를_진짜_창고에서_센다(self, new_db, monkeypatch):
        """대장이 바뀌어 근거가 사라진 거래 둘은 잃은 것, 실거래에서 지워진 거래 하나는 잃은 것이 아니다."""
        cur = new_db("lost_run")
        cur.execute(read(MIG))

        def query(sql):
            cur.execute(sql)
            return str(cur.fetchone()[0])
        monkeypatch.setattr(post_load, "query_one", query)
        before = post_load.read_tx_floor_fix_ids()
        assert sorted(before) == MOVED
        cur.execute("delete from unit where pnu = %s", (PNU["eighty"],))
        cur.execute("delete from transaction where tx_id = 'ten_to_one'")
        cur.execute("refresh materialized view concurrently {}".format(FIX))
        assert post_load.report_tx_floor_fix(before) == (15, 15, 0, 0, 2)

    def test_전각_숫자_호_하나로_굽기가_멈추지_않는다(self, new_db):
        """정렬 규칙이 ICU 인 창고에서는 `\\d` 가 전각 숫자도 잡아 ::int 에서 굽기 전체가 멈췄다(검사 실측)."""
        cur = new_db("icu_run", icu=True)
        wide = "\uff15\uff10\uff10\uff11\ud638"      # 전각 5001 + 「호」
        cur.execute("select %s ~ '^\\d'", (wide,))
        assert cur.fetchone() == (True,)                  # 양성 대조 — 이 창고에서는 정말 전각도 숫자로 잡힌다
        cur.execute("insert into unit (pnu, ho, floor_no, excl_area_m2) values (%s, %s, 5, 33.05)",
                    (PNU["lead_only"], wide))
        cur.execute(read(MIG))
        cur.execute("select tx_id from {} order by 1".format(FIX))
        assert [r[0] for r in cur.fetchall()] == MOVED

    def test_굽는_차례에_뜻이_있다(self, new_db):
        """대장이 바뀌면 구 단가만 갱신해서는 옛 층대로 남고, post_load 의 차례대로 갱신하면 따라온다."""
        cur = new_db("order_run")
        cur.execute(read(MIG))
        assert bands(cur)["1층"] == 7
        cur.execute("delete from unit where pnu = %s", (PNU["ten_to_one"],))
        cur.execute("refresh materialized view concurrently {}".format(STATS))
        assert bands(cur)["1층"] == 7                          # 바른 층 표가 옛것이라 그대로
        both = [mv for mv in post_load.REFRESH_MVS if mv in (FIX, STATS)]
        assert len(both) == 2
        for stmt in post_load.build_refresh_sql(both).splitlines():
            cur.execute(stmt)
        assert bands(cur)["1층"] == 6

    def test_빈_창고에서도_선다(self, new_db):
        cur = new_db("empty_run", samples=False)
        # 새 요약표 없이 목록 함수를 먼저 만들면 깨진다 — 정본에서 요약표가 위에 있어야 하는 까닭.
        import psycopg2
        with pytest.raises(psycopg2.errors.UndefinedTable):
            cur.execute(fn_block("list_parcel_transactions", read(SCHEMA)))
        cur.execute(read(MIG))
        cur.execute("refresh materialized view concurrently {0}; refresh materialized view concurrently {1};"
                    .format(FIX, STATS))
        cur.execute("select count(*) from {}".format(FIX))
        assert cur.fetchone() == (0,)
        cur.execute("select count(*) from api.list_parcel_transactions(%s)", (PNU["ten_to_one"],))
        assert cur.fetchone() == (0,)
        assert set(bands(cur).values()) == {0}

    def test_머리말의_되돌리기가_적용_전으로_돌려놓는다(self, new_db):
        """머리말이 가리키는 원장 행을 실제로 꺼내 돌린다 — 행 번호가 틀리면 여기서 깨진다."""
        cur = new_db("rollback_run")
        before = (listing(cur), bands(cur))
        cur.execute(read(MIG))
        assert (listing(cur), bands(cur)) != before
        refs = re.findall(r"= (2026-\S+\.sql) (\d+)-(\d+)행", read(MIG))
        assert [r[0] for r in refs] == [os.path.basename(MIG_LIST_OLD), os.path.basename(MIG_STATS_OLD)]
        parts = ["\n".join(read(os.path.join(MIGS, f)).split("\n")[int(a) - 1:int(b)]) for f, a, b in refs]
        cur.execute("begin;\n" + "\n".join(parts) + "\ndrop materialized view if exists {};\ncommit;".format(FIX))
        assert (listing(cur), bands(cur)) == before
        cur.execute("select to_regclass(%s)", (FIX,))
        assert cur.fetchone() == (None,)
        cur.execute("select has_table_privilege('anon', %s, 'select')", (STATS,))
        assert cur.fetchone() == (False,)
