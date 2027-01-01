# -*- coding: utf-8 -*-
"""국토교통부 실거래가 공개시스템의 「상업업무용(매매)」 내려받기 파일을 시도 × 해 한 벌씩 받는다.

왜 API 말고 이 파일인가
-----------------------
API(`collect_transactions.py`)는 옛 거래의 번지를 가리고 **도로명을 주지 않는다**. 내려받기 파일에는 「도로명」 칸이
있어, 번지가 가려진 거래를 건축물대장과 맞댈 수 있다(`scripts/build_found_tx.py`).

무엇을 저장하나
---------------
  `data/raw/rtms_csv/<seoul|daejeon><해>.csv` — 받은 바이트 그대로(cp949). 로그인·열쇠 없음.
  ⛔ raw 는 덮어쓰지 않는다(절대 규칙 6): 이미 있는 파일은 `<이름>_<받은 날 YYYYMMDD>.csv` 로 옆에 남기고 새 판을 놓는다.
     받은 것이 옛 판과 한 글자도 다르지 않으면 아무것도 바꾸지 않는다.

저장하기 전에 보는 것 (하나라도 어긋나면 저장하지 않고 exit 1)
--------------------------------------------------------------
  · cp949 로 풀린다 · `"NO"` 머리줄이 있다 · 쓰는 칸(NEEDED)이 다 있다 · 줄 수가 0 이 아니다
  · 모든 줄이 부탁한 시도·해의 것이다
  · 옛 판보다 줄 수가 10% 넘게 줄지 않았다(받다 끊긴 파일이 멀쩡한 파일 자리를 차지하지 않게)

쓰는 법 (프로젝트 루트에서)
---------------------------
    python scripts/collectors/fetch_rtms_csv.py --year 2026 --dry-run    # 무엇을 받을지만 (바깥 호출 0)
    python scripts/collectors/fetch_rtms_csv.py --year 2026              # 두 시도 = 파일 2개(앞서 여는 쪽 1회 + 받기 2회)
    → python scripts/build_found_tx.py
  ⓘ 신고는 계약 뒤 30일까지 들어온다 — 1·2월에는 지난해 파일도 다시 받는다(`--year <지난해>` 한 번 더).
"""

import argparse
import csv
import datetime
import http.client
import http.cookiejar
import io
import os
import sys
import urllib.parse
import urllib.request

SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(SCRIPTS_DIR)
DEFAULT_OUT_DIR = os.path.join(PROJECT_ROOT, "data", "raw", "rtms_csv")

PAGE_URL = "https://rt.molit.go.kr/pt/xls/xls.do?mobileAt="
CSV_URL = "https://rt.molit.go.kr/pt/xls/ptXlsCSVDown.do"
PAGE_TIMEOUT = 40
CSV_TIMEOUT = 100

# 파일 이름 → (시도 코드, 시도 이름). 결과 줄의 「시군구」 첫 낱말이 이 이름이어야 한다.
SIDOS = {"seoul": ("11", "서울특별시"), "daejeon": ("30", "대전광역시")}
FIRST_YEAR = 2006                         # 상업업무용 실거래 공개가 시작된 해
MAX_SHRINK = 0.10

# 맞추기(build_found_tx.py)가 쓰는 칸. 하나라도 없으면 파일 꼴이 바뀐 것이다.
NEEDED = ("시군구", "유형", "지번", "도로명", "전용/연면적(㎡)", "대지면적(㎡)", "거래금액(만원)",
          "계약년월", "계약일", "지분구분", "해제사유발생일")
# 사이트의 조회 양식이 늘 함께 보내는 빈 칸들.
EMPTY_FIELDS = ("sidoNm", "sggNm", "emdNm", "loadNm", "areaNm", "hsmpNm", "mobileAt", "srhNewRonSecd", "srhSggCd",
                "srhEmdCd", "srhRoadNm", "srhLoadCd", "srhHsmpCd", "srhArea", "srhFromAmount", "srhToAmount",
                "srhLrArea")


class FetchError(ValueError):
    """받은 것을 믿을 수 없다 — 저장하지 않는다."""


def form_fields(sido, year):
    """조회 양식 — 상업업무용(F) · 매매(1) · 지번주소(1) · 그 시도 · 그해 1월 1일~12월 31일."""
    code, name = SIDOS[sido]
    form = {k: "" for k in EMPTY_FIELDS}
    form.update(srhThingNo="F", srhDelngSecd="1", srhAddrGbn="1", srhLfstsSecd="1",
                sidoNm=name, srhSidoCd=code,
                srhFromDt="{}-01-01".format(year), srhToDt="{}-12-31".format(year))
    return form


def open_session():
    """쿠키를 받는 세션 — 앞서 여는 쪽을 한 번 열어야 받기가 된다."""
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    opener.addheaders = [("User-Agent", "Mozilla/5.0"), ("Referer", PAGE_URL)]
    with opener.open(PAGE_URL, timeout=PAGE_TIMEOUT) as r:
        r.read()
    return opener


def download(opener, sido, year):
    """→ 받은 바이트 그대로. 길이 머리글이 왔는데 받은 길이와 다르면 FetchError."""
    data = urllib.parse.urlencode(form_fields(sido, year)).encode("ascii")
    with opener.open(CSV_URL, data, timeout=CSV_TIMEOUT) as r:
        raw, told = r.read(), r.headers.get("Content-Length")
    if told is not None and int(told) != len(raw):
        raise FetchError("받은 길이 {:,} 가 알려 준 길이 {} 와 다릅니다 — 중간에서 끊겼습니다".format(len(raw), told))
    return raw


def read_rows(raw):
    """받은 바이트 → (칸 이름 목록, 줄 dict 를 내는 이터레이터). 안내 글은 건너뛴다. 꼴이 다르면 FetchError."""
    try:
        text = raw.decode("cp949")
    except UnicodeDecodeError as e:
        raise FetchError("cp949 로 풀리지 않습니다({}) — 오류 화면이 왔을 수 있습니다".format(e)) from e
    at = text.find('"NO"')
    if at < 0:
        raise FetchError('머리줄("NO")이 없습니다 — 받은 글 앞부분: {!r}'.format(text[:120]))
    reader = csv.DictReader(io.StringIO(text[at:], newline=""))
    missing = [c for c in NEEDED if c not in (reader.fieldnames or [])]
    if missing:
        raise FetchError("쓰는 칸이 없습니다: {} — 파일 꼴이 바뀌었습니다".format(", ".join(missing)))
    return reader.fieldnames, reader


def check_download(raw, sido, year):
    """저장해도 되는 파일인가 → 줄 수. 아니면 FetchError."""
    _names, rows = read_rows(raw)
    sido_name, n = SIDOS[sido][1], 0
    for x in rows:
        n += 1
        if None in x or None in x.values():           # 칸이 머리줄보다 많거나 적다
            raise FetchError("{}번째 줄의 칸 수가 머리줄과 다릅니다 — 중간에서 끊겼습니다".format(n))
        if not x["시군구"].startswith(sido_name + " ") or x["계약년월"][:4] != str(year):
            raise FetchError("부탁한 것({} {}년)이 아닌 줄이 있습니다: {!r} {!r}".format(
                sido_name, year, x["시군구"], x["계약년월"]))
    if n == 0:
        raise FetchError("줄이 0개입니다")
    if not raw.endswith(b'"\n'):                      # 마지막 칸의 글자 중간에서 끊기면 칸 수로는 안 보인다
        raise FetchError("마지막 줄이 닫히지 않았습니다 — 중간에서 끊겼습니다: {!r}".format(raw[-20:]))
    return n


def kept_name(path):
    """옛 판을 남길 이름 — `<이름>_<그 파일을 받은 날>.csv`. 이미 있으면 _2, _3 …"""
    base, ext = os.path.splitext(path)
    day = datetime.date.fromtimestamp(os.path.getmtime(path)).strftime("%Y%m%d")
    out, n = "{}_{}{}".format(base, day, ext), 2
    while os.path.exists(out):
        out, n = "{}_{}_{}{}".format(base, day, n, ext), n + 1
    return out


def save(raw, rows, path, sido, year):
    """관문을 지난 바이트를 제자리에 놓는다 → 알릴 말. 옛 판보다 크게 줄었으면 FetchError."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    note = "새 파일"
    if os.path.exists(path):
        with open(path, "rb") as f:
            old = f.read()
        if old == raw:
            return "옛 판과 똑같음 — 그대로 둠"
        old_rows = check_download(old, sido, year)
        if rows < old_rows * (1 - MAX_SHRINK):
            raise FetchError("줄 수가 옛 판 {:,} → {:,} 로 {:.0f}% 넘게 줄었습니다 — 저장하지 않습니다".format(
                old_rows, rows, MAX_SHRINK * 100))
        note = "옛 판 {:,}줄".format(old_rows)
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(raw)
    if os.path.exists(path):
        kept = kept_name(path)
        os.rename(path, kept)
        note += " → {} 로 남김".format(os.path.basename(kept))
    os.rename(tmp, path)
    return note


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: S110
        pass
    p = argparse.ArgumentParser(description="실거래 내려받기 파일(상업업무용 매매) 받기", allow_abbrev=False)
    p.add_argument("--year", type=int, required=True, help="받을 해(한 해 = 시도마다 파일 하나)")
    p.add_argument("--sido", choices=sorted(SIDOS), default=None, help="한 시도만(기본 = 둘 다)")
    p.add_argument("--out-dir", default=DEFAULT_OUT_DIR)
    p.add_argument("--dry-run", action="store_true", help="무엇을 받을지만 찍는다(바깥 호출 0 · 파일 쓰기 0)")
    a = p.parse_args(argv)

    this_year = datetime.date.today().year
    if not FIRST_YEAR <= a.year <= this_year:
        print("--year 는 {}~{} 이어야 합니다: {}".format(FIRST_YEAR, this_year, a.year), file=sys.stderr)
        return 1
    sidos = [a.sido] if a.sido else list(SIDOS)
    targets = [(s, os.path.join(a.out_dir, "{}{}.csv".format(s, a.year))) for s in sidos]
    print("받을 파일 {}개 — 앞서 여는 쪽 1회 + 받기 {}회".format(len(targets), len(targets)))
    for s, path in targets:
        print("  {} {}년 → {}{}".format(SIDOS[s][1], a.year, path, " (이미 있음)" if os.path.exists(path) else ""))
    if a.dry_run:
        print("--dry-run — 바깥으로 부르지 않았고 파일도 쓰지 않았습니다.")
        return 0

    failed = 0
    try:
        opener = open_session()
    except (OSError, http.client.HTTPException) as e:
        print("실패 — 앞서 여는 쪽이 열리지 않습니다: {}".format(e), file=sys.stderr)
        return 1
    for s, path in targets:
        try:
            raw = download(opener, s, a.year)
            rows = check_download(raw, s, a.year)
            note = save(raw, rows, path, s, a.year)
        except (OSError, http.client.HTTPException, csv.Error, FetchError) as e:
            failed += 1
            print("실패 — {} {}년은 저장하지 않았습니다: {}".format(SIDOS[s][1], a.year, e), file=sys.stderr)
            continue
        print("  {} {}년 {:,}줄 · {:,}바이트 · {}".format(SIDOS[s][1], a.year, rows, len(raw), note))
    if failed:
        return 1
    print("다음: python scripts/build_found_tx.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
