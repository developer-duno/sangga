# -*- coding: utf-8 -*-
"""
scripts/collectors/load_sangkwon_snapshot.py 단위 테스트

네트워크·Supabase 없이 순수 로직만 검증한다:
  1. detect_snapshot_ym — 파일명에서 기준월(YYYYMM) 추출
  2. format_jibun — 본번/부번 -> '358-1' 형식
  3. classify_invalid_pnu — PNU 무효 사유 분류
  4. build_col_index — 필요한 컬럼 누락 감지
  5. build_parcel_record / build_unit_business_record — 행 -> dict 변환
  6. scan_and_build — CSV 픽스처로 시군구 필터·PNU 중복제거·층 정규화 통합 동작
  7. estimate_bldrgst_scale — 건축물대장 API 호출 규모 산정(일 한도 분기)
  8. upsert_batch / rest_count — requests 흉내내어 배치·count 파싱만 검증
  (끝) drop_empty_location — parcel 에 빈 도로명주소·좌표를 보내지 않는다(키 빼기 · 좌표 셋 한 묶음)

conftest.py를 새로 만들지 않기 위해(다른 수집기 작업과 충돌 방지),
sys.path 조작은 이 파일 안에서만 한다.
"""

import csv
import io
import os
import subprocess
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

import load_sangkwon_snapshot as target  # noqa: E402


@pytest.fixture(autouse=True)
def _no_real_get(monkeypatch):
    """⛔ 표지 사전 점검(2026-10-07 (2))의 GET 이 가짜 없이 밖으로 나가면 여기서 실패한다."""
    def refuse(*_a, **_kw):
        raise AssertionError("시험이 실제 네트워크(requests.get)로 나가려 했습니다")
    monkeypatch.setattr(target.requests, "get", refuse)


@pytest.fixture(autouse=True)
def _no_real_psql(monkeypatch):
    """⛔ 직통 연결(psql)이 가짜 없이 나가면 여기서 실패한다 — dry-run·시군구 모드가 안 쓰는지도 이것이 본다."""
    monkeypatch.setattr(target.publish_snapshot, "query_one",
                        lambda sql: pytest.fail("시험이 직통 연결로 나가려 했습니다: " + sql))


def _fake_direct(monkeypatch, rows=1, nulls=0):
    """직통 연결을 흉내 낸다 — 보낸 SQL 목록을 돌려준다. rows·nulls 가 예외면 그 세기에서 던진다."""
    seen = []

    def query_one(sql):
        seen.append(sql)
        if sql == "select 1;":
            return "1"
        answer = nulls if "is null" in sql else rows
        if isinstance(answer, BaseException):
            raise answer
        return str(answer)
    monkeypatch.setattr(target.publish_snapshot, "query_one", query_one)
    return seen


# ── 픽스처 도우미 ─────────────────────────────────────────────────────────────

HEADER = [
    "상가업소번호", "상호명", "지점명",
    "상권업종대분류코드", "상권업종대분류명",
    "상권업종중분류코드", "상권업종중분류명",
    "상권업종소분류코드", "상권업종소분류명",
    "표준산업분류코드",
    "시도명", "시군구코드", "시군구명",
    "법정동코드", "법정동명",
    "지번코드", "지번본번지", "지번부번지",
    "도로명주소",
    "층정보", "호정보",
    "경도", "위도",
]


def make_row(**overrides):
    """HEADER 순서에 맞는 기본값 행(list)을 만들고 overrides로 일부만 바꾼다."""
    base = {
        "상가업소번호": "MA0101202208008", "상호명": "테스트상회", "지점명": "",
        "상권업종대분류코드": "L1", "상권업종대분류명": "부동산",
        "상권업종중분류코드": "L102", "상권업종중분류명": "부동산 서비스",
        "상권업종소분류코드": "L10203", "상권업종소분류명": "부동산 중개/대리업",
        "표준산업분류코드": "L68221",
        "시도명": "서울특별시", "시군구코드": "11680", "시군구명": "강남구",
        "법정동코드": "1168010100", "법정동명": "역삼동",
        "지번코드": "1168010100108230004", "지번본번지": "823", "지번부번지": "4",
        "도로명주소": "서울특별시 강남구 테헤란로 1",
        "층정보": "3층", "호정보": "",
        "경도": "127.0365", "위도": "37.5008",
    }
    base.update(overrides)
    return [base[h] for h in HEADER]


def make_csv_bytes(rows, header=HEADER):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    for r in rows:
        w.writerow(r)
    return buf.getvalue().encode("utf-8-sig")


def write_csv(tmp_path, filename, rows, header=HEADER):
    path = os.path.join(str(tmp_path), filename)
    with open(path, "wb") as f:
        f.write(make_csv_bytes(rows, header))
    return path


# ── 1. detect_snapshot_ym ────────────────────────────────────────────────────


def test_detect_snapshot_ym_single_value():
    names = [
        "소상공인시장진흥공단_상가(상권)정보_서울_202603.csv",
        "소상공인시장진흥공단_상가(상권)정보_경기_202603.csv",
    ]
    assert target.detect_snapshot_ym(names) == "202603"


def test_detect_snapshot_ym_no_match_raises():
    with pytest.raises(ValueError, match="스냅샷 기준월"):
        target.detect_snapshot_ym(["아무파일.csv"])


def test_detect_snapshot_ym_mismatch_raises():
    names = ["a_202603.csv", "b_202512.csv"]
    with pytest.raises(ValueError, match="서로 다릅니다"):
        target.detect_snapshot_ym(names)


# ── 2. format_jibun ───────────────────────────────────────────────────────────


def test_format_jibun_with_bubeon():
    assert target.format_jibun("358", "1") == "358-1"


def test_format_jibun_without_bubeon_blank():
    assert target.format_jibun("358", "") == "358"


def test_format_jibun_bubeon_zero_dropped():
    assert target.format_jibun("358", "0") == "358"


def test_format_jibun_no_bonbeon_returns_none():
    assert target.format_jibun("", "1") is None


# ── 3. classify_invalid_pnu ──────────────────────────────────────────────────


def test_classify_invalid_pnu_blank():
    assert target.classify_invalid_pnu("") == "빈 값"


def test_classify_invalid_pnu_wrong_length():
    assert "19자리가 아님" in target.classify_invalid_pnu("123")


def test_classify_invalid_pnu_non_digit():
    assert target.classify_invalid_pnu("116801010010823000X") == "숫자가 아닌 문자 포함"


def test_classify_invalid_pnu_valid_returns_etc_when_called_on_valid():
    # 이 함수는 무효로 판정된 값에 대해서만 호출되는 게 정상 흐름이지만,
    # 우연히 유효한 19자리 숫자가 들어와도 예외 없이 "기타"를 돌려줘야 한다.
    assert target.classify_invalid_pnu("1168010100108230004") == "기타"


# ── 4. build_col_index ───────────────────────────────────────────────────────


def test_build_col_index_ok():
    idx = target.build_col_index(HEADER, "test.csv")
    assert idx["지번코드"] == HEADER.index("지번코드")


def test_build_col_index_missing_raises():
    bad_header = [h for h in HEADER if h != "지번코드"]
    with pytest.raises(target.MissingColumnsError) as exc_info:
        target.build_col_index(bad_header, "test.csv")
    assert "지번코드" in exc_info.value.missing_cols


def test_build_col_index_strips_bom():
    header_with_bom = list(HEADER)
    header_with_bom[0] = "\ufeff" + header_with_bom[0]
    idx = target.build_col_index(header_with_bom, "test.csv")
    assert "상가업소번호" in idx


# ── 5. build_parcel_record / build_unit_business_record ─────────────────────


def test_build_parcel_record_basic():
    row = make_row()
    idx = target.build_col_index(HEADER, "t.csv")
    rec = target.build_parcel_record(row, idx)
    assert rec["pnu"] == "1168010100108230004"
    assert rec["sigungu_code"] == "11680"
    assert rec["jibun"] == "823-4"
    assert rec["lat"] == pytest.approx(37.5008)
    assert rec["lng"] == pytest.approx(127.0365)
    assert rec["geom"] == "SRID=4326;POINT(127.0365 37.5008)"


def test_build_parcel_record_missing_latlng_keeps_none_keys():
    # PostgREST 벌크 insert는 배치 안 다른 행이 갖는 키를 기준으로 컬럼을 잡으므로,
    # 좌표가 없어도 lat/lng/geom 키 자체는 유지하고 값만 None이어야 한다.
    row = make_row(경도="", 위도="")
    idx = target.build_col_index(HEADER, "t.csv")
    rec = target.build_parcel_record(row, idx)
    assert rec["lat"] is None
    assert rec["lng"] is None
    assert rec["geom"] is None


def test_build_unit_business_record_valid_pnu():
    row = make_row()
    idx = target.build_col_index(HEADER, "t.csv")
    rec = target.build_unit_business_record(row, idx, "202603", 3)
    assert rec["pnu"] == "1168010100108230004"
    assert rec["floor_no"] == 3
    assert rec["unit_id"] is None
    assert rec["ho"] is None
    assert rec["biz_name"] == "테스트상회"
    assert rec["cat_l_cd"] == "L1"


def test_build_unit_business_record_invalid_pnu_becomes_none():
    row = make_row(지번코드="짧은값")
    idx = target.build_col_index(HEADER, "t.csv")
    rec = target.build_unit_business_record(row, idx, "202603", 3)
    assert rec["pnu"] is None


def test_build_unit_business_record_missing_latlng_keeps_none_keys():
    row = make_row(경도="", 위도="")
    idx = target.build_col_index(HEADER, "t.csv")
    rec = target.build_unit_business_record(row, idx, "202603", 3)
    assert rec["lat"] is None
    assert rec["lng"] is None
    assert rec["geom"] is None


# ── 6. scan_and_build (파일 I/O, 네트워크·DB 없음) ───────────────────────────


def test_scan_and_build_filters_by_sigungu_and_dedupes_pnu(tmp_path):
    rows = [
        make_row(상가업소번호="A1", 시군구코드="11680", 지번코드="1168010100108230004", 층정보="3층"),
        make_row(상가업소번호="A2", 시군구코드="11680", 지번코드="1168010100108230004", 층정보="지하1층"),
        make_row(상가업소번호="B1", 시군구코드="11440", 지번코드="1144012300103580001", 층정보="1층"),
    ]
    write_csv(tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_202603.csv", rows)

    result = target.scan_and_build(str(tmp_path), "11680", "202603")

    assert result["total_matched"] == 2  # 강남구(11680) 2건만, 마포구(11440) 제외
    assert len(result["unit_business_records"]) == 2
    assert len(result["parcel_records"]) == 1  # 같은 PNU 2건 -> parcel은 1건으로 중복제거
    floors = sorted(r["floor_no"] for r in result["unit_business_records"])
    assert floors == [-1, 3]


def test_scan_and_build_invalid_pnu_excluded_from_parcel_but_kept_in_unit_business(tmp_path):
    rows = [
        make_row(상가업소번호="C1", 시군구코드="11680", 지번코드=""),
    ]
    write_csv(tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_202603.csv", rows)

    result = target.scan_and_build(str(tmp_path), "11680", "202603")

    assert len(result["parcel_records"]) == 0  # 빈 PNU -> parcel 후보 아님
    assert len(result["unit_business_records"]) == 1  # unit_business는 매칭실패 NULL 허용
    assert result["unit_business_records"][0]["pnu"] is None
    assert result["invalid_pnu_reasons"]["빈 값"] == 1


def test_scan_and_build_skips_file_with_missing_columns(tmp_path):
    bad_header = [h for h in HEADER if h != "지번코드"]
    row = [v for h, v in zip(HEADER, make_row()) if h != "지번코드"]
    write_csv(tmp_path, "이상한_202603.csv", [row], header=bad_header)

    result = target.scan_and_build(str(tmp_path), "11680", "202603")

    assert result["total_matched"] == 0
    assert len(result["skipped_files"]) == 1
    assert "지번코드" in result["skipped_files"][0][1]


def test_scan_and_build_raises_on_empty_dir(tmp_path):
    with pytest.raises(RuntimeError, match="CSV 파일이 없습니다"):
        target.scan_and_build(str(tmp_path), "11680", "202603")


def test_scan_and_build_counts_col_mismatch_skipped_rows(tmp_path):
    header_line = ",".join(HEADER)
    good_row = ",".join(make_row(상가업소번호="G1", 시군구코드="11680"))
    short_row = "너무짧은행,칸수부족"
    path = os.path.join(str(tmp_path), "소상공인시장진흥공단_상가(상권)정보_서울_202603.csv")
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        f.write(header_line + "\n" + good_row + "\n" + short_row + "\n")

    result = target.scan_and_build(str(tmp_path), "11680", "202603")

    assert result["total_matched"] == 1
    assert result["col_mismatch_skipped"] == 1


def test_scan_and_build_no_duplicate_accumulation_on_mid_file_encoding_retry(tmp_path, monkeypatch):
    """utf-8-sig 시도가 헤더+1행만 읽은 뒤 중간에 UnicodeDecodeError로 끊기고
    cp949 재시도가 파일 전체를 처음부터 성공적으로 읽으면, utf-8-sig에서 이미
    읽었던 행이 남아 중복 축적되면 안 된다 (check_data_quality의
    "성공 시에만 반환" 패턴을 이 스크립트에도 적용한 것의 회귀 테스트).

    실제 인코딩 불일치로 진짜 디코딩 에러를 유도하면 어느 지점에서 끊길지
    제어할 수 없으므로, csv.reader 자체를 흉내내 끊기는 지점을 고정한다
    (파일 바이트 내용은 이 테스트에서 쓰이지 않음).
    """
    row1 = make_row(상가업소번호="D1", 시군구코드="11680", 지번코드="1168010100108230004")
    row2 = make_row(상가업소번호="D2", 시군구코드="11680", 지번코드="1168010100108230005")
    path = os.path.join(str(tmp_path), "cp949파일_202603.csv")
    with open(path, "wb") as f:
        f.write(b"")  # 내용은 안 쓰임 — csv.reader를 통째로 흉내낸다

    class _CannedIter:
        """rows_iter를 순서대로 내주다가 fail_after번째 호출부터 끊는다."""

        def __init__(self, rows, fail_after=None):
            self._it = iter(rows)
            self._n = 0
            self._fail_after = fail_after

        def __iter__(self):
            return self

        def __next__(self):
            if self._fail_after is not None and self._n >= self._fail_after:
                raise UnicodeDecodeError("utf-8-sig", b"\xff", 0, 1, "테스트 주입 실패")
            self._n += 1
            return next(self._it)

    def flaky_reader(fp):
        if getattr(fp, "encoding", None) == "utf-8-sig":
            return _CannedIter([HEADER, row1, row2], fail_after=2)  # 헤더+1행만
        return _CannedIter([HEADER, row1, row2])  # cp949는 끝까지 정상

    monkeypatch.setattr(target.csv, "reader", flaky_reader)

    result = target.scan_and_build(str(tmp_path), "11680", "202603")

    # cp949 재시도가 2행 전부를 정상 처리 — utf-8-sig에서 이미 읽은 1행이
    # 남아 있었다면 3행(중복)이 됐을 것.
    assert result["total_matched"] == 2
    assert len(result["unit_business_records"]) == 2
    assert len(result["parcel_records"]) == 2


# ── 6.5 전국 모드(--sigungu-code all) · 파일 단위 스트리밍 ──────────────────


@pytest.mark.parametrize("raw,expected", [
    ("all", True), ("ALL", True), (" all ", True),
    ("11680", False), ("", False), (None, False),
])
def test_is_all_sigungu(raw, expected):
    assert target.is_all_sigungu(raw) is expected


def test_scan_and_build_all_mode_takes_every_sigungu(tmp_path):
    rows = [
        make_row(상가업소번호="A1", 시군구코드="11680", 지번코드="1168010100108230004"),
        make_row(상가업소번호="B1", 시군구코드="11440", 지번코드="1144012300103580001"),
        make_row(상가업소번호="C1", 시군구코드="41135", 지번코드="4113512300103580001"),
    ]
    write_csv(tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_202603.csv", rows)

    result = target.scan_and_build(str(tmp_path), "all", "202603")

    assert result["total_matched"] == 3          # 필터 없음 — 전부 통과
    assert result["parcel_count"] == 3
    assert result["unit_business_count"] == 3
    assert result["ub_with_pnu_count"] == 3


def test_scan_and_build_default_mode_still_filters(tmp_path):
    """전국 모드를 넣었다고 기본(시군구 필터) 동작이 흔들리면 안 된다."""
    rows = [
        make_row(상가업소번호="A1", 시군구코드="11680", 지번코드="1168010100108230004"),
        make_row(상가업소번호="B1", 시군구코드="11440", 지번코드="1144012300103580001"),
    ]
    write_csv(tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_202603.csv", rows)

    result = target.scan_and_build(str(tmp_path), "11680", "202603")

    assert result["total_matched"] == 1
    assert result["parcel_count"] == 1
    assert len(result["parcel_records"]) == 1     # 콜백 없으면 예전처럼 다 모아준다


# ── 6.6 범위 지정(시도·복수 지역) — parse_scope / rest_scope_filter ──────────
#
# 1단계 서비스 범위가 "서울+대전"이라 기존의 '시군구 1개 아니면 전국' 두 갈래로는
# 표현이 안 됐다. 시군구코드 앞 2자리가 시도이므로 접두사 일치 하나로 통일한다.


@pytest.mark.parametrize("raw,expected", [
    ("11680", ("11680",)),            # 강남구 하나 (기존 동작)
    ("11,30", ("11", "30")),          # 서울 + 대전
    ("11", ("11",)),                  # 서울 전체
    (" 11 , 30 ", ("11", "30")),      # 공백 허용
    ("30,11", ("11", "30")),          # 순서 무관(정렬)
    ("all", ()),                      # 전국 = 필터 없음
    ("ALL", ()),
])
def test_parse_scope(raw, expected):
    assert target.parse_scope(raw) == expected


def test_parse_scope_drops_prefix_covered_entries():
    """'11'이 이미 서울 전체라 '11680'을 따로 두면 같은 행을 두 번 세게 된다."""
    assert target.parse_scope("11,11680") == ("11",)


@pytest.mark.parametrize("raw", ["", "  ", ",", "1", "116801", "11a", "서울"])
def test_parse_scope_rejects_bad_values(raw):
    with pytest.raises(ValueError):
        target.parse_scope(raw)


@pytest.mark.parametrize("prefixes,expected", [
    ((), "전국"),
    (("11",), "서울"),
    (("11", "30"), "서울+대전"),
    (("11680",), "11680"),            # 시군구 5자리는 이름표가 없으니 코드 그대로
])
def test_scope_label(prefixes, expected):
    assert target.scope_label(prefixes) == expected


def test_rest_scope_filter_uses_eq_only_when_length_matches():
    """★ pnu(19자리)에 5자리 eq를 쓰면 아무 행도 안 맞는다 — 그 실수를 막는 가드."""
    # sigungu_code 는 값 전체가 5자리라 eq 가 맞다(인덱스를 그대로 탄다)
    assert target.rest_scope_filter("sigungu_code", ("11680",), exact_len=5) == \
        "sigungu_code=eq.11680"
    # pnu 는 19자리다 — exact_len 을 안 주므로 like 여야 한다
    assert target.rest_scope_filter("pnu", ("11680",)) == "pnu=like.11680*"
    # 시도(2자리)는 5자리가 아니므로 eq 가 되면 안 된다
    assert target.rest_scope_filter("sigungu_code", ("11",), exact_len=5) == \
        "sigungu_code=like.11*"


def test_rest_scope_filter_multi_uses_or():
    assert target.rest_scope_filter("pnu", ("11", "30")) == \
        "or=(pnu.like.11*,pnu.like.30*)"
    assert target.rest_scope_filter("sigungu_code", ("11", "30"), exact_len=5) == \
        "or=(sigungu_code.like.11*,sigungu_code.like.30*)"


def test_rest_scope_filter_empty_scope_has_no_filter():
    assert target.rest_scope_filter("pnu", ()) == ""


def test_scan_and_build_two_sido_scope_takes_both(tmp_path):
    """서울(11)+대전(30)만 걸리고 경기(41)는 빠진다."""
    rows = [
        make_row(상가업소번호="A1", 시군구코드="11680", 지번코드="1168010100108230004"),
        make_row(상가업소번호="A2", 시군구코드="11440", 지번코드="1144012300103580001"),
        make_row(상가업소번호="D1", 시군구코드="30170", 지번코드="3017010100108230004"),
        make_row(상가업소번호="G1", 시군구코드="41135", 지번코드="4113512300103580001"),
    ]
    write_csv(tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_202603.csv", rows)

    result = target.scan_and_build(str(tmp_path), "11,30", "202603")

    assert result["total_matched"] == 3          # 서울 2 + 대전 1, 경기 제외
    assert result["parcel_count"] == 3
    assert result["ub_with_pnu_count"] == 3


def test_scan_and_build_sido_scope_takes_whole_sido(tmp_path):
    """'11'은 서울 안의 모든 구를 잡는다(강남만이 아니라)."""
    rows = [
        make_row(상가업소번호="A1", 시군구코드="11680", 지번코드="1168010100108230004"),
        make_row(상가업소번호="A2", 시군구코드="11110", 지번코드="1111010100108230004"),
        make_row(상가업소번호="G1", 시군구코드="41135", 지번코드="4113512300103580001"),
    ]
    write_csv(tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_202603.csv", rows)

    result = target.scan_and_build(str(tmp_path), "11", "202603")

    assert result["total_matched"] == 2


def test_parse_args_labels_multi_sido_scope():
    """보고서 라벨이 기본값 '강남구'로 남으면 거짓말이 된다."""
    opts = target.parse_args(["--sigungu-code", "11,30"])
    assert opts["gu_name"] == "서울+대전"
    # --gu-name 을 직접 주면 그걸 존중한다
    opts2 = target.parse_args(["--sigungu-code", "11,30", "--gu-name", "1단계"])
    assert opts2["gu_name"] == "1단계"
    # 기본값(강남구)은 그대로
    assert target.parse_args([])["gu_name"] == target.DEFAULT_GU_NAME


def test_scan_and_build_streams_per_file_and_dedupes_pnu_across_files(tmp_path):
    """★ 파일 1개마다 콜백이 한 번씩 오고, 파일 사이에 겹치는 PNU는 parcel 1회만.

    (parcel은 PNU가 기본키라 두 번 보내도 DB는 멀쩡하지만, would-upsert 수가
    부풀어 마지막 REST 교차검증이 거짓 불일치를 낸다.)
    """
    same_pnu = "1168010100108230004"
    write_csv(tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_202603.csv",
              [make_row(상가업소번호="A1", 지번코드=same_pnu),
               make_row(상가업소번호="A2", 지번코드="1168010100108230009")])
    write_csv(tmp_path, "소상공인시장진흥공단_상가(상권)정보_경기_202603.csv",
              [make_row(상가업소번호="B1", 지번코드=same_pnu),
               make_row(상가업소번호="B2", 지번코드="1168010100108230011")])

    calls = []

    def sink(parcel_records, ub_records):
        calls.append((len(parcel_records), len(ub_records)))

    result = target.scan_and_build(str(tmp_path), "11680", "202603", on_file_done=sink)

    assert len(calls) == 2                      # 파일(시도) 1개당 한 번
    # 먼저 읽힌 파일이 2개(겹친 PNU 포함), 나중 파일은 겹친 것을 빼고 1개
    assert [c[0] for c in calls] == [2, 1]
    assert [c[1] for c in calls] == [2, 2]      # unit_business 는 행마다 그대로
    assert result["parcel_count"] == 3          # 고유 PNU 3개 — 겹친 것은 한 번만
    assert result["unit_business_count"] == 4
    # 콜백에 넘긴 뒤 버퍼는 비운다 — 전국 적재 때 메모리가 터지지 않는 이유
    assert result["parcel_records"] == []
    assert result["unit_business_records"] == []


def _mixed_order_rows():
    """pnu 가 뒤섞이고 pnu 없는 행이 앞·가운데 끼어 있는 원본 순서."""
    return [
        make_row(상가업소번호="S1", 지번코드="1168010100109000016"),
        make_row(상가업소번호="S2", 지번코드=""),                       # pnu 없음
        make_row(상가업소번호="S3", 지번코드="1168010100101000001"),
        make_row(상가업소번호="S4", 지번코드="1168010100109000016"),    # S1 과 같은 땅
        make_row(상가업소번호="S5", 지번코드="11680-bad"),              # pnu 무효 → None
        make_row(상가업소번호="S6", 지번코드="1168010100105000001"),
        make_row(상가업소번호="S7", 지번코드="1168010100101000001"),    # S3 과 같은 땅
    ]


def test_scan_and_build_sends_unit_business_in_pnu_order_per_file(tmp_path):
    """P9 ★ 파일마다 넘기는 unit_business 는 pnu 순(없는 행은 맨 뒤, 같은 pnu 는 원래 순서)."""
    write_csv(tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_202603.csv",
              _mixed_order_rows())
    got = []
    target.scan_and_build(str(tmp_path), "11680", "202603",
                          on_file_done=lambda _p, ub: got.append([r["biz_no"] for r in ub]))
    assert got == [["S3", "S7", "S6", "S1", "S4", "S2", "S5"]]


def test_scan_and_build_pnu_order_keeps_row_set_and_counts(tmp_path):
    """⛔ 순서만 바꾼다 — 넣는 행의 집합·개수는 그대로다."""
    write_csv(tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_202603.csv",
              _mixed_order_rows())
    result = target.scan_and_build(str(tmp_path), "11680", "202603")
    ub = result["unit_business_records"]
    assert sorted(r["biz_no"] for r in ub) == ["S1", "S2", "S3", "S4", "S5", "S6", "S7"]
    assert result["unit_business_count"] == 7
    assert result["ub_with_pnu_count"] == 5
    assert [r["pnu"] for r in ub[-2:]] == [None, None]
    pnus = [r["pnu"] for r in ub[:-2]]
    assert pnus == sorted(pnus)


def test_scan_and_build_sorts_within_each_file_not_across_files(tmp_path):
    """정렬은 시·도 파일 단위다 — 파일 순서는 그대로, 전국을 한꺼번에 모으지 않는다."""
    write_csv(tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_202603.csv",
              [make_row(상가업소번호="A1", 지번코드="1168010100109000016"),
               make_row(상가업소번호="A2", 지번코드="1168010100101000001")])
    write_csv(tmp_path, "소상공인시장진흥공단_상가(상권)정보_경기_202603.csv",
              [make_row(상가업소번호="B1", 지번코드="1168010100105000001"),
               make_row(상가업소번호="B2", 지번코드="1168010100100000001")])
    got = []
    target.scan_and_build(str(tmp_path), "11680", "202603",
                          on_file_done=lambda _p, ub: got.append([r["biz_no"] for r in ub]))
    files = sorted(got)   # 파일을 읽는 차례는 collect_csv_files 가 정한다(여기서 안 바꾼다)
    assert files == [["A2", "A1"], ["B2", "B1"]]


def test_scan_and_build_ub_with_pnu_count_excludes_invalid(tmp_path):
    write_csv(tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_202603.csv",
              [make_row(상가업소번호="A1", 지번코드="1168010100108230004"),
               make_row(상가업소번호="A2", 지번코드="")])
    result = target.scan_and_build(str(tmp_path), "11680", "202603")
    assert result["unit_business_count"] == 2
    assert result["ub_with_pnu_count"] == 1


def test_parse_args_all_mode_labels_gu_name_as_전국():
    opts = target.parse_args(["--sigungu-code", "all"])
    assert opts["gu_name"] == target.ALL_GU_NAME
    # --gu-name 을 직접 준 경우엔 그 값을 존중한다
    opts2 = target.parse_args(["--sigungu-code", "all", "--gu-name", "우리동네"])
    assert opts2["gu_name"] == "우리동네"


def test_main_all_mode_cross_check_query_has_no_sigungu_filter(tmp_path, monkeypatch):
    write_csv(
        tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_202603.csv",
        [make_row(상가업소번호="M1", 시군구코드="41135", 지번코드="4113512300103580001"),
         # PNU 무효 행 — 전국 모드 기준값이 unit_business_count(2)인지
         # ub_with_pnu_count(1)인지를 실제로 가른다(라이브 격차 2,039건 대응)
         make_row(상가업소번호="M2", 시군구코드="41135", 지번코드="")],
    )
    monkeypatch.setattr(sys, "argv", ["prog", "--dir", str(tmp_path), "--sigungu-code", "all"])
    monkeypatch.setattr(target, "get_supabase_config", lambda: ("https://x.supabase.co", "key"))
    monkeypatch.setattr(
        target, "upsert_batch",
        lambda base_url, headers, table, rows, batch_size=target.BATCH_SIZE: len(rows),
    )

    queries = {}

    def fake_rest_count(base_url, headers, table, query):
        queries[table] = query
        return {"parcel": 1}[table]   # 고유 PNU 1 · 점포는 직통 연결로 센다

    monkeypatch.setattr(target, "rest_count", fake_rest_count)
    asked = _fake_direct(monkeypatch, rows=2)   # 점포 전체 2(무효 PNU 포함) · null 0
    # 전국 모드는 끝에 분기 표지 RPC 를 부른다(결정 0035) — 네트워크 없이 성공으로 흉내.
    # 적재 전 사전 점검(2026-10-07 (2))은 '점포 표 비었음'으로 건너뛰게 둔다(그 길은 아래 시험들이 본다).
    monkeypatch.setattr(target, "oldest_snapshot_ym", lambda base_url, headers, get=None: None)
    monkeypatch.setattr(target, "mark_snapshot_loaded",
                        lambda *a, **k: (True, {"loaded_ym": "202603", "published_ym": "202603"}))
    # 시·도 파일 수 관문(2026-10-07)은 아래 test_main_all_mode_* 가 본다 — 여기선 파일 1개를 '전부'로.
    monkeypatch.setattr(target, "EXPECTED_SIDO_FILES", 1)

    assert target.main() == 0
    # 전국 모드 기준값 = unit_business_count(무효 PNU 포함 2). ub_with_pnu_count(1)로
    # 바꾸면 직통 count 2와 어긋나 main() 이 1을 돌려주므로 위 assert 가 깨진다.
    assert queries["parcel"] == "select=pnu"          # 시군구로 좁히지 않는다
    # 점포는 REST 로 세지 않는다(8초 제한) — 연결 확인 1번 + 그 분기 전체 + 그 분기 null
    assert asked == [
        "select 1;",
        "select count(*) from unit_business where snapshot_ym = '202603';",
        "select count(*) from unit_business where snapshot_ym = '202603' and floor_basement_unknown is null;",
    ]


def test_main_streams_upserts_per_file(tmp_path, monkeypatch):
    """파일 2개면 parcel/unit_business 적재도 파일마다 나뉘어 나간다."""
    write_csv(tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_202603.csv",
              [make_row(상가업소번호="A1", 지번코드="1168010100108230004")])
    write_csv(tmp_path, "소상공인시장진흥공단_상가(상권)정보_경기_202603.csv",
              [make_row(상가업소번호="B1", 지번코드="1168010100108230009")])
    monkeypatch.setattr(sys, "argv", ["prog", "--dir", str(tmp_path), "--sigungu-code", "11680"])
    monkeypatch.setattr(target, "get_supabase_config", lambda: ("https://x.supabase.co", "key"))

    calls = []

    def fake_upsert(base_url, headers, table, rows, batch_size=target.BATCH_SIZE):
        calls.append((table, len(rows)))
        return len(rows)

    monkeypatch.setattr(target, "upsert_batch", fake_upsert)
    monkeypatch.setattr(target, "rest_count", lambda base_url, headers, table, query: 2)

    assert target.main() == 0
    assert calls == [("parcel", 1), ("unit_business", 1),
                     ("parcel", 1), ("unit_business", 1)]


def test_main_dry_run_never_upserts(tmp_path, monkeypatch):
    write_csv(tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_202603.csv",
              [make_row(상가업소번호="A1", 지번코드="1168010100108230004")])
    monkeypatch.setattr(
        sys, "argv", ["prog", "--dir", str(tmp_path), "--sigungu-code", "all", "--dry-run"])

    def boom_config():
        raise AssertionError("dry-run 은 Supabase 연결조차 하지 않아야 한다")

    monkeypatch.setattr(target, "get_supabase_config", boom_config)
    monkeypatch.setattr(
        target, "upsert_batch",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("dry-run 이 DB에 썼다")),
    )
    assert target.main() == 0


# ── 7. estimate_bldrgst_scale ────────────────────────────────────────────────


def test_estimate_bldrgst_scale_fits_in_one_day():
    scale = target.estimate_bldrgst_scale(1000)
    assert scale["total_calls"] == 3000
    assert scale["fits_in_one_day"] is True
    assert scale["days_needed"] == 1


def test_estimate_bldrgst_scale_exceeds_daily_limit():
    scale = target.estimate_bldrgst_scale(12274)  # 강남구 2026Q1 실측 고유 PNU 규모
    assert scale["total_calls"] == 36822
    assert scale["fits_in_one_day"] is False
    assert scale["days_needed"] == 4  # ceil(36822 / 10000)


# ── 8. upsert_batch / rest_count (requests 흉내) ─────────────────────────────


class _FakeResponse:
    def __init__(self, status_code=201, text="ok", headers=None):
        self.status_code = status_code
        self.text = text
        self.headers = headers or {}


def test_upsert_batch_batches_and_headers(monkeypatch):
    calls = []

    def fake_post(url, json=None, headers=None, timeout=None):
        calls.append({"url": url, "json": json, "headers": headers})
        return _FakeResponse(status_code=201)

    monkeypatch.setattr(target.requests, "post", fake_post)

    rows = [{"pnu": str(i)} for i in range(1500)]
    sent = target.upsert_batch("https://x.supabase.co", {"apikey": "k"}, "parcel", rows)

    assert sent == 1500
    assert len(calls) == 2
    assert [len(c["json"]) for c in calls] == [1000, 500]
    assert calls[0]["url"] == "https://x.supabase.co/rest/v1/parcel"
    assert calls[0]["headers"]["Prefer"] == "resolution=merge-duplicates,return=minimal"


def test_upsert_batch_raises_on_http_error(monkeypatch):
    monkeypatch.setattr(
        target.requests, "post",
        lambda url, json=None, headers=None, timeout=None: _FakeResponse(400, "bad"),
    )
    with pytest.raises(RuntimeError, match="upsert 실패"):
        target.upsert_batch("https://x.supabase.co", {"apikey": "k"}, "parcel", [{"pnu": "1"}])


# ── 8.1 재시도 (결함 1 — docs/decisions/0005 §[A] 결정 2) ────────────────────
# ⚠️ 아래 테스트들은 고치기 전 코드(재시도 없이 즉시 예외)로 되돌리면 전부
# 빨간불이 된다: 실패 응답이 1번만 오고(calls == 1) 재시도가 없으므로 성공
# 케이스는 애초에 성공하지 못하고, "재시도 N회 소진" 문구도 없다.


def test_upsert_batch_5xx는_재시도_후_성공한다(monkeypatch):
    responses = [_FakeResponse(503, "unavailable"), _FakeResponse(201, "ok")]
    calls = []

    def fake_post(url, json=None, headers=None, timeout=None):
        calls.append(url)
        return responses.pop(0)

    monkeypatch.setattr(target.requests, "post", fake_post)
    sleeps = []
    sent = target.upsert_batch(
        "https://x.supabase.co", {"apikey": "k"}, "parcel", [{"pnu": "1"}],
        sleep=sleeps.append,
    )
    assert sent == 1
    assert len(calls) == 2                # 1회 실패 + 1회 성공
    assert sleeps == [2]                  # 지수 백오프 밑값 2초(1회차 대기)


def test_upsert_batch_네트워크_오류는_재시도_후_성공한다(monkeypatch):
    state = {"n": 0}

    def fake_post(url, json=None, headers=None, timeout=None):
        state["n"] += 1
        if state["n"] == 1:
            raise target.requests.exceptions.ConnectionError("boom")
        return _FakeResponse(201, "ok")

    monkeypatch.setattr(target.requests, "post", fake_post)
    sent = target.upsert_batch(
        "https://x.supabase.co", {"apikey": "k"}, "parcel", [{"pnu": "1"}],
        sleep=lambda s: None,
    )
    assert sent == 1
    assert state["n"] == 2


def test_upsert_batch_5xx_재시도_소진하면_예외(monkeypatch):
    monkeypatch.setattr(
        target.requests, "post",
        lambda url, json=None, headers=None, timeout=None: _FakeResponse(500, "boom"),
    )
    sleeps = []
    with pytest.raises(RuntimeError, match="재시도 3회 소진"):
        target.upsert_batch(
            "https://x.supabase.co", {"apikey": "k"}, "parcel", [{"pnu": "1"}],
            sleep=sleeps.append,
        )
    assert sleeps == [2, 4]               # 지수 백오프: 2초, 4초 (총 3회 시도)


def test_upsert_batch_4xx는_재시도_없이_즉시_실패(monkeypatch):
    calls = []

    def fake_post(url, json=None, headers=None, timeout=None):
        calls.append(url)
        return _FakeResponse(400, "bad")

    monkeypatch.setattr(target.requests, "post", fake_post)
    with pytest.raises(RuntimeError, match="upsert 실패"):
        target.upsert_batch(
            "https://x.supabase.co", {"apikey": "k"}, "parcel", [{"pnu": "1"}],
            sleep=lambda s: None,
        )
    assert len(calls) == 1                # 재시도 없음 — 요청 자체가 잘못된 것


def test_upsert_batch_unit_business_uses_ignore_duplicates(monkeypatch):
    # unit_business는 append-only 불변식(schema.sql "절대 UPDATE/DELETE 하지
    # 않는다") — 재실행 시 기존 분기 스냅샷 행을 덮어쓰면 안 되므로
    # resolution=ignore-duplicates(ON CONFLICT DO NOTHING)를 써야 한다.
    # parcel의 merge-duplicates와 혼용 금지.
    calls = []

    def fake_post(url, json=None, headers=None, timeout=None):
        calls.append(headers)
        return _FakeResponse(status_code=201)

    monkeypatch.setattr(target.requests, "post", fake_post)
    target.upsert_batch("https://x.supabase.co", {"apikey": "k"}, "unit_business", [{"biz_no": "1"}])

    assert calls[0]["Prefer"] == "resolution=ignore-duplicates,return=minimal"


def test_upsert_batch_parcel_still_uses_merge_duplicates(monkeypatch):
    calls = []

    def fake_post(url, json=None, headers=None, timeout=None):
        calls.append(headers)
        return _FakeResponse(status_code=201)

    monkeypatch.setattr(target.requests, "post", fake_post)
    target.upsert_batch("https://x.supabase.co", {"apikey": "k"}, "parcel", [{"pnu": "1"}])

    assert calls[0]["Prefer"] == "resolution=merge-duplicates,return=minimal"


def test_upsert_batch_unknown_table_raises():
    with pytest.raises(ValueError, match="TABLE_UPSERT_RESOLUTION"):
        target.upsert_batch("https://x.supabase.co", {"apikey": "k"}, "이상한_테이블", [{"x": 1}])


def test_rest_count_parses_content_range(monkeypatch):
    def fake_head(url, headers=None, timeout=None):
        return _FakeResponse(206, headers={"Content-Range": "0-999/12345"})

    monkeypatch.setattr(target.requests, "head", fake_head)
    n = target.rest_count("https://x.supabase.co", {"apikey": "k"}, "parcel", "select=pnu")
    assert n == 12345


def test_rest_count_raises_on_bad_status(monkeypatch):
    monkeypatch.setattr(
        target.requests, "head",
        lambda url, headers=None, timeout=None: _FakeResponse(404, "not found"),
    )
    with pytest.raises(RuntimeError, match="count 조회 실패"):
        target.rest_count("https://x.supabase.co", {"apikey": "k"}, "parcel", "select=pnu")


def test_rest_count_network_error_hides_the_url(monkeypatch):
    """끝에서 연결이 끊겨도 트레이스백이 아니라 RuntimeError — 주소는 안 싣는다."""
    def boom(*a, **k):
        raise target.requests.ConnectionError("https://x.supabase.co/rest/v1 refused")
    monkeypatch.setattr(target.requests, "head", boom)
    with pytest.raises(RuntimeError) as e:
        target.rest_count("https://x.supabase.co", {}, "parcel", "select=pnu")
    assert "ConnectionError" in str(e.value) and "supabase.co" not in str(e.value)


# ── 8.4 direct_count (직통 연결 — 전국 모드의 점포 세기) ─────────────────────

_SECRETS = ("db.secret-host.example", "secret_user", "secret-pw")
_PSQL_ERROR = subprocess.CalledProcessError(
    2, ["psql", "-h", _SECRETS[0], "-U", _SECRETS[1]],
    output=b'connection to server at "db.secret-host.example" failed for user "secret_user"')


def test_direct_count_reads_one_number(monkeypatch):
    monkeypatch.setattr(target.publish_snapshot, "query_one", lambda sql: "2753778")
    assert target.direct_count("select count(*) from unit_business;") == 2753778


@pytest.mark.parametrize("error, want", [
    (_PSQL_ERROR, "psql 종료코드 2"),
    (FileNotFoundError(2, "secret-pw"), "FileNotFoundError"),
    (ValueError("Port could not be cast to integer value as 'secret-pw'"), "ValueError"),
], ids=["연결실패", "psql없음", "주소모양이상"])
def test_direct_count_failures_hide_the_connection(monkeypatch, error, want):
    def boom(sql):
        raise error
    monkeypatch.setattr(target.publish_snapshot, "query_one", boom)
    with pytest.raises(RuntimeError) as e:
        target.direct_count("select 1;")
    assert want in str(e.value)
    assert not [s for s in _SECRETS if s in str(e.value)]
    assert e.value.__cause__ is None and e.value.__suppress_context__, "원래 예외를 달고 가면 트레이스백에 주소가 찍힌다"


@pytest.mark.parametrize("answer", ["", "WARNING: x\n1", "abc"])
def test_direct_count_refuses_an_answer_that_is_not_a_number(monkeypatch, answer):
    monkeypatch.setattr(target.publish_snapshot, "query_one", lambda sql: answer)
    with pytest.raises(RuntimeError, match="수가 아닙니다"):
        target.direct_count("select 1;")


# ── 8.5 parse_args ───────────────────────────────────────────────────────────


def test_parse_args_defaults_and_overrides():
    opts = target.parse_args([])
    assert opts["dir"] == target.DEFAULT_DATA_DIR
    assert opts["sigungu_code"] == target.DEFAULT_SIGUNGU_CODE
    assert opts["dry_run"] is False

    opts2 = target.parse_args(["--dir", "X", "--snapshot-ym", "202606", "--dry-run"])
    assert opts2["dir"] == "X"
    assert opts2["snapshot_ym"] == "202606"
    assert opts2["dry_run"] is True


def test_parse_args_missing_value():
    with pytest.raises(ValueError, match="뒤에 값이 필요"):
        target.parse_args(["--dir"])


def test_parse_args_rejects_unknown_flag_like_help():
    """--help 를 조용히 무시하면 dry_run=False 인 실제 실행이 되어버린다(2026-08-08 실사고)."""
    with pytest.raises(ValueError, match="알 수 없는 인자"):
        target.parse_args(["--help"])


def test_parse_args_rejects_typo_does_not_silently_set_dry_run():
    """--dryrun(오타)이 --dry-run으로 조용히 넘어가면 실제 실행이 되어버린다."""
    with pytest.raises(ValueError, match="알 수 없는 인자"):
        target.parse_args(["--dryrun"])


# ── 9. main() 통합 동작 (RuntimeError 래핑·--snapshot-ym 검증·REST 교차검증) ──


def test_main_invalid_snapshot_ym_returns_2(tmp_path, monkeypatch):
    write_csv(tmp_path, "아무거나.csv", [make_row()])
    monkeypatch.setattr(
        sys, "argv",
        ["prog", "--dir", str(tmp_path), "--snapshot-ym", "2026-03", "--dry-run"],
    )
    assert target.main() == 2


def test_main_wraps_scan_and_build_runtime_error_returns_1(tmp_path, monkeypatch):
    write_csv(tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_202603.csv", [make_row()])
    monkeypatch.setattr(sys, "argv", ["prog", "--dir", str(tmp_path)])
    # 연결 정보 확인이 스캔보다 앞으로 옮겨졌다(긴 스캔 뒤에 .env 없어 실패하는 낭비 방지)
    # — 이 테스트가 실제 .env 를 읽지 않도록 흉내낸다.
    monkeypatch.setattr(target, "get_supabase_config", lambda: ("https://x.supabase.co", "key"))
    # parcel baseline 측정도 연결 확인 직후·스캔 전으로 옮겨졌다 — 실제 네트워크를
    # 타지 않도록 흉내낸다(F1: 누적 parcel 테이블 baseline).
    monkeypatch.setattr(target, "rest_count", lambda base_url, headers, table, query: 0)

    def boom(data_dir, sigungu_code, snapshot_ym, on_file_done=None):
        raise RuntimeError("스캔 실패 테스트")

    monkeypatch.setattr(target, "scan_and_build", boom)
    assert target.main() == 1


def test_main_unit_business_cross_check_uses_sigungu_filter_and_returns_1_on_mismatch(
    tmp_path, monkeypatch,
):
    write_csv(
        tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_202603.csv",
        [make_row(상가업소번호="M1", 시군구코드="11680", 지번코드="1168010100108230004")],
    )
    monkeypatch.setattr(sys, "argv", ["prog", "--dir", str(tmp_path), "--sigungu-code", "11680"])
    monkeypatch.setattr(target, "get_supabase_config", lambda: ("https://x.supabase.co", "key"))
    monkeypatch.setattr(
        target, "upsert_batch",
        lambda base_url, headers, table, rows, batch_size=target.BATCH_SIZE: len(rows),
    )

    queries = {}

    def fake_rest_count(base_url, headers, table, query):
        queries[table] = query
        if table == "parcel":
            return 1  # would-upsert와 일치
        return 999  # unit_business는 의도적으로 불일치시켜 MEDIUM-1 회귀 확인

    monkeypatch.setattr(target, "rest_count", fake_rest_count)

    assert target.main() == 1
    assert "pnu=like.11680" in queries["unit_business"]
    assert "snapshot_ym=eq.202603" in queries["unit_business"]


def test_main_parcel_cross_check_survives_prior_quarter_rows_in_cumulative_table(
    tmp_path, monkeypatch,
):
    """★ F1 회귀 가드 — parcel은 분기 축 없는 누적 테이블(schema.sql: snapshot_ym
    컬럼 없음)이라, 이전 분기·이전 시군구가 남긴 행 때문에 적재 후 총행수가
    이번 스캔 고유 PNU 수보다 커지는 게 정상이다. 예전 코드
    (parcel_count == result['parcel_count'] 단순 등호)는 이 상황에서 적재가
    성공했는데도 거짓 불일치로 return 1을 냈다. 새 코드는 baseline(적재 전
    카운트)을 미리 재서 증가분만 비교하므로 return 0이어야 한다.
    """
    write_csv(
        tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_202603.csv",
        [make_row(상가업소번호="M1", 시군구코드="11680", 지번코드="1168010100108230004")],
    )
    monkeypatch.setattr(sys, "argv", ["prog", "--dir", str(tmp_path), "--sigungu-code", "11680"])
    monkeypatch.setattr(target, "get_supabase_config", lambda: ("https://x.supabase.co", "key"))
    monkeypatch.setattr(
        target, "upsert_batch",
        lambda base_url, headers, table, rows, batch_size=target.BATCH_SIZE: len(rows),
    )

    # parcel 테이블에는 이전 분기(예: 201512 백필)가 남긴 행 5개가 이미 있다고
    # 가정한다 — baseline(적재 전) 5, 적재 후 6(이번 스캔 신규 PNU 1개 추가).
    # 옛 등호 비교라면 6 != result['parcel_count'](1)이라 불일치로 판정됐을 상황.
    parcel_calls = []

    def fake_rest_count(base_url, headers, table, query):
        if table == "parcel":
            parcel_calls.append(query)
            return 5 if len(parcel_calls) == 1 else 6
        return 1  # unit_business는 유효 PNU 1건과 일치

    monkeypatch.setattr(target, "rest_count", fake_rest_count)

    assert target.main() == 0
    assert len(parcel_calls) == 2  # baseline 1회 + 적재 후 최종 교차검증 1회


# ── 분기 표지 RPC (2026-10-07a · 결정 0035) ─────────────────────────────────
#
# 전국 적재 + 교차검증 일치 + 실제 실행일 때만 끝에 `rpc/mark_snapshot_loaded` 를 부른다.
# 시도·시군구 모드에서 '다 들어온 분기'를 적으면 post_load 가 그 반쪽을 화면에 올린다.


@pytest.mark.parametrize("prefixes,dry_run,want", [
    ((), False, True),            # 전국 · 실제 실행 → 적는다
    ((), True, False),            # 전국이어도 미리보기면 안 적는다
    (("11", "30"), False, False),  # 서울+대전만 — 반쪽이라 안 적는다
    (("11680",), False, False),
])
def test_should_mark_loaded(prefixes, dry_run, want):
    assert target.should_mark_loaded(prefixes, dry_run) is want


class _Resp:
    def __init__(self, status, body=None, text=""):
        self.status_code = status
        self._body = body
        self.text = text

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


def test_mark_snapshot_loaded_posts_the_rpc_with_service_headers():
    seen = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        seen.update(url=url, json=json, headers=headers, timeout=timeout)
        return _Resp(200, {"loaded_ym": "202609", "published_ym": "202606", "id": 1})

    ok, body = target.mark_snapshot_loaded(
        "https://x.supabase.co", {"apikey": "k", "Authorization": "Bearer k"},
        "202609", 2800000, post=fake_post)
    assert ok is True and body["loaded_ym"] == "202609"
    assert seen["url"] == "https://x.supabase.co/rest/v1/rpc/mark_snapshot_loaded"
    assert seen["json"] == {"p_ym": "202609", "p_rows": 2800000}
    assert seen["headers"]["Content-Type"] == "application/json"
    assert seen["headers"]["Authorization"] == "Bearer k"


@pytest.mark.parametrize("resp,want_in", [
    (_Resp(403, text='{"message":"permission denied for function mark_snapshot_loaded"}'), "HTTP 403"),
    (_Resp(400, text='{"message":"점포 표에 202609 분기 행이 없습니다"}'), "HTTP 400"),
])
def test_mark_snapshot_loaded_reports_failure(resp, want_in):
    ok, why = target.mark_snapshot_loaded(
        "https://x.supabase.co", {"apikey": "k"}, "202609", 1, post=lambda *a, **k: resp)
    assert ok is False and want_in in why


def test_mark_snapshot_loaded_network_error_is_a_failure_without_the_url():
    def boom(*a, **k):
        raise target.requests.ConnectionError("https://x.supabase.co/rest/v1/rpc … refused")
    ok, why = target.mark_snapshot_loaded("https://x.supabase.co", {}, "202609", 1, post=boom)
    assert ok is False and "ConnectionError" in why and "supabase.co" not in why


def test_mark_snapshot_loaded_2xx_without_json_is_still_ok():
    ok, body = target.mark_snapshot_loaded(
        "https://x.supabase.co", {}, "202609", 1, post=lambda *a, **k: _Resp(204))
    assert ok is True and body == {}


def _all_mode(tmp_path, monkeypatch, sigungu="all", ym="202603", oldest=None):
    """전국(또는 시군구) 모드 main 한 벌. oldest = 사전 점검이 읽을 점포 표 가장 옛 분기
    (None = 점포 표 비었음 → 사전 점검 건너뜀 · 기존 시험들의 길)."""
    write_csv(
        tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_{}.csv".format(ym),
        [make_row(상가업소번호="M1", 시군구코드="11680", 지번코드="1168010100108230004")],
    )
    monkeypatch.setattr(target, "oldest_snapshot_ym", lambda base_url, headers, get=None: oldest)
    monkeypatch.setattr(sys, "argv", ["prog", "--dir", str(tmp_path), "--sigungu-code", sigungu])
    monkeypatch.setattr(target, "get_supabase_config", lambda: ("https://x.supabase.co", "key"))
    monkeypatch.setattr(
        target, "upsert_batch",
        lambda base_url, headers, table, rows, batch_size=target.BATCH_SIZE: len(rows),
    )
    counts = {"parcel": [0, 1]}
    monkeypatch.setattr(target, "rest_count",
                        lambda base_url, headers, table, query: counts[table].pop(0))
    # 전국 모드의 점포 세기는 직통 연결 — 1줄 · 적재 직후 null 0(그 갈래는 아래 2-2c 시험들이 본다).
    # 시군구 모드는 직통 연결을 안 쓴다 — 가짜를 안 깔아 두면 쓰는 순간 _no_real_psql 이 잡는다.
    if sigungu == "all":
        _fake_direct(monkeypatch)
    # 시험 폴더의 시·도 파일은 1개 — 그 1개를 '전국 전부'로 본다(관문 자체는 아래 시험들이 본다).
    monkeypatch.setattr(target, "EXPECTED_SIDO_FILES", 1)


def test_main_all_mode_marks_the_flag_after_cross_check(tmp_path, monkeypatch, capsys):
    _all_mode(tmp_path, monkeypatch)
    calls = []
    monkeypatch.setattr(
        target, "mark_snapshot_loaded",
        lambda base_url, headers, ym, rows: calls.append((ym, rows))
        or (True, {"loaded_ym": ym, "published_ym": "202512"}))
    assert target.main() == 0
    assert calls == [("202603", 1)]   # p_rows = REST 교차검증이 센 그 분기 행 수
    out = capsys.readouterr().out
    assert "다 들어온 분기 202603" in out and "post_load.py" in out


@pytest.mark.parametrize("error", [
    SystemExit("SANGGA_DATABASE_URL 이 .env 에 없습니다."), _PSQL_ERROR, FileNotFoundError(2, "secret-pw"),
], ids=["주소없음", "연결실패", "psql없음"])
def test_main_all_mode_stops_before_any_upsert_without_direct_connection(
        tmp_path, monkeypatch, capsys, error):
    """2시간 넣은 뒤가 아니라 첫 upsert 전에 안다 · 접속 정보는 안 찍는다."""
    _all_mode(tmp_path, monkeypatch)

    def boom(sql):
        raise error
    monkeypatch.setattr(target.publish_snapshot, "query_one", boom)
    monkeypatch.setattr(target, "upsert_batch",
                        lambda *a, **k: pytest.fail("직통 연결이 안 되는데 적재했습니다"))
    assert target.main() == 1
    got = capsys.readouterr()
    assert "[에러] 직통 연결(SANGGA_DATABASE_URL) 확인 실패" in got.out
    assert "아무것도 안 넣었습니다" in got.out and "스캔 시작" not in got.out
    assert not [s for s in _SECRETS if s in got.out + got.err]


@pytest.mark.parametrize("broken, message", [
    ("rows", "[에러] 교차 확인 실패"), ("nulls", "[에러] 적재 직후 확인"),
])
def test_main_all_mode_count_failure_at_the_end_is_not_a_traceback(
        tmp_path, monkeypatch, capsys, broken, message):
    _all_mode(tmp_path, monkeypatch)
    _fake_direct(monkeypatch, **{broken: _PSQL_ERROR})
    monkeypatch.setattr(target, "mark_snapshot_loaded",
                        lambda *a, **k: pytest.fail("못 셌는데 표지를 적었습니다"))
    assert target.main() == 1
    got = capsys.readouterr()
    assert message in got.out and "표지는 안 올렸습니다" in got.out and "psql 종료코드 2" in got.out
    assert not [s for s in _SECRETS if s in got.out + got.err]


def test_main_all_mode_rpc_failure_returns_1_and_says_how_to_fix(tmp_path, monkeypatch, capsys):
    _all_mode(tmp_path, monkeypatch)
    monkeypatch.setattr(target, "mark_snapshot_loaded", lambda *a, **k: (False, "HTTP 403 x"))
    assert target.main() == 1
    # ⛔ --ym 이 아니라 --loaded — --ym 은 보여 주는 분기까지 바로 바꿔 post_load 의 굽기·확인을 건너뛴다.
    out = capsys.readouterr().out
    assert "python scripts/publish_snapshot.py --loaded 202603" in out
    assert "--ym" not in out


# ── 빠진 시·도 파일이 있으면 '다 들어왔다'로 적지 않는다 (2026-10-07 적대 검사관 🟠①) ──


def test_expected_sido_files_is_the_measured_folder_count():
    """2026-10-07 실측 data/raw/sangkwon_202606/ csv 16개(광주+전남 통합 뒤)."""
    assert target.EXPECTED_SIDO_FILES == 16


def test_missing_for_mark_cases():
    ok = {"skipped_files": [], "per_file": [("a", 1), ("b", 2)], "files_total": 2}
    assert target.missing_for_mark(ok, expected=2) == []
    skipped = {"skipped_files": [("b.csv", "빈 파일")], "per_file": [("a", 1), ("b.csv", 0)],
               "files_total": 2}
    assert target.missing_for_mark(skipped, expected=2) == ["b.csv (빈 파일)"]
    short = {"skipped_files": [], "per_file": [("a", 1)], "files_total": 1}
    assert len(target.missing_for_mark(short, expected=2)) == 1
    assert "기대 2" in target.missing_for_mark(short, expected=2)[0]


def test_main_all_mode_skipped_file_never_marks_the_flag(tmp_path, monkeypatch, capsys):
    _all_mode(tmp_path, monkeypatch)
    (tmp_path / "소상공인시장진흥공단_상가(상권)정보_경기_202603.csv").write_bytes(b"")
    monkeypatch.setattr(target, "EXPECTED_SIDO_FILES", 2)
    monkeypatch.setattr(target, "mark_snapshot_loaded",
                        lambda *a, **k: pytest.fail("빠진 파일이 있는데 표지를 적었습니다"))
    assert target.main() == 1
    out = capsys.readouterr().out
    assert "표지는 안 올렸습니다 — 빠진 파일 1개" in out and "경기_202603.csv" in out
    assert "python scripts/publish_snapshot.py --loaded 202603" in out


def test_main_all_mode_too_few_files_never_marks_the_flag(tmp_path, monkeypatch, capsys):
    _all_mode(tmp_path, monkeypatch)
    monkeypatch.setattr(target, "EXPECTED_SIDO_FILES", 2)   # 폴더엔 1개뿐 — 시·도 하나가 통째로 없다
    monkeypatch.setattr(target, "mark_snapshot_loaded",
                        lambda *a, **k: pytest.fail("시·도 파일이 모자란데 표지를 적었습니다"))
    assert target.main() == 1
    out = capsys.readouterr().out
    assert "표지는 안 올렸습니다" in out and "처리 1 · 폴더 1 · 기대 2" in out


def test_main_sigungu_mode_never_marks_the_flag(tmp_path, monkeypatch, capsys):
    _all_mode(tmp_path, monkeypatch, sigungu="11680")
    monkeypatch.setattr(target, "rest_count", lambda base_url, headers, table, query: 1)
    monkeypatch.setattr(target, "mark_snapshot_loaded",
                        lambda *a, **k: pytest.fail("시군구 모드가 표지를 적었습니다"))
    assert target.main() == 0
    assert "표지는 안 올렸습니다(전국 적재가 아니라서)" in capsys.readouterr().out


def test_main_cross_check_mismatch_never_marks_the_flag(tmp_path, monkeypatch):
    _all_mode(tmp_path, monkeypatch)
    monkeypatch.setattr(target, "rest_count",
                        lambda base_url, headers, table, query: 0)
    _fake_direct(monkeypatch, rows=99)
    monkeypatch.setattr(target, "mark_snapshot_loaded",
                        lambda *a, **k: pytest.fail("교차검증 불일치인데 표지를 적었습니다"))
    assert target.main() == 1



# ── 표지 사전 점검 · 옛 분기 재적재 (2026-10-07 (2) — 결정 0035 노란 지적 A·B) ──────────
#
# A: 전국 + 실제 실행이면 첫 upsert **전에** 표지 RPC 를 '무변화'로 한 번 불러 본다(점포 표 가장 옛 분기를
#    p_ym 으로 — RPC 는 loaded_ym 이하를 받으면 아무것도 안 바꾼다). 실패면 적재 전에 exit 1.
# B: 이번 분기 <= 사전 점검의 loaded_ym 이면 파일 수 관문·RPC 를 건너뛰고 exit 0(옛 분기 시·도 파일 수가 달라 오경보).


class _GetResp:
    def __init__(self, status, body=None, text=""):
        self.status_code = status
        self._body = body
        self.text = text

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


def test_precheck_real_functions_call_the_oldest_quarter_then_the_rpc():
    """진짜 oldest_snapshot_ym + 진짜 mark_snapshot_loaded — 가장 낮은 HTTP 경계(get·post)만 가짜."""
    seen = []

    def fake_get(url, headers=None, timeout=None):
        seen.append(("GET", url, headers))
        return _GetResp(200, [{"snapshot_ym": "202603"}])

    def fake_post(url, json=None, headers=None, timeout=None):
        seen.append(("POST", url, json))
        return _GetResp(200, {"id": 1, "loaded_ym": "202606", "published_ym": "202606"})

    headers = {"apikey": "k", "Authorization": "Bearer k"}
    got = target.precheck_flag("https://x.supabase.co", headers, get=fake_get, post=fake_post)
    assert got == "202606"
    assert seen[0] == ("GET", "https://x.supabase.co/rest/v1/unit_business"
                       "?select=snapshot_ym&order=snapshot_ym.asc&limit=1", headers)
    # 고른 값 = 가장 옛 분기(무변화 호출) · 행 수는 None(만에 하나 올라가도 거짓 행 수를 안 적는다)
    assert seen[1] == ("POST", "https://x.supabase.co/rest/v1/rpc/mark_snapshot_loaded",
                       {"p_ym": "202603", "p_rows": None})
    assert len(seen) == 2


@pytest.mark.parametrize("resp", [
    _GetResp(500, text="boom"),               # HTTP 오류
    _GetResp(200, [{"snapshot_ym": "2026"}]),  # 분기 모양이 다름
    _GetResp(200, {"message": "x"}),           # 목록이 아님
    _GetResp(200, None),                       # JSON 이 아님
], ids=["http오류", "분기모양", "목록아님", "json아님"])
def test_oldest_snapshot_ym_failures_raise(resp):
    with pytest.raises(RuntimeError):
        target.oldest_snapshot_ym("https://x.supabase.co", {}, get=lambda *a, **k: resp)


def test_oldest_snapshot_ym_empty_table_is_none():
    assert target.oldest_snapshot_ym("https://x.supabase.co", {},
                                     get=lambda *a, **k: _GetResp(200, [])) is None


def test_oldest_snapshot_ym_network_error_hides_the_url():
    def boom(*a, **k):
        raise target.requests.ConnectionError("https://x.supabase.co/rest/v1 refused")
    with pytest.raises(RuntimeError) as e:
        target.oldest_snapshot_ym("https://x.supabase.co", {}, get=boom)
    assert "ConnectionError" in str(e.value) and "supabase.co" not in str(e.value)


def _never_upsert(monkeypatch):
    monkeypatch.setattr(target, "upsert_batch",
                        lambda *a, **k: pytest.fail("사전 점검이 실패했는데 적재했습니다"))


def test_main_precheck_ok_prints_the_flag_then_marks_a_new_quarter(tmp_path, monkeypatch, capsys):
    _all_mode(tmp_path, monkeypatch, ym="202609", oldest="202603")
    calls = []

    def fake_mark(base_url, headers, ym, rows):
        calls.append((ym, rows))
        if ym == "202603":   # 사전 점검 — 무변화
            return True, {"loaded_ym": "202606", "published_ym": "202606"}
        return True, {"loaded_ym": ym, "published_ym": "202606"}

    monkeypatch.setattr(target, "mark_snapshot_loaded", fake_mark)
    assert target.main() == 0
    assert calls == [("202603", None), ("202609", 1)]
    out = capsys.readouterr().out
    assert "표지 사전 점검: 다 들어온 분기 202606 · 보여 주는 분기 202606" in out
    assert out.index("표지 사전 점검") < out.index("스캔 시작"), "사전 점검은 스캔·적재 전에"
    assert "다 들어온 분기 202609" in out


@pytest.mark.parametrize("answer", [
    (False, "HTTP 404 PGRST202"),                       # RPC 가 안 된다
    (True, {}),                                         # 2xx 인데 표지가 안 왔다
    (True, {"loaded_ym": "202606"}),                    # 칸 하나 빠짐
    (True, {"loaded_ym": "2026Q2", "published_ym": "202606"}),
], ids=["rpc실패", "빈응답", "칸빠짐", "모양이상"])
def test_main_precheck_failure_stops_before_any_upsert(tmp_path, monkeypatch, capsys, answer):
    _all_mode(tmp_path, monkeypatch, ym="202609", oldest="202603")
    _never_upsert(monkeypatch)
    monkeypatch.setattr(target, "mark_snapshot_loaded", lambda *a, **k: answer)
    assert target.main() == 1
    out = capsys.readouterr().out
    assert "[에러] 표지 사전 점검 실패 — 적재 전에 멈춥니다" in out
    assert "스캔 시작" not in out


def test_main_precheck_oldest_lookup_failure_stops_before_any_upsert(tmp_path, monkeypatch, capsys):
    _all_mode(tmp_path, monkeypatch, ym="202609")
    _never_upsert(monkeypatch)

    def boom(base_url, headers, get=None):
        raise RuntimeError("점포 표 가장 옛 분기 조회 실패 (HTTP 401): x")
    monkeypatch.setattr(target, "oldest_snapshot_ym", boom)
    monkeypatch.setattr(target, "mark_snapshot_loaded",
                        lambda *a, **k: pytest.fail("옛 분기를 못 읽었는데 RPC 를 불렀습니다"))
    assert target.main() == 1
    assert "[에러] 표지 사전 점검 실패" in capsys.readouterr().out


def test_main_precheck_empty_table_warns_and_continues(tmp_path, monkeypatch, capsys):
    _all_mode(tmp_path, monkeypatch, ym="202609", oldest=None)
    calls = []
    monkeypatch.setattr(target, "mark_snapshot_loaded",
                        lambda base_url, headers, ym, rows: calls.append(ym)
                        or (True, {"loaded_ym": ym, "published_ym": "202606"}))
    assert target.main() == 0
    assert calls == ["202609"], "사전 점검은 건너뛰고 끝 단계만 부른다"
    assert "[주의] 점포 표가 비어 표지 사전 점검을 건너뜁니다" in capsys.readouterr().out


def test_main_dry_run_and_sigungu_mode_skip_the_precheck(tmp_path, monkeypatch):
    _all_mode(tmp_path, monkeypatch, sigungu="11680", oldest="202603")
    monkeypatch.setattr(target, "rest_count", lambda base_url, headers, table, query: 1)
    monkeypatch.setattr(target, "oldest_snapshot_ym",
                        lambda *a, **k: pytest.fail("시군구 모드가 표지 사전 점검을 했습니다"))
    monkeypatch.setattr(target, "mark_snapshot_loaded",
                        lambda *a, **k: pytest.fail("시군구 모드가 표지 RPC 를 불렀습니다"))
    assert target.main() == 0
    # dry-run(전국) — '쓰기 함수 호출 0' 약속: 연결 설정조차 안 읽는다(사전 점검도 없다)
    monkeypatch.setattr(sys, "argv", ["prog", "--dir", str(tmp_path), "--sigungu-code", "all", "--dry-run"])
    monkeypatch.setattr(target, "get_supabase_config",
                        lambda: pytest.fail("dry-run 이 Supabase 에 연결했습니다"))
    assert target.main() == 0


@pytest.mark.parametrize("ym", ["201512", "202606"], ids=["옛분기", "같은분기"])
def test_main_old_or_same_quarter_skips_the_file_gate_and_rpc(tmp_path, monkeypatch, capsys, ym):
    """B: 옛 분기 전국 재적재(201512 — 시·도 파일 18개)는 파일 수 관문 16 에 걸리던 오경보 → exit 0."""
    _all_mode(tmp_path, monkeypatch, ym=ym, oldest="201512")
    monkeypatch.setattr(target, "EXPECTED_SIDO_FILES", 16)   # 폴더엔 1개 — 관문이 돌면 exit 1 이다
    calls = []
    monkeypatch.setattr(target, "mark_snapshot_loaded",
                        lambda base_url, headers, p_ym, rows: calls.append(p_ym)
                        or (True, {"loaded_ym": "202606", "published_ym": "202606"}))
    assert target.main() == 0
    assert calls == ["201512"], "끝 단계 RPC 는 안 부른다(사전 점검 한 번뿐)"
    out = capsys.readouterr().out
    assert "표지는 그대로입니다 — {} 은 다 들어온 분기 202606 와 같거나 옛 분기라".format(ym) in out
    assert "빠진 파일" not in out


def test_main_new_quarter_still_goes_through_the_file_gate(tmp_path, monkeypatch, capsys):
    """B 음성: 새 분기(202609 > loaded 202606)는 지금처럼 관문 16 → 빠지면 exit 1."""
    _all_mode(tmp_path, monkeypatch, ym="202609", oldest="202603")
    monkeypatch.setattr(target, "EXPECTED_SIDO_FILES", 16)
    calls = []
    monkeypatch.setattr(target, "mark_snapshot_loaded",
                        lambda base_url, headers, p_ym, rows: calls.append(p_ym)
                        or (True, {"loaded_ym": "202606", "published_ym": "202606"}))
    assert target.main() == 1
    assert calls == ["202603"], "관문에 걸려 끝 단계 RPC 는 안 부른다"
    assert "처리 1 · 폴더 1 · 기대 16" in capsys.readouterr().out


# ── 물결 2-2c — 지하인데 층 모름(floor_basement_unknown) · 적재 전 관문 · 적재 직후 null 확인 ──


def test_build_unit_business_record_basement_flag_is_always_a_bool():
    idx = target.build_col_index(HEADER, "t.csv")
    for raw, want in (("지", True), (" 지 ", True), ("지하", True),
                      ("3층", False), ("", False), ("지1", False), ("B", False)):
        rec = target.build_unit_business_record(
            make_row(층정보=raw), idx, "202609", target.normalize_floor(raw))
        assert rec["floor_basement_unknown"] is want, raw   # null 이 아니라 늘 true/false
        if want:
            assert rec["floor_no"] is None, "층 번호는 지어내지 않는다(DB 제약 chk_ub_basement_unknown)"


def _basement_rows():
    """서울 '지' 2 · 서울 지하1층 1 · 서울 '지1' 1 · 대전 '지' 1 · 대전 3층 1."""
    return [
        make_row(상가업소번호="S1", 시군구코드="11680", 층정보="지"),
        make_row(상가업소번호="S2", 시군구코드="11680", 층정보=" 지 "),
        make_row(상가업소번호="S3", 시군구코드="11680", 층정보="지하1층"),
        make_row(상가업소번호="S4", 시군구코드="11680", 층정보="지1"),
        make_row(상가업소번호="D1", 시군구코드="30140", 지번코드="3014010100100010000", 층정보="지"),
        make_row(상가업소번호="D2", 시군구코드="30140", 지번코드="3014010100100020000", 층정보="3층"),
    ]


def test_scan_and_build_counts_the_basement_gate_per_sido(tmp_path):
    write_csv(tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_202609.csv", _basement_rows())
    result = target.scan_and_build(str(tmp_path), "all", "202609")
    assert result["basement_flag_by_sido"] == {"11": 2, "30": 1}
    assert result["raw_ji_by_sido"] == {"11": 2, "30": 1}
    assert target.basement_gate_rows(result) == [("11", 2, 2, True), ("30", 1, 1, True)]
    assert target.basement_gate_problems(result) == []
    flags = {r["biz_no"]: r["floor_basement_unknown"] for r in result["unit_business_records"]}
    assert flags == {"S1": True, "S2": True, "S3": False, "S4": False, "D1": True, "D2": False}


@pytest.mark.parametrize("fake", [
    lambda raw: False,                                    # 판정이 '지'를 놓친다
    lambda raw: str(raw or "").strip().startswith("지"),  # 판정이 '지1'·'지하1층'까지 넓어진다
], ids=["좁아짐", "넓어짐"])
def test_basement_gate_catches_a_swapped_judge(tmp_path, monkeypatch, fake):
    """양성 대조 — 판정 함수를 바꿔 끼우면 관문이 시·도를 짚는다."""
    write_csv(tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_202609.csv", _basement_rows())
    monkeypatch.setattr(target, "is_basement_without_number", fake)
    result = target.scan_and_build(str(tmp_path), "all", "202609")
    problems = target.basement_gate_problems(result)
    assert problems and any(p.startswith("서울(11)") for p in problems)


def test_basement_gate_rows_skip_zero_sido_and_label():
    result = {"basement_flag_by_sido": {"11": 1, "26": 0}, "raw_ji_by_sido": {"11": 2}}
    assert target.basement_gate_rows(result) == [("11", 1, 2, False)]
    assert target.basement_gate_problems(result) == ["서울(11) 칸 true 1 · 원본 '지' 2"]


def _gate_main(tmp_path, monkeypatch, args):
    write_csv(tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_202609.csv", _basement_rows())
    monkeypatch.setattr(sys, "argv", ["prog", "--dir", str(tmp_path)] + args)
    monkeypatch.setattr(target, "get_supabase_config", lambda: ("https://x.supabase.co", "key"))


def test_main_gate_mismatch_refuses_before_any_upsert(tmp_path, monkeypatch, capsys):
    _gate_main(tmp_path, monkeypatch, ["--sigungu-code", "11,30"])
    monkeypatch.setattr(target, "rest_count", lambda base_url, headers, table, query: 0)
    monkeypatch.setattr(target, "is_basement_without_number", lambda raw: False)
    monkeypatch.setattr(target, "upsert_batch",
                        lambda *a, **k: pytest.fail("관문이 불일치인데 적재했습니다"))
    assert target.main() == 1
    out = capsys.readouterr().out
    assert "[에러] 적재 전 관문 불일치 — 적재 전에 멈춥니다" in out
    assert "서울(11) 칸 true 0 · 원본 '지' 2" in out and "대전(30) 칸 true 0 · 원본 '지' 1" in out
    assert "스캔 시작" not in out


def test_main_gate_match_loads_bools_only(tmp_path, monkeypatch, capsys):
    _gate_main(tmp_path, monkeypatch, ["--sigungu-code", "11,30"])
    sent = []

    def fake_upsert(base_url, headers, table, rows, batch_size=target.BATCH_SIZE):
        if table == "unit_business":
            sent.extend(rows)
        return len(rows)

    monkeypatch.setattr(target, "upsert_batch", fake_upsert)
    counts = {"parcel": [0, 3], "unit_business": [6]}
    monkeypatch.setattr(target, "rest_count",
                        lambda base_url, headers, table, query: counts[table].pop(0))
    assert target.main() == 0
    assert len(sent) == 6 and all(r["floor_basement_unknown"] in (True, False) for r in sent)
    assert sum(r["floor_basement_unknown"] for r in sent) == 3
    out = capsys.readouterr().out
    assert out.index("적재 전 관문: 원본을 먼저 한 번 훑습니다") < out.index("스캔 시작")
    assert "합계 칸 true 3 · 원본 '지' 3  [통과]" in out


def test_main_dry_run_gate_mismatch_warns_and_exits_nonzero(tmp_path, monkeypatch, capsys):
    _gate_main(tmp_path, monkeypatch, ["--sigungu-code", "all", "--dry-run"])
    monkeypatch.setattr(target, "get_supabase_config",
                        lambda: pytest.fail("dry-run 이 Supabase 에 연결했습니다"))
    assert target.main() == 0          # 일치 — 지금처럼 0
    monkeypatch.setattr(target, "is_basement_without_number", lambda raw: False)
    assert target.main() == 1          # 불일치 — 경고 + 0 아님
    assert "[경고] 적재 전 관문 불일치" in capsys.readouterr().out


@pytest.mark.parametrize("changed", [True, False], ids=["사이에바뀜", "그대로"])
def test_main_gate_rechecked_after_the_real_scan(tmp_path, monkeypatch, capsys, changed):
    """적대 검사 🟡3 — 사전 관문 통과 뒤 원본이 바뀌어 본 스캔 관문이 어긋나면 교차검증·표지 전에 exit 1.

    '사이에바뀜': 본 스캔 직전 원본에 '지하' 행이 생긴다(판정 함수는 지하로 보고 원본 '지' 세기는 안 센다
    → 본 스캔 관문 불일치). '그대로'(양성 대조): 두 관문 다 통과 → 지금 흐름대로 교차검증·표지.
    """
    _all_mode(tmp_path, monkeypatch, ym="202609", oldest="202603")
    real_scan = target.scan_and_build
    scans = []

    def scan(*a, **k):
        scans.append(1)
        if changed and len(scans) == 2:   # 사전 스캔(1) 뒤 · 본 스캔(2) 직전에 원본이 바뀐다
            write_csv(tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_202609.csv", [
                make_row(상가업소번호="M1", 시군구코드="11680", 지번코드="1168010100108230004"),
                make_row(상가업소번호="M2", 시군구코드="11680", 지번코드="1168010100108230004", 층정보="지하"),
            ])
        return real_scan(*a, **k)

    monkeypatch.setattr(target, "scan_and_build", scan)
    counted = []
    counts = {"parcel": [0, 1]}
    monkeypatch.setattr(target, "rest_count",
                        lambda base_url, headers, table, query: counted.append(table) or counts[table].pop(0))
    asked = _fake_direct(monkeypatch)
    marks = []
    monkeypatch.setattr(target, "mark_snapshot_loaded",
                        lambda base_url, headers, p_ym, rows: marks.append(p_ym)
                        or (True, {"loaded_ym": "202606" if p_ym == "202603" else p_ym,
                                   "published_ym": "202606"}))
    out_rc = target.main()
    out = capsys.readouterr().out
    assert len(scans) == 2
    if changed:
        assert out_rc == 1
        assert "[에러] 본 스캔 관문 불일치 — 서울(11) 칸 true 1 · 원본 '지' 0" in out
        assert "본 스캔 도중 행은 이미 들어갔습니다 · 표지는 올리지 않습니다" in out
        assert counted == ["parcel"], "교차검증은 안 부른다(적재 전 기준값 한 번뿐)"
        assert asked == ["select 1;"], "직통 연결도 적재 전 확인 한 번뿐"
        assert marks == ["202603"], "표지 RPC 는 안 부른다(사전 점검 한 번뿐)"
        assert "교차 확인 중" not in out
    else:
        assert out_rc == 0
        assert "본 스캔 관문 불일치" not in out
        assert counted == ["parcel", "parcel"] and len(asked) == 3
        assert marks == ["202603", "202609"]


def test_basement_unknown_null_count_asks_one_quarter_only(monkeypatch):
    seen = _fake_direct(monkeypatch, nulls=7)
    assert target.basement_unknown_null_count("202609") == 7
    assert seen == ["select count(*) from unit_business where snapshot_ym = '202609' "
                    "and floor_basement_unknown is null;"]


@pytest.mark.parametrize("nulls, want", [(0, 0), (1, 1)], ids=["섞임없음", "섞임"])
def test_main_null_check_after_a_new_national_quarter(tmp_path, monkeypatch, capsys, nulls, want):
    _all_mode(tmp_path, monkeypatch, ym="202609", oldest="202603")
    asked = []
    monkeypatch.setattr(target, "basement_unknown_null_count",
                        lambda ym: asked.append(ym) or nulls)
    marks = []
    monkeypatch.setattr(target, "mark_snapshot_loaded",
                        lambda base_url, headers, p_ym, rows: marks.append(p_ym)
                        or (True, {"loaded_ym": "202606" if p_ym == "202603" else p_ym,
                                   "published_ym": "202606"}))
    assert target.main() == want
    assert asked == ["202609"]
    out = capsys.readouterr().out
    if nulls:
        assert marks == ["202603"], "섞인 분기는 표지를 안 올린다(사전 점검 한 번뿐)"
        assert "칸이 빈 행이 1개" in out and "표지는 안 올렸습니다" in out
    else:
        assert marks == ["202603", "202609"]
        assert "floor_basement_unknown null 0행 (기대 0)  [일치]" in out


def test_main_null_check_skipped_for_old_quarter_and_sigungu_mode(tmp_path, monkeypatch):
    """옛·같은 분기 재적재는 null 이 정상(👤 D1 — 거슬러 채우지 않는다) · 시군구 모드는 표지와 무관."""
    _all_mode(tmp_path, monkeypatch, ym="202606", oldest="202603")
    monkeypatch.setattr(target, "basement_unknown_null_count",
                        lambda *a, **k: pytest.fail("옛·같은 분기에서 null 확인을 했습니다"))
    monkeypatch.setattr(target, "mark_snapshot_loaded",
                        lambda *a, **k: (True, {"loaded_ym": "202606", "published_ym": "202606"}))
    assert target.main() == 0
    monkeypatch.setattr(sys, "argv", ["prog", "--dir", str(tmp_path), "--sigungu-code", "11680"])
    monkeypatch.setattr(target, "rest_count", lambda base_url, headers, table, query: 1)
    monkeypatch.setattr(target, "mark_snapshot_loaded",
                        lambda *a, **k: pytest.fail("시군구 모드가 표지 RPC 를 불렀습니다"))
    assert target.main() == 0


# ── 빈 도로명주소·좌표로 parcel 기존 값을 덮지 않는다 (그집얼마 세션 549 후속 · 브이월드 #410 과 같은 결함) ──
# parcel 은 merge-duplicates 라 None 을 보내면 이전 분기가 채운 주소·좌표가 NULL 로 덮인다.
# 이제 빈 칸의 키는 빼고(좌표 세 칸은 한 묶음), 키 묶음이 같은 행끼리만 한 배치로 보낸다.
# 행 자체는 빼지 않는다 — 새 필지는 넣어야 한다. unit_business(append-only)는 그대로다.


def _parcel(**overrides):
    idx = target.build_col_index(HEADER, "t.csv")
    return target.build_parcel_record(make_row(**overrides), idx)


def test_drop_empty_location_빈_도로명주소는_키를_뺀다():
    out = target.drop_empty_location(_parcel(도로명주소="  "))
    assert "road_addr" not in out
    assert out["lat"] == pytest.approx(37.5008) and out["geom"].startswith("SRID=4326;POINT(")
    assert out["jibun"] == "823-4" and out["sigungu_code"] == "11680"   # 다른 칸은 그대로


def test_drop_empty_location_값이_다_있으면_그대로다():
    rec = _parcel()
    assert target.drop_empty_location(rec) == rec


@pytest.mark.parametrize("lat,lng", [("", "127.0365"), ("37.5008", ""), ("", ""), ("북위", "127.0365")])
def test_drop_empty_location_좌표는_셋이_한_묶음(lat, lng):
    """위도·경도 중 하나라도 비면(또는 숫자가 아니면) lat·lng·geom 셋 다 뺀다 — 한쪽만 보내지 않는다."""
    out = target.drop_empty_location(_parcel(위도=lat, 경도=lng))
    assert not set(target.LOCATION_COLS) & set(out)
    assert out["road_addr"] == "서울특별시 강남구 테헤란로 1"


def test_drop_empty_location_0은_값이다():
    out = target.drop_empty_location(_parcel(위도="0", 경도="0"))
    assert out["lat"] == 0.0 and out["lng"] == 0.0
    assert out["geom"] == "SRID=4326;POINT(0.0 0.0)"


def test_main_parcel_보낸_본문에_빈_주소_좌표가_없고_배치_안_키가_같다(tmp_path, monkeypatch, capsys):
    """진짜 main → flush_file → upsert_batch → _post_batch_with_retry. 가장 아래 requests.post 만 가짜."""
    p = ["116801010010823{:04d}".format(i) for i in range(1, 7)]
    write_csv(tmp_path, "소상공인시장진흥공단_상가(상권)정보_서울_202603.csv", [
        make_row(상가업소번호="A1", 지번코드=p[0]),                         # 다 있음
        make_row(상가업소번호="A2", 지번코드=p[1], 도로명주소=""),           # 주소만 빔
        make_row(상가업소번호="A3", 지번코드=p[2], 위도=""),                 # 위도만 빔
        make_row(상가업소번호="A4", 지번코드=p[3], 경도="", 도로명주소=""),  # 경도·주소 빔
        make_row(상가업소번호="A5", 지번코드=p[4], 도로명주소=""),           # A2 와 같은 키 묶음
        make_row(상가업소번호="A6", 지번코드=p[5], 위도="0", 경도="0"),      # 0 은 값
    ])
    monkeypatch.setattr(sys, "argv", ["prog", "--dir", str(tmp_path), "--sigungu-code", "11680"])
    monkeypatch.setattr(target, "get_supabase_config", lambda: ("https://x.supabase.co", "key"))
    monkeypatch.setattr(target, "rest_count", lambda base_url, headers, table, query: 6)
    posts = []

    def fake_post(url, json=None, headers=None, timeout=None):
        posts.append((url.rsplit("/", 1)[-1], json))
        return _FakeResponse(status_code=201)

    monkeypatch.setattr(target.requests, "post", fake_post)
    assert target.main() == 0

    parcel_bodies = [body for table, body in posts if table == "parcel"]
    # 키 묶음 넷 → POST 넷: [다 있음, 0 은 값] · [주소 빔 ×2] · [좌표 빔] · [좌표·주소 빔]
    assert [[r["pnu"] for r in b] for b in parcel_bodies] == [
        [p[0], p[5]], [p[1], p[4]], [p[2]], [p[3]]]
    for body in parcel_bodies:
        assert len({tuple(sorted(r)) for r in body}) == 1      # 한 배치 안 키가 같다
        for r in body:
            assert None not in r.values()                       # None 을 보내지 않는다
            assert {"lat", "lng", "geom"} <= set(r) or not {"lat", "lng", "geom"} & set(r)
    rows = {r["pnu"]: r for b in parcel_bodies for r in b}
    assert rows[p[0]] == _parcel(지번코드=p[0])                  # 다 있는 행은 수정 전과 같다
    assert "road_addr" not in rows[p[1]] and rows[p[1]]["lat"] == pytest.approx(37.5008)
    assert not {"lat", "lng", "geom"} & set(rows[p[2]]) and rows[p[2]]["road_addr"]
    assert not {"road_addr", "lat", "lng", "geom"} & set(rows[p[3]])
    assert rows[p[5]]["lat"] == 0.0 and rows[p[5]]["geom"] == "SRID=4326;POINT(0.0 0.0)"
    assert "전송 6" in capsys.readouterr().out                    # 행은 하나도 안 뺐다
    # 점포 표는 append-only(ignore-duplicates)라 그대로 — 빈 좌표도 None 으로 간다
    ub = [r for table, body in posts if table == "unit_business" for r in body]
    assert len(ub) == 6 and any(r["lat"] is None for r in ub)
