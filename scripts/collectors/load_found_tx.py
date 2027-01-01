# -*- coding: utf-8 -*-
"""되찾은 옛 거래 결과표(로컬 빌드 csv) → DB tx_found 통째 교체 (한 트랜잭션).

무엇을 넣나
-----------
`scripts/build_found_tx.py` 가 구운 `data/derived/found_tx/<YYYYMMDD>.csv`(+ 같은 이름 `.meta.json`)를 그대로 넣고,
표지 tx_found_release 한 줄(last_ym · 빌드 날 · 줄 수)을 같은 트랜잭션에서 적는다.
⛔ **tx_found_hidden(내려 달라는 요청이 온 땅)은 읽지도 비우지도 않는다** — 비우면 내린 땅이 다시 나온다.
   가린 땅의 거래도 표에는 들어간다. 빼는 일은 함수 get_parcel_found_txs 가 한다.

관문 (하나라도 걸리면 DB 는 손도 안 댄다 · exit 1)
--------------------------------------------------
  ⒜ csv · meta 둘 다 있고 meta 의 채점이 빌드 기준(1만 건 · 99.5%) 이상 · last_ym · built_on 꼴
  ⒝ 머리줄 = 여덟 칸 글자 그대로
  ⒞ found_id = 1, 2, 3 … (빠짐·겹침 없음)
  ⒟ pnu 19자리 숫자 + 앞 두 자리 11·30
  ⒠ 달 YYYYMM(01~12) · 200601 부터 빌드한 달까지 · 날 1~31 또는 빈 칸
  ⒡ kind = whole·unit · unit 은 202312 까지만(그 뒤는 실거래 표에 있어 두 번 세게 된다)
  ⒢ 넓이·금액 > 0 · 땅 넓이는 unit 이면 빈 칸, whole 이면 빈 칸 또는 > 0
  ⒣ meta 줄 수·통째/칸 수 = csv · meta sha256 = csv 지문
  ⒤ (DB 안) 통째나 칸 **어느 한쪽이라도** 지금 창고보다 10% 넘게 줄면 raise → 통째 롤백(첫 적재는 건너뜀)

잠금
----
  ⛔ TRUNCATE 를 쓰지 않는다 — ACCESS EXCLUSIVE 라 적재 중에 부른 손님이 기다리고, 그 앞에 사진(snapshot)을 떠 둔 손님은
  빈 목록을 받는다(PostgreSQL 문서 13.3·13.6). DELETE 는 읽는 쪽을 막지 않아 적재가 끝날 때까지 옛 답이 나간다.
  지운 줄이 남긴 빈자리는 뒤이어 돌리는 post_load.py 의 vacuum 이 되돌려 쓴다.
  두 적재가 겹치면 뒤의 것은 5초만 기다리고(lock_timeout) 통째 되돌아간다.

쓰는 법 (프로젝트 루트에서)
---------------------------
    python scripts/collectors/load_found_tx.py --dry-run     # 관문 ⒜~⒣ + 요약 (DB·파일 쓰기 0)
    python scripts/collectors/load_found_tx.py               # 실적재 (관문 ⒤ 는 DB 안에서)
    → python scripts/post_load.py   그리고   python scripts/post_load.py --check
  `--csv` 를 안 주면 data/derived/found_tx/ 에서 이름(YYYYMMDD)이 가장 늦은 csv 를 쓴다.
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

SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from build_found_tx import (  # noqa: E402  (결과표의 꼴과 기준은 굽는 쪽이 주인이다)
    DEFAULT_OUT_DIR, FIRST_YEAR, MIN_ACCURACY, MIN_SCORED, OUT_COLUMNS, SIDO_CODES, UNIT_LAST_YM, meta_path_for)

RE_CSV_NAME = re.compile(r"^\d{8}\.csv$")
RE_YM = re.compile(r"^\d{4}(0[1-9]|1[0-2])$")
RE_PNU = re.compile(r"^\d{19}$")
RE_INT = re.compile(r"^\d+$")
RE_NUM = re.compile(r"^\d+(\.\d{1,2})?$")
MAX_SHRINK = 0.10
EXAMPLES = 3


class GateError(ValueError):
    """관문에 걸림 — DB 에 아무것도 안 쓴다."""


def default_csv(csv_dir=DEFAULT_OUT_DIR):
    """이름(YYYYMMDD.csv)이 가장 늦은 결과표. 없으면 None."""
    names = [n for n in os.listdir(csv_dir) if RE_CSV_NAME.match(n)] if os.path.isdir(csv_dir) else []
    return os.path.join(csv_dir, max(names)) if names else None


def read_meta(csv_path):
    """⒜ → meta dict."""
    if not csv_path or not os.path.isfile(csv_path):
        raise GateError("⒜ 결과표 csv 가 없습니다: {}".format(csv_path))
    mpath = meta_path_for(csv_path)
    if not os.path.isfile(mpath):
        raise GateError("⒜ 짝 meta 가 없습니다: {}".format(mpath))
    with io.open(mpath, encoding="utf-8") as f:
        meta = json.load(f)
    missing = [k for k in ("rows", "whole", "unit", "sha256", "built_on", "last_ym", "score") if k not in meta]
    if missing:
        raise GateError("⒜ meta 에 칸이 없습니다: {}".format(", ".join(missing)))
    bad = []
    score = meta["score"]
    if score["scored"] < MIN_SCORED or score["right"] < score["scored"] * MIN_ACCURACY:
        bad.append("채점이 기준에 못 미칩니다: {}".format(score))
    if not RE_YM.match(str(meta["last_ym"])):
        bad.append("last_ym = {!r}".format(meta["last_ym"]))
    try:
        datetime.date.fromisoformat(meta["built_on"])
    except (TypeError, ValueError):
        bad.append("built_on = {!r} (YYYY-MM-DD)".format(meta["built_on"]))
    if bad:
        raise GateError("⒜ meta 가 기대와 다릅니다 — " + " · ".join(bad))
    return meta


def row_problems(r, line_no, built_ym):
    """한 줄 → [(관문 글자, 문장)] (비면 통과). r = csv 칸 여덟."""
    found_id, pnu, kind, ym, day, area, land, price = r
    out = []
    if found_id != str(line_no):
        out.append(("⒞", "found_id {!r} (기대 {})".format(found_id, line_no)))
    if not RE_PNU.match(pnu) or pnu[:2] not in SIDO_CODES.values():
        out.append(("⒟", "pnu {!r}".format(pnu)))
    if not RE_YM.match(ym) or not "{}01".format(FIRST_YEAR) <= ym <= built_ym:
        out.append(("⒠", "달 {!r} ({}01~{})".format(ym, FIRST_YEAR, built_ym)))
    if day and not (RE_INT.match(day) and 1 <= int(day) <= 31):
        out.append(("⒠", "날 {!r}".format(day)))
    if kind not in ("whole", "unit"):
        out.append(("⒡", "kind {!r}".format(kind)))
    elif kind == "unit" and ym > UNIT_LAST_YM:
        out.append(("⒡", "칸 거래가 {} — {} 까지만".format(ym, UNIT_LAST_YM)))
    if not (RE_NUM.match(area) and float(area) > 0):
        out.append(("⒢", "넓이 {!r}".format(area)))
    if not (RE_INT.match(price) and int(price) > 0):
        out.append(("⒢", "금액 {!r}".format(price)))
    if land and (kind == "unit" or not (RE_NUM.match(land) and float(land) > 0)):
        out.append(("⒢", "땅 넓이 {!r} ({})".format(land, kind)))
    return out


def check_csv(csv_path, meta):
    """⒝~⒣ → (문제 문장 목록, 셈)."""
    problems, stats, lands = {}, collections.Counter(), set()
    built_ym = meta["built_on"][:7].replace("-", "")
    with io.open(csv_path, encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        head = tuple(next(reader, ()))
        if head != OUT_COLUMNS:
            raise GateError("⒝ 머리줄이 다릅니다 — {} (기대 {})".format(list(head), list(OUT_COLUMNS)))
        for i, r in enumerate(reader, 1):
            stats["rows"] += 1
            if len(r) != len(OUT_COLUMNS):
                problems.setdefault("⒝", []).append("{}번째: 칸 수 {}".format(i, len(r)))
                continue
            for code, msg in row_problems(r, i, built_ym):
                problems.setdefault(code, []).append("{}번째: {}".format(i, msg))
            stats[r[2]] += 1
            lands.add(r[1])
    stats["lands"] = len(lands)
    for key in ("rows", "whole", "unit"):
        if meta[key] != stats[key]:
            problems.setdefault("⒣", []).append("meta {} {} ≠ csv {}".format(key, meta[key], stats[key]))
    if not stats["rows"]:
        problems.setdefault("⒣", []).append("줄이 0개입니다")
    with open(csv_path, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    if meta["sha256"] != digest:
        problems.setdefault("⒣", []).append("meta sha256 ≠ csv 지문 {}".format(digest))
    return ["{} {}건 — {}".format(c, len(m), " / ".join(m[:EXAMPLES])) for c, m in sorted(problems.items())], stats


def build_sql(csv_path, rows, meta):
    """적재 SQL — 한 트랜잭션. 빈 칸은 csv 형식에서 null 로 들어간다."""
    cols = ", ".join(OUT_COLUMNS)
    return """begin;
set local statement_timeout = '600s';
set local lock_timeout = '5s';

create temp table stage_found (like tx_found including defaults) on commit drop;

\\copy stage_found ({cols}) from '{path}' with (format csv, header true, encoding 'UTF8')

do $$
declare
  v_new bigint;
  r record;
begin
  select count(*) into v_new from stage_found;
  -- CSV 가 잘려도 \\copy 는 에러 없이 거기까지만 넣는다.
  if v_new <> {rows} then
    raise exception '올린 줄 수 % 가 결과표 줄 수 {rows} 와 다릅니다 — 통째로 되돌립니다', v_new;
  end if;
  -- ⒤ 지금 창고보다 크게 줄었으면 재료가 빠진 것이다(첫 적재는 돌 것이 없다). 통째는 칸의 1/6 이라 합으로는 안 보인다.
  for r in select kind, count(*) as n from tx_found group by kind loop
    select count(*) into v_new from stage_found s where s.kind = r.kind;
    if v_new < r.n * {keep} then
      raise exception '⒤ % 줄 수가 % → % 로 {shrink}%% 넘게 줄었습니다 — 통째로 되돌립니다', r.kind, r.n, v_new;
    end if;
  end loop;
end $$;

-- 통째 교체. ⛔ 가린 땅 표(tx_found_hidden)는 여기서 건드리지 않는다.
delete from tx_found;
insert into tx_found ({cols})
  select {cols} from stage_found;

insert into tx_found_release (id, last_ym, built_on, row_cnt, loaded_at)
values (1, '{last_ym}', date '{built_on}', {rows}, now())
on conflict (id) do update set last_ym = excluded.last_ym, built_on = excluded.built_on,
                               row_cnt = excluded.row_cnt, loaded_at = excluded.loaded_at;

select count(*) as found_rows, count(*) filter (where kind = 'whole') as whole_rows,
       count(distinct pnu) as lands, (select last_ym from tx_found_release) as release_last_ym
  from tx_found;

commit;
""".format(cols=cols, path=os.path.abspath(csv_path).replace("\\", "/").replace("'", "''"), rows=int(rows),
           keep=1 - MAX_SHRINK, shrink=int(MAX_SHRINK * 100), last_ym=meta["last_ym"], built_on=meta["built_on"])


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: S110
        pass
    p = argparse.ArgumentParser(description="되찾은 옛 거래 결과표 → tx_found 통째 교체", allow_abbrev=False)
    p.add_argument("--csv", default=None, help="결과표 csv(기본 = data/derived/found_tx/ 의 가장 늦은 것)")
    p.add_argument("--dry-run", action="store_true", help="관문 ⒜~⒣ + 요약만 — DB·파일 쓰기 0")
    a = p.parse_args(argv)

    csv_path = a.csv or default_csv()
    try:
        meta = read_meta(csv_path)
        problems, stats = check_csv(csv_path, meta)
    except (GateError, OSError, ValueError) as e:
        print("실패 — DB 에는 아무것도 쓰지 않았습니다: {}".format(e), file=sys.stderr)
        return 1
    print("되찾은 옛 거래 → tx_found {}".format("(dry-run)" if a.dry_run else ""))
    print("  결과표 {} · 빌드 {} · {} 까지 · 대장 {}".format(
        os.path.basename(csv_path), meta["built_on"], meta["last_ym"], meta.get("ledger")))
    print("  줄 {:,}(통째 {:,} · 칸 {:,}) · 땅 {:,}곳 · 채점 맞음 {:,} 틀림 {:,}".format(
        stats["rows"], stats["whole"], stats["unit"], stats["lands"], meta["score"]["right"],
        meta["score"]["scored"] - meta["score"]["right"]))
    if problems:
        print("관문에 걸렸습니다 — DB 에는 아무것도 쓰지 않았습니다:", file=sys.stderr)
        for m in problems:
            print("  " + m, file=sys.stderr)
        return 1
    print("  관문 통과 (⒜~⒣) — ⒤ 통째나 칸이 지금 창고보다 10% 넘게 줄었나는 실적재 때 DB 안에서 본다")
    if a.dry_run:
        print("--dry-run — DB·파일에 아무것도 쓰지 않았습니다.")
        return 0

    import dbx  # noqa: PLC0415  (dry-run 은 DB 설정 없이도 돌아야 한다)
    rc = dbx.run_sql(build_sql(csv_path, stats["rows"], meta))
    if rc != 0:
        print("적재 실패 (psql 종료코드 {}). 트랜잭션이라 아무것도 안 들어갔습니다.".format(rc), file=sys.stderr)
        return rc
    print("  적재 완료. 다음: python scripts/post_load.py   그리고   python scripts/post_load.py --check")
    return 0


if __name__ == "__main__":
    sys.exit(main())
