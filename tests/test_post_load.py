# -*- coding: utf-8 -*-
"""scripts/post_load.py 1:1 단위 테스트.

여기서 지키는 것은 "적재 후 마무리가 조용히 반쪽이 되는 것"이다. 넷 다
**에러 없이** 틀리는 종류라 사람 눈으로는 안 잡힌다:
  1) ANALYZE 대상에서 큰 표가 빠짐 → 통계가 낡아 화면이 느려진다
  2) `concurrently` 가 빠짐 → 갱신 중 검색이 통째로 잠긴다
  3) 신선도 판정이 헐거워짐 → 낡은 요약표를 "신선"이라 보고한다
  4) 지도 상권 파일 검사가 빠짐 → 지도만 옛날 상권을 계속 보여준다(2026-08-14 신설)

공용 설정 파일(conftest.py) 없이 이 파일 안에서 import 경로를 직접 해결한다
(tests/test_backup_raw.py 와 동일한 방식).
"""

import os
import re
import shutil
import socket
import subprocess
import sys
import time
from datetime import datetime

import pytest

SCRIPTS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"
)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import post_load  # noqa: E402


@pytest.fixture
def map_is_fresh(monkeypatch):
    """지도 파일 검사만 빼고 본다.

    ⚠️ 이 stub 이 없으면 `main()` 이 **레포에 실제로 있는** public/districts.geojson 을
       읽어 라이브(가짜 mock 값)와 대조하게 돼, 이 반의 관심사와 상관없이 결과가 흔들린다.
       지도 검사 자체는 아래 TestMapFreshness 가 따로 본다.
    """
    monkeypatch.setattr(post_load, "report_map_freshness",
                        lambda: ({"district_cnt": 0, "max_computed_at": ""}, False))


@pytest.fixture
def tx_window_is_fresh(monkeypatch):
    """실거래 단가 창 검사만 빼고 본다 (map_is_fresh 와 같은 이유 — 관심사 분리).

    이 stub 이 없으면 `main()` 이 라이브 mv_sigungu_tx_stats 를 물으러 가거나,
    mock 된 query_one 의 엉뚱한 답을 창으로 오해해 이 반의 관심사와 상관없이 흔들린다.
    창 판정 자체는 아래 TestTxWindowStale 이 따로 본다.
    """
    monkeypatch.setattr(post_load, "report_tx_window_freshness",
                        lambda: ("202408", "202408", False))


@pytest.fixture
def coverage_is_fresh(monkeypatch):
    """각주 집계 검사만 빼고 본다 (위 둘과 같은 이유 — 관심사 분리).

    이 stub 이 없으면 `main()` 이 라이브 mv_coverage_stats 를 물으러 가거나, mock 된
    query_one 의 엉뚱한 답을 분기로 오해한다. 판정 자체는 TestCoverageStale 이 따로 본다.
    """
    monkeypatch.setattr(post_load, "report_coverage_freshness",
                        lambda: ("202606", "202606", False))


@pytest.fixture
def industry_mix_is_fresh(monkeypatch):
    """업종 분포 표 검사만 빼고 본다 (위 셋과 같은 이유 — 관심사 분리).

    이 stub 이 없으면 `main()` 이 mock 된 query_one 의 엉뚱한 답("v_floor_stack" 등)을
    분기로 오해해 이 반의 관심사와 상관없이 흔들린다. 판정 자체는 아래
    TestIndustryMixStale 이 따로 본다.
    """
    monkeypatch.setattr(post_load, "report_industry_mix_freshness",
                        lambda: ("202606", "202606", False))


@pytest.fixture
def no_anon_writes(monkeypatch):
    """공개 롤 쓰기권한 점검만 빼고 본다 (위 넷과 같은 이유 — 관심사 분리).

    이 stub 이 없으면 `main()` 이 mock 된 query_one 의 엉뚱한 답("v_floor_stack" 등)을
    **쓸 수 있는 표 이름**으로 오해해 이 반의 관심사와 상관없이 결과가 흔들린다.
    판정 자체는 아래 TestWriteExposure 가 따로 본다.
    """
    monkeypatch.setattr(post_load, "report_write_exposure", lambda: [])


@pytest.fixture(autouse=True)
def p7_alarms_quiet(monkeypatch):
    """P7 경보 셋(느려짐·정본 색인·정본 함수)은 이 파일의 관심사가 아니다 — 늘 뺀다.

    이 stub 이 없으면 `main(["--check"])` 가 mock 된 query_one 의 답을 색인·함수 목록으로
    오해해 [사고](종료 코드 1)를 내고, 느려짐 경보는 **진짜 data/logs/ 에 스냅샷을 쓴다**.
    판정 자체는 tests/test_post_load_check_alarms.py 가 따로 본다.
    """
    monkeypatch.setattr(post_load, "report_slow_functions", lambda: [])
    monkeypatch.setattr(post_load, "report_canonical_indexes", lambda: [])
    monkeypatch.setattr(post_load, "report_function_drift", lambda: [])
    # 별관 경보(2026-10-05)도 같은 까닭으로 뺀다 — 판정은 tests/test_post_load_toast.py.
    monkeypatch.setattr(post_load, "report_toast_evictions", lambda: [])
    # 실거래 용도 이름 7종 밖(2026-10-18a · 결정 0040)도 뺀다 — 판정은 tests/test_price_use_group_migration.py.
    monkeypatch.setattr(post_load, "report_tx_main_use_unknown", lambda: 0)
    # 실거래의 바른 층 건수(2026-12-31b · 결정 0050)도 뺀다 — 판정·배선은 tests/test_tx_floor_fix_migration.py.
    monkeypatch.setattr(post_load, "read_tx_floor_fix_ids", lambda: set())
    monkeypatch.setattr(post_load, "report_tx_floor_fix", lambda before: (466, 32, 0, 0, 0))
    monkeypatch.setattr(post_load, "report_tx_floor_fix_freshness", lambda: (466, 0, False))
    # 분기 표지(2026-10-07a · 결정 0035)도 뺀다 — 판정·배선은 아래 TestSnapshotRelease 가 본다.
    monkeypatch.setattr(post_load, "report_snapshot_release", lambda *a: (False, False))
    # 건축물대장 판 표지(2026-10-15a)도 뺀다 — 판정·진짜 배선은 tests/test_freshness_monthly_rules_migration.py.
    monkeypatch.setattr(post_load, "report_ledger_release", lambda: False)
    # 가게 이력 표지(2026-11-01a · 결정 0045 PR④)도 뺀다 — 판정·배선은 아래 TestStoreHistoryRelease.
    monkeypatch.setattr(post_load, "report_store_history_release", lambda: None)
    # 부동산원 종류별 짝 신선도(#422)도 뺀다 — 판정·배선은 아래 TestRoneTypeLag.
    monkeypatch.setattr(post_load, "report_rone_type_lag", lambda: None)
    # 되찾은 옛 거래 표지(2027-01-02a)도 뺀다 — 판정·배선은 아래 TestFoundTxRelease.
    monkeypatch.setattr(post_load, "report_found_tx_release", lambda: None)
    monkeypatch.setattr(post_load, "precheck_snapshot_release", lambda: (False, "202606", ""))
    # 가게 이름 요약표 분기(2026-10-07 · 일곱 번째 판정)도 뺀다 — 판정은 아래 TestStoreNamesFreshness.
    monkeypatch.setattr(post_load, "report_store_names_freshness", lambda: ("202606", "202606", False))
    # 층 분포 표 분기·합 대조(2026-10-09b · 물결 2-2)도 뺀다 — 판정은 아래 TestIndustryFloorChecks.
    monkeypatch.setattr(post_load, "report_industry_floor_freshness", lambda: ("202606", "202606", False))
    monkeypatch.setattr(post_load, "report_industry_floor_consistency", lambda: ("0", False))
    # 업종 가운데값 표 분기·모집단 대조(2026-10-12a · 물결 2-3)도 뺀다 — 판정은 아래 TestIndustryMedianChecks.
    monkeypatch.setattr(post_load, "report_industry_median_freshness", lambda: ("202606", "202606", False))
    monkeypatch.setattr(post_load, "report_industry_median_consistency", lambda: ("0", False))
    monkeypatch.setattr(post_load, "report_industry_median_m_freshness", lambda: ("202606", "202606", False))
    monkeypatch.setattr(post_load, "report_industry_median_m_consistency", lambda: ("0", False))


# ── 1. ANALYZE 대상 ─────────────────────────────────────────────────────────


class TestBuildAnalyzeSql:
    def test_covers_the_tables_that_bulk_loads_touch(self):
        """대량 적재가 건드리는 표가 빠지면 그 표만 낡은 채로 남는다."""
        sql = post_load.build_analyze_sql()
        for t in ("parcel", "unit_business", "building", "building_floor"):
            assert "vacuum (analyze) {};".format(t) in sql, (
                "{} 가 갱신 대상에서 빠졌습니다".format(t)
            )

    def test_uses_vacuum_not_just_analyze(self):
        """⛔ analyze 만으로는 **가시성 지도**가 안 고쳐진다.

        2026-08-13 실측: 전국 시드 뒤 각주 뷰가 Heap Fetches 232,890 · 956ms 로
        되돌아갔고, `vacuum (analyze)` 한 번에 Heap Fetches 0 · 화면 0.31초가 됐다.
        analyze 로만 되돌리면 이 회귀가 조용히 재발한다(에러는 안 난다).
        """
        assert post_load.build_analyze_sql(("t",)).startswith("vacuum (analyze)"), (
            "analyze 만 돌리면 인덱스 전용 조회가 행마다 힙을 다시 방문합니다"
        )

    def test_one_statement_per_line(self):
        sql = post_load.build_analyze_sql(("a", "b"))
        assert sql == "vacuum (analyze) a;\nvacuum (analyze) b;"

    def test_empty_list_makes_empty_sql(self):
        assert post_load.build_analyze_sql(()) == ""


# ── 2. 요약표 갱신 ──────────────────────────────────────────────────────────


class TestBuildRefreshSql:
    def test_uses_concurrently(self):
        """⛔ 빼면 갱신이 끝날 때까지 그 표를 읽는 검색이 잠긴다."""
        assert "concurrently" in post_load.build_refresh_sql()

    def test_targets_the_search_summary(self):
        # 검색 요약표는 반드시 대상에 있어야 한다(순서·다른 표는 아래 전용 검사에서 본다).
        assert "concurrently mv_search_parcel;" in post_load.build_refresh_sql()

    def test_custom_target(self):
        assert post_load.build_refresh_sql("x") == "refresh materialized view concurrently x;"


# ── 3. 신선도 판정 ──────────────────────────────────────────────────────────


class TestIsStale:
    """요약표 행수 == count(distinct building.pnu) 는 **등식**이다(building.pnu 가 parcel 참조).

    추정이 아니라 반드시 성립해야 하는 값이라, 다르면 갱신을 빼먹은 것이 확정된다.
    """

    def test_same_counts_are_fresh(self):
        assert post_load.is_stale(188442, 188442) is False

    def test_fewer_rows_is_stale(self):
        """건물이 늘었는데 갱신을 안 한 경우 — 새 건물이 검색에서 빠진다."""
        assert post_load.is_stale(188442, 190000) is True

    def test_more_rows_is_also_stale(self):
        """건물이 줄었는데 갱신을 안 한 경우도 낡은 것이다(없는 건물이 검색된다)."""
        assert post_load.is_stale(190000, 188442) is True

    def test_accepts_strings_from_psql(self):
        """psql -tA 는 문자열을 준다. '188442' 와 188442 를 다르다고 하면 안 된다."""
        assert post_load.is_stale("188442", "188442") is False
        assert post_load.is_stale("188442", "188443") is True


class TestBuildFreshnessSql:
    def test_compares_summary_against_distinct_building_pnu(self):
        sql = post_load.build_freshness_sql()
        assert "count(*) from mv_search_parcel" in sql
        assert "count(distinct pnu) from building" in sql

    def test_returns_one_delimited_value(self):
        """한 줄로 받아 쪼갠다 — 구분자가 빠지면 report_freshness 가 깨진다."""
        assert "'|'" in post_load.build_freshness_sql()


# ── 4. 인자 파싱 ────────────────────────────────────────────────────────────


class TestParseArgs:
    def test_default_is_apply_not_check(self):
        assert post_load.parse_args([])["check"] is False

    def test_check_flag(self):
        assert post_load.parse_args(["--check"])["check"] is True

    def test_unknown_arg_raises(self):
        """오타를 조용히 무시하면 '확인만'이 '실제 실행'으로 바뀐다."""
        with pytest.raises(ValueError) as e:
            post_load.parse_args(["--chek"])
        assert "알 수 없는 인자" in str(e.value)

    def test_help_is_rejected_not_silently_ignored(self):
        with pytest.raises(ValueError):
            post_load.parse_args(["--help"])


# ── 5. 흐름 (DB 없이) ───────────────────────────────────────────────────────


class TestMainFlow:
    def test_check_returns_1_when_stale(
        self, monkeypatch, map_is_fresh, tx_window_is_fresh, coverage_is_fresh,
        industry_mix_is_fresh, no_anon_writes
    ):
        """CI·다른 스크립트가 종료 코드로 받아 쓸 수 있어야 한다."""
        monkeypatch.setattr(post_load, "query_one", lambda sql: "100|200")
        assert post_load.main(["--check"]) == 1

    def test_check_returns_0_when_fresh(
        self, monkeypatch, map_is_fresh, tx_window_is_fresh, coverage_is_fresh,
        industry_mix_is_fresh, no_anon_writes
    ):
        # --check 는 일곱 가지를 묻는다(요약표 신선도 · 지도 파일 · 실거래 창 ·
        # 각주 집계 · 업종 분포 · 공개키 읽기 · 공개키 쓰기) — mock 도 갈라 답해야 한다.
        # 여기 관심사는 앞의 하나뿐이라 나머지는 fixture 로 빼 둔다.
        monkeypatch.setattr(post_load, "query_one",
                            lambda sql: "200|200" if "count(" in sql else "")
        assert post_load.main(["--check"]) == 0

    def test_check_never_writes(
        self, monkeypatch, map_is_fresh, tx_window_is_fresh, coverage_is_fresh,
        industry_mix_is_fresh, no_anon_writes
    ):
        """--check 는 읽기만 해야 한다 — 실수로 갱신을 돌리면 안 된다."""
        calls = []
        monkeypatch.setattr(post_load, "query_one",
                            lambda sql: "200|200" if "count(" in sql else "")
        monkeypatch.setattr(post_load.dbx, "run_sql",
                            lambda *a, **k: calls.append(a) or 0)
        post_load.main(["--check"])
        assert calls == []

    def test_apply_runs_analyze_then_refresh_then_rechecks(
        self, monkeypatch, capsys, map_is_fresh, tx_window_is_fresh, coverage_is_fresh,
        industry_mix_is_fresh
    ):
        """했다고 믿지 않고 **다시 재는지**까지 확인한다.

        성공하면 끝에 '--check 도 돌리라' 한 줄(2026-10-06 — 권한·옛 문·색인·별관은 여기서 안 돈다)."""
        ran = []
        monkeypatch.setattr(post_load.dbx, "run_sql",
                            lambda sql, **k: ran.append(sql) or 0)
        checked = []
        monkeypatch.setattr(post_load, "query_one",
                            lambda sql: checked.append(sql) or "200|200")
        assert post_load.main([]) == 0
        # vacuum → 분기와 무관한 다섯(자동커밋) → 분기 셋 + 표지 한 트랜잭션(2026-10-07).
        assert len(ran) == 3 and "vacuum (analyze)" in ran[0] and "refresh" in ran[1]
        assert ran[2] == post_load.build_publish_tx_sql()
        assert len(checked) == 1
        out = capsys.readouterr().out
        assert out.rstrip().splitlines()[-1] == "  ⓘ 권한·옛 문 닫힘·색인·함수 일치·느려짐·별관 점검은 여기서 안 돕니다 — 이어서 python scripts/post_load.py --check"

    def test_output_survives_being_piped_to_a_file(
        self, monkeypatch, map_is_fresh, tx_window_is_fresh, coverage_is_fresh,
        industry_mix_is_fresh, no_anon_writes
    ):
        """⛔ 리다이렉트(`> 파일`)·파이프·CI 로그에서 죽지 않아야 한다 (2026-08-22 실측).

        콘솔에 바로 찍을 때는 멀쩡하던 것이 `> 파일` 로 넘기는 순간 파이썬이 cp949 로
        인코딩해 **em dash(—) 한 글자에서 통째로 터졌다.** 그것도 점검을 다 마치고
        결과를 찍는 도중이라, 종료 코드만 보면 "점검 실패"로 오해하게 된다.
        형제 스크립트들(build_district_geojson.py 등)이 쓰는 처방을 여기도 건다.
        """
        calls = []

        class FakeStdout:
            def isatty(self):
                return False

            def reconfigure(self, **kw):
                calls.append(kw)

            def write(self, s):
                return len(s)

            def flush(self):
                pass

        monkeypatch.setattr(sys, "stdout", FakeStdout())
        monkeypatch.setattr(post_load, "query_one",
                            lambda sql: "200|200" if "count(" in sql else "")
        post_load.main(["--check"])
        assert calls == [{"encoding": "utf-8", "errors": "replace"}], (
            "파이프로 넘길 때 stdout 을 UTF-8 로 다시 잡지 않으면 한글 출력이 죽는다"
        )

    def test_apply_stops_when_analyze_fails(self, monkeypatch, capsys):
        """앞이 실패했는데 뒤를 계속 돌면 '성공했다'는 착각이 남는다."""
        monkeypatch.setattr(post_load.dbx, "run_sql", lambda sql, **k: 2)
        monkeypatch.setattr(post_load, "query_one",
                            lambda sql: pytest.fail("실패했는데 신선도를 재면 안 됩니다"))
        assert post_load.main([]) == 2
        assert "--check" not in capsys.readouterr().out

    def test_apply_reports_failure_when_still_stale_after_refresh(
        self, monkeypatch, capsys, map_is_fresh, tx_window_is_fresh, coverage_is_fresh,
        industry_mix_is_fresh
    ):
        """갱신을 돌렸는데도 안 맞으면 성공으로 끝내면 안 된다."""
        monkeypatch.setattr(post_load.dbx, "run_sql", lambda sql, **k: 0)
        monkeypatch.setattr(post_load, "query_one", lambda sql: "100|200")
        assert post_load.main([]) == 1
        assert "이어서 python scripts/post_load.py --check" not in capsys.readouterr().out


# ── 5-b. 실거래 단가 창 신선도 (2026-08-15 신설 — 결정 0012 Stage A) ────────


class TestTxWindowStale:
    """창은 갱신하는 순간 굳는다 — 오래 안 돌리면 "최근 24개월" 문구만 조용히 낡는다.

    독립 리뷰(2026-08-15)가 잡은 구멍: window_from 은 화면에서 항상 사실을 말하지만,
    "최근 24개월"이라는 앞 문구는 갱신을 미루면 거짓이 된다. 그래서 --check 가 잰다.
    """

    def test_same_month_is_fresh(self):
        assert post_load.is_tx_window_stale("202408", "202408") is False

    def test_one_month_drift_is_normal(self):
        """갱신 직후에도 달이 바뀌면 1개월 차이가 난다 — 경계 오차는 낡음이 아니다."""
        assert post_load.is_tx_window_stale("202408", "202409") is False
        assert post_load.is_tx_window_stale("202409", "202408") is False

    def test_two_months_drift_is_stale(self):
        assert post_load.is_tx_window_stale("202408", "202410") is True

    def test_year_boundary_is_one_month_not_eightynine(self):
        """202412↔202501 은 1개월 차이다 — 문자열 뺄셈이면 89 로 오판한다."""
        assert post_load.is_tx_window_stale("202412", "202501") is False

    def test_empty_table_is_stale(self):
        """행이 0개면 창 자체가 없다 — '검사할 게 없다'고 넘어가면 빈 표가 정상이 된다."""
        assert post_load.is_tx_window_stale("", "202408") is True
        assert post_load.is_tx_window_stale(None, "202408") is True

    def test_garbage_is_stale(self):
        assert post_load.is_tx_window_stale("24개월", "202408") is True


class TestExpectedTxWindowFrom:
    def test_subtracts_24_months(self):
        assert post_load.expected_tx_window_from(datetime(2026, 8, 15)) == "202408"

    def test_january_rolls_into_previous_year(self):
        assert post_load.expected_tx_window_from(datetime(2026, 1, 3)) == "202401"

    def test_december(self):
        assert post_load.expected_tx_window_from(datetime(2026, 12, 31)) == "202412"


# ── 5-c. 업종 분포 표 신선도 (2026-08-22 신설 — 결정 0014) ─────────────────


class TestIndustryMixStale:
    """이 표는 "최신 분기"를 담는데, 어느 분기가 최신인지는 **구울 때** 굳는다.

    갱신을 빼먹으면 층별 화면의 업종 분포만 옛 분기를 말한다. 더 고약한 것은 화면에
    적히는 "○○년 ○분기 기준" 문구도 그 옛 분기를 **정직히** 말한다는 점이다 — 화면만
    보면 아무 이상이 없어 보인다. 그래서 표와 원본을 등식으로 견준다.
    """

    def test_same_quarter_is_fresh(self):
        assert post_load.is_industry_mix_stale("202606", "202606") is False

    def test_older_quarter_is_stale(self):
        assert post_load.is_industry_mix_stale("202603", "202606") is True

    def test_empty_table_is_stale(self):
        """굽지 않았으면 화면에서 섹션이 통째로 사라진다 — 조용한 실종이라 잡아야 한다."""
        assert post_load.is_industry_mix_stale("", "202606") is True
        assert post_load.is_industry_mix_stale(None, "202606") is True

    def test_no_store_data_is_not_stale(self):
        """점포 자료가 아예 없는 새 환경에서 헛경보를 내지 않는다 — 견줄 것이 없다."""
        assert post_load.is_industry_mix_stale("", "") is False
        assert post_load.is_industry_mix_stale(None, None) is False

    def test_whitespace_is_trimmed_not_treated_as_drift(self):
        """char(6) 컬럼이라 psql 이 공백을 붙여 줄 수 있다 — 그걸 낡음으로 오판하면 안 된다."""
        assert post_load.is_industry_mix_stale(" 202606 ", "202606") is False

    def test_check_returns_1_when_industry_mix_is_stale(
        self, monkeypatch, map_is_fresh, tx_window_is_fresh, coverage_is_fresh,
        no_anon_writes
    ):
        """⛔ 업종 분포만 낡아도 --check 는 1 이어야 한다.

        이 배선이 빠지면 판정 함수가 아무리 정확해도 아무도 안 물어본다
        (바로 아래 각주 집계 반이 같은 이유로 두는 시험과 한 쌍이다).
        """
        monkeypatch.setattr(
            post_load, "query_one",
            lambda sql: ("202603|202606" if "mv_district_industry_mix" in sql
                         else ("200|200" if "count(" in sql else "")))
        assert post_load.main(["--check"]) == 1


# ── 5-d. 각주 집계 신선도 (2026-08-22d 신설 — 사전계산의 유일한 대가) ────────


class TestCoverageStale:
    """각주 집계는 갱신하는 순간 계산돼 굳는다.

    2026-08-22d 부터 이 값을 미리 계산해 둔다(실시간 집계는 277만 행 대조로 2~5초라
    공개 호출의 3초 제한을 넘나들었다). 미리 계산해 두는 값이 치르는 대가는 정확히
    하나 — **갱신을 잊으면 조용히 낡는다.** 그 하나를 여기서 등식으로 잡는다.
    """

    def test_same_quarter_is_fresh(self):
        assert post_load.is_coverage_stale("202606", "202606") is False

    def test_different_quarter_is_stale(self):
        """새 분기를 적재하고 post_load 를 안 돌린 상태 — 각주만 옛 결측률을 말한다."""
        assert post_load.is_coverage_stale("202603", "202606") is True

    def test_empty_table_is_stale(self):
        """표가 비어 있으면 각주가 통째로 사라진다 — '검사할 게 없다'로 넘기면 안 된다."""
        assert post_load.is_coverage_stale("", "202606") is True
        assert post_load.is_coverage_stale(None, "202606") is True

    def test_missing_source_is_stale(self):
        """대조할 기준이 없으면 '신선하다'고 말할 근거도 없다."""
        assert post_load.is_coverage_stale("202606", "") is True

    def test_whitespace_is_trimmed(self):
        """psql 출력에는 공백이 섞인다 — 안 다듬으면 같은 분기를 다르다고 본다."""
        assert post_load.is_coverage_stale(" 202606 ", "202606") is False

    def test_sql_compares_the_matview_against_the_source(self):
        """엉뚱한 표를 물으면 판정이 통째로 헛돈다."""
        sql = post_load.build_coverage_freshness_sql()
        assert "mv_coverage_stats" in sql
        # 2026-10-07a(결정 0035)부터 원본 max() 가 아니라 표지의 다 들어온 분기와 견준다.
        assert "loaded_ym from snapshot_release" in sql
        assert "from unit_business" not in sql

    def test_check_returns_1_when_coverage_is_stale(
        self, monkeypatch, map_is_fresh, tx_window_is_fresh, industry_mix_is_fresh,
        no_anon_writes
    ):
        """⛔ 각주만 낡아도 --check 는 1 이어야 한다.

        이 배선이 빠지면 판정 함수가 아무리 정확해도 아무도 안 물어본다 — 2026-08-22
        독립 리뷰가 잡은 구멍이 정확히 그 형태였다(사전계산으로 바꿔 놓고 낡음 검사는 안 붙임).
        """
        monkeypatch.setattr(
            post_load, "query_one",
            lambda sql: ("202603|202606" if "mv_coverage_stats" in sql
                         else ("200|200" if "count(" in sql else "")))
        assert post_load.main(["--check"]) == 1


# ── 6. 공개키 노출 점검 (2026-08-13 실제 사고에서 신설) ─────────────────────


def allowlist_hits(name, allowlists=None):
    """허용 목록 안에서 **맨 이름이 `name` 인 항목**을 적힌 그대로 모은다(없으면 빈 목록).

    ⛔ 왜 `name not in 목록` 으로 안 보나: 허용 목록은 2026-09-01 부터 `스키마.이름` 꼴이다
       (`"public.v_floor_stack"`). 맨 이름으로 `not in` 을 보면, 금지 이름을 **목록이 실제로
       쓰는 그 꼴**(`"public.app_feedback"`)로 넣는 순간 그대로 초록이다 — 2026-10-02 감사에서
       아래 "절대 넣지 말 것" 시험 여섯이 전부 그랬다. 그래서 스키마를 벗긴 이름으로 견준다.
    ⓘ 벗기는 규칙은 post_load._bare_names 한 곳뿐이다 — 여기서 다시 적지 않는다.
    ⓘ `allowlists` 를 안 주면 **지금의 실제 두 목록**(읽기·부르기)을 본다. 가짜 목록을
       넘길 수 있게 열어 둔 것은 아래 양성 대조가 **같은 함수**를 지나게 하려는 것이다.
    """
    if allowlists is None:
        allowlists = (post_load.ANON_READABLE_ALLOWLIST,
                      post_load.ANON_CALLABLE_ALLOWLIST)
    return [
        q for allow in allowlists for q in allow
        if post_load._bare_names((q,)) == (name,)
    ]


class TestAnonExposure:
    """정적 검사(schema.sql 에 revoke 가 적혀 있나)로는 못 잡는 사고가 있다.

    2026-08-13: 새로 만든 물질화뷰 2개가 Supabase 기본 권한 때문에 **자동으로**
    anon 에게 열렸다. schema.sql 에는 아무 문제가 없었는데 라이브만 뚫려 있었다.
    그래서 이 점검은 반드시 **라이브에 물어본다.**
    """

    def test_allowlist_is_only_what_the_screen_reads(self):
        """허용 목록이 늘어나면 노출면이 늘어난 것이다 — 눈에 띄게 해 둔다.

        확장(PostGIS·pg_trgm)이 만든 것은 SQL 단계에서 제외하므로, 여기 남는 것은
        **전부 우리가 만든 것**이다. 그래서 목록이 짧고, 늘면 바로 눈에 띈다.
        """
        assert post_load.ANON_READABLE_ALLOWLIST == (
            "public.v_floor_stack", "api.v_floor_stack",
            "public.v_coverage_stats", "api.v_coverage_stats",
        )
        assert post_load.ANON_CALLABLE_ALLOWLIST == (
            "api.search_buildings", "api.search_scope", "api.list_open_sigungu",
            "api.list_building_districts",
            "api.list_parcel_transactions", "api.get_sigungu_tx_stats",
            # 구의 지하 거래 낱건(2026-12-31d · 결정 0051) — 땅 번호·주소는 안 나간다(그 답 안에서 매긴 번호만).
            "api.list_sigungu_basement_tx",
            # ⓘ api.list_price_bands(Stage B 참고 시세)는 결정 0041(2026-10-18a)로 지웠다.
            "api.list_industry_mix", "api.list_industry_detail",
            # 업종별 층 분포(2026-10-09b · 물결 2-2). 요약표 mv_district_industry_floor 와 층 묶음
            # 함수 industry_floor_band 는 **여기 없다** — 층 묶음 개수만 나간다.
            "api.list_industry_floors",
            # ⚠️ 유일한 **쓰기** 함수다(2026-08-24b 의견함·오류 기록). 나머지는 전부 읽기.
            "api.submit_feedback",
            # 의견함 주간 알림(2026-08-24c). GitHub Actions 주간 워크플로가 공개키로
            # 부른다 — 숫자만 준다(건수·총량·가장 오래된 글의 나이).
            "api.get_feedback_stats",
            # 국세청 층별 기준시가(2026-08-27a). 표 nts_base_price 는 **여기 없다** —
            # 열리면 전국 249만 호실의 건물명·호수가 그대로 긁힌다. 이 함수는 층별
            # 중앙값까지만 내보낸다(호실별 값은 안 나간다).
            "api.list_base_prices",
            # LH 상가 공고 알림판(2026-08-28a). 표 lh_notice 는 **여기 없다** — 함수가
            # 마감 지난 공고를 빼 주는데 표가 열리면 그 규칙이 통째로 우회된다.
            "api.list_lh_notices",
            # 곧 올라오는 상가 건물(2026-08-28b). 표 arch_permit 은 **여기 없다** —
            # 이 함수는 개수와 기준월만 내보낸다(허가 주소·건물 규모는 안 나간다).
            "api.count_nearby_permits",
            # 상권 임대 동향(2026-08-31a · 결정 0024). 표 rent_stat·district_rone_map 은
            # **여기 없다** — 이 함수는 속한 상권의 조사값만 내보낸다.
            "api.list_rent_stats",
            # 상권 → 건물 다리(2026-08-31b · 결정 0025). 표 district·parcel·building 은
            # **여기 없다** — 열리면 상권 경계(geom)와 전국 24만 동 대장이 그대로 나간다.
            # 점포는 **땅 단위 개수**만 나가고 상호명·업종은 한 글자도 안 나간다.
            "api.list_district_buildings", "api.list_parcel_buildings",
            # ⓘ api.list_price_gate(성적표 공개)는 결정 0041(2026-10-18a)로 표와 함께 지웠다.
            # 이 자료는 언제 것인가(2026-09-05d). 열 갈래 자료의 max() 도장만 내보낸다 —
            # 원본 행은 한 줄도 안 나간다. api_quota_log 는 아예 안 본다.
            "api.get_data_freshness",
            # 동네 매매 단가 흐름(2026-09-09a · 결정 0027). 물질화뷰
            # mv_sigungu_tx_yearly 는 **여기 없다** — 나가는 것은 구×연도 요약뿐이고
            # (그 해의 거래 수·단가 중앙값·가운데 절반·층 미상 수, 그 해가 얼마나
            # 온전한지), 개별 거래(필지·층·단가)는 그 뷰에 아예 없다.
            "api.get_sigungu_tx_yearly",
            # 상호명으로 찾기(2026-09-09c · 결정 0028). 점포 표 unit_business 와 요약표
            # mv_parcel_store_names 는 **여기 없다** — 열리면 전국 339만 점포의 상호가
            # 통째로 긁힌다. 이 함수는 땅 한 줄과 **일치한 상호 최대 3개**·개수만 내보낸다
            # (biz_no·업종 코드·점포 좌표는 한 글자도 안 나간다).
            "api.search_stores",
            # 호실 구성표(2026-10-04b · 결정 0032). 표 unit 은 **여기 없다** — 열면 아파트
            # 세대 목록이 통째로 긁힌다. 주거·오피스텔·미상 층은 면적 null · 목록 0줄.
            "api.list_unit_floor_summary", "api.list_floor_units",
            # 서울 상권 개업·폐업(2026-10-05b · 결정 0033). 표 district_openclose 는 **여기
            # 없다** — 화면은 이 함수로만 읽는다(상권 합산과 최신 분기 업종 상위 10줄 + 그 밖 합).
            "api.list_district_openclose",
            # 개별공시지가 한 줄(2026-10-11b · 결정 0036 결정 7). 표 parcel 은 **여기 없다** —
            # pnu 하나의 숫자 두 개(원/㎡ · 공시 연도)만 나간다.
            "api.get_parcel_land_price",
            # 업종 비중 비교(2026-10-12a · 물결 2-3). 요약표 mv_industry_mix_median 은 **여기 없다** —
            # 상권 총수와 업종별 가운데값(백분율)·모집단 수만 나간다.
            "api.list_industry_median",
            # 업종 비중 비교 중분류(2026-10-13a · 물결 2-3b). 요약표 mv_industry_mix_median_m 은 **여기 없다** —
            # 그 상권의 그 대분류 가게 수와 중분류별 가운데값(백분율)·모집단 수만 나간다.
            "api.list_industry_median_m",
            # 층 목록 업종 띠(2026-10-24a · 결정 0038 D · V4). 점포 표 unit_business 는 **여기 없다** —
            # 이 땅의 (층, 대분류)별 점포 수만 나간다.
            "api.list_floor_industry",
            # 상권 임대 동향의 8분기 흐름(2026-10-24b · 결정 0038 C · V5). 표 rent_stat 은 **여기 없다** —
            # 조사구역 이름과 분기별 공표 통계값만 나간다.
            "api.list_rent_stat_history",
            # 개업·폐업 「전부 보기」(2026-10-25a · 결정 0038 H · V6). 표 district_openclose 는 **여기 없다** —
            # list_district_openclose 와 같은 상권 합산·업종 상위 10줄 + 그 밖 합만 나간다(창만 표 전체 분기 전부).
            "api.list_district_openclose_all",
            # 대전 「동네 폐업 (대전시 공표)」(2026-10-29a · 결정 0044). 표 넷은 **여기 없다** — 그 건물이 선 행정동 이름과
            # 대전시 공표 폐업 수만 나간다.
            "api.get_daejeon_dong_closure",
            # 서울 상권 4종(2026-10-31a · 결정 0045 PR②). 표 다섯은 **여기 없다** — 서울 상권 이름과 서울시 공표
            # 매출 금액·건수, 인구 수만 나간다.
            "api.list_district_sales",
            "api.list_district_pop",
            # 이 자리 가게 이력(2026-11-01a · 결정 0045 PR④). 표 둘은 **여기 없다** — 그 땅의 층·상호·보인 분기 수만 나간다.
            "api.get_store_history",
            # 대전 상권 인구 SGIS(2026-11-01b · 결정 0045 PR⑤). 표 둘은 **여기 없다** — 상권 이름과 상권 합계 수만 나간다.
            "api.get_district_census_pop",
            # 서울 지하철 승하차(2026-11-02a · 결정 0045 PR⑥). 표 둘은 **여기 없다** — 역 묶음 이름·호선·거리와 합계 수만 나간다.
            "api.list_nearby_subway",
            # 방문 세는 장치(2026-12-31a · 결정 0048 물결 2). 표 셋과 숫자 함수(get_usage_stats)는 **여기 없다** — 세는 문은
            # 돌려주는 값이 없고, 신호 문은 낱말 하나만 준다.
            "api.count_usage",
            "api.get_usage_signal",
            # 되찾은 옛 거래(2027-01-02a) — 표 셋은 닫혀 있고 이 함수 하나만.
            "api.get_parcel_found_txs",
        )
        # 읽기 4 + 부르기 39 = `--check` 총계 43(2027-01-02a 되찾은 옛 거래 42 → 43 · 2026-12-31d 결정 0051 구의 지하 거래 낱건 41 → 42 · 2026-12-31a 결정 0048 방문 세는 장치 39 → 41 · 2026-11-02a 결정 0045 PR⑥ 지하철 38 → 39 · 2026-11-01b 결정 0045 PR⑤ 대전 상권 인구 37 → 38 · 그 앞 이력:2026-10-12a 업종 비중 비교로 30 → 31 · 2026-10-13a 중분류로 31 → 32 ·
        # 2026-10-18a 결정 0041 로 참고 시세·성적표 둘을 빼 32 → 30 · 2026-10-24a 층 목록 업종 띠로 30 → 31 ·
        # 2026-10-24b 임대 8분기 흐름으로 31 → 32 · 2026-10-25a 개업·폐업 전부 보기로 32 → 33 ·
        # 2026-10-29a 결정 0044 대전 동네 폐업으로 33 → 34 · 2026-10-31a 결정 0045 서울 4종 34 → 36 · 2026-11-01a 결정 0045 PR④ 가게 이력 36 → 37).
        assert len(post_load.ANON_READABLE_ALLOWLIST) + len(post_load.ANON_CALLABLE_ALLOWLIST) == 43

    def test_pending_list_is_empty_after_2026_09_05a(self):
        """⛔ **비어 있어야 한다** — 잔존 노출 9개는 2026-09-05a 로 닫혔다.

        2026-09-01 감사가 라이브 실측으로 찾은 public.* 원본 아홉(전부 api.* 짝이
        있어 화면은 안 깨졌다)은 마이그레이션
        `supabase/migrations/2026-09-05a_close_public_leftovers.sql` 로 회수했다.

        ⚠️ **앞으로 새 누출이 보이면 여기 적어 넣지 말 것.** 이 목록은 [주의]로
        내려 exit 1 을 면제해 주는 장치라, 이름을 더하는 순간 그 누출은 빨간불 없이
        잠긴다. 새 누출은 백로그가 아니라 **[사고]** 다 — 닫는 것이 먼저다.
        그래서 이 시험은 "아홉이 맞나"가 아니라 **"비어 있나"**를 지킨다.
        """
        assert post_load.ANON_CALLABLE_PENDING == ()

    def test_the_purge_function_is_never_exposed(self):
        """⛔ 지우는 함수는 밖에서 부를 수 있으면 안 된다(2026-08-24c).

        지금 모양(인자 없음·90일 상수)으로는 밖에 열어도 사실상 무해하다. 그런데 바로
        그 "무해함"이 함정이다 — 언젠가 "기한을 바꿀 수 있게 인자를 붙이자"는 편의
        요구가 오면, 그 순간 인터넷에 열린 **데이터 파괴 창구**가 된다. 이 레포는 이미
        같은 형태(정규식 구멍·허용 목록 드리프트)로 여러 번 데였다.

        그래서 치우기는 편지가 들어올 때 submit_feedback 이 소유자 권한으로 대신 한다.
        """
        assert allowlist_hits("purge_old_feedback") == []
        assert post_load.unexpected_anon_readables(["purge_old_feedback"]) == [
            "purge_old_feedback"
        ]

    def test_the_feedback_table_is_never_allowed(self):
        """⛔ 의견함의 **표**가 허용 목록에 들어가면 안 된다(2026-08-24b).

        화면은 넣기 전용 함수 하나로만 쓴다. 표가 열리면 두 가지가 한꺼번에 무너진다:
          · select 가 열리면 **남이 남긴 글을 아무나 읽는다**(본문에 연락처를 적어 넣은
            사람이 있을 수 있다 — 우리가 요구하지 않았을 뿐 막을 수는 없다).
          · insert 가 열리면 함수 안의 상한·모양 검사를 통째로 건너뛴다.
        2026-08-13 사고(mv_search_parcel 200)와 같은 형태이므로 형제들과 같은 방식으로 막는다.
        """
        assert allowlist_hits("app_feedback") == []
        assert post_load.unexpected_anon_readables(["app_feedback"]) == ["app_feedback"]

    def test_the_industry_matview_is_never_allowed(self):
        """⛔ 업종 분포의 사전계산표가 허용 목록에 들어가면 안 된다(결정 0014).

        화면은 함수 둘로만 읽는다. 표가 열리면 상호명은 안 나가더라도 **전국 상권의
        업종 구성이 통째로** REST 페이지네이션으로 긁힌다 — 2026-08-13 사고
        (mv_search_parcel 200)와 같은 형태다.
        """
        assert allowlist_hits("mv_district_industry_mix") == []
        assert post_load.unexpected_anon_readables(["mv_district_industry_mix"]) == [
            "mv_district_industry_mix"
        ]

    def test_stage_b_names_are_never_allowed(self):
        """⛔ Stage B(결정 0013) 참고 시세는 결정 0041(2026-10-18a)로 통째로 지웠다 — 그 이름 넷이 다시
        허용 목록에 들어오면(되살림인데 허용만 먼저 생긴 것) 사고다.
        """
        for name in ("price_gate_sigungu", "price_floor_band", "list_price_bands", "list_price_gate"):
            assert allowlist_hits(name) == [], name
            assert post_load.unexpected_anon_readables([name]) == [name]

    def test_the_tx_matview_is_never_allowed(self):
        """⛔ Stage A 의 물질화뷰가 허용 목록에 들어가면 안 된다(결정 0012).

        화면은 함수 둘로만 읽는다. 표가 열리면 REST 페이지네이션으로 구 전체 분포를
        통째로 긁어갈 수 있고, 그건 2026-08-13 사고(mv_search_parcel 200)와 같은 형태다.
        """
        assert allowlist_hits("mv_sigungu_tx_stats") == []
        assert post_load.unexpected_anon_readables(["mv_sigungu_tx_stats"]) == [
            "mv_sigungu_tx_stats"
        ]

    def test_the_coverage_matview_is_never_allowed(self):
        """⛔ 각주 집계를 미리 계산해 둔 표(2026-08-22d)도 허용 목록에 들어가면 안 된다.

        화면이 읽는 것은 **v_coverage_stats 뷰 하나**다. 표 이름이 허용 목록에 슬쩍
        들어가면 "뷰만 연다"는 설계가 무너지고, 다음 요약표도 같은 논리로 열린다.
        """
        assert allowlist_hits("mv_coverage_stats") == []
        assert post_load.unexpected_anon_readables(["mv_coverage_stats"]) == [
            "mv_coverage_stats"
        ]

    def test_the_never_allowed_check_really_bites(self):
        """⛔ 위 "절대 넣지 말 것" 시험 여섯이 **진짜 무는지** — 같은 함수(allowlist_hits)를 지난다.

        "없다"만 단언하는 시험은 탐지가 헛돌아도 초록이다(이 레포가 가장 여러 번 데인
        가짜 초록). 2026-10-02 감사: 금지 이름을 `"public.app_feedback"` 처럼 **목록이
        실제로 쓰는 꼴**로 넣었더니 여섯이 전부 초록이었다.
        """
        fine = ("api.submit_feedback", "public.v_floor_stack")
        # 나쁜 예 — 흔한 꼴(맨 이름)과, 놓치던 꼴(스키마가 붙은 이름).
        for bad in ("app_feedback", "public.app_feedback", "api.app_feedback"):
            assert allowlist_hits("app_feedback", [fine + (bad,)]) == [bad], bad
        # 두 목록 중 **어느 쪽**에 들어가도 걸린다.
        assert allowlist_hits(
            "purge_old_feedback", [fine, ("api.purge_old_feedback",)]
        ) == ["api.purge_old_feedback"]
        # 좋은 예 — 이름이 겹치기만 하는 것은 안 걸린다(낱말이 아니라 이름 전체를 견준다).
        assert allowlist_hits(
            "app_feedback", [fine + ("api.get_feedback_stats", "public.app_feedback_stats")]
        ) == []
        # 전제 — 실제 목록이 정말 `스키마.이름` 꼴이고, 이 함수가 그 꼴에서 이름을 찾아낸다.
        #        (목록의 모양이 또 바뀌어 탐지가 헛돌게 되면 여기가 먼저 운다.)
        assert allowlist_hits("v_floor_stack") == [
            "public.v_floor_stack", "api.v_floor_stack"]
        assert allowlist_hits("submit_feedback") == ["api.submit_feedback"]


    def test_flags_anything_outside_the_allowlist(self):
        got = post_load.unexpected_anon_readables(
            ["api.v_floor_stack", "api.v_coverage_stats", "public.mv_search_parcel"]
        )
        assert got == ["public.mv_search_parcel"]

    def test_quiet_when_only_allowed_are_open(self):
        assert post_load.unexpected_anon_readables(
            ["api.v_coverage_stats", "api.v_floor_stack"]
        ) == []

    def test_catches_raw_tables_being_opened(self):
        """원본 표가 열리는 것이 가장 위험하다."""
        assert post_load.unexpected_anon_readables(
            ["public.parcel", "public.building"]
        ) == ["public.building", "public.parcel"]

    def test_ignores_blank_lines_from_psql(self):
        assert post_load.unexpected_anon_readables(["", "  ", "api.v_floor_stack"]) == []

    def test_sql_asks_about_anon_and_both_schemas(self):
        sql = post_load.build_anon_exposure_sql()
        assert "has_table_privilege('anon'" in sql
        # ⚠️ 2026-08-22e 부터 노출면이 public 에서 api 로 옮겨 간다. 한쪽만 물으면
        #    전환 전(api 만 봄) 또는 전환 후(public 만 봄) 중 하나를 통째로 못 본다.
        # 표 절·함수 절 **양쪽 모두** 두 스키마를 물어야 한다(한쪽만 고치면 반쪽이 된다).
        assert sql.count("nspname in ('public','api')") == 2
        assert "n.nspname in ('public','api')" in sql
        assert "n2.nspname in ('public','api')" in sql
        # 물질화뷰('m')가 빠지면 2026-08-13 사고를 그대로 놓친다.
        assert "'m'" in sql

    def test_check_returns_1_when_something_is_exposed(
        self, monkeypatch, map_is_fresh, tx_window_is_fresh, coverage_is_fresh,
        industry_mix_is_fresh, no_anon_writes
    ):
        monkeypatch.setattr(post_load, "query_one",
                            lambda sql: "200|200" if "count(" in sql
                            else "api.v_floor_stack\npublic.mv_search_parcel")
        assert post_load.main(["--check"]) == 1

    def test_the_same_name_in_two_schemas_is_counted_as_two_now(self, monkeypatch, capsys):
        """⛔ 예전엔 이름만 보고 **한 번**으로 세서(2026-08-22e), 그 "한 번 세기"가 바로
        `public.search_buildings`(잔존 노출)를 `api.search_buildings`(의도된 노출) 뒤에
        가려 버린 원인이었다(2026-09-01 감사에서 발견 — 3주 넘게 라이브에서 열려 있었다).

        이제는 `스키마.이름`을 통째로 세므로 같은 이름이라도 `public.*`·`api.*` 는
        **서로 다른 항목**이다 — 허용 목록도 그렇게 두 자리(각 뷰마다 public·api)를 갖고,
        넷 다 열려 있어야 "정상"이다.
        """
        monkeypatch.setattr(
            post_load, "query_one",
            lambda sql: "public.v_floor_stack\napi.v_floor_stack\n"
                        "public.v_coverage_stats\napi.v_coverage_stats",
        )
        names, bad = post_load.report_anon_exposure()
        assert names == [
            "api.v_coverage_stats", "api.v_floor_stack",
            "public.v_coverage_stats", "public.v_floor_stack",
        ]
        assert bad == []
        assert "허용된 4개" in capsys.readouterr().out

    def test_check_returns_0_when_clean(
        self, monkeypatch, map_is_fresh, tx_window_is_fresh, coverage_is_fresh,
        industry_mix_is_fresh, no_anon_writes
    ):
        monkeypatch.setattr(post_load, "query_one",
                            lambda sql: "200|200" if "count(" in sql
                            else "api.v_floor_stack\napi.v_coverage_stats")
        assert post_load.main(["--check"]) == 0


# ── 7. 요약표를 **둘 다** 갱신하는가 (2026-08-13 2차 검증에서 잡힌 결함) ──────


class TestRefreshCoversBothSummaries:
    """⛔ mv_open_sigungu 가 빠져 있었다.

    그러면 새 구에 건물이 들어와도 **화면의 지역 목록에 안 나타나** 고를 수도, 검색할
    수도 없다. 에러가 안 나므로 아무도 모른다 — 그 지역이 원래 없는 것처럼 보인다.
    """

    def test_refreshes_both_matviews(self):
        sql = post_load.build_refresh_sql()
        for mv in ("mv_search_parcel", "mv_open_sigungu"):
            assert "refresh materialized view concurrently {};".format(mv) in sql, (
                "{} 가 갱신 대상에서 빠졌습니다".format(mv)
            )

    def test_refreshes_the_store_names_summary(self):
        """⛔ 상호명으로 찾기 요약표(2026-09-09c)가 빠지면 **새 가게가 조용히 검색에서
        빠진다** — 위 mv_open_sigungu 사고와 똑같은 방식이다(에러 0).

        이 표는 mv_search_parcel 의 **형제**라 의존관계가 없다(그래서 순서 시험도 없다).
        의존이 없다는 것이 곧 "잊어도 아무 데서도 안 터진다"는 뜻이라, 목록에 들어 있는지를
        여기서 못 박는다.
        """
        assert "mv_parcel_store_names" in post_load.REFRESH_MVS
        assert (
            "refresh materialized view concurrently mv_parcel_store_names;"
            in post_load.build_refresh_sql()
        )

    def test_refreshes_the_transaction_stats(self):
        """⛔ Stage A 의 구 단가 표(결정 0012)가 빠지면 **창(24개월)이 옛날에 굳은 채** 남는다.

        이것도 에러가 안 난다 — 새 실거래를 넣어도 화면 숫자가 그대로다.
        """
        assert "refresh materialized view concurrently mv_sigungu_tx_stats;" in (
            post_load.build_refresh_sql()
        )

    def test_refreshes_the_yearly_stats(self):
        """⛔ 연도별 단가 표(결정 0027)가 빠지면 **화면만 옛 해에 굳은 채** 남는다.

        형제(mv_sigungu_tx_stats)는 창(24개월)이 굳는 것이 문제라 신선도를 등식으로
        잴 수 있지만, 이 표는 굳는 창이 없어 **잴 자가 없다** — 새 해의 거래를 넣고
        갱신을 안 하면 그 해 줄이 아예 안 생기거나 옛 값 그대로다. 에러는 안 난다.
        그러니 이 목록에 있는지가 유일한 방어선이다.
        """
        assert "refresh materialized view concurrently mv_sigungu_tx_yearly;" in (
            post_load.build_refresh_sql()
        )

    def test_refreshes_the_industry_mix(self):
        """⛔ 업종 분포 표(결정 0014)가 빠지면 **분기가 옛날에 굳은 채** 남는다.

        이 표는 "최신 분기"를 담는데 그 분기가 무엇인지는 구울 때 정해진다. 안 돌리면
        새 분기를 적재해도 층별 화면의 업종 분포만 옛 분기를 말한다 — 게다가 화면의
        "○○년 ○분기 기준" 문구도 그 옛 분기를 정직히 말하므로 아무도 눈치채지 못한다.
        """
        assert "refresh materialized view concurrently mv_district_industry_mix;" in (
            post_load.build_refresh_sql()
        )

    def test_order_matters_search_parcel_first(self):
        """mv_open_sigungu 는 mv_search_parcel 에서 만들어진다 — 순서가 바뀌면 한 박자 늦는다."""
        sql = post_load.build_refresh_sql()
        assert sql.index("mv_search_parcel") < sql.index("mv_open_sigungu")

    def test_refreshes_the_coverage_stats(self):
        """⛔ 각주 집계 사전계산(2026-08-22d)이 빠지면 각주가 **옛 적재 때 값에 굳는다**.

        이것도 에러가 안 난다 — 새 분기를 넣어도 화면 각주만 옛 숫자를 계속 말한다.
        (미리 계산해 두는 대가는 정확히 이것뿐이라, 갱신 목록에 있는지를 기계가 지킨다.)
        """
        assert "refresh materialized view concurrently mv_coverage_stats;" in (
            post_load.build_refresh_sql()
        )

    def test_coverage_stats_comes_after_open_sigungu(self):
        """mv_coverage_stats 는 mv_open_sigungu 를 읽는다("서비스 지역만 센다").

        앞에 두면 구가 늘어난 날 각주만 한 박자 낡은 범위를 센다.
        """
        sql = post_load.build_refresh_sql()
        assert sql.index("mv_open_sigungu") < sql.index("mv_coverage_stats")

    def test_all_are_concurrently(self):
        for line in post_load.build_refresh_sql().splitlines():
            assert line.startswith("refresh materialized view concurrently"), line

    def test_every_refreshed_matview_has_a_unique_index(self):
        """⛔ `concurrently` 는 **unique 인덱스가 있어야만** 돈다.

        없으면 갱신이 `ERROR: cannot refresh materialized view ... concurrently` 로
        실패한다 — 적재 마무리가 통째로 멈춘다. 위 test_all_are_concurrently 가
        "concurrently 로 부르는지"를 지키니, 여기서는 **그게 성립할 조건**을 지킨다.
        둘이 짝이라 한쪽만 있으면 목록에 새 요약표를 더할 때 조용히 깨진다.
        """
        schema_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "supabase", "schema.sql",
        )
        with open(schema_path, encoding="utf-8") as f:
            schema = f.read()
        for mv in post_load.REFRESH_MVS:
            pattern = (
                r"(?im)^create\s+unique\s+index\s+(?:concurrently\s+)?"
                r"(?:if\s+not\s+exists\s+)?\w+\s+on\s+{}\b".format(re.escape(mv))
            )
            assert re.search(pattern, schema), (
                "{} 에 unique 인덱스가 schema.sql 에 없습니다 — "
                "concurrently 갱신이 실패합니다.".format(mv)
            )


def canonical_matviews(sql_text):
    """schema.sql 글자에서 "요약표를 만드는 문장"의 이름만 모은다(정본 → 목록 방향).

    잡는 꼴: `create materialized view` 뒤에 `if not exists` 가 있을 수도 없을 수도
    있고, 이름 앞에 `public.` 접두가 붙을 수도, 이름 전체가 큰따옴표로 감싸일 수도
    있다. `create` 와 `materialized`·`view` 사이, 문장 앞 들여쓰기는 칸 수·줄바꿈
    상관없이 허용한다(대소문자도 무시). `--` 로 시작하는 한 줄 주석 안의 글자는
    먼저 지우고 나서 찾는다 — 그래야 주석 속 옛 이름이 섞여 들어오지 않는다.

    「못 보는 것」(2026-10-03 · P6 — 정본은 한 줄에 한 문장이라 지금은 해가 없다):
      - `/* … */` 블록 주석·작은따옴표 글 안에 적힌 만드는 문장도 진짜로 센다 → 그 이름이
        목록에 없으면 **시끄럽게 빨강**이 된다(조용히 놓치는 쪽이 아니다).
      - 작은따옴표 글 안의 `--` 도 주석으로 보고 그 줄 끝까지 지운다 → 같은 줄 뒤에 만드는
        문장이 이어 붙어 있으면 **놓친다**.
      - 이름을 스키마까지 따옴표로 감싼 꼴(큰따옴표 public 점 큰따옴표 이름)은 이름을 public 으로
        잘못 읽는다 → 그런 요약표는 목록에 없으니 **시끄럽게 빨강**(놓치지는 않는다).
      - public 이 아닌 스키마 접두(예: api 점 이름)도 접두를 이름으로 읽어 **시끄럽게 빨강**.
        일부러 안 넓혔다 — REFRESH_MVS 는 스키마 없이 이름만 들고 public 기준으로 갱신하므로,
        다른 스키마에 요약표가 생기는 날은 사람이 갱신 방법부터 정해야 한다(2026-10-03 검사관).
    """
    text = re.sub(r"--[^\n]*", "", sql_text)
    pattern = re.compile(
        r"(?is)\bcreate\s+materialized\s+view\s+"
        r"(?:if\s+not\s+exists\s+)?"
        r'(?:public\.)?"?(\w+)"?'
    )
    return {m.group(1).lower() for m in pattern.finditer(text)}


class TestCanonicalMatviewsAreAllRefreshed:
    """⛔ 정본에 만든 요약표가 전부 갱신 목록에 있는가 (2026-10-03 · P6).

    지금까지의 시험(위 TestRefreshCoversBothSummaries)은 "목록 → 정본" 방향만
    본다 — 목록에 있는 요약표가 정본에도 있는지는 지키지만, **정본에 새 요약표를
    만들어 놓고 목록(post_load.REFRESH_MVS)에 넣는 걸 잊는 것**은 아무도 못 잡는다.
    그 경우도 에러는 안 난다 — 그 표가 그냥 영원히 비어 있거나 첫 적재 시점에
    굳은 채로 남는다(post_load.py 머리 주석들이 이 위험을 여러 번 적는 이유).
    이 반은 그 반대 방향(정본 → 목록)을 본다.
    """

    def _schema_text(self):
        schema_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "supabase", "schema.sql",
        )
        with open(schema_path, encoding="utf-8") as f:
            return f.read()

    def test_every_canonical_mv_is_refreshed(self):
        found = canonical_matviews(self._schema_text())
        assert found, (
            "schema.sql 에서 요약표를 하나도 못 찾았습니다 — 탐지 함수가 죽었다는 "
            "뜻이라 아래 대조가 의미 없어집니다(빈 집합은 늘 통과하니까)."
        )
        refreshed = {mv.lower() for mv in post_load.REFRESH_MVS}
        missing = found - refreshed
        assert not missing, (
            "정본(schema.sql)에는 있는데 post_load.REFRESH_MVS 에는 없는 요약표: "
            "{} — 여기에 넣어야 적재 후 화면이 새 자료를 봅니다.".format(sorted(missing))
        )

    def test_detector_catches_common_and_variant_forms(self):
        """양성 대조 — 흔한 꼴 + 변형 꼴을 실제로 잡는지."""
        sql = (
            "create materialized view mv_a as select 1;\n"
            'CREATE MATERIALIZED VIEW IF NOT EXISTS public."mv_b" AS select 1;\n'
            "  create materialized\n"
            "    view mv_c as select 1;\n"
        )
        assert canonical_matviews(sql) == {"mv_a", "mv_b", "mv_c"}

    def test_detector_ignores_non_creating_forms(self):
        """음성 대조 — 만드는 문장이 아닌 것은 잡지 않는다."""
        sql = (
            "-- create materialized view mv_old as select 1;\n"
            "refresh materialized view concurrently mv_d;\n"
            "drop materialized view mv_e;\n"
            "comment on materialized view mv_f is '설명';\n"
        )
        assert canonical_matviews(sql) == set()


class TestAnonExposureCoversFunctions:
    """표·뷰만 보면 **함수가 열린 것을 놓친다**(2026-08-13: unit_business_append_only)."""

    def test_sql_asks_about_functions_too(self):
        sql = post_load.build_anon_exposure_sql()
        assert "has_function_privilege('anon'" in sql
        assert "pg_proc" in sql
        # ⚠️ **글자가 있는 것만으로는 부족하다.** 앞의 `union all` 을 `--` 로 바꾸면
        #    함수 절이 통째로 주석이 되는데 위 두 검사는 그대로 통과한다
        #    (2026-08-13 주입 시험에서 실제로 그렇게 샜다). 실제로 **합쳐지는지**를 본다.
        assert " union all " in sql, "표 절과 함수 절이 실제로 합쳐져야 합니다"
        assert "--" not in sql, "SQL 안에 주석이 있으면 그 뒤가 통째로 죽는다"

    def test_sql_excludes_extension_objects(self):
        """⛔ 확장이 만든 함수를 세면 PostGIS 수백 개가 "사고"로 잡혀 진짜 사고가 묻힌다.

        2026-08-13 실측: 제외 필터 없이 돌렸더니 경고 한 줄이 화면을 가득 채웠다.
        `pg_depend.deptype='e'` = "이 객체는 확장의 일부" — 그것만 빼면 우리 것만 남는다.
        """
        sql = post_load.build_anon_exposure_sql()
        assert sql.count("pg_depend") == 2, "표·함수 양쪽 모두에서 확장을 걸러야 합니다"
        assert "deptype = 'e'" in sql
        # ⚠️ classid 한정이 빠지면 oid 가 우연히 같은 **남의 카탈로그 항목** 때문에 우리
        #    표·함수가 "확장이 만든 것"으로 오인돼 점검에서 통째로 빠질 수 있다.
        assert "d.classid = 'pg_class'::regclass" in sql
        assert "d.classid = 'pg_proc'::regclass" in sql

    def test_screen_rpcs_are_allowed(self):
        assert post_load.unexpected_anon_readables(
            ["api.search_buildings", "api.search_scope", "api.list_open_sigungu",
             "api.v_floor_stack"]
        ) == []

    def test_flags_a_function_that_the_screen_never_calls(self):
        assert post_load.unexpected_anon_readables(["unit_business_append_only"]) == [
            "unit_business_append_only"
        ]

    def test_flags_helper_functions_if_they_reopen(self):
        """도우미 함수는 뷰가 저장 컬럼을 읽게 만들어 닫아 뒀다 — 다시 열리면 사고다."""
        assert post_load.unexpected_anon_readables(["building_display_nm", "mask_person_name"]) == [
            "building_display_nm",
            "mask_person_name",
        ]


class TestWriteExposure:
    """⛔ 읽기 허용과 쓰기 허용은 다르다 (2026-08-22 독립 리뷰 B-2).

    위 읽기 점검은 **허용 목록**으로 판정한다. 그래서 `v_floor_stack` 처럼 목록에 있는
    이름에 INSERT·UPDATE·DELETE 가 붙어도 조용히 통과한다 — 읽혀도 되는 것과 공개키로
    고쳐도 되는 것은 전혀 다른 이야기인데, 그 차이를 아무도 안 물어보고 있었다.

    ⚠️ 이 점검에는 **확장 제외 필터가 없다.** 읽기 쪽에서 걸러 내던 그 집합이 여기서는
       정확히 실제 노출이기 때문이다 — PostGIS 가 public 스키마에 설치돼 spatial_ref_sys
       등 셋이 REST 로 그대로 딸려 나온다(라이브 실측). 대신 이름으로 갈라, 그 셋만
       나오면 [주의]로 적고 종료 코드는 0 을 지킨다(우리 권한으로 못 고치는 것이라
       매번 1 이면 --check 가 쓸모없어진다). 목록 밖이면 [사고] + 1 이다.
    """

    def test_sql_asks_both_public_roles_about_all_three_privileges(self):
        """anon 만 재면 로그인 사용자에게만 열린 쓰기를 통째로 놓친다."""
        sql = post_load.build_write_exposure_sql()
        for role in ("anon", "authenticated"):
            for priv in ("INSERT", "UPDATE", "DELETE"):
                assert "has_table_privilege('{}', c.oid, '{}')".format(role, priv) in sql, (
                    "{} 의 {} 를 안 물으면 그 조합만 열린 상태를 놓칩니다".format(role, priv)
                )
        # 여섯 중 **하나라도** 있으면 걸려야 한다 — and 로 묶으면 전부 열린 경우만 잡는다.
        assert " and has_table_privilege" not in sql
        assert sql.count(" or has_table_privilege") == 5

    def test_sql_scope_matches_the_read_check(self):
        """스코프가 갈라지면 한쪽만 보는 반쪽 점검이 된다 — 같은 자를 쓴다."""
        sql = post_load.build_write_exposure_sql()
        assert "nspname in ('public','api')" in sql
        assert "c.relkind in ('r','v','m','p')" in sql
        assert "--" not in sql, "SQL 안에 주석이 있으면 그 뒤가 통째로 죽는다"

    def test_sql_does_not_filter_out_extension_objects(self):
        """⛔ 여기서 확장을 제외하면 **진짜 노출을 걸러 낸다**(2026-08-22 리뷰 HIGH).

        라이브 실측: spatial_ref_sys(표)·geometry_columns·geography_columns(뷰) 셋에
        쓰기가 붙어 있고 REST 로 닿는다. 셋 다 PostGIS 산출물이라 `deptype='e'` 필터를
        그대로 옮겨 왔다면 점검이 **영원히 조용한** 상태가 됐을 것이다.
        """
        assert "deptype" not in post_load.build_write_exposure_sql()

    def test_nothing_open_is_quiet(self):
        assert post_load.split_writables([]) == ([], [])
        assert post_load.split_writables(["", "  "]) == ([], [])

    def test_even_an_allowlisted_name_is_an_accident(self):
        """⛔ 이 점검의 핵심 — 읽기 허용 목록에 있는 이름이라도 쓰기가 붙으면 사고다.

        쓰기 점검(build_write_exposure_sql)은 스키마를 안 붙인다(WRITE_KNOWN_POSTGIS 와
        같은 자) — 그래서 여기서는 맨 이름 버전(ANON_READABLE_NAMES)으로 "읽기 허용
        목록에 있는 이름"임을 확인한다.
        """
        assert "v_floor_stack" in post_load.ANON_READABLE_NAMES
        assert post_load.split_writables(["v_floor_stack"]) == ([], ["v_floor_stack"])

    def test_flags_raw_tables(self):
        assert post_load.split_writables(["unit_business", "parcel"]) == (
            [], ["parcel", "unit_business"]
        )

    def test_known_postgis_names_are_not_counted_as_accidents(self):
        """우리 권한으로 못 고치는 셋은 [주의]지 [사고]가 아니다."""
        known, bad = post_load.split_writables(list(post_load.WRITE_KNOWN_POSTGIS))
        assert bad == []
        assert set(known) == set(post_load.WRITE_KNOWN_POSTGIS)

    def test_report_says_accident_and_returns_only_unknown_names(self, monkeypatch, capsys):
        monkeypatch.setattr(post_load, "query_one",
                            lambda sql: "parcel\nspatial_ref_sys\nv_floor_stack")
        bad = post_load.report_write_exposure()
        assert bad == ["parcel", "v_floor_stack"], "알려진 셋은 종료 코드를 흔들지 않는다"
        out = capsys.readouterr().out
        assert "[사고]" in out
        assert "revoke insert, update, delete" in out
        # 알려진 것도 같은 실행에서 함께 적힌다 — 사고에 묻혀 사라지면 안 된다.
        assert "[주의]" in out and "spatial_ref_sys" in out

    def test_report_warns_about_the_known_three_and_never_says_just_none(
        self, monkeypatch, capsys
    ):
        """알려진 셋만 열려 있을 때: 종료 코드는 0, 그러나 **말은 한다**."""
        monkeypatch.setattr(post_load, "query_one",
                            lambda sql: "\n".join(post_load.WRITE_KNOWN_POSTGIS))
        assert post_load.report_write_exposure() == []
        out = capsys.readouterr().out
        assert "[사고]" not in out
        assert "우리가 만든 것 중에는" in out, "범위를 안 밝힌 '없습니다'는 [주의] 셋과 앞뒤가 안 맞는다"
        assert "[주의]" in out
        for name in post_load.WRITE_KNOWN_POSTGIS:
            assert name in out
        # 못 고치는 이유와 근본 처방이 함께 적혀야 사람이 헛되이 revoke 를 시도하지 않는다.
        assert "supabase_admin" in out
        assert "2026-08-08" in out
        assert "public" in out

    def test_public_rest_exposed_pure_function(self):
        """옛 문(public) 노출 판정 — 항목 단위 비교여야 한다.

        ⚠️ 'graphql_public' 안에도 'public' 이 글자로 들어 있다 — 부분 문자열 판정이면
           문을 닫고도 계속 [주의]가 찍히는 가짜 경고가 된다.
        """
        assert post_load.public_rest_exposed("pgrst.db_schemas=api, public, graphql_public") is True
        assert post_load.public_rest_exposed("pgrst.db_schemas=api, graphql_public") is False
        assert post_load.public_rest_exposed("pgrst.db_schemas=graphql_public") is False
        # 설정 줄이 아예 없으면(빈 값 포함) 노출로 간주 — 모르는 상태는 안전이 아니다.
        assert post_load.public_rest_exposed("statement_timeout=8s") is True
        assert post_load.public_rest_exposed("") is True
        assert post_load.public_rest_exposed(None) is True

    def test_report_downgrades_to_normal_when_public_door_is_closed(
        self, monkeypatch, capsys
    ):
        """옛 문을 닫았으면(2026-08-24) 알려진 셋은 [주의]가 아니라 [정상]으로 적는다."""
        def fake_query(sql):
            if "rolconfig" in sql:
                return "pgrst.db_schemas=api, graphql_public"
            return "\n".join(post_load.WRITE_KNOWN_POSTGIS)
        monkeypatch.setattr(post_load, "query_one", fake_query)
        assert post_load.report_write_exposure() == []
        out = capsys.readouterr().out
        assert "[주의]" not in out
        assert "인터넷에서는 닿지 않습니다" in out
        for name in post_load.WRITE_KNOWN_POSTGIS:
            assert name in out, "닫혔어도 이름은 계속 보인다 — 조용해지면 아무도 안 묻게 된다"

    def test_report_warns_again_if_public_door_is_reopened(self, monkeypatch, capsys):
        """역회귀 가드 — 누가 노출에 public 을 되돌리면 [주의]가 다시 살아난다."""
        def fake_query(sql):
            if "rolconfig" in sql:
                return "pgrst.db_schemas=api, public, graphql_public"
            return "\n".join(post_load.WRITE_KNOWN_POSTGIS)
        monkeypatch.setattr(post_load, "query_one", fake_query)
        post_load.report_write_exposure()
        out = capsys.readouterr().out
        assert "[주의]" in out
        assert "되돌린 것" in out

    def test_report_is_quiet_when_nothing_at_all_is_writable(self, monkeypatch, capsys):
        """열린 것이 하나도 없으면 [주의]도 안 찍는다 — 없는 경고는 하지 않는다."""
        monkeypatch.setattr(post_load, "query_one", lambda sql: "")
        assert post_load.report_write_exposure() == []
        out = capsys.readouterr().out
        assert "[정상]" in out
        assert "[주의]" not in out

    def test_check_returns_0_when_only_the_known_three_are_writable(
        self, monkeypatch, map_is_fresh, tx_window_is_fresh, coverage_is_fresh,
        industry_mix_is_fresh
    ):
        """알려진 셋 때문에 --check 가 매번 1 이면 아무도 안 보게 된다."""
        monkeypatch.setattr(
            post_load, "query_one",
            lambda sql: ("\n".join(post_load.WRITE_KNOWN_POSTGIS) if "INSERT" in sql
                         else ("200|200" if "count(" in sql else "")))
        assert post_load.main(["--check"]) == 0

    def test_check_returns_1_when_something_new_is_writable(
        self, monkeypatch, map_is_fresh, tx_window_is_fresh, coverage_is_fresh,
        industry_mix_is_fresh
    ):
        """⛔ 판정이 아무리 정확해도 --check 에 배선이 안 되면 아무도 안 물어본다.

        읽기 쪽은 **허용된 것만** 열린 상태로 두고(그래서 읽기 점검은 조용하다), 쓰기만
        열린 상태를 흉내 낸다 — 그 하나로 종료 코드가 1 이 되어야 한다.
        """
        monkeypatch.setattr(
            post_load, "query_one",
            lambda sql: ("v_floor_stack" if "INSERT" in sql
                         else ("200|200" if "count(" in sql else "")))
        assert post_load.main(["--check"]) == 1

    def test_apply_does_not_ask_about_permissions(self, monkeypatch):
        """`--check` 없이 돌릴 때는 권한을 안 묻는다 — 읽기 점검과 같은 자리다.

        (적재 마무리는 갱신이 일이고, 권한 점검은 --check 의 일이다. 여기서 물으면
        갱신 경로에 라이브 조회가 하나 더 붙는다.)
        """
        monkeypatch.setattr(post_load.dbx, "run_sql", lambda sql, **k: 0)
        asked = []
        monkeypatch.setattr(post_load, "query_one",
                            lambda sql: asked.append(sql) or "200|200")
        monkeypatch.setattr(post_load, "report_map_freshness", lambda: ({}, False))
        monkeypatch.setattr(post_load, "report_tx_window_freshness",
                            lambda: ("202408", "202408", False))
        monkeypatch.setattr(post_load, "report_coverage_freshness",
                            lambda: ("202606", "202606", False))
        monkeypatch.setattr(post_load, "report_industry_mix_freshness",
                            lambda: ("202606", "202606", False))
        post_load.main([])
        assert not any("has_table_privilege" in s for s in asked)


# ── 8. 지도 상권 파일 신선도 (2026-08-14 신설 — 결정 0010) ──────────────────


class TestMapFreshness:
    """지도의 상권 면은 DB 가 아니라 **구워 둔 정적 파일**에서 읽는다.

    그래서 상권을 새로 적재하고 파일 굽기를 잊으면 **지도만** 옛날 상권을 계속 보여준다 —
    검색도 층별 화면도 멀쩡하고 에러도 안 나서, 이 검사가 없으면 아무도 모른다.
    """

    FIXED = "2020-01-01T00:00:00.000000Z"      # 의미 없는 고정 과거값(날짜 하드코딩 함정 회피)

    def test_matching_count_and_time_is_fresh(self):
        meta = {"district_cnt": 1687, "max_computed_at": self.FIXED}
        assert post_load.is_map_stale(meta, 1687, self.FIXED) is False

    def test_new_districts_loaded_but_file_not_rebaked(self):
        meta = {"district_cnt": 1650, "max_computed_at": self.FIXED}
        assert post_load.is_map_stale(meta, 1687, self.FIXED) is True

    def test_same_count_but_geometry_recomputed(self):
        """행수는 그대로인데 경계만 다시 계산된 경우 — 개수만 보면 못 잡는다."""
        meta = {"district_cnt": 1687, "max_computed_at": self.FIXED}
        assert post_load.is_map_stale(meta, 1687, "2021-06-01T00:00:00.000000Z") is True

    def test_missing_file_is_stale_not_ok(self):
        """"파일이 없으니 검사할 게 없다"고 넘어가면 텅 빈 지도를 정상이라 보고하게 된다."""
        assert post_load.is_map_stale(None, 1687, self.FIXED) is True

    def test_broken_meta_is_stale(self):
        assert post_load.is_map_stale({"district_cnt": "어쩌구"}, 1687, self.FIXED) is True
        assert post_load.is_map_stale({}, 1687, self.FIXED) is True

    def test_accepts_strings_from_psql(self):
        """psql -tA 는 문자열을 준다 — '1687' 과 1687 을 다르다고 하면 안 된다."""
        meta = {"district_cnt": 1687, "max_computed_at": self.FIXED}
        assert post_load.is_map_stale(meta, "1687", self.FIXED) is False

    def test_uses_the_bakers_own_sql_so_the_two_sides_cannot_drift(self):
        """등식의 양쪽(굽는 쪽·검사하는 쪽)이 **같은 SQL** 을 써야 한다.

        따로 적어 두면 한쪽만 고쳤을 때 자료가 그대로인데도 영영 "낡음"이 뜬다.
        """
        assert (post_load.build_district_geojson.build_meta_sql()
                == post_load.build_district_geojson.build_meta_sql())
        assert "at time zone 'UTC'" in post_load.build_district_geojson.build_meta_sql()

    def test_check_returns_1_when_the_map_file_is_stale(
        self, monkeypatch, tx_window_is_fresh, industry_mix_is_fresh
    ):
        """요약표·권한이 다 정상이어도 지도가 낡았으면 종료 코드 1 이어야 한다."""
        monkeypatch.setattr(post_load, "query_one",
                            lambda sql: "200|200" if "count(" in sql else "")
        monkeypatch.setattr(post_load.build_district_geojson, "read_meta",
                            lambda *a, **k: {"district_cnt": 1, "max_computed_at": "옛날"})
        assert post_load.main(["--check"]) == 1

    def test_check_returns_0_when_the_map_file_matches(
        self, monkeypatch, tx_window_is_fresh, coverage_is_fresh, industry_mix_is_fresh,
        no_anon_writes
    ):
        monkeypatch.setattr(post_load, "query_one",
                            lambda sql: "200|200" if "count(" in sql else "")
        monkeypatch.setattr(post_load.build_district_geojson, "read_meta",
                            lambda *a, **k: {"district_cnt": 200, "max_computed_at": "200"})
        assert post_load.main(["--check"]) == 0

    def test_apply_checks_the_map_but_never_bakes_it(self, monkeypatch, tx_window_is_fresh):
        """⚠️ 굽기까지 대신 하면 안 된다 — git 에 커밋하는 자산이라 사람이 봐야 한다.

        본 실행이 조용히 파일을 새로 쓰면, 커밋 안 된 생성물이 워킹트리에 쌓인다.
        """
        monkeypatch.setattr(post_load.dbx, "run_sql", lambda sql, **k: 0)
        monkeypatch.setattr(post_load, "query_one", lambda sql: "200|200")
        monkeypatch.setattr(post_load.build_district_geojson, "read_meta",
                            lambda *a, **k: {"district_cnt": 200, "max_computed_at": "200"})
        monkeypatch.setattr(post_load.build_district_geojson, "main",
                            lambda *a, **k: pytest.fail("post_load 가 지도 파일을 구우면 안 됩니다"))
        assert post_load.main([]) == 0

    def test_apply_returns_1_when_the_map_is_left_stale(self, monkeypatch, capsys, tx_window_is_fresh):
        """낡은 채로 끝났으면 성공으로 보고하면 안 된다 — 명령을 안내해야 한다."""
        monkeypatch.setattr(post_load.dbx, "run_sql", lambda sql, **k: 0)
        monkeypatch.setattr(post_load, "query_one", lambda sql: "200|200")
        monkeypatch.setattr(post_load.build_district_geojson, "read_meta",
                            lambda *a, **k: None)
        assert post_load.main([]) == 1
        assert "build_district_geojson.py" in capsys.readouterr().out


# ── 분기 표지 snapshot_release (2026-10-07a · 결정 0035 — 굽고, 확인하고, 올린다) ──────
#
# 위 autouse(p7_alarms_quiet)가 report_snapshot_release · precheck_snapshot_release ·
# report_store_names_freshness 를 늘 빼 두므로, 여기서는 **진짜** 함수를 import 때 잡아 둔 것으로 되돌려 본다.
_REAL_REPORT_RELEASE = post_load.report_snapshot_release
_REAL_PRECHECK = post_load.precheck_snapshot_release
_REAL_STORE_NAMES = post_load.report_store_names_freshness

FRESH_RELEASE = "202606|202606|2772484|202606|2772484|2772484"


def _levels(found):
    return [level for level, _ in found]


class TestJudgeSnapshotRelease:
    def test_all_good_is_empty(self):
        assert post_load.judge_snapshot_release(
            "202606", "202606", "2772484", "202606", "2772484", "2772484") == []

    def test_empty_table_is_an_incident_and_nothing_else(self):
        """⛔ 0줄이면 화면 가게 칸이 **조용히** 빈다 — 다른 판정은 덧붙이지 않는다."""
        found = post_load.judge_snapshot_release("", "", "", "202606", "0", "0")
        assert _levels(found) == ["사고"]
        assert "publish_snapshot.py --ym" in found[0][1]

    def test_published_quarter_with_zero_rows_is_an_incident(self):
        found = post_load.judge_snapshot_release(
            "202603", "202603", "616096", "202606", "0", "0")
        assert "사고" in _levels(found)

    def test_loaded_ahead_of_published_is_stale(self):
        found = post_load.judge_snapshot_release(
            "202609", "202606", "2800000", "202609", "2772484", "2800000")
        assert _levels(found) == ["낡음"]
        assert "python scripts/post_load.py" in found[0][1]

    def test_store_table_ahead_of_loaded_is_only_a_caution(self):
        """적재 중(반쯤 찬 새 분기) — 화면엔 안 샌다. 종료 코드를 바꾸지 않는 [주의]."""
        found = post_load.judge_snapshot_release(
            "202606", "202606", "2772484", "202609", "2772484", "2772484")
        assert _levels(found) == ["주의"]
        assert "202609" in found[0][1]
        # 2026-10-07 맹점 검사관 🟠4 — "적재기가 올립니다"는 적재기가 exit 1 로 끝난 경우 거짓이다.
        assert "적재기가 exit 1 로 끝났" in found[0][1]
        assert "python scripts/publish_snapshot.py --loaded 202609" in found[0][1]

    def test_row_count_drift_is_only_a_caution(self):
        found = post_load.judge_snapshot_release(
            "202606", "202606", "2772484", "202606", "2772490", "2772490")
        assert _levels(found) == ["주의"]
        found = post_load.judge_snapshot_release(
            "202606", "202606", "", "202606", "2772484", "2772484")
        assert _levels(found) == ["주의"], "행 수 기록이 없으면 대조할 수 없다고 알린다"

    def test_whitespace_from_psql_is_trimmed(self):
        assert post_load.judge_snapshot_release(
            " 202606 ", "202606 ", " 2772484", "202606", " 2772484 ", "2772484") == []


class TestPublishTxSql:
    """분기 요약표 여섯 + 분기 대조 + 표지 올림 = 한 트랜잭션 (2026-10-07 · 👤 (가)안 · 맹점 검사관 🟠1 · 다섯째 10-12 · 여섯째 10-13)."""

    def test_quarter_and_non_quarter_split(self):
        assert post_load.QUARTER_MVS == (
            "mv_parcel_store_names", "mv_coverage_stats", "mv_district_industry_mix",
            "mv_district_industry_floor", "mv_industry_mix_median", "mv_industry_mix_median_m")
        assert set(post_load.QUARTER_MVS) | set(post_load.NON_QUARTER_MVS) == set(post_load.REFRESH_MVS)
        assert not set(post_load.QUARTER_MVS) & set(post_load.NON_QUARTER_MVS)
        # 결정 0041 로 mv_tx_parcel_geog 를 빼 5 → 4 · 결정 0050(2026-12-31b)으로 mv_tx_floor_fix 를 더해 4 → 5.
        assert len(post_load.NON_QUARTER_MVS) == 5

    def test_tx_floor_fix_is_baked_before_the_stats_that_read_it(self):
        """⛔ 구 단가 요약표가 바른 층 표를 읽는다 — 차례가 뒤집히면 구 단가만 옛 층으로 굳는다(에러 0 · 결정 0050)."""
        mvs = post_load.REFRESH_MVS
        assert mvs.index("mv_tx_floor_fix") < mvs.index("mv_sigungu_tx_stats")
        batch = post_load.build_refresh_sql(post_load.NON_QUARTER_MVS)
        assert (batch.index("refresh materialized view concurrently mv_tx_floor_fix;")
                < batch.index("refresh materialized view concurrently mv_sigungu_tx_stats;"))

    def test_wrapped_in_one_transaction(self):
        sql = post_load.build_publish_tx_sql()
        lines = [ln.strip() for ln in sql.splitlines() if ln.strip()]
        assert lines[0] == "set statement_timeout = '600s';"
        assert lines[1] == "begin;"
        assert lines[-1] == "commit;"
        assert sql.count("begin;") == 1 and sql.count("commit;") == 1

    def test_refreshes_exactly_the_six_inside(self):
        sql = post_load.build_publish_tx_sql()
        body = sql.split("begin;", 1)[1].split("commit;", 1)[0]
        for mv in post_load.QUARTER_MVS:
            assert "refresh materialized view concurrently {};".format(mv) in body, mv
        for mv in post_load.NON_QUARTER_MVS:
            assert mv not in body, "분기와 무관한 {} 가 트랜잭션 안에 들어왔습니다".format(mv)
        assert body.count("refresh materialized view") == 6
        assert "refresh materialized view concurrently mv_district_industry_floor;" in body
        # ⛔ 가운데값 표는 업종 표를 재료로 굽는다 — 같은 트랜잭션 안에서 업종 표 **뒤**라야 방금 구운 판을 본다.
        assert (body.index("refresh materialized view concurrently mv_district_industry_mix;")
                < body.index("refresh materialized view concurrently mv_industry_mix_median;"))
        assert (body.index("refresh materialized view concurrently mv_district_industry_mix;")
                < body.index("refresh materialized view concurrently mv_industry_mix_median_m;"))
        # 굽기가 대조·올림보다 먼저다.
        assert body.index("refresh materialized view") < body.index("do $$")

    def test_non_quarter_batch_has_none_of_the_three(self):
        batch = post_load.build_refresh_sql(post_load.NON_QUARTER_MVS)
        for mv in post_load.QUARTER_MVS:
            assert mv not in batch, mv
        assert "begin" not in batch and "commit" not in batch

    def test_lock_compare_and_update_are_in_one_do_block(self):
        """F7-4 — 표지 줄을 잠그고(for update) → 셋의 분기 대조 → 같은 값으로 올림이 한 DO 안."""
        sql = post_load.build_publish_tx_sql()
        assert sql.count("do $$") == 1 and sql.count("end $$;") == 1
        do = sql[sql.index("do $$"):sql.index("end $$;")]
        lock = do.index("from public.snapshot_release r where r.id = 1 for update")
        assert do.index("select r.loaded_ym into v") < lock
        cmp_at = do.index("if s is distinct from v or c is distinct from v or m is distinct from v"
                          " or f is distinct from v\n     or g is distinct from v or h is distinct from v then")
        upd = do.index("update public.snapshot_release set published_ym = v, published_at = now()")
        assert lock < cmp_at < upd
        assert "max(t.store_snapshot_ym) into s from public.mv_parcel_store_names" in do
        assert "max(t.snapshot_ym) into c from public.mv_coverage_stats" in do
        assert "max(t.snapshot_ym) into m from public.mv_district_industry_mix" in do
        assert "max(t.snapshot_ym) into f from public.mv_district_industry_floor" in do
        assert "max(t.snapshot_ym) into g from public.mv_industry_mix_median t;" in do
        assert "max(t.snapshot_ym) into h from public.mv_industry_mix_median_m t;" in do
        assert "· 층 % · 가운데값 % · 중분류 가운데값 %" in do and "v, s, c, m, f, g, h;" in do
        assert "raise exception" in do[cmp_at:upd]
        assert "where id = 1 and published_ym < v;" in do[upd:]

    def test_update_reads_the_locked_value_not_the_column(self):
        """⛔ `published_ym = loaded_ym` 이면 대조 뒤 바뀐 loaded 가 굽지 않은 채 올라갈 수 있다(적대 🟡④)."""
        sql = post_load.build_publish_tx_sql()
        assert "published_ym = loaded_ym" not in sql


_REAL_FLOOR_FRESHNESS = post_load.report_industry_floor_freshness
_REAL_FLOOR_CONSISTENCY = post_load.report_industry_floor_consistency


class TestIndustryFloorChecks:
    """층 분포 표(2026-10-09b · 물결 2-2) — 분기는 업종 표와 같은 판정, 합은 업종 표와 대조."""

    @pytest.mark.parametrize("args, stale", [
        (("0", "62457", "62457"), False),
        (("0", "0", "0"), False),            # 두 표 다 빔 = 자료 없는 새 환경(업종 표와 같은 판단)
        ((" 0 ", "3", " 3"), False),         # psql 공백
        (("1", "62457", "62457"), True),
        (("62457", "62457", "0"), True),     # 층 표만 빔
        (("", "", ""), True),                # 못 읽음 — '정상'이라 말할 근거가 없다
        (("x", "1", "1"), True),
        ((None, None, None), True),
    ])
    def test_judge(self, args, stale):
        assert post_load.judge_industry_floor_consistency(*args) is stale

    def test_consistency_sql_is_ascii_and_compares_by_the_three_keys(self):
        sql = post_load.INDUSTRY_FLOOR_CONSISTENCY_SQL
        assert all(ord(ch) < 128 for ch in sql), "psql -c 로 가는 SQL 에 한글이 있으면 서버에서 죽습니다"
        assert "full join" in sql and "using (" not in sql
        # 빈 중분류(NULL) 열쇠도 짝을 찾게 — 그 칸만 is not distinct from (실제 실행은 test_industry_floor_migration).
        assert "f.district_id = m.district_id and f.snapshot_ym = m.snapshot_ym" in sql
        assert "f.cat_m_cd is not distinct from m.cat_m_cd" in sql
        assert "from mv_district_industry_mix" in sql and "from mv_district_industry_floor group by 1, 2, 3" in sql
        assert "f.n is distinct from m.n" in sql

    def test_freshness_sql_is_ascii_and_reads_loaded_ym(self, monkeypatch):
        asked = []
        monkeypatch.setattr(post_load, "query_one", lambda sql: asked.append(sql) or "202606|202606")
        assert _REAL_FLOOR_FRESHNESS() == ("202606", "202606", False)
        assert all(ord(ch) < 128 for ch in asked[0])
        assert "mv_district_industry_floor" in asked[0] and "loaded_ym from snapshot_release" in asked[0]

    @pytest.mark.parametrize("raw, stale, word", [
        ("202606|202606", False, "[신선] 층 분포 표 202606"),
        ("202603|202606", True, "[낡음] 층 분포 표 202603 / 다 들어온 분기(표지) 202606"),
        ("|202606", True, "[낡음] 층 분포 표가 비어 있습니다"),
        ("|", False, "[신선] 층 분포 표 (자료 없음)"),
    ])
    def test_freshness_report(self, monkeypatch, capsys, raw, stale, word):
        monkeypatch.setattr(post_load, "query_one", lambda sql: raw)
        assert _REAL_FLOOR_FRESHNESS()[2] is stale
        assert word in capsys.readouterr().out

    @pytest.mark.parametrize("raw, stale, word", [
        ("0|62457|62457", False, "[정상] 층 분포 표 합 = 업종 분포 표 (어긋남 0 상권·업종)"),
        ("12|62457|62460", True, "[낡음] 층 분포 표와 업종 분포 표가 다른 말을 합니다 — post_load.py 를 다시"),
        ("garbage", True, "[낡음]"),
    ])
    def test_consistency_report(self, monkeypatch, capsys, raw, stale, word):
        monkeypatch.setattr(post_load, "query_one", lambda sql: raw)
        assert _REAL_FLOOR_CONSISTENCY()[1] is stale
        assert word in capsys.readouterr().out

    def test_refresh_lists_the_floor_table_right_after_the_mix(self):
        mvs = post_load.REFRESH_MVS
        assert mvs.index("mv_district_industry_floor") == mvs.index("mv_district_industry_mix") + 1
        assert "mv_district_industry_floor" not in post_load.NON_QUARTER_MVS


_REAL_MEDIAN_FRESHNESS = post_load.report_industry_median_freshness
_REAL_MEDIAN_CONSISTENCY = post_load.report_industry_median_consistency


class TestIndustryMedianChecks:
    """업종 가운데값 표(2026-10-12a · 물결 2-3) — 분기는 업종 표와 같은 판정, 모집단 수는 업종 표와 대조."""

    @pytest.mark.parametrize("args, stale", [
        (("0", "2", "2"), False),
        (("0", "0", "0"), False),            # 두 표 다 빔 = 자료 없는 새 환경
        ((" 0 ", "2", " 2"), False),         # psql 공백
        (("1", "2", "2"), True),
        (("2", "0", "2"), True),             # 가운데값 표만 빔
        (("", "", ""), True),                # 못 읽음 — '정상'이라 말할 근거가 없다
        (("x", "1", "1"), True),
        ((None, None, None), True),
        # 업종 표에 두 분기가 섞인 적재 중 — SQL 이 가운데값 표의 분기만 세므로 어긋남 0 이 온다 → 정상
        # (실제 PostgreSQL 실행은 test_industry_median_migration.py 의 손으로 만든 두 분기 표).
        (("0", "2", "2"), False),
    ])
    def test_judge(self, args, stale):
        assert post_load.judge_industry_median_consistency(*args) is stale

    def test_consistency_sql_is_ascii_and_counts_the_30_store_districts_per_sido(self):
        sql = post_load.INDUSTRY_MEDIAN_CONSISTENCY_SQL
        assert all(ord(ch) < 128 for ch in sql), "psql -c 로 가는 SQL 에 한글이 있으면 서버에서 죽습니다"
        assert "full join" in sql and "using (" not in sql
        assert "from mv_industry_mix_median where scope = 'all' group by 1, 2" in sql
        # 30 = 요약표 정의의 having 과 같은 수(모집단 = 점포 30곳 이상 상권).
        assert "group by 1, 2 having sum(n) >= 30" in sql
        assert "left(d.sigungu_code, 2) as sido_cd" in sql
        assert "a.n is distinct from b.n" in sql

    def test_consistency_sql_splits_by_quarter(self):
        """업종 표 쪽은 가운데값 표에 있는 분기만 · 열쇠는 (분기, 시·도) — 두 분기 섞인 적재 중 [낡음] 오탐 방지."""
        sql = post_load.INDUSTRY_MEDIAN_CONSISTENCY_SQL
        assert "where snapshot_ym in (select snapshot_ym from mv_industry_mix_median)" in sql
        assert "on a.snapshot_ym = b.snapshot_ym and coalesce(a.sido_cd, '') = coalesce(b.sido_cd, '')" in sql

    def test_freshness_sql_is_ascii_and_reads_loaded_ym(self, monkeypatch):
        asked = []
        monkeypatch.setattr(post_load, "query_one", lambda sql: asked.append(sql) or "202606|202606")
        assert _REAL_MEDIAN_FRESHNESS() == ("202606", "202606", False)
        assert all(ord(ch) < 128 for ch in asked[0])
        assert "max(snapshot_ym) from mv_industry_mix_median" in asked[0]
        assert "loaded_ym from snapshot_release" in asked[0]

    @pytest.mark.parametrize("raw, stale, word", [
        ("202606|202606", False, "[신선] 업종 가운데값 표 202606 = 다 들어온 분기(표지)."),
        ("202603|202606", True, "[낡음] 업종 가운데값 표 202603 / 다 들어온 분기(표지) 202606"),
        ("|202606", True, "[낡음] 업종 가운데값 표가 비어 있습니다"),
        ("|", False, "[신선] 업종 가운데값 표 (자료 없음)"),
    ])
    def test_freshness_report(self, monkeypatch, capsys, raw, stale, word):
        monkeypatch.setattr(post_load, "query_one", lambda sql: raw)
        assert _REAL_MEDIAN_FRESHNESS()[2] is stale
        assert word in capsys.readouterr().out

    @pytest.mark.parametrize("raw, stale, word", [
        ("0|2|2", False, "[정상] 업종 가운데값 표 모집단 수 = 업종 분포 표의 점포 30곳 이상 상권 수 (어긋남 0 시·도)"),
        ("1|2|2", True, "[낡음] 업종 가운데값 표의 모집단 수가 업종 분포 표와 다릅니다 — post_load.py 를 다시"),
        ("garbage", True, "[낡음]"),
    ])
    def test_consistency_report(self, monkeypatch, capsys, raw, stale, word):
        monkeypatch.setattr(post_load, "query_one", lambda sql: raw)
        assert _REAL_MEDIAN_CONSISTENCY()[1] is stale
        assert word in capsys.readouterr().out

    @pytest.mark.parametrize("args, stale", [
        (("0", "70", "70"), False),
        (("0", "0", "0"), False),            # 두 표 다 빔 = 자료 없는 새 환경
        ((" 0 ", "70", " 70"), False),       # psql 공백
        (("1", "70", "70"), True),           # 한 줄만 어긋나도 — 판정을 '> 1' 로 늦추면 여기서 잡힌다
        (("3", "70", "70"), True),
        (("x", "70", "70"), True),
        (("", "", ""), True),                # 못 읽음 — '정상'이라 말할 근거가 없다
        ((None, None, None), True),
    ])
    def test_judge_recompute(self, args, stale):
        assert post_load.judge_industry_median_recompute(*args) is stale

    def test_recompute_sql_is_ascii_and_takes_the_other_road(self):
        sql = post_load.INDUSTRY_MEDIAN_RECOMPUTE_SQL
        assert all(ord(ch) < 128 for ch in sql), "psql -c 로 가는 SQL 에 한글이 있으면 서버에서 죽습니다"
        assert "percentile_cont" not in sql, "요약표와 같은 함수로 세면 같은 실수를 같이 한다"
        assert "row_number() over" in sql and "rn in ((cnt + 1) / 2, (cnt + 2) / 2)" in sql
        assert "full join re b on a.snapshot_ym = b.snapshot_ym" in sql
        # 구 코드가 빈 상권(sido_cd null)도 짝을 찾게 — using 이면 늘 거짓 [낡음](로컬 PG 시험이 실행으로 본다).
        assert "coalesce(a.sido_cd, '') = coalesce(b.sido_cd, '')" in sql and "using (snapshot_ym, sido_cd" not in sql
        assert "abs(a.med_pct - b.med) > 0.051" in sql
        # 30 = 요약표 정의의 having 과 같은 수 · 없는 업종 0 포함(coalesce … 0).
        assert "having sum(m.n) >= 30" in sql and "), 0)::float8 / p.total as share" in sql
        assert "with snap as (select distinct snapshot_ym from mv_industry_mix_median)" in sql

    @pytest.mark.parametrize("pop_raw, re_raw, stale, words", [
        ("0|2|2", "0|70|70", False,
         ["[정상] 업종 가운데값 표 모집단 수", "[정상] 업종 가운데값 표 70줄 = 다른 계산법으로 다시 센 값 (어긋남 0)."]),
        ("0|2|2", "0|12|12", False, ["[정상] 업종 가운데값 표 12줄 = 다른 계산법으로 다시 센 값 (어긋남 0)."]),
        ("0|2|2", "3|70|69", True,
         ["[정상] 업종 가운데값 표 모집단 수",
          "[낡음] 업종 가운데값 표 값이 다시 센 값과 다릅니다 — post_load.py 를 다시 돌리세요.",
          "(어긋난 줄 3 · 표 70줄 · 다시 센 69줄 — 정의가 갈렸거나 재료 표보다 먼저 구워졌습니다)"]),
        ("0|2|2", "garbage", True, ["[낡음] 업종 가운데값 표 값이 다시 센 값과 다릅니다"]),
        ("1|2|2", "0|70|70", True,
         ["[낡음] 업종 가운데값 표의 모집단 수", "[정상] 업종 가운데값 표 70줄"]),
    ])
    def test_report_runs_both_and_either_makes_it_stale(self, monkeypatch, capsys, pop_raw, re_raw, stale, words):
        """두 대조는 한 함수 안에서 차례로 돈다 — 반환 모양 (모집단 어긋남, 낡음) 그대로 · 하나라도 걸리면 낡음."""
        asked = []

        def query_one(sql):
            asked.append(sql)
            return re_raw if sql == post_load.INDUSTRY_MEDIAN_RECOMPUTE_SQL else pop_raw
        monkeypatch.setattr(post_load, "query_one", query_one)
        got = _REAL_MEDIAN_CONSISTENCY()
        assert got == (pop_raw.split("|")[0], stale)
        assert asked == [post_load.INDUSTRY_MEDIAN_CONSISTENCY_SQL, post_load.INDUSTRY_MEDIAN_RECOMPUTE_SQL]
        out = capsys.readouterr().out
        for w in words:
            assert w in out, w

    def test_refresh_lists_the_median_after_its_material(self):
        """재료(업종 표) 뒤라야 한다 — 앞이면 옛 업종 표로 굽는다(에러 0)."""
        mvs = post_load.REFRESH_MVS
        assert mvs.index("mv_industry_mix_median") > mvs.index("mv_district_industry_mix")
        assert mvs.index("mv_industry_mix_median") == mvs.index("mv_district_industry_floor") + 1
        q = post_load.QUARTER_MVS
        assert q.index("mv_industry_mix_median") > q.index("mv_district_industry_mix")
        assert "mv_industry_mix_median" not in post_load.NON_QUARTER_MVS

    @pytest.mark.parametrize("name, val", [
        ("report_industry_median_freshness", lambda: ("202603", "202606", True)),
        ("report_industry_median_consistency", lambda: ("1", True)),
        ("report_industry_median_m_freshness", lambda: ("202603", "202606", True)),
        ("report_industry_median_m_consistency", lambda: ("1", True)),
    ])
    def test_check_exits_1_when_stale(
        self, monkeypatch, map_is_fresh, tx_window_is_fresh, coverage_is_fresh,
        industry_mix_is_fresh, no_anon_writes, name, val
    ):
        monkeypatch.setattr(post_load, "query_one",
                            lambda sql: "200|200" if "count(" in sql else "")
        assert post_load.main(["--check"]) == 0
        monkeypatch.setattr(post_load, name, val)
        assert post_load.main(["--check"]) == 1


class TestSnapshotReleaseWiring:
    def test_sql_reads_the_flag_and_counts_both_quarters(self):
        sql = post_load.SNAPSHOT_RELEASE_SQL
        for piece in ("r.loaded_ym from snapshot_release r", "r.published_ym from snapshot_release r",
                      "r.loaded_rows::text", "max(snapshot_ym) from unit_business"):
            assert piece in sql, piece
        assert sql.count("select count(*) from unit_business u") == 2

    def test_industry_mix_check_compares_against_loaded_ym(self, monkeypatch):
        asked = []
        monkeypatch.setattr(post_load, "query_one", lambda sql: asked.append(sql) or "202606|202606")
        post_load.report_industry_mix_freshness()
        assert "loaded_ym from snapshot_release" in asked[0]
        assert "from unit_business" not in asked[0]

    def test_report_fresh(self, monkeypatch, capsys):
        monkeypatch.setattr(post_load, "query_one", lambda sql: FRESH_RELEASE)
        assert _REAL_REPORT_RELEASE() == (False, False)
        assert "[신선] 분기 표지" in capsys.readouterr().out

    def test_report_says_when_it_moved(self, monkeypatch, capsys):
        after = "202609|202609|2800000|202609|2800000|2800000"
        monkeypatch.setattr(post_load, "query_one", lambda sql: after)
        assert _REAL_REPORT_RELEASE("202606") == (False, False)
        assert "표지 올림 202606 → 202609" in capsys.readouterr().out
        monkeypatch.setattr(post_load, "query_one", lambda sql: FRESH_RELEASE)
        _REAL_REPORT_RELEASE("202606")
        assert "표지 올림" not in capsys.readouterr().out

    def test_report_unreadable_is_an_incident(self, monkeypatch, capsys):
        def boom(sql):
            raise RuntimeError('relation "snapshot_release" does not exist')
        monkeypatch.setattr(post_load, "query_one", boom)
        assert _REAL_REPORT_RELEASE() == (True, False)
        assert "[사고]" in capsys.readouterr().out

    def test_report_odd_shape_is_an_incident(self, monkeypatch):
        monkeypatch.setattr(post_load, "query_one", lambda sql: "202606|202606")
        assert _REAL_REPORT_RELEASE() == (True, False)

    @pytest.mark.parametrize("result", [(True, False), (False, True)])
    def test_check_exits_1_on_incident_or_stale(
        self, monkeypatch, map_is_fresh, tx_window_is_fresh, coverage_is_fresh,
        industry_mix_is_fresh, no_anon_writes, result
    ):
        monkeypatch.setattr(post_load, "query_one",
                            lambda sql: "200|200" if "count(" in sql else "")
        monkeypatch.setattr(post_load, "report_snapshot_release", lambda *a: result)
        assert post_load.main(["--check"]) == 1
        monkeypatch.setattr(post_load, "report_snapshot_release", lambda *a: (False, False))
        assert post_load.main(["--check"]) == 0

    def test_check_never_writes_or_prechecks(
        self, monkeypatch, map_is_fresh, tx_window_is_fresh, coverage_is_fresh,
        industry_mix_is_fresh, no_anon_writes
    ):
        """--check 는 DB 쓰기 0 — 굽기·표지 올림 트랜잭션을 아예 안 탄다."""
        monkeypatch.setattr(post_load, "query_one",
                            lambda sql: "200|200" if "count(" in sql else "")
        monkeypatch.setattr(post_load.dbx, "run_sql",
                            lambda *a, **k: pytest.fail("--check 가 DB 에 쓰려 했습니다"))
        post_load.main(["--check"])


# ── 가게 이름 요약표 분기 — 일곱 번째 판정 (2026-10-07 맹점 검사관 🟠3) ───────────────


class TestStoreNamesFreshness:
    _REAL = staticmethod(_REAL_STORE_NAMES)

    @pytest.mark.parametrize("names,loaded,want", [
        ("202606", "202606", False),
        ("202606", "202609", True),      # 표지는 새 분기인데 표는 옛 분기
        ("", "202606", True),            # 표가 비었다
        ("202606", "", True),            # 표지가 비었다 — 신선이라 말할 근거 없음
        (" 202606 ", "202606", False),
    ])
    def test_judge(self, names, loaded, want):
        assert post_load.is_store_names_stale(names, loaded) is want

    def test_sql_compares_against_the_flag(self):
        sql = post_load.STORE_NAMES_FRESHNESS_SQL
        assert "max(store_snapshot_ym) from mv_parcel_store_names" in sql
        assert "loaded_ym from snapshot_release" in sql

    def test_report(self, monkeypatch, capsys):
        monkeypatch.setattr(post_load, "query_one", lambda sql: "202606|202609")
        assert self._REAL() == ("202606", "202609", True)
        assert "[낡음] 가게 이름 요약표" in capsys.readouterr().out
        monkeypatch.setattr(post_load, "query_one", lambda sql: "202609|202609")
        assert self._REAL()[2] is False

    def test_check_exits_1_when_stale(
        self, monkeypatch, map_is_fresh, tx_window_is_fresh, coverage_is_fresh,
        industry_mix_is_fresh, no_anon_writes
    ):
        monkeypatch.setattr(post_load, "query_one",
                            lambda sql: "200|200" if "count(" in sql else "")
        monkeypatch.setattr(post_load, "report_store_names_freshness", lambda: ("202606", "202609", True))
        assert post_load.main(["--check"]) == 1

    def test_apply_exits_1_when_stale_after_the_transaction(self, monkeypatch):
        code, _ = _apply_flow(monkeypatch, names_stale=True)
        assert code == 1

    @pytest.mark.parametrize("name, val", [
        ("report_industry_floor_freshness", lambda: ("202603", "202606", True)),
        ("report_industry_floor_consistency", lambda: ("3", True)),
        ("report_industry_median_freshness", lambda: ("202603", "202606", True)),
        ("report_industry_median_consistency", lambda: ("1", True)),
        ("report_industry_median_m_freshness", lambda: ("202603", "202606", True)),
        ("report_industry_median_m_consistency", lambda: ("1", True)),
    ])
    def test_apply_rechecks_the_floor_table_after_the_transaction(self, monkeypatch, name, val):
        """갱신 흐름도 층 분포 표(2026-10-09b)·가운데값 표(2026-10-12a)를 다시 잰다 — 어긋나면 exit 1."""
        monkeypatch.setattr(post_load, name, val)
        code, ran = _apply_flow(monkeypatch)
        assert code == 1 and ran[-1] == post_load.build_publish_tx_sql()


# ── 갱신 흐름 — 선점검 · 한 트랜잭션 · 다시 재기 (2026-10-07) ────────────────────────


def _apply_flow(monkeypatch, pre=(False, "202606", ""), non_quarter_stale=False, names_stale=False,
                release=(False, False), rc_tx=0):
    ran = []

    def run_sql(sql, **k):
        ran.append(sql)
        return rc_tx if sql == post_load.build_publish_tx_sql() else 0
    monkeypatch.setattr(post_load.dbx, "run_sql", run_sql)
    for name, val in (
        ("precheck_snapshot_release", lambda: pre),
        ("report_freshness", lambda: ("1", "1", non_quarter_stale)),
        ("report_map_freshness", lambda: ({}, False)),
        ("report_tx_window_freshness", lambda: ("", "", False)),
        ("report_coverage_freshness", lambda: ("", "", False)),
        ("report_industry_mix_freshness", lambda: ("", "", False)),
        ("report_store_names_freshness", lambda: ("", "", names_stale)),
        ("report_snapshot_release", lambda *a: release),
    ):
        monkeypatch.setattr(post_load, name, val)
    return post_load.main([]), ran


class TestApplyFlow:
    def test_order_vacuum_then_five_then_the_transaction(self, monkeypatch):
        code, ran = _apply_flow(monkeypatch)
        assert code == 0
        assert len(ran) == 3
        assert "vacuum (analyze)" in ran[0]
        assert ran[1] == "set statement_timeout = '600s';\n" + post_load.build_refresh_sql(post_load.NON_QUARTER_MVS)
        assert ran[2] == post_load.build_publish_tx_sql()

    def test_precheck_incident_stops_before_any_refresh(self, monkeypatch):
        """F4 — 표지가 비었거나 보여 주는 분기가 0행이면 빈 요약표를 굽지 않는다(맹점 🟡2)."""
        code, ran = _apply_flow(monkeypatch, pre=(True, "", ""))
        assert code == 1 and ran == []

    def test_tx_floor_fix_count_comes_right_after_the_refresh(self, monkeypatch):
        """바른 층 건수(결정 0050)는 요약표 갱신 바로 뒤 — 판정에 걸려 멈추는 날에도 찍히고, 종료 코드에는 안 든다."""
        seen = []
        monkeypatch.setattr(post_load, "report_tx_floor_fix", lambda before: seen.append(1) or (0, 0, 3, 2, 1))
        code, ran = _apply_flow(monkeypatch)
        assert code == 0 and seen == [1]                       # 0건·낡은 번호·짝 빠짐·잃은 거래여도 exit 0
        code, ran = _apply_flow(monkeypatch, non_quarter_stale=True)
        assert code == 1 and len(ran) == 2 and seen == [1, 1]   # 분기 묶음 앞에서 멈춰도 이미 찍었다
        _apply_flow(monkeypatch, pre=(True, "", ""))
        assert seen == [1, 1]                                  # 굽지 않은 날은 안 찍는다

    def test_tx_floor_fix_ids_are_read_before_the_refresh(self, monkeypatch):
        """잃은 거래는 굽기 **앞** 목록과 견줘야 보인다 — 굽고 나서 읽으면 늘 0 이다(에러 0)."""
        order, refresh = [], "refresh materialized view concurrently mv_tx_floor_fix;"
        monkeypatch.setattr(post_load, "read_tx_floor_fix_ids", lambda: order.append("read") or {"a"})
        monkeypatch.setattr(post_load, "report_tx_floor_fix", lambda before: order.append(before))
        real = post_load.build_refresh_sql
        monkeypatch.setattr(post_load, "build_refresh_sql",
                            lambda mvs: (order.append("bake") if refresh in real(mvs) else None) or real(mvs))
        assert _apply_flow(monkeypatch)[0] == 0
        assert order == ["read", "bake", {"a"}]

    def test_check_exits_1_when_the_floor_fix_is_stale(self, monkeypatch):
        """--check 의 바른 층 낡음은 형제 "낡았나" 점검과 같은 규약이다(결정 0050) — 낡으면 1, 아니면 0. DB 쓰기는 0."""
        for name in ("report_freshness", "report_tx_window_freshness", "report_coverage_freshness",
                     "report_industry_mix_freshness", "report_store_names_freshness", "report_industry_floor_freshness",
                     "report_industry_median_freshness", "report_industry_median_m_freshness"):
            monkeypatch.setattr(post_load, name, lambda: ("", "", False))
        for name in ("report_industry_floor_consistency", "report_industry_median_consistency",
                     "report_industry_median_m_consistency"):
            monkeypatch.setattr(post_load, name, lambda: ("0", False))
        for name, val in (("report_map_freshness", ({}, False)), ("report_anon_exposure", ([], [])),
                          ("report_write_exposure", []), ("report_ledger_release", False),
                          ("report_store_history_release", None), ("report_rone_type_lag", None),
                          ("report_found_tx_release", None)):
            monkeypatch.setattr(post_load, name, lambda v=val: v)

        def no_write(*a, **k):
            raise AssertionError("--check 가 DB 에 쓰려 했다")
        monkeypatch.setattr(post_load.dbx, "run_sql", no_write)
        assert post_load.main(["--check"]) == 0
        monkeypatch.setattr(post_load, "report_tx_floor_fix_freshness", lambda: (466, 2, True))
        assert post_load.main(["--check"]) == 1

    def test_precheck_reads_the_flag_before_refresh(self, monkeypatch):
        """선점검의 표지 읽기 문장이 vacuum·refresh 보다 먼저 돈다(진짜 함수로)."""
        order = []
        monkeypatch.setattr(post_load, "query_one", lambda sql: order.append(("q", sql)) or FRESH_RELEASE)
        monkeypatch.setattr(post_load.dbx, "run_sql", lambda sql, **k: order.append(("w", sql)) or 0)
        for name, val in (
            ("report_freshness", lambda: ("1", "1", False)),
            ("report_map_freshness", lambda: ({}, False)),
            ("report_tx_window_freshness", lambda: ("", "", False)),
            ("report_coverage_freshness", lambda: ("", "", False)),
            ("report_industry_mix_freshness", lambda: ("", "", False)),
            ("report_store_names_freshness", lambda: ("", "", False)),
            ("report_snapshot_release", lambda *a: (False, False)),
        ):
            monkeypatch.setattr(post_load, name, val)
        monkeypatch.setattr(post_load, "precheck_snapshot_release", _REAL_PRECHECK)
        assert post_load.main([]) == 0
        assert order[0] == ("q", post_load.SNAPSHOT_RELEASE_SQL)
        assert all(kind == "w" for kind, _ in order[1:])

    def test_unmarked_newer_quarter_refreshes_but_exits_1(self, monkeypatch, capsys):
        """F4 — 적재기가 exit 1 로 끝났는데 사람이 다음 줄을 돌린 꼴: 갱신은 하되 끝에 1(맹점 🟠4)."""
        code, ran = _apply_flow(monkeypatch, pre=(False, "202606", "202609"))
        assert code == 1 and len(ran) == 3
        out = capsys.readouterr().out
        assert "python scripts/publish_snapshot.py --loaded 202609" in out

    def test_non_quarter_stale_stops_before_the_transaction(self, monkeypatch, capsys):
        code, ran = _apply_flow(monkeypatch, non_quarter_stale=True)
        assert code == 1 and len(ran) == 2
        assert "표지는 이번에 안 건드렸습니다" in capsys.readouterr().out

    def test_transaction_failure_says_everything_rolled_back(self, monkeypatch, capsys):
        code, ran = _apply_flow(monkeypatch, rc_tx=3)
        assert code == 1 and len(ran) == 3
        out = capsys.readouterr().out
        assert "통째로 되돌아갔습니다" in out and "그대로 202606" in out

    @pytest.mark.parametrize("release", [(True, False), (False, True)])
    def test_exit_1_when_the_flag_is_left_bad(self, monkeypatch, release):
        assert _apply_flow(monkeypatch, release=release)[0] == 1


class TestPrecheck:
    def _run(self, monkeypatch, answer):
        monkeypatch.setattr(post_load, "query_one", lambda sql: answer)
        return _REAL_PRECHECK()

    def test_fresh(self, monkeypatch):
        assert self._run(monkeypatch, FRESH_RELEASE) == (False, "202606", "")

    def test_loaded_ahead_is_not_a_stop(self, monkeypatch, capsys):
        """[낡음](다 들어온 ≠ 보여 주는)은 이번 갱신이 올릴 상태라 멈추지도 말하지도 않는다."""
        got = self._run(monkeypatch, "202609|202606|2800000|202609|2772484|2800000")
        assert got == (False, "202606", "")
        assert "[낡음]" not in capsys.readouterr().out

    @pytest.mark.parametrize("answer", ["||||0|0", "202603|202603|616096|202606|0|0"])
    def test_incident_stops(self, monkeypatch, capsys, answer):
        assert self._run(monkeypatch, answer)[0] is True
        assert "[사고]" in capsys.readouterr().out

    def test_unreadable_stops(self, monkeypatch, capsys):
        def boom(sql):
            raise RuntimeError("relation does not exist")
        monkeypatch.setattr(post_load, "query_one", boom)
        assert _REAL_PRECHECK()[0] is True

    def test_newer_unmarked_quarter_warns(self, monkeypatch, capsys):
        got = self._run(monkeypatch, "202606|202606|2772484|202609|2772484|2772484")
        assert got == (False, "202606", "202609")
        assert "[경고]" in capsys.readouterr().out


# ── 가게 이력 표지 (2026-11-01a · 결정 0045 PR④) — [주의]까지만, 종료 코드 무관 ───────────────────

_REAL_STORE_HISTORY_RELEASE = post_load.report_store_history_release


class TestStoreHistoryRelease:
    def _run(self, monkeypatch, capsys, answer):
        monkeypatch.setattr(post_load, "query_one", lambda sql: answer)
        _REAL_STORE_HISTORY_RELEASE()
        return capsys.readouterr().out.strip()

    def test_no_release_is_a_warning(self, monkeypatch, capsys):
        out = self._run(monkeypatch, capsys, "#202606")
        assert out == "[주의] 가게 이력 표지 없음 — 적재 전(마이그레이션만 들어간 상태)"

    def test_mismatch_is_a_warning_with_the_order(self, monkeypatch, capsys):
        out = self._run(monkeypatch, capsys, "201712|202603|1300000|2026-08-01#202606")
        assert out.startswith("[주의] 가게 이력 표지 202603 ≠ 보여 주는 분기 202606")
        assert "build_store_history.py → load_store_history.py" in out

    def test_history_ahead_says_post_load_will_lift_it(self, monkeypatch, capsys):
        """보완 1 F-5 — 이력이 보여 주는 분기보다 앞이면(이력 적재 ~ post_load 사이) 다시 굽지 말라고 안내한다."""
        out = self._run(monkeypatch, capsys, "201712|202609|1400000|2026-12-01#202606")
        assert out.startswith("[주의] 가게 이력 표지 202609 > 보여 주는 분기 202606")
        assert "post_load.py 가 분기 표지를 올리면 풀립니다" in out
        assert "build_store_history.py" not in out

    def test_same_quarter_is_normal(self, monkeypatch, capsys):
        out = self._run(monkeypatch, capsys, "201712|202606|1366004|2026-10-31#202606")
        assert out == "[정상] 가게 이력 표지 202606 = 보여 주는 분기 (줄 1366004 · 빌드 2026-10-31 · 시작 201712)"

    @pytest.mark.parametrize("answer", ["202606", "a|b#202606"])
    def test_odd_shape_is_a_warning_not_a_crash(self, monkeypatch, capsys, answer):
        assert self._run(monkeypatch, capsys, answer).startswith("[주의] 가게 이력 표지(store_history_release)를 읽지")

    def test_unreadable_is_a_warning(self, monkeypatch, capsys):
        def boom(sql):
            raise RuntimeError("relation \"store_history_release\" does not exist")
        monkeypatch.setattr(post_load, "query_one", boom)
        _REAL_STORE_HISTORY_RELEASE()
        assert capsys.readouterr().out.startswith("[주의] 가게 이력 표지")

    def test_sql_sent_through_psql_c_is_ascii(self):
        assert post_load.STORE_HISTORY_RELEASE_SQL.isascii()

    @pytest.mark.parametrize("answer", ["#202606", "201712|202603|1|2026-08-01#202606", "boom"])
    def test_check_exit_code_ignores_it(
        self, monkeypatch, map_is_fresh, tx_window_is_fresh, coverage_is_fresh,
        industry_mix_is_fresh, no_anon_writes, answer
    ):
        """결정 0045 「표지의 예외」 — 어긋나도 [주의]만, --check 종료 코드는 그대로 0."""
        def q(sql):
            if "store_history_release" in sql:
                if answer == "boom":
                    raise RuntimeError("relation does not exist")
                return answer
            return "200|200" if "count(" in sql else ""
        monkeypatch.setattr(post_load, "query_one", q)
        monkeypatch.setattr(post_load, "report_store_history_release", _REAL_STORE_HISTORY_RELEASE)
        assert post_load.main(["--check"]) == 0


# ── 되찾은 옛 거래 표지 (2027-01-02a) — [주의]까지만, 종료 코드 무관 ───────────────────────────────

_REAL_FOUND_TX_RELEASE = post_load.report_found_tx_release


class TestFoundTxRelease:
    def _run(self, monkeypatch, capsys, answer):
        monkeypatch.setattr(post_load, "query_one", lambda sql: answer)
        _REAL_FOUND_TX_RELEASE()
        return capsys.readouterr().out.strip()

    def test_same_count_is_normal(self, monkeypatch, capsys):
        out = self._run(monkeypatch, capsys, "202612|199758|2027-01-02#199758")
        assert out == "[정상] 되찾은 옛 거래 — 202612 까지 · 줄 199758 · 빌드 2027-01-02"

    def test_different_count_is_a_warning(self, monkeypatch, capsys):
        out = self._run(monkeypatch, capsys, "202612|199758|2027-01-02#199757")
        assert out.startswith("[주의] 되찾은 옛 거래 표지의 줄 수 199758 ≠ 실제 199757")
        assert "load_found_tx.py" in out

    def test_no_release_is_a_warning(self, monkeypatch, capsys):
        assert self._run(monkeypatch, capsys, "#0") == "[주의] 되찾은 옛 거래 표지 없음 — 적재 전(표의 줄 0)"

    @pytest.mark.parametrize("answer", ["", "202612", "a|b#3"])
    def test_odd_shape_is_a_warning_not_a_crash(self, monkeypatch, capsys, answer):
        assert self._run(monkeypatch, capsys, answer).startswith("[주의] 되찾은 옛 거래 표지(tx_found_release)를 읽지")

    def test_sql_sent_through_psql_c_is_ascii(self):
        assert post_load.FOUND_TX_RELEASE_SQL.isascii()

    @pytest.mark.parametrize("answer", ["#0", "202612|5|2027-01-02#4", "boom"])
    def test_check_exit_code_ignores_it(
        self, monkeypatch, capsys, map_is_fresh, tx_window_is_fresh, coverage_is_fresh,
        industry_mix_is_fresh, no_anon_writes, answer
    ):
        """어긋나도 [주의] 한 줄만 — --check 의 종료 코드는 그대로 0."""
        def q(sql):
            if "tx_found_release" in sql:
                if answer == "boom":
                    raise RuntimeError("relation does not exist")
                return answer
            return "200|200" if "count(" in sql else ""
        monkeypatch.setattr(post_load, "query_one", q)
        monkeypatch.setattr(post_load, "report_found_tx_release", _REAL_FOUND_TX_RELEASE)
        assert post_load.main(["--check"]) == 0
        assert "[주의] 되찾은 옛 거래" in capsys.readouterr().out

    def test_vacuum_covers_the_table(self):
        assert "tx_found" in post_load.ANALYZE_TABLES


# ── 부동산원 종류별 짝 신선도 (#422 · 2026-12-14) — [주의]까지만, 종료 코드 무관 ─────────────────────

_REAL_RONE_TYPE_LAG = post_load.report_rone_type_lag
# 뒤처짐 [주의] 줄의 꼬리(까닭 · 처방 · 일부러 안 이은 「기타」 묶음 안내).
_LAG_TAIL = ("부동산원이 상권 이름을 바꿨을 수 있습니다(#422 · build_rone_map.py 로 짝 다시 짓기 · "
             "새 이름이 「기타」 묶음뿐인 상권은 일부러 안 이음 — docs/알려진한계.md)")


class TestRoneTypeLag:
    """짝 표를 거친 (상권, 종류)의 최신 분기를 **그 종류의** 표 최신 분기와 견준다.

    응답 줄 = 종류|상권 최신 분기|그 종류 표 최신 분기|상권 수 (상권 최신 분기마다 한 줄).
    """

    def _run(self, monkeypatch, capsys, answer):
        monkeypatch.setattr(post_load, "query_one", lambda sql: answer)
        _REAL_RONE_TYPE_LAG()
        return capsys.readouterr().out.strip().splitlines()

    def test_office_names_stuck_a_quarter_behind_warn(self, monkeypatch, capsys):
        """★ #422 실제 꼴: 오피스 표 최신은 2026Q3(새 이름) 인데 짝 지은 오피스 상권 137곳이 2026Q2 에 멈춤."""
        out = self._run(monkeypatch, capsys, "\n".join([
            "오피스|2026Q2|2026Q3|137",
            "오피스|2026Q3|2026Q3|6",
            "중대형상가|2026Q3|2026Q3|365",
        ]))
        assert out == ["[주의] 부동산원 임대 동향 — 오피스: 짝 지은 상권 137/143곳이 이 종류 최신 2026Q3 보다 "
                       "뒤처짐(2026Q2) — " + _LAG_TAIL]

    def test_warning_says_the_gita_districts_are_left_on_purpose(self, monkeypatch, capsys):
        """★ 이 [주의]는 늘 뜬다(일부러 안 이은 「기타」 묶음 상권) — 「짝 다시 짓기」만 읽고 그 몫까지 잇지 않게
        문구가 「일부러 안 이음 · 알려진한계」를 함께 말한다(#422 검사 🟡3)."""
        out = self._run(monkeypatch, capsys, "오피스|2026Q2|2026Q3|98\n오피스|2026Q3|2026Q3|45")
        assert len(out) == 1
        assert "새 이름이 「기타」 묶음뿐인 상권은 일부러 안 이음 — docs/알려진한계.md" in out[0]
        assert "build_rone_map.py 로 짝 다시 짓기" in out[0]

    def test_all_types_current_is_normal(self, monkeypatch, capsys):
        """반대 방향 — 전 종류가 같은 분기면 경고 0."""
        out = self._run(monkeypatch, capsys, "오피스|2026Q3|2026Q3|143\n집합상가|2026Q3|2026Q3|217")
        assert out == ["[정상] 부동산원 임대 동향 — 짝 지은 상권이 종류마다 그 종류의 최신 분기까지 이어짐 "
                       "(오피스 2026Q3 · 집합상가 2026Q3)"]

    def test_a_type_published_later_is_not_a_lag(self, monkeypatch, capsys):
        """★ 부동산원이 오피스만 한 분기 늦게 공표한 날 — 짝은 오피스 최신까지 다 이어졌다. 표 **전체** 최댓값
        (2026Q3)과 견주면 헛경보가 난다. 종류별 최신과 견줘야 [정상]이다."""
        out = self._run(monkeypatch, capsys, "오피스|2026Q2|2026Q2|143\n중대형상가|2026Q3|2026Q3|365")
        assert out[0].startswith("[정상]")
        assert "오피스 2026Q2 · 중대형상가 2026Q3" in out[0]

    def test_counts_each_type_separately(self, monkeypatch, capsys):
        out = self._run(monkeypatch, capsys, "\n".join([
            "오피스|2026Q2|2026Q3|98", "오피스|2026Q3|2026Q3|45",
            "집합상가|2026Q1|2026Q3|1", "집합상가|2026Q2|2026Q3|2", "집합상가|2026Q3|2026Q3|214",
        ]))
        assert len(out) == 2
        assert out[0].startswith("[주의] 부동산원 임대 동향 — 오피스: 짝 지은 상권 98/143곳")
        assert out[1].startswith("[주의] 부동산원 임대 동향 — 집합상가: 짝 지은 상권 3/217곳이 이 종류 최신 2026Q3 보다 뒤처짐(2026Q2·2026Q1)")

    def test_no_rows_is_a_warning_not_normal(self, monkeypatch, capsys):
        """짝이 rent_stat 과 하나도 안 이어지면 '뒤처짐 없음'이 아니다."""
        out = self._run(monkeypatch, capsys, "")
        assert len(out) == 1 and out[0].startswith("[주의] 부동산원 임대 동향 — 짝 표(district_rone_map)가 rent_stat 과 한 줄도")

    @pytest.mark.parametrize("answer", ["오피스|2026Q3|143", "오피스|2026Q3|2026Q3|많음"])
    def test_odd_shape_is_a_warning_not_a_crash(self, monkeypatch, capsys, answer):
        assert self._run(monkeypatch, capsys, answer)[0].startswith("[주의] 부동산원 종류별 짝 신선도를 읽지")

    def test_unreadable_is_a_warning(self, monkeypatch, capsys):
        def boom(sql):
            raise RuntimeError("relation \"district_rone_map\" does not exist")
        monkeypatch.setattr(post_load, "query_one", boom)
        _REAL_RONE_TYPE_LAG()
        assert capsys.readouterr().out.startswith("[주의] 부동산원 종류별 짝 신선도를 읽지")

    def test_sql_goes_through_the_map_and_compares_per_type(self):
        """SQL 은 psql -c 로 가니 ASCII · 짝 표를 거치고 · 종류별 최댓값을 잰다."""
        sql = post_load.RONE_TYPE_LAG_SQL
        assert sql.isascii()
        assert "join rent_stat r on r.region_nm = dm.rone_region_nm" in sql
        assert "group by bld_type) t on t.bld_type = m.bld_type" in sql

    @pytest.mark.parametrize("answer", ["오피스|2026Q2|2026Q3|137", "boom"])
    def test_check_exit_code_ignores_it(
        self, monkeypatch, capsys, map_is_fresh, tx_window_is_fresh, coverage_is_fresh,
        industry_mix_is_fresh, no_anon_writes, answer
    ):
        """뒤처져도·못 읽어도 [주의]만 — --check 종료 코드는 그대로 0(못 지은 「기타」 자루 상권이 늘 남는다).
        --check 가 이 줄을 실제로 찍는지(배선)도 본다."""
        def q(sql):
            if "district_rone_map" in sql:
                if answer == "boom":
                    raise RuntimeError("relation does not exist")
                return answer
            return "200|200" if "count(" in sql else ""
        monkeypatch.setattr(post_load, "query_one", q)
        monkeypatch.setattr(post_load, "report_rone_type_lag", _REAL_RONE_TYPE_LAG)
        assert post_load.main(["--check"]) == 0
        assert "[주의] 부동산원" in capsys.readouterr().out


# ── 부동산원 종류별 짝 신선도 — 진짜 PostgreSQL 실행 (#422 검사 🟠 · 2026-12-15) ─────────────────────────
# 위 TestRoneTypeLag 는 query_one 을 가짜로 바꿔 판정만 본다 — SQL 글자가 PostgreSQL 에서 틀려도(`order by 1, 2`
# 인데 select 칸은 하나) 초록이었고, 운영에서는 넓은 except 가 예외를 받아 매번 「읽지 못했습니다」만 찍었다.
# 여기서는 로컬 PostgreSQL 에 짝 표·rent_stat 을 깔고 **진짜 query_one(psql -tA, ON_ERROR_STOP=1)** 으로 이 SQL 을
# 돌린다(접속 인자만 dbx.parts 를 바꿔 끼움 — .env 를 안 읽는다). 로컬 PG(initdb·pg_ctl·psql)가 없으면 skip
# (CI 에 DB 가 없다 — 형제 tests/test_rent_stats_newest_quarter_migration.py TestRealRun 과 같은 꼴 · 도우미도 거기서 복사).

_LAG_OLD, _LAG_NEW, _LAG_DJ = "서울>여의도마포>여의도", "서울>여의도지역>여의도", "대전>둔산>둔산"


@pytest.fixture(scope="module")
def lag_pg(tmp_path_factory):
    """로컬 PostgreSQL 하나를 띄워 (psycopg2 연결, psql 접속 인자) 를 준다."""
    psycopg2 = pytest.importorskip("psycopg2")
    initdb, pg_ctl, psql = shutil.which("initdb"), shutil.which("pg_ctl"), shutil.which("psql")
    if not initdb or not pg_ctl or not psql:
        pytest.skip("로컬 PostgreSQL(initdb·pg_ctl·psql)이 없다 — CI 는 가짜 query_one 판정(TestRoneTypeLag)만 본다")
    data = str(tmp_path_factory.mktemp("pgdata_lag"))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    subprocess.run([initdb, "-D", data, "-U", "postgres", "-A", "trust", "-E", "UTF8",
                    "--no-locale"], check=True, capture_output=True)
    log = os.path.join(data, "log.txt")
    # ⛔ capture_output 금지 — 서버 자식이 파이프를 물려받아 run() 이 끝없이 기다린다(Windows 실측 · 형제 주석).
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
        yield conn, ["-h", "127.0.0.1", "-p", str(port), "-U", "postgres", "-d", "postgres"]
        conn.close()
    finally:
        subprocess.run([pg_ctl, "-D", data, "-m", "fast", "-w", "stop"], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)


class TestRoneTypeLagRealRun:
    """운영 rent_stat·district_rone_map 의 칸 모양(필요한 칸만)을 깔고 진짜 SQL → 진짜 판정 줄.

    상권 D1·D2 · 오피스: 옛 이름 2026Q2 · 새 이름 2026Q3 · 짝 안 지은 대전 2026Q3 · 집합상가: 옛 이름 2026Q3 ·
    중대형상가: 옛 이름 2026Q2 뿐(부동산원이 이 종류만 늦게 공표한 날 — 종류별 최신과 견주므로 뒤처짐 아님).
    """

    def _setup(self, conn, map_rows):
        c = conn.cursor()
        c.execute("drop table if exists district_rone_map; drop table if exists rent_stat;")
        c.execute("create table district_rone_map (district_id text, rone_region_nm text, "
                  "primary key (district_id, rone_region_nm))")
        c.execute("create table rent_stat (quarter char(6) not null, region_code text not null, region_nm text, "
                  "bld_type text not null, primary key (quarter, region_code, bld_type))")
        c.executemany("insert into rent_stat values (%s, %s, %s, %s)", [
            ("2026Q1", "o1", _LAG_OLD, "오피스"),
            ("2026Q2", "o1", _LAG_OLD, "오피스"),
            ("2026Q3", "n1", _LAG_NEW, "오피스"),
            ("2026Q3", "d1", _LAG_DJ, "오피스"),
            ("2026Q3", "s1", _LAG_OLD, "집합상가"),
            ("2026Q2", "m1", _LAG_OLD, "중대형상가"),
        ])
        c.executemany("insert into district_rone_map values (%s, %s)", map_rows)

    def _run(self, lag_pg, monkeypatch, capsys, map_rows):
        conn, args = lag_pg
        self._setup(conn, map_rows)
        monkeypatch.setattr(post_load.dbx, "parts", lambda: (list(args), ""))
        _REAL_RONE_TYPE_LAG()
        return capsys.readouterr().out.strip().splitlines()

    def test_a_district_stuck_on_the_old_name_warns(self, lag_pg, monkeypatch, capsys):
        """★ 뒤처짐 있음 — D1·D3 은 옛 이름만(오피스 2026Q2), D2 는 옛·새 둘(오피스 2026Q3) → 오피스 2/3 [주의] 한 줄만.
        뒤처진 상권을 둘로 둔다 — 하나면 SQL 의 상권 수(count)가 늘 1 로 바뀌어도 숫자가 같아 못 잡는다(#422 검사 🟡2)."""
        out = self._run(lag_pg, monkeypatch, capsys,
                        [("D1", _LAG_OLD), ("D2", _LAG_OLD), ("D2", _LAG_NEW), ("D3", _LAG_OLD)])
        assert out == ["[주의] 부동산원 임대 동향 — 오피스: 짝 지은 상권 2/3곳이 이 종류 최신 2026Q3 보다 "
                       "뒤처짐(2026Q2) — " + _LAG_TAIL]

    def test_all_districts_current_is_normal(self, lag_pg, monkeypatch, capsys):
        """반대 방향 — D1 에도 새 이름을 이으면 뒤처짐 0 → [정상] 한 줄(늦게 공표한 중대형상가 2026Q2 도 정상)."""
        out = self._run(lag_pg, monkeypatch, capsys,
                        [("D1", _LAG_OLD), ("D1", _LAG_NEW), ("D2", _LAG_OLD), ("D2", _LAG_NEW)])
        assert out == ["[정상] 부동산원 임대 동향 — 짝 지은 상권이 종류마다 그 종류의 최신 분기까지 이어짐 "
                       "(오피스 2026Q3 · 중대형상가 2026Q2 · 집합상가 2026Q3)"]
