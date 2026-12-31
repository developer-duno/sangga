# -*- coding: utf-8 -*-
"""
scripts/collectors/load_building_ledger.py 단위 테스트

라이브 API·Supabase 없이 순수 로직만 검증한다:
  1. make_bld_id / make_unit_id — 동명칭 빈값 -> MAIN, 층 불명 -> NA
  2. parse_use_apr_day          — YYYYMMDD 파싱 방어(빈값·0·달력에 없는 날짜)
  3. floor_from_codes           — 층 코드 매핑 (복수층 부호 보존·0이 절대 안 나옴)
  3-1. floor_from_name          — 전유부에서 층 번호가 0일 때만 층 이름으로 채움
  4. sum_parking                — 주차 4종 합·전부 결측
  5. build_building_record      — 표제부 item -> building 행
  6. build_buildings            — 대장PK(mgmBldrgstPk) 기반 2패스 bld_id 확정
  7. build_floor_use_lookup     — (건물, 층) -> 주용도
  8. resolve_bld_id / build_units — 대장PK 우선 귀속·전유만 집계·다층 호 분리·
     면적 합·호실 공백 정규화·귀속 실패 분류
  9. latest_batch_by_pnu        — 중복 수집 배치 방어
 10. classify_missing_pnu / join_rate / find_truncated_pnu — §5.6 보고 재료
 11. assert_unique              — 업서트 직전 PK 유일성 가드
 12. upsert_batch / rest_count / transform / main — 흉내낸 requests로 동작만 확인
 12-1. delete_stale_units       — 층 복원으로 unit_id가 바뀔 때 옛 행 정리·PNU 범위 한정

conftest.py를 새로 만들지 않기 위해(다른 수집기 작업과 충돌 방지),
sys.path 조작은 이 파일 안에서만 한다.
"""

import json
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

import load_building_ledger as target  # noqa: E402


# ── 픽스처 (2026-08-07 실측 응답 필드 그대로) ────────────────────────────────

PNU_A = "1168010100108230004"
PNU_B = "1168010100108230005"
PNU_MOUNTAIN = "1168010100208230004"

TITLE_ITEM = {
    "mgmBldrgstPk": "11680-100123",
    "bldNm": "테스트빌딩",
    "dongNm": "",
    "totArea": "12345.67",
    "grndFlrCnt": "15",
    "ugrndFlrCnt": "3",
    "useAprDay": "20050317",
    "mainPurpsCd": "14000",
    "mainPurpsCdNm": "업무시설",
    "bcRat": "59.87",
    "vlRat": "789.12",
    "regstrGbCd": "2",
    "regstrGbCdNm": "집합",
    "regstrKindCd": "3",
    "regstrKindCdNm": "일반",
    "mainAtchGbCd": "0",
    "mainAtchGbCdNm": "주건축물",
    "indrAutoUtcnt": "120",
    "indrMechUtcnt": "0",
    "oudrAutoUtcnt": "5",
    "oudrMechUtcnt": "0",
    "hoCnt": "88",
}


def raw_row(pnu, item, fetched_at="2026-08-07T10:00:00+09:00"):
    return {"pnu": pnu, "fetched_at": fetched_at, "item": item}


def flr_item(flr_gb_cd="20", flr_no="1", purpose="제1종근린생활시설", dong_nm="", area="500.5",
             purps_cd="02000", etc_purps="소매점", area_exct_yn="0", main_atch_gb_cd="0"):
    return {
        "dongNm": dong_nm,
        "flrGbCd": flr_gb_cd,
        "flrGbCdNm": "지상" if flr_gb_cd == "20" else "지하",
        "flrNo": flr_no,
        "flrNoNm": "{}층".format(flr_no),
        "area": area,
        "mainPurpsCd": purps_cd,
        "mainPurpsCdNm": purpose,
        "etcPurps": etc_purps,
        "strctCdNm": "철근콘크리트구조",
        "areaExctYn": area_exct_yn,
        "mainAtchGbCd": main_atch_gb_cd,
        "mgmBldrgstPk": "11680-100123",
    }


def expos_item(ho_nm="101호", flr_gb_cd="20", flr_no="1", area="59.9",
               gb_cd="1", dong_nm="", mgm_pk=None, bld_nm=None, regstr_gb_cd=None):
    return {
        "dongNm": dong_nm,
        "hoNm": ho_nm,
        "flrGbCd": flr_gb_cd,
        "flrGbCdNm": "지상" if flr_gb_cd == "20" else "지하",
        "flrNo": flr_no,
        "flrNoNm": "{}층".format(flr_no),
        "area": area,
        "exposPubuseGbCd": gb_cd,
        "exposPubuseGbCdNm": "전유" if gb_cd == "1" else "공용",
        "mainPurpsCdNm": "제2종근린생활시설",
        "regstrKindCdNm": "집합",
        "mgmBldrgstPk": mgm_pk,
        "bldNm": bld_nm,
        "regstrGbCd": regstr_gb_cd,
    }


# ── 1. make_bld_id / make_unit_id ────────────────────────────────────────────


def test_make_bld_id_with_dong():
    assert target.make_bld_id(PNU_A, "가동") == PNU_A + "_가동"


def test_make_bld_id_blank_dong_becomes_main():
    assert target.make_bld_id(PNU_A, "") == PNU_A + "_MAIN"
    assert target.make_bld_id(PNU_A, "   ") == PNU_A + "_MAIN"
    assert target.make_bld_id(PNU_A, None) == PNU_A + "_MAIN"


def test_make_unit_id_basic():
    assert target.make_unit_id(PNU_A + "_MAIN", 3, "301호") == PNU_A + "_MAIN_3_301호"


def test_make_unit_id_underground_keeps_sign():
    assert target.make_unit_id(PNU_A + "_MAIN", -2, "B201호") == PNU_A + "_MAIN_-2_B201호"


def test_make_unit_id_unknown_floor_is_na_not_zero():
    unit_id = target.make_unit_id(PNU_A + "_MAIN", None, "101호")
    assert "_NA_" in unit_id
    assert "_0_" not in unit_id  # 절대 규칙 4 — 층 0 금지


def test_make_unit_id_does_not_re_strip_ho():
    """ho 정규화는 build_units 책임(수정 4) — make_unit_id는 받은 값을 그대로 쓴다."""
    assert target.make_unit_id("B", 1, "101호") == "B_1_101호"
    assert target.make_unit_id("B", 1, " 101 호 ") == "B_1_ 101 호 "


def test_make_unit_id_blank_ho():
    assert target.make_unit_id("B", 1, None) == "B_1_"


# ── 2. parse_use_apr_day ─────────────────────────────────────────────────────


@pytest.mark.parametrize("raw,expected", [
    ("20050317", "2005-03-17"),
    ("19741231", "1974-12-31"),
    ("", None),
    ("0", None),
    (0, None),
    (None, None),
    ("2005031", None),        # 7글자
    ("200503177", None),      # 9글자
    ("2005-03-17", None),     # 하이픈 포함
    ("20051350", None),       # 13월 50일 — 달력에 없는 날
    ("20260230", None),       # 2월 30일
    ("abcdefgh", None),
])
def test_parse_use_apr_day(raw, expected):
    assert target.parse_use_apr_day(raw) == expected


# ── 3. floor_from_codes (층 코드 매핑 — 0이 절대 안 나온다) ──────────────────


@pytest.mark.parametrize("gb,no,expected", [
    ("20", "1", 1),      # 지상 1층
    ("20", "15", 15),
    ("20", 7, 7),
    ("10", "1", -1),     # 지하 1층
    ("10", "3", -3),
    ("10", -2, -2),      # 이미 음수로 온 값도 지하로 유지
    ("30", "1", 99),     # 옥탑
    ("30", "", 99),      # 옥탑은 flrNo와 무관한 분류값
    ("21", "4", 4),      # 복수층(하층) — flrNo가 곧 그 행의 층
    ("22", 5, 5),        # 복수층(상층)
    ("21", "-1", -1),    # 복수층인데 지하 — 부호는 flrNo가 들고 있다
    ("22", -2, -2),
])
def test_floor_from_codes_maps_known_codes(gb, no, expected):
    assert target.floor_from_codes(gb, no) == expected


@pytest.mark.parametrize("gb,no", [
    ("20", "0"), ("10", "0"), ("20", 0),   # flrNo 0
    ("20", ""), ("10", None),              # flrNo 결측
    ("40", "1"), ("", "1"), (None, "1"),   # 미지 코드
    ("20", "층"),                          # 숫자 아님
    ("21", "0"), ("22", 0),                # 복수층인데 flrNo 0 -> 층수를 모른다
    ("21", None), ("22", ""), ("21", "층"),  # 복수층인데 결측·숫자 아님
])
def test_floor_from_codes_returns_none_not_zero(gb, no):
    assert target.floor_from_codes(gb, no) is None


def test_floor_from_codes_multi_floor_keeps_sign_unlike_ground_code():
    """복수층(21/22)은 flrNo 부호를 그대로 살린다 — 지상 코드와 처리가 다르다.

    지상 '20'은 코드가 방향을 정하므로 flrNo가 음수로 와도 abs()해서 지상으로
    올린다. 반면 복수층 '21'/'22'는 코드에 방향이 없고 flrNo 부호가 방향을
    들고 있어(2026-08-07 강남구 실측: flrNo=-1 행이 속한 건물에 실제 지하
    1층이 존재) 부호를 지우면 지하가 지상으로 뒤집힌다.
    """
    assert target.floor_from_codes("20", -3) == 3     # 지상 코드는 부호를 무시
    assert target.floor_from_codes("21", -3) == -3    # 복수층은 부호를 보존
    assert target.floor_from_codes("22", -3) == -3


def test_floor_from_codes_never_yields_zero_over_wide_input():
    """어떤 조합을 넣어도 0이 나오면 안 된다 (DB CHECK chk_floor_not_zero 사전 차단)."""
    codes = ["10", "20", "21", "22", "30", "40", "", None, "1", "2"]
    numbers = ["0", 0, "", None, "1", "-1", 1, -1, "99", "층", "0.0"]
    for gb in codes:
        for no in numbers:
            assert target.floor_from_codes(gb, no) != 0


# ── 3-1. floor_from_name (전유부 — 번호가 0일 때만 층 이름을 읽는다) ─────────
# 이름 꼴은 202611 판 전유부 원본에서 번호가 0인 3,146줄에 실제로 있는 것들이다.


@pytest.mark.parametrize("gb,no,name,expected", [
    ("20", "0", "9층", 9),
    ("20", "0", "15층", 15),
    ("20", "0", "29층", 29),
    ("20", "0", "16", 16),        # '층' 글자가 없는 꼴
    ("20", "0", "10 층", 10),     # 사이가 벌어진 꼴
    ("20", "0", "지상11층", 11),
    ("20", 0, " 9층 ", 9),        # 숫자 0 · 앞뒤 빈칸
    ("20", "", "9층", 9),         # 번호 칸이 빈칸
    ("20", None, "9층", 9),
    ("10", "0", "지하1층", -1),
    ("10", "0", "지1층", -1),
    ("10", "0", "지1", -1),
    ("10", "0", "B01", -1),
    ("10", "0", "b1", -1),
])
def test_floor_from_name_reads_single_floor_when_number_is_zero(gb, no, name, expected):
    assert target.floor_from_name(gb, no, name) == expected


@pytest.mark.parametrize("gb,name", [
    ("20", "지하1층"),   # 코드는 지상인데 이름은 지하
    ("20", "지1층"),
    ("20", "B1"),
    ("10", "1층"),       # 코드는 지하인데 이름에 지하 표시가 없다
    ("10", "지상1층"),
    ("10", "3"),
])
def test_floor_from_name_leaves_blank_when_code_and_name_disagree(gb, name):
    assert target.floor_from_name(gb, "0", name) is None


@pytest.mark.parametrize("gb,name", [
    ("20", "1~5층"), ("20", "1-5층"), ("20", "1,2층"), ("20", "1층,2층"),
    ("10", "지5~지3,지1"), ("10", "지하1~3층"),
    ("20", ""), ("20", None), ("20", "   "), ("20", "층"), ("20", "각층"),
    ("20", "옥탑1층"), ("20", "9층 일부"), ("20", "901호"), ("20", "901"),
    ("20", "티2층"), ("20", "3층이상"), ("20", "15호"),   # 원본에 실제로 있는 꼴
])
def test_floor_from_name_leaves_blank_unless_name_is_one_floor(gb, name):
    assert target.floor_from_name(gb, "0", name) is None


@pytest.mark.parametrize("gb,name", [
    ("20", "0층"), ("20", "00"), ("10", "지하0층"),   # 0 은 쓰지 않는다(절대 규칙 4)
    ("20", "99층"), ("10", "지하99층"),                # 99 는 옥탑 표식이다
])
def test_floor_from_name_never_yields_zero_or_rooftop_mark(gb, name):
    assert target.floor_from_name(gb, "0", name) is None


@pytest.mark.parametrize("gb", ["30", "40", "21", "22", "00", "", None])
def test_floor_from_name_only_for_ground_and_underground_codes(gb):
    assert target.floor_from_name(gb, "0", "3층") is None
    assert target.floor_from_name(gb, "0", "지하3층") is None


@pytest.mark.parametrize("gb,no,name", [
    ("20", "3", "4층"), ("20", 3, "4층"), ("20", "-1", "4층"), ("10", "1", "지하2층"),
    ("20", "층", "4층"),   # 번호 칸에 숫자 아닌 글자 — 0·빈칸이 아니므로 손대지 않는다
])
def test_floor_from_name_ignores_name_when_number_is_present(gb, no, name):
    assert target.floor_from_name(gb, no, name) is None


# ── 4. sum_parking ───────────────────────────────────────────────────────────


def test_sum_parking_sums_four_fields():
    assert target.sum_parking(TITLE_ITEM) == 125  # 120 + 0 + 5 + 0


def test_sum_parking_partial_missing_uses_present_only():
    item = {"indrAutoUtcnt": "10", "oudrAutoUtcnt": ""}
    assert target.sum_parking(item) == 10


def test_sum_parking_all_missing_returns_none():
    assert target.sum_parking({}) is None
    assert target.sum_parking({f: "" for f in target.PARKING_FIELDS}) is None


# ── 5. build_building_record ─────────────────────────────────────────────────


def test_build_building_record_maps_every_field():
    rec = target.build_building_record(PNU_A, TITLE_ITEM)
    assert rec["bld_id"] == PNU_A + "_MAIN"
    assert rec["pnu"] == PNU_A
    assert rec["dong_nm"] is None          # 빈 동명칭은 NULL로 저장
    assert rec["bld_nm"] == "테스트빌딩"
    assert rec["total_area_m2"] == pytest.approx(12345.67)
    assert rec["ground_floors"] == 15
    assert rec["under_floors"] == 3
    assert rec["approve_date"] == "2005-03-17"
    assert rec["main_use"] == "업무시설"
    assert rec["bcr"] == pytest.approx(59.87)
    assert rec["far"] == pytest.approx(789.12)
    assert rec["parking_cnt"] == 125
    assert rec["is_jiphap"] is True


def updated_at_problems(rec):
    """building 행이 적재 시각을 명시로 싣는가 — 가드 본체와 양성 대조가 같은 함수를 지난다.

    merge-duplicates 는 JSON 에 없는 칸을 SET 하지 않는다 → 칸이 없으면 이미 있던 건물의
    updated_at 이 옛 값 그대로라 대장 판 표지(publish_ledger_release ⓓ)가 영영 못 지난다.
    못 보는 것: 값이 '지금'인지(실행 1회 1값인 모듈 상수와 같은지만 본다).
    """
    bad = []
    if "updated_at" not in rec:
        bad.append("updated_at 칸이 없습니다")
    elif rec["updated_at"] != target.RUN_LOADED_AT:
        bad.append("updated_at 이 RUN_LOADED_AT 이 아닙니다: {!r}".format(rec["updated_at"]))
    return bad


def test_build_building_record_carries_run_loaded_at():
    rec = target.build_building_record(PNU_A, TITLE_ITEM)
    assert updated_at_problems(rec) == []
    # 시간대가 명시돼 있다(+00:00) — 시간대 없는 문자열은 DB 세션 시간대로 해석된다
    assert target.RUN_LOADED_AT.endswith("+00:00")
    # 한 실행 안에서 한 값
    assert target.build_building_record(PNU_B, TITLE_ITEM)["updated_at"] == rec["updated_at"]


def test_mutation_dropping_updated_at_is_noticed():
    rec = target.build_building_record(PNU_A, TITLE_ITEM)
    broken = {k: v for k, v in rec.items() if k != "updated_at"}
    assert any("없습니다" in m for m in updated_at_problems(broken))
    assert updated_at_problems(dict(rec, updated_at="2026-01-01T00:00:00+00:00"))


def test_build_building_record_ilban_is_not_jiphap():
    rec = target.build_building_record(PNU_A, dict(TITLE_ITEM, regstrGbCd="1"))
    assert rec["is_jiphap"] is False


def test_build_building_record_keeps_dong_name():
    rec = target.build_building_record(PNU_A, dict(TITLE_ITEM, dongNm=" 가동 "))
    assert rec["dong_nm"] == "가동"
    assert rec["bld_id"] == PNU_A + "_가동"


def test_build_building_record_blank_numbers_become_none():
    blank = dict(TITLE_ITEM, totArea="", grndFlrCnt="", bcRat="", useAprDay="")
    rec = target.build_building_record(PNU_A, blank)
    assert rec["total_area_m2"] is None
    assert rec["ground_floors"] is None
    assert rec["bcr"] is None
    assert rec["approve_date"] is None


# ── 5-1. 물결 2-1 칸 8개 (마이그레이션 2026-10-11c) — 원값 그대로 ─────────────────

SPEC_ITEM = dict(
    TITLE_ITEM,
    rideUseElvtCnt="2", emgenUseElvtCnt="1", hoCnt="0",
    strctCdNm="철근콘크리트구조", rserthqkDsgnApplyYn="1",
    rserthqkAblty="", engrGrade="1+", gnBldGrade="",
)
SPEC_KEYS = ("elevator_ride", "elevator_emgen", "ho_cnt", "strct_nm", "seismic_design",
             "seismic_ability", "energy_grade", "green_grade")


def test_build_building_record_spec_columns_keep_raw_values():
    """숫자 '0' 은 0(미기재가 섞여 있어도 뜻풀이는 화면 몫) · 빈 문자열은 None."""
    rec = target.build_building_record(PNU_A, SPEC_ITEM)
    assert rec["elevator_ride"] == 2
    assert rec["elevator_emgen"] == 1
    assert rec["ho_cnt"] == 0                 # '0' -> 0 (None 으로 바꾸지 않는다)
    assert rec["strct_nm"] == "철근콘크리트구조"
    assert rec["seismic_design"] is True
    assert rec["seismic_ability"] is None     # '' -> None
    assert rec["energy_grade"] == "1+"
    assert rec["green_grade"] is None


def test_build_building_record_spec_columns_blank_become_none():
    blank = dict(SPEC_ITEM, rideUseElvtCnt="", emgenUseElvtCnt="", hoCnt="", strctCdNm="  ",
                 rserthqkDsgnApplyYn="", rserthqkAblty="", engrGrade="", gnBldGrade="")
    rec = target.build_building_record(PNU_A, blank)
    assert [rec[k] for k in SPEC_KEYS] == [None] * len(SPEC_KEYS)


def test_build_building_record_spec_columns_missing_keys_become_none():
    """옛 raw(칸 자체가 없는 item)도 멈추지 않고 None 으로 담는다."""
    item = {k: v for k, v in TITLE_ITEM.items() if k != "hoCnt"}
    rec = target.build_building_record(PNU_A, item)
    assert [rec[k] for k in SPEC_KEYS] == [None] * len(SPEC_KEYS)
    assert set(SPEC_KEYS) <= set(rec)         # 칸은 늘 담는다(upsert 칸 목록이 행마다 같게)


@pytest.mark.parametrize("raw, expected", [
    ("1", True), ("0", False), ("", None), (" 1 ", True), (None, None),
    ("Y", None), ("2", None), (1, True),
])
def test_seismic_design_mapping(raw, expected):
    """'1'→true · '0'→false · 빈값·그 밖→None — 모르는 값을 false 로 떨어뜨리지 않는다."""
    rec = target.build_building_record(PNU_A, dict(SPEC_ITEM, rserthqkDsgnApplyYn=raw))
    assert rec["seismic_design"] is expected


# ── 6. build_buildings (대장PK를 bld_id에 직접 사용 — 크로스-런 안정성) ─────


def test_build_buildings_dedupes_true_duplicate_rows():
    """같은 (PNU, 대장PK)는 진짜 중복(raw에 같은 건물이 두 번 실림)."""
    rows = [
        raw_row(PNU_A, dict(TITLE_ITEM, bldNm="첫번째")),
        raw_row(PNU_A, dict(TITLE_ITEM, bldNm="두번째")),   # 같은 pnu, 같은 대장PK
        raw_row(PNU_A, dict(TITLE_ITEM, dongNm="나동", mgmBldrgstPk="11680-100124")),
    ]
    buildings, stats = target.build_buildings(rows)

    assert len(buildings) == 2
    assert buildings[PNU_A + "_11680-100123"]["bld_nm"] == "첫번째"  # 진짜 중복은 첫 행 유지
    assert stats["duplicated_bld_id"] == 1
    assert stats["pk_missing_fallback"] == 0
    assert sorted(stats["buildings_by_pnu"][PNU_A]) == sorted(
        [PNU_A + "_11680-100123", PNU_A + "_11680-100124"])
    assert stats["pnu_with_building"] == {PNU_A}


def test_build_buildings_splits_different_mgm_pk_into_separate_buildings():
    """같은 (PNU, 동명칭)이라도 관리건축물대장PK가 다르면 별개 건물로 갈라야 한다.

    수정 1 회귀 테스트 — 11 에이전트 적대검증에서 강남구 라이브 raw 23그룹·대장
    30건이 예전 로직(주건축물 우선 tiebreak)으로 사라지는 게 확인됐다.
    """
    rows = [
        raw_row(PNU_A, dict(TITLE_ITEM, mgmBldrgstPk="11680-100001", bldNm="첫동")),
        raw_row(PNU_A, dict(TITLE_ITEM, mgmBldrgstPk="11680-100002", bldNm="둘째동")),
    ]
    buildings, stats = target.build_buildings(rows)

    assert len(buildings) == 2
    assert stats["duplicated_bld_id"] == 0
    bld_id_1 = PNU_A + "_11680-100001"
    bld_id_2 = PNU_A + "_11680-100002"
    assert bld_id_1 in buildings and bld_id_2 in buildings
    assert buildings[bld_id_1]["bld_nm"] == "첫동"
    assert buildings[bld_id_2]["bld_nm"] == "둘째동"
    assert sorted(stats["buildings_by_pnu"][PNU_A]) == sorted([bld_id_1, bld_id_2])


def test_build_buildings_bld_id_stable_across_reruns_even_with_new_pk_added():
    """크로스-런 안정성 회귀 가드 — 적대검증 Critical 지적(확신도 85, 2026-08-08).

    구코드(정렬 순번 방식)는 같은 base_id 아래 새 대장PK가 재수집 때 섞여
    들어오면 문자열 정렬 순번이 흔들려, 기존 unit들이 참조하던 bld_id가
    다른 건물 데이터로 조용히 덮어써졌다(FK는 멀쩡한데 의미만 오염). 새
    코드는 bld_id = pnu + '_' + 대장PK라 다른 행이 무엇이든 항상 같다.

    새 PK를 일부러 문자열 정렬상 "앞서는" 값으로 잡는다 — 구코드였다면
    반드시 깨지는 조합.
    """
    # 1차 수집(202608): 대장PK "9-old"(문자열 정렬상 뒤) 하나만 잡힘
    run1_rows = [raw_row(PNU_A, dict(TITLE_ITEM, mgmBldrgstPk="9-old", dongNm=""))]
    buildings1, _stats1 = target.build_buildings(run1_rows)
    old_bld_id = list(buildings1)[0]
    assert old_bld_id == PNU_A + "_9-old"

    # 2차 수집(반년 뒤, §3.1 갱신 주기): 재건축 이력 등으로 "1-new"(정렬상 앞)가 추가됨
    run2_rows = [
        raw_row(PNU_A, dict(TITLE_ITEM, mgmBldrgstPk="9-old", dongNm="")),
        raw_row(PNU_A, dict(TITLE_ITEM, mgmBldrgstPk="1-new", dongNm="", bldNm="신축동")),
    ]
    buildings2, _stats2 = target.build_buildings(run2_rows)

    assert old_bld_id in buildings2                          # 기존 건물의 bld_id가 그대로 살아있다
    assert buildings2[old_bld_id]["bld_nm"] == TITLE_ITEM["bldNm"]  # 다른 건물로 덮이지 않았다
    assert len(buildings2) == 2                               # 새 PK는 별개 건물로 추가됐을 뿐
    assert buildings2[PNU_A + "_1-new"]["bld_nm"] == "신축동"


def test_build_buildings_falls_back_to_dong_name_when_pk_missing():
    """대장PK가 비어 있으면(현재 raw는 0행이지만 방어) 동명칭 폴백을 쓴다."""
    rows = [raw_row(PNU_A, dict(TITLE_ITEM, mgmBldrgstPk=None, dongNm=""))]
    buildings, stats = target.build_buildings(rows)

    assert buildings[PNU_A + "_MAIN"]["bld_nm"] == TITLE_ITEM["bldNm"]
    assert stats["pk_missing_fallback"] == 1


def test_build_buildings_falls_back_when_pk_is_blank_string():
    rows = [raw_row(PNU_A, dict(TITLE_ITEM, mgmBldrgstPk="", dongNm=""))]
    buildings, stats = target.build_buildings(rows)

    assert PNU_A + "_MAIN" in buildings
    assert stats["pk_missing_fallback"] == 1


def test_build_buildings_handles_integer_pk():
    """실측(2026-08-08): 라이브 raw의 mgmBldrgstPk 타입은 항상 int였다."""
    rows = [raw_row(PNU_A, dict(TITLE_ITEM, mgmBldrgstPk=1234567890))]
    buildings, stats = target.build_buildings(rows)

    assert buildings[PNU_A + "_1234567890"]["bld_nm"] == TITLE_ITEM["bldNm"]
    assert stats["pk_missing_fallback"] == 0


# ── 7. build_floor_use_lookup ────────────────────────────────────────────────


def _floor_use_for(rows, *building_specs):
    """build_floor_use_lookup을 building 맥락과 함께 호출하는 도우미."""
    buildings, bstats = _buildings_for(*(building_specs or ((PNU_A, ""),)))
    return target.build_floor_use_lookup(rows, buildings, bstats["buildings_by_pnu"])


def test_build_floor_use_lookup_keys_by_building_and_floor():
    rows = [
        raw_row(PNU_A, flr_item(flr_gb_cd="20", flr_no="1", purpose="제1종근린생활시설")),
        raw_row(PNU_A, flr_item(flr_gb_cd="10", flr_no="1", purpose="주차장")),
        raw_row(PNU_A, flr_item(flr_gb_cd="30", flr_no="1", purpose="옥탑")),
    ]
    lookup, stats = _floor_use_for(rows)
    bld_id = _bld_id_for(PNU_A, "")

    assert lookup[(bld_id, 1)] == "제1종근린생활시설"
    assert lookup[(bld_id, -1)] == "주차장"
    assert lookup[(bld_id, 99)] == "옥탑"
    assert stats["rows"] == 3
    assert sum(stats["floor_unmapped"].values()) == 0


def test_build_floor_use_lookup_keeps_first_value_per_floor():
    rows = [
        raw_row(PNU_A, flr_item(purpose="첫값")),
        raw_row(PNU_A, flr_item(purpose="둘째값")),
    ]
    lookup, _ = _floor_use_for(rows)
    assert lookup[(_bld_id_for(PNU_A, ""), 1)] == "첫값"


def test_build_floor_use_lookup_counts_unmapped_floor():
    rows = [raw_row(PNU_A, flr_item(flr_gb_cd="40", flr_no="0"))]
    lookup, stats = _floor_use_for(rows)
    assert lookup == {}
    assert sum(stats["floor_unmapped"].values()) == 1


def test_build_floor_use_lookup_uses_same_dong_fallback_as_units():
    """표제부 dongNm='' + 층별개요 dongNm='가동'이어도 같은 건물 키로 들어가야 한다.

    flr_item()의 mgmBldrgstPk는 building fixture의 실제 대장PK("PK-...")와
    다르므로 대장PK 매칭(①)은 실패하고, 동명칭 폴백(③)까지 내려가야 한다
    (수정 3 회귀 테스트: floor_use가 NULL로 새지 않고 실제로 채워져야 한다).
    """
    rows = [raw_row(PNU_A, flr_item(dong_nm="가동", purpose="제1종근린생활시설"))]
    lookup, stats = _floor_use_for(rows, (PNU_A, ""))

    assert lookup == {(_bld_id_for(PNU_A, ""), 1): "제1종근린생활시설"}
    assert stats["unresolved"] == 0
    assert stats["resolve_reasons"]["PNU 단일 건물로 귀속"] == 1


def test_build_floor_use_lookup_counts_unresolved_when_ambiguous():
    rows = [raw_row(PNU_A, flr_item(dong_nm="다동"))]
    lookup, stats = _floor_use_for(rows, (PNU_A, "가동"), (PNU_A, "나동"))

    assert lookup == {}
    assert stats["unresolved"] == 1


# ── 7-a. make_floor_id / build_floors (§8.6 층별 스택 뷰의 재료) ──────────────
#
# 층별개요는 호실(unit)과 달리 모든 건물에 있다 — 스택 뷰를 "층 쌓기"로 만드는
# 근거다. 원본은 한 층이 용도별로 여러 줄로 쪼개져 오고, 그 줄들을 1:1로 가리킬
# 자연키가 없어 같은 키는 면적을 합산한다(build_units의 (건물,층,호)와 같은 해법).


def _floors_for(rows, *building_specs):
    """build_floors를 building 맥락과 함께 호출하는 도우미."""
    buildings, bstats = _buildings_for(*(building_specs or ((PNU_A, ""),)))
    return target.build_floors(rows, buildings, bstats["buildings_by_pnu"])


def test_make_floor_id_composes_every_part():
    assert target.make_floor_id("B", 3, "02000", "소매점", False, False) == "B_3_02000_소매점_IM"


def test_make_floor_id_unknown_floor_is_na_not_zero():
    fid = target.make_floor_id("B", None, "02000", "소매점", False, False)
    assert "_NA_" in fid
    assert "_0_" not in fid


def test_make_floor_id_flags_split_excluded_and_annex():
    """연면적 제외분·부속건축물은 같은 층·같은 용도여도 다른 행이어야 한다.

    합쳐 버리면 area_excluded 한 값으로 두 성격의 면적이 뭉개져, 임대 가능 면적을
    구하려고 area_excluded=false만 더할 때 계단실 면적이 섞여 들어온다.
    """
    ids = {
        target.make_floor_id("B", 1, "02000", "소매점", excl, annex)
        for excl in (False, True) for annex in (False, True)
    }
    assert len(ids) == 4


def test_build_floors_sums_area_for_same_key():
    """같은 층·같은 용도·같은 세부용도 구획이 여러 줄로 오면 면적을 합산한다."""
    rows = [
        raw_row(PNU_A, flr_item(area="86.18", etc_purps="일반음식점")),
        raw_row(PNU_A, flr_item(area="277.70", etc_purps="일반음식점")),
    ]
    floors, stats = _floors_for(rows)

    assert len(floors) == 1
    assert floors[0]["area_m2"] == pytest.approx(363.88)
    assert floors[0]["src_row_cnt"] == 2
    assert stats["counts"]["여러 줄이 합쳐진 구획"] == 1


def test_build_floors_keeps_uses_on_same_floor_separate():
    """같은 층이라도 용도가 다르면 따로 남는다 — 층을 펼쳤을 때 보여줄 세부다."""
    rows = [
        raw_row(PNU_A, flr_item(purps_cd="14204", purpose="사무소", etc_purps="사무소", area="683.77")),
        raw_row(PNU_A, flr_item(purps_cd="04001", purpose="일반음식점", etc_purps="일반음식점", area="86.18")),
    ]
    floors, _ = _floors_for(rows)

    assert len(floors) == 2
    assert {f["main_purps_nm"] for f in floors} == {"사무소", "일반음식점"}
    assert all(f["floor_no"] == 1 for f in floors)


def test_build_floors_marks_area_excluded_from_area_exct_yn():
    """areaExctYn='1' = 연면적 산정 제외분(계단실·물탱크실 등).

    데이터 근거: 이 행들을 빼고 합산하면 표제부 연면적과 ±1% 일치가
    64.1% -> 82.6%로 오른다(2026-08-07 강남 raw 63,053행 실측).
    """
    rows = [
        raw_row(PNU_A, flr_item(etc_purps="계단실(연면적제외)", area_exct_yn="1", area="30.0")),
        raw_row(PNU_A, flr_item(etc_purps="소매점", area_exct_yn="0", area="500.0")),
    ]
    floors, stats = _floors_for(rows)

    by_detail = {f["etc_purps"]: f for f in floors}
    assert by_detail["계단실(연면적제외)"]["area_excluded"] is True
    assert by_detail["소매점"]["area_excluded"] is False
    assert stats["counts"]["연면적 제외분"] == 1


def test_build_floors_marks_annex_building():
    rows = [raw_row(PNU_A, flr_item(main_atch_gb_cd="1"))]
    floors, stats = _floors_for(rows)

    assert floors[0]["is_annex"] is True
    assert stats["counts"]["부속건축물"] == 1


def test_build_floors_blank_main_atch_code_is_not_annex():
    """실측 raw에 mainAtchGbCd=' '(공백) 27행이 있다 — 부속으로 오판하면 안 된다."""
    rows = [raw_row(PNU_A, flr_item(main_atch_gb_cd=" "))]
    floors, _ = _floors_for(rows)
    assert floors[0]["is_annex"] is False


def test_build_floors_normalizes_etc_purps_whitespace_into_one_group():
    """'계단실, 물탱크실'과 '계단실,물탱크실'이 다른 행으로 갈라지면 면적이 나뉘어 저장된다."""
    rows = [
        raw_row(PNU_A, flr_item(etc_purps="계단실, 물탱크실", area="10.0")),
        raw_row(PNU_A, flr_item(etc_purps="계단실,물탱크실", area="20.0")),
    ]
    floors, _ = _floors_for(rows)

    assert len(floors) == 1
    assert floors[0]["etc_purps"] == "계단실,물탱크실"
    assert floors[0]["area_m2"] == pytest.approx(30.0)


def test_build_floors_maps_underground_and_rooftop():
    """지하 flrNo는 실측상 전부 양수로 온다 — flrGbCd로 부호를 정해야 한다."""
    rows = [
        raw_row(PNU_A, flr_item(flr_gb_cd="10", flr_no="3", etc_purps="주차장")),
        raw_row(PNU_A, flr_item(flr_gb_cd="30", flr_no="1", etc_purps="옥탑")),
    ]
    floors, _ = _floors_for(rows)

    assert {f["floor_no"] for f in floors} == {-3, 99}


def test_build_floors_merges_rooftop_levels_into_99():
    """옥탑1·옥탑2는 절대 규칙 4에 따라 둘 다 99다 — 면적은 합쳐지고 원본 표기는 남는다.

    실측상 옥탑은 flrNo 1~19까지 존재한다. 층 축에서는 옥탑이 한 칸이라 합치는 게
    맞지만, 원본 층 표기가 필요할 때를 위해 flr_no_nm를 남겨둔다.
    """
    rows = [
        raw_row(PNU_A, flr_item(flr_gb_cd="30", flr_no="1", etc_purps="옥탑", area="10.0")),
        raw_row(PNU_A, flr_item(flr_gb_cd="30", flr_no="2", etc_purps="옥탑", area="5.0")),
    ]
    floors, _ = _floors_for(rows)

    assert len(floors) == 1
    assert floors[0]["floor_no"] == 99
    assert floors[0]["area_m2"] == pytest.approx(15.0)
    assert floors[0]["flr_no_nm"] == "1층"      # 첫 행의 원본 표기가 남는다


def test_build_floors_keeps_row_when_floor_unmapped():
    """층을 못 정해도 행은 살린다 — 면적·용도 정보 자체는 유효하다(절대 규칙 4)."""
    rows = [raw_row(PNU_A, flr_item(flr_gb_cd="40", flr_no="0"))]
    floors, stats = _floors_for(rows)

    assert len(floors) == 1
    assert floors[0]["floor_no"] is None
    assert "_NA_" in floors[0]["floor_id"]
    assert sum(stats["floor_unmapped"].values()) == 1


def test_build_floors_skips_when_building_ambiguous():
    """건물을 유일하게 못 고르면 임의 귀속하지 않고 스킵한다(unit과 같은 규칙)."""
    rows = [raw_row(PNU_A, flr_item(dong_nm="다동"))]
    floors, stats = _floors_for(rows, (PNU_A, "가동"), (PNU_A, "나동"))

    assert floors == []
    assert stats["counts"]["건물 귀속 실패로 스킵"] == 1


def test_build_floors_counts_missing_area():
    rows = [raw_row(PNU_A, flr_item(area=""))]
    floors, stats = _floors_for(rows)

    assert floors[0]["area_m2"] is None
    assert stats["counts"]["area 결측"] == 1


def test_build_floors_never_produces_zero_floor():
    """DB CHECK(chk_bf_floor) 사전 차단 — 층 0은 어떤 입력에서도 안 나온다."""
    rows = []
    for gb in ("10", "20", "30", "21", "22", "40", "00", "", None):
        for no in (-2, -1, 0, 1, 2, "", None):
            rows.append(raw_row(PNU_A, flr_item(flr_gb_cd=gb, flr_no=no, etc_purps="X")))
    floors, _ = _floors_for(rows)

    assert floors
    assert all(f["floor_no"] != 0 for f in floors)
    target.assert_no_zero_floor(floors)


def test_build_floors_ids_are_unique_so_upsert_cannot_collide():
    """floor_id가 겹치면 upsert가 조용히 한 행을 덮어써 면적이 사라진다."""
    rows = [
        raw_row(PNU_A, flr_item(flr_gb_cd=gb, flr_no=no, purps_cd=cd, etc_purps=etc,
                                area_exct_yn=ex, main_atch_gb_cd=at))
        for gb in ("10", "20", "30")
        for no in ("1", "2")
        for cd in ("02000", "14204")
        for etc in ("소매점", "사무소")
        for ex in ("0", "1")
        for at in ("0", "1")
    ]
    floors, _ = _floors_for(rows)
    target.assert_unique(floors, "floor_id")


# ── 8. resolve_bld_id / build_units ─────────────────────────────────────────


def _buildings_for(*specs):
    """(pnu, dong) 목록으로 build_buildings 결과를 만든다.

    대장PK는 (pnu, dong) 조합별로 고유한 값을 부여한다 — 실제로도 서로 다른
    건물은 서로 다른 mgmBldrgstPk를 가지므로, 테스트 픽스처가 이를 재현하지
    않으면(같은 PK를 재사용하면) bld_id가 비현실적으로 충돌한다.
    """
    rows = [
        raw_row(pnu, dict(TITLE_ITEM, dongNm=dong, mgmBldrgstPk="PK-{}-{}".format(pnu, dong)))
        for pnu, dong in specs
    ]
    return target.build_buildings(rows)


def _bld_id_for(pnu, dong):
    """_buildings_for()가 만드는 건물의 bld_id를 예측 가능하게 계산한다(테스트 전용).

    bld_id는 이제 pnu + '_' + 대장PK이므로 '_MAIN' 같은 동명칭 폴백 문자열을
    더 이상 가정할 수 없다 — _buildings_for가 부여한 합성 PK를 그대로 재현한다.
    """
    return "{}_PK-{}-{}".format(pnu, pnu, dong)


def test_resolve_bld_id_single_candidate_shortcut_ignores_dong_name():
    """PNU에 건물이 하나뿐이면 동명칭이 일치하든 안 하든 그걸로 확정한다(모호성이 없다)."""
    rows = [raw_row(PNU_A, dict(TITLE_ITEM, mgmBldrgstPk=None, dongNm=""))]
    buildings, stats = target.build_buildings(rows)
    bld_id, reason = target.resolve_bld_id(
        PNU_A, "전혀다른동", None, None, False, buildings, stats["buildings_by_pnu"])
    assert bld_id == PNU_A + "_MAIN"
    assert reason == "PNU 단일 건물로 귀속"


def test_resolve_bld_id_prefers_pk_match_and_is_stable_regardless_of_other_pks():
    """대장PK가 맞으면 다른 건물이 몇 개든, 어떤 PK를 갖든 항상 같은 bld_id로 귀속된다
    (수정 1의 핵심 — 정렬 순번에 의존하지 않는다)."""
    rows = [
        raw_row(PNU_A, dict(TITLE_ITEM, mgmBldrgstPk="PK-1", dongNm="")),
        raw_row(PNU_A, dict(TITLE_ITEM, mgmBldrgstPk="PK-2", dongNm="")),
    ]
    buildings, stats = target.build_buildings(rows)
    bld_id, reason = target.resolve_bld_id(
        PNU_A, "", "PK-2", None, False, buildings, stats["buildings_by_pnu"])
    assert bld_id == PNU_A + "_PK-2"
    assert reason == "대장PK 매칭"


def test_units_resolve_via_pk_even_when_dong_name_differs_from_title():
    """전유부 dongNm이 표제부와 달라도 mgm_pk만 맞으면 정확히 귀속돼야 한다."""
    title_rows = [raw_row(PNU_A, dict(TITLE_ITEM, mgmBldrgstPk="PK-1", dongNm=""))]
    buildings, bstats = target.build_buildings(title_rows)
    expos_rows = [
        raw_row(PNU_A, expos_item(dong_nm="가동", ho_nm="101호", area="30.0", mgm_pk="PK-1")),
    ]

    units, stats = target.build_units(expos_rows, buildings, bstats["buildings_by_pnu"], {})

    assert len(units) == 1
    assert units[0]["bld_id"] == PNU_A + "_PK-1"
    assert stats["resolve_reasons"]["대장PK 매칭"] == 1


def test_resolve_bld_id_falls_back_to_single_building():
    buildings, stats = _buildings_for((PNU_A, ""))
    bld_id, reason = target.resolve_bld_id(
        PNU_A, "가동", None, None, False, buildings, stats["buildings_by_pnu"])
    assert bld_id == _bld_id_for(PNU_A, "")
    assert "단일 건물" in reason


def test_resolve_bld_id_no_building_for_pnu():
    buildings, stats = _buildings_for((PNU_A, ""))
    bld_id, reason = target.resolve_bld_id(
        PNU_B, "", None, None, False, buildings, stats["buildings_by_pnu"])
    assert bld_id is None
    assert "건물 없음" in reason


# ── 8-a. resolve_bld_id 후보 좁히기 (2차 적대검증 Critical 회귀 가드) ───────
#
# 실측(2026-08-08, 강남구 라이브 raw): 표제부 기준 건물 2개 이상인 PNU 117개
# 중 동명칭만으로 못 가르는 23개·전유부 15,656행을 단계별로 좁힌 결과
# ① 동명칭 14,748행(94.2%) ② 대장구분 639행 ③ 건물명 0행 ④ 진짜 판정 불가
# 269행(전부 PNU 1168010100107020022 한 곳 — 집합건물 2개가 동명칭·건물명
# 모두 공란). 아래 테스트는 이 네 갈래를 각각 재현한다.


def test_resolve_bld_id_narrows_by_dong_name_with_two_named_buildings():
    """동명칭이 다른 건물 2개 — 각 행이 자기 동명칭으로 정확히 귀속된다."""
    buildings, bstats = _buildings_for((PNU_A, "가동"), (PNU_A, "나동"))
    rows = [
        raw_row(PNU_A, expos_item(dong_nm="가동", ho_nm="101호", area="30.0")),
        raw_row(PNU_A, expos_item(dong_nm="나동", ho_nm="101호", area="40.0")),
    ]
    units, stats = target.build_units(rows, buildings, bstats["buildings_by_pnu"], {})

    by_bld = {u["bld_id"]: u for u in units}
    assert by_bld[_bld_id_for(PNU_A, "가동")]["excl_area_m2"] == pytest.approx(30.0)
    assert by_bld[_bld_id_for(PNU_A, "나동")]["excl_area_m2"] == pytest.approx(40.0)
    assert stats["resolve_reasons"]["동명칭 일치"] == 2


def test_resolve_bld_id_narrows_by_registry_type_when_dong_name_blank_both():
    """동명칭이 둘 다 공란이면 ①로는 못 가른다 — 대장구분(집합/일반)으로 좁힌다."""
    rows = [
        raw_row(PNU_A, dict(TITLE_ITEM, mgmBldrgstPk="PK-JIPHAP", dongNm="", regstrGbCd="2")),
        raw_row(PNU_A, dict(TITLE_ITEM, mgmBldrgstPk="PK-ILBAN", dongNm="", regstrGbCd="1")),
    ]
    buildings, stats = target.build_buildings(rows)

    bld_id, reason = target.resolve_bld_id(
        PNU_A, "", None, None, True, buildings, stats["buildings_by_pnu"])  # 전유부=집합
    assert bld_id == PNU_A + "_PK-JIPHAP"
    assert reason == "대장구분(집합/일반) 일치"

    bld_id2, reason2 = target.resolve_bld_id(
        PNU_A, "", None, None, False, buildings, stats["buildings_by_pnu"])  # 전유부=일반
    assert bld_id2 == PNU_A + "_PK-ILBAN"
    assert reason2 == "대장구분(집합/일반) 일치"


def test_build_units_resolves_by_registry_type_end_to_end():
    """전유부 행 자신의 regstrGbCd 값으로 대장구분을 좁힌다(build_units 통합 경로)."""
    title_rows = [
        raw_row(PNU_A, dict(TITLE_ITEM, mgmBldrgstPk="PK-JIPHAP", dongNm="", regstrGbCd="2")),
        raw_row(PNU_A, dict(TITLE_ITEM, mgmBldrgstPk="PK-ILBAN", dongNm="", regstrGbCd="1")),
    ]
    buildings, bstats = target.build_buildings(title_rows)
    rows = [raw_row(PNU_A, expos_item(dong_nm="", ho_nm="101호", area="30.0", regstr_gb_cd="1"))]

    units, stats = target.build_units(rows, buildings, bstats["buildings_by_pnu"], {})

    assert len(units) == 1
    assert units[0]["bld_id"] == PNU_A + "_PK-ILBAN"
    assert stats["resolve_reasons"]["대장구분(집합/일반) 일치"] == 1


def test_resolve_bld_id_narrows_by_building_name_when_dong_and_registry_type_tie():
    """동명칭·대장구분이 같고 건물명만 다르면 건물명으로 좁힌다."""
    rows = [
        raw_row(PNU_A, dict(TITLE_ITEM, mgmBldrgstPk="PK-A", dongNm="", bldNm="가동빌딩")),
        raw_row(PNU_A, dict(TITLE_ITEM, mgmBldrgstPk="PK-B", dongNm="", bldNm="나동빌딩")),
    ]
    buildings, stats = target.build_buildings(rows)

    bld_id, reason = target.resolve_bld_id(
        PNU_A, "", None, "나동빌딩", True, buildings, stats["buildings_by_pnu"])
    assert bld_id == PNU_A + "_PK-B"
    assert reason == "건물명 일치"


def test_resolve_bld_id_skips_when_truly_indistinguishable():
    """동명칭·대장구분·건물명 전부 같아 끝까지 안 좁혀지면 임의 귀속하지 않고 스킵한다
    (2차 적대검증 Critical 회귀 가드 — 실측: 강남구 PNU 1168010100107020022 269행이
    이 케이스에 해당한다)."""
    rows = [
        raw_row(PNU_A, dict(TITLE_ITEM, mgmBldrgstPk="PK-A", dongNm="", bldNm="")),
        raw_row(PNU_A, dict(TITLE_ITEM, mgmBldrgstPk="PK-B", dongNm="", bldNm="")),
    ]
    buildings, stats = target.build_buildings(rows)

    bld_id, reason = target.resolve_bld_id(
        PNU_A, "", None, "", True, buildings, stats["buildings_by_pnu"])
    assert bld_id is None
    assert "귀속 불가" in reason


def test_build_units_skips_and_counts_when_truly_indistinguishable():
    title_rows = [
        raw_row(PNU_A, dict(TITLE_ITEM, mgmBldrgstPk="PK-A", dongNm="", bldNm="")),
        raw_row(PNU_A, dict(TITLE_ITEM, mgmBldrgstPk="PK-B", dongNm="", bldNm="")),
    ]
    buildings, bstats = target.build_buildings(title_rows)
    rows = [raw_row(PNU_A, expos_item(dong_nm="", ho_nm="101호"))]

    units, stats = target.build_units(rows, buildings, bstats["buildings_by_pnu"], {})

    assert units == []
    assert stats["counts"]["건물 귀속 실패로 스킵"] == 1
    assert stats["resolve_reasons"]["동명칭·대장구분·건물명으로도 유일하게 좁혀지지 않음(귀속 불가)"] == 1


def test_build_units_excludes_public_area_and_sums_private():
    buildings, bstats = _buildings_for((PNU_A, ""))
    lookup, _ = target.build_floor_use_lookup(
        [raw_row(PNU_A, flr_item())], buildings, bstats["buildings_by_pnu"])
    rows = [
        raw_row(PNU_A, expos_item(ho_nm="101호", area="40.0", gb_cd="1")),
        raw_row(PNU_A, expos_item(ho_nm="101호", area="19.9", gb_cd="1")),  # 같은 호 두 줄 -> 합산
        raw_row(PNU_A, expos_item(ho_nm="101호", area="999.0", gb_cd="2")),  # 공용 -> 제외
    ]
    units, stats = target.build_units(rows, buildings, bstats["buildings_by_pnu"], lookup)

    assert len(units) == 1
    assert units[0]["excl_area_m2"] == pytest.approx(59.9)
    assert units[0]["unit_id"] == _bld_id_for(PNU_A, "") + "_1_101호"
    assert units[0]["floor_no"] == 1
    assert units[0]["ho"] == "101호"
    assert units[0]["floor_use"] == "제1종근린생활시설"
    assert stats["counts"]["공용 등 제외"] == 1


def test_build_units_normalizes_ho_whitespace_into_one_group():
    """'101 호'와 '101호'는 내부 공백만 다를 뿐 같은 호실 — 하나로 합쳐야 한다.

    수정 4 회귀 테스트 — 예전엔 그룹 키(ho.strip())와 unit_id(공백 전부 제거)가
    서로 다른 정규화 강도를 써서, 내부 공백이 있는 hoNm이 섞이면 같은 unit_id를
    두 그룹이 만들면서도 면적은 나뉘어 저장되는 조용한 버그가 잠복해 있었다.
    """
    buildings, bstats = _buildings_for((PNU_A, ""))
    rows = [
        raw_row(PNU_A, expos_item(ho_nm="101 호", area="30.0")),
        raw_row(PNU_A, expos_item(ho_nm="101호", area="29.9")),
    ]
    units, stats = target.build_units(rows, buildings, bstats["buildings_by_pnu"], {})

    assert len(units) == 1
    assert units[0]["ho"] == "101호"
    assert units[0]["excl_area_m2"] == pytest.approx(59.9)
    assert units[0]["unit_id"] == _bld_id_for(PNU_A, "") + "_1_101호"
    assert stats["counts"]["면적 합산 행"] == 2


def test_build_units_splits_same_ho_across_floors():
    """'2동제지하1,2층1층호'처럼 한 호가 여러 층에 걸치면 층마다 별개 unit이 된다."""
    buildings, bstats = _buildings_for((PNU_A, ""))
    rows = [
        raw_row(PNU_A, expos_item(ho_nm="101호", flr_gb_cd="10", flr_no="1", area="30.0")),
        raw_row(PNU_A, expos_item(ho_nm="101호", flr_gb_cd="20", flr_no="1", area="40.0")),
    ]
    units, _ = target.build_units(rows, buildings, bstats["buildings_by_pnu"], {})

    by_floor = {u["floor_no"]: u for u in units}
    assert sorted(by_floor) == [-1, 1]
    assert by_floor[-1]["excl_area_m2"] == pytest.approx(30.0)
    assert by_floor[1]["excl_area_m2"] == pytest.approx(40.0)
    assert by_floor[-1]["unit_id"] != by_floor[1]["unit_id"]


def test_build_units_keeps_unit_when_floor_unmapped():
    buildings, bstats = _buildings_for((PNU_A, ""))
    rows = [raw_row(PNU_A, expos_item(flr_gb_cd="40", flr_no="0", area="10.0"))]
    units, stats = target.build_units(rows, buildings, bstats["buildings_by_pnu"], {})

    assert len(units) == 1
    assert units[0]["floor_no"] is None          # 0이 아니라 NULL
    assert units[0]["unit_id"].endswith("_NA_101호")
    assert sum(stats["floor_unmapped"].values()) == 1


def _named_floor_item(name, flr_no="0", **kw):
    return dict(expos_item(flr_no=flr_no, **kw), flrNoNm=name)


def test_build_units_fills_floor_from_name_when_number_is_zero():
    """번호 0 · 이름 '9층' — 층·열쇠·그 층의 용도가 함께 채워지고 경고에서 빠진다."""
    buildings, bstats = _buildings_for((PNU_A, ""))
    lookup, _ = target.build_floor_use_lookup(
        [raw_row(PNU_A, flr_item(flr_no="9", purpose="업무시설")),
         raw_row(PNU_A, flr_item(flr_gb_cd="10", flr_no="1", purpose="소매점"))],
        buildings, bstats["buildings_by_pnu"])
    rows = [
        raw_row(PNU_A, _named_floor_item("9층", ho_nm="901", area="30.0")),
        raw_row(PNU_A, _named_floor_item("9층", ho_nm="901", area="5.0")),   # 같은 호 두 줄
        raw_row(PNU_A, _named_floor_item("지하1층", ho_nm="B01", flr_gb_cd="10")),
        raw_row(PNU_A, expos_item(ho_nm="301", flr_no="3")),                 # 번호로 정해진 호
    ]
    units, stats = target.build_units(rows, buildings, bstats["buildings_by_pnu"], lookup)

    bld_id = _bld_id_for(PNU_A, "")
    by_ho = {u["ho"]: u for u in units}
    assert len(units) == 3
    assert by_ho["901"]["floor_no"] == 9
    assert by_ho["901"]["unit_id"] == bld_id + "_9_901"      # 예전엔 …_NA_901
    assert by_ho["901"]["floor_use"] == "업무시설"
    assert by_ho["901"]["excl_area_m2"] == pytest.approx(35.0)
    assert by_ho["B01"]["floor_no"] == -1
    assert by_ho["B01"]["unit_id"] == bld_id + "_-1_B01"
    assert by_ho["B01"]["floor_use"] == "소매점"
    assert stats["counts"]["층 이름으로 채운 호"] == 2       # 줄 3이 아니라 호 2
    assert sum(stats["floor_unmapped"].values()) == 0
    assert target.assert_no_zero_floor(units) == 3


def test_build_units_keeps_number_when_name_says_another_floor():
    buildings, bstats = _buildings_for((PNU_A, ""))
    rows = [raw_row(PNU_A, _named_floor_item("5층", flr_no="3"))]
    units, stats = target.build_units(rows, buildings, bstats["buildings_by_pnu"], {})

    assert [u["floor_no"] for u in units] == [3]
    assert stats["counts"]["층 이름으로 채운 호"] == 0


@pytest.mark.parametrize("name_row_first", [False, True])
def test_build_units_leaves_named_row_blank_when_numbered_row_exists(name_row_first):
    """같은 건물·층·호가 번호로 이미 있으면 이름 줄은 비워 둔다 — 면적이 두 배가 되지 않는다."""
    buildings, bstats = _buildings_for((PNU_A, ""))
    numbered = raw_row(PNU_A, expos_item(ho_nm="509호", flr_no="5", area="18.24"))
    named = raw_row(PNU_A, _named_floor_item("5층", ho_nm="509 호", area="18.24"))
    rows = [named, numbered] if name_row_first else [numbered, named]
    units, stats = target.build_units(rows, buildings, bstats["buildings_by_pnu"], {})

    bld_id = _bld_id_for(PNU_A, "")
    assert {u["unit_id"]: u["excl_area_m2"] for u in units} == {
        bld_id + "_5_509호": 18.24, bld_id + "_NA_509호": 18.24}
    assert {u["unit_id"]: u["floor_no"] for u in units} == {
        bld_id + "_5_509호": 5, bld_id + "_NA_509호": None}
    assert stats["counts"]["층 이름으로 채운 호"] == 0
    assert sum(stats["floor_unmapped"].values()) == 1


def test_build_units_fills_named_row_when_numbered_row_is_another_unit():
    """층·호·건물 가운데 하나라도 다르면 다른 호다 — 이름 줄을 채운다."""
    buildings, bstats = _buildings_for((PNU_A, "가동"), (PNU_A, "나동"))
    rows = [
        raw_row(PNU_A, expos_item(ho_nm="509호", flr_no="4", dong_nm="가동")),  # 다른 층
        raw_row(PNU_A, expos_item(ho_nm="508호", flr_no="5", dong_nm="가동")),  # 다른 호
        raw_row(PNU_A, expos_item(ho_nm="509호", flr_no="5", dong_nm="나동")),  # 다른 건물
        raw_row(PNU_A, _named_floor_item("5층", ho_nm="509호", dong_nm="가동")),
    ]
    units, stats = target.build_units(rows, buildings, bstats["buildings_by_pnu"], {})

    assert _bld_id_for(PNU_A, "가동") + "_5_509호" in {u["unit_id"] for u in units}
    assert len(units) == 4
    assert all(u["floor_no"] is not None for u in units)
    assert stats["counts"]["층 이름으로 채운 호"] == 1


@pytest.mark.parametrize("gb,name", [
    ("20", "1~5층"), ("20", ""), ("20", "지하1층"), ("10", "1층"), ("40", "3층"),
])
def test_build_units_leaves_floor_blank_when_name_is_unclear(gb, name):
    buildings, bstats = _buildings_for((PNU_A, ""))
    rows = [raw_row(PNU_A, _named_floor_item(name, flr_gb_cd=gb))]
    units, stats = target.build_units(rows, buildings, bstats["buildings_by_pnu"], {})

    assert units[0]["floor_no"] is None
    assert units[0]["unit_id"].endswith("_NA_101호")
    assert stats["counts"]["층 이름으로 채운 호"] == 0
    assert sum(stats["floor_unmapped"].values()) == 1


def test_floor_rows_do_not_read_name():
    """층별개요 갈래(building_floor·floor_use)는 번호만 본다 — 이름 읽기는 전유부 전용."""
    rows = [raw_row(PNU_A, dict(flr_item(flr_no="0"), flrNoNm="9층"))]
    floors, _ = _floors_for(rows, (PNU_A, ""))
    lookup, _ = _floor_use_for(rows, (PNU_A, ""))

    assert [f["floor_no"] for f in floors] == [None]
    assert lookup == {}


def test_build_units_skips_when_building_ambiguous():
    """동명칭·대장구분·건물명 어느 것도 좁혀주지 못하는 dongNm(공란)이면 스킵한다."""
    buildings, bstats = _buildings_for((PNU_A, "가동"), (PNU_A, "나동"))
    rows = [raw_row(PNU_A, expos_item(dong_nm="다동"))]
    units, stats = target.build_units(rows, buildings, bstats["buildings_by_pnu"], {})

    assert units == []
    assert stats["counts"]["건물 귀속 실패로 스킵"] == 1
    assert stats["resolve_reasons"]["동명칭·대장구분·건물명으로도 유일하게 좁혀지지 않음(귀속 불가)"] == 1


def test_build_units_counts_missing_area():
    buildings, bstats = _buildings_for((PNU_A, ""))
    rows = [raw_row(PNU_A, expos_item(area=""))]
    units, stats = target.build_units(rows, buildings, bstats["buildings_by_pnu"], {})

    assert len(units) == 1
    assert units[0]["excl_area_m2"] is None
    assert stats["counts"]["area 결측"] == 1


def test_build_units_never_produces_zero_floor():
    buildings, bstats = _buildings_for((PNU_A, ""))
    rows = [
        raw_row(PNU_A, expos_item(ho_nm="A", flr_gb_cd="20", flr_no="0")),
        raw_row(PNU_A, expos_item(ho_nm="B", flr_gb_cd="10", flr_no="0")),
        raw_row(PNU_A, expos_item(ho_nm="C", flr_gb_cd="20", flr_no="1")),
    ]
    units, _ = target.build_units(rows, buildings, bstats["buildings_by_pnu"], {})
    assert all(u["floor_no"] != 0 for u in units)
    assert target.assert_no_zero_floor(units) == len(units)


def test_assert_no_zero_floor_raises_on_zero():
    with pytest.raises(RuntimeError, match="층 0"):
        target.assert_no_zero_floor([{"floor_no": 0}])


# ── 9. read_jsonl / latest_batch_by_pnu ─────────────────────────────────────


def test_read_jsonl_reads_and_counts_broken_lines(tmp_path):
    path = os.path.join(str(tmp_path), "title.jsonl")
    with open(path, "w", encoding="utf-8") as fp:
        fp.write(json.dumps(raw_row(PNU_A, TITLE_ITEM), ensure_ascii=False) + "\n")
        fp.write("\n")                      # 빈 줄 — 무시
        fp.write("{깨진 JSON\n")            # 파싱 실패 — broken
        fp.write(json.dumps({"pnu": PNU_B}, ensure_ascii=False) + "\n")  # item 없음 — broken

    rows, broken = target.read_jsonl(path)
    assert len(rows) == 1
    assert rows[0]["item"] == TITLE_ITEM
    assert broken == 2


def test_read_jsonl_missing_file_is_empty():
    rows, broken = target.read_jsonl("존재하지_않는_파일.jsonl")
    assert rows == []
    assert broken == 0


def test_latest_batch_by_pnu_drops_older_duplicate_batch():
    """같은 PNU가 두 번 수집됐으면 늦은 배치만 남겨 면적 이중합산을 막는다."""
    rows = [
        raw_row(PNU_A, expos_item(area="10.0"), fetched_at="2026-08-07T10:00:00+09:00"),
        raw_row(PNU_A, expos_item(area="10.0"), fetched_at="2026-08-08T10:00:00+09:00"),
        raw_row(PNU_B, expos_item(area="20.0"), fetched_at="2026-08-07T10:00:00+09:00"),
    ]
    kept = target.latest_batch_by_pnu(rows)
    assert len(kept) == 2
    assert {r["pnu"] for r in kept} == {PNU_A, PNU_B}
    assert [r for r in kept if r["pnu"] == PNU_A][0]["fetched_at"].startswith("2026-08-08")


def test_latest_batch_by_pnu_keeps_all_rows_of_same_batch():
    rows = [
        raw_row(PNU_A, expos_item(ho_nm="101호"), fetched_at="t1"),
        raw_row(PNU_A, expos_item(ho_nm="102호"), fetched_at="t1"),
    ]
    assert len(target.latest_batch_by_pnu(rows)) == 2


# ── 9-1. verified_latest_batch_by_pnu (독립 코드리뷰 지적 — B2) ──────────────
#
# latest_batch_by_pnu는 파일마다 따로 fetched_at 최댓값만 본다. append_jsonl은
# 아이템을 한 줄씩 순차로 쓰므로, 그 루프 도중 프로세스가 죽으면 "가장 늦은
# 배치"가 일부 행만 쓰인 채로 남을 수 있다. 그래도 latest_batch_by_pnu는
# "가장 늦다"는 이유만으로 그 불완전한 배치를 고르고, 멀쩡한 옛 배치를 밀어낸다.
# verified_latest_batch_by_pnu는 collect_progress가 기록한 "완료 시점 행수"
# (done_counts)로 후보를 검증해 이 함정을 막는다.

T1 = "2026-08-07T10:00:00+09:00"
T2 = "2026-08-08T10:00:00+09:00"


def test_verified_latest_batch_by_pnu_falls_back_when_newest_batch_incomplete():
    """최신 배치(T2)가 크래시로 expos 1건만 쓰였으면, 온전한 옛 배치(T1)로 되돌아간다."""
    title_rows = [raw_row(PNU_A, TITLE_ITEM, fetched_at=T1),
                  raw_row(PNU_A, TITLE_ITEM, fetched_at=T2)]
    flr_rows = [raw_row(PNU_A, flr_item(), fetched_at=T1),
                raw_row(PNU_A, flr_item(), fetched_at=T2)]
    expos_rows = [
        raw_row(PNU_A, expos_item(ho_nm="101호"), fetched_at=T1),
        raw_row(PNU_A, expos_item(ho_nm="102호"), fetched_at=T1),
        raw_row(PNU_A, expos_item(ho_nm="103호"), fetched_at=T1),
        raw_row(PNU_A, expos_item(ho_nm="101호"), fetched_at=T2),  # 크래시로 1건만 쓰임
    ]
    # T1이 온전히 끝났을 때 collect_progress에 저장된 행수: title 1 + flr 1 + expos 3
    done_counts = {PNU_A: 5}

    v_title, v_flr, v_expos = target.verified_latest_batch_by_pnu(
        title_rows, flr_rows, expos_rows, done_counts)

    assert {r["fetched_at"] for r in v_title} == {T1}
    assert {r["fetched_at"] for r in v_flr} == {T1}
    assert len(v_expos) == 3
    assert {r["fetched_at"] for r in v_expos} == {T1}


def test_verified_latest_batch_by_pnu_keeps_current_behavior_for_single_batch():
    """배치가 1개뿐인 PNU(대다수 정상 케이스)는 done_counts와 무관하게 그대로 채택한다."""
    title_rows = [raw_row(PNU_A, TITLE_ITEM)]
    flr_rows = [raw_row(PNU_A, flr_item())]
    expos_rows = [raw_row(PNU_A, expos_item())]

    v_title, v_flr, v_expos = target.verified_latest_batch_by_pnu(
        title_rows, flr_rows, expos_rows, {})   # done_counts가 비어 있어도 무관

    assert v_title == title_rows
    assert v_flr == flr_rows
    assert v_expos == expos_rows


def test_verified_latest_batch_by_pnu_warns_when_no_batch_matches(capsys):
    """done_counts에 그 PNU 기록이 아예 없으면(첫 수집 진행 중 등) 최신 배치를 쓰되 경고한다."""
    title_rows = [raw_row(PNU_A, TITLE_ITEM, fetched_at=T1),
                  raw_row(PNU_A, TITLE_ITEM, fetched_at=T2)]
    flr_rows = [raw_row(PNU_A, flr_item(), fetched_at=T1),
                raw_row(PNU_A, flr_item(), fetched_at=T2)]
    expos_rows = [raw_row(PNU_A, expos_item(), fetched_at=T1),
                  raw_row(PNU_A, expos_item(), fetched_at=T2)]

    v_title, _, _ = target.verified_latest_batch_by_pnu(
        title_rows, flr_rows, expos_rows, {})   # done_counts에 PNU_A 없음

    assert {r["fetched_at"] for r in v_title} == {T2}   # 검증 불가 -> 그래도 최신을 쓴다
    assert "확인할 수 없어" in capsys.readouterr().out


# ── 10. §5.6 보고 재료 ──────────────────────────────────────────────────────


def test_classify_missing_pnu_mountain():
    reason = target.classify_missing_pnu(PNU_MOUNTAIN, set(), set(), set(), set())
    assert "산" in reason


def test_classify_missing_pnu_no_raw_item():
    reason = target.classify_missing_pnu(PNU_A, set(), set(), set(), set())
    assert "raw에 아이템 없음" in reason


def test_classify_missing_pnu_raw_present_but_no_building():
    reason = target.classify_missing_pnu(PNU_A, {PNU_A}, set(), set(), set())
    assert reason == "수집 완료했으나 API 무데이터"


def test_classify_missing_pnu_returns_none_when_matched():
    assert target.classify_missing_pnu(PNU_A, {PNU_A}, {PNU_A}, set(), set()) is None


def test_classify_missing_pnu_unsupported_plat_gb():
    weird = PNU_A[:10] + "9" + PNU_A[11:]
    assert "대지구분 코드 미지원" in target.classify_missing_pnu(weird, set(), set(), set(), set())


def test_classify_missing_pnu_pending_excluded_from_join_denominator():
    reason = target.classify_missing_pnu(PNU_A, set(), set(), {PNU_A}, set())
    assert reason == "미수집(pending)"


def test_classify_missing_pnu_failed_excluded_from_join_denominator():
    reason = target.classify_missing_pnu(PNU_A, set(), set(), set(), {PNU_A})
    assert reason == "수집 실패(failed, 재시도 대상)"


def test_join_rate():
    assert target.join_rate(9, 10) == pytest.approx(90.0)
    assert target.join_rate(0, 0) is None  # 분모 0은 0%가 아니라 측정 불가


def test_find_truncated_pnu_flags_pnu_at_cap():
    rows = [raw_row(PNU_A, expos_item(ho_nm=str(i))) for i in range(5)]
    rows.append(raw_row(PNU_B, expos_item()))
    assert target.find_truncated_pnu(rows, cap=5) == [PNU_A]
    assert target.find_truncated_pnu(rows, cap=6) == []


# ── 11. assert_unique ────────────────────────────────────────────────────────


def test_assert_unique_passes_when_all_distinct():
    assert target.assert_unique([{"bld_id": "a"}, {"bld_id": "b"}], "bld_id") == 2


def test_assert_unique_raises_on_duplicate():
    with pytest.raises(RuntimeError, match="중복"):
        target.assert_unique([{"bld_id": "a"}, {"bld_id": "a"}], "bld_id")


# ── 12. transform / upsert / main (파일·requests 흉내) ──────────────────────


def _write_raw(tmp_path, title=(), flr=(), expos=()):
    raw_dir = str(tmp_path)
    for filename, rows in (
        (target.RAW_TITLE, title),
        (target.RAW_FLR_OULN, flr),
        (target.RAW_EXPOS_AREA, expos),
    ):
        with open(os.path.join(raw_dir, filename), "w", encoding="utf-8") as fp:
            for row in rows:
                fp.write(json.dumps(row, ensure_ascii=False) + "\n")
    return raw_dir


def test_transform_end_to_end(tmp_path):
    raw_dir = _write_raw(
        tmp_path,
        title=[raw_row(PNU_A, TITLE_ITEM)],
        flr=[raw_row(PNU_A, flr_item(purpose="제1종근린생활시설"))],
        expos=[
            raw_row(PNU_A, expos_item(ho_nm="101호", area="30.0")),
            raw_row(PNU_A, expos_item(ho_nm="101호", area="29.9")),
            raw_row(PNU_A, expos_item(ho_nm="공용부", area="500.0", gb_cd="2")),
        ],
    )
    buildings, units, floors, stats = target.transform(raw_dir)

    assert len(buildings) == 1
    assert buildings[0]["bld_id"] == PNU_A + "_" + TITLE_ITEM["mgmBldrgstPk"]
    assert len(units) == 1
    assert units[0]["excl_area_m2"] == pytest.approx(59.9)
    assert units[0]["floor_use"] == "제1종근린생활시설"
    assert len(floors) == 1
    assert floors[0]["bld_id"] == buildings[0]["bld_id"]
    assert floors[0]["floor_no"] == 1
    assert floors[0]["area_m2"] == pytest.approx(500.5)
    assert floors[0]["area_excluded"] is False
    assert stats["pnu_in_raw_title"] == {PNU_A}
    assert stats["truncated_pnus"] == []


def test_transform_fills_floor_use_despite_dong_name_mismatch(tmp_path):
    """표제부 dongNm='' / 층별개요·전유부 dongNm='가동' — 건물이 하나뿐이면 전부 귀속.

    수정 3 회귀 테스트: floor_use가 NULL로 새지 않고 실제로 채워져야 한다.
    """
    raw_dir = _write_raw(
        tmp_path,
        title=[raw_row(PNU_A, dict(TITLE_ITEM, dongNm=""))],
        flr=[raw_row(PNU_A, flr_item(dong_nm="가동", purpose="제2종근린생활시설"))],
        expos=[raw_row(PNU_A, expos_item(dong_nm="가동", ho_nm="101호", area="30.0"))],
    )
    _buildings, units, floors, _stats = target.transform(raw_dir)

    assert len(units) == 1
    assert units[0]["bld_id"] == PNU_A + "_" + TITLE_ITEM["mgmBldrgstPk"]
    assert units[0]["floor_use"] == "제2종근린생활시설"
    # 층 행도 같은 건물로 귀속돼야 한다 — 룩업만 맞고 building_floor가 새면 스택 뷰가 빈다.
    assert len(floors) == 1
    assert floors[0]["bld_id"] == units[0]["bld_id"]


def test_transform_missing_files_yields_empty(tmp_path):
    buildings, units, floors, _ = target.transform(str(tmp_path))
    assert buildings == []
    assert units == []
    assert floors == []


class _FakeResponse:
    def __init__(self, status_code=201, payload=None, text="ok", headers=None):
        self.status_code = status_code
        self._payload = payload
        self.text = text
        self.headers = headers or {}

    def json(self):
        return self._payload


def test_upsert_batch_uses_merge_duplicates(monkeypatch):
    seen = []
    monkeypatch.setattr(
        target.requests, "post",
        lambda url, json=None, headers=None, timeout=None: (
            seen.append({"url": url, "headers": headers, "json": json})
            or _FakeResponse(201)),
    )
    sent = target.upsert_batch("https://x.supabase.co", {"apikey": "k"}, "building",
                               [{"bld_id": "a"}])
    assert sent == 1
    assert seen[0]["headers"]["Prefer"] == "resolution=merge-duplicates,return=minimal"
    assert seen[0]["url"].endswith("/rest/v1/building")


def test_upsert_batch_unknown_table_raises():
    with pytest.raises(ValueError, match="TABLE_UPSERT_RESOLUTION"):
        target.upsert_batch("https://x.supabase.co", {}, "이상한_테이블", [{"x": 1}])


def test_upsert_batch_wraps_network_error(monkeypatch):
    def boom(url, json=None, headers=None, timeout=None):
        raise target.requests.exceptions.ConnectionError("연결 끊김")

    monkeypatch.setattr(target.requests, "post", boom)
    with pytest.raises(RuntimeError, match="다시 실행하면 이어서"):
        target.upsert_batch("https://x.supabase.co", {}, "building", [{"bld_id": "a"}])


def test_rest_count_parses_content_range(monkeypatch):
    monkeypatch.setattr(
        target.requests, "head",
        lambda url, headers=None, timeout=None: _FakeResponse(
            206, headers={"Content-Range": "0-999/64239"}),
    )
    assert target.rest_count("https://x.supabase.co", {}, "unit_business", "select=biz_no") == 64239


def test_rest_count_raises_on_bad_status(monkeypatch):
    monkeypatch.setattr(
        target.requests, "head",
        lambda url, headers=None, timeout=None: _FakeResponse(404, text="not found"),
    )
    with pytest.raises(RuntimeError, match="count 조회 실패"):
        target.rest_count("https://x.supabase.co", {}, "building", "select=pnu")


def test_rest_select_always_includes_order(monkeypatch):
    urls = []

    def fake_get(url, headers=None, timeout=None):
        urls.append(url)
        return _FakeResponse(200, payload=[])

    monkeypatch.setattr(target.requests, "get", fake_get)
    target.rest_select("https://x.supabase.co", {}, "parcel", "select=pnu")
    assert "order=pnu" in urls[0]

    target.rest_select("https://x.supabase.co", {}, "unit_business", "select=pnu",
                       order="snapshot_ym,biz_no")
    assert "order=snapshot_ym,biz_no" in urls[1]


# ── 12-1. delete_stale_units (층이 바뀌면 unit_id가 바뀌어 옛 행이 남는다) ────

PNU_1 = "1" * 19
PERIOD = "202608"


def _fake_delete(sink, status=204):
    def _delete(url, params=None, headers=None, timeout=None):
        sink.append(params)
        return _FakeResponse(status, text="err")
    return _delete


def _progress_says_complete(monkeypatch, counts):
    """collect_progress가 "이 PNU들은 done이고 row_count가 이렇다"고 답하게 만든다."""
    monkeypatch.setattr(target, "fetch_done_row_counts", lambda *a, **kw: dict(counts))


def _call(units, raw_counts, truncated=(), **kw):
    return target.delete_stale_units(
        "https://x.supabase.co", {}, units, PERIOD, raw_counts, truncated, **kw)


def test_delete_stale_units_deletes_only_ids_missing_from_new_set(monkeypatch):
    """복원 전 '_NA_' 행만 지우고, 이번에 계산된 행은 건드리지 않는다."""
    _progress_says_complete(monkeypatch, {PNU_1: 7})
    monkeypatch.setattr(target, "rest_select", lambda *a, **kw: [
        {"unit_id": "B_NA_501호"}, {"unit_id": "B_5_501호"}, {"unit_id": "B_3_101호"},
    ])
    sent = []
    monkeypatch.setattr(target.requests, "delete", _fake_delete(sent))

    units = [{"unit_id": "B_5_501호", "pnu": PNU_1},
             {"unit_id": "B_3_101호", "pnu": PNU_1}]
    assert _call(units, {PNU_1: 7}) == 1
    assert sent[0]["unit_id"] == 'in.("B_NA_501호")'


def test_delete_stale_units_scopes_lookup_to_pnus_in_records(monkeypatch):
    """조회 범위를 raw에 있는 PNU로 좁힌다 — 아직 수집 안 된 지역을 지우면 안 된다."""
    pnu_a, pnu_b = "1168010300100120000", "1168010300100130003"
    _progress_says_complete(monkeypatch, {pnu_a: 3, pnu_b: 4})
    queries = []

    def fake_select(base_url, headers, table, query, **kw):
        queries.append((table, query))
        return []

    monkeypatch.setattr(target, "rest_select", fake_select)
    units = [{"unit_id": "A_1_1호", "pnu": pnu_a}, {"unit_id": "B_1_1호", "pnu": pnu_b}]
    assert _call(units, {pnu_a: 3, pnu_b: 4}) == 0
    assert queries[0][0] == "unit"
    assert "select=unit_id" in queries[0][1]
    assert "pnu=in.({},{})".format(pnu_a, pnu_b) in queries[0][1]


def test_delete_stale_units_quotes_ids_so_commas_do_not_split(monkeypatch):
    """호실명에 콤마가 있어도 값 하나로 전달돼야 한다 (엉뚱한 행 삭제 방지)."""
    _progress_says_complete(monkeypatch, {PNU_1: 2})
    monkeypatch.setattr(target, "rest_select",
                        lambda *a, **kw: [{"unit_id": 'P_1_101,102호'}])
    sent = []
    monkeypatch.setattr(target.requests, "delete", _fake_delete(sent))

    units = [{"unit_id": "P_1_103호", "pnu": PNU_1}]
    assert _call(units, {PNU_1: 2}) == 1
    assert sent[0]["unit_id"] == 'in.("P_1_101,102호")'


def test_pgrst_in_list_escapes_quotes_and_backslashes():
    assert target._pgrst_in_list(['a"b']) == 'in.("a\\"b")'
    assert target._pgrst_in_list(["a\\b"]) == 'in.("a\\\\b")'
    assert target._pgrst_in_list(["a", "b"]) == 'in.("a","b")'


def test_delete_stale_units_sends_nothing_when_all_rows_still_exist(monkeypatch):
    _progress_says_complete(monkeypatch, {PNU_1: 1})
    monkeypatch.setattr(target, "rest_select", lambda *a, **kw: [{"unit_id": "A_1_1호"}])

    def boom(*a, **kw):
        raise AssertionError("지울 행이 없으면 DELETE를 보내면 안 된다")

    monkeypatch.setattr(target.requests, "delete", boom)
    units = [{"unit_id": "A_1_1호", "pnu": PNU_1}]
    assert _call(units, {PNU_1: 1}) == 0


def test_delete_stale_units_empty_records_touches_no_network(monkeypatch):
    def boom(*a, **kw):
        raise AssertionError("빈 입력에 네트워크를 건드리면 안 된다")

    monkeypatch.setattr(target, "fetch_done_row_counts", boom)
    monkeypatch.setattr(target, "rest_select", boom)
    monkeypatch.setattr(target.requests, "delete", boom)
    assert _call([], {}) == 0


def test_delete_stale_units_chunks_deletes(monkeypatch):
    _progress_says_complete(monkeypatch, {PNU_1: 1})
    monkeypatch.setattr(target, "rest_select",
                        lambda *a, **kw: [{"unit_id": "OLD{}".format(i)} for i in range(5)])
    sent = []
    monkeypatch.setattr(target.requests, "delete", _fake_delete(sent))

    units = [{"unit_id": "NEW", "pnu": PNU_1}]
    assert _call(units, {PNU_1: 1}, delete_chunk=2) == 5
    assert len(sent) == 3          # 2 + 2 + 1


def test_delete_stale_units_chunks_pnu_lookups(monkeypatch):
    counts = {str(i).zfill(19): 1 for i in range(5)}
    _progress_says_complete(monkeypatch, counts)
    queries = []
    monkeypatch.setattr(
        target, "rest_select",
        lambda base, h, table, query, **kw: (queries.append(query) or []))

    units = [{"unit_id": "U{}".format(i), "pnu": str(i).zfill(19)} for i in range(5)]
    assert _call(units, counts, pnu_chunk=2) == 0
    assert len(queries) == 3


def test_delete_stale_units_wraps_network_error(monkeypatch):
    _progress_says_complete(monkeypatch, {PNU_1: 1})
    monkeypatch.setattr(target, "rest_select", lambda *a, **kw: [{"unit_id": "OLD"}])

    def boom(url, params=None, headers=None, timeout=None):
        raise target.requests.exceptions.ConnectionError("연결 끊김")

    monkeypatch.setattr(target.requests, "delete", boom)
    with pytest.raises(RuntimeError, match="다시 실행하면"):
        _call([{"unit_id": "NEW", "pnu": PNU_1}], {PNU_1: 1})


def test_delete_stale_units_raises_on_bad_status(monkeypatch):
    _progress_says_complete(monkeypatch, {PNU_1: 1})
    monkeypatch.setattr(target, "rest_select", lambda *a, **kw: [{"unit_id": "OLD"}])
    monkeypatch.setattr(target.requests, "delete", _fake_delete([], status=400))
    with pytest.raises(RuntimeError, match="옛 행 삭제"):
        _call([{"unit_id": "NEW", "pnu": PNU_1}], {PNU_1: 1})


# 아래 4개는 독립 코드리뷰가 지적한 HIGH 결함(원본이 불완전한데도 삭제가 도는
# 경로)의 회귀 테스트다. 삭제는 "그 PNU를 이번에 온전히 다시 계산했다"가
# 증명될 때만 돌아야 한다.


def _explode_on_delete(monkeypatch, why):
    monkeypatch.setattr(target, "rest_select", lambda *a, **kw: [{"unit_id": "OLD"}])

    def boom(*a, **kw):
        raise AssertionError(why)

    monkeypatch.setattr(target.requests, "delete", boom)


def test_delete_stale_units_skips_pnu_when_raw_row_count_mismatches(monkeypatch):
    """raw가 잘렸거나 일부 손상돼 행 수가 모자라면 그 PNU는 손대지 않는다.

    read_jsonl이 깨진 줄을 건너뛰고 나머지를 처리하므로 "행은 있는데 일부만"
    인 상태가 실제로 만들어진다. 그때 옛 행을 지우면 멀쩡한 라이브 행이 사라진다.
    """
    _progress_says_complete(monkeypatch, {PNU_1: 10})     # 수집 당시 10행
    _explode_on_delete(monkeypatch, "원본이 불완전하면 삭제하면 안 된다")
    units = [{"unit_id": "NEW", "pnu": PNU_1}]
    assert _call(units, {PNU_1: 7}) == 0                  # 지금 raw엔 7행뿐


def test_delete_stale_units_skips_pnu_not_marked_done(monkeypatch):
    """collect_progress에 done으로 안 찍힌 PNU는 삭제 범위에서 뺀다."""
    _progress_says_complete(monkeypatch, {})              # done 목록이 비어 있음
    _explode_on_delete(monkeypatch, "done이 아닌 PNU를 삭제하면 안 된다")
    assert _call([{"unit_id": "NEW", "pnu": PNU_1}], {PNU_1: 3}) == 0


def test_delete_stale_units_skips_pnu_with_unknown_row_count(monkeypatch):
    """row_count를 모르면(NULL) 판정 근거가 없으므로 지우지 않는다."""
    _progress_says_complete(monkeypatch, {})              # fetch가 None 행을 걸러낸 결과
    _explode_on_delete(monkeypatch, "판정 근거가 없으면 삭제하면 안 된다")
    assert _call([{"unit_id": "NEW", "pnu": PNU_1}], {PNU_1: 0}) == 0


def test_delete_stale_units_skips_truncated_pnu(monkeypatch):
    """페이지 상한(10,000행)에 잘린 PNU는 행 수가 맞아떨어져도 손대지 않는다.

    잘린 응답은 재수집 때 API가 같은 부분집합을 준다는 보장이 없다. 게다가
    collect_progress.row_count도 잘린 값이 그대로 저장돼 있어 행 수 대조만으론
    걸러지지 않는다 — 그래서 절단 목록을 따로 받아 제외한다.
    """
    _progress_says_complete(monkeypatch, {PNU_1: 10_000})
    _explode_on_delete(monkeypatch, "절단된 PNU를 삭제하면 안 된다")
    units = [{"unit_id": "NEW", "pnu": PNU_1}]
    # 행 수는 정확히 일치하지만 절단 목록에 있으므로 제외돼야 한다
    assert _call(units, {PNU_1: 10_000}, truncated={PNU_1}) == 0


def test_delete_stale_units_subset_raw_dir_deletes_nothing(monkeypatch):
    """--raw-dir로 부분집합 폴더를 가리켜도 파괴적이지 않다.

    부분집합 폴더는 PNU마다 행 수가 원래보다 적으므로 전부 완전성 검사에 걸린다.
    """
    pnus = [str(i).zfill(19) for i in range(3)]
    _progress_says_complete(monkeypatch, {p: 100 for p in pnus})
    _explode_on_delete(monkeypatch, "부분집합 raw로는 삭제하면 안 된다")
    units = [{"unit_id": "U{}".format(i), "pnu": p} for i, p in enumerate(pnus)]
    assert _call(units, {p: 5 for p in pnus}) == 0


def test_fetch_done_row_counts_drops_null_row_count(monkeypatch):
    """row_count가 비어 있는 행은 아예 안 돌려준다 — 모르면 지우지 않기 위해서."""
    monkeypatch.setattr(target, "rest_select", lambda *a, **kw: [
        {"scope_key": "A", "row_count": 12},
        {"scope_key": "B", "row_count": None},
        {"scope_key": None, "row_count": 3},
    ])
    assert target.fetch_done_row_counts("https://x.supabase.co", {}, PERIOD) == {"A": 12}


def test_fetch_done_row_counts_filters_to_done_and_period(monkeypatch):
    queries = []
    monkeypatch.setattr(
        target, "rest_select",
        lambda base, h, table, query, **kw: (queries.append((table, query)) or []))
    target.fetch_done_row_counts("https://x.supabase.co", {}, "202609")
    table, query = queries[0]
    assert table == "collect_progress"
    assert "status=eq.done" in query
    assert "period_key=eq.202609" in query
    assert "collector=eq.{}".format(target.BLDRGST_COLLECTOR) in query


def test_count_raw_rows_by_pnu_sums_across_files():
    title = [{"pnu": "A"}, {"pnu": "B"}]
    flr = [{"pnu": "A"}, {"pnu": "A"}]
    expos = [{"pnu": "B"}, {"pnu": "C"}]
    assert target.count_raw_rows_by_pnu(title, flr, expos) == {"A": 3, "B": 2, "C": 1}


def test_report_join_rate_output(monkeypatch, capsys):
    monkeypatch.setattr(
        target, "fetch_pnu_set",
        lambda base_url, headers, table, query: (
            {PNU_A, PNU_B, PNU_MOUNTAIN} if table == "parcel" else {PNU_A}),
    )
    monkeypatch.setattr(target, "rest_count", lambda *a, **kw: 4)
    monkeypatch.setattr(
        target, "fetch_pnu_list",
        lambda *a, **kw: [PNU_A, PNU_A, PNU_B, PNU_MOUNTAIN],
    )
    monkeypatch.setattr(
        target, "fetch_progress_status_sets",
        lambda *a, **kw: {"done": {PNU_A, PNU_B, PNU_MOUNTAIN}, "pending": set(), "failed": set()},
    )

    target.report_join_rate("https://x.supabase.co", {}, "11680", "202603", "202608", {PNU_A, PNU_B})

    out = capsys.readouterr().out
    assert "33.33%" in out      # (b) done PNU 중 조인 1 / 3
    assert "50.00%" in out      # ②(a)(b) 점포행 — 이 시나리오는 done 커버리지 100%라 우연히 같은 값
    assert "산" in out          # 사유 분류에 산지가 나온다
    assert "잠정치" not in out  # 커버리지 100% — 보류 배너가 없어야 한다


def test_report_join_rate_ub_join_rate_excludes_non_done_pnus(monkeypatch, capsys):
    """②(b) 분모는 done PNU에 속한 점포 행만 — 미수집(pending) PNU의 행이 섞이면
    안 된다(2026-08-08 라이브 적재 후 발견된 수정 3 회귀 가드).

    PNU_A(done, building 있음) 행 2개 + PNU_B(pending, building 없음) 행 2개를
    섞어, ②(b) 분모가 4가 아니라 done 행만인 2여야 함을 확인한다.
    """
    monkeypatch.setattr(
        target, "fetch_pnu_set",
        lambda base_url, headers, table, query: (
            {PNU_A, PNU_B} if table == "parcel" else {PNU_A}),
    )
    monkeypatch.setattr(target, "rest_count", lambda *a, **kw: 4)
    monkeypatch.setattr(
        target, "fetch_pnu_list",
        lambda *a, **kw: [PNU_A, PNU_A, PNU_B, PNU_B],
    )
    monkeypatch.setattr(
        target, "fetch_progress_status_sets",
        lambda *a, **kw: {"done": {PNU_A}, "pending": {PNU_B}, "failed": set()},
    )

    target.report_join_rate("https://x.supabase.co", {}, "11680", "202603", "202608", {PNU_A})

    out = capsys.readouterr().out
    assert "    2 / 4  ->  50.00%" in out               # ②(a) 커버리지: done 행 2 / 전체 4
    assert "    2 / 2  ->  100.00%  [달성]" in out       # ②(b) 조인률: PNU_B의 미수집 행 2건이 분모에서 빠졌다


def test_report_join_rate_no_pending_banner_when_coverage_full(monkeypatch, capsys):
    """수집 커버리지가 100%면 ①·② 어디에도 '잠정치' 보류 배너가 뜨면 안 된다."""
    monkeypatch.setattr(
        target, "fetch_pnu_set",
        lambda base_url, headers, table, query: (
            {PNU_A, PNU_B} if table == "parcel" else {PNU_A, PNU_B}),
    )
    monkeypatch.setattr(target, "rest_count", lambda *a, **kw: 2)
    monkeypatch.setattr(target, "fetch_pnu_list", lambda *a, **kw: [PNU_A, PNU_B])
    monkeypatch.setattr(
        target, "fetch_progress_status_sets",
        lambda *a, **kw: {"done": {PNU_A, PNU_B}, "pending": set(), "failed": set()},
    )

    target.report_join_rate("https://x.supabase.co", {}, "11680", "202603", "202608", {PNU_A, PNU_B})

    out = capsys.readouterr().out
    assert "잠정치" not in out


def test_report_join_rate_shows_coverage_warning_when_not_all_done(monkeypatch, capsys):
    monkeypatch.setattr(
        target, "fetch_pnu_set",
        lambda base_url, headers, table, query: (
            {PNU_A, PNU_B} if table == "parcel" else {PNU_A}),
    )
    monkeypatch.setattr(target, "rest_count", lambda *a, **kw: 0)
    monkeypatch.setattr(target, "fetch_pnu_list", lambda *a, **kw: [])
    monkeypatch.setattr(
        target, "fetch_progress_status_sets",
        lambda *a, **kw: {"done": {PNU_A}, "pending": {PNU_B}, "failed": set()},
    )

    target.report_join_rate("https://x.supabase.co", {}, "11680", "202603", "202608", {PNU_A})

    out = capsys.readouterr().out
    assert "잠정치" in out            # 커버리지 미달 경고
    assert "미수집(pending)" in out   # PNU_B가 building 없는 이유는 pending — 정규화 결함이 아니다


def test_parse_args_defaults_and_overrides():
    opts = target.parse_args([])
    assert opts["sigungu_code"] == "11680"
    assert opts["snapshot_ym"] == "202603"
    assert opts["raw_dir"].endswith(os.path.join("bldrgst", "202608"))

    opts2 = target.parse_args(["--raw-dir", "X", "--snapshot-ym", "202606", "--dry-run"])
    assert opts2["raw_dir"] == "X"
    assert opts2["snapshot_ym"] == "202606"
    assert opts2["dry_run"] is True


def test_assert_tables_exist_passes_when_all_present(monkeypatch):
    monkeypatch.setattr(target.requests, "get",
                        lambda *a, **kw: _FakeResponse(200, text="[]"))
    target.assert_tables_exist("https://x.supabase.co", {}, ("building", "building_floor"))


def test_assert_tables_exist_names_missing_table_and_the_fix(monkeypatch):
    """새 테이블이 없는 DB에 돌리면 아무것도 건드리기 전에 멈추고 조치법을 알려준다."""
    def fake_get(url, params=None, headers=None, timeout=None):
        return _FakeResponse(404 if url.endswith("building_floor") else 200, text="not found")

    monkeypatch.setattr(target.requests, "get", fake_get)
    with pytest.raises(RuntimeError) as e:
        target.assert_tables_exist("https://x.supabase.co", {}, ("building", "building_floor"))
    assert "building_floor" in str(e.value)
    assert "2026-08-07_building_floor.sql" in str(e.value)


def test_assert_tables_exist_raises_on_other_http_error(monkeypatch):
    """404(없음)와 401/500(권한·장애)을 구분한다 — 후자를 '테이블 없음'으로 오진하면 안 된다."""
    monkeypatch.setattr(target.requests, "get",
                        lambda *a, **kw: _FakeResponse(401, text="unauthorized"))
    with pytest.raises(RuntimeError, match="401"):
        target.assert_tables_exist("https://x.supabase.co", {}, ("building",))


def test_main_stops_before_upsert_when_table_missing(tmp_path, monkeypatch, capsys):
    """반쯤 적재된 상태 방지 — 테이블이 없으면 upsert를 단 한 번도 부르면 안 된다."""
    raw_dir = _write_raw(
        tmp_path,
        title=[raw_row(PNU_A, TITLE_ITEM)],
        flr=[raw_row(PNU_A, flr_item())],
        expos=[raw_row(PNU_A, expos_item())],
    )
    monkeypatch.setattr(target, "get_supabase_config", lambda: ("https://x.supabase.co", "k"))
    monkeypatch.setattr(target.requests, "get",
                        lambda url, **kw: _FakeResponse(
                            404 if url.endswith("building_floor") else 200, text="x"))

    def boom(*a, **kw):
        raise AssertionError("테이블이 없으면 적재를 시작하면 안 된다")

    monkeypatch.setattr(target, "upsert_batch", boom)
    monkeypatch.setattr(sys, "argv", ["prog", "--raw-dir", raw_dir])

    assert target.main() == 1
    assert "building_floor" in capsys.readouterr().out


def test_parse_args_missing_value():
    with pytest.raises(ValueError, match="뒤에 값이 필요"):
        target.parse_args(["--raw-dir"])


def test_parse_args_rejects_unknown_flag_like_help():
    """--help 를 조용히 무시하면 dry_run=False 인 실제 실행이 되어버린다(2026-08-08 실사고)."""
    with pytest.raises(ValueError, match="알 수 없는 인자"):
        target.parse_args(["--help"])


def test_parse_args_rejects_typo_does_not_silently_set_dry_run():
    """--dryrun(오타)이 --dry-run으로 조용히 넘어가면 실제 실행이 되어버린다."""
    with pytest.raises(ValueError, match="알 수 없는 인자"):
        target.parse_args(["--dryrun"])


def test_main_dry_run_does_not_touch_db(tmp_path, monkeypatch, capsys):
    raw_dir = _write_raw(
        tmp_path,
        title=[raw_row(PNU_A, TITLE_ITEM)],
        flr=[raw_row(PNU_A, flr_item())],
        expos=[raw_row(PNU_A, expos_item())],
    )

    def boom(*a, **kw):
        raise AssertionError("--dry-run 은 DB에 손대면 안 된다")

    monkeypatch.setattr(target, "get_supabase_config", boom)
    monkeypatch.setattr(target, "upsert_batch", boom)
    monkeypatch.setattr(sys, "argv", ["prog", "--raw-dir", raw_dir, "--dry-run"])

    assert target.main() == 0
    out = capsys.readouterr().out
    assert "building" in out
    assert "DB 적재" in out


def test_main_dry_run_prints_units_filled_from_floor_name(tmp_path, monkeypatch, capsys):
    raw_dir = _write_raw(
        tmp_path,
        title=[raw_row(PNU_A, TITLE_ITEM)],
        expos=[raw_row(PNU_A, _named_floor_item("9층", ho_nm="901")),
               raw_row(PNU_A, _named_floor_item("8층", ho_nm="801"))],
    )
    monkeypatch.setattr(sys, "argv", ["prog", "--raw-dir", raw_dir, "--dry-run"])

    assert target.main() == 0
    lines = [ln.split() for ln in capsys.readouterr().out.splitlines()]
    assert ["층", "이름으로", "채운", "호", "2"] in lines


def test_main_returns_1_when_raw_dir_missing(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["prog", "--raw-dir", "없는폴더", "--dry-run"])
    assert target.main() == 1


def test_main_loads_and_reports(tmp_path, monkeypatch, capsys):
    raw_dir = _write_raw(
        tmp_path,
        title=[raw_row(PNU_A, TITLE_ITEM)],
        flr=[raw_row(PNU_A, flr_item())],
        expos=[raw_row(PNU_A, expos_item())],
    )
    sent = {}
    monkeypatch.setattr(target, "get_supabase_config", lambda: ("https://x.supabase.co", "k"))
    monkeypatch.setattr(
        target, "upsert_batch",
        lambda base_url, headers, table, rows, batch_size=target.BATCH_SIZE: (
            sent.__setitem__(table, len(rows)) or len(rows)),
    )
    monkeypatch.setattr(target, "report_join_rate", lambda *a, **kw: None)
    # 적재 뒤 옛 unit 행 정리가 DB를 조회한다 — 기존 행이 없는 상태로 흉내낸다.
    monkeypatch.setattr(target, "rest_select", lambda *a, **kw: [])
    monkeypatch.setattr(target, "assert_tables_exist", lambda *a, **kw: None)
    monkeypatch.setattr(sys, "argv", ["prog", "--raw-dir", raw_dir])

    assert target.main() == 0
    assert sent == {"building": 1, "building_floor": 1, "unit": 1}
    out = capsys.readouterr().out
    assert "적재 완료" in out
    assert "옛 행 정리: building_floor 0행 / unit 0행" in out


# ── 12-2. --building-only (물결 2-1 칸 채우기) — 가장 낮은 경계(HTTP)만 흉내 ──────


def test_parse_args_building_only_flag():
    assert target.parse_args([])["building_only"] is False
    assert target.parse_args(["--building-only", "--raw-dir", "X"])["building_only"] is True
    assert target.parse_args(["--building-only", "--raw-dir", "X", "--dry-run"])["dry_run"] is True


def test_building_only_without_raw_dir_is_an_error(monkeypatch, capsys):
    """기본 원본(강남 API 시범분)으로 돌면 일괄 파일 값이 옛 원본으로 덮인다 — --raw-dir 없으면 멈춘다."""
    with pytest.raises(ValueError, match="--raw-dir"):
        target.parse_args(["--building-only"])
    with pytest.raises(ValueError, match="--raw-dir"):
        target.parse_args(["--building-only", "--dry-run"])
    # 평소 적재는 예전처럼 기본 원본을 쓴다(이 규칙은 --building-only 에만).
    assert target.parse_args([])["raw_dir"].endswith(os.path.join("bldrgst", "202608"))

    def boom(*a, **kw):
        raise AssertionError("인자 오류면 아무것도 읽거나 쓰면 안 된다")

    monkeypatch.setattr(target, "transform", boom)
    monkeypatch.setattr(target, "upsert_batch", boom)
    monkeypatch.setattr(sys, "argv", ["prog", "--building-only"])
    assert target.main() == 2
    assert "--raw-dir" in capsys.readouterr().out


def _fake_http(monkeypatch, sink):
    """requests 의 GET·POST·DELETE·HEAD 만 흉내 낸다(적재기 함수는 하나도 안 바꾼다).

    GET = 빈 목록(표 있음 · collect_progress 0줄) · POST = 201 · DELETE = 204 · HEAD = 0건.
    sink 에 (방법, 표 이름) 을 차례로 적는다.
    """
    def table_of(url):
        return url.split("/rest/v1/", 1)[1].split("?", 1)[0]

    def fake_get(url, params=None, headers=None, timeout=None):
        sink.append(("GET", table_of(url)))
        return _FakeResponse(200, payload=[], text="[]")

    def fake_post(url, json=None, headers=None, timeout=None):
        sink.append(("POST", table_of(url)))
        return _FakeResponse(201)

    def fake_delete(url, params=None, headers=None, timeout=None):
        sink.append(("DELETE", table_of(url)))
        return _FakeResponse(204)

    def fake_head(url, headers=None, timeout=None):
        sink.append(("HEAD", table_of(url)))
        return _FakeResponse(200, headers={"Content-Range": "*/0"})

    monkeypatch.setattr(target.requests, "get", fake_get)
    monkeypatch.setattr(target.requests, "post", fake_post)
    monkeypatch.setattr(target.requests, "delete", fake_delete)
    monkeypatch.setattr(target.requests, "head", fake_head)
    monkeypatch.setenv("SANGGA_SUPABASE_URL", "https://x.supabase.co")
    monkeypatch.setenv("SANGGA_SUPABASE_SERVICE_KEY", "k")


def _raw_with_floor_and_unit(tmp_path):
    return _write_raw(
        tmp_path,
        title=[raw_row(PNU_A, SPEC_ITEM)],
        flr=[raw_row(PNU_A, flr_item())],
        expos=[raw_row(PNU_A, expos_item())],
    )


def _posted(sink):
    return [t for m, t in sink if m == "POST"]


def test_main_building_only_writes_only_building(tmp_path, monkeypatch, capsys):
    """⛔ 층·호실 upsert·옛 행 정리를 부르지 않는다 — 쓰기는 building 한 번뿐."""
    raw_dir = _raw_with_floor_and_unit(tmp_path)
    sink = []
    _fake_http(monkeypatch, sink)
    monkeypatch.setattr(sys, "argv", ["prog", "--raw-dir", raw_dir, "--building-only"])

    assert target.main() == 0
    assert _posted(sink) == ["building"]
    assert [t for m, t in sink if m == "DELETE"] == []
    assert not any(t in ("building_floor", "unit") for _, t in sink), sink
    out = capsys.readouterr().out
    # 끝 줄 — 계산한 행 수와 보낸 행 수를 함께 적는다. ⚠️ upsert 가 실패하면 그 전에 예외로 멈추므로
    #    성공하면 둘은 늘 같다(return=minimal 이라 서버가 실제로 고친 행 수는 모른다 — 2026-10-12 재검사관)
    assert "적재 완료(--building-only): building 계산 1행 · 올림 1행" in out


def test_main_without_building_only_does_write_floor_and_unit(tmp_path, monkeypatch):
    """양성 대조 — 같은 가짜 HTTP 가 평소 적재의 층·호실 쓰기는 **본다**(위 시험이 헛돌지 않는다)."""
    raw_dir = _raw_with_floor_and_unit(tmp_path)
    sink = []
    _fake_http(monkeypatch, sink)
    monkeypatch.setattr(sys, "argv", ["prog", "--raw-dir", raw_dir])

    assert target.main() == 0
    assert _posted(sink) == ["building", "building_floor", "unit"]


# ── 12-3. 이름으로 층을 채운 호의 옛 줄 정리 — 줄을 담아 두는 가짜 창고에 main 을 돌린다 ──


class _FakeStore:
    """PostgREST 의 upsert·조회·열쇠 목록 삭제만 흉내 내는 창고. 진행표는 progress 로 준다."""

    KEYS = {"building": "bld_id", "building_floor": "floor_id", "unit": "unit_id"}

    def __init__(self, monkeypatch, units, progress=()):
        self.tables = {t: {} for t in self.KEYS}
        self.tables["unit"] = {u["unit_id"]: dict(u) for u in units}
        self.progress = list(progress)
        self.calls = []
        self.delete_status = 200
        _fake_http(monkeypatch, [])
        for name in ("get", "post", "delete"):
            monkeypatch.setattr(target.requests, name, getattr(self, name))
        monkeypatch.setattr(target, "report_join_rate", lambda *a, **kw: None)

    def get(self, url, params=None, headers=None, timeout=None):
        table = url.split("/rest/v1/", 1)[1].split("?", 1)[0]
        rows = self.progress if table == "collect_progress" else list(self.tables[table].values())
        return _FakeResponse(200, payload=rows, text="[]")

    def post(self, url, json=None, headers=None, timeout=None):
        table = url.rsplit("/", 1)[1]
        self.calls.append(("POST", table))
        for row in json:
            self.tables[table][row[self.KEYS[table]]] = row
        return _FakeResponse(201)

    def delete(self, url, params=None, headers=None, timeout=None):
        table = url.rsplit("/", 1)[1]
        self.calls.append(("DELETE", table))
        if self.delete_status >= 300:
            return _FakeResponse(self.delete_status, text="err")
        key = self.KEYS[table]
        assert set(params) <= {key, "select"}, params          # 열쇠 목록 말고 다른 조건은 없다
        assert params[key].startswith("in.(") and params[key].endswith(")")
        ids = json.loads("[" + params[key][len("in.("):-1] + "]")
        gone = [self.tables[table].pop(i) for i in ids if i in self.tables[table]]
        return _FakeResponse(200, payload=[{key: g[key]} for g in gone])

    def areas(self):
        return {k: v["excl_area_m2"] for k, v in self.tables["unit"].items()}


BLD_A = PNU_A + "_" + TITLE_ITEM["mgmBldrgstPk"]


def _old_unit(unit_id, area):
    return {"unit_id": unit_id, "excl_area_m2": area}


def _raw_with_named_units(tmp_path):
    """901 = 이름에만 층 · 301 = 번호 · 509 = 번호 줄과 이름 줄이 함께(이름 줄은 비워 둔다)
    · 702 = 이름 줄 + 각층 줄(층 빈 줄이 이번에도 남는다)."""
    return _write_raw(
        tmp_path,
        title=[raw_row(PNU_A, TITLE_ITEM)],
        flr=[raw_row(PNU_A, flr_item())],
        expos=[raw_row(PNU_A, i) for i in (
            _named_floor_item("9층", ho_nm="901", area="30.0"),
            expos_item(ho_nm="301", flr_no="3", area="20.0"),
            expos_item(ho_nm="509", flr_no="5", area="18.24"),
            _named_floor_item("5층", ho_nm="509", area="18.24"),
            _named_floor_item("7층", ho_nm="702", area="11.0"),
            _named_floor_item("각층", ho_nm="702", area="4.0", flr_gb_cd="40"),
        )],
    )


# 이름을 읽기 전의 적재기가 같은 원본으로 담아 둔 호
OLD_UNITS = [
    _old_unit(BLD_A + "_NA_901", 30.0),
    _old_unit(BLD_A + "_3_301", 20.0),
    _old_unit(BLD_A + "_5_509", 18.24),
    _old_unit(BLD_A + "_NA_509", 18.24),
    _old_unit(BLD_A + "_NA_702", 15.0),
]
NEW_AREAS = {
    BLD_A + "_9_901": 30.0,
    BLD_A + "_3_301": 20.0,
    BLD_A + "_5_509": 18.24,
    BLD_A + "_NA_509": 18.24,
    BLD_A + "_7_702": 11.0,
    BLD_A + "_NA_702": 4.0,
}


def _run_main(monkeypatch, raw_dir, *flags):
    monkeypatch.setattr(sys, "argv", ["prog", "--raw-dir", raw_dir, *flags])
    return target.main()


@pytest.mark.parametrize("truncated", [False, True])
def test_main_leaves_one_row_per_unit_without_progress_table(tmp_path, monkeypatch, capsys, truncated):
    """진행표가 비어도(일괄 변환본) · 절단된 땅이어도 옛 층 빈 줄이 남지 않는다."""
    if truncated:
        monkeypatch.setattr(target, "find_truncated_pnu", lambda rows: [PNU_A])
    stranger = _old_unit("다른땅_PK_NA_901", 7.0)       # 이번 실행과 무관한 층 빈 줄
    store = _FakeStore(monkeypatch, OLD_UNITS + [stranger])

    assert _run_main(monkeypatch, _raw_with_named_units(tmp_path)) == 0

    assert store.areas() == {**NEW_AREAS, "다른땅_PK_NA_901": 7.0}
    assert sum(store.areas().values()) == pytest.approx(
        sum(u["excl_area_m2"] for u in OLD_UNITS) + 7.0)
    assert store.calls == [("POST", "building"), ("POST", "building_floor"), ("POST", "unit"),
                           ("DELETE", "unit")]          # 새 줄을 다 올린 뒤에 지운다
    assert "이름으로 채워 옛 줄을 지운 호 1\n" in capsys.readouterr().out


@pytest.mark.parametrize("status", [400, 500])
def test_main_reports_leftover_rows_when_delete_fails_and_rerun_cleans(
        tmp_path, monkeypatch, capsys, status):
    raw_dir = _raw_with_named_units(tmp_path)
    store = _FakeStore(monkeypatch, OLD_UNITS)
    store.delete_status = status

    assert _run_main(monkeypatch, raw_dir) == 1
    out = capsys.readouterr().out
    assert "옛 줄 1개가 남았습니다 — 같은 명령을 다시 돌리면 지워집니다" in out
    assert "적재 완료" not in out
    assert BLD_A + "_NA_901" in store.areas()

    store.delete_status = 200
    assert _run_main(monkeypatch, raw_dir) == 0
    assert store.areas() == NEW_AREAS
    assert _run_main(monkeypatch, raw_dir) == 0           # 한 번 더 돌려도 그대로
    assert store.areas() == NEW_AREAS
    assert "이름으로 채워 옛 줄을 지운 호 0\n" in capsys.readouterr().out


def test_main_deletes_old_row_only_in_the_building_that_was_filled(tmp_path, monkeypatch):
    """가동 901 만 이름으로 층이 채워졌다 — 같은 호 이름을 쓰는 나동의 옛 층 빈 줄은 그대로 둔다."""
    dongs = ("가동", "나동")
    raw_dir = _write_raw(
        tmp_path,
        title=[raw_row(PNU_A, dict(TITLE_ITEM, dongNm=d, mgmBldrgstPk="PK-{}-{}".format(PNU_A, d)))
               for d in dongs],
        flr=[raw_row(PNU_A, flr_item())],
        expos=[raw_row(PNU_A, _named_floor_item("9층", ho_nm="901", dong_nm="가동", area="30.0")),
               raw_row(PNU_A, expos_item(ho_nm="301", flr_no="3", dong_nm="나동", area="20.0"))],
    )
    ga, na = (_bld_id_for(PNU_A, d) for d in dongs)
    store = _FakeStore(monkeypatch, [_old_unit(ga + "_NA_901", 30.0), _old_unit(na + "_NA_901", 7.0)])

    assert _run_main(monkeypatch, raw_dir) == 0
    assert store.areas() == {ga + "_9_901": 30.0, na + "_3_301": 20.0, na + "_NA_901": 7.0}


def test_main_dry_run_only_counts_rows_to_delete(tmp_path, monkeypatch, capsys):
    store = _FakeStore(monkeypatch, OLD_UNITS)

    assert _run_main(monkeypatch, _raw_with_named_units(tmp_path), "--dry-run") == 0
    assert "지울 옛 줄 1개" in capsys.readouterr().out
    assert store.calls == []
    assert len(store.areas()) == len(OLD_UNITS)


def test_main_still_cleans_by_progress_when_it_matches(tmp_path, monkeypatch):
    """진행표가 맞는 땅은 기존 정리(delete_stale_units)도 돈다 — 이번 호는 하나도 안 지운다."""
    raw_dir = _raw_with_named_units(tmp_path)
    store = _FakeStore(monkeypatch, OLD_UNITS + [_old_unit(BLD_A + "_4_404", 9.0)],
                       progress=[{"scope_key": PNU_A, "row_count": 1 + 1 + 6}])

    assert _run_main(monkeypatch, raw_dir) == 0
    assert store.areas() == NEW_AREAS


def test_delete_replaced_units_splits_batches_and_counts_leftovers(monkeypatch):
    sent = []

    def fake_delete(url, params=None, headers=None, timeout=None):
        sent.append((params["unit_id"], headers["Prefer"]))
        if len(sent) == 2:
            raise target.requests.ConnectionError("끊김")
        return _FakeResponse(200, payload=[{"unit_id": "x"}] * 2)

    monkeypatch.setattr(target.requests, "delete", fake_delete)
    with pytest.raises(RuntimeError, match="옛 줄 3개가 남았습니다"):
        target.delete_replaced_units(
            "https://x.supabase.co", {}, ["B_NA_1", "B_NA_2", "B_NA_3", "B_NA_4", "B_NA_5"],
            delete_chunk=2)
    assert sent == [('in.("B_NA_1","B_NA_2")', "return=representation"),
                    ('in.("B_NA_3","B_NA_4")', "return=representation")]


def test_delete_replaced_units_sends_100_keys_per_request_by_default(monkeypatch):
    """열쇠는 주소에 실린다 — 한 번에 너무 많이 보내면 주소가 길어져 서버가 거절한다."""
    sizes = []

    def fake_delete(url, params=None, headers=None, timeout=None):
        sizes.append(params["unit_id"].count("_NA_"))
        return _FakeResponse(200, payload=[])

    monkeypatch.setattr(target.requests, "delete", fake_delete)
    target.delete_replaced_units(
        "https://x.supabase.co", {}, ["B_NA_{}".format(i) for i in range(101)])
    assert sizes == [100, 1]


@pytest.mark.parametrize("replaced,named_count", [
    (["B_9_901"], 5),                  # 층이 든 열쇠
    (["남의건물_NA_901"], 5),          # 이번에 계산하지 않은 건물
    (["B_9_가_NA_나"], 5),             # 호 이름에 _NA_ 가 든 층 있는 열쇠
    (["B_NA_509"], 5),                 # 이번 결과에 있는 열쇠
    (["B_NA_901", "B_NA_902"], 1),     # 이름으로 채운 호보다 많다
])
def test_assert_replaced_unit_ids_stops_on_anything_else(replaced, named_count):
    units = [{"bld_id": "B", "unit_id": "B_9_901"}, {"bld_id": "B", "unit_id": "B_NA_509"}]
    with pytest.raises(RuntimeError, match="멈춥니다"):
        target.assert_replaced_unit_ids(replaced, units, named_count)


def test_transform_checks_replaced_ids_before_anything_is_written(tmp_path, monkeypatch):
    """지울 목록이 이상하면 창고에 한 줄도 쓰기 전에 멈춘다."""
    store = _FakeStore(monkeypatch, OLD_UNITS)
    real = target.build_units

    def broken_build_units(*args):
        units, stats = real(*args)
        return units, dict(stats, replaced_unit_ids=[BLD_A + "_3_301"])

    monkeypatch.setattr(target, "build_units", broken_build_units)
    assert _run_main(monkeypatch, _raw_with_named_units(tmp_path)) == 1
    assert store.calls == []


def test_main_building_only_sends_the_spec_columns(tmp_path, monkeypatch):
    """보낸 building 행에 새 칸 8개가 원값대로 실린다(가장 낮은 경계에서 본다)."""
    raw_dir = _raw_with_floor_and_unit(tmp_path)
    bodies = []
    _fake_http(monkeypatch, [])

    def fake_post(url, json=None, headers=None, timeout=None):
        bodies.append((url, json))
        return _FakeResponse(201)

    monkeypatch.setattr(target.requests, "post", fake_post)
    monkeypatch.setattr(sys, "argv", ["prog", "--raw-dir", raw_dir, "--building-only"])

    assert target.main() == 0
    assert len(bodies) == 1 and bodies[0][0].endswith("/rest/v1/building")
    row = bodies[0][1][0]
    assert [row[k] for k in SPEC_KEYS] == [2, 1, 0, "철근콘크리트구조", True, None, "1+", None]
    assert "updated_at" not in row            # 기존 레코드에 없는 칸 — 건드리지 않는다
    # ⓘ 2026-10-15 — 평소 적재는 updated_at 을 싣지만 칸 채우기는 뺀다(대장 판 표지 ⓓ 를 속이지 않게 ·
    #   평소 경로는 아래 test_main_normal_load_sends_run_loaded_at 이 본다).


def _posted_building_row(tmp_path, monkeypatch, argv):
    raw_dir = _raw_with_floor_and_unit(tmp_path)
    bodies = []
    _fake_http(monkeypatch, [])

    def fake_post(url, json=None, headers=None, timeout=None):
        bodies.append((url, json))
        return _FakeResponse(201)

    monkeypatch.setattr(target.requests, "post", fake_post)
    monkeypatch.setattr(sys, "argv", ["prog", "--raw-dir", raw_dir] + argv)
    assert target.main() == 0
    rows = [json for url, json in bodies if url.endswith("/rest/v1/building")]
    assert len(rows) == 1
    return rows[0][0]


def test_main_normal_load_sends_run_loaded_at(tmp_path, monkeypatch):
    """평소 적재(판 적재)는 갱신 행도 updated_at 이 바뀌게 RUN_LOADED_AT 을 싣는다(2026-10-15a ⓓ 의 전제)."""
    assert _posted_building_row(tmp_path, monkeypatch, [])["updated_at"] == target.RUN_LOADED_AT


def test_without_loaded_at_leaves_the_input_alone():
    rec = target.build_building_record(PNU_A, TITLE_ITEM)
    out = target.without_loaded_at([rec])
    assert "updated_at" not in out[0] and "updated_at" in rec
    assert {k: v for k, v in rec.items() if k != "updated_at"} == out[0]


def test_main_building_only_dry_run_touches_nothing(tmp_path, monkeypatch, capsys):
    """--dry-run 과 함께면 쓰기 0 — HTTP 를 한 번도 부르지 않고 건물 수만 찍는다."""
    raw_dir = _raw_with_floor_and_unit(tmp_path)
    sink = []
    _fake_http(monkeypatch, sink)
    monkeypatch.setattr(sys, "argv", ["prog", "--raw-dir", raw_dir, "--building-only", "--dry-run"])

    assert target.main() == 0
    assert sink == []
    out = capsys.readouterr().out
    assert "building 1행 (would-upsert)" in out
    assert "building_floor" not in out        # 층·호실 보고를 찍지 않는다
