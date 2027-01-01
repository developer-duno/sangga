# -*- coding: utf-8 -*-
"""scripts/collectors/fetch_rtms_csv.py 단위 테스트 — 바깥 호출 0(문을 막아 두고 가짜로 바꿔 끼운다).

가짜 파일의 꼴(안내 글 몇 줄 → 빈 줄 → `"NO"` 머리줄 → 줄 · cp949)은 2026-12 에 받은 실제 파일에서 옮겼고, 값은 지어냈다.
"""

import datetime
import http.client
import os
import sys
import urllib.request

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_COLLECTORS_DIR = os.path.join(_ROOT, "scripts", "collectors")
if _COLLECTORS_DIR not in sys.path:
    sys.path.insert(0, _COLLECTORS_DIR)

import fetch_rtms_csv as F  # noqa: E402

HEAD = ('"NO","시군구","유형","지번","도로명","용도지역","건축물주용도","도로조건","전용/연면적(㎡)","대지면적(㎡)",'
        '"거래금액(만원)","층","매수","매도","계약년월","계약일","지분구분","건축년도","해제사유발생일","거래유형","중개사소재지"')
NOTICE = '"□ 본 서비스에서 제공하는 정보는 법적인 효력이 없으므로 참고용으로만 활용하시기 바랍니다."\n""\n"시도 : 대전광역시"\n'


def line(n, sido="대전광역시", ym="202601"):
    return ('"{}","{} 가짜구 가짜동","집합","1**","가짜로","일반상업","판매","25m이상","10.00"," ","1,000","1","-","-","{}",'
            '"05","","2001","-","-","-"').format(n, sido, ym)


def body(n=3, head=HEAD, **kw):
    return (NOTICE + head + "\n" + "".join(line(i + 1, **kw) + "\n" for i in range(n))).encode("cp949")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """어느 시험이든 진짜 바깥으로 나가면 그 자리에서 실패한다."""
    def boom(*a, **k):
        raise AssertionError("시험에서 바깥 호출 금지")
    monkeypatch.setattr(urllib.request, "build_opener", boom)
    monkeypatch.setattr(urllib.request, "urlopen", boom)


@pytest.fixture
def served(monkeypatch):
    """받기를 가짜로 — served[시도] 에 바이트나 예외를 넣는다. 부른 차례는 served['calls']."""
    box = {"calls": []}

    def download(opener, sido, year):
        box["calls"].append((sido, year))
        if isinstance(box[sido], Exception):
            raise box[sido]
        return box[sido]
    monkeypatch.setattr(F, "open_session", lambda: object())
    monkeypatch.setattr(F, "download", download)
    return box


def run(out, *extra, year="2026"):
    return F.main(["--year", year, "--out-dir", str(out)] + list(extra))


def names(out):
    return sorted(os.listdir(out)) if os.path.isdir(out) else []


# ── 무엇을 부르나 ────────────────────────────────────────────────────────────


def test_year_is_required(capsys):
    with pytest.raises(SystemExit) as e:
        F.main([])
    assert e.value.code == 2
    assert "--year" in capsys.readouterr().err


def test_dry_run_calls_nothing_and_writes_nothing(tmp_path, capsys):
    """no_network 가 문을 막아 둔 채 — open_session 도 진짜 그대로다."""
    assert run(tmp_path / "out", "--dry-run") == 0
    assert "받기 2회" in capsys.readouterr().out
    assert not (tmp_path / "out").exists()


def test_guard_really_blocks_the_network(tmp_path):
    with pytest.raises(AssertionError, match="바깥 호출 금지"):
        run(tmp_path / "out")


def test_one_year_is_two_downloads(tmp_path, served):
    served.update(seoul=body(sido="서울특별시"), daejeon=body())
    assert run(tmp_path) == 0
    assert served["calls"] == [("seoul", 2026), ("daejeon", 2026)]
    assert names(tmp_path) == ["daejeon2026.csv", "seoul2026.csv"]
    assert (tmp_path / "daejeon2026.csv").read_bytes() == body()      # 받은 바이트 그대로


@pytest.mark.parametrize("year", ["2005", str(datetime.date.today().year + 1)])
def test_year_out_of_range(tmp_path, served, year):
    assert run(tmp_path, year=year) == 1
    assert served["calls"] == []


def test_form_asks_for_commercial_sales_of_that_year():
    f = F.form_fields("seoul", 2012)
    assert (f["srhThingNo"], f["srhDelngSecd"], f["srhSidoCd"], f["sidoNm"]) == ("F", "1", "11", "서울특별시")
    assert (f["srhFromDt"], f["srhToDt"]) == ("2012-01-01", "2012-12-31")


@pytest.mark.parametrize("told,ok", [(None, True), ("3", True), ("4", False)])
def test_download_posts_the_form_and_checks_the_told_length(told, ok):
    seen = {}

    class Resp:
        headers = {} if told is None else {"Content-Length": told}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b"xyz"

    class Opener:
        def open(self, url, data=None, timeout=None):
            seen.update(url=url, data=data, timeout=timeout)
            return Resp()
    if ok:
        assert F.download(Opener(), "daejeon", 2026) == b"xyz"
    else:
        with pytest.raises(F.FetchError, match="끊겼"):
            F.download(Opener(), "daejeon", 2026)
    assert seen["url"] == "https://rt.molit.go.kr/pt/xls/ptXlsCSVDown.do"
    assert b"srhSidoCd=30" in seen["data"] and b"srhFromDt=2026-01-01" in seen["data"]


# ── 저장하지 않는 것 ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("raw,why", [
    ("<html>점검 중</html>".encode("cp949"), "머리줄"),
    (b"\xff\xff\xff", "cp949"),
    (body(0), "0개"),
    (body(head=HEAD.replace('"도로명",', '"길이름",')), "도로명"),
    (body(sido="서울특별시"), "아닌 줄"),
    (body(ym="202512"), "아닌 줄"),
    (body() + '"4","대전광역시 가짜구 가짜동","집합"'.encode("cp949"), "끊겼"),
    (body() + line(4).encode("cp949") + b',"-"\n', "칸 수"),               # 칸이 머리줄보다 많아도
    (body()[:-len(',"-"\n')] + b"\n", "칸 수"),                                   # 쓰지 않는 마지막 칸만 잘려도
    (body()[:-len('-"\n')], "닫히지"),                                  # 칸 수는 맞는데 글자 중간
    (body() + line(4, sido="서울특별시").encode("cp949") + b"\n", "아닌 줄"),   # 뒤쪽 줄에만 섞여도
    (body() + line(4, ym="202512").encode("cp949") + b"\n", "아닌 줄"),
])
def test_bad_download_is_not_saved(tmp_path, served, capsys, raw, why):
    served["daejeon"] = raw
    assert run(tmp_path, "--sido", "daejeon") == 1
    assert why in capsys.readouterr().err
    assert names(tmp_path) == []


@pytest.mark.parametrize("err", [TimeoutError("늦음"), http.client.IncompleteRead(b"")])
def test_one_failed_download_does_not_stop_the_other(tmp_path, served, err):
    served.update(seoul=err, daejeon=body())
    assert run(tmp_path) == 1
    assert names(tmp_path) == ["daejeon2026.csv"]


# ── 옛 판 지키기 ─────────────────────────────────────────────────────────────


def put_old(tmp_path, raw, day="2026-11-03"):
    p = tmp_path / "daejeon2026.csv"
    p.write_bytes(raw)
    t = datetime.datetime.fromisoformat(day + "T12:00:00").timestamp()
    os.utime(p, (t, t))
    return p


def test_old_file_is_kept_under_its_own_date(tmp_path, served):
    put_old(tmp_path, body(3))
    served["daejeon"] = body(4)
    assert run(tmp_path, "--sido", "daejeon") == 0
    assert names(tmp_path) == ["daejeon2026.csv", "daejeon2026_20261103.csv"]
    assert (tmp_path / "daejeon2026.csv").read_bytes() == body(4)
    assert (tmp_path / "daejeon2026_20261103.csv").read_bytes() == body(3)


def test_kept_name_never_overwrites_another_kept_file(tmp_path, served):
    put_old(tmp_path, body(3))
    (tmp_path / "daejeon2026_20261103.csv").write_bytes(b"first")
    served["daejeon"] = body(4)
    assert run(tmp_path, "--sido", "daejeon") == 0
    assert (tmp_path / "daejeon2026_20261103.csv").read_bytes() == b"first"
    assert (tmp_path / "daejeon2026_20261103_2.csv").read_bytes() == body(3)


def test_identical_download_changes_nothing(tmp_path, served, capsys):
    put_old(tmp_path, body(3))
    served["daejeon"] = body(3)
    assert run(tmp_path, "--sido", "daejeon") == 0
    assert names(tmp_path) == ["daejeon2026.csv"]
    assert "똑같음" in capsys.readouterr().out


@pytest.mark.parametrize("new,ok", [(18, True), (17, False)])
def test_shrinking_more_than_ten_percent_is_refused(tmp_path, served, capsys, new, ok):
    """20줄 → 18줄(딱 10%)은 받고, 17줄(15%)은 거절하고 옛 판을 그대로 둔다."""
    put_old(tmp_path, body(20))
    served["daejeon"] = body(new)
    assert run(tmp_path, "--sido", "daejeon") == (0 if ok else 1)
    assert (tmp_path / "daejeon2026.csv").read_bytes() == body(new if ok else 20)
    if not ok:
        assert names(tmp_path) == ["daejeon2026.csv"]
        assert "20 → 17" in capsys.readouterr().err
