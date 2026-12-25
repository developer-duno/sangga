# -*- coding: utf-8 -*-
"""
소상공인 상권정보 분기 스냅샷 CSV → Supabase 적재 (parcel + unit_business)

Phase 1 ③ 강남구 2026Q1 적재. `docs/상세계획.md` §5.6(품질 지표)·§4.2(PNU 조립)·
`anthropic-skills:budongsan-data` 규격을 따른다.

무엇을 하나:
  1. data/raw/sangkwon/*.csv (전국 17개 시도 파일)를 훑어 --sigungu-code(기본
     11680=강남구)에 해당하는 행만 추출한다. 상권정보에는 PNU(지번코드)가 이미
     있으므로 이걸 마스터로 삼는다(스킬 규격 "PNU 조립" 절).
  2. PNU 단위로 중복 제거해 parcel 테이블 행을 만든다 (공시지가·도로접면 등
     이 소스에 없는 필드는 비워두고 이후 수집기가 채운다 — upsert가 payload에
     없는 컬럼은 건드리지 않으므로 안전).
  3. 행 단위로 unit_business 테이블 행(분기 스냅샷, append only)을 만든다.
     §3.3 실측대로 이 소스의 호정보는 100% 결측이므로 unit_id는 항상 NULL —
     호실 축(unit/building)은 건축물대장 전유부가 있어야 채울 수 있다(§5.1
     의존순서). 그 규모 산정은 --dry-run 출력의 "건축물대장 다음 단계" 참고.
  4. 층정보는 scripts/normalize_floor.py의 normalize_floor()로 정규화한다
     (재구현 금지 — 이 프로젝트의 정본). 숫자 없이 지하 표시만 있는 값(실측 '지')은 층을
     비워 둔 채 floor_basement_unknown=true 로 따로 적는다(같은 파일의 is_basement_without_number ·
     물결 2-2c). 실적재는 시·도별 'true 수 = 원본 '지' 수' 관문을 첫 upsert 전에 통과해야 하고,
     새 분기 전국 적재 뒤에는 그 분기 null 행 0 을 확인한 뒤에만 표지를 올린다.

이어받기(collect_progress)를 쓰지 않는 이유:
  이 스크립트는 이미 로컬에 받아둔 CSV를 한 번 훑어 적재하는 로컬 배치 작업이라
  (API 호출이 아님) load_bjd_code.py와 동일하게 collect_progress가 필요 없다.
  upsert 자체가 멱등이라(parcel=merge-duplicates, unit_business=ignore-duplicates
  — 아래 TABLE_UPSERT_RESOLUTION 참조) 중간에 실패해도 재실행하면 안전하다.
  unit_business는 append-only 불변식(schema.sql "절대 UPDATE/DELETE 하지 않는다")
  때문에 재실행해도 기존 분기 스냅샷 행을 덮어쓰지 않고 신규 행만 추가된다.

메모리(2026-08-10 추가 — 전국 모드 대비):
  시도 CSV 1개를 다 읽을 때마다 그 파일 몫만 적재하고 버퍼를 비운다. 전국은
  parcel 약 110만·unit_business 약 270만 후보라 전부 모아두면 2GB를 넘는다
  (실측: unit_business 1행당 614바이트, 가장 큰 경기 671,649행 = 약 413MB).
  파일 단위로 끊으면 한 번에 들고 있는 것이 가장 큰 시도 1개분뿐이다.

왜 필지 순서로 넣나 (2026-09-27 P9):
  표는 넣은 순서대로 창고(디스크 쪽)에 쌓인다. 원본 순서 그대로면 한 땅의 점포(평균 3.7개)가
  3.7쪽에 하나씩 흩어져, 건물 하나를 볼 때마다 점포 수만큼 쪽을 꺼낸다. 그래서 unit_business
  행을 **시·도 파일 단위로** pnu 오름차순(pnu 없는 행은 맨 뒤, 같은 pnu 안은 원래 순서)으로
  정렬해 보낸다. 이미 들고 있는 파일 버퍼를 제자리 정렬하므로 메모리는 거의 안 는다.
  넣는 행 집합은 그대로다(같은 biz_no 중복이 없을 때 — 아래 ⚠️). ⚠️ 효과는 **다음 분기 적재부터** — 이미 들어간 분기
  행은 자리가 안 바뀐다(append-only 라 다시 넣지도 않는다).
  ⚠️ 중복 biz_no: PK (snapshot_ym, biz_no) + ignore-duplicates 라 먼저 들어간 행이 남는다.
  한 파일에 같은 biz_no 가 다른 pnu 로 두 번 있으면 정렬이 남는 쪽을 바꿀 수 있다.
  · 전국 모드: 기대값이 전체 행 수라 순서와 무관하게 교차검증(행 수 대조 — 직통 연결)이 불일치를 낸다.
  · 시군구 모드(예: 11,30): 기대값이 유효 pnu 행 수(ub_with_pnu_count)이고 REST 도 pnu 접두로
    센다. (유효 pnu 행, pnu 없는 행)이 같은 biz_no 로 짝지으면 정렬 뒤 유효 행이 늘 먼저 들어가
    **조용히 통과한다**(정렬 전에는 원본 순서에 따라 불일치가 날 수도 있었다). 데이터로는 유효
    pnu 행이 남는 편이 낫다(건물에 붙는다) — 다만 중복 자체는 더 이상 이 대조로 안 드러난다.
  · 어느 모드든 불일치 판정은 모든 배치가 커밋된 **뒤의** exit 1 이다 — 멈추는 것이 아니라
    알리는 것이고, 이미 들어간 행은 남는다(append-only).

끝의 점포 줄 수 세기 (2026-12-25 고침):
  전국 모드는 점포 줄 수·null 수를 **직통 연결**(.env 의 SANGGA_DATABASE_URL · psql)로 센다 — REST 는
  8초 제한이라 270만 줄을 못 세고 HTTP 500 을 냈다. 그 연결은 첫 upsert 전에 한 번 확인한다.
  시군구 모드와 필지 세기는 REST 그대로다.

사용법:
  python scripts/collectors/load_sangkwon_snapshot.py --dry-run
  python scripts/collectors/load_sangkwon_snapshot.py
  python scripts/collectors/load_sangkwon_snapshot.py --sigungu-code 11440 --gu-name 마포구
  python scripts/collectors/load_sangkwon_snapshot.py --sigungu-code all --dry-run
  python scripts/collectors/load_sangkwon_snapshot.py --dir data/raw/sangkwon_backfill/2015Q4 --snapshot-ym 201512
"""

import csv
import os
import re
import subprocess
import sys
import time
from collections import Counter

import requests
from dotenv import load_dotenv

# scripts/ 를 sys.path에 넣어 normalize_floor를 import (재구현 금지 — 정본 재사용)
_SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import publish_snapshot  # noqa: E402  (직통 연결로 세는 길을 그대로 쓴다)
from normalize_floor import is_basement_without_number, normalize_floor  # noqa: E402
from check_data_quality import (  # noqa: E402
    ENCODING_CANDIDATES,
    PNU_RE,
    collect_csv_files,
    raise_field_size_limit,
)

# ── 설정 ──────────────────────────────────────────────────────────────────────

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_DATA_DIR = os.path.join(PROJECT_ROOT, "data", "raw", "sangkwon")

DEFAULT_SIGUNGU_CODE = "11680"  # 강남구
DEFAULT_GU_NAME = "강남구"

# --sigungu-code 에 이 값을 주면 시군구 필터 없이 전국 전체 행을 적재한다.
ALL_SIGUNGU = "all"
ALL_GU_NAME = "전국"

# 시군구코드 앞 2자리 = 시도. 보고서 라벨에만 쓴다(필터는 코드로 한다 — 이름은
# 바뀌어도 코드는 안 바뀐다. 예: 강원도 → 강원특별자치도).
# 42·45는 특별자치도 개편 전 코드(강원도·전라북도)다. 옛 스냅샷을 백필할 때
# 섞여 들어올 수 있어 함께 둔다.
SIDO_NAMES = {
    "11": "서울", "26": "부산", "27": "대구", "28": "인천", "29": "광주",
    "30": "대전", "31": "울산", "36": "세종", "41": "경기", "42": "강원",
    "43": "충북", "44": "충남", "45": "전북", "46": "전남", "47": "경북",
    "48": "경남", "50": "제주", "51": "강원", "52": "전북",
}

BATCH_SIZE = 1000
TIMEOUT_SEC = 120

# 전국 시드는 배치가 3,826회(parcel 1,100 + unit_business 2,726, docs/decisions/0005
# §[A] 결정 2 결함 1 실측)라, 재시도가 없으면 한 번의 일시적 네트워크 오류로
# 몇 시간짜리 작업이 통째로 날아간다. collect_building_ledger.py의 fetch_page와
# 같은 패턴(RETRY_COUNT=3, 지수 백오프 2초·4초)을 재사용한다.
RETRY_COUNT = 3
RETRY_BACKOFF_BASE_SEC = 2

# §5.6 목표선
PNU_MATCH_RATE_TARGET = 95.0

# 건축물대장(건축HUB) 건물 1개(=PNU 1개)당 예상 호출 수 — 표제부 + 층별개요 + 전유부
# (§3.1 항목 3·4. 각각 별도 엔드포인트). 페이지네이션 없이 1콜씩 든다고 가정한
# 보수적 추정치 — 실제 착수 시 재산정 필요.
BLDRGST_CALLS_PER_PNU = 3
DAILY_API_LIMIT = 10_000  # 공공데이터포털 API별 일 한도(개발계정, CLAUDE.md 수집 규칙)

# CSV 헤더에서 찾아야 하는 컬럼 이름 (인덱스 하드코딩 금지 — 이름으로 찾는다)
REQUIRED_COLS = (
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
)

# 원본 파일명 끝의 "_YYYYMM.csv"에서 스냅샷 기준월을 뽑는다.
# 예: 소상공인시장진흥공단_상가(상권)정보_서울_202603.csv -> "202603"
RE_SNAPSHOT_YM = re.compile(r"_(\d{6})\.csv$", re.IGNORECASE)

# --snapshot-ym 으로 사용자가 직접 넣은 값은 파일명에서 뽑히는 게 아니라 검증
# 없이 그대로 쓰였다 — YYYYMM 6자리 숫자인지 실행 전에 확인한다.
SNAPSHOT_YM_RE = re.compile(r"^\d{6}$")

# upsert 시 테이블별 PostgREST 충돌 해소 정책 (Prefer: resolution=...).
#   parcel        merge-duplicates  — 공시지가·도로접면 등 후속 수집기가 같은
#                                      PNU 행을 채워나가므로 값 갱신을 허용한다.
#   unit_business ignore-duplicates — schema.sql "절대 UPDATE/DELETE 하지 않는다"
#                                      (append-only) 불변식. 기존 분기 스냅샷
#                                      행은 보존하고 신규 행만 추가한다(재실행해도
#                                      과거 스냅샷이 덮어써지지 않음).
TABLE_UPSERT_RESOLUTION = {
    "parcel": "merge-duplicates",
    "unit_business": "ignore-duplicates",
}


class MissingColumnsError(Exception):
    """CSV 헤더에 REQUIRED_COLS 중 일부가 없음."""

    def __init__(self, missing_cols, filename):
        super().__init__("{}: 필요한 컬럼 없음 {}".format(filename, missing_cols))
        self.missing_cols = missing_cols
        self.filename = filename


class EmptyFileError(Exception):
    """CSV 파일에 헤더 행조차 없음."""


# ── 순수 로직 (네트워크·DB 없음 — 테스트 대상) ─────────────────────────────────


def detect_snapshot_ym(filenames):
    """파일명 목록에서 스냅샷 기준월(YYYYMM)을 뽑는다.

    전부 같은 기준월이어야 한다 — 다르면 서로 다른 분기 파일이 섞인 것이므로
    에러를 낸다(추측으로 하나를 고르지 않는다).
    """
    yms = set()
    for name in filenames:
        m = RE_SNAPSHOT_YM.search(os.path.basename(name))
        if m:
            yms.add(m.group(1))
    if not yms:
        raise ValueError(
            "파일명에서 스냅샷 기준월(_YYYYMM.csv)을 찾지 못했습니다. "
            "--snapshot-ym 으로 직접 지정하세요."
        )
    if len(yms) > 1:
        raise ValueError(
            "파일명들의 스냅샷 기준월이 서로 다릅니다: {}. "
            "--dir 로 한 분기 폴더만 지정하거나 --snapshot-ym 으로 직접 지정하세요.".format(
                sorted(yms)
            )
        )
    return next(iter(yms))


def is_all_sigungu(sigungu_code):
    """--sigungu-code 값이 '전국'을 뜻하는가 (대소문자·공백 무시)."""
    return (sigungu_code or "").strip().lower() == ALL_SIGUNGU


def parse_scope(sigungu_code):
    """--sigungu-code 를 '앞자리 일치' 접두사 튜플로 바꾼다.

    시군구코드는 5자리이고 **앞 2자리가 시도**다(11=서울, 30=대전, 41=경기 …).
    그래서 접두사 일치 하나로 시군구·시도·여러 지역을 전부 표현할 수 있다:

        "11680"  -> ("11680",)        강남구 하나 (5자리라 사실상 정확히 일치)
        "11,30"  -> ("11", "30")      서울 + 대전
        "11"     -> ("11",)           서울 전체
        "all"    -> ()                전국 (필터 없음)

    콤마 구분 목록을 쓰는 이유: 1단계 서비스 범위가 "서울+대전"처럼 **시도 여러 개**라
    기존의 '시군구 1개 아니면 전국' 두 갈래로는 표현이 안 됐다(docs/decisions/0006).

    반환이 빈 튜플이면 '전국'이다. 값이 비었거나 숫자가 아니면 ValueError.
    """
    if is_all_sigungu(sigungu_code):
        return ()
    parts = [p.strip() for p in (sigungu_code or "").split(",")]
    parts = [p for p in parts if p]
    if not parts:
        raise ValueError("--sigungu-code 가 비었습니다.")
    for p in parts:
        if not p.isdigit() or not 2 <= len(p) <= 5:
            raise ValueError(
                "--sigungu-code 항목은 2~5자리 숫자여야 합니다(시도 2자리 또는 "
                "시군구 5자리): {!r}".format(p))
    # 중복·포함관계 정리 — "11,11680" 이면 "11" 하나로 충분하다(같은 행을 두 번 세지 않게).
    #
    # ⚠️ 정렬 키에 값(p)까지 넣어야 한다. key=len 만 주면 **길이가 같은 항목들의 순서가
    #    set 순회 순서**로 정해지는데, 파이썬 문자열 해시는 실행마다 달라진다
    #    (PYTHONHASHSEED). 그러면 "11,30"이 어떤 날은 ("11","30"), 어떤 날은
    #    ("30","11")이 되어 범위 라벨("서울+대전"/"대전+서울")과 REST 쿼리 문자열이
    #    같은 입력에도 흔들린다. 2026-08-11 회귀 테스트가 5회 중 3회 실패로 잡았다.
    uniq = []
    for p in sorted(set(parts), key=lambda s: (len(s), s)):
        if not any(p.startswith(k) for k in uniq):
            uniq.append(p)
    return tuple(uniq)


def scope_label(prefixes):
    """보고서에 찍을 범위 이름. 빈 튜플이면 '전국'."""
    if not prefixes:
        return ALL_GU_NAME
    names = []
    for p in prefixes:
        names.append(SIDO_NAMES[p] if len(p) == 2 and p in SIDO_NAMES else p)
    return "+".join(names)


def rest_scope_filter(column, prefixes, exact_len=None):
    """PostgREST 필터 조각을 만든다 (교차검증 쿼리용).

    exact_len 은 **그 칼럼 값의 전체 길이**다. 접두사가 그 길이와 같으면 `eq` 로
    만들어 인덱스를 그대로 타게 한다. 넘기지 않으면 언제나 `like` 다.

    ⛔ `pnu` 에 exact_len=5 를 주면 안 된다 — PNU는 19자리라 `pnu=eq.11680` 은
    **아무 행도 안 맞는다**(2026-08-11 회귀 테스트가 이 실수를 잡았다).

        rest_scope_filter("sigungu_code", ("11680",), exact_len=5)
            -> "sigungu_code=eq.11680"
        rest_scope_filter("pnu", ("11680",))
            -> "pnu=like.11680*"
        rest_scope_filter("pnu", ("11", "30"))
            -> "or=(pnu.like.11*,pnu.like.30*)"

    빈 튜플이면 빈 문자열(필터 없음).
    """
    if not prefixes:
        return ""
    if len(prefixes) == 1:
        p = prefixes[0]
        if exact_len is not None and len(p) == exact_len:
            return "{}=eq.{}".format(column, p)
        return "{}=like.{}*".format(column, p)
    inner = ",".join("{}.like.{}*".format(column, p) for p in prefixes)
    return "or=({})".format(inner)


def _to_float(raw):
    """빈 값/파싱 불가는 None. 그 외 float 변환."""
    if raw is None:
        return None
    s = raw.strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def format_jibun(bonbeon, bubeon):
    """지번본번지·지번부번지 -> '358-1' 형식 (스킬 규격 jibun = 본번-부번).

    부번이 없거나 '0'이면 부번 없이 본번만 돌려준다. 본번이 없으면 None.
    """
    bon = (bonbeon or "").strip()
    bu = (bubeon or "").strip()
    if not bon:
        return None
    if bu and bu != "0":
        return "{}-{}".format(bon, bu)
    return bon


def classify_invalid_pnu(raw_pnu):
    """PNU 무효 사유를 사람이 읽는 문자열로 분류한다 (§5.6 원인 상위 유형 보고용)."""
    s = (raw_pnu or "").strip()
    if not s:
        return "빈 값"
    if not s.isdigit():
        return "숫자가 아닌 문자 포함"
    if len(s) != 19:
        return "길이가 19자리가 아님 ({}자리)".format(len(s))
    return "기타"


def build_col_index(header, filename):
    """헤더 이름 -> 인덱스. REQUIRED_COLS 중 빠진 게 있으면 MissingColumnsError."""
    header = [h.strip().lstrip("\ufeff") for h in header]
    idx = {h: i for i, h in enumerate(header)}
    missing = [c for c in REQUIRED_COLS if c not in idx]
    if missing:
        raise MissingColumnsError(missing, filename)
    return idx


def build_parcel_record(row, idx):
    """행 하나에서 parcel 테이블 upsert용 dict를 만든다. PNU는 호출부에서 유효성 확인.

    lat/lng/geom·road_addr 는 값이 없어도 키는 남기고 값만 None 으로 둔다(중간값).
    ⚠️ 이 dict 를 그대로 보내지 않는다. parcel 은 merge-duplicates 라 None 을 보내면 DB 에
    있던 주소·좌표(이전 분기가 채운 값)가 NULL 로 덮인다 — 보내기 전에 `drop_empty_location`
    으로 빈 칸의 키를 빼고, `group_by_keys` 로 키 묶음이 같은 행끼리만 한 배치로 보낸다
    (PostgREST 벌크 upsert 는 배치 안에서 본 키들을 대상 컬럼으로 삼기 때문에, 한 배치 안에
    키 묶음이 다른 행이 섞이면 매핑이 어긋난다 — load_vworld_land 와 같은 규칙).
    """
    pnu = row[idx["지번코드"]].strip()
    rec = {
        "pnu": pnu,
        "bjd_code": row[idx["법정동코드"]].strip() or None,
        "sigungu_code": row[idx["시군구코드"]].strip() or None,
        "sido_nm": row[idx["시도명"]].strip() or None,
        "sigungu_nm": row[idx["시군구명"]].strip() or None,
        "emd_nm": row[idx["법정동명"]].strip() or None,
        "jibun": format_jibun(row[idx["지번본번지"]], row[idx["지번부번지"]]),
        "road_addr": row[idx["도로명주소"]].strip() or None,
    }
    lat = _to_float(row[idx["위도"]])
    lng = _to_float(row[idx["경도"]])
    rec["lat"] = lat
    rec["lng"] = lng
    rec["geom"] = (
        "SRID=4326;POINT({} {})".format(lng, lat)
        if (lat is not None and lng is not None) else None
    )
    return rec


# 좌표 세 칸은 한 묶음이다 — 위도·경도 중 하나라도 비면 셋 다 보내지 않는다(DB 기존 좌표를
# 그대로 둔다). 한쪽만 보내면 옛 위도에 새 경도가 붙거나 geom 만 지워진다.
LOCATION_COLS = ("lat", "lng", "geom")


def drop_empty_location(rec):
    """parcel 행에서 값이 빈 도로명주소·좌표 키를 뺀 새 dict 를 돌려준다.

    0·0.0 은 값이다(`is None` 으로만 판정). 다른 키(pnu·bjd_code·시도명 등)는 건드리지 않는다.
    """
    dropped = set()
    if rec.get("road_addr") is None:
        dropped.add("road_addr")
    if rec.get("lat") is None or rec.get("lng") is None:
        dropped.update(LOCATION_COLS)
    return {k: v for k, v in rec.items() if k not in dropped}


def group_by_keys(rows):
    """키 묶음이 같은 행끼리 모은다 — 한 배치 안의 모든 행이 같은 키를 갖게 한다.

    처음 나온 순서를 지킨다(같은 입력이면 같은 배치 순서). load_vworld_land.group_by_keys 와 같다.
    """
    groups = {}
    for r in rows:
        groups.setdefault(tuple(sorted(r)), []).append(r)
    return list(groups.values())


def build_unit_business_record(row, idx, snapshot_ym, floor_no):
    """행 하나에서 unit_business 테이블 insert용 dict를 만든다.

    unit_id는 이 단계에서 항상 None(건축물대장 전유부 매칭은 다음 단계).
    pnu는 19자리 형식일 때만 채우고, 아니면 None(스키마가 허용하는 매칭 실패).
    floor_basement_unknown 은 늘 true/false 다(null 아님 — 마이그레이션 2026-10-14a ·
    물결 2-2c). 원본 층정보가 숫자 없이 지하 표시만(실측 '지')이면 true. 판정은 정본
    normalize_floor.is_basement_without_number 하나로 한다(재구현 금지).
    """
    raw_pnu = row[idx["지번코드"]].strip()
    pnu = raw_pnu if PNU_RE.match(raw_pnu) else None
    rec = {
        "snapshot_ym": snapshot_ym,
        "biz_no": row[idx["상가업소번호"]].strip(),
        "unit_id": None,
        "pnu": pnu,
        "floor_no": floor_no,
        "floor_basement_unknown": bool(is_basement_without_number(row[idx["층정보"]])),
        "ho": row[idx["호정보"]].strip() or None,
        "biz_name": row[idx["상호명"]].strip() or None,
        "branch_nm": row[idx["지점명"]].strip() or None,
        "cat_l_cd": row[idx["상권업종대분류코드"]].strip() or None,
        "cat_l_nm": row[idx["상권업종대분류명"]].strip() or None,
        "cat_m_cd": row[idx["상권업종중분류코드"]].strip() or None,
        "cat_m_nm": row[idx["상권업종중분류명"]].strip() or None,
        "cat_s_cd": row[idx["상권업종소분류코드"]].strip() or None,
        "cat_s_nm": row[idx["상권업종소분류명"]].strip() or None,
        "ksic_cd": row[idx["표준산업분류코드"]].strip() or None,
        "road_addr": row[idx["도로명주소"]].strip() or None,
    }
    lat = _to_float(row[idx["위도"]])
    lng = _to_float(row[idx["경도"]])
    rec["lat"] = lat
    rec["lng"] = lng
    rec["geom"] = (
        "SRID=4326;POINT({} {})".format(lng, lat)
        if (lat is not None and lng is not None) else None
    )
    return rec


# pnu 가 None 인 행을 맨 뒤로 보내는 정렬 키. 유효 PNU 는 숫자 19자리라 '~'(0x7E)가 더 크다.
# 튜플 키 대신 글자 하나를 쓰는 이유 = 가장 큰 시·도 67만 행에 키 튜플을 새로 만들지 않기 위해서다.
_PNU_LAST = "~"


def sort_by_pnu(unit_business_records):
    """unit_business 행 목록을 pnu 오름차순으로 **제자리** 정렬한다(pnu 가 None 이면 맨 뒤).

    파이썬 정렬은 안정 정렬이라 같은 pnu 안에서는 원본 순서가 그대로 남는다.
    넣는 행의 **집합은 바뀌지 않는다** — 순서만 바뀐다(머리말 "왜 필지 순서로 넣나").
    """
    unit_business_records.sort(key=lambda r: r["pnu"] or _PNU_LAST)
    return unit_business_records


def estimate_bldrgst_scale(unique_pnu_count):
    """건축물대장 API 호출 규모를 추정한다 (실행하지 않음 — 산정만).

    반환: dict(unique_pnu, calls_per_pnu, total_calls, daily_limit,
               fits_in_one_day, days_needed)
    """
    total_calls = unique_pnu_count * BLDRGST_CALLS_PER_PNU
    fits = total_calls <= DAILY_API_LIMIT
    days_needed = 1 if fits else -(-total_calls // DAILY_API_LIMIT)  # ceil
    return {
        "unique_pnu": unique_pnu_count,
        "calls_per_pnu": BLDRGST_CALLS_PER_PNU,
        "total_calls": total_calls,
        "daily_limit": DAILY_API_LIMIT,
        "fits_in_one_day": fits,
        "days_needed": days_needed,
    }


# ── CSV 스캔 (파일 I/O — 네트워크·DB 없음) ─────────────────────────────────────


def _process_one_file(path, encoding, prefixes, snapshot_ym):
    """파일 하나를 스트리밍으로 읽어 대상 범위 행만 반영한 결과를 돌려준다.

    prefixes 는 parse_scope()가 만든 시군구코드 접두사 튜플이다. 빈 튜플이면 전국.

    결과는 이 호출 안에서만 쓰이는 로컬 컨테이너에 모은다(공유 컨테이너에 바로
    누적하지 않음). 인코딩이 안 맞아 중간에 UnicodeDecodeError 로 끊기면 그때까지
    쌓인 로컬 결과는 이 함수 밖으로 아예 안 나가고 통째로 버려진다 — 그래야
    호출부가 다음 인코딩으로 파일을 처음부터 재시도할 때 이미 읽었던 행이
    중복 축적되지 않는다 (check_data_quality._process_file_with_encoding의
    "성공 시에만 반환" 패턴과 동일).

    반환 dict: matched, col_mismatch_skipped, parcel_by_pnu(dict), unit_business_records
               (list), floor_counter(Counter), invalid_pnu_reasons(Counter),
               basement_flag_by_sido(Counter — 만든 행의 floor_basement_unknown=true 수),
               raw_ji_by_sido(Counter — 원본 층정보 strip == '지' 수). 두 Counter 의 열쇠 =
               시군구코드 앞 2자리(적재 전 관문 basement_gate_problems 가 나란히 견준다).
    """
    name = os.path.basename(path)
    matched = 0
    col_mismatch_skipped = 0
    parcel_by_pnu = {}
    unit_business_records = []
    floor_counter = Counter()
    invalid_pnu_reasons = Counter()
    basement_flag_by_sido = Counter()
    raw_ji_by_sido = Counter()

    with open(path, encoding=encoding, newline="") as fp:
        reader = csv.reader(fp)
        try:
            header = next(reader)
        except StopIteration:
            raise EmptyFileError()
        idx = build_col_index(header, name)
        i_sgg = idx["시군구코드"]
        n_cols = len(header)
        match_all = not prefixes

        for row in reader:
            if len(row) != n_cols:
                col_mismatch_skipped += 1  # 헤더와 칸 수 다른 비정상 행 — 리포트에 병기
                continue
            # 접두사 일치 하나로 시군구(5자리)·시도(2자리)·복수 지역을 모두 처리한다.
            if not match_all and not row[i_sgg].strip().startswith(prefixes):
                continue

            matched += 1
            floor_raw = row[idx["층정보"]]
            floor_no = normalize_floor(floor_raw)
            floor_counter[floor_raw.strip() if floor_raw and floor_raw.strip() else "(결측)"] += 1

            raw_pnu = row[idx["지번코드"]].strip()
            if PNU_RE.match(raw_pnu):
                if raw_pnu not in parcel_by_pnu:
                    parcel_by_pnu[raw_pnu] = build_parcel_record(row, idx)
            else:
                invalid_pnu_reasons[classify_invalid_pnu(raw_pnu)] += 1

            ub_rec = build_unit_business_record(row, idx, snapshot_ym, floor_no)
            unit_business_records.append(ub_rec)
            # 적재 전 관문 재료 — '칸 true 수'는 **실제로 만든 행**에서 세고, 견줄 쪽은 원본 글자
            # 그대로 센다(판정 함수를 거치지 않는다). 둘이 다르면 판정이 원본과 어긋난 것이다.
            sido = row[i_sgg].strip()[:2]
            if ub_rec["floor_basement_unknown"] is True:
                basement_flag_by_sido[sido] += 1
            if floor_raw.strip() == "지":
                raw_ji_by_sido[sido] += 1

    return {
        "matched": matched,
        "col_mismatch_skipped": col_mismatch_skipped,
        "parcel_by_pnu": parcel_by_pnu,
        "unit_business_records": unit_business_records,
        "floor_counter": floor_counter,
        "invalid_pnu_reasons": invalid_pnu_reasons,
        "basement_flag_by_sido": basement_flag_by_sido,
        "raw_ji_by_sido": raw_ji_by_sido,
    }


def scan_and_build(data_dir, sigungu_code, snapshot_ym, on_file_done=None):
    """data_dir 이하 모든 CSV를 훑어 parcel/unit_business 적재 후보를 만든다.

    on_file_done(parcel_records, unit_business_records) 를 넘기면 **파일 1개를
    끝낼 때마다** 그 파일 몫을 넘겨주고 버퍼를 비운다(전국 모드 메모리 대책).
    이때 반환값의 parcel_records·unit_business_records 는 비어 있고, 개수는
    parcel_count·unit_business_count 로 본다. 안 넘기면 예전처럼 전부 모아 돌려준다.

    ⚠️ 콜백은 파일 하나를 **성공적으로 다 읽은 뒤에만** 부른다 — 인코딩 재시도가
    파일을 처음부터 다시 읽기 때문에, 읽는 도중에 내보내면 실패한 시도의 행이
    이미 나가버린다(아래 _process_one_file 의 "성공 시에만 반환" 패턴과 한 쌍).

    반환 dict:
      per_file        [(파일명, 매치행수), ...]
      total_matched   대상 시군구 매치 총 행수
      parcel_records  list[dict]  (PNU 유효한 행만, PNU 기준 중복 제거)
      unit_business_records  list[dict]  (매치된 모든 행 — PNU 무효도 포함)
      parcel_count / unit_business_count / ub_with_pnu_count  int (콜백 모드에서도 정확)
      floor_counter   Counter(원본 층정보 값 -> 건수)
      invalid_pnu_reasons  Counter(사유 -> 건수)
      col_mismatch_skipped  int(헤더와 칸 수 달라 스킵한 행 총합)
      basement_flag_by_sido / raw_ji_by_sido  Counter(시·도 2자리 -> 건수 · 적재 전 관문용)
    """
    limit = raise_field_size_limit()
    files = collect_csv_files(data_dir)
    if not files:
        raise RuntimeError("CSV 파일이 없습니다: {}".format(data_dir))

    seen_pnu = set()          # 파일 사이 중복까지 막는다 — parcel은 PNU당 1행만
    # 문자열 범위("11680" / "11,30" / "all")를 접두사 튜플로 한 번만 바꾼다.
    # 시그니처는 문자열 그대로 둔다 — 호출부와 기존 테스트가 전부 문자열을 넘긴다.
    prefixes = parse_scope(sigungu_code)

    parcel_records = []
    unit_business_records = []
    parcel_count = 0
    unit_business_count = 0
    ub_with_pnu_count = 0
    floor_counter = Counter()
    invalid_pnu_reasons = Counter()
    basement_flag_by_sido = Counter()
    raw_ji_by_sido = Counter()
    per_file = []
    skipped_files = []
    col_mismatch_skipped = 0

    for path in files:
        name = os.path.relpath(path, data_dir)
        matched = 0
        last_exc = None
        processed = False
        for encoding in ENCODING_CANDIDATES:
            try:
                file_result = _process_one_file(path, encoding, prefixes, snapshot_ym)
                # 이 인코딩 시도가 끝까지 성공했을 때만 로컬 결과를 공유 컨테이너에
                # 병합한다 — 실패한 시도의 부분 결과는 위에서 이미 버려졌으므로
                # 여기서 합칠 게 없다(중복 축적 방지).
                matched = file_result["matched"]
                col_mismatch_skipped += file_result["col_mismatch_skipped"]
                new_parcels = []
                for pnu, rec in file_result["parcel_by_pnu"].items():
                    if pnu not in seen_pnu:
                        seen_pnu.add(pnu)
                        new_parcels.append(rec)
                file_ub = file_result["unit_business_records"]
                # 넣는 순서를 필지 번호 순으로 — 머리말 "왜 필지 순서로 넣나".
                sort_by_pnu(file_ub)
                parcel_count += len(new_parcels)
                unit_business_count += len(file_ub)
                ub_with_pnu_count += sum(1 for r in file_ub if r["pnu"])
                if on_file_done is None:
                    parcel_records.extend(new_parcels)
                    unit_business_records.extend(file_ub)
                else:
                    on_file_done(new_parcels, file_ub)   # 넘긴 뒤 버퍼는 여기서 버려진다
                floor_counter.update(file_result["floor_counter"])
                invalid_pnu_reasons.update(file_result["invalid_pnu_reasons"])
                basement_flag_by_sido.update(file_result["basement_flag_by_sido"])
                raw_ji_by_sido.update(file_result["raw_ji_by_sido"])
                processed = True
                break
            except UnicodeDecodeError as e:
                last_exc = e
                continue
            except EmptyFileError:
                skipped_files.append((name, "빈 파일"))
                processed = True
                break
            except MissingColumnsError as e:
                skipped_files.append((name, "필요한 컬럼 없음 {}".format(e.missing_cols)))
                processed = True
                break
        if not processed:
            raise RuntimeError("{}: 인코딩 판별 실패 ({})".format(name, last_exc))
        per_file.append((name, matched))

    return {
        "field_size_limit": limit,
        "files_total": len(files),
        "per_file": per_file,
        "skipped_files": skipped_files,
        "total_matched": sum(m for _n, m in per_file),
        "parcel_records": parcel_records,
        "unit_business_records": unit_business_records,
        "parcel_count": parcel_count,
        "unit_business_count": unit_business_count,
        "ub_with_pnu_count": ub_with_pnu_count,
        "floor_counter": floor_counter,
        "invalid_pnu_reasons": invalid_pnu_reasons,
        "col_mismatch_skipped": col_mismatch_skipped,
        "basement_flag_by_sido": basement_flag_by_sido,
        "raw_ji_by_sido": raw_ji_by_sido,
    }


# ── Supabase(PostgREST) 적재 ────────────────────────────────────────────────


def get_supabase_config():
    """env에서 URL/서비스키를 읽는다. 값은 절대 print하지 않는다."""
    load_dotenv(os.path.join(PROJECT_ROOT, ".env"))
    url = os.environ.get("SANGGA_SUPABASE_URL")
    key = os.environ.get("SANGGA_SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise RuntimeError(
            "SANGGA_SUPABASE_URL / SANGGA_SUPABASE_SERVICE_KEY가 .env에 없습니다."
        )
    return url.rstrip("/"), key


def _post_batch_with_retry(base_url, table, batch, headers, batch_no, total_batches,
                           retry_count=RETRY_COUNT, backoff_base=RETRY_BACKOFF_BASE_SEC,
                           sleep=time.sleep):
    """배치 하나를 전송한다. 네트워크 오류·5xx는 지수 백오프로 재시도(최대
    retry_count회 시도), 4xx는 즉시 실패시킨다 — 요청 자체가 잘못된 것이라
    반복해도 같은 결과이기 때문이다(collect_building_ledger.py의 fetch_page와
    같은 구분).
    """
    last_err = None
    for attempt in range(1, retry_count + 1):
        try:
            r = requests.post(
                "{}/rest/v1/{}".format(base_url, table),
                json=batch, headers=headers, timeout=TIMEOUT_SEC,
            )
        except requests.RequestException as e:
            last_err = "네트워크 오류: {}".format(e)
        else:
            if r.status_code >= 500:
                last_err = "HTTP {}: {}".format(r.status_code, r.text[:500])
            elif r.status_code >= 300:
                raise RuntimeError(
                    "{} 배치 {}/{} upsert 실패 (HTTP {}): {}".format(
                        table, batch_no, total_batches, r.status_code, r.text[:500]
                    )
                )
            else:
                return r
        if attempt < retry_count:
            wait = backoff_base ** attempt
            print("  [{}] 배치 {}/{} 전송 실패(시도 {}/{}) — {}초 뒤 재시도: {}".format(
                table, batch_no, total_batches, attempt, retry_count, wait, last_err),
                flush=True)
            sleep(wait)
    raise RuntimeError(
        "{} 배치 {}/{} upsert 실패 — 재시도 {}회 소진: {}".format(
            table, batch_no, total_batches, retry_count, last_err
        )
    )


def upsert_batch(base_url, headers, table, rows, batch_size=BATCH_SIZE, sleep=time.sleep):
    """rows를 batch_size 단위로 table에 upsert. 실제로 보낸 행 수를 돌려준다.

    충돌 해소 정책은 테이블마다 다르다 — TABLE_UPSERT_RESOLUTION 참조
    (parcel=merge-duplicates / unit_business=ignore-duplicates, append-only 불변식).

    배치 전송은 _post_batch_with_retry가 재시도한다(네트워크 오류·5xx만 — 4xx는
    즉시 실패). `sleep`은 테스트에서 실제로 기다리지 않도록 주입할 수 있다.
    """
    resolution = TABLE_UPSERT_RESOLUTION.get(table)
    if resolution is None:
        raise ValueError(
            "{}: TABLE_UPSERT_RESOLUTION에 정의되지 않은 테이블입니다 — "
            "충돌 해소 정책을 먼저 정의하세요.".format(table)
        )
    upsert_headers = dict(headers)
    upsert_headers["Content-Type"] = "application/json"
    upsert_headers["Prefer"] = "resolution={},return=minimal".format(resolution)

    sent = 0
    total_batches = (len(rows) + batch_size - 1) // batch_size
    for i in range(0, len(rows), batch_size):
        batch = rows[i:i + batch_size]
        batch_no = i // batch_size + 1
        _post_batch_with_retry(
            base_url, table, batch, upsert_headers, batch_no, total_batches, sleep=sleep,
        )
        sent += len(batch)
        print("  [{}] {}/{} 배치 {}행 (누적 {:,}/{:,})".format(
            table, batch_no, total_batches, len(batch), sent, len(rows)), flush=True)
    return sent


def should_mark_loaded(prefixes, dry_run):
    """분기 표지(loaded_ym)를 적을 때인가 — **전국 적재**(빈 접두사 튜플)이고 실제 실행일 때만.

    결정 0035: 서울만·한 구만 넣은 분기를 '다 들어온 분기'로 적으면 post_load 가 그 반쪽을
    화면에 올린다. 시도·시군구 모드는 표지를 건드리지 않는다(필요하면 사람이
    publish_snapshot.py --loaded 로 적는다).
    """
    return (not prefixes) and not dry_run


# 전국 시·도 파일 수 — 2026-10-07 실측 data/raw/sangkwon_202606/ 의 csv 16개(그 밖에 안내 txt 1개).
# 2026-07 광주+전남이 '전남광주' 한 파일로 합쳐져 17 → 16 이 됐다. 시·도가 다시 합쳐지거나 갈라져
# 이 수가 바뀌면 적재기가 표지를 안 올리고 멈춘다 → 폴더를 눈으로 확인한 뒤 이 상수를 고친다.
EXPECTED_SIDO_FILES = 16


def missing_for_mark(result, expected=None):
    """'다 들어온 분기'로 적으면 안 되는 까닭 목록 — 비어 있어야 표지를 적는다 (순수 함수).

    ⛔ 교차검증은 "훑은 것 = 들어간 것"만 본다 — 시·도 파일 하나가 빈 파일·칸 빠짐으로 건너뛰어졌거나
       폴더에 아예 없으면 그대로 '일치'다. 그 분기를 다 들어왔다고 적으면 post_load 가 한 시·도 가게
       칸이 통째로 빈 분기를 화면에 올린다(2026-10-07 적대 검사관).
    """
    expected = EXPECTED_SIDO_FILES if expected is None else expected
    problems = ["{} ({})".format(name, reason) for name, reason in result.get("skipped_files") or []]
    processed = len(result.get("per_file") or [])
    total = result.get("files_total")
    if not (processed == total == expected):
        problems.append("시·도 파일 수 — 처리 {} · 폴더 {} · 기대 {}".format(processed, total, expected))
    return problems


def basement_gate_rows(result):
    """시·도(시군구코드 앞 2자리)별 (시·도, 칸 true 수, 원본 '지' 수, 같은가) 목록 (순수 함수).

    둘 중 하나라도 0 이 아닌 시·도만 낸다. 물결 2-2c — floor_basement_unknown 적재 전 관문.
    """
    flag = result.get("basement_flag_by_sido") or Counter()
    raw = result.get("raw_ji_by_sido") or Counter()
    rows = []
    for sido in sorted(set(flag) | set(raw)):
        f, r = flag.get(sido, 0), raw.get(sido, 0)
        if f or r:
            rows.append((sido, f, r, f == r))
    return rows


def basement_gate_problems(result):
    """적재 전 관문에 걸린 시·도 목록 — 비어 있어야 적재한다 (순수 함수).

    ⛔ unit_business 는 append-only 라 '지하인데 층 모름' 칸을 틀리게 넣으면 그 분기는 영영 못 고친다
       (플랜 v2 🟠4). 그래서 만든 행의 칸 true 수가 원본 층정보 '지'(공백 뗀 값) 수와 시·도마다 같아야
       한다 — 원본에 새 꼴('지하'·'지하층' 등)이 나타나거나 판정 함수가 바뀌면 여기서 멈춘다.
    """
    return ["{} 칸 true {:,} · 원본 '지' {:,}".format(_sido_label(s), f, r)
            for s, f, r, same in basement_gate_rows(result) if not same]


def _sido_label(sido):
    return "{}({})".format(SIDO_NAMES.get(sido, "?"), sido or "코드 없음")


def print_basement_gate(result):
    """적재 전 관문 표를 찍고, 걸린 시·도 목록을 돌려준다(비면 통과)."""
    rows = basement_gate_rows(result)
    print("")
    print("[ 적재 전 관문 — 지하인데 층 모름(floor_basement_unknown) ] 시·도별 칸 true 수 vs 원본 층정보 '지' 수")
    if not rows:
        print("    (둘 다 0 — 원본에 '지' 가 없습니다)")
    for sido, f, r, same in rows:
        print("    {:<10} 칸 true {:>8,}  원본 '지' {:>8,}  [{}]".format(
            _sido_label(sido), f, r, "일치" if same else "불일치"))
    problems = basement_gate_problems(result)
    print("  합계 칸 true {:,} · 원본 '지' {:,}  [{}]".format(
        sum(f for _s, f, _r, _ in rows), sum(r for _s, _f, r, _ in rows),
        "통과" if not problems else "불일치 {}곳".format(len(problems))))
    return problems


def mark_snapshot_loaded(base_url, headers, snapshot_ym, rows, post=requests.post):
    """`POST /rest/v1/rpc/mark_snapshot_loaded` 로 표지의 loaded_ym 을 적는다.

    (성공 여부, 응답 dict 또는 실패 사유 글) 을 돌려준다. RPC 는 service_role 전용이고
    이미 들어온 분기(loaded_ym) 이하는 아무것도 안 바꾸고 지금 표지를 돌려준다(앞으로만 · 옛 분기 백필).
    ⓘ post 는 시험이 바꿔 끼우는 자리다(네트워크 없이 2xx·실패를 흉내 낸다).
    """
    h = dict(headers)
    h["Content-Type"] = "application/json"
    try:
        r = post("{}/rest/v1/rpc/mark_snapshot_loaded".format(base_url),
                 json={"p_ym": snapshot_ym, "p_rows": rows}, headers=h, timeout=60)
    except requests.RequestException as e:
        return False, "요청 실패: {}".format(type(e).__name__)
    if 200 <= r.status_code < 300:
        try:
            body = r.json()
        except ValueError:
            body = None
        return True, body if isinstance(body, dict) else {}
    return False, "HTTP {} {}".format(r.status_code, (r.text or "")[:200])


def oldest_snapshot_ym(base_url, headers, get=None):
    """점포 표의 가장 옛 분기(YYYYMM) — 표가 비었으면 None. 실패하면 RuntimeError.

    `GET /rest/v1/unit_business?select=snapshot_ym&order=snapshot_ym.asc&limit=1` — 색인
    idx_ub_snapshot_floor_pnu(snapshot_ym, …)의 맨 앞 한 줄이라 빠르다.
    ⓘ get 은 시험이 바꿔 끼우는 자리다(안 주면 그때의 requests.get).
    """
    get = get or requests.get
    try:
        r = get("{}/rest/v1/unit_business?select=snapshot_ym&order=snapshot_ym.asc&limit=1".format(base_url),
                headers=headers, timeout=60)
    except requests.RequestException as e:
        raise RuntimeError("점포 표 가장 옛 분기 조회 실패: {}".format(type(e).__name__))
    if r.status_code != 200:
        raise RuntimeError("점포 표 가장 옛 분기 조회 실패 (HTTP {}): {}".format(
            r.status_code, (r.text or "")[:200]))
    try:
        body = r.json()
    except ValueError:
        body = None
    if body == []:
        return None
    ym = body[0].get("snapshot_ym") if (isinstance(body, list) and len(body) == 1
                                         and isinstance(body[0], dict)) else None
    ym = str(ym).strip() if ym is not None else ""
    if not SNAPSHOT_YM_RE.match(ym):
        raise RuntimeError("점포 표 가장 옛 분기 응답 모양이 다릅니다: {!r}".format(body))
    return ym


def precheck_flag(base_url, headers, get=None, post=None):
    """표지 올리기(RPC)가 되는지 적재 **전에** 한 번 '무변화'로 불러 본다 (결정 0035 · 2026-10-07 (2)).

    점포 표의 가장 옛 분기를 p_ym 으로 RPC 를 부른다 — RPC 는 지금 다 들어온 분기(loaded_ym) 이하를
    받으면 **아무것도 안 바꾸고** 지금 표지를 돌려준다. 그래서 열쇠·권한·함수 이름·노출 스키마가
    어긋났으면 2시간 적재가 끝난 뒤가 아니라 지금 안다.
    돌려주는 것: 지금 표지의 loaded_ym (점포 표가 비어 점검을 건너뛰었으면 None).
    실패(조회·RPC 오류·응답 모양 이상)는 RuntimeError — 부른 쪽이 적재 전에 멈춘다.
    ⛔ 못 보는 것: 가장 옛 분기가 지금 loaded_ym 보다 **새** 분기면(다 들어온 분기의 행이 점포 표에서
       지워진 이상한 상태) RPC 가 loaded_ym 을 그 분기로 실제로 올린다 — p_rows 는 None 이라 행 수는
       '기록 없음'으로 남는다. 정상 운영(옛 분기부터 쌓고 옛 분기만 지운다)에서는 생기지 않는다.
    """
    oldest = oldest_snapshot_ym(base_url, headers, get=get)
    if oldest is None:
        print("[주의] 점포 표가 비어 표지 사전 점검을 건너뜁니다 — 표지 올리기가 되는지는 적재 끝에 압니다.")
        return None
    kwargs = {} if post is None else {"post": post}
    ok, body = mark_snapshot_loaded(base_url, headers, oldest, None, **kwargs)
    if not ok:
        raise RuntimeError("표지 RPC(mark_snapshot_loaded)가 안 됩니다 — {}".format(body))
    loaded = str((body or {}).get("loaded_ym") or "").strip()
    published = str((body or {}).get("published_ym") or "").strip()
    if not (SNAPSHOT_YM_RE.match(loaded) and SNAPSHOT_YM_RE.match(published)):
        raise RuntimeError("표지 RPC 응답 모양이 다릅니다: {!r}".format(body))
    print("표지 사전 점검: 다 들어온 분기 {} · 보여 주는 분기 {}".format(loaded, published))
    return loaded


def rest_count(base_url, headers, table, query):
    """PostgREST HEAD 요청으로 정확한 행 수를 돌려준다 (Content-Range 헤더). 실패는 전부 RuntimeError."""
    h = dict(headers)
    h["Prefer"] = "count=exact"
    try:
        r = requests.head(
            "{}/rest/v1/{}?{}".format(base_url, table, query), headers=h, timeout=60
        )
    except requests.RequestException as e:   # 원문에는 접속 주소가 들어 있다 — 이름만 낸다
        raise RuntimeError("{} count 조회 실패 ({})".format(table, type(e).__name__)) from None
    if r.status_code not in (200, 206):
        raise RuntimeError("{} count 조회 실패 (HTTP {}): {}".format(table, r.status_code, r.text[:300]))
    content_range = r.headers.get("Content-Range", "")
    if "/" not in content_range:
        raise RuntimeError("{}: Content-Range 헤더 형식 이상: {!r}".format(table, content_range))
    return int(content_range.split("/")[-1])


def direct_count(sql):
    """직통 연결(psql)로 수 하나를 센다 — 전국 모드의 점포 표 세기. 실패는 전부 RuntimeError.

    REST 연결은 8초 제한이라 한 분기 270만 줄을 못 센다(2026-12-25 실측: 8.2초 성공 · 9.1초
    `57014 statement timeout` → HTTP 500). 직통 연결은 제한이 2분이고 10초 안팎에 끝난다.
    ⛔ 예외 원문을 싣지 않는다 — psql 명령줄·출력에 접속 주소·사용자가, 주소 해석 오류에는 주소
       조각이 들 수 있다. dbx 의 SystemExit 안내문만 그대로 싣는다(값이 안 들어 있는 고정 글이다).
    """
    try:
        text = publish_snapshot.query_one(sql)
    except SystemExit as e:
        raise RuntimeError(str(e)) from None
    except subprocess.CalledProcessError as e:
        raise RuntimeError("psql 종료코드 {}".format(e.returncode)) from None
    except (OSError, ValueError) as e:   # psql 이 없음 · 접속 주소를 못 읽음
        raise RuntimeError("psql 을 못 돌렸습니다({})".format(type(e).__name__)) from None
    if not text.isdigit():
        raise RuntimeError("psql 답이 수가 아닙니다")
    return int(text)


def basement_unknown_null_count(snapshot_ym):
    """그 분기 행 중 floor_basement_unknown 이 null 인 행 수 (적재 직후 확인 · 물결 2-2c).

    새 적재기가 넣은 행은 늘 true/false 다 — null 이 있으면 칸이 생기기 전 적재기(또는 칸 없는
    api 뷰)로 일부를 넣다 이어 넣어 한 분기 안에 섞인 것이다. 그 분기 하나만 센다(전 분기 훑기 아님 ·
    `--check` 에는 넣지 않는다). 전국 모드에서만 부르므로 직통 연결로 센다(REST 는 9.2초에 HTTP 500).
    """
    return direct_count(publish_snapshot.build_basement_null_sql(snapshot_ym))


# ── 보고 출력 ────────────────────────────────────────────────────────────────


def print_scan_report(result, sigungu_code, gu_name, snapshot_ym):
    print("=" * 78)
    print("소상공인 상권정보 스냅샷 스캔 결과 — {} ({}) / 기준월 {}".format(
        gu_name, sigungu_code, snapshot_ym))
    print("=" * 78)
    print("대상 파일: {}개 (CSV 필드 최대 길이 {:,})".format(
        result["files_total"], result["field_size_limit"]))
    for name, matched in result["per_file"]:
        if matched:
            print("  {} -> {:,}행 매치".format(name, matched))
    if result["skipped_files"]:
        print("  [경고] 스킵된 파일:")
        for name, reason in result["skipped_files"]:
            print("    - {}: {}".format(name, reason))
    if result["col_mismatch_skipped"]:
        print("  [경고] 헤더와 칸 수가 달라 스킵한 행: {:,}행".format(
            result["col_mismatch_skipped"]))

    total = result["total_matched"]
    # 개수는 records 길이가 아니라 카운터로 본다 — 파일 단위 스트리밍 적재에서는
    # 버퍼를 이미 비웠기 때문에 records 가 비어 있다.
    unit_business_count = result["unit_business_count"]
    parcel_count = result["parcel_count"]
    invalid = sum(result["invalid_pnu_reasons"].values())
    valid = total - invalid
    rate = (valid * 100.0 / total) if total else 0.0

    print("")
    print("[ 매치 행 수 (would-insert unit_business) ] {:,}행".format(unit_business_count))
    print("[ 고유 PNU 수 (would-upsert parcel) ]       {:,}행".format(parcel_count))

    print("")
    print("[ §5.6 상권정보 → PNU 매칭률 ] 목표 {:.0f}%+".format(PNU_MATCH_RATE_TARGET))
    print("  유효 {:,} / 전체 {:,}  ->  {:.2f}%  [{}]".format(
        valid, total, rate,
        "달성" if rate >= PNU_MATCH_RATE_TARGET else "미달 — 원인 분석 필요"))
    if result["invalid_pnu_reasons"]:
        print("  무효 사유 상위:")
        for reason, cnt in result["invalid_pnu_reasons"].most_common():
            print("    - {}: {:,}건".format(reason, cnt))

    print("")
    print("[ 층정보 정규화 결과 분포 ] (원본 값 기준 상위 15종)")
    for value, cnt in result["floor_counter"].most_common(15):
        print("    {:<10} {:>10,}건".format(value, cnt))

    scale = estimate_bldrgst_scale(parcel_count)
    print("")
    print("[ 다음 단계 규모 추정 — 건축물대장(건축HUB) API, 이 스크립트는 실행하지 않음 ]")
    print("  대상 PNU(고유 건물) 수 : {:,}개".format(scale["unique_pnu"]))
    print("  건물당 예상 호출 수   : {} (표제부+층별개요+전유부, 페이지네이션 미고려 보수 추정)".format(
        scale["calls_per_pnu"]))
    print("  총 예상 호출 수       : {:,}건".format(scale["total_calls"]))
    print("  일 한도               : {:,}건".format(scale["daily_limit"]))
    if scale["fits_in_one_day"]:
        print("  판정: 일 한도 이내 — collect_progress 이어받기로 바로 진행 가능")
    else:
        print("  판정: 일 한도 초과 — API로 가면 최소 {}일 분할 필요".format(
            scale["days_needed"]))
        print("  분할 제안: PNU를 법정동코드 또는 앞자리 기준으로 나눠 하루 {:,}건씩 collect_progress 이어받기".format(
            scale["daily_limit"] // scale["calls_per_pnu"]))
        # ★ 2026-08-11: 건축HUB가 같은 데이터를 **월 단위 전국 일괄 파일**로 준다.
        #    표제부 zip 646MB(805만 행)를 35초에 받아 확인했다 — 위 '며칠'은
        #    일괄 파일을 못 쓸 때의 대안일 뿐이다. 먼저 아래를 보라.
        print("  ⭐ 그러나 API가 유일한 길이 아니다 — 건축HUB 일괄 파일이 더 빠르다:")
        print("     python scripts/collectors/fetch_bldrgst_bulk.py --kind title --probe")
        print("     (표제부 zip 646MB = 전국 누적분 805만 행. 상세: docs/decisions/0005)")
    print("=" * 78)


# ── 메인 ──────────────────────────────────────────────────────────────────────


def _reject_unknown_args(argv, bool_flags, value_flags):
    """모르는 인자를 만나면 즉시 멈춘다.

    왜: 예전에는 인식 못 하는 인자를 조용히 무시하고 실행을 계속했다. 그래서
    `--help` 를 붙이면 dry_run=False 인 **실제 실행**이 되어 라이브 DB 쓰기가
    나갔고(2026-08-08 실제 발생), `--dryrun`·`--limitt 50` 같은 오타는
    "소량 시험"이 "전량 실행"으로 바뀐다. 조용한 오작동보다 시끄러운 중단이 낫다.
    """
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in value_flags:
            i += 2          # 값 하나를 건너뛴다 (값 누락은 기존 검사가 잡는다)
            continue
        if a in bool_flags:
            i += 1
            continue
        raise ValueError(
            "알 수 없는 인자: {!r}\n  쓸 수 있는 인자: {}".format(
                a, " ".join(sorted(set(bool_flags) | set(value_flags)))
            )
        )


def parse_args(argv):
    _reject_unknown_args(
        argv,
        bool_flags=("--dry-run",),
        value_flags=("--dir", "--sigungu-code", "--gu-name", "--snapshot-ym"),
    )
    opts = {
        "dir": DEFAULT_DATA_DIR,
        "sigungu_code": DEFAULT_SIGUNGU_CODE,
        "gu_name": DEFAULT_GU_NAME,
        "snapshot_ym": None,
        "dry_run": "--dry-run" in argv,
    }
    for flag, key in (
        ("--dir", "dir"),
        ("--sigungu-code", "sigungu_code"),
        ("--gu-name", "gu_name"),
        ("--snapshot-ym", "snapshot_ym"),
    ):
        if flag in argv:
            i = argv.index(flag)
            if i + 1 >= len(argv):
                raise ValueError("{} 뒤에 값이 필요합니다.".format(flag))
            opts[key] = argv[i + 1]
    # --gu-name 을 안 줬으면 범위에서 라벨을 만든다. 기본값 '강남구'가 그대로 찍히면
    # 보고서가 거짓말을 한다("서울+대전을 적재했다"인데 '강남구'라고 나오는 사고).
    if "--gu-name" not in argv and opts["sigungu_code"] != DEFAULT_SIGUNGU_CODE:
        try:
            opts["gu_name"] = scope_label(parse_scope(opts["sigungu_code"]))
        except ValueError:
            pass  # 값이 잘못됐으면 아래 본 처리에서 제대로 된 에러를 낸다
    return opts


def main():
    try:
        if sys.stdout.isatty():
            sys.stdout.reconfigure(errors="replace")
        else:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: S110
        pass

    try:
        opts = parse_args(sys.argv[1:])
    except ValueError as e:
        print("[에러] {}".format(e))
        return 2

    if not os.path.isdir(opts["dir"]):
        print("[에러] 폴더를 찾을 수 없습니다: {}".format(opts["dir"]))
        return 1

    files_for_ym = collect_csv_files(opts["dir"])
    snapshot_ym = opts["snapshot_ym"]
    if not snapshot_ym:
        try:
            snapshot_ym = detect_snapshot_ym(files_for_ym)
        except ValueError as e:
            print("[에러] {}".format(e))
            return 2

    if not SNAPSHOT_YM_RE.match(snapshot_ym):
        print("[에러] --snapshot-ym 형식이 올바르지 않습니다 (YYYYMM 6자리 숫자): {!r}".format(
            snapshot_ym))
        return 2

    # 교차검증 쿼리는 적재 **전** baseline 측정에도 쓰므로 스캔 전에 만든다.
    scope = parse_scope(opts["sigungu_code"])
    if not scope:
        parcel_query = "select=pnu"
        ub_query = None   # 전국은 점포를 REST 로 세지 않는다(direct_count)
        ub_label = "would-insert(전체)"
    else:
        # unit_business 에는 sigungu_code 칼럼이 없어 PNU 앞자리로 좁힌다
        # (PNU 앞 5자리 = 시군구코드라 접두사가 그대로 통한다).
        parcel_query = "select=pnu&" + rest_scope_filter(
            "sigungu_code", scope, exact_len=5)
        ub_query = "select=biz_no&snapshot_ym=eq.{}&{}".format(
            snapshot_ym, rest_scope_filter("pnu", scope))
        ub_label = "would-insert(유효 PNU만)"

    # 연결 정보는 스캔 **전에** 확인한다 — 전국 스캔은 수십 분이 걸리는데
    # 다 끝난 뒤에 .env가 없어 실패하면 그 시간이 통째로 날아간다.
    base_url = headers = None
    parcel_before = 0
    if not opts["dry_run"]:
        print("Supabase 연결 확인 중...", flush=True)
        try:
            base_url, key = get_supabase_config()
        except RuntimeError as e:
            print("[에러] {}".format(e))
            return 1
        headers = {"apikey": key, "Authorization": "Bearer {}".format(key)}

        # parcel 은 분기 축이 없는 **누적** 테이블이다(schema.sql: snapshot_ym 컬럼
        # 없음). 적재 후 총행수를 이번 스캔 고유 PNU 수와 등호로 비교하면 이전
        # 분기·이전 시군구가 남긴 행 때문에 반드시 어긋난다 — 기준값을 미리 잰다.
        #
        # baseline 실패 시 return 1(하드 스톱)로 결정 — 완화(경고만 내고 옛 등호
        # 비교로 진행)는 기각: 지금 고치려는 바로 그 버그(누적 총행수를 단일 실행
        # 스캔 수와 등호 비교)를 되살린다.
        # HTTP 500 의 원인(2026-12-25 실측) = REST 연결의 8초 제한에 걸린
        # `57014 statement timeout`. 필지 표 세기는 1.0~1.7초라 REST 로 충분하고,
        # 걸리는 것은 점포 표 한 분기(275만 줄 · 8.2~9.1초)뿐이라 전국 모드의 점포
        # 세기만 직통 연결(direct_count)로 한다.
        try:
            parcel_before = rest_count(base_url, headers, "parcel", parcel_query)
        except RuntimeError as e:
            print("[에러] parcel 기준값 조회 실패: {}".format(e))
            return 1

        # 전국 모드는 끝에서 직통 연결로 센다 — 안 되는 것을 2시간 넣은 뒤가 아니라 지금 안다.
        if not scope:
            try:
                direct_count("select 1;")
            except RuntimeError as e:
                print("[에러] 직통 연결(SANGGA_DATABASE_URL) 확인 실패 — "
                      "적재 전에 멈춥니다(아무것도 안 넣었습니다): {}".format(e))
                print("       python scripts/dbx.py --check 로 연결을 확인한 뒤 같은 명령을 다시 실행하세요.")
                return 1

    # 표지 사전 점검(결정 0035 · 2026-10-07 (2)) — 전국 적재 + 실제 실행일 때만, 첫 upsert **전에**.
    # 표지 RPC 가 안 되면 2시간 적재가 끝난 뒤가 아니라 지금 멈춘다(아무것도 안 넣었다).
    pre_loaded = None
    if should_mark_loaded(scope, opts["dry_run"]):
        try:
            pre_loaded = precheck_flag(base_url, headers)
        except RuntimeError as e:
            print("[에러] 표지 사전 점검 실패 — 적재 전에 멈춥니다(아무것도 안 넣었습니다): {}".format(e))
            print("       열쇠·주소를 확인한 뒤 같은 명령을 그대로 다시 실행하세요 · "
                  "표지 상태는 python scripts/publish_snapshot.py --show")
            return 1

    sent = Counter()

    def flush_file(parcel_records, unit_business_records):
        """시도 파일 1개를 다 읽을 때마다 적재하고 버퍼를 비운다.

        전국은 parcel 110만·unit_business 270만 후보라 전부 모아두면 메모리가
        터진다. 적재 결과는 파일 순서와 무관하게 같다(둘 다 멱등 upsert).
        """
        if opts["dry_run"]:
            return
        if parcel_records:
            # 빈 주소·좌표 키를 빼고(기존 값 유지) 키 묶음마다 따로 보낸다 — drop_empty_location.
            # 행은 하나도 빼지 않는다(새 필지는 넣어야 한다) — 보낸 행 합계 = parcel_records 수.
            for group in group_by_keys(drop_empty_location(r) for r in parcel_records):
                sent["parcel"] += upsert_batch(base_url, headers, "parcel", group)
        if unit_business_records:
            sent["unit_business"] += upsert_batch(
                base_url, headers, "unit_business", unit_business_records)

    # 적재 전 관문(물결 2-2c) — 적재는 시·도 파일 하나를 읽을 때마다 바로 upsert 한다(위 flush_file).
    # 그래서 '첫 upsert 전에' 시·도별 칸 true 수를 알려면 원본을 **한 번 먼저** 훑어야 한다 — dry-run 과
    # 같은 길(쓰기 0 · 파일마다 버퍼를 버린다). 걸리면 아무것도 안 넣고 멈춘다(append-only — 틀리게 넣으면
    # 그 분기는 영영 못 고친다). 실적재 시간이 원본 훑기 한 번만큼 는다.
    if not opts["dry_run"]:
        print("적재 전 관문: 원본을 먼저 한 번 훑습니다(쓰기 0)...", flush=True)
        try:
            pre = scan_and_build(opts["dir"], opts["sigungu_code"], snapshot_ym,
                                 on_file_done=lambda _p, _u: None)
        except RuntimeError as e:
            print("[에러] {}".format(e))
            return 1
        gate_problems = print_basement_gate(pre)
        if gate_problems:
            print("[에러] 적재 전 관문 불일치 — 적재 전에 멈춥니다(아무것도 안 넣었습니다): {}".format(
                " · ".join(gate_problems)))
            print("       원본 층정보에 새 꼴이 생겼는지(--dry-run 의 층정보 분포) 보고 "
                  "normalize_floor.is_basement_without_number 를 먼저 맞추세요 "
                  "(판정 함수가 이미 지하로 보는 새 꼴('지하' 등) 때문이면 원본 '지' 세는 줄을 맞춥니다).")
            return 1

    print("스캔 시작: {} (시군구코드={}, 기준월={})".format(
        opts["dir"], opts["sigungu_code"], snapshot_ym), flush=True)
    try:
        result = scan_and_build(
            opts["dir"], opts["sigungu_code"], snapshot_ym, on_file_done=flush_file)
    except RuntimeError as e:
        print("[에러] {}".format(e))
        return 1
    print_scan_report(result, opts["sigungu_code"], opts["gu_name"], snapshot_ym)
    gate_problems = print_basement_gate(result)

    if opts["dry_run"]:
        print("")
        print("--dry-run 지정 — DB 적재는 건너뜁니다.")
        if gate_problems:
            print("[경고] 적재 전 관문 불일치 — 이대로 실적재하면 첫 upsert 전에 거부됩니다: {}".format(
                " · ".join(gate_problems)))
            return 1
        return 0

    # 본 스캔 관문 재결과(물결 2-2c 적대 검사 🟡3) — 사전 관문을 통과했어도 두 번 훑는 사이에 원본이 바뀌면
    # 본 스캔 관문이 어긋날 수 있다. 본 스캔은 파일마다 바로 upsert 하므로(flush_file) 행은 이미 들어갔다 —
    # 조용히 지나가지 않고 교차검증·표지 올리기 **전에** 멈춘다(표지를 안 올리면 화면은 그 분기를 안 낸다).
    if gate_problems:
        print("[에러] 본 스캔 관문 불일치 — {}".format(" · ".join(gate_problems)))
        print("       본 스캔 도중 행은 이미 들어갔습니다 · 표지는 올리지 않습니다 · "
              "원본 파일이 사전 관문 뒤에 바뀌었는지 확인한 뒤 다시 돌리세요.")
        return 1

    if not result["parcel_count"] and not result["unit_business_count"]:
        print("[에러] 적재할 행이 없습니다. --sigungu-code/--dir 를 확인하세요.")
        return 1

    print("")
    print("=" * 78)
    print("적재 완료: parcel {:,}행 / unit_business {:,}행".format(
        sent["parcel"], sent["unit_business"]))
    print("=" * 78)

    print("")
    print("교차 확인 중...", flush=True)
    # 시군구 모드에서는 pnu=like 로 이 시군구만 좁혀 센다(다른 시군구가 같은
    # 테이블에 적재될 때 서로 섞여 오탐하는 것을 방지). 그래서 비교 대상도 유효
    # PNU가 있는 행만으로 맞춘다 — PNU 무효 행(시군구 귀속 불가)까지 포함한 전체
    # would-insert 건수는 위 스캔 보고서에 이미 나와 있다.
    # 전국 모드에서는 좁힐 시군구가 없으므로 기준월 전체와 견준다(무효 PNU 행 포함).
    ub_expected = (result["unit_business_count"] if not scope
                   else result["ub_with_pnu_count"])

    try:
        parcel_count = rest_count(base_url, headers, "parcel", parcel_query)
        if scope:
            ub_count = rest_count(base_url, headers, "unit_business", ub_query)
        else:
            ub_count = direct_count(publish_snapshot.build_exists_sql(snapshot_ym))
    except RuntimeError as e:
        print("[에러] 교차 확인 실패 — 행은 이미 들어갔고 표지는 안 올렸습니다: {}".format(e))
        return 1

    # parcel은 누적 테이블이라 "총행수 == 이번 스캔 수"로는 판정할 수 없다
    # (이전 분기·이전 시군구가 남긴 행 때문에 반드시 어긋난다).
    #
    # ⚠️ 정직하게 적어 둔다 — 아래 ①은 **현재 검출력이 0인 항등식**이다
    # (적대검증 2026-08-10 지적). scan_and_build가 `parcel_count += len(new_parcels)`
    # 한 직후 같은 리스트를 on_file_done으로 넘기고, flush_file은 upsert_batch가
    # 돌려주는 len(rows)를 sent에 더하므로 두 값은 언제나 같다. 실패하면 예외가
    # 나서 여기까지 오지도 않는다. 그러므로 **실질 판정은 ② 하나**다.
    #   ①에 진짜 검출력을 주려면 upsert_batch가 PostgREST가 실제로 반영한 행 수를
    #   돌려줘야 한다(Prefer: return=representation 또는 count 헤더). 지금은 그 값을
    #   안 받으므로 ①은 "구조가 바뀌면 깨지는 가드" 정도의 의미만 갖는다.
    # ② 적재 전후 증가분이 이번 스캔 범위를 벗어나지 않나 — 음수거나 스캔 수보다
    #   커지면 이상 신호(다른 프로세스가 동시에 넣었거나 baseline이 잘못 잡힌 것).
    parcel_new = parcel_count - parcel_before
    parcel_ok = (
        sent["parcel"] == result["parcel_count"]          # ① 항등식(위 주석 참조)
        and 0 <= parcel_new <= result["parcel_count"]     # ② 실질 판정
    )
    ub_ok = ub_count == ub_expected

    print("  parcel        스캔 고유 PNU {:,} / 전송 {:,} / 신규 {:,} (적재 전 {:,} → 후 {:,})  [{}]".format(
        result["parcel_count"], sent["parcel"], parcel_new, parcel_before, parcel_count,
        "일치" if parcel_ok else "불일치 — 확인 필요"))
    print("  unit_business {} {:,} vs {} count {:,}  [{}]".format(
        ub_label, ub_expected, "REST" if scope else "직통", ub_count,
        "일치" if ub_ok else "불일치 — 확인 필요"))

    if not (parcel_ok and ub_ok):
        print("[에러] 교차검증 불일치 — 위 결과를 확인하세요.")
        return 1

    # 분기 표지(결정 0035) — 전국 적재 + 교차검증 일치 뒤에만 '다 들어온 분기'를 적는다.
    # 화면은 아직 그대로다(보여 주는 분기는 post_load.py 가 요약표를 구운 뒤 올린다).
    if not should_mark_loaded(scope, opts["dry_run"]):
        print("표지는 안 올렸습니다(전국 적재가 아니라서) — 올리려면 "
              "python scripts/publish_snapshot.py --loaded {}".format(snapshot_ym))
        return 0
    # 옛(또는 같은) 분기 재적재 — 표지는 앞으로만 가므로 RPC 를 불러도 그대로다. 옛 분기는 시·도 파일
    # 수가 지금과 달라(예 201512 는 18개) 파일 수 관문이 오경보를 내므로 둘 다 건너뛴다(2026-10-07 (2)).
    # ⓘ 사전 점검을 건너뛴 경우(점포 표가 비었음 — pre_loaded 모름)는 아래 원래 길로 간다.
    if pre_loaded is not None and snapshot_ym <= pre_loaded:
        print("표지는 그대로입니다 — {} 은 다 들어온 분기 {} 와 같거나 옛 분기라(표지는 앞으로만) "
              "파일 수 관문·표지 올리기를 건너뜁니다.".format(snapshot_ym, pre_loaded))
        print("       넣은 행이 있으면 이어서 python scripts/post_load.py · python scripts/post_load.py --check")
        return 0
    # 적재 직후 확인(물결 2-2c) — 새 분기 전국 적재에서 그 분기 floor_basement_unknown 이 null 인 행이 있으면
    # 칸이 생기기 전 적재기로 일부를 넣다 이어 넣은 섞인 분기다. 표지를 올리지 않는다(올리면 post_load 가 그
    # 분기를 화면에 낸다). ⓘ 옛·같은 분기 재적재(위)는 건너뛴다 — 옛 분기는 null 이 정상이다(👤 D1 append only).
    try:
        null_rows = basement_unknown_null_count(snapshot_ym)
    except RuntimeError as e:
        print("[에러] 적재 직후 확인(지하인데 층 모름 칸 null 수) 조회 실패 — 행은 이미 들어갔고 "
              "표지는 안 올렸습니다: {}".format(e))
        return 1
    print("  floor_basement_unknown null {:,}행 (기대 0)  [{}]".format(
        null_rows, "일치" if null_rows == 0 else "섞임 — 확인 필요"))
    if null_rows != 0:
        print("[경고] {} 분기에 '지하인데 층 모름' 칸이 빈 행이 {:,}개 있습니다 — 칸이 생기기 전 적재기로 일부를 "
              "넣은 분기에 이어 넣은 것으로 보입니다. 표지는 안 올렸습니다(append-only 라 그 행은 못 고칩니다 — "
              "어떻게 할지 먼저 정하세요).".format(snapshot_ym, null_rows))
        return 1
    missing = missing_for_mark(result)
    if missing:
        print("[에러] 표지는 안 올렸습니다 — 빠진 파일 {}개: {}".format(len(missing), " · ".join(missing)))
        print("       빠진 시·도를 채워 다시 적재하거나, 이대로 다 들어온 게 맞다고 확인했으면 "
              "python scripts/publish_snapshot.py --loaded {} 뒤 python scripts/post_load.py".format(snapshot_ym))
        return 1
    ok, body = mark_snapshot_loaded(base_url, headers, snapshot_ym, ub_count)
    if not ok:
        # 넣은 행은 그대로 둔다(append-only) — 표지만 손으로 적으면 된다.
        print("[에러] 표지를 못 올렸습니다 — python scripts/publish_snapshot.py --loaded {} 로 직접 ({})"
              .format(snapshot_ym, body))
        return 1
    print("표지: 다 들어온 분기 {} · 보여 주는 분기 {} — 화면은 이어서 python scripts/post_load.py 가 "
          "요약표를 구운 뒤 바뀝니다.".format(body.get("loaded_ym"), body.get("published_ym")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
