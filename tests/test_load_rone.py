# -*- coding: utf-8 -*-
"""
scripts/collectors/load_rone.py 단위 테스트

라이브 Supabase 없이 검증한다:
  1. build_name_lookup            — {GRP_FULLNM: GRP_ID} 조회표 + 이름 충돌 감지
  2. api_quarter_to_db_quarter    — '202602' -> '2026Q2', 이상 형식은 None
  3. build_floor_util_ratio       — null 키 생략 / '임대료' 행 배제
  4. resolve_region_code          — 이름 매칭·미매칭
  5. build_metric_by_region       — yield는 '투자수익률'만 채택
  6. merge_metrics                — 부분 병합(일부 지표 없어도 나머지는 채워짐)
  7. assert_unique                — rent_stat 복합 PK 중복 방지
  8. parse_args

conftest.py를 새로 만들지 않기 위해 sys.path 조작은 이 파일 안에서만 한다.
"""

import os
import sys

import pytest

_COLLECTORS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "scripts", "collectors",
)
_SCRIPTS_DIR = os.path.dirname(_COLLECTORS_DIR)
for _p in (_SCRIPTS_DIR, _COLLECTORS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import load_rone as target  # noqa: E402


# ── 픽스처 ────────────────────────────────────────────────────────────────────

FU_GANGNAM_1F = {"GRP_ID": "1168000000", "GRP_NM": "강남", "GRP_FULLNM": "서울>강남",
                 "CLS_NM": "1층", "ITM_NM": "효용비율", "DTA_VAL": "100.0"}
FU_GANGNAM_B1 = {"GRP_ID": "1168000000", "GRP_NM": "강남", "GRP_FULLNM": "서울>강남",
                 "CLS_NM": "지하1층", "ITM_NM": "효용비율", "DTA_VAL": "40.9"}
FU_GANGNAM_RENT_1F = {"GRP_ID": "1168000000", "GRP_NM": "강남", "GRP_FULLNM": "서울>강남",
                      "CLS_NM": "1층", "ITM_NM": "임대료", "DTA_VAL": "54.11"}
FU_GANGNAM_NULLVAL = {"GRP_ID": "1168000000", "GRP_NM": "강남", "GRP_FULLNM": "서울>강남",
                      "CLS_NM": "3층", "ITM_NM": "효용비율", "DTA_VAL": None}

FU_TEHERAN_1F = {"GRP_ID": "1168000001", "GRP_NM": "테헤란로", "GRP_FULLNM": "서울>강남>테헤란로",
                 "CLS_NM": "1층", "ITM_NM": "효용비율", "DTA_VAL": "74.6"}

REGION_RENT_GANGNAM = {"CLS_NM": "강남", "CLS_FULLNM": "서울>강남", "ITM_NM": "임대료", "DTA_VAL": "54.11"}
VACANCY_GANGNAM = {"CLS_NM": "강남", "CLS_FULLNM": "서울>강남", "ITM_NM": "공실률", "DTA_VAL": "3.2"}
YIELD_GANGNAM_OK = {"CLS_NM": "강남", "CLS_FULLNM": "서울>강남", "ITM_NM": "투자수익률", "DTA_VAL": "4.5"}
YIELD_GANGNAM_OTHER = {"CLS_NM": "강남", "CLS_FULLNM": "서울>강남", "ITM_NM": "소득수익률", "DTA_VAL": "99.9"}
REGION_RENT_UNKNOWN = {"CLS_NM": "존재하지않는상권", "CLS_FULLNM": "서울>존재하지않는상권",
                       "ITM_NM": "임대료", "DTA_VAL": "10.0"}


# ── 1. build_name_lookup ─────────────────────────────────────────────────────


def test_build_name_lookup_maps_name_to_id():
    lookup, conflicts = target.build_name_lookup([FU_GANGNAM_1F, FU_TEHERAN_1F])
    assert lookup == {"서울>강남": "1168000000", "서울>강남>테헤란로": "1168000001"}
    assert not conflicts


def test_build_name_lookup_drops_a_full_name_that_has_two_ids():
    """전체 이름까지 같은데 GRP_ID가 다르면 어느 쪽에도 값을 안 붙인다(먼저 온 쪽을 고르지 않는다)."""
    conflicting = dict(FU_GANGNAM_1F, GRP_ID="9999999999")
    lookup, conflicts = target.build_name_lookup([FU_GANGNAM_1F, conflicting, FU_TEHERAN_1F])
    assert lookup == {"서울>강남>테헤란로": "1168000001"}
    assert conflicts == {"서울>강남": 2}


def test_build_name_lookup_skips_blank_name_or_id():
    rows = [dict(FU_GANGNAM_1F, GRP_FULLNM=""), dict(FU_GANGNAM_1F, GRP_ID=None)]
    lookup, _ = target.build_name_lookup(rows)
    assert lookup == {}


# ── 2. api_quarter_to_db_quarter ─────────────────────────────────────────────


@pytest.mark.parametrize("api_qid,expected", [
    ("202602", "2026Q2"), ("202403", "2024Q3"), ("202601", "2026Q1"), ("202604", "2026Q4"),
])
def test_api_quarter_to_db_quarter_normal(api_qid, expected):
    assert target.api_quarter_to_db_quarter(api_qid) == expected


@pytest.mark.parametrize("bad", ["2026", "2026-02", "202600", "202605", "abcdef", None, ""])
def test_api_quarter_to_db_quarter_bad_format_is_none(bad):
    assert target.api_quarter_to_db_quarter(bad) is None


# ── 3. build_floor_util_ratio ────────────────────────────────────────────────


def test_build_floor_util_ratio_maps_buckets():
    out = target.build_floor_util_ratio([FU_GANGNAM_1F, FU_GANGNAM_B1])
    assert out == {"1": 100.0, "-1": 40.9}


def test_build_floor_util_ratio_excludes_rent_rows():
    """ITM_NM='임대료' 행은 버린다 — floor_util_ratio 컬럼은 비율 전용이다."""
    out = target.build_floor_util_ratio([FU_GANGNAM_1F, FU_GANGNAM_RENT_1F])
    assert out == {"1": 100.0}


def test_build_floor_util_ratio_omits_null_value_key():
    """DTA_VAL이 null이면 그 층 키 자체를 만들지 않는다(0도 None 키도 아니고 부재)."""
    out = target.build_floor_util_ratio([FU_GANGNAM_1F, FU_GANGNAM_NULLVAL])
    assert out == {"1": 100.0}
    assert "3" not in out


def test_build_floor_util_ratio_empty_when_no_matching_rows():
    assert target.build_floor_util_ratio([]) == {}


# ── 4. resolve_region_code / build_floor_util_by_region ─────────────────────


def test_resolve_region_code_matches_by_name():
    lookup, _ = target.build_name_lookup([FU_GANGNAM_1F])
    assert target.resolve_region_code("서울>강남", lookup) == "1168000000"


def test_resolve_region_code_unmatched_is_none():
    lookup, _ = target.build_name_lookup([FU_GANGNAM_1F])
    assert target.resolve_region_code("존재하지않는상권", lookup) is None


def test_build_floor_util_by_region_groups_by_grp_id():
    out = target.build_floor_util_by_region([FU_GANGNAM_1F, FU_GANGNAM_B1, FU_TEHERAN_1F])
    assert set(out.keys()) == {"1168000000", "1168000001"}
    assert out["1168000000"]["region_nm"] == "서울>강남"
    assert out["1168000000"]["floor_util_ratio"] == {"1": 100.0, "-1": 40.9}
    assert out["1168000001"]["floor_util_ratio"] == {"1": 74.6}


# ── 5. build_metric_by_region — yield는 '투자수익률'만 채택 ─────────────────


def test_build_metric_by_region_resolves_named_regions():
    lookup, _ = target.build_name_lookup([FU_GANGNAM_1F])
    by_region, unmatched = target.build_metric_by_region([REGION_RENT_GANGNAM], lookup)
    assert by_region == {"1168000000": 54.11}
    assert not unmatched


def test_build_metric_by_region_counts_unmatched_names():
    lookup, _ = target.build_name_lookup([FU_GANGNAM_1F])
    by_region, unmatched = target.build_metric_by_region([REGION_RENT_UNKNOWN], lookup)
    assert by_region == {}
    assert unmatched["서울>존재하지않는상권"] == 1


def test_build_metric_by_region_yield_accepts_only_investment_return_item():
    """yield 표에 다른 지표(소득수익률 등)가 섞여도 '투자수익률'만 채택한다."""
    lookup, _ = target.build_name_lookup([FU_GANGNAM_1F])
    by_region, _ = target.build_metric_by_region(
        [YIELD_GANGNAM_OK, YIELD_GANGNAM_OTHER], lookup, item_name=target.YIELD_ITEM_NAME)
    assert by_region == {"1168000000": 4.5}


def test_extract_metric_value_filters_by_item_name():
    assert target.extract_metric_value(YIELD_GANGNAM_OK, item_name="투자수익률") == 4.5
    assert target.extract_metric_value(YIELD_GANGNAM_OTHER, item_name="투자수익률") is None
    assert target.extract_metric_value(REGION_RENT_GANGNAM) == 54.11  # 필터 없으면 그대로


# ── 6. merge_metrics — 부분 병합 ─────────────────────────────────────────────


def test_merge_metrics_combines_all_metrics_for_a_region():
    per_metric = {
        "floor_util": {"1168000000": {"region_nm": "서울>강남", "floor_util_ratio": {"1": 100.0}}},
        "region_rent": {"1168000000": 54.11},
        "vacancy": {"1168000000": 3.2},
        "rent_price_index": {"1168000000": 101.5},
        "yield": {"1168000000": 4.5},
        "conversion": {"1168000000": 5.1},
    }
    records = target.merge_metrics("202602", "집합상가", per_metric)
    assert len(records) == 1
    r = records[0]
    assert r["quarter"] == "2026Q2" and r["region_code"] == "1168000000"
    assert r["bld_type"] == "집합상가" and r["region_nm"] == "서울>강남"
    assert r["rent_per_m2"] == 54.11 and r["vacancy_rate"] == 3.2
    assert r["rent_price_index"] == 101.5 and r["yield_rate"] == 4.5
    assert r["conversion_rate"] == 5.1
    assert r["floor_util_ratio"] == {"1": 100.0}


def test_merge_metrics_allows_partial_data_missing_metric_becomes_null():
    """일부 지표가 없어도(quiet-zero·미매칭) 그 컬럼만 NULL, 나머지는 채워진다."""
    per_metric = {
        "floor_util": {"1168000000": {"region_nm": "서울>강남", "floor_util_ratio": {"1": 100.0}}},
        "region_rent": {"1168000000": 54.11},
        "vacancy": {},          # 이번 분기는 공실률 quiet-zero
        "rent_price_index": {},
        "yield": {},
        "conversion": {},
    }
    records = target.merge_metrics("202602", "집합상가", per_metric)
    r = records[0]
    assert r["rent_per_m2"] == 54.11
    assert r["vacancy_rate"] is None
    assert r["rent_price_index"] is None
    assert r["yield_rate"] is None
    assert r["conversion_rate"] is None


def test_merge_metrics_includes_region_only_present_in_non_floor_metric():
    """floor_util에 없는 지역이 다른 지표에만 있어도 행을 만든다(region_nm만 None)."""
    per_metric = {
        "floor_util": {},
        "region_rent": {"9999999999": 10.0},
        "vacancy": {}, "rent_price_index": {}, "yield": {}, "conversion": {},
    }
    records = target.merge_metrics("202602", "집합상가", per_metric)
    assert len(records) == 1
    assert records[0]["region_code"] == "9999999999"
    assert records[0]["region_nm"] is None
    assert records[0]["floor_util_ratio"] is None


def test_merge_metrics_bad_quarter_format_returns_empty():
    records = target.merge_metrics("2026Q2", "집합상가", {"floor_util": {"X": {}}})
    assert records == []


def test_merge_metrics_empty_floor_util_ratio_becomes_null_not_empty_dict():
    per_metric = {
        "floor_util": {"1168000000": {"region_nm": "서울>강남", "floor_util_ratio": {}}},
        "region_rent": {}, "vacancy": {}, "rent_price_index": {}, "yield": {}, "conversion": {},
    }
    records = target.merge_metrics("202602", "집합상가", per_metric)
    assert records[0]["floor_util_ratio"] is None


# ── 7. assert_unique ─────────────────────────────────────────────────────────


def test_assert_unique_passes_when_all_distinct():
    records = [
        {"quarter": "2026Q2", "region_code": "A", "bld_type": "집합상가"},
        {"quarter": "2026Q2", "region_code": "B", "bld_type": "집합상가"},
        {"quarter": "2026Q2", "region_code": "A", "bld_type": "오피스"},
    ]
    assert target.assert_unique(records) == 3


def test_assert_unique_raises_on_pk_collision():
    records = [
        {"quarter": "2026Q2", "region_code": "A", "bld_type": "집합상가"},
        {"quarter": "2026Q2", "region_code": "A", "bld_type": "집합상가"},
    ]
    with pytest.raises(RuntimeError, match="중복"):
        target.assert_unique(records)


# ── 8. latest_batch / read_jsonl / raw_path ─────────────────────────────────


def test_raw_path_matches_collect_rone_layout(tmp_path):
    p = target.raw_path(str(tmp_path), "집합상가", "floor_util")
    assert p.endswith(os.path.join("jiphap", "floor_util.jsonl"))


def test_latest_batch_keeps_newest_per_combo():
    rows = [
        {"bld_type": "집합상가", "metric": "floor_util", "quarter_id": "202602",
         "fetched_at": "2026-08-01T00:00:00", "row": {"DTA_VAL": "old"}},
        {"bld_type": "집합상가", "metric": "floor_util", "quarter_id": "202602",
         "fetched_at": "2026-08-08T00:00:00", "row": {"DTA_VAL": "new"}},
    ]
    out = target.latest_batch(rows)
    assert len(out) == 1 and out[0]["row"]["DTA_VAL"] == "new"


def test_read_jsonl_missing_file_returns_empty(tmp_path):
    rows, broken = target.read_jsonl(str(tmp_path / "없음.jsonl"))
    assert rows == [] and broken == 0


def test_read_jsonl_skips_broken_lines(tmp_path):
    path = tmp_path / "x.jsonl"
    path.write_text('{"a":1}\n이건 json이 아님\n{"b":2}\n', encoding="utf-8")
    rows, broken = target.read_jsonl(str(path))
    assert len(rows) == 2 and broken == 1


# ── 9. parse_args ─────────────────────────────────────────────────────────────


def test_parse_args_defaults():
    o = target.parse_args([])
    assert o["bld_type"] is None and o["dry_run"] is False
    assert o["raw_dir"].endswith(os.path.join("data", "raw", "rone"))


def test_parse_args_overrides():
    o = target.parse_args(["--bld-type", "오피스", "--dry-run"])
    assert o["bld_type"] == "오피스" and o["dry_run"] is True


def test_parse_args_rejects_unknown_bld_type():
    with pytest.raises(ValueError, match="--bld-type"):
        target.parse_args(["--bld-type", "아파트"])


def test_parse_args_rejects_unknown_flag():
    with pytest.raises(ValueError, match="알 수 없는 인자"):
        target.parse_args(["--help"])


def test_parse_args_missing_value():
    with pytest.raises(ValueError, match="뒤에 값이 필요"):
        target.parse_args(["--bld-type"])


# ── 10. 층별 임대료·소득수익률 (결정 0031) ──────────────────────────────────────
#
# floor_util 원본의 '임대료' 줄을 floor_rent 로, yield 원본의 '소득수익률' 줄을
# income_yield_rate 로 담는다. ⛔ 효용비율(floor_util_ratio)은 글자 그대로 불변이어야 한다.


def _fu(cls_nm, itm_nm, val, gid="1168000001", nm="테헤란로", full="서울>강남>테헤란로"):
    return {"GRP_ID": gid, "GRP_NM": nm, "GRP_FULLNM": full,
            "CLS_NM": cls_nm, "ITM_NM": itm_nm, "DTA_VAL": val}


def test_build_floor_rent_takes_rent_rows_only_and_rounds_to_two_places():
    rows = [
        _fu("지하1층", "임대료", 16.9512),
        _fu("1층", "임대료", 74.596956),
        _fu("6층이상", "임대료", "22.7"),
        _fu("1층", "효용비율", 100.0),        # 효용비율 줄은 floor_rent 에 안 들어온다
    ]
    out = target.build_floor_rent(rows)
    assert out == {"-1": 16.95, "1": 74.6, "6+": 22.7}


@pytest.mark.parametrize("bad", [0, 0.0, "0", -3.2, "-0.01", None, "", "  ", "abc", "nan", "inf"])
def test_build_floor_rent_makes_no_key_for_zero_negative_blank_or_non_number(bad):
    """0 은 임대료가 아니라 '조사값 없음'이다 — 열쇠 자체를 만들지 않는다(소규모 지하1층 66행)."""
    out = target.build_floor_rent([_fu("1층", "임대료", 52.46), _fu("지하1층", "임대료", bad)])
    assert out == {"1": 52.46}
    assert "-1" not in out


def test_build_floor_rent_empty_when_every_value_is_missing():
    assert target.build_floor_rent([_fu("지하1층", "임대료", 0), _fu("1층", "임대료", None)]) == {}


def test_build_floor_rent_keeps_the_two_office_buckets():
    rows = [_fu("5층", "임대료", 26.51), _fu("6-10층", "임대료", 26.73), _fu("11층이상", "임대료", 28.62)]
    assert target.build_floor_rent(rows) == {"5": 26.51, "6-10": 26.73, "11+": 28.62}


def test_floor_rent_bucket_key_unknown_is_none():
    assert target.floor_rent_bucket_key("지하2층") is None
    assert target.floor_rent_bucket_key("옥탑") is None
    assert target.floor_rent_bucket_key(None) is None


def test_the_ratio_bucket_map_was_not_widened():
    """⛔ 오피스 두 구간은 임대료 쪽에만 있다 — 효용비율 대응표가 넓어지면 floor_util_ratio 가 바뀐다."""
    from collect_rone import floor_bucket_key
    assert floor_bucket_key("6-10층") is None
    assert floor_bucket_key("11층이상") is None
    rows = [_fu("1층", "효용비율", 100.0), _fu("6-10층", "효용비율", 68.5), _fu("11층이상", "효용비율", 73.4)]
    assert target.build_floor_util_ratio(rows) == {"1": 100.0}


def test_build_floor_util_by_region_carries_rent_without_touching_the_ratio():
    rows = [_fu("1층", "효용비율", 100.0), _fu("2층", "효용비율", 43.5),
            _fu("1층", "임대료", 74.6), _fu("2층", "임대료", 32.48)]
    out = target.build_floor_util_by_region(rows)["1168000001"]
    assert out["floor_util_ratio"] == {"1": 100.0, "2": 43.5}
    assert out["floor_rent"] == {"1": 74.6, "2": 32.48}
    # 임대료 줄이 없을 때와 효용비율 결과가 같다(글자 그대로 불변).
    ratio_only = target.build_floor_util_by_region(rows[:2])["1168000001"]["floor_util_ratio"]
    assert out["floor_util_ratio"] == ratio_only


def test_income_and_investment_yield_go_to_different_columns():
    lookup, _ = target.build_name_lookup([FU_GANGNAM_1F])
    rows = [YIELD_GANGNAM_OK, YIELD_GANGNAM_OTHER]
    invest, _ = target.build_metric_by_region(rows, lookup, item_name=target.YIELD_ITEM_NAME)
    income, _ = target.build_metric_by_region(rows, lookup, item_name=target.INCOME_YIELD_ITEM_NAME)
    assert invest == {"1168000000": 4.5}
    assert income == {"1168000000": 99.9}

    per_metric = {
        "floor_util": {"1168000000": {"region_nm": "서울>강남", "floor_util_ratio": {"1": 100.0},
                                      "floor_rent": {"1": 54.11}}},
        "region_rent": {}, "vacancy": {}, "rent_price_index": {}, "conversion": {},
        "yield": invest,
        target.INCOME_YIELD_METRIC: income,
    }
    r = target.merge_metrics("202602", "집합상가", per_metric)[0]
    assert r["yield_rate"] == 4.5
    assert r["income_yield_rate"] == 99.9
    assert r["floor_rent"] == {"1": 54.11}


def test_merge_metrics_every_record_has_the_same_keys():
    """묶음 upsert 는 줄마다 칸이 다르면 실패한다 — 값이 없어도 열쇠는 있어야 한다(None)."""
    per_metric = {
        "floor_util": {
            "A": {"region_nm": "a", "floor_util_ratio": {"1": 100.0}, "floor_rent": {"1": 50.0}},
            "B": {"region_nm": "b", "floor_util_ratio": {}, "floor_rent": {}},
        },
        "region_rent": {"C": 10.0},       # floor_util 에 없는 지역
        "vacancy": {}, "rent_price_index": {}, "yield": {}, "conversion": {},
        target.INCOME_YIELD_METRIC: {"A": 0.9, "D": 0.4},   # 소득수익률에만 있는 지역도 행을 만든다
    }
    records = target.merge_metrics("202602", "집합상가", per_metric)
    assert [r["region_code"] for r in records] == ["A", "B", "C", "D"]
    assert len({tuple(sorted(r)) for r in records}) == 1
    assert {"floor_rent", "income_yield_rate"} <= set(records[0])
    by = {r["region_code"]: r for r in records}
    assert by["B"]["floor_rent"] is None, "빈 사전은 None — 빈 jsonb 를 싣지 않는다"
    assert by["C"]["floor_rent"] is None and by["C"]["income_yield_rate"] is None
    assert by["D"]["income_yield_rate"] == 0.4


def test_merge_metrics_without_income_slice_still_has_the_column():
    """옛 호출(소득수익률 조각 없음)도 깨지지 않고 칸은 None 으로 선다."""
    per_metric = {
        "floor_util": {"A": {"region_nm": "a", "floor_util_ratio": {"1": 100.0}}},
        "region_rent": {}, "vacancy": {}, "rent_price_index": {}, "yield": {}, "conversion": {},
    }
    r = target.merge_metrics("202602", "집합상가", per_metric)[0]
    assert r["floor_rent"] is None and r["income_yield_rate"] is None


def test_fill_counts():
    records = [
        {"floor_rent": {"1": 1.0}, "income_yield_rate": 0.5},
        {"floor_rent": None, "income_yield_rate": None},
        {"floor_rent": None, "income_yield_rate": 0.0},     # 0.0 도 '채움'이다(값이 있다)
    ]
    assert target.fill_counts(records) == (1, 2)


# ── 11. main — 새 칸이 비면 종료코드 1 ─────────────────────────────────────────


def _write_raw(raw_dir, bld_type, metric, rows, quarter="202602"):
    import json
    path = target.raw_path(str(raw_dir), bld_type, metric)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fp:
        for row in rows:
            fp.write(json.dumps({"bld_type": bld_type, "metric": metric, "quarter_id": quarter,
                                 "fetched_at": "2026-08-09T00:00:00", "row": row},
                                ensure_ascii=False) + "\n")


def _complete_missing_metrics(raw_dir):
    """가짜 원본이 안 쓴 지표 파일에 같은 분기 값 한 줄씩 채운다 — main() 의 「여섯 지표」 관문을 넘기려고.

    채우는 줄은 짝이 없는 이름(층 표에 없음)이라 레코드 값을 바꾸지 않는다. 층 표는 채우지 않는다.
    """
    import json
    for bld_type in target.BLD_TYPES:
        have = {m: {r.get("quarter_id") for r in target.read_jsonl(target.raw_path(str(raw_dir), bld_type, m))[0]}
                for m in target.METRICS}
        quarters = set().union(*have.values())
        for metric in target.METRICS:
            if metric == "floor_util":
                continue
            path = target.raw_path(str(raw_dir), bld_type, metric)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "a", encoding="utf-8") as fp:
                for q in sorted(quarters - have[metric]):
                    fp.write(json.dumps({"bld_type": bld_type, "metric": metric, "quarter_id": q,
                                         "fetched_at": "x", "row": {"CLS_FULLNM": "채움>짝없음",
                                                                    "ITM_NM": "x", "DTA_VAL": 1.0}},
                                        ensure_ascii=False) + "\n")


def _run_main(monkeypatch, raw_dir):
    _complete_missing_metrics(raw_dir)
    monkeypatch.setattr(sys, "argv", ["load_rone.py", "--dry-run", "--bld-type", "집합상가",
                                      "--raw-dir", str(raw_dir)])
    return target.main()


def _seed(raw_dir, rent_item="임대료", income_item="소득수익률"):
    _write_raw(raw_dir, "집합상가", "floor_util",
               [_fu("1층", "효용비율", 100.0), _fu("1층", rent_item, 74.6)])
    _write_raw(raw_dir, "집합상가", "yield",
               [{"CLS_FULLNM": "서울>강남>테헤란로", "ITM_NM": "투자수익률", "DTA_VAL": 1.9},
                {"CLS_FULLNM": "서울>강남>테헤란로", "ITM_NM": income_item, "DTA_VAL": 0.9}])


def test_main_returns_0_when_both_new_columns_are_filled(monkeypatch, tmp_path, capsys):
    """양성 대조 — 아래 두 시험의 1 이 '무조건 1'이 아님을 보인다."""
    _seed(tmp_path)
    assert _run_main(monkeypatch, tmp_path) == 0
    assert "층별 임대료 채움 1행 · 소득수익률 채움 1행" in capsys.readouterr().out


def test_main_returns_1_when_floor_rent_is_empty(monkeypatch, tmp_path):
    """항목 이름 철자가 틀리면 그 칸이 통째로 빈다 — 미리보기에서도 멈춰야 한다."""
    _seed(tmp_path, rent_item="임대료(오타)")
    assert _run_main(monkeypatch, tmp_path) == 1


def test_main_returns_1_when_income_yield_is_empty(monkeypatch, tmp_path):
    _seed(tmp_path, income_item="소득 수익률")
    assert _run_main(monkeypatch, tmp_path) == 1


@pytest.mark.parametrize("val,expected", [
    (0.004, {}),             # 반올림하면 0.0 — 0 은 "조사값 없음"이라 열쇠가 없다
    ("0.0049", {}),
    (0.005, {"1": 0.01}),    # 반올림하면 0.01 — 값이 있다
    (0.006, {"1": 0.01}),
])
def test_build_floor_rent_filters_after_rounding(val, expected):
    assert target.build_floor_rent([_fu("1층", "임대료", val)]) == expected


def test_unknown_rent_buckets_are_counted_and_left_out(tmp_path, capsys):
    """모르는 층 구간의 '임대료' 줄은 열쇠에서 빠지고, 그 수가 보고에 [주의] 로 찍힌다."""
    rows = [_fu("1층", "임대료", 74.6), _fu("지하2층", "임대료", 10.0), _fu("옥탑", "임대료", 9.0),
            _fu("지하2층", "효용비율", 13.4)]          # 효용비율 줄은 세지 않는다
    assert target.count_unknown_rent_buckets(rows) == {"지하2층": 1, "옥탑": 1}
    assert target.build_floor_rent(rows) == {"1": 74.6}

    _write_raw(tmp_path, "집합상가", "floor_util", rows + [_fu("1층", "효용비율", 100.0)])
    _write_raw(tmp_path, "집합상가", "yield",
               [{"CLS_FULLNM": "서울>강남>테헤란로", "ITM_NM": "소득수익률", "DTA_VAL": 0.9}])
    records, stats, _ = target.process_bld_type(str(tmp_path), "집합상가")
    assert sum(stats["floor_rent_unknown_bucket"].values()) == 2
    assert records[0]["floor_rent"] == {"1": 74.6}
    target.print_report([("집합상가", stats)], 0, len(records))
    out = capsys.readouterr().out
    assert "층별 임대료 모르는 층 구간 2줄" in out
    assert "[주의]" in out


def test_report_has_no_warning_when_every_bucket_is_known(tmp_path, capsys):
    _seed(tmp_path)
    records, stats, _ = target.process_bld_type(str(tmp_path), "집합상가")
    target.print_report([("집합상가", stats)], 0, len(records))
    out = capsys.readouterr().out
    assert "층별 임대료 모르는 층 구간 0줄" in out
    assert "[주의]" not in out


# ── 12. 채움 0 검사는 (종류, 최신 분기)마다 ───────────────────────────────────


def _write_quarters(raw_dir, bld_type, rent_items, income_items):
    """분기마다 '임대료'·'소득수익률' 항목 이름을 따로 정한 가짜 원본(분기 = 사전 열쇠 순서)."""
    import json
    lines = {"floor_util": [], "yield": []}
    for quarter, rent_item in rent_items.items():
        for row in (_fu("1층", "효용비율", 100.0), _fu("1층", rent_item, 74.6)):
            lines["floor_util"].append({"bld_type": bld_type, "metric": "floor_util",
                                        "quarter_id": quarter, "fetched_at": "x", "row": row})
    for quarter, income_item in income_items.items():
        for row in ({"CLS_FULLNM": "서울>강남>테헤란로", "ITM_NM": "투자수익률", "DTA_VAL": 1.9},
                    {"CLS_FULLNM": "서울>강남>테헤란로", "ITM_NM": income_item, "DTA_VAL": 0.9}):
            lines["yield"].append({"bld_type": bld_type, "metric": "yield",
                                   "quarter_id": quarter, "fetched_at": "x", "row": row})
    for metric, rows in lines.items():
        path = target.raw_path(str(raw_dir), bld_type, metric)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fp:
            for r in rows:
                fp.write(json.dumps(r, ensure_ascii=False) + "\n")


def _run_all_types(monkeypatch, raw_dir, complete=True):
    if complete:
        _complete_missing_metrics(raw_dir)
    monkeypatch.setattr(sys, "argv", ["load_rone.py", "--dry-run", "--raw-dir", str(raw_dir)])
    return target.main()


OK_Q = {"202601": "임대료", "202602": "임대료"}
OK_I = {"202601": "소득수익률", "202602": "소득수익률"}


def test_latest_quarter_fill_reads_only_the_newest_quarter():
    records = [
        {"quarter": "2026Q1", "floor_rent": {"1": 1.0}, "income_yield_rate": 0.5},
        {"quarter": "2026Q2", "floor_rent": None, "income_yield_rate": 0.4},
    ]
    assert target.latest_quarter_fill(records) == ("2026Q2", 0, 1)
    assert target.latest_quarter_fill([]) == (None, 0, 0)


def test_main_0_when_every_latest_quarter_is_filled(monkeypatch, tmp_path):
    """양성 대조 — 아래 1 들이 '무조건 1'이 아님을 보인다(옛 분기만 이름이 바뀐 경우도 0)."""
    _write_quarters(tmp_path, "집합상가", OK_Q, OK_I)
    _write_quarters(tmp_path, "오피스", {"202601": "임대료(옛 이름)", "202602": "임대료"}, OK_I)
    assert _run_all_types(monkeypatch, tmp_path) == 0


def test_main_1_when_only_the_latest_quarter_lost_its_rent_item(monkeypatch, tmp_path, capsys):
    """옛 분기 값이 합계를 채워도, 화면이 읽는 최신 분기가 비면 멈춘다."""
    _write_quarters(tmp_path, "집합상가", {"202601": "임대료", "202602": "층별임대료"}, OK_I)
    assert _run_all_types(monkeypatch, tmp_path) == 1
    assert "[에러] 집합상가 2026Q2" in capsys.readouterr().out


def test_main_1_when_only_the_latest_quarter_lost_its_income_item(monkeypatch, tmp_path):
    _write_quarters(tmp_path, "집합상가", OK_Q, {"202601": "소득수익률", "202602": "소득 수익률"})
    assert _run_all_types(monkeypatch, tmp_path) == 1


def test_main_1_when_one_type_of_two_is_empty(monkeypatch, tmp_path, capsys):
    """종류 하나만 비어도 멈춘다 — 다른 종류의 값이 합계를 채워 주지 않는다."""
    _write_quarters(tmp_path, "집합상가", OK_Q, OK_I)
    _write_quarters(tmp_path, "오피스", {"202601": "임대료", "202602": "임대료(오타)"}, OK_I)
    assert _run_all_types(monkeypatch, tmp_path) == 1
    out = capsys.readouterr().out
    assert "[에러] 오피스 2026Q2" in out
    assert "[에러] 집합상가" not in out


def test_process_bld_type_puts_each_yield_in_its_own_column(tmp_path):
    """원본 → 레코드 끝까지: 투자수익률은 yield_rate, 소득수익률은 income_yield_rate(서로 바뀌지 않는다)."""
    _seed(tmp_path)
    records, stats, _ = target.process_bld_type(str(tmp_path), "집합상가")
    assert len(records) == 1
    r = records[0]
    assert r["yield_rate"] == 1.9
    assert r["income_yield_rate"] == 0.9
    assert r["floor_rent"] == {"1": 74.6}
    assert r["floor_util_ratio"] == {"1": 100.0}
    assert (stats["floor_rent_filled"], stats["income_yield_filled"]) == (1, 1)


# ── 13. 2026년 3분기 새 표 — 겹치는 잎 이름 · 짝 표에서 끊긴 이름 ─────────────────


def _raw(raw_dir, bld_type, metric, rows_by_quarter):
    """{분기: [row…]} 를 원본 파일 하나로 쓴다."""
    import json
    path = target.raw_path(str(raw_dir), bld_type, metric)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fp:
        for quarter, rows in rows_by_quarter.items():
            for row in rows:
                fp.write(json.dumps({"bld_type": bld_type, "metric": metric, "quarter_id": quarter,
                                     "fetched_at": "x", "row": row}, ensure_ascii=False) + "\n")


def _metric(full, itm_nm, val):
    return {"CLS_NM": full.split(">")[-1], "CLS_FULLNM": full, "ITM_NM": itm_nm, "DTA_VAL": val}


def _office_quarter(regions):
    """{전체 이름: (GRP_ID, 공실률)} → 오피스 한 분기의 (floor_util, vacancy, yield) 줄들."""
    fu, vac, yld = [], [], []
    for full, (gid, vacancy) in regions.items():
        fu.append(_fu("1층", "임대료", 20.0, gid=gid, nm=full.split(">")[-1], full=full))
        vac.append(_metric(full, "공실률", vacancy))
        yld += [_metric(full, "투자수익률", 1.5), _metric(full, "소득수익률", 0.9)]
    return fu, vac, yld


def _write_office(raw_dir, by_quarter):
    parts = {q: _office_quarter(regions) for q, regions in by_quarter.items()}
    for i, metric in enumerate(("floor_util", "vacancy", "yield")):
        _raw(raw_dir, "오피스", metric, {q: p[i] for q, p in parts.items()})


def test_same_leaf_names_do_not_mix_between_regions(tmp_path):
    """★ 새 오피스 표는 잎 이름 "기타"가 여덟 곳이다 — 지역마다 제 값이 제 줄에 서야 한다.

    옛 코드는 잎 이름으로 이어, 맨 먼저 나온 "기타" 한 줄에 여덟 지역 값이 차례로 덮어써지고
    (마지막 지역 값이 남음) 나머지 일곱 줄은 비었다.
    """
    regions = {"부산>기타": (101, 11.0), "대구>기타": (102, 22.0), "서울>기타지역>기타": (103, 33.0),
               "서울>도심지역>도심지역": (104, 44.0), "서울>도심지역": (105, 55.0)}
    _write_office(tmp_path, {"202603": regions})
    records, stats, _ = target.process_bld_type(str(tmp_path), "오피스")
    got = {r["region_nm"]: (r["region_code"], r["vacancy_rate"], r["quarter"]) for r in records}
    assert got == {nm: (str(gid), vac, "2026Q3") for nm, (gid, vac) in regions.items()}
    assert not stats["unmatched"] and not stats["conflicts"]


def test_region_missing_from_floor_util_does_not_borrow_a_same_leaf(tmp_path):
    """floor_util 에 없는 "대구>기타" 값이, 잎 이름이 같은 "부산>기타" 줄로 새지 않는다."""
    _write_office(tmp_path, {"202603": {"부산>기타": (101, 11.0)}})
    _raw(tmp_path, "오피스", "vacancy", {"202603": [_metric("부산>기타", "공실률", 11.0),
                                                _metric("대구>기타", "공실률", 99.0)]})
    records, stats, _ = target.process_bld_type(str(tmp_path), "오피스")
    assert [(r["region_nm"], r["vacancy_rate"]) for r in records] == [("부산>기타", 11.0)]
    assert stats["unmatched"] == {"대구>기타": 1}


def test_main_1_when_one_full_name_has_two_region_ids(monkeypatch, tmp_path, capsys):
    """화면은 전체 이름으로 읽는다 — 이름 하나에 번호 둘이면 두 지역이 한 상권으로 서므로 멈춘다."""
    _write_office(tmp_path, {"202603": {"부산>기타": (101, 11.0)}})
    fu = _office_quarter({"부산>기타": (101, 0)})[0] + _office_quarter({"부산>기타": (102, 0)})[0] \
        + _office_quarter({"대구>기타": (103, 0)})[0]
    _raw(tmp_path, "오피스", "floor_util", {"202603": fu})
    _raw(tmp_path, "오피스", "yield", {"202603": [_metric("대구>기타", "소득수익률", 0.9)]})
    assert _run_all_types(monkeypatch, tmp_path) == 1
    out = capsys.readouterr().out
    assert "지역 번호(GRP_ID)가 여럿입니다: 부산>기타." in out
    assert "새 칸이 비었습니다" not in out, "다른 관문이 아니라 이 관문이 멈춘 것이어야 한다"


def _rec(quarter, region_nm):
    return {"quarter": quarter, "region_nm": region_nm}


def test_mapped_names_gone_counts_only_names_this_type_used_to_have():
    records = [_rec("2026Q1", "서울>강남>옛이름"), _rec("2026Q2", "서울>강남>교대역"),
               _rec("2026Q2", "서울>강남>테헤란로"), _rec("2026Q2", "경기>짝없음"),
               _rec("2026Q3", "서울>강남>테헤란로"), _rec("2026Q3", None)]
    mapped = {"서울>강남>옛이름", "서울>강남>교대역", "서울>강남>테헤란로", "서울>이 종류엔 없던 이름"}
    assert target.mapped_names_gone(records, mapped) == ["서울>강남>교대역", "서울>강남>옛이름"]
    assert target.mapped_names_gone([], mapped) is None
    # 분기가 하나뿐이면 잴 수 없다 — 「0개」가 아니라 None(비교할 앞 분기 없음)
    assert target.mapped_names_gone([_rec("2026Q3", "서울>강남>테헤란로")], mapped) is None


def test_read_mapped_names_reads_the_committed_seed():
    names = target.read_mapped_names()
    # R-ONE 잎 88개 중 이어진 85개(알려진한계.md §1) → #422(2026-12-14) 오피스 새 이름 10개 더함 ·
    # 오피스만 있던 여의도마포 셋을 그 새 이름으로 갈아 끼워 92개.
    assert len(names) == 92
    assert "서울>강남>테헤란로" in names and "rone_region_nm" not in names


def test_report_prints_gone_names_per_type_without_stopping(monkeypatch, tmp_path, capsys):
    """종류마다 따로 센다 — 오피스만 상권이 다시 나뉘었다면 오피스 줄에만 개수가 선다."""
    _write_office(tmp_path, {"202602": {"서울>강남>교대역": (1, 5.0), "서울>강남>테헤란로": (2, 6.0)},
                             "202603": {"서울>강남지역>테헤란로": (3, 7.0)}})
    _seed(tmp_path)                  # 집합상가 2026Q2 한 분기(테헤란로 있음)
    assert _run_all_types(monkeypatch, tmp_path) == 0
    out = capsys.readouterr().out
    office, jiphap = out.split("[ 오피스 ]")[1].split("[ 집합상가 ]")
    assert "최신 분기에 없는 것 2개 — 화면은 그 상권에 앞 분기 값을 계속 보여 준다: " \
           "서울>강남>교대역, 서울>강남>테헤란로" in office
    assert "끊긴 이름: 비교할 앞 분기 없음" in jiphap and "0개" not in jiphap   # 집합상가는 분기 하나뿐
    assert "계속 보여 준다" not in jiphap


def test_report_prints_zero_only_when_there_is_an_earlier_quarter(monkeypatch, tmp_path, capsys):
    _write_office(tmp_path, {"202602": {"서울>강남>테헤란로": (2, 6.0)}, "202603": {"서울>강남>테헤란로": (2, 7.0)}})
    assert _run_all_types(monkeypatch, tmp_path) == 0
    office = capsys.readouterr().out.split("[ 오피스 ]")[1].split("[ 중대형상가 ]")[0]
    assert "최신 분기에 없는 것 0개" in office and "비교할 앞 분기 없음" not in office


# ── 14. 여섯 지표가 다 모인 (종류, 분기)만 싣는다 ────────────────────────────────


def _six(raw_dir, bld_type="오피스", quarters=("202602", "202603"), drop=(), blank=()):
    """테헤란로 한 지역의 여섯 지표 원본. drop=(분기, 지표) 는 그 줄을 안 쓰고, blank 는 값을 비운다."""
    for metric in target.METRICS:
        by_q = {}
        for q in quarters:
            if (q, metric) in drop:
                continue
            val = None if (q, metric) in blank else 1.5
            if metric == "floor_util":
                by_q[q] = [_fu("1층", "효용비율", 100.0), _fu("1층", "임대료", 20.0)]
                if val is None:
                    by_q[q] = [_fu("1층", "효용비율", None), _fu("1층", "임대료", None)]
            elif metric == "yield":
                by_q[q] = [_metric("서울>강남>테헤란로", "투자수익률", val),
                           _metric("서울>강남>테헤란로", "소득수익률", val if val is None else 0.9)]
            else:
                by_q[q] = [_metric("서울>강남>테헤란로", "x", val)]
        _raw(raw_dir, bld_type, metric, by_q)


def test_missing_metrics_names_the_quarter_and_the_metric(tmp_path):
    _six(tmp_path, drop={("202603", "vacancy"), ("202603", "conversion")}, blank={("202602", "yield")})
    _, stats, _ = target.process_bld_type(str(tmp_path), "오피스")
    assert stats["missing_metrics"] == {"202602": ["yield"], "202603": ["vacancy", "conversion"]}


def test_missing_metrics_is_empty_when_all_six_are_there_and_ignores_the_pre_series_quarter(tmp_path):
    """202402 는 임대가격지수만 있는 것이 정상(표 시작 전) — 받아 둔 옛 원본이 그렇다."""
    _six(tmp_path)
    _raw(tmp_path, "오피스", "rent_price_index",
         {"202402": [_metric("서울>강남>테헤란로", "x", 100.0)],
          "202602": [_metric("서울>강남>테헤란로", "x", 1.5)], "202603": [_metric("서울>강남>테헤란로", "x", 1.5)]})
    _, stats, _ = target.process_bld_type(str(tmp_path), "오피스")
    assert stats["missing_metrics"] == {}


def test_missing_metrics_counts_a_quarter_whose_rows_are_all_blank(tmp_path):
    """값이 빈 줄만 온 분기도 「받으려던 분기」다 — 여섯 지표가 전부 빠진 것으로 알린다."""
    _six(tmp_path, blank={("202603", m) for m in target.METRICS})
    _, stats, _ = target.process_bld_type(str(tmp_path), "오피스")
    assert stats["missing_metrics"] == {"202603": list(target.METRICS)}


def test_missing_metrics_checks_the_first_series_quarter(tmp_path):
    """표 첫 분기(202403)는 관문이 본다 — 건너뛰는 것은 그 앞 분기(202402)뿐."""
    _six(tmp_path, quarters=("202403",), drop={("202403", "vacancy")})
    _, stats, _ = target.process_bld_type(str(tmp_path), "오피스")
    assert stats["missing_metrics"] == {"202403": ["vacancy"]}


@pytest.mark.parametrize("drop,blank,expect", [
    ({("202603", "vacancy")}, set(), "오피스 202603 — 여섯 지표 가운데 vacancy 원본이 없습니다"),
    ({("202603", "floor_util")}, set(), "오피스 202603 — 여섯 지표 가운데 floor_util 원본이 없습니다"),
    (set(), {("202603", "region_rent")}, "오피스 202603 — 여섯 지표 가운데 region_rent 원본이 없습니다"),
])
def test_main_1_when_a_quarter_misses_some_metrics(monkeypatch, tmp_path, capsys, drop, blank, expect):
    """★ 공실률만 빠져도 새 분기 줄의 공실률이 빈칸으로 서서 앞 분기 값을 가린다 — 미리보기에서 멈춘다.

    층 표가 빠지면 그 분기가 통째로 없이 「적재 완료」였다(옛 구멍).
    """
    _six(tmp_path, drop=drop, blank=blank)
    assert _run_all_types(monkeypatch, tmp_path, complete=False) == 1
    out = capsys.readouterr().out
    assert expect in out and "적재하지 않습니다" in out


def test_main_0_when_every_quarter_has_all_six(monkeypatch, tmp_path):
    """양성 대조 — 위 1 이 '무조건 1'이 아님을 보인다."""
    _six(tmp_path)
    assert _run_all_types(monkeypatch, tmp_path, complete=False) == 0


def test_main_1_when_only_floor_util_is_left(monkeypatch, tmp_path, capsys):
    """다른 지표 원본이 하나도 없어도(레코드 0) 「raw 가 비어 있습니다」가 아니라 빠진 지표를 말한다."""
    _six(tmp_path, quarters=("202603",), drop={("202603", m) for m in target.METRICS if m != "region_rent"})
    assert _run_all_types(monkeypatch, tmp_path, complete=False) == 1
    assert "floor_util·vacancy·rent_price_index·yield·conversion 원본이 없습니다" in capsys.readouterr().out


# ── 15. 멈춤 관문의 경계 (검사 N10·N11) ─────────────────────────────────────────


def test_main_0_when_names_are_only_unmatched(monkeypatch, tmp_path, capsys):
    """층 표에 없는 이름(실제 원본의 영등포역)은 그 줄만 건너뛴다 — 적재 전체를 막지 않는다."""
    _six(tmp_path)
    _raw(tmp_path, "오피스", "vacancy", {q: [_metric("서울>강남>테헤란로", "x", 1.5),
                                          _metric("서울>여의도마포>영등포역", "x", 9.0)]
                                      for q in ("202602", "202603")})
    assert _run_all_types(monkeypatch, tmp_path, complete=False) == 0
    out = capsys.readouterr().out
    assert "지역명 미매칭 2건" in out and "[에러]" not in out


def test_main_1_when_two_ids_appear_only_in_an_older_quarter(monkeypatch, tmp_path, capsys):
    """번호 둘은 어느 분기에 있든 멈춘다 — 마지막 분기만 보면 옛 분기의 섞인 줄이 그대로 실린다."""
    _six(tmp_path)
    fu_old = [_fu("1층", "효용비율", 100.0, gid="1"), _fu("1층", "임대료", 20.0, gid="1"),
              _fu("1층", "효용비율", 90.0, gid="2"), _fu("1층", "임대료", 21.0, gid="2")]
    fu_new = [_fu("1층", "효용비율", 100.0, gid="1"), _fu("1층", "임대료", 20.0, gid="1")]
    _raw(tmp_path, "오피스", "floor_util", {"202602": fu_old, "202603": fu_new})
    assert _run_all_types(monkeypatch, tmp_path, complete=False) == 1
    assert "지역 번호(GRP_ID)가 여럿입니다: 서울>강남>테헤란로." in capsys.readouterr().out
