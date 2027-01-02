# -*- coding: utf-8 -*-
"""브이월드 전국 토지특성 일괄 CSV(zip) → parcel 테이블 적재

`parcel` 의 토지특성을 채우는 **하나뿐인 길**이다. 조회 창구(API)로 받던 수집기·적재기는
2027-01-02 에 걷어냈다 — 땅 자료는 무료 묶음 파일로만 채운다(사장님 결정 2026-12-31).
브이월드 국가중점데이터 포털에서 반기마다 내려받는 시도별 전체데이터(AL) zip 17개를
읽어 `parcel`의 5+1 칸(지목·면적·용도지역·도로접면·공시지가·기준연도)을 채운다.

CSV 값을 믿는 근거 (2026-08-10 실측 — 그때는 API 도 쓰고 있었다):
  강남 교집합 12,261필지에서 **API값과 4개 항목(도로접면·공시지가·지목·용도지역)이
  100.00% 일치**했다. 즉 일괄 CSV는 API와 같은 원천이다. 전국 110만 필지를 API로
  받으면 218일이 걸리지만 CSV는 17파일이면 끝난다(`docs/decisions/0003`).

⚠️ 이 적재기의 규칙:
  1. **parcel에 없는 PNU는 만들지 않는다.** 우리 대상은 상권정보에서 나온 필지다.
     그 밖의 PNU를 새로 만들면 화면·집계의 분모가 조용히 늘어난다. 건너뛰고 센다.
  2. **raw는 건드리지 않는다.** zip은 읽기만 하고 압축을 풀지도 않는다.
  3. **collect_progress를 쓰지 않는다.** 로컬 배치 + 멱등 재실행이라 이어받기가
     필요 없다(`load_sangkwon_snapshot.py`의 명시된 전례와 같다). 진행 상황은
     파일(시도) 단위 출력으로 대신한다.
  4. **덮어쓰기 안전.** 이미 값이 있는 필지도 최신 스냅샷 값으로 덮어쓴다 —
     위 교차검증 100% 일치가 근거이고, 반기 갱신 때 재실행하기 위함이다.
     단 CSV 가 빈 값으로 준 칸은 보내지 않는다 — 빈 값으로 기존 값을 지우지 않는다.

메모리: 파일(시도) 1개를 다 읽은 뒤 그 파일 몫만 배치 upsert 하고 버퍼를 비운다.
전국 시드(parcel 110만) 뒤에도 한 번에 들고 있는 것은 시도 1개분뿐이다.

사용법:
  python scripts/collectors/load_vworld_bulk.py --dry-run
  python scripts/collectors/load_vworld_bulk.py
  python scripts/collectors/load_vworld_bulk.py --raw-dir data/raw/vworld_bulk/202605
"""

import argparse
import csv
import io
import json
import os
import sys
import time
import zipfile
from collections import Counter

import requests
from dotenv import load_dotenv

_COLLECTORS_DIR = os.path.dirname(os.path.abspath(__file__))
_SCRIPTS_DIR = os.path.dirname(_COLLECTORS_DIR)
for _p in (_SCRIPTS_DIR, _COLLECTORS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from check_data_quality import PNU_RE, raise_field_size_limit  # noqa: E402

PROJECT_ROOT = os.path.dirname(os.path.dirname(_COLLECTORS_DIR))
RAW_SUBDIR = "vworld_bulk"

# 파일명 규격: AL_D195_<시도코드>_<기준일>.zip (AL=전체데이터. 변동데이터 CH는 안 쓴다)
ZIP_PREFIX = "AL_D195_"

# 이 CSV는 cp949다(2026-08-10 서울 파일 실측). 상권정보 CSV(utf-8-sig)와 다르므로
# ENCODING_CANDIDATES 자동판별을 쓰지 않고 고정한다 — 원천이 하나뿐이라 후보가 없다.
CSV_ENCODING = "cp949"

BATCH_SIZE = 500
SELECT_PAGE_SIZE = 1000
REST_TIMEOUT_SEC = 120

# 전국 시드(docs/decisions/0005 §[A] 결정 2 결함 1)와 같은 근거로, 배치 전송을
# collect_building_ledger.py의 fetch_page와 같은 패턴(RETRY_COUNT=3, 지수
# 백오프 2초·4초)으로 재시도한다.
RETRY_COUNT = 3
RETRY_BACKOFF_BASE_SEC = 2


def to_int(value):
    """정수로. 빈 값·숫자 아님이면 None (0을 None으로 만들지 않는다)."""
    s = str(value).strip() if value is not None else ""
    if not s:
        return None
    try:
        return int(float(s))
    except ValueError:
        return None


def to_float(value):
    s = str(value).strip() if value is not None else ""
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def clean_text(value):
    s = str(value).strip() if value is not None else ""
    return s or None


# CSV 컬럼(26개) 중 우리가 쓰는 것만. 이름으로 찾는다 — 인덱스 하드코딩 금지.
COL_PNU = "고유번호"
COL_MAP = (
    # (parcel 컬럼, CSV 컬럼, 변환 함수)
    ("jimok", "지목명", clean_text),
    ("use_zone", "용도지역명1", clean_text),
    ("road_contact", "도로접면", clean_text),
    ("land_price", "공시지가", to_int),
    ("land_price_year", "기준연도", to_int),
    ("land_area_m2", "토지면적", to_float),
)
REQUIRED_COLS = (COL_PNU,) + tuple(src for _dst, src, _fn in COL_MAP)
FILLABLE_COLS = tuple(dst for dst, _src, _fn in COL_MAP)


class MissingColumnsError(Exception):
    """CSV 헤더에 REQUIRED_COLS 중 일부가 없음."""

    def __init__(self, missing_cols, filename):
        super().__init__("{}: 필요한 컬럼 없음 {}".format(filename, missing_cols))
        self.missing_cols = missing_cols
        self.filename = filename


class EmptyFileError(Exception):
    """CSV에 헤더 행조차 없음."""


# ── 순수 로직 (네트워크·DB 없음 — 테스트 대상) ─────────────────────────────────


def build_col_index(header, filename):
    """헤더 이름 -> 인덱스. REQUIRED_COLS 중 빠진 게 있으면 MissingColumnsError."""
    header = [h.strip().lstrip("\ufeff") for h in header]
    idx = {h: i for i, h in enumerate(header)}
    missing = [c for c in REQUIRED_COLS if c not in idx]
    if missing:
        raise MissingColumnsError(missing, filename)
    return idx


def build_parcel_update(pnu, row, idx):
    """CSV 1행 → 6칸을 전부 담은 dict(값이 없으면 None).

    ⚠️ 이 dict 를 그대로 보내지 않는다. None 을 그대로 upsert 하면 DB 에 있던 값이
    NULL 로 덮인다 — `scan_zip_file` 이 `drop_empty_cols` 로 빈 칸의
    키를 빼고, `main` 이 `group_by_keys` 로 키 묶음이 같은 행끼리만 한 배치로 보낸다.
    PostgREST 벌크 upsert 는 배치 안에서 본 키들을 대상 컬럼으로 삼기 때문에, 한 배치
    안에 키 묶음이 다른 행이 섞이면 매핑이 어긋난다.

    `bjd_code`·`sigungu_code`는 NOT NULL이라 upsert의 INSERT 경로에 필요하다.
    CSV의 법정동코드에서 자르지 않고 **DB의 기존 값을 그대로 되돌려 넣는다**
    (호출부가 채운다) — 자릿수 규칙을 코드가 다시 가정하지 않기 위해서다.
    """
    rec = {"pnu": pnu}
    for dst, src, fn in COL_MAP:
        rec[dst] = fn(row[idx[src]])
    return rec


FILL_COLS = ("jimok", "use_zone", "road_contact", "land_price",
             "land_price_year", "land_area_m2")
# 지가와 그 기준연도는 한 쌍이다 — 한쪽만 보내면 옛 가격에 새 연도가(또는 그 반대가)
# 붙는다. 둘 중 하나라도 비면 둘 다 보내지 않는다(DB 기존 쌍을 그대로 둔다).
PRICE_PAIR = ("land_price", "land_price_year")
STAT_NOTHING_TO_SEND = "보낼 칸 없음(안 보냄)"
STAT_PRICE_PAIR_BROKEN = "지가·연도 한쪽만 있음(둘 다 유지)"
# 「보낼 칸 없음」 중 지가·연도 한쪽만 있어 쌍 규칙으로 빠진 필지 — 원자료가 빈 값만 준
# 필지와 섞어 세면 「브이월드가 빈 값만 줬다」로 잘못 읽힌다.
STAT_NOTHING_PAIR_ONLY = "보낼 칸 없음 중 지가·연도 한쪽만"


def year_missing_warning(year_seen, price_without_year):
    """한 회차에서 기준연도가 **모든 필지에서** 빈 값이고 지가는 있는 필지가 있으면 경고 한 줄.

    쌍 규칙 때문에 그 지가는 전부 안 보내져 옛 값으로 남는다 — 종료코드는 0 이라 요약에서만
    보인다. 일부 필지만 연도가 비는 것은 흔한 일이라 경고하지 않는다(None 을 돌려준다).
    """
    if year_seen or not price_without_year:
        return None
    return ("⚠️ 기준연도 칸이 모든 필지에서 빈 값입니다 — 지가 {:,}건을 쌍 규칙으로 보내지 않았습니다"
            "(기존 지가 유지). 원자료의 연도 칸 이름·값이 바뀌지 않았는지 확인하세요."
            .format(price_without_year))


def drop_empty_cols(rec):
    """6칸 중 값이 없는 칸의 키를 뺀 새 dict 와 뺀 칸 목록을 돌려준다.

    0·0.0 은 값이다(`is None` 으로만 판정). 지가·기준연도는 한 쌍이라 한쪽만 비어도
    둘 다 뺀다. 6칸이 아닌 키(pnu·bjd_code·sigungu_code)는 건드리지 않는다.
    """
    dropped = [c for c in FILL_COLS if rec.get(c) is None]
    if any(c in dropped for c in PRICE_PAIR):
        dropped = [c for c in FILL_COLS if c in dropped or c in PRICE_PAIR]
    out = {k: v for k, v in rec.items() if k not in dropped}
    return out, dropped


def group_by_keys(rows):
    """키 묶음이 같은 행끼리 모은다 — 한 배치 안의 모든 행이 같은 키를 갖게 한다.

    처음 나온 순서를 지킨다(같은 입력이면 같은 배치 순서).
    """
    groups = {}
    for r in rows:
        groups.setdefault(tuple(sorted(r)), []).append(r)
    return list(groups.values())


def discover_zip_files(raw_dir):
    """raw_dir 안의 AL_D195_*.zip 목록(정렬). 하위 폴더는 보지 않는다 — 시도 파일은
    회차 폴더 하나에 평면으로 놓인다."""
    if not os.path.isdir(raw_dir):
        return []
    return sorted(
        os.path.join(raw_dir, n)
        for n in os.listdir(raw_dir)
        if n.upper().startswith(ZIP_PREFIX) and n.lower().endswith(".zip")
    )


def scan_zip_file(zip_path, existing, encoding=CSV_ENCODING):
    """zip 1개(=시도 1개)를 스트리밍으로 훑어 parcel 갱신 후보를 만든다.

    압축을 풀지 않고 zip 안의 CSV를 그대로 흘려 읽는다(797MB × 17을 디스크에
    다시 쓰지 않기 위함).

    반환 dict:
      file     파일명
      stats    Counter(rows / col_mismatch / invalid_pnu / not_in_parcel / dup_in_file)
      matched  int  — parcel 에 있는 필지 수(파일 안 중복 PNU 는 하나로 · 보낼 칸이 없는
               필지도 든다)
      rows     list(보낼 행)  — 6칸 전부 담은 rec(빈 값은 None)에서 빈 칸의 키를 뺀 것.
               보낼 칸이 하나도 없는 필지는 빠진다(empty 에 센다)
      filled   Counter(parcel 컬럼 -> 보낼 행에 값이 들어간 건수)
      empty    Counter("<칸> 빈 칸(유지)" / 지가·연도 한쪽만 / 보낼 칸 없음 /
               보낼 칸 없음 중 지가·연도 한쪽만 -> 건수)
      years    Counter(year_seen = 기준연도가 있는 필지 / price_without_year = 지가는
               있는데 기준연도가 빈 필지) — 연도 칸이 통째로 빈 회차를 경고하는 데 쓴다
    """
    name = os.path.basename(zip_path)
    stats = Counter()
    updates = {}

    with zipfile.ZipFile(zip_path) as zf:
        csv_names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
        if len(csv_names) != 1:
            raise ValueError(
                "{}: zip 안 CSV가 1개가 아닙니다 ({}개) — 파일 구조가 바뀌었는지 확인하세요.".format(
                    name, len(csv_names))
            )
        with zf.open(csv_names[0]) as raw:
            reader = csv.reader(io.TextIOWrapper(raw, encoding=encoding, newline=""))
            try:
                header = next(reader)
            except StopIteration:
                raise EmptyFileError("{}: 헤더 행조차 없습니다.".format(name))
            idx = build_col_index(header, name)
            n_cols = len(header)
            i_pnu = idx[COL_PNU]

            for row in reader:
                stats["rows"] += 1
                if len(row) != n_cols:
                    stats["col_mismatch"] += 1
                    continue
                pnu = row[i_pnu].strip()
                if not PNU_RE.match(pnu):
                    # 특수 블록 지번(`중`·`단`·`주` 등 문자 포함). 전국 33,276건(0.09%) 실측.
                    stats["invalid_pnu"] += 1
                    continue
                if pnu not in existing:
                    stats["not_in_parcel"] += 1
                    continue
                if pnu in updates:
                    # 파일 내 중복은 실측 0건(서울 889,017행 전부 고유 PNU)이지만,
                    # 나더라도 같은 원천의 재게재이므로 마지막 행이 이기게 둔다.
                    stats["dup_in_file"] += 1
                rec = build_parcel_update(pnu, row, idx)
                bjd_code, sigungu_code = existing[pnu]
                rec["bjd_code"] = bjd_code
                rec["sigungu_code"] = sigungu_code
                updates[pnu] = rec

    # 6칸 전부 담은 rec(updates)와 보낼 행(rows)을 둘 다 끝까지 들고 있으면 큰 시도 파일에서
    # dict 가 두 벌이 된다 — 옮기는 즉시 updates 에서 꺼내 놓는다(넣은 순서 그대로라 보낼 행의
    # 순서·내용은 같다). 밖에는 rows 한 목록과 매칭 수(matched)만 돌려준다.
    matched = len(updates)
    rows = []
    filled = Counter()
    empty = Counter()
    years = Counter()
    for pnu in list(updates):
        rec = updates.pop(pnu)
        out, dropped = drop_empty_cols(rec)
        for col in dropped:
            empty["{} 빈 칸(유지)".format(col)] += 1
        if rec[PRICE_PAIR[1]] is not None:
            years["year_seen"] += 1
        elif rec[PRICE_PAIR[0]] is not None:
            years["price_without_year"] += 1
        pair_broken = (rec[PRICE_PAIR[0]] is None) != (rec[PRICE_PAIR[1]] is None)
        if pair_broken:
            empty[STAT_PRICE_PAIR_BROKEN] += 1
        if len(dropped) == len(FILLABLE_COLS):
            # 보낼 칸이 하나도 없다 — pnu·bjd·sigungu 만 보내 봐야 바뀌는 것이 없다.
            empty[STAT_NOTHING_TO_SEND] += 1
            if pair_broken:
                empty[STAT_NOTHING_PAIR_ONLY] += 1
            continue
        rows.append(out)
        for col in FILLABLE_COLS:
            if col in out:
                filled[col] += 1

    return {"file": name, "stats": stats, "matched": matched, "rows": rows,
            "filled": filled, "empty": empty, "years": years}


# ── DB (Supabase REST) ───────────────────────────────────────────────────────


def get_supabase_config():
    load_dotenv()
    url = os.environ.get("SANGGA_SUPABASE_URL", "").strip().rstrip("/")
    key = (os.environ.get("SANGGA_SUPABASE_SERVICE_KEY")
           or os.environ.get("SANGGA_SUPABASE_ANON_KEY") or "").strip()
    if not url or not key:
        raise RuntimeError(".env에 SANGGA_SUPABASE_URL과 키(SERVICE 또는 ANON)가 필요합니다.")
    return url, key


def _post_batch_with_retry(base_url, table, headers, data, batch_no, total_batches,
                           retry_count=RETRY_COUNT, backoff_base=RETRY_BACKOFF_BASE_SEC,
                           sleep=time.sleep, label=None):
    """배치 하나를 전송한다. 네트워크 오류·5xx는 지수 백오프로 재시도(최대
    retry_count회 시도), 4xx는 즉시 실패시킨다 — 요청 자체가 잘못된 것이라
    반복해도 같은 결과이기 때문이다(collect_building_ledger.py의 fetch_page와
    같은 구분).

    `label`(예: "묶음 2/3")은 재시도·실패 글의 배치 번호 앞에 붙는다 — 키 묶음마다
    배치 번호가 1부터 다시 매겨지므로, 없으면 어느 묶음이 실패했는지 모른다.
    """
    where = "배치 {}/{}".format(batch_no, total_batches)
    if label:
        where = "{} · {}".format(label, where)
    last_err = None
    for attempt in range(1, retry_count + 1):
        try:
            r = requests.post(
                "{}/rest/v1/{}".format(base_url, table),
                headers=headers, data=data, timeout=REST_TIMEOUT_SEC,
            )
        except requests.RequestException as e:
            last_err = "네트워크 오류: {}".format(e)
        else:
            if r.status_code >= 500:
                last_err = "HTTP {}: {}".format(r.status_code, r.text[:300])
            elif r.status_code >= 300:
                raise RuntimeError("{} {} 저장 실패 (HTTP {}): {}".format(
                    table, where, r.status_code, r.text[:300]))
            else:
                return r
        if attempt < retry_count:
            wait = backoff_base ** attempt
            print("  [{}] {} 전송 실패(시도 {}/{}) — {}초 뒤 재시도: {}".format(
                table, where, attempt, retry_count, wait, last_err),
                flush=True)
            sleep(wait)
    raise RuntimeError("{} {} 저장 실패 — 재시도 {}회 소진: {}".format(
        table, where, retry_count, last_err))


def upsert_batch(base_url, headers, table, rows, batch_size=BATCH_SIZE, sleep=time.sleep,
                 label=None):
    """rows를 batch_size 단위로 table에 upsert. 실제로 보낸 행 수를 돌려준다.

    배치 전송은 _post_batch_with_retry가 재시도한다(네트워크 오류·5xx만 — 4xx는
    즉시 실패). `sleep`은 테스트에서 실제로 기다리지 않도록 주입할 수 있다.
    `label` 은 재시도·실패 글에 붙일 묶음 이름(예: "묶음 2/3") — 없으면 배치 번호만.
    """
    sent = 0
    total_batches = (len(rows) + batch_size - 1) // batch_size
    for i in range(0, len(rows), batch_size):
        part = rows[i:i + batch_size]
        batch_no = i // batch_size + 1
        req_headers = dict(headers, **{
            "Content-Type": "application/json",
            "Prefer": "resolution=merge-duplicates,return=minimal",
        })
        data = json.dumps(part, ensure_ascii=False).encode("utf-8")
        _post_batch_with_retry(
            base_url, table, req_headers, data, batch_no, total_batches, sleep=sleep,
            label=label,
        )
        sent += len(part)
    return sent


def fetch_existing_parcels(base_url, headers, page_size=SELECT_PAGE_SIZE):
    """pnu -> (bjd_code, sigungu_code) 전량. upsert의 INSERT 경로가 NOT NULL을 요구한다.

    ⚠️ limit/offset이 아니라 pnu 기준 **keyset** 페이지네이션을 쓴다
    (`pnu=gt.<직전 페이지 마지막 pnu>`). parcel이 전국 규모(110만 행)가 되면
    1,100페이지를 offset으로 넘기는 동안 다른 곳에서 INSERT가 일어날 수 있는데,
    offset 방식은 그 사이 앞쪽에 새 행이 끼어들면 뒤 페이지 전체가 밀려 일부
    행을 건너뛴다(docs/decisions/0005 §[A] 결정 2 결함 2). pnu는 PK(char(19))라
    정렬이 유일하게 결정되므로 "직전 페이지 마지막 pnu보다 큰 것"으로 다음
    페이지를 요청하면 밀림이 없다. 첫 페이지는 조건 없이 시작한다.
    """
    result = {}
    last_pnu = None
    while True:
        cursor = "&pnu=gt.{}".format(last_pnu) if last_pnu is not None else ""
        url = "{}/rest/v1/parcel?select=pnu,bjd_code,sigungu_code&order=pnu.asc&limit={}{}".format(
            base_url, page_size, cursor)
        r = requests.get(url, headers=headers, timeout=REST_TIMEOUT_SEC)
        if r.status_code >= 300:
            raise RuntimeError("parcel 조회 실패 (HTTP {}): {}".format(
                r.status_code, r.text[:300]))
        page = r.json()
        if not page:
            break
        for row in page:
            result[row["pnu"]] = (row["bjd_code"], row["sigungu_code"])
        last_pnu = page[-1]["pnu"]
        if len(page) < page_size:
            break
    return result


# ── 메인 ─────────────────────────────────────────────────────────────────────


def latest_raw_dir():
    """data/raw/vworld_bulk 아래 가장 최근 회차 폴더. 없으면 None."""
    root = os.path.join(PROJECT_ROOT, "data", "raw", RAW_SUBDIR)
    if not os.path.isdir(root):
        return None
    dirs = sorted(d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d)))
    return os.path.join(root, dirs[-1]) if dirs else None


def default_raw_dir(period_key):
    return os.path.join(PROJECT_ROOT, "data", "raw", RAW_SUBDIR, period_key)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="브이월드 전국 토지특성 일괄 CSV → parcel 적재")
    p.add_argument("--raw-dir", default=None, help="zip 폴더 (기본: 가장 최근 회차)")
    p.add_argument("--period-key", default=None, help="회차 키 YYYYMM (--raw-dir 대신)")
    p.add_argument("--dry-run", action="store_true", help="DB에 쓰지 않고 미리보기만")
    return p.parse_args(argv)


def print_report(args, raw_dir, zips, totals, filled, empty, sample, sent, warning=None):
    print("=" * 78)
    print("브이월드 전국 토지특성 일괄 적재 {}".format(
        "— dry-run (DB 쓰기 0)" if args.dry_run else ""))
    print("=" * 78)
    print("  zip 폴더        {}".format(raw_dir))
    print("  파일 수         {}개".format(len(zips)))
    print("  읽은 행         {:,}".format(totals["rows"]))
    print("  PNU 형식 위반   {:,} (특수 블록 지번 — 건너뜀)".format(totals["invalid_pnu"]))
    print("  parcel 미보유   {:,} (만들지 않는다 — 세기만)".format(totals["not_in_parcel"]))
    if totals["col_mismatch"]:
        print("  ⚠️ 칸 수 불일치  {:,} (건너뜀)".format(totals["col_mismatch"]))
    if totals["dup_in_file"]:
        print("  ⚠️ 파일 내 중복 PNU {:,} (마지막 행이 이김)".format(totals["dup_in_file"]))
    # 「parcel 과 맞은 필지」= 매칭 수(보낼 칸이 없는 필지도 든다) · 「보낸(보낼) 행」= 실제로
    # 보내는 행 수.
    print("  parcel 과 맞은 필지 {:,}".format(totals["matched"]))
    print("  보낸(보낼) 행   {:,}".format(totals["to_send"]))
    print("  키 묶음(배치 갈래) {:,} (파일마다 센 합)".format(totals["groups"]))
    for col in FILLABLE_COLS:
        print("    {:<18} 채움 {:>9,}".format(col, filled[col]))
    for k in sorted(empty):
        print("    {:<28} {:>7,}".format(k, empty[k]))
    if warning:
        print("  " + warning)
    if sample:
        print("")
        print("  [ 표본 1건 ] {}".format(sample["pnu"]))
        for col in FILLABLE_COLS:
            print("    {:<18} {}".format(
                col, sample[col] if col in sample else "(빈 칸 — 기존 값 유지)"))
    print("=" * 78)
    if args.dry_run:
        print("dry-run 이므로 DB에 쓰지 않았습니다.")
    else:
        print("parcel 갱신 완료: {:,}행".format(sent))


def main(argv=None):
    # 윈도우 콘솔(cp949)에서 한글·⚠️ 를 찍다 UnicodeEncodeError 로 죽지 않게
    # (`load_sangkwon_snapshot.main`과 같은 처리).
    try:
        if sys.stdout.isatty():
            sys.stdout.reconfigure(errors="replace")
        else:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: S110
        pass

    args = parse_args(argv)
    if args.raw_dir:
        raw_dir = args.raw_dir
    elif args.period_key:
        raw_dir = default_raw_dir(args.period_key)
    else:
        raw_dir = latest_raw_dir()
    if not raw_dir or not os.path.isdir(raw_dir):
        print("zip 폴더가 없습니다. 브이월드 포털에서 시도별 전체데이터(AL)를 먼저 받으세요.")
        return 1

    zips = discover_zip_files(raw_dir)
    if not zips:
        print("{} 안에 {}*.zip 이 없습니다.".format(raw_dir, ZIP_PREFIX))
        return 1

    raise_field_size_limit()

    # dry-run 이어도 parcel 목록은 읽어야 한다 — "parcel 과 맞은 필지"가 곧 parcel 보유 여부다.
    # (읽기만 한다. 쓰기는 --dry-run 이 아닐 때만.)
    base_url, sb_key = get_supabase_config()
    headers = {"apikey": sb_key, "Authorization": "Bearer {}".format(sb_key)}
    print("parcel PNU 목록 읽는 중...", flush=True)
    existing = fetch_existing_parcels(base_url, headers)
    print("  parcel 보유 PNU {:,}개".format(len(existing)), flush=True)

    totals = Counter()
    filled = Counter()
    empty = Counter()
    years = Counter()
    sample = None
    sent = 0

    for path in zips:
        result = scan_zip_file(path, existing)
        stats = result["stats"]
        matched = result["matched"]
        totals.update(stats)
        totals["matched"] += matched
        totals["to_send"] += len(result["rows"])
        filled.update(result["filled"])
        empty.update(result["empty"])
        years.update(result["years"])
        print("  {:<28} {:>10,}행  매칭 {:>8,}  특수지번 {:>6,}  미보유 {:>10,}".format(
            result["file"], stats["rows"], matched,
            stats["invalid_pnu"], stats["not_in_parcel"]), flush=True)

        # 표본은 보낼 행이 있는 **첫 zip** 의 첫 행이다(뒤 zip 이 덮지 않는다).
        if sample is None and result["rows"]:
            sample = result["rows"][0]
        # 키 묶음마다 따로 보낸다 — 한 배치 안의 모든 행이 같은 키를 갖는다.
        groups = group_by_keys(result["rows"])
        totals["groups"] += len(groups)
        if not args.dry_run:
            # 파일 1개 몫만 보내고 버퍼를 비운다(전국 시드 후 메모리 폭주 방지).
            for k, rows in enumerate(groups, 1):
                sent += upsert_batch(base_url, headers, "parcel", rows,
                                     label="{} 묶음 {}/{}".format(result["file"], k, len(groups)))

    warning = year_missing_warning(years["year_seen"], years["price_without_year"])
    print_report(args, raw_dir, zips, totals, filled, empty, sample, sent, warning=warning)

    # 실적재 모드(dry-run 아님)인데 parcel 과 맞은 필지가 0건이면 조용히 성공하지 않는다.
    # [A] 전국 시드(load_sangkwon_snapshot.py) 전에 실수로 이 스크립트를 먼저
    # 돌리면 parcel에 PNU가 하나도 없어 전량이 "미보유"로 세어지고 exit 0으로
    # 끝난다 — 다음 사람이 원인을 모른 채 "성공했는데 왜 안 채워졌지" 헤맨다
    # (docs/decisions/0005 §[A] 결정 2 결함 3, 형제 load_sangkwon_snapshot.py의
    # "적재할 행이 없습니다" 가드와 같은 취지).
    if not args.dry_run and not totals["matched"]:
        print("")
        print("[에러] parcel 과 맞은 필지가 0건입니다 — parcel에 이 CSV들의 PNU가 하나도 없습니다.")
        print("  [A] 전국 시드(load_sangkwon_snapshot.py)가 먼저 실행돼야 합니다"
              " (docs/decisions/0005 실행 순서 참조).")
        return 1
    # parcel 에는 있는데 전부 빈 값이라 보낸 행이 0 — 이것도 조용히 성공하지 않는다.
    if not args.dry_run and not totals["to_send"]:
        pair_only = empty[STAT_NOTHING_PAIR_ONLY]
        print("")
        print("[에러] 보낼 값이 있는 필지가 0건입니다.")
        print("  parcel 에 있는 필지 {:,}개가 모두 보낼 칸이 없습니다.".format(totals["matched"]))
        print("    CSV 가 빈 값만 줌 {:,}개 · 지가·연도 한쪽만 있어 쌍 규칙으로 뺌 {:,}개"
              .format(totals["matched"] - pair_only, pair_only))
        print("  → CSV 의 칸 이름·값이 바뀌지 않았는지 먼저 확인하세요.")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
