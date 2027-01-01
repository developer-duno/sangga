# -*- coding: utf-8 -*-
"""scripts/collectors/load_found_tx.py 단위 테스트 — DB 없이(가짜 dbx). 진짜 창고에 넣어 보는 시험은
tests/test_found_tx_migration.py 에 있다. 결과표의 값은 전부 지어냈다."""

import hashlib
import json
import os
import sys

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_COLLECTORS_DIR = os.path.join(_ROOT, "scripts", "collectors")
if _COLLECTORS_DIR not in sys.path:
    sys.path.insert(0, _COLLECTORS_DIR)

import load_found_tx as L  # noqa: E402

PA, PB = "1199910100104120000", "3099910100100070001"
HEADER = "found_id,pnu,kind,contract_ym,contract_day,area_m2,land_area_m2,price_won"
ROWS = (
    ["1", PA, "whole", "202612", "29", "500.00", "200.00", "4300000000"],
    ["2", PA, "unit", "202312", "", "33.10", "", "265000000"],
    ["3", PB, "whole", "200601", "1", "80.00", "", "90000000"],
)


def make(tmp_path, edits=(), meta=None, header=HEADER, name="20270102"):
    """결과표 + meta. edits = (줄, 칸, 값) 들. 지문·줄 수는 고친 뒤의 파일에 맞춘다(관문 하나만 어기게)."""
    rows = [list(r) for r in ROWS]
    for i, c, v in edits:
        rows[i][c] = v
    path = tmp_path / (name + ".csv")
    path.write_bytes((header + "\n" + "".join(",".join(r) + "\n" for r in rows)).encode("utf-8"))
    kinds = [r[2] for r in rows]
    m = {"built_on": "2027-01-02", "last_ym": "202612", "rows": len(rows), "whole": kinds.count("whole"),
         "unit": kinds.count("unit"), "ledger": "x", "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
         "score": {"scored": 10000, "right": 9950, "wrong": 50}}
    m.update(meta or {})
    (tmp_path / (name + ".meta.json")).write_text(json.dumps(m), encoding="utf-8")
    return str(path)


class FakeDbx:
    """dbx 자리 — 시험이 운영 창고로 갈 길을 막고, 보낸 SQL 을 모은다."""

    def __init__(self, rc=None):
        self.calls, self.rc = [], rc

    def run_sql(self, sql, quiet=False):
        self.calls.append(sql)
        if self.rc is None:
            raise AssertionError("운영 DB 금지 — 시험이 적재 SQL 을 보내려 했습니다")
        return self.rc


@pytest.fixture(autouse=True)
def dbx(monkeypatch):
    fake = FakeDbx()
    monkeypatch.setitem(sys.modules, "dbx", fake)
    return fake


def test_dry_run_passes_and_writes_nothing(tmp_path, capsys, dbx):
    path = make(tmp_path)
    before = sorted(os.listdir(tmp_path))
    assert L.main(["--csv", path, "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "줄 3(통째 2 · 칸 1) · 땅 2곳" in out and "관문 통과" in out
    assert dbx.calls == [] and sorted(os.listdir(tmp_path)) == before


@pytest.mark.parametrize("edit,code", [
    ((1, 0, "3"), "⒞"),
    ((0, 1, "119991010010412000"), "⒟"),        # 18자리
    ((0, 1, "2699910100104120000"), "⒟"),        # 다른 시도
    ((0, 3, "202613"), "⒠"), ((0, 3, "200512"), "⒠"), ((0, 3, "202702"), "⒠"),   # 빌드(202701) 뒤의 달
    ((0, 4, "32"), "⒠"), ((0, 4, "0"), "⒠"),
    ((0, 2, "집합"), "⒡"),
    ((1, 3, "202401"), "⒡"),                      # 칸은 202312 까지
    ((0, 5, "0.00"), "⒢"), ((0, 5, ""), "⒢"), ((0, 7, "0"), "⒢"), ((0, 7, "-5"), "⒢"),
    ((0, 6, "0"), "⒢"), ((1, 6, "10.00"), "⒢"),   # 칸에는 땅 넓이가 없다
])
def test_row_gates(tmp_path, capsys, edit, code):
    assert L.main(["--csv", make(tmp_path, [edit])]) == 1          # 실적재 길이어도 창고에 안 닿는다
    err = capsys.readouterr().err
    assert "  " + code + " 1건" in err


@pytest.mark.parametrize("meta,word", [
    ({"rows": 4}, "meta rows 4"), ({"whole": 1}, "meta whole 1"), ({"sha256": "0"}, "지문"),
    ({"score": {"scored": 9999, "right": 9999}}, "채점"), ({"score": {"scored": 10000, "right": 9949}}, "채점"),
    ({"last_ym": "2026"}, "last_ym"), ({"built_on": "어제"}, "built_on"),
])
def test_meta_gates(tmp_path, capsys, meta, word):
    assert L.main(["--csv", make(tmp_path, meta=meta)]) == 1
    assert word in capsys.readouterr().err


def test_missing_files_and_header(tmp_path, capsys):
    assert L.main(["--csv", str(tmp_path / "없음.csv")]) == 1
    assert L.main(["--csv", make(tmp_path, header=HEADER.replace("price_won", "price"))]) == 1
    assert "⒝" in capsys.readouterr().err
    path = make(tmp_path)
    os.remove(path.replace(".csv", ".meta.json"))
    assert L.main(["--csv", path]) == 1
    assert "짝 meta" in capsys.readouterr().err


def test_newest_result_is_picked(tmp_path):
    for n in ("20270102.csv", "20270205.csv", "20270102.meta.json", "zz.csv"):
        (tmp_path / n).write_text("")
    assert os.path.basename(L.default_csv(str(tmp_path))) == "20270205.csv"
    assert L.default_csv(str(tmp_path / "없음")) is None


def test_real_load_sends_one_transaction(tmp_path, monkeypatch):
    fake = FakeDbx(rc=0)
    monkeypatch.setitem(sys.modules, "dbx", fake)
    assert L.main(["--csv", make(tmp_path)]) == 0
    sql, = fake.calls
    assert sql.startswith("begin;") and sql.rstrip().endswith("commit;") and sql.count("commit;") == 1
    assert sql.index("lock_timeout") < sql.index("delete from tx_found;") < sql.index("insert into tx_found_release")
    code = "\n".join(ln for ln in sql.splitlines() if not ln.startswith("--"))
    assert "tx_found_hidden" not in code
    assert "truncate" not in code.lower()          # 적재 중에 부른 손님이 빈 목록을 받는다


def test_psql_failure_code_is_passed_on(tmp_path, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "dbx", FakeDbx(rc=3))
    assert L.main(["--csv", make(tmp_path)]) == 3
    assert "적재 실패" in capsys.readouterr().err
