# -*- coding: utf-8 -*-
"""
scripts/collectors/collect_rone.py 단위 테스트

라이브 API·Supabase 없이 검증한다 (requests는 전부 흉내낸다):
  1. quarter_id / quarter_range  — 분기 시점 생성(연도 넘김·옛날→최근 순·1~4만 허용)
  2. 응답 파싱                   — read_result_code/read_total_count/extract_rows
                                    (정상/빈/이상 봉투 3케이스 — R-ONE은 리스트 기반 봉투)
  3. is_quiet_zero               — 형식 오류가 에러 없이 0건으로 오는 함정 가드
  4. floor_bucket_key            — 7구간 매핑 + 미지원 문자열 None
  5. mask_secret                 — 'KEY=' 파라미터를 로그·DB로 새지 않게
  6. fetch_page                  — 'INFO-000' 판정·재시도
  7. collect_one                 — raw 원자성, quiet-zero는 pending(raw 무기록), 덜 받음은 failed
  8. parse_args

conftest.py를 새로 만들지 않기 위해(다른 수집기 작업과 충돌 방지),
sys.path 조작은 이 파일 안에서만 한다.
"""

import json
import os
import sys

import pytest
import requests

_COLLECTORS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "scripts", "collectors",
)
_SCRIPTS_DIR = os.path.dirname(_COLLECTORS_DIR)
for _p in (_SCRIPTS_DIR, _COLLECTORS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import collect_rone as target  # noqa: E402


# ── 픽스처 (§1.2 문서화된 응답 필드 그대로: GRP_FULLNM·CLS_NM·ITM_NM·DTA_VAL 등) ──

ROW_FLOOR_UTIL = {
    "GRP_ID": "1168000000", "GRP_NM": "강남", "GRP_FULLNM": "서울>강남",
    "CLS_NM": "1층", "ITM_NM": "효용비율", "DTA_VAL": "100.0",
    "UI_NM": "%", "WRTTIME_DESC": "2026년 2분기",
}
ROW_REGION_RENT = {
    "GRP_ID": "1168000000", "GRP_NM": "강남", "CLS_NM": "강남",
    "ITM_NM": "임대료", "DTA_VAL": "54.11", "UI_NM": "천원/㎡", "WRTTIME_DESC": "2026년 2분기",
}


def envelope(rows, total_count=None, code="INFO-000", msg="정상 처리되었습니다."):
    """R-ONE 응답 봉투. rows=None이면 0건(quiet-zero) 형태를 흉내낸다."""
    if rows is None:
        row_list, total = [], 0
    else:
        row_list = rows
        total = total_count if total_count is not None else len(rows)
    return {
        "SttsApiTblData": [
            {"head": [{"list_total_count": total}, {"RESULT": {"CODE": code, "MESSAGE": msg}}]},
            {"row": row_list},
        ]
    }


class _FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text if text else (json.dumps(payload, ensure_ascii=False)
                                       if payload is not None else "")

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class _FakeSession:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append({"url": url, "params": dict(params or {})})
        r = self._responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


# ── 1. quarter_id / quarter_range ────────────────────────────────────────────


@pytest.mark.parametrize("q,expected", [(1, "202601"), (2, "202602"), (3, "202603"), (4, "202604")])
def test_quarter_id_formats_two_digit_quarter(q, expected):
    assert target.quarter_id(2026, q) == expected


@pytest.mark.parametrize("bad", [0, 5, -1, 13])
def test_quarter_id_rejects_out_of_range(bad):
    with pytest.raises(ValueError):
        target.quarter_id(2026, bad)


def test_quarter_range_is_oldest_first():
    assert target.quarter_range("202602", 3) == ["202504", "202601", "202602"]


def test_quarter_range_crosses_year_boundary():
    assert target.quarter_range("202601", 2) == ["202504", "202601"]


def test_quarter_range_pilot_default_quarters():
    quarters = target.quarter_range("202602", target.DEFAULT_QUARTERS)
    assert len(quarters) == target.DEFAULT_QUARTERS
    assert quarters[-1] == "202602"


@pytest.mark.parametrize("bad", ["2026", "20260", "2026-2", "20265", "20260", "abcdef"])
def test_quarter_range_rejects_bad_qid(bad):
    with pytest.raises(ValueError):
        target.quarter_range(bad, 3)


def test_quarter_range_rejects_non_positive_count():
    with pytest.raises(ValueError):
        target.quarter_range("202602", 0)


# ── 2. 응답 파싱 (리스트 기반 봉투) ──────────────────────────────────────────


def test_read_result_code_and_total_count_normal_envelope():
    p = envelope([ROW_FLOOR_UTIL], total_count=48)
    assert target.read_result_code(p) == ("INFO-000", "정상 처리되었습니다.")
    assert target.read_total_count(p) == 48


def test_read_result_code_empty_envelope():
    """quiet-zero — 형식 오류가 에러 없이 0건으로 온다(§1.2 실측 함정)."""
    p = envelope([], total_count=0)
    assert target.read_result_code(p) == ("INFO-000", "정상 처리되었습니다.")
    assert target.read_total_count(p) == 0
    assert target.extract_rows(p) == []


@pytest.mark.parametrize("garbage", [
    None,
    {},
    {"SttsApiTblData": "이상함"},
    {"SttsApiTblData": [{"head": "이상함"}]},
    {"SttsApiTblData": [{"head": [{"list_total_count": "?"}]}]},
])
def test_read_result_code_handles_garbage_envelope(garbage):
    assert target.read_result_code(garbage) == ("", "")
    assert target.read_total_count(garbage) == 0
    assert target.extract_rows(garbage) == []


def test_read_result_code_falls_back_to_top_level_result():
    """head가 없어도 최상위에 RESULT가 바로 오는 오류 응답 관행을 방어한다."""
    p = {"RESULT": {"CODE": "ERROR-336", "MESSAGE": "데이터요청은 한번에 최대 1,000건을 넘을 수 없습니다."}}
    assert target.read_result_code(p) == ("ERROR-336", "데이터요청은 한번에 최대 1,000건을 넘을 수 없습니다.")


def test_extract_rows_normal():
    p = envelope([ROW_FLOOR_UTIL, ROW_REGION_RENT])
    assert target.extract_rows(p) == [ROW_FLOOR_UTIL, ROW_REGION_RENT]


# ── 3. is_quiet_zero ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("total,expected", [(0, True), (1, False), (100, False)])
def test_is_quiet_zero(total, expected):
    assert target.is_quiet_zero(total) is expected


# ── 4. floor_bucket_key ───────────────────────────────────────────────────────


@pytest.mark.parametrize("cls_nm,expected", [
    ("지하1층", "-1"), ("1층", "1"), ("2층", "2"), ("3층", "3"),
    ("4층", "4"), ("5층", "5"), ("6층이상", "6+"),
])
def test_floor_bucket_key_maps_seven_buckets(cls_nm, expected):
    assert target.floor_bucket_key(cls_nm) == expected


@pytest.mark.parametrize("bad", ["지하2층", "7층", "옥탑", "", None, "강남"])
def test_floor_bucket_key_unsupported_is_none(bad):
    assert target.floor_bucket_key(bad) is None


# ── 5. mask_secret ───────────────────────────────────────────────────────────


def test_mask_secret_hides_query_form():
    out = target.mask_secret("GET https://x?KEY=ABC123&STATBL_ID=T249023134703697")
    assert "ABC123" not in out
    assert target.SECRET_MASK in out


def test_mask_secret_hides_bare_key():
    key = "a+b/c=="
    out = target.mask_secret("키가 그냥 박힘: a+b/c==", key)
    assert "a+b/c==" not in out


def test_mask_secret_none_is_empty():
    assert target.mask_secret(None) == ""


def test_mask_secret_does_not_over_match_other_params():
    """'KEY'는 짧은 이름이라 다른 파라미터를 잘못 지우면 안 된다(STATBL_ID 등)."""
    out = target.mask_secret("STATBL_ID=T249023134703697&DTACYCLE_CD=QY")
    assert "T249023134703697" in out
    assert "QY" in out


# ── 6. fetch_page ────────────────────────────────────────────────────────────


def test_fetch_page_success_sends_expected_params():
    s = _FakeSession([_FakeResponse(200, envelope([ROW_FLOOR_UTIL]))])
    payload = target.fetch_page(s, "KEY", "T249023134703697", "202602", 1)
    assert target.extract_rows(payload) == [ROW_FLOOR_UTIL]
    p = s.calls[0]["params"]
    assert p["STATBL_ID"] == "T249023134703697"
    assert p["WRTTIME_IDTFR_ID"] == "202602"
    assert p["DTACYCLE_CD"] == "QY"
    assert p["Type"] == "json" and p["pSize"] == target.NUM_OF_ROWS


def test_fetch_page_accepts_info_000_code():
    """★ 이 API의 성공 코드는 'INFO-000'이다 — 숫자 3자리로 비교하면 전부 실패한다."""
    assert target.RESULT_CODE_OK == "INFO-000"
    s = _FakeSession([_FakeResponse(200, envelope([ROW_FLOOR_UTIL], code="INFO-000"))])
    assert target.extract_rows(target.fetch_page(s, "K", "T1", "202602", 1))


def test_fetch_page_raises_on_other_result_code():
    s = _FakeSession([_FakeResponse(200, envelope([], code="ERROR-336", msg="1,000건 초과"))])
    with pytest.raises(target.ApiError, match="CODE=ERROR-336"):
        target.fetch_page(s, "K", "T1", "202602", 1)


def test_fetch_page_retries_5xx_then_succeeds():
    s = _FakeSession([
        _FakeResponse(503, None, text="bad gateway"),
        _FakeResponse(200, envelope([ROW_FLOOR_UTIL])),
    ])
    slept = []
    payload = target.fetch_page(s, "K", "T1", "202602", 1, sleep=slept.append)
    assert target.extract_rows(payload) == [ROW_FLOOR_UTIL]
    assert len(s.calls) == 2 and slept == [2]


def test_fetch_page_masks_key_in_network_error():
    s = _FakeSession([requests.RequestException("https://x?KEY=SECRET")])
    with pytest.raises(target.ApiError) as e:
        target.fetch_page(s, "SECRET", "T1", "202602", 1, retry_count=1, sleep=lambda _s: None)
    assert "SECRET" not in str(e.value)


# ── 7. collect_one — raw 원자성 ───────────────────────────────────────────────


def test_collect_one_writes_raw_with_full_context(tmp_path):
    s = _FakeSession([_FakeResponse(200, envelope([ROW_FLOOR_UTIL]))])
    r = target.collect_one(s, "K", "집합상가", "floor_util", "202602", str(tmp_path))
    assert r["status"] == "done" and r["row_count"] == 1 and r["calls"] == 1

    path = target.raw_path(str(tmp_path), "집합상가", "floor_util")
    rows = [json.loads(x) for x in open(path, encoding="utf-8")]
    assert len(rows) == 1
    assert rows[0]["bld_type"] == "집합상가"
    assert rows[0]["metric"] == "floor_util"
    assert rows[0]["quarter_id"] == "202602"
    assert rows[0]["row"] == ROW_FLOOR_UTIL


def test_collect_one_quiet_zero_stays_pending_and_writes_no_raw(tmp_path):
    """★ 0건(미공표 분기)은 done 으로 굳히지 않는다 — pending 유지 + raw 무기록.

    세션 548 정정: 옛 시험은 0건을 done 으로 단언해 CLAUDE.md 수집 규칙("0건 응답 분기는
    done 으로 굳히지 않는다") 위반을 박제하고 있었다. 서울 수집기 3종과 같은 꼴로 맞춘다.
    """
    s = _FakeSession([_FakeResponse(200, envelope([], total_count=0))])
    r = target.collect_one(s, "K", "집합상가", "floor_util", "202403", str(tmp_path))
    assert r["status"] == "pending"
    assert r["row_count"] == 0 and r["calls"] == 1
    assert "0건" in r["error_msg"] and "done 으로 굳히지 않는다" in r["error_msg"]
    assert not os.path.exists(target.raw_path(str(tmp_path), "집합상가", "floor_util"))


def test_collect_one_short_rows_fail_and_write_no_raw(tmp_path):
    """받은 행 < list_total_count 면 done 이 아니라 failed + raw 무기록(호출 수는 다 센다)."""
    s = _FakeSession([
        _FakeResponse(200, envelope([ROW_FLOOR_UTIL] * 1000, total_count=1500)),
        _FakeResponse(200, envelope([ROW_FLOOR_UTIL] * 200, total_count=1500)),
    ])
    r = target.collect_one(s, "K", "집합상가", "floor_util", "202602", str(tmp_path))
    assert r["status"] == "failed" and r["calls"] == 2
    assert "1,200" in r["error_msg"] and "1,500" in r["error_msg"]
    assert not os.path.exists(target.raw_path(str(tmp_path), "집합상가", "floor_util"))


def test_collect_one_short_when_later_page_drops_total(tmp_path):
    """뒤 쪽이 list_total_count 를 0 으로 주며 비어 와도 첫 쪽의 1500 을 잊지 않는다."""
    s = _FakeSession([
        _FakeResponse(200, envelope([ROW_FLOOR_UTIL] * 1000, total_count=1500)),
        _FakeResponse(200, envelope([], total_count=0)),
    ])
    r = target.collect_one(s, "K", "집합상가", "floor_util", "202602", str(tmp_path))
    assert r["status"] == "failed"
    assert not os.path.exists(target.raw_path(str(tmp_path), "집합상가", "floor_util"))


def test_collect_one_truncated_still_done_with_warning(tmp_path):
    """쪽 상한(절단)은 지금 동작 그대로 — done + 절단 경고(덜 받음으로 failed 하지 않는다)."""
    huge = target.NUM_OF_ROWS * target.MAX_PAGES + 1
    s = _FakeSession([_FakeResponse(200, envelope([ROW_FLOOR_UTIL], total_count=huge))]
                     * target.MAX_PAGES)
    r = target.collect_one(s, "K", "집합상가", "floor_util", "202602", str(tmp_path))
    assert r["status"] == "done" and r["row_count"] == target.MAX_PAGES
    assert "절단" in r["error_msg"]


def test_collect_one_more_rows_than_total_is_done_with_warning(tmp_path):
    """받은 행이 list_total_count 보다 많으면(중복) 지금처럼 done + 경고만."""
    s = _FakeSession([_FakeResponse(200, envelope([ROW_FLOOR_UTIL] * 2, total_count=1))])
    r = target.collect_one(s, "K", "집합상가", "floor_util", "202602", str(tmp_path))
    assert r["status"] == "done" and r["row_count"] == 2
    assert "중복" in r["error_msg"]


def test_collect_one_writes_nothing_when_it_fails(tmp_path):
    s = _FakeSession([_FakeResponse(200, envelope([], code="ERROR-500", msg="터짐"))])
    r = target.collect_one(s, "K", "집합상가", "floor_util", "202602", str(tmp_path),
                           retry_count=1, sleep=lambda _s: None)
    assert r["status"] == "failed" and r["calls"] == 1
    assert not os.path.exists(target.raw_path(str(tmp_path), "집합상가", "floor_util"))


# ── 8. parse_args ─────────────────────────────────────────────────────────────


def test_parse_args_defaults():
    o = target.parse_args([])
    assert o["bld_type"] is None and o["metric"] is None
    assert o["quarters"] == target.DEFAULT_QUARTERS
    assert o["dry_run"] is False and o["retry_failed"] is False
    assert o["raw_dir"].endswith(os.path.join("data", "raw", "rone"))
    # end_qid는 실행 시점 현재 분기로 자동 채워진다 (6자리 YYYYQQ 형식이어야 한다)
    assert len(o["end_qid"]) == 6 and o["end_qid"].isdigit()


def test_parse_args_overrides():
    o = target.parse_args(["--bld-type", "집합상가", "--metric", "floor_util",
                           "--quarters", "4", "--end-qid", "202602",
                           "--daily-budget", "100", "--limit", "3",
                           "--dry-run", "--retry-failed"])
    assert o["bld_type"] == "집합상가" and o["metric"] == "floor_util"
    assert o["quarters"] == 4 and o["end_qid"] == "202602"
    assert o["daily_budget"] == 100 and o["limit"] == 3
    assert o["dry_run"] and o["retry_failed"]


def test_parse_args_rejects_unknown_bld_type():
    with pytest.raises(ValueError, match="--bld-type"):
        target.parse_args(["--bld-type", "아파트"])


def test_parse_args_rejects_unknown_metric():
    with pytest.raises(ValueError, match="--metric"):
        target.parse_args(["--metric", "면적"])


def test_parse_args_rejects_unknown_flag_like_help():
    with pytest.raises(ValueError, match="알 수 없는 인자"):
        target.parse_args(["--help"])


def test_parse_args_rejects_typo_does_not_silently_set_dry_run():
    with pytest.raises(ValueError, match="알 수 없는 인자"):
        target.parse_args(["--dryrun"])


def test_parse_args_missing_value():
    with pytest.raises(ValueError, match="뒤에 값이 필요"):
        target.parse_args(["--quarters"])


# ── 부가: 상수 정합성 (STATBL_IDS·BLD_TYPE_SLUG가 BLD_TYPES/METRICS와 어긋나지 않게) ──


def test_statbl_ids_cover_every_bld_type_and_metric():
    for bt in target.BLD_TYPES:
        assert bt in target.STATBL_IDS, bt
        for metric in target.METRICS:
            assert metric in target.STATBL_IDS[bt], (bt, metric)


def _all_ids(tables):
    return [tables[bt][m] for bt in target.BLD_TYPES for m in target.METRICS]


# 2026-12-13 라이브 실측으로 받은 새 표 번호(차례 = floor_util, region_rent, vacancy, rent_price_index,
# yield, conversion). 코드에 옮겨 적은 것과 글자로 대조한다.
NEW_IDS_2026Q3 = {
    "집합상가": "T265223143706844 T265403143656863 T267763143643502 "
                "T263223143803944 T265693143819594 T269083143829036",
    "중대형상가": "T261943143757415 T269343143745470 T267693143622612 "
                  "T261873143732011 T263423143761263 T269993143631935",
    "소규모상가": "T265443143777773 T269273143698159 T262053143683833 "
                  "T266483143672471 T263433143798468 T265023143785924",
    "오피스": "T264253143848552 T264053143882231 T266043143871521 "
              "T261343143863762 T266013143663322 T269683143851903",
}


def test_new_table_ids_match_the_measured_list_letter_by_letter():
    order = ("floor_util", "region_rent", "vacancy", "rent_price_index", "yield", "conversion")
    for bt, ids in NEW_IDS_2026Q3.items():
        assert target.STATBL_IDS_2026Q3[bt] == dict(zip(order, ids.split(), strict=True)), bt
    assert set(target.STATBL_IDS_2026Q3) == set(target.BLD_TYPES)


def test_table_ids_never_repeat_within_or_across_series():
    """번호 하나가 두 자리에 있으면 다른 지표·다른 종류의 값이 에러 없이 들어온다."""
    old, new = _all_ids(target.STATBL_IDS), _all_ids(target.STATBL_IDS_2026Q3)
    assert len(old) == len(set(old)) == 24
    assert len(new) == len(set(new)) == 24
    assert not set(old) & set(new)


@pytest.mark.parametrize("qid,series", [
    ("202403", "old"), ("202504", "old"), ("202601", "old"), ("202602", "old"),
    ("202603", "new"), ("202604", "new"), ("202701", "new"),
])
def test_statbl_id_switches_at_2026q3(qid, series):
    tables = target.STATBL_IDS if series == "old" else target.STATBL_IDS_2026Q3
    for bt in target.BLD_TYPES:
        for metric in target.METRICS:
            assert target.statbl_id_for(bt, metric, qid) == tables[bt][metric]


@pytest.mark.parametrize("qid,expected", [
    ("202602", "TT244763134428698"),     # 지난 분기를 다시 받을 때는 옛 표
    ("202603", "T266043143871521"),
])
def test_collect_one_asks_the_table_of_that_quarter(tmp_path, qid, expected):
    s = _FakeSession([_FakeResponse(200, envelope([ROW_REGION_RENT]))])
    assert target.collect_one(s, "K", "오피스", "vacancy", qid, str(tmp_path))["status"] == "done"
    assert s.calls[0]["params"]["STATBL_ID"] == expected
    assert s.calls[0]["params"]["WRTTIME_IDTFR_ID"] == qid


def test_bld_type_slug_covers_every_bld_type():
    for bt in target.BLD_TYPES:
        assert bt in target.BLD_TYPE_SLUG, bt


# ── budget_verdict (collect_transactions.py와 패리티 — 적대검증 지적 반영) ──


def test_budget_verdict_fits_when_budget_is_enough():
    v = target.budget_verdict(calls_used=100, planned_calls=96, budget=500)
    assert v["remaining"] == 400
    assert v["fits"] is True
    assert v["shortfall"] == 0


def test_budget_verdict_reports_shortfall_when_not_enough():
    v = target.budget_verdict(calls_used=450, planned_calls=96, budget=500)
    assert v["remaining"] == 50
    assert v["fits"] is False
    assert v["shortfall"] == 46


def test_budget_verdict_exact_fit_is_still_a_fit():
    v = target.budget_verdict(calls_used=404, planned_calls=96, budget=500)
    assert v["remaining"] == 96 and v["fits"] is True and v["shortfall"] == 0


def test_budget_verdict_never_reports_negative_remaining():
    v = target.budget_verdict(calls_used=99999, planned_calls=10, budget=500)
    assert v["remaining"] == 0 and v["fits"] is False and v["shortfall"] == 10


# ── 9. 호출 수 주기 기록 (강제 종료 시 유실 방지) ────────────────────────────


def test_maybe_flush_quota_log_주기_전에는_적지_않는다(monkeypatch):
    """조합마다 DB를 두드리면 수집이 느려진다 — 주기에 도달했을 때만 적는다."""
    called = []
    monkeypatch.setattr(target, "flush_quota_log", lambda *a: called.append(a[-1]))
    assert target.maybe_flush_quota_log("u", {}, "2026-08-09", 0, 99, 0) == 0
    assert called == []


def _pending_combos(n):
    """(건물유형, 지표, 분기, attempts) 조합 n개. 분기는 main()이 만드는 범위 안이어야 한다."""
    out = []
    for q in target.quarter_range("202602", target.DEFAULT_QUARTERS):
        for bld_type in target.BLD_TYPES:
            for metric in target.METRICS:
                out.append((bld_type, metric, q, 0))
                if len(out) == n:
                    return out
    return out


def _stub_main_deps(monkeypatch, pending, flushed, flush_fail_first=0):
    """main()의 DB·API를 전부 흉내낸다. flushed에 flush_quota_log가 받은 session_calls를 쌓는다."""
    state = {"fails": flush_fail_first}
    processed = []

    monkeypatch.setattr(target, "get_supabase_config", lambda: ("https://x.supabase.co", "k"))
    monkeypatch.setattr(target, "get_api_key", lambda: "APIKEY")
    monkeypatch.setattr(target, "seed_progress", lambda *a, **kw: len(pending))
    monkeypatch.setattr(target, "fetch_pending", lambda *a, **kw: list(pending))
    monkeypatch.setattr(target, "progress_status_counts", lambda *a, **kw: {})
    monkeypatch.setattr(target, "read_quota_baseline", lambda *a, **kw: 0)
    monkeypatch.setattr(target, "save_progress", lambda *a, **kw: None)
    monkeypatch.setattr(target, "install_sigint_handler", lambda: None)

    def fake_collect_one(session, key, bld_type, metric, quarter_id_, raw_dir, **kw):  # noqa: ARG001
        processed.append((bld_type, metric, quarter_id_))
        return {"status": "done", "row_count": 1, "error_msg": None, "calls": 1}

    def fake_flush(base_url, headers, log_date, baseline, session_calls):  # noqa: ARG001
        if state["fails"] > 0:
            state["fails"] -= 1
            raise RuntimeError("api_quota_log 저장 실패 (HTTP 503)")
        flushed.append(session_calls)

    monkeypatch.setattr(target, "collect_one", fake_collect_one)
    monkeypatch.setattr(target, "flush_quota_log", fake_flush)
    monkeypatch.setattr(sys, "argv", ["prog", "--end-qid", "202602",
                                      "--daily-budget", "100000"])
    return processed


def test_main_호출수를_100콜마다_중간에_기록한다(monkeypatch):
    """★ finally에서만 적으면 강제 종료 시 그 세션 호출 수가 통째로 증발한다.

    2026-08-09 브이월드 실측: raw 10,000줄인데 api_quota_log는 6,952건 — 약 3,000건
    유실. 구조가 같은 이 수집기도 똑같이 뚫린다. 유실된 만큼 같은 날 재실행의
    baseline이 낮게 읽혀 일 예산 캡이 뚫린다.
    """
    flushed = []
    processed = _stub_main_deps(monkeypatch, _pending_combos(250), flushed)

    assert target.main() == 0
    assert len(processed) == 250
    # 100·200에서 중간 기록 + finally 마지막 기록. 값은 누적치라 단조 증가한다.
    assert flushed == [100, 200, 250]


def test_main_중간_기록이_실패해도_수집은_계속되고_경고를_남긴다(monkeypatch, capsys):
    """기록은 안전장치일 뿐이다 — 그것 때문에 수집이 죽으면 손해가 더 크다.

    단 조용히 넘어가지도 않는다(PR #32: 침묵하는 실패가 가장 위험하다).
    """
    flushed = []
    processed = _stub_main_deps(monkeypatch, _pending_combos(250), flushed, flush_fail_first=1)

    assert target.main() == 0
    assert len(processed) == 250          # 250조합 전부 계속 처리됐다
    out = capsys.readouterr().out
    assert "[경고]" in out and "중간 기록 실패" in out
    # 100에서 실패 → 기준점이 안 밀리므로 **다음 호출(101)에서 곧바로 재시도**한다.
    # 값이 누적치라 한 번만 성공해도 그때까지의 호출이 전부 장부에 들어간다(손실 0).
    assert flushed == [101, 201, 250]


# ── 10. 최신 분기가 전부 INFO-200 — 까닭 후보 한 줄 ───────────────────────────


NO_DATA = {"status": "failed", "row_count": None, "calls": 1,
           "error_msg": "CODE=INFO-200 해당하는 데이터가 없습니다."}
DONE = {"status": "done", "row_count": 1, "error_msg": None, "calls": 1}


def test_collect_one_info_200_is_recognised_as_no_data(tmp_path):
    """진짜 응답 → collect_one → 판정까지 한 줄로 잇는다(문구가 어긋나면 안내가 영영 안 뜬다)."""
    body = {"RESULT": {"CODE": "INFO-200", "MESSAGE": "해당하는 데이터가 없습니다."}}
    r = target.collect_one(_FakeSession([_FakeResponse(200, body)]), "K", "오피스", "vacancy",
                           "202604", str(tmp_path))
    assert r["status"] == "failed" and target.is_no_data_result(r)


@pytest.mark.parametrize("msg", [None, "", "CODE=ERROR-500 INFO-200 아님", "HTTP 503",
                                 "0건 응답 — 아직 발표 안 된 분기로 보인다"])
def test_other_failures_are_not_no_data(msg):
    assert not target.is_no_data_result({"error_msg": msg})


def test_all_no_data_needs_at_least_one_and_every_one():
    assert target.all_no_data([NO_DATA, NO_DATA])
    assert not target.all_no_data([NO_DATA, DONE])
    assert not target.all_no_data([DONE])
    assert not target.all_no_data([])


def _run_main_with(monkeypatch, result_of, quarters=("202602", "202603")):
    """main() 을 (종류, 지표, 분기) → 결과 함수로 돌린다. 끝 분기는 202603."""
    pending = [(bt, m, q, 0) for q in quarters for bt in target.BLD_TYPES for m in target.METRICS]
    _stub_main_deps(monkeypatch, pending, [])
    monkeypatch.setattr(target, "collect_one",
                        lambda _s, _k, bt, m, q, _d, **_kw: dict(result_of(bt, m, q)))
    monkeypatch.setattr(sys, "argv", ["prog", "--end-qid", "202603", "--quarters", "2"])
    return target.main()


def test_main_prints_the_hint_when_the_latest_quarter_is_all_no_data(monkeypatch, capsys):
    """지난 분기를 잘 받았어도, 최신 분기가 전부 INFO-200 이면 한 줄이 뜬다."""
    assert _run_main_with(monkeypatch, lambda bt, m, q: NO_DATA if q == "202603" else DONE) == 0
    out = capsys.readouterr().out
    assert out.count("[확인] 202603 은 받은 24개 조합이 전부 INFO-200") == 1
    assert "표 번호를 또 바꿨을 수 있습니다" in out and "SttsApiTbl.do" in out and "(YYYY년N분기~)" in out


@pytest.mark.parametrize("label,result_of", [
    ("최신 분기 하나만 받아도", lambda bt, m, q: DONE if (bt, m) == ("오피스", "yield") else NO_DATA),
    ("지난 분기만 INFO-200", lambda bt, m, q: NO_DATA if q == "202602" else DONE),
    ("전부 받음", lambda bt, m, q: DONE),
])
def test_main_stays_quiet_otherwise(monkeypatch, capsys, label, result_of):
    assert _run_main_with(monkeypatch, result_of) == 0
    assert "[확인]" not in capsys.readouterr().out, label


def test_main_stays_quiet_when_the_latest_quarter_was_not_fetched(monkeypatch, capsys):
    """예산이 끝나 최신 분기를 하나도 안 물었으면 아무 말도 하지 않는다."""
    assert _run_main_with(monkeypatch, lambda bt, m, q: NO_DATA, quarters=("202602",)) == 0
    assert "[확인]" not in capsys.readouterr().out


# ── 11. 기다리면 나올 INFO-200 은 시도로 세지 않는다 · failed 가 남으면 그렇다고 말한다 ──


def _row(q, attempts=0, msg=NO_DATA["error_msg"], scope="오피스:vacancy"):
    return {"scope_key": scope, "period_key": q, "attempts": attempts, "error_msg": msg}


@pytest.mark.parametrize("q,msg,expected", [
    ("202603", NO_DATA["error_msg"], True),           # 공표 전·표 바뀜 — 기다리면 나온다
    ("202403", NO_DATA["error_msg"], True),           # 표 첫 분기도 기다릴 수 있다
    ("202402", NO_DATA["error_msg"], False),          # 표 시작 전 — 원천에 없다
    ("202603", "CODE=ERROR-500 서버 오류", False),
    ("202603", "HTTP 503", False),
])
def test_is_waiting_no_data(q, msg, expected):
    assert target.is_waiting_no_data({"error_msg": msg}, q) is expected


def _saved(monkeypatch):
    rows = []
    monkeypatch.setattr(target, "upsert_batch", lambda _u, _h, _t, r, _res: rows.extend(r))
    return rows


@pytest.mark.parametrize("q,result,before,after", [
    ("202603", NO_DATA, 4, 4),                                         # ★ 공표 전 INFO-200 — 안 올린다
    ("202402", NO_DATA, 4, 5),                                         # 표 시작 전 INFO-200 — 올린다
    ("202603", dict(NO_DATA, error_msg="CODE=ERROR-500 서버 오류"), 4, 5),
    ("202603", DONE, 4, 4),
])
def test_save_progress_counts_only_real_failures(monkeypatch, q, result, before, after):
    rows = _saved(monkeypatch)
    target.save_progress("u", {}, "오피스", "vacancy", q, result, before)
    assert rows[0]["attempts"] == after and rows[0]["status"] == result["status"]


def test_asking_before_publication_many_times_never_locks(monkeypatch):
    """★ 공표 전에 열 번 물어도 --retry-failed 로 다시 받을 수 있다(옛 코드는 다섯 번에 잠겼다)."""
    ledger = {}
    monkeypatch.setattr(target, "upsert_batch", lambda _u, _h, _t, r, _res: ledger.update({0: r[0]}))
    attempts = 0
    for _ in range(10):
        target.save_progress("u", {}, "오피스", "vacancy", "202603", NO_DATA, attempts)
        attempts = ledger[0]["attempts"]
    assert attempts == 0 and target.can_retry(ledger[0])


@pytest.mark.parametrize("row,expected", [
    (_row("202603", attempts=4, msg="HTTP 503"), True),
    (_row("202603", attempts=5, msg="HTTP 503"), False),
    (_row("202603", attempts=9), True),               # ★ 옛 코드가 잠근 INFO-200 — 오류 글로 가려 푼다
    (_row("202402", attempts=5), False),              # 표 시작 전은 풀지 않는다
    (_row("202402", attempts=4), True),
])
def test_can_retry(row, expected):
    assert target.can_retry(row) is expected


def test_retry_failed_reopens_locked_info_200_but_not_other_locked_failures(monkeypatch):
    rows = [_row("202603", attempts=7), _row("202603", attempts=5, msg="HTTP 503", scope="오피스:yield"),
            _row("202602", attempts=1, msg="HTTP 503", scope="집합상가:vacancy")]
    monkeypatch.setattr(target, "rest_select", lambda *a, **kw: [dict(r) for r in rows])
    sent = _saved(monkeypatch)
    assert target.retry_failed("u", {}) == 2
    assert [(r["scope_key"], r["period_key"], r["status"]) for r in sent] == [
        ("오피스:vacancy", "202603", "pending"), ("집합상가:vacancy", "202602", "pending")]
    sent.clear()
    assert target.retry_failed("u", {}, bld_type="집합상가") == 1   # 건물유형으로 좁히기는 그대로


def test_nothing_pending_lines_all_collected():
    assert target.nothing_pending_lines([]) == ["처리할 pending이 없습니다 — 이미 다 걷었습니다."]
    lines = target.nothing_pending_lines([_row("202402", attempts=5)])
    assert lines[0].startswith("처리할 pending이 없습니다 — 이미 다 걷었습니다") and "1개 빼고" in lines[0]


def test_nothing_pending_lines_tells_about_failed_and_locked():
    rows = [_row("202603"), _row("202603", scope="오피스:yield"),
            _row("202603", attempts=5, msg="HTTP 503", scope="집합상가:yield")]
    out = "\n".join(target.nothing_pending_lines(rows))
    assert "이미 다 걷었습니다" not in out
    assert "failed 3개가 남아 있습니다" in out
    assert "2개(그중 INFO-200 자료 없음 2개) — 같은 명령에 --retry-failed" in out
    assert "1개 — 시도 5번을 다 써서 --retry-failed 로도 안 풀립니다: 집합상가:yield 202603" in out


def _run_main_nothing_pending(monkeypatch, failed):
    _stub_main_deps(monkeypatch, [], [])
    monkeypatch.setattr(target, "fetch_failed", lambda *a, **kw: [dict(r) for r in failed])
    monkeypatch.setattr(sys, "argv", ["prog", "--end-qid", "202603", "--quarters", "1"])
    return target.main()


def test_main_second_run_after_all_info_200_does_not_say_all_collected(monkeypatch, capsys):
    """★ 표 번호가 또 바뀐 날 — 첫 실행은 [확인], 둘째 실행은 「이미 다 걷었습니다」였다(검사 ①)."""
    failed = [_row("202603", scope="{}:{}".format(bt, m)) for bt in target.BLD_TYPES for m in target.METRICS]
    assert _run_main_nothing_pending(monkeypatch, failed) == 0
    out = capsys.readouterr().out
    assert "이미 다 걷었습니다" not in out
    assert "failed 24개가 남아 있습니다" in out and "--retry-failed" in out


def test_main_counts_only_failed_in_the_requested_quarters(monkeypatch, capsys):
    """요청한 분기 밖의 failed(예: 표 시작 전 68건)는 이 실행의 말에 섞지 않는다."""
    assert _run_main_nothing_pending(monkeypatch, [_row("202402", attempts=5, msg="HTTP 503")]) == 0
    assert capsys.readouterr().out.strip().endswith("처리할 pending이 없습니다 — 이미 다 걷었습니다.")


def test_main_nothing_pending_respects_bld_type_and_metric(monkeypatch, capsys):
    """--bld-type·--metric 으로 좁힌 실행의 말에 다른 종류·지표의 failed 를 섞지 않는다."""
    rows = [_row("202603", attempts=1, msg="HTTP 503"),
            _row("202603", attempts=1, msg="HTTP 503", scope="집합상가:yield")]
    _stub_main_deps(monkeypatch, [], [])
    monkeypatch.setattr(target, "rest_select", lambda *a, **kw: [dict(r) for r in rows])
    monkeypatch.setattr(sys, "argv", ["prog", "--bld-type", "오피스", "--metric", "vacancy",
                                      "--end-qid", "202603", "--quarters", "1"])
    assert target.main() == 0
    out = capsys.readouterr().out
    assert "failed 1개가 남아 있습니다" in out and "집합상가:yield" not in out


# ── 12. --retry-failed 는 요청한 분기만 · 2쪽째부터 온 INFO-200 은 시도로 센다 (그집얼마 세션 554) ──


def test_retry_failed_only_reopens_the_requested_quarters(monkeypatch):
    """범위 첫 분기·끝 분기는 되돌리고, 바로 앞·바로 뒤 분기의 failed 는 그대로 둔다."""
    rows = [_row(q, attempts=1, msg="HTTP 503") for q in ("202601", "202602", "202603", "202604")]
    monkeypatch.setattr(target, "rest_select", lambda *a, **kw: [dict(r) for r in rows])
    sent = _saved(monkeypatch)
    assert target.retry_failed("u", {}, quarters=set(target.quarter_range("202603", 2))) == 2
    assert [r["period_key"] for r in sent] == ["202602", "202603"]


def test_main_retry_failed_leaves_failed_outside_the_requested_quarters(monkeypatch):
    """★ 202603 한 분기만 요청 → 202602 의 failed 는 안 건드린다(옛 코드는 장부 전체를 되돌렸다)."""
    rows = [_row("202602", attempts=1, msg="HTTP 503"), _row("202603", attempts=1, msg="HTTP 503")]
    _stub_main_deps(monkeypatch, [], [])
    monkeypatch.setattr(target, "rest_select", lambda *a, **kw: [dict(r) for r in rows])
    sent = _saved(monkeypatch)
    monkeypatch.setattr(sys, "argv", ["prog", "--retry-failed", "--end-qid", "202603", "--quarters", "1"])
    assert target.main() == 0
    assert [(r["period_key"], r["status"]) for r in sent] == [("202603", "pending")]


@pytest.mark.parametrize("page,before,after", [(1, 4, 4), (2, 4, 5)])
def test_info_200_counts_as_attempt_only_from_the_second_page(monkeypatch, tmp_path, page, before, after):
    """★ 1쪽 INFO-200(공표 전·표 바뀜)은 기다린다 · 1쪽은 왔는데 2쪽째 INFO-200 은 진짜 실패라 세고 잠근다."""
    no_data = _FakeResponse(200, {"RESULT": {"CODE": "INFO-200", "MESSAGE": "해당하는 데이터가 없습니다."}})
    responses = [no_data] if page == 1 else [
        _FakeResponse(200, envelope([ROW_FLOOR_UTIL] * 1000, total_count=1500)), no_data]
    r = target.collect_one(_FakeSession(responses), "K", "집합상가", "floor_util", "202603", str(tmp_path))
    assert r["status"] == "failed" and r["calls"] == page
    assert target.is_waiting_no_data(r, "202603") is (page == 1)
    assert not os.path.exists(target.raw_path(str(tmp_path), "집합상가", "floor_util"))
    rows = _saved(monkeypatch)
    target.save_progress("u", {}, "집합상가", "floor_util", "202603", r, before)
    assert rows[0]["attempts"] == after
    assert target.can_retry(rows[0]) is (page == 1)     # 2쪽째는 다섯 번째에 잠긴다


# ── 13. 2쪽째 쿼터·키 오류는 실행을 멈춘다 · 빈 분기 집합은 0 (그집얼마 세션 559 · #419 검사 🟡1·🟡2) ──

# 두 오류의 진짜 문구는 아직 실측 못 해 토큰이 비어 있다 — 시험은 가짜 토큰을 끼워 그 길을 탄다.
_STOP_ERRORS = [
    ("QUOTA_EXCEEDED_TOKENS", target.QuotaExceededError),
    ("SERVICE_KEY_ERROR_TOKENS", target.ServiceKeyError),
]


def _first_page_then(tokens_attr, monkeypatch):
    """1쪽(1,000행 · 전체 1,500)은 정상 → 2쪽째에 그 오류 문구."""
    monkeypatch.setattr(target, tokens_attr, ("STOPSIGNALXYZ",))
    return [_FakeResponse(200, envelope([ROW_FLOOR_UTIL] * 1000, total_count=1500)),
            _FakeResponse(200, text="STOPSIGNALXYZ")]


@pytest.mark.parametrize("tokens_attr,exc", _STOP_ERRORS)
def test_collect_one_lets_second_page_stop_errors_through(monkeypatch, tmp_path, tokens_attr, exc):
    """★ 2쪽째의 쿼터 초과·키 오류를 「failed」로 삼키면 조합마다 같은 오류를 맞으며 하루 예산을 헛쓴다."""
    session = _FakeSession(_first_page_then(tokens_attr, monkeypatch))
    with pytest.raises(exc) as caught:
        target.collect_one(session, "K", "집합상가", "floor_util", "202603", str(tmp_path))
    assert len(session.calls) == 2
    assert caught.value.calls == 2, "멈추는 오류에 1쪽 몫까지 보낸 호출 수가 실려야 main 이 장부에 더한다"
    assert not os.path.exists(target.raw_path(str(tmp_path), "집합상가", "floor_util"))


@pytest.mark.parametrize("tokens_attr,exc", _STOP_ERRORS)
def test_main_stops_on_second_page_stop_error_without_marking_the_ledger(
        monkeypatch, tmp_path, capsys, tokens_attr, exc):
    """★ main 은 그 조합을 장부에 done·failed 로 적지 않고 멈추며, 호출 수에 1쪽 몫까지 센다."""
    flushed = []
    real_collect_one = target.collect_one
    _stub_main_deps(monkeypatch, [("집합상가", "floor_util", "202603", 0)], flushed)
    monkeypatch.setattr(target, "collect_one", real_collect_one)   # 진짜 수집 길(가짜는 R-ONE 응답만)
    saved = []
    monkeypatch.setattr(target, "save_progress", lambda *a, **kw: saved.append(a))
    session = _FakeSession(_first_page_then(tokens_attr, monkeypatch))
    monkeypatch.setattr(target.requests, "Session", lambda: session)
    monkeypatch.setattr(sys, "argv", ["prog", "--end-qid", "202603", "--quarters", "1",
                                      "--raw-dir", str(tmp_path)])
    assert target.main() == 0
    stop = {"QuotaExceededError": "포털 쿼터 초과", "ServiceKeyError": "서비스키 문제"}[exc.__name__]
    assert "수집 종료 — " + stop in capsys.readouterr().out
    assert saved == []
    assert len(session.calls) == 2
    assert flushed and flushed[-1] == 2, "2쪽째에서 멈춰도 1쪽 호출까지 장부(api_quota_log)에 남아야 한다"


def test_retry_failed_with_an_empty_quarter_set_reopens_nothing(monkeypatch):
    """빈 분기 집합은 「분기 제한 없음」(None)이 아니다 — 아무것도 되돌리지 않는다."""
    rows = [_row("202603", attempts=1, msg="HTTP 503")]
    monkeypatch.setattr(target, "rest_select", lambda *a, **kw: [dict(r) for r in rows])
    sent = _saved(monkeypatch)
    assert target.retry_failed("u", {}, quarters=set()) == 0
    assert sent == []


# ── 14. 장부(api_quota_log) 호출 수 = 실제로 보낸 요청 수 (그집얼마 세션 561 · #428 검사 🟡1·🟡5) ──


@pytest.mark.parametrize("tokens_attr,exc", _STOP_ERRORS)
def test_main_keeps_earlier_combos_calls_when_a_later_combo_stops(monkeypatch, tmp_path, tokens_attr, exc):
    """★ A done(2쪽) → B done(1쪽) → C 2쪽째 멈춤 = 실제 요청 5번 → 장부 마지막 값 5.

    멈출 때 C 몫을 「더하지」 않고 「덮어쓰면」 앞 조합 몫(3)이 사라져 2로 적힌다 — 한 조합만 도는 시험으로는 안 보인다.
    """
    flushed = []
    real_collect_one = target.collect_one
    pending = [("집합상가", m, "202603", 0) for m in ("floor_util", "region_rent", "vacancy")]
    _stub_main_deps(monkeypatch, pending, flushed)
    monkeypatch.setattr(target, "collect_one", real_collect_one)
    monkeypatch.setattr(target, tokens_attr, ("STOPSIGNALXYZ",))
    session = _FakeSession([
        _FakeResponse(200, envelope([ROW_FLOOR_UTIL] * 1000, total_count=1500)),   # A 1쪽
        _FakeResponse(200, envelope([ROW_FLOOR_UTIL] * 500, total_count=1500)),    # A 2쪽 → done
        _FakeResponse(200, envelope([ROW_REGION_RENT])),                           # B 1쪽 → done
        _FakeResponse(200, envelope([ROW_FLOOR_UTIL] * 1000, total_count=1500)),   # C 1쪽
        _FakeResponse(200, text="STOPSIGNALXYZ"),                                  # C 2쪽째 멈춤
    ])
    monkeypatch.setattr(target.requests, "Session", lambda: session)
    monkeypatch.setattr(sys, "argv", ["prog", "--end-qid", "202603", "--quarters", "1",
                                      "--raw-dir", str(tmp_path)])
    assert target.main() == 0
    assert len(session.calls) == 5
    assert flushed and flushed[-1] == 5, "멈춘 조합 몫을 앞 조합 몫에 더해야 한다(덮어쓰면 2)"


def _stub_sleep(_s):
    return None


@pytest.mark.parametrize("name,responses,status,calls", [
    ("네트워크 오류 3회 소진", [requests.RequestException("boom")] * 3, "failed", 3),
    ("5xx 2번 뒤 성공", [_FakeResponse(503, None, text="bad"), _FakeResponse(502, None, text="bad"),
                       _FakeResponse(200, envelope([ROW_FLOOR_UTIL]))], "done", 3),
    ("1쪽 정상", [_FakeResponse(200, envelope([ROW_FLOOR_UTIL]))], "done", 1),
])
def test_collect_one_counts_every_request_including_retries(tmp_path, name, responses, status, calls):
    """★ 재시도도 포털 한도를 먹는다 — 쪽 수가 아니라 실제로 보낸 요청 수를 센다(옛 판은 앞 둘을 1로 적었다)."""
    session = _FakeSession(responses)
    r = target.collect_one(session, "K", "집합상가", "floor_util", "202603", str(tmp_path), sleep=_stub_sleep)
    assert r["status"] == status, name
    assert len(session.calls) == calls, name
    assert r["calls"] == calls, name


def test_fetch_page_counts_each_attempt_only_when_given_a_counter():
    """counter 를 넘기면 시도마다 1 · 안 넘기면(기본값) 지금처럼 동작만 한다."""
    counter = [0]
    s = _FakeSession([_FakeResponse(503, None, text="bad"), _FakeResponse(200, envelope([ROW_FLOOR_UTIL]))])
    target.fetch_page(s, "K", "T1", "202603", 1, sleep=_stub_sleep, call_counter=counter)
    assert counter == [2]
    s2 = _FakeSession([_FakeResponse(200, envelope([ROW_FLOOR_UTIL]))])
    assert target.extract_rows(target.fetch_page(s2, "K", "T1", "202603", 1)) == [ROW_FLOOR_UTIL]
