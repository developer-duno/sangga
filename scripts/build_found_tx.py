# -*- coding: utf-8 -*-
"""번지가 가려진 옛 거래를 건축물대장과 맞대 **땅이 하나뿐일 때만** 그 땅에 붙인다 (결과표 csv + meta).

왜
--
정부 실거래 공개 자료는 옛 거래(칸은 2023년까지 · 통째 건물은 전부)의 번지를 `4**` 처럼 가린다. 내려받기 파일
(`scripts/collectors/fetch_rtms_csv.py`)에는 「도로명」 칸이 있어, 아래 넷이 모두 맞는 땅을 대장에서 찾는다.
  ① 동 이름  ② 도로명  ③ 넓이(통째 = 표제부 연면적 · 칸 = 전유부 전용면적 · 소수 둘째 자리까지 같음)
  ④ 가린 번지의 첫 숫자와 자릿수(`4**` = 4 로 시작하는 세 자리 · `*` = 한 자리)
⛔ **맞는 땅이 하나일 때만** 붙인다. 둘이면 버린다 — 고르지 않는다. 도로명이 비었거나 표제부가 없어 **못 가르는 땅**이
   ①③④ 에 함께 걸려도 버린다(그 땅의 거래일 수 있다).
⛔ 통째 거래는 **땅 넓이**도 본다 — 거래의 대지면적이 대장의 대지면적과도, 토지특성의 넓이와도 10% 넘게 다르면 버린다.
   어느 쪽이든 넓이를 모르면 그대로 싣는다. 토지특성 = 브이월드 공식 일괄 파일(AL_D195 zip)만.
⛔ 지은 해와 층은 **읽지도 쓰지도 않는다**. 정부 파일에서는 USED_COLUMNS 만 꺼낸다(시험이 지킨다).
⛔ 값을 어림하거나 채우지 않는다 — 나가는 금액·넓이·날짜는 정부 파일에 적힌 그대로다(금액만 만원 → 원).
지분 거래와 해제된 거래는 뺀다(지분은 건물 값이 아니고, 해제는 없던 일이다).

내보내는 것
-----------
  통째(whole) = 모든 해 · 칸(unit) = **202312 까지만**. 2024년부터의 칸 거래는 번지가 공개돼 기존 실거래 표에 이미 있다 —
  여기서 또 내보내면 두 번 센다.

채점 — 이 방법이 맞는지 스스로 잰다
------------------------------------
2024년 뒤 칸 거래는 진짜 번지가 공개돼 있다. 그 번지를 **가린 것처럼** 첫 숫자와 자릿수만 써서 같은 규칙으로 맞춰 보고,
찾은 땅의 번지가 진짜와 같은지 센다. 맞은 비율이 99.5% 아래거나 채점한 거래가 1만 건 아래면 파일을 만들지 않고 exit 1.

결과 (git 에 안 넣는다 — `.gitignore` 의 `data/derived/`)
---------------------------------------------------------
  data/derived/found_tx/<YYYYMMDD>.csv — found_id,pnu,kind,contract_ym,contract_day,area_m2,land_area_m2,price_won
  data/derived/found_tx/<YYYYMMDD>.meta.json — 줄 수 · sha256 · last_ym · 쓴 파일 · 채점
  found_id 는 정렬(땅 → 통째/칸 → 최근 것부터) 뒤 1부터 매긴 번호다 — 똑같은 줄이 둘인 거래(같은 날 같은 넓이 두 칸)를 가른다.

쓰는 법 (프로젝트 루트에서 · DB 는 열지 않는다)
------------------------------------------------
    python scripts/build_found_tx.py            # 대장은 data/raw/ 의 가장 새 bldrgst_bulk_converted_<판> ·
                                                # 땅 넓이는 data/raw/vworld_bulk/ 의 가장 새 <판>
    → python scripts/collectors/load_found_tx.py --dry-run → 실적재 → post_load.py · --check
"""

import argparse
import collections
import csv
import datetime
import hashlib
import io
import json
import os
import re
import sys
import time
import zipfile
import zlib
from multiprocessing import Pool

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if os.path.join(SCRIPTS_DIR, "collectors") not in sys.path:
    sys.path.insert(0, os.path.join(SCRIPTS_DIR, "collectors"))

from fetch_rtms_csv import FetchError, read_rows  # noqa: E402  (정부 파일 꼴은 받는 쪽이 주인이다)

PROJECT_ROOT = os.path.dirname(SCRIPTS_DIR)
RAW_DIR = os.path.join(PROJECT_ROOT, "data", "raw")
DEFAULT_CSV_DIR = os.path.join(RAW_DIR, "rtms_csv")
LAND_ROOT = os.path.join(RAW_DIR, "vworld_bulk")
DEFAULT_OUT_DIR = os.path.join(PROJECT_ROOT, "data", "derived", "found_tx")

RE_LEDGER_DIR = re.compile(r"^bldrgst_bulk_converted_(\d{6})$")
RE_GOV_FILE = re.compile(r"^(seoul|daejeon)(\d{4})\.csv$")      # 옆에 남긴 옛 판(_YYYYMMDD)은 안 읽는다
SIDO_CODES = {"seoul": "11", "daejeon": "30"}
FIRST_YEAR = 2006
LEDGER_FILES = ("title.jsonl", "expos_area.jsonl")

# 정부 파일에서 꺼내는 칸 — 이 밖의 칸은 어디서도 보지 않는다.
USED_COLUMNS = ("시군구", "유형", "지번", "도로명", "전용/연면적(㎡)", "대지면적(㎡)", "거래금액(만원)",
                "계약년월", "계약일", "지분구분", "해제사유발생일")
OUT_COLUMNS = ("found_id", "pnu", "kind", "contract_ym", "contract_day", "area_m2", "land_area_m2", "price_won")
KINDS = {"일반": "whole", "집합": "unit"}
UNIT_LAST_YM = "202312"                   # 칸은 이 달까지만 — 그 뒤는 번지가 공개돼 실거래 표에 있다

MIN_ACCURACY = 0.995
MIN_SCORED = 10_000
MAX_LAND_GAP = 0.10                       # 통째 거래의 땅 넓이가 이보다 더 다르면 버린다
MAX_LAND_UNKNOWN = 0.01                   # 시도마다 · 땅 넓이를 견줄 수 없는 통째가 이보다 많으면 토지특성 자료가 빈 것이다
SAME_LAND_M2 = 0.1                        # 이 안이면 「같은 넓이」로 센다(반올림 차이)
WORKERS = 6

# 「서울특별시 종로구 창의문로 170」 → 창의문로 · 「… 을지로 지하 12」 → 을지로
RE_ROAD = re.compile(r"(\S+(?:로|길))\s+(?:지하\s*)?\d")
RE_EXPOS_OWN = '"exposPubuseGbCd": "1"'   # 전유(1)만 — 공용(2)은 사고파는 넓이가 아니다
RE_EXPOS_AREA = re.compile(r'"area": "([\d.]+)"')
RE_EXPOS_PLACE = re.compile(r'"platPlc": "([^"]*)", "newPlatPlc": "([^"]*)"')
RE_PNU = re.compile(r"^\d{19}$")
RE_JSONL_PNU = re.compile(r'^\{"pnu": "(\d{19})"')

Deal = collections.namedtuple("Deal", "kind ym day dong jibun road area land price")
# near = 종류마다 (동, 도로명, 넓이) → 땅들 · vague = 종류마다 못 가르는 땅들((동, 넓이) 또는 (동, 넓이, 도로명)) ·
# plot = 땅 → 표제부에 적힌 대지면적들
Ledger = collections.namedtuple("Ledger", "near vague plot")

# 안 싣는 까닭(meta 의 left_out). 셈의 열쇠 = 종류 + 이 이름.
REASONS = {"none": "맞는 땅이 없음", "many": "맞는 땅이 여럿", "unsure": "못 가르는 땅이 걸림",
           "land": "땅 넓이가 10% 넘게 다름"}


class BuildError(ValueError):
    """결과표를 만들 수 없다 — 파일을 쓰지 않는다."""


# ── 낱말 읽기 ────────────────────────────────────────────────────────────────


def area_key(text):
    """넓이 글 → 소수 둘째 자리 수. 못 읽거나 0 이면 None(맞대지 않는다)."""
    try:
        v = round(float(str(text).replace(",", "")), 2)
    except ValueError:
        return None
    return v if v > 0 else None


def dong_of(address):
    """「서울특별시 종로구 청운동 1번지」 → 청운동. 못 읽으면 빈 글."""
    place = (address or "").split()
    return place[2] if len(place) > 2 else ""


def road_of(address):
    """도로명 주소 → {도로명}. 비었으면 빈 집합."""
    m = RE_ROAD.search(address or "")
    return {m.group(1)} if m else set()


def shape_of_number(number):
    """번지의 본번 → (첫 숫자, 자릿수). 한 자리 번지는 정부 파일이 통째로 가리므로(`*`) 첫 숫자를 안 본다."""
    b = str(int(number))
    return (b[0], len(b)) if len(b) > 1 else ("*", 1)


def shape_of_masked(jibun):
    """가린 번지 `4**` → ('4', 3) · `*` → ('*', 1). 산 번지(`산4*`)는 첫 글자가 숫자가 아니라 어느 땅과도 안 맞는다."""
    return (jibun[0], len(jibun)) if len(jibun) > 1 else ("*", 1)


def read_deal(row):
    """정부 파일 한 줄 → Deal. 지분·해제면 None."""
    x = {c: row[c].strip() for c in USED_COLUMNS}
    if x["지분구분"] not in ("", "-") or x["해제사유발생일"] not in ("", "-"):
        return None
    if x["유형"] not in KINDS:
        raise BuildError("모르는 유형입니다: {!r}".format(x["유형"]))
    return Deal(kind=KINDS[x["유형"]], ym=x["계약년월"], day=x["계약일"], dong=x["시군구"].split()[2],
                jibun=x["지번"], road=x["도로명"], area=x["전용/연면적(㎡)"], land=x["대지면적(㎡)"],
                price=x["거래금액(만원)"])


# ── 대장 ─────────────────────────────────────────────────────────────────────


def read_ledger(gu_dir):
    """구 하나의 대장 → Ledger. 줄마다 **그 줄의 도로명**에 건다(길 둘에 걸친 땅은 줄마다 도로명이 다르다).

    ⛔ 줄의 도로명은 다르고(또는 비었고) 그 땅의 다른 표제부에만 거래의 도로명이 있으면 붙이지 않는다 — 그렇게 붙여 재면
    통째는 68건 중 49건이 땅 넓이부터 달랐고, 칸은 173건 중 171건(98.8%)만 맞아 기준 99.5% 에 못 미쳤다(2027-01-01).
    못 가르는 땅(vague) = 위의 땅 · 도로명을 모르는 땅 · 표제부가 없는 땅. 거래를 붙이지는 않고, 그 땅일 수도 있는 거래를
    막는다.
    """
    whole, unit = collections.defaultdict(set), collections.defaultdict(set)
    vague_whole, vague_unit = collections.defaultdict(set), collections.defaultdict(set)
    dong, roads, plot = {}, collections.defaultdict(set), collections.defaultdict(set)
    titles = []
    with io.open(os.path.join(gu_dir, "title.jsonl"), encoding="utf-8") as f:
        for line in f:
            o = json.loads(line)
            pnu, item = o["pnu"], o["item"]
            if not RE_PNU.match(pnu):
                raise BuildError("땅 번호가 19자리가 아닙니다: {!r} ({})".format(pnu, gu_dir))
            dong[pnu] = dong_of(item.get("platPlc"))
            roads[pnu] |= road_of(item.get("newPlatPlc"))
            titles.append((pnu, road_of(item.get("newPlatPlc")), area_key(item["totArea"])))
            land = area_key(item.get("platArea"))
            if land is not None:
                plot[pnu].add(land)
    for pnu, own, area in titles:
        if area is None:
            continue
        for r in roads[pnu]:
            if r in own:
                whole[dong[pnu], r, area].add(pnu)
            else:
                vague_whole[dong[pnu], area, r].add(pnu)
        if not roads[pnu]:
            vague_whole[dong[pnu], area].add(pnu)
    with io.open(os.path.join(gu_dir, "expos_area.jsonl"), encoding="utf-8") as f:
        for line in f:                    # 구 하나에 수백만 줄이라 json 으로 풀지 않고 글자로 집는다
            if RE_EXPOS_OWN not in line:
                continue
            p, place, a = RE_JSONL_PNU.match(line), RE_EXPOS_PLACE.search(line), RE_EXPOS_AREA.search(line)
            if not p or not place:
                raise BuildError("전유부 줄 꼴이 다릅니다: {!r}".format(line[:80]))
            pnu, area = p.group(1), area_key(a.group(1)) if a else None
            if area is None:
                continue
            own = road_of(place.group(2))
            if pnu not in dong:           # 표제부 없이 전유부만 있는 땅
                d = dong_of(place.group(1))
                if own:
                    vague_unit[d, area, min(own)].add(pnu)
                else:
                    vague_unit[d, area].add(pnu)
                continue
            for r in own:
                unit[dong[pnu], r, area].add(pnu)
            for r in roads[pnu] - own:
                vague_unit[dong[pnu], area, r].add(pnu)
            if not own and not roads[pnu]:
                vague_unit[dong[pnu], area].add(pnu)
    return Ledger({"whole": whole, "unit": unit}, {"whole": vague_whole, "unit": vague_unit}, plot)


# ── 맞추기 ───────────────────────────────────────────────────────────────────


def find_land(deal, ledger):
    """→ (맞는 땅 번호의 집합, 도로명을 몰라 못 가르는 다른 땅의 집합).

    번지가 공개된 거래도 **가린 것처럼** 첫 숫자와 자릿수만 쓴다.
    """
    jibun = deal.jibun
    if "*" in jibun:
        want = shape_of_masked(jibun)
    else:
        main = jibun.split("-")[0]
        if not main.isdigit():
            return set(), set()
        want = shape_of_number(main)
    area = area_key(deal.area)

    def same_shape(lands):
        return {p for p in lands if shape_of_number(p[11:15]) == want}
    found = same_shape(ledger.near[deal.kind].get((deal.dong, deal.road, area), ()))
    vague = ledger.vague[deal.kind]
    unsure = same_shape(vague.get((deal.dong, area), set()) | vague.get((deal.dong, area, deal.road), set()))
    return found, unsure - found


def land_gap(deal, pnu, plot, official):
    """통째 거래의 대지면적이 그 땅의 넓이와 얼마나 다른가(거래 쪽의 몇 배) → 수. 어느 한쪽을 모르면 None.

    그 땅의 넓이 = 대장 표제부들의 대지면적과 토지특성 넓이 가운데 가장 가까운 것.
    """
    deal_land, known = area_key(deal.land), set(plot.get(pnu, ()))
    if pnu in official:
        known.add(official[pnu])
    if deal_land is None or not known:
        return None
    return min(abs(k - deal_land) for k in known) / deal_land


def true_lot(jibun):
    """공개된 번지 「123-4」 → 「01230004」(대장의 본번+부번 꼴)."""
    main, _, sub = jibun.partition("-")
    return main.zfill(4) + (sub or "0").zfill(4)


def is_exported(deal):
    """내보내는 거래인가 — 통째는 모든 해, 칸은 202312 까지."""
    return deal.kind == "whole" or deal.ym <= UNIT_LAST_YM


def out_row(pnu, deal):
    """→ (pnu, kind, ym, day, area, land, price) — 값은 정부 파일에 적힌 그대로(쉼표만 걷고 만원 → 원)."""
    return (pnu, deal.kind, deal.ym, int(deal.day) if deal.day else None, deal.area.replace(",", ""),
            deal.land.replace(",", "") if deal.kind == "whole" else "", int(deal.price.replace(",", "")) * 10_000)


def match_gu(job):
    """구 하나 — (대장 폴더, 거래 목록, 땅 → 토지특성 넓이) → (나가는 줄, 셈)."""
    gu_dir, deals, official = job
    ledger = read_ledger(gu_dir)
    rows, count = [], collections.Counter()
    for d in deals:
        found, unsure = find_land(d, ledger)
        if len(found) != 1 or unsure:
            count[d.kind + ("_many" if len(found) > 1 else "_unsure" if unsure else "_none")] += 1
            continue
        pnu = next(iter(found))
        if d.kind == "whole":
            gap = land_gap(d, pnu, ledger.plot, official)
            count["land_seen_" + pnu[:2]] += 1
            count["land_unknown_" + pnu[:2]] += gap is None
            if gap is not None and gap > MAX_LAND_GAP:
                count["whole_land"] += 1
                continue
            count["land_unknown" if gap is None else
                  "land_same" if gap * area_key(d.land) <= SAME_LAND_M2 + 1e-6 else "land_near"] += 1
        count[d.kind + "_one"] += 1
        if is_exported(d):
            rows.append(out_row(pnu, d))
        if d.kind == "unit" and "*" not in d.jibun:
            count["scored"] += 1
            count["right"] += pnu[11:] == true_lot(d.jibun)
    return rows, count


def sort_key(r):
    """땅 → 통째 먼저 → 최근 것부터(날 모름은 끝) → 나머지 칸(돌릴 때마다 같은 번호가 나오게)."""
    pnu, kind, ym, day, area, land, price = r
    return pnu, kind != "whole", -int(ym), day is None, -(day or 0), float(area), float(land or 0), price


# ── 입력 고르기 ──────────────────────────────────────────────────────────────


def newest_ledger(raw_dir=RAW_DIR):
    """data/raw 의 가장 새 대장 변환본 폴더. 없으면 None."""
    names = [n for n in os.listdir(raw_dir) if RE_LEDGER_DIR.match(n)] if os.path.isdir(raw_dir) else []
    return os.path.join(raw_dir, max(names)) if names else None


def newest_land_dir(root=None):
    """data/raw/vworld_bulk 의 가장 새 <판> 폴더. 없으면 None."""
    root = root or LAND_ROOT
    names = [n for n in os.listdir(root) if re.match(r"^\d{6}$", n)] if os.path.isdir(root) else []
    return os.path.join(root, max(names)) if names else None


def read_land_areas(land_dir):
    """토지특성 공식 일괄 파일(시도마다 AL_D195_<시도>_<기준일>.zip) → ({구 번호 5자리: {땅: 넓이}}, 쓴 파일 기록)."""
    out, used = collections.defaultdict(dict), []
    for sido in SIDO_CODES.values():
        zips = [n for n in sorted(os.listdir(land_dir)) if re.match(r"^AL_D195_{}_\d{{8}}\.zip$".format(sido), n)]
        if len(zips) != 1:
            raise BuildError("토지특성 파일(AL_D195_{}_*.zip)이 하나가 아닙니다: {} ({})".format(sido, zips, land_dir))
        try:
            with zipfile.ZipFile(os.path.join(land_dir, zips[0])) as z:
                inner = [n for n in z.namelist() if n.lower().endswith(".csv")]
                if len(inner) != 1:
                    raise BuildError("{} 안의 csv 가 하나가 아닙니다: {}".format(zips[0], inner))
                with z.open(inner[0]) as f:
                    reader = csv.reader(io.TextIOWrapper(f, encoding="cp949", newline=""))
                    head = next(reader, [])
                    if "고유번호" not in head or "토지면적" not in head:
                        raise BuildError("{} 에 쓰는 칸이 없습니다: 고유번호·토지면적".format(zips[0]))
                    i, j, n = head.index("고유번호"), head.index("토지면적"), 0
                    for row in reader:
                        n += 1
                        area = area_key(row[j])
                        if area is not None:
                            out[row[i][:5]][row[i]] = area
        except (zipfile.BadZipFile, zlib.error, EOFError, UnicodeDecodeError, csv.Error, IndexError) as e:
            raise BuildError("{} 을 끝까지 읽지 못했습니다(받다 끊긴 파일일 수 있습니다): {}".format(zips[0], e)) from e
        used.append({"name": zips[0], "rows": n})
    return out, used


def gov_files(csv_dir):
    """→ [(시도, 해, 경로)]. 두 시도가 같은 해들을 빠짐없이 갖고 있지 않으면 BuildError."""
    found = {}
    for name in sorted(os.listdir(csv_dir)) if os.path.isdir(csv_dir) else []:
        m = RE_GOV_FILE.match(name)
        if m:
            found[m.group(1), int(m.group(2))] = os.path.join(csv_dir, name)
    if not found:
        raise BuildError("정부 내려받기 파일이 없습니다: {}".format(csv_dir))
    last = max(y for _s, y in found)
    gaps = ["{}{}".format(s, y) for s in SIDO_CODES for y in range(FIRST_YEAR, last + 1) if (s, y) not in found]
    if gaps:
        raise BuildError("빠진 해가 있습니다: {} — fetch_rtms_csv.py 로 먼저 받으세요".format(", ".join(gaps)))
    return [(s, y, p) for (s, y), p in sorted(found.items())]


def gu_dirs(ledger_dir):
    """→ {「서울특별시 종로구」: 구 폴더}. 이름은 대장의 첫 줄 주소에서 읽는다."""
    out = {}
    for code in sorted(os.listdir(ledger_dir)):
        d = os.path.join(ledger_dir, code)
        if code[:2] not in SIDO_CODES.values() or not os.path.isdir(d):
            continue
        for name in LEDGER_FILES:
            if not os.path.isfile(os.path.join(d, name)):
                raise BuildError("대장 파일이 없습니다: {}".format(os.path.join(d, name)))
        with io.open(os.path.join(d, LEDGER_FILES[0]), encoding="utf-8") as f:
            place = json.loads(f.readline())["item"]["platPlc"].split()
        out[" ".join(place[:2])] = d
    return out


def read_deals(files, log=print):
    """→ ({「시도 구」: [Deal]}, 파일마다 쓴 것 기록, 셈, {시도: 가장 늦은 달})."""
    by_gu, used, count, last = collections.defaultdict(list), [], collections.Counter(), {}
    for sido, _year, path in files:
        with open(path, "rb") as f:
            raw = f.read()
        try:
            _names, rows = read_rows(raw)
        except FetchError as e:
            raise BuildError("{}: {}".format(os.path.basename(path), e)) from e
        n = 0
        for row in rows:
            n += 1
            last[sido] = max(last.get(sido, ""), row["계약년월"])
            deal = read_deal(row)
            if deal is None:
                count["dropped"] += 1
                continue
            by_gu[" ".join(row["시군구"].split()[:2])].append(deal)
        used.append({"name": os.path.basename(path), "rows": n, "sha256": hashlib.sha256(raw).hexdigest()})
        count["gov_rows"] += n
    log("정부 파일 {}개 · {:,}줄(지분·해제 {:,}줄 뺌)".format(len(files), count["gov_rows"], count["dropped"]))
    return by_gu, used, count, last


# ── 굽기 ─────────────────────────────────────────────────────────────────────


def write_result(rows, path):
    """정렬된 줄에 번호를 매겨 csv 로 → sha256."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(OUT_COLUMNS)
        for i, r in enumerate(rows, 1):
            w.writerow((i,) + tuple("" if v is None else v for v in r))
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def build(csv_dir, ledger_dir, land_dir, out_path, today, workers=WORKERS, min_scored=MIN_SCORED, log=print):
    """→ meta dict. 채점이 기준에 못 미치면 BuildError(파일 0)."""
    by_gu, used, count, last = read_deals(gov_files(csv_dir), log)
    dirs = gu_dirs(ledger_dir)
    unknown = sorted(set(by_gu) - set(dirs))
    if unknown:
        raise BuildError("대장에 없는 구의 거래가 있습니다: {}".format(", ".join(unknown)))
    official, land_files = read_land_areas(land_dir)
    # 거래가 많은 구부터 나눠 준다(끝에 큰 구 하나만 남아 기다리지 않게).
    jobs = sorted(((dirs[g], d, official.get(os.path.basename(dirs[g]), {})) for g, d in by_gu.items()),
                  key=lambda j: -len(j[1]))
    rows = []
    if workers > 1:
        with Pool(workers) as pool:
            for got, c in pool.imap_unordered(match_gu, jobs):
                rows += got
                count.update(c)
    else:
        for job in jobs:
            got, c = match_gu(job)
            rows += got
            count.update(c)

    left_out = {k: {why: count[k + "_" + key] for key, why in REASONS.items() if k == "whole" or key != "land"}
                for k in ("whole", "unit")}
    for kind, label in (("whole", "통째"), ("unit", "칸")):
        log("{} — 땅 하나에 붙음 {:,} · {}".format(label, count[kind + "_one"], " · ".join(
            "{} {:,}".format(why, n) for why, n in left_out[kind].items())))
    log("통째의 땅 넓이 — 같음 {:,} · 10% 안 {:,} · 견줄 수 없음 {:,}".format(
        count["land_same"], count["land_near"], count["land_unknown"]))

    for sido in SIDO_CODES.values():
        seen, blind = count["land_seen_" + sido], count["land_unknown_" + sido]
        if blind > seen * MAX_LAND_UNKNOWN:
            raise BuildError("시도 {} 의 통째 거래 {:,}건 가운데 {:,}건({:.1f}%)은 땅 넓이를 견줄 수 없습니다(한도 {:.0f}%) — "
                             "토지특성 파일이 비었거나 반만 온 것일 수 있습니다: {}".format(
                                 sido, seen, blind, 100 * blind / seen, 100 * MAX_LAND_UNKNOWN, land_dir))

    scored, right = count["scored"], count["right"]
    accuracy = right / scored if scored else 0.0
    log("채점 — 진짜 번지가 공개된 거래 {:,}건 가운데 맞음 {:,} · 틀림 {:,} ({:.2f}%)".format(
        scored, right, scored - right, 100 * accuracy))
    if scored < min_scored or accuracy < MIN_ACCURACY:
        raise BuildError("채점이 기준에 못 미칩니다(표본 {:,} ≥ {:,} · 맞음 {:.2f}% ≥ {:.1f}%) — 파일을 만들지 않습니다".format(
            scored, min_scored, 100 * accuracy, 100 * MIN_ACCURACY))

    rows.sort(key=sort_key)
    sha = write_result(rows, out_path)
    kinds = collections.Counter(r[1] for r in rows)
    meta = {
        "built_on": today.isoformat(), "rows": len(rows), "whole": kinds["whole"], "unit": kinds["unit"],
        "lands": len({r[0] for r in rows}), "sha256": sha,
        # 두 시도 가운데 덜 온 쪽 — 「이 달까지 봤다」가 두 곳 모두에서 참이게.
        "last_ym": min(last.values()), "unit_last_ym": UNIT_LAST_YM,
        "ledger": os.path.basename(os.path.normpath(ledger_dir)), "gov_files": used,
        "land_files": land_files, "left_out": left_out,
        "land_check": {k: count["land_" + k] for k in ("same", "near", "unknown")},
        "score": {"scored": scored, "right": right, "wrong": scored - right, "accuracy": round(accuracy, 6)},
        "counts": dict(sorted(count.items())),
    }
    with io.open(meta_path_for(out_path), "w", encoding="utf-8", newline="\n") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return meta


def meta_path_for(csv_path):
    return os.path.splitext(csv_path)[0] + ".meta.json"


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: S110
        pass
    p = argparse.ArgumentParser(description="번지가 가려진 옛 거래 되찾기 — 결과표 굽기(DB 0)", allow_abbrev=False)
    p.add_argument("--csv-dir", default=DEFAULT_CSV_DIR, help="정부 내려받기 파일 폴더")
    p.add_argument("--ledger", default=None, help="대장 변환본 폴더(기본 = data/raw 의 가장 새 bldrgst_bulk_converted_*)")
    p.add_argument("--land-dir", default=None, help="토지특성 zip 폴더(기본 = data/raw/vworld_bulk 의 가장 새 판)")
    p.add_argument("--out", default=None, help="기본 data/derived/found_tx/<오늘 YYYYMMDD>.csv")
    a = p.parse_args(argv)
    today = datetime.date.today()
    ledger = a.ledger or newest_ledger()
    land = a.land_dir or newest_land_dir()
    out = a.out or os.path.join(DEFAULT_OUT_DIR, today.strftime("%Y%m%d") + ".csv")
    started = time.monotonic()
    try:
        if not ledger or not os.path.isdir(ledger):
            raise BuildError("대장 변환본 폴더가 없습니다: {}".format(ledger))
        if not land or not os.path.isdir(land):
            raise BuildError("토지특성 폴더가 없습니다: {}".format(land))
        print("대장 {} · 땅 넓이 {} · 정부 파일 {}".format(ledger, land, a.csv_dir), flush=True)
        meta = build(a.csv_dir, ledger, land, out, today)
    except (BuildError, OSError) as e:
        print("실패 — 결과표를 만들지 않았습니다: {}".format(e), file=sys.stderr)
        return 1
    print("결과 {} — {:,}줄(통째 {:,} · 칸 {:,}) · 땅 {:,}곳 · {} 까지 · {:.0f}초".format(
        out, meta["rows"], meta["whole"], meta["unit"], meta["lands"], meta["last_ym"], time.monotonic() - started))
    print("다음: python scripts/collectors/load_found_tx.py --dry-run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
